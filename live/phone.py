"""The phone app's side of the card helper. A phone on the same Wi-Fi opens a private link, points its camera at a card
and gets the slab with the card's comps. Recognition runs on this Mac (the card index is far too big for a phone).

How it stays private:
  - The link holds a long random key. Without it this listener answers nothing. "New link" on the Mac's phone page makes
    a fresh key and every phone using the old one stops working.
  - Only the phone pages are served here (port 8766). The control panel and the OBS controls stay on 127.0.0.1.
  - The connection is encrypted with a certificate made on this Mac (live/phone/, never shared). Its little authority can only
    vouch for names ending in .local and for home-network addresses, so trusting it on a phone cannot be turned against other sites.
  - Pictures from the phone are looked at and thrown away. Nothing is saved; the log keeps card names and timings only."""
import asyncio, datetime as dt, hmac, ipaddress, json, os, re, secrets, socket, subprocess, threading, time, urllib.parse
from collections import deque
import numpy as np, cv2
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
import uvicorn
from core import ALL, ROOT, _safe, img_path

HERE = os.path.dirname(os.path.abspath(__file__)); DIR = f'{HERE}/phone'; NOSTORE = {'Cache-Control': 'no-store'}
SHOWN = ('name', 'year', 'set', 'printing', 'rarity', 'number', 'set_total', 'score', 'raw', 'graded')
UTC = dt.timezone.utc; DAY = dt.timedelta(days=1)
GONE = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Steve Cards</title>'
        '<body style="margin:0;background:#14110f;color:#f6f1e3;font:17px/1.4 -apple-system,Roboto,sans-serif;display:grid;place-items:center;height:100vh">'
        '<div style="max-width:300px;padding:24px;text-align:center"><b style="font-size:22px">This phone link has been replaced</b>'
        '<p style="color:#b3a998">On the Mac, open the phone page of the card helper and scan the new code.</p></div>')


def host_name():
    try: n = subprocess.run(['scutil', '--get', 'LocalHostName'], capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception: n = ''
    return re.sub(r'[^a-z0-9-]', '', (n or socket.gethostname().split('.')[0]).lower()) + '.local'

def lan_ips():
    """This Mac's home-network addresses, the one the internet goes through first."""
    first = []
    try:  # read from the system's own tables: nothing is sent anywhere
        dev = re.search(r'interface: (\S+)', subprocess.run(['route', '-n', 'get', 'default'], capture_output=True, text=True, timeout=5).stdout).group(1)
        first = [subprocess.run(['ipconfig', 'getifaddr', dev], capture_output=True, text=True, timeout=5).stdout.strip()]
    except Exception: pass
    try: rest = re.findall(r'\binet (\d+\.\d+\.\d+\.\d+)', subprocess.run(['ifconfig'], capture_output=True, text=True, timeout=5).stdout)
    except Exception: rest = []
    home = [ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')]; out = []
    for a in first + rest:
        if re.fullmatch(r'\d+\.\d+\.\d+\.\d+', a) and a not in out and any(ipaddress.ip_address(a) in n for n in home): out.append(a)
    return out


# ---- the certificate that encrypts the link -------------------------------------------------------------------------
def _put(path, data):
    fd = os.open(path + '.part', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); os.write(fd, data); os.close(fd); os.replace(path + '.part', path)
def _pem(key): return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption())
def _usage(**on): return x509.KeyUsage(**{k: on.get(k, False) for k in ('digital_signature', 'content_commitment', 'key_encipherment', 'data_encipherment', 'key_agreement', 'key_cert_sign', 'crl_sign', 'encipher_only', 'decipher_only')})

def make_authority(host):
    """A tiny certificate authority that lives on this Mac. It may only vouch for .local names and home-network addresses."""
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048); now = dt.datetime.now(UTC)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Steve Cards phone link ({host.split('.')[0]})"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Steve Cards, this Mac only')])
    allowed = [x509.DNSName('local'), x509.DNSName('localhost')] + [x509.IPAddress(ipaddress.ip_network(n)) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '127.0.0.0/8')]
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(now - DAY).not_valid_after(now + 3650 * DAY)
         .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True).add_extension(_usage(key_cert_sign=True, crl_sign=True), critical=True)
         .add_extension(x509.NameConstraints(permitted_subtrees=allowed, excluded_subtrees=None), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False).sign(k, hashes.SHA256()))
    return k, c

def make_server_cert(cak, cac, host, ips):
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048); now = dt.datetime.now(UTC)
    san = [x509.DNSName(host), x509.DNSName('localhost')] + [x509.IPAddress(ipaddress.ip_address(a)) for a in list(ips) + ['127.0.0.1']]
    c = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])).issuer_name(cac.subject).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - DAY).not_valid_after(now + 397 * DAY)  # phones refuse certificates that last much over a year
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True).add_extension(_usage(digital_signature=True, key_encipherment=True), critical=True)
         .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False).add_extension(x509.SubjectAlternativeName(san), critical=False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(cak.public_key()), critical=False)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False).sign(cak, hashes.SHA256()))
    return k, c

def ensure_certs(host, ips):
    """Makes the authority once, and a fresh server certificate whenever the Mac's name or address changed or the old one is about to run out."""
    os.makedirs(DIR, mode=0o700, exist_ok=True); os.chmod(DIR, 0o700); now = dt.datetime.now(UTC); E = serialization.Encoding
    try:
        cak = serialization.load_pem_private_key(open(f'{DIR}/ca.key', 'rb').read(), None); cac = x509.load_pem_x509_certificate(open(f'{DIR}/ca.crt', 'rb').read())
        if cac.not_valid_after_utc < now + 400 * DAY or cac.public_key().public_numbers() != cak.public_key().public_numbers(): raise ValueError('authority needs renewing')
    except Exception:
        cak, cac = make_authority(host); _put(f'{DIR}/ca.key', _pem(cak)); _put(f'{DIR}/ca.crt', cac.public_bytes(E.PEM))
    _put(f'{DIR}/ca.cer', cac.public_bytes(E.DER))  # the same authority in the form phones install
    try:
        leaf = x509.load_pem_x509_certificate(open(f'{DIR}/server.crt', 'rb').read()); san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        have = set(san.get_values_for_type(x509.DNSName)) | {str(a) for a in san.get_values_for_type(x509.IPAddress)}
        leaf.verify_directly_issued_by(cac); fresh = {host, *ips} <= have and leaf.not_valid_after_utc > now + 30 * DAY and os.path.exists(f'{DIR}/server.key')
    except Exception: fresh = False
    if not fresh:
        k, c = make_server_cert(cak, cac, host, ips); _put(f'{DIR}/server.key', _pem(k)); _put(f'{DIR}/server.crt', c.public_bytes(E.PEM) + cac.public_bytes(E.PEM))
    return x509.load_pem_x509_certificate(open(f'{DIR}/server.crt', 'rb').read()).not_valid_after_utc


def qr_svg(text):
    """The link as a QR code a phone camera can read (drawn here, nothing fetched)."""
    m = cv2.QRCodeEncoder_create().encode(text); m = m if m.ndim == 2 else m[:, :, 0]; n = m.shape[0]; q = 4
    d = ''.join(f'M{x + q} {y + q}h1v1h-1z' for y in range(n) for x in range(n) if m[y, x] < 128)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n + 2 * q} {n + 2 * q}" shape-rendering="crispEdges"><rect width="100%" height="100%" fill="#fff"/><path d="{d}" fill="#000"/></svg>'


def art_file(L, cid):
    """The big picture for the slab if it is on disk, else the small one. Only ever for a card id the index knows."""
    m = L.meta.get(cid)
    if not m: return None
    return next((p for p in (f'{ROOT}/cache/art_{cid}.png', f'{ALL}/art/{_safe(cid)}.webp') if os.path.exists(p)), img_path(m))


class Session:
    """One phone: its own memory of what it just saw."""
    def __init__(self, m): self.m, self.t, self.prev, self.hit, self.hit_t, self.lock, self.want, self.n = m, time.time(), deque(maxlen=4), None, 0.0, threading.Lock(), None, 0


class Phone:
    MAX_BODY, MAX_SESSIONS, LONGEST = 3_000_000, 16, 1600  # a phone uses two sessions: its live camera and its photos

    def __init__(self, L, port=8766):
        self.L, self.port, self.sessions, self.lock, self.slots = L, port, {}, threading.Lock(), threading.BoundedSemaphore(3)
        self.server = self.thread = None; self.error = ''; self.host, self.ips, self.until = host_name(), [], None
        self.looks, self.last, self.app = deque(maxlen=600), None, build_app(self); self.key = self._key()

    # ---- the link ----
    def _key(self, new=False):
        os.makedirs(DIR, mode=0o700, exist_ok=True); p = f'{DIR}/link.json'
        if not new and os.path.exists(p):
            try:
                k = json.load(open(p))['key']
                if re.fullmatch(r'[A-Za-z0-9_-]{20,64}', k): return k
            except Exception: pass
        k = secrets.token_urlsafe(16); _put(p, json.dumps(dict(key=k, made=time.strftime('%Y-%m-%d %H:%M'))).encode()); return k

    def new_link(self):
        self.key = self._key(new=True)
        with self.lock: self.sessions.clear()
        self.L.log(ev='phone_new_link')

    def link(self, by_ip=False):
        h = self.ips[0] if by_ip and self.ips else self.host
        return f'https://{h}:{self.port}/k/{self.key}/'

    # ---- the listener ----
    def start(self):
        if self.on(): return True
        self.error = ''
        try:
            self.host, self.ips = host_name(), lan_ips(); self.until = ensure_certs(self.host, self.ips); socks = []
            for fam, addr in ((socket.AF_INET, '0.0.0.0'), (socket.AF_INET6, '::')):  # both kinds of address: phones often look a .local name up as IPv6 first
                try:
                    s = socket.socket(fam, socket.SOCK_STREAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    if fam == socket.AF_INET6: s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                    s.bind((addr, self.port)); socks.append(s)
                except OSError as e:
                    if fam == socket.AF_INET: raise RuntimeError(f'port {self.port} is in use by another program') from e
            cfg = uvicorn.Config(self.app, log_level='warning', ssl_certfile=f'{DIR}/server.crt', ssl_keyfile=f'{DIR}/server.key', timeout_keep_alive=30, server_header=False, access_log=False)
            self.server = uvicorn.Server(cfg); self.thread = threading.Thread(target=self.server.run, kwargs=dict(sockets=socks), daemon=True); self.thread.start()
            for _ in range(60):
                if self.server.started or not self.thread.is_alive(): break
                time.sleep(.05)
            if not self.server.started: raise RuntimeError('the phone listener did not start')
            self.L.log(ev='phone_on', port=self.port); return True
        except Exception as e:
            self.error = str(e)[:200]; self.server = self.thread = None; self.L.log(ev='phone_error', why=self.error); return False

    def stop(self):
        if self.server: self.server.should_exit = True; self.thread.join(6); self.L.log(ev='phone_off')
        self.server = self.thread = None
        with self.lock: self.sessions.clear()

    def on(self): return bool(self.server and self.thread and self.thread.is_alive() and self.server.started)

    def status(self):
        now = time.time(); r = [t for t in self.looks if now - t < 5]
        with self.lock: n = sum(1 for s in self.sessions.values() if now - s.t < 10)
        d = dict(on=self.on(), error=self.error, port=self.port, host=self.host, phones=n, looks_per_s=round(len(r) / 5, 1), last=self.last and dict(name=self.last[0], ago=round(now - self.last[1])))
        if self.on(): d.update(link=self.link(), link_ip=self.link(True) if self.ips else None, cert_until=self.until and self.until.strftime('%Y-%m-%d'))
        return d

    # ---- looking at a phone picture ----
    def session(self, sid):
        now = time.time()
        with self.lock:
            s = self.sessions.get(sid)
            if s is None:
                for k in [k for k, v in self.sessions.items() if now - v.t > 120]: del self.sessions[k]
                if len(self.sessions) >= self.MAX_SESSIONS: del self.sessions[min(self.sessions, key=lambda k: self.sessions[k].t)]
                s = self.sessions[sid] = Session(self.L.m.view(gate='off'))
            s.t = now; return s

    def brief(self, cid):
        m = self.L.meta[cid]; return dict(id=cid, name=m['name'], set=m['set_name'], number=m['number'], year=m['year'])

    def look(self, sid, jpg, printing, focus, only, one=False):
        """One picture from a phone -> the cards in it. Live pictures: a card counts once it is clear in one look or seen in two looks running.
        A single photo (one=True) has no second look, so every card that matches well is listed."""
        t0 = time.perf_counter(); f = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        if f is None or min(f.shape[:2]) < 120 or max(f.shape[:2]) > 8000: raise ValueError('not a picture')
        H0, W0 = f.shape[:2]; z = min(1.0, self.LONGEST / max(H0, W0))
        if z < 1: f = cv2.resize(f, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
        s = self.session(sid + ('/photo' if one else '')); m = s.m; L = self.L; now = time.time()
        if not self.slots.acquire(timeout=2): raise TimeoutError('busy')
        try:
            with s.lock:
                if s.want != (focus, only): m.set_focus(focus, only); s.want = (focus, only)
                if one: m.live, m.sticky = {}, {}
                found = m.look(f); s.n += 1
                if one:
                    sure = [x for x in found if x['art'] >= .6 and x['inl'] >= 15 and x['area'] >= .004]; pick = None
                    maybe = [x for x in found if x not in sure and x['art'] >= .5 and x['inl'] >= 10 and x['area'] >= .004]; good = sure + maybe
                else:
                    good = [x for x in found if x['art'] >= .6 and x['area'] >= .02]; before = {n for t, names in s.prev if now - t <= 1.0 for n in names}
                    sure = [x for x in good if (x['inl'] >= 20 and x['art'] >= .7) or x['name'] in before]; s.prev.append((now, {x['name'] for x in good})); maybe = []
                    big = max(sure, key=lambda x: x['area'], default=None); cur = next((x for x in sure if s.hit and x['name'] == s.hit), None)
                    pick = cur if cur and cur['area'] >= .7 * big['area'] else big  # two cards in view: stay with the one already showing unless the other is clearly the bigger
                    if pick:
                        if s.hit != pick['name']: L.log(ev='phone_card', id=pick['id'], name=pick['name'], match=pick['inl'], picture=pick['art'], size=pick['area'], phone=sid[:6])
                        s.hit, s.hit_t, self.last = pick['name'], now, (pick['name'], now)
                    elif s.hit and now - s.hit_t > 2: s.hit = None
        finally: self.slots.release()
        for x in good[:4]: L.data.want(x['id'], printing)  # prices are fetched while the phone still frames the card
        def out(x, ok): return dict(self.brief(x['id']), q=[[round(a / z), round(b / z)] for a, b in x['q']], ok=ok, match=x['inl'], alts=[self.brief(a) for a in x.get('alts', []) if a in L.meta][:8])
        self.looks.append(now)
        return dict(w=W0, h=H0, ms=round((time.perf_counter() - t0) * 1000), found=sorted([out(x, x in sure) for x in good], key=lambda x: -cv2.contourArea(np.float32(x['q']))),
                    hit=out(pick, True) if pick else None)

    def facts(self, cid, printing):
        """What the slab shows for a card, plus where each number comes from. None: still loading. False: nothing known."""
        c = self.L.data.get(cid, printing)
        if not c: return c
        return {**{k: c[k] for k in SHOWN}, 'card_id': cid, 'score_by': c['score_by'], 'art_uri': f"art/{urllib.parse.quote(cid, safe='')}?v={'hi' if c['art'] else 'lo'}"}


def build_app(P):
    L = P.L; app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    def need(key: str):
        if not hmac.compare_digest(key.encode(), P.key.encode()): raise HTTPException(404)
    r = APIRouter(prefix='/k/{key}', dependencies=[Depends(need)])
    CSP = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"

    @app.middleware('http')
    async def headers(req, nxt):
        res = await nxt(req); res.headers['Referrer-Policy'] = 'no-referrer'; res.headers['X-Content-Type-Options'] = 'nosniff'; res.headers['Content-Security-Policy'] = CSP; return res

    @app.exception_handler(404)
    async def gone(req, exc):  # a wrong or old key learns nothing, a person gets a plain explanation
        if req.method == 'GET' and req.url.path.startswith('/k/') and 'text/html' in req.headers.get('accept', ''): return HTMLResponse(GONE, status_code=404, headers=NOSTORE)
        return JSONResponse(dict(detail='Not found'), status_code=404, headers=NOSTORE)

    def picture(p):
        if not p or not os.path.exists(p): raise HTTPException(404)
        return FileResponse(p, media_type='image/png' if p.endswith('.png') else 'image/webp', headers={'Cache-Control': 'private, max-age=86400'})
    def printing(p): return p if p in ('1st', 'unlimited') else '1st'
    def focus(f): return frozenset(x for x in (f or '').split(',')[:40] if x in L.setids)

    @r.get('/')
    def shell(): return FileResponse(f'{HERE}/web/phone.html', media_type='text/html', headers=NOSTORE)
    @r.get('/sw.js')
    def sw(): return FileResponse(f'{HERE}/web/phone_sw.js', media_type='text/javascript', headers=NOSTORE)
    @r.get('/manifest.webmanifest')
    def manifest():
        return JSONResponse(dict(name='Steve Cards', short_name='Steve Cards', description='Point the camera at a Pokemon card and see its slab and comps.', start_url='./', scope='./', display='standalone', orientation='portrait',
                                 background_color='#14110f', theme_color='#14110f', icons=[dict(src='icon-192.png', sizes='192x192', type='image/png'), dict(src='icon-512.png', sizes='512x512', type='image/png'), dict(src='icon-512.png', sizes='512x512', type='image/png', purpose='maskable')]),
                            media_type='application/manifest+json', headers=NOSTORE)
    @r.get('/icon-{n}.png')
    def icon(n: int):
        if n not in (180, 192, 512): raise HTTPException(404)
        return FileResponse(f'{HERE}/web/phone_icon_{n}.png', media_type='image/png', headers={'Cache-Control': 'private, max-age=86400'})
    @r.get('/graphic.html')
    def graphic(): return FileResponse(f'{ROOT}/tools/graphic.html', media_type='text/html', headers=NOSTORE)  # the one slab design, shared with the stream and the edited videos
    @r.get('/art/{cid}')
    def art(cid: str): return picture(art_file(L, cid))
    @r.get('/thumb/{cid}')
    def thumb(cid: str): return picture(img_path(L.meta[cid]) if cid in L.meta else None)
    @r.get('/ca.cer')
    def authority(): return FileResponse(f'{DIR}/ca.cer', media_type='application/x-x509-ca-cert', filename='steve-cards-phone-link.cer', headers=NOSTORE)
    @r.get('/api/hello')
    def hello(): return JSONResponse(dict(ok=True, mac=P.host.split('.')[0], cards=len(L.meta), sets=len(L.sets), warm=L.warm), headers=NOSTORE)
    @r.get('/api/sets')
    def sets(): return JSONResponse(L.sets, headers={'Cache-Control': 'private, max-age=600'})
    @r.get('/api/search')
    def search(q: str = '', f: str = ''): return JSONResponse(L.search(q, focus(f)), headers=NOSTORE)

    @r.get('/api/card/{cid}')
    async def card(cid: str, p: str = '1st'):
        if cid not in L.meta: raise HTTPException(404)
        for _ in range(140):  # its prices may need fetching first: up to 7 s
            c = P.facts(cid, printing(p))
            if c is not None: break
            await asyncio.sleep(.05)
        return JSONResponse(dict(card=c or None, brief=P.brief(cid)), headers=NOSTORE)

    @r.post('/api/look')
    async def look(req: Request, s: str = '', p: str = '1st', f: str = '', o: int = 1, one: int = 0):
        if not re.fullmatch(r'[A-Za-z0-9]{8,32}', s): raise HTTPException(400, 'no phone id')
        if (req.headers.get('content-length') or '0').isdigit() and int(req.headers.get('content-length') or 0) > P.MAX_BODY: raise HTTPException(413, 'picture too big')
        body = b''
        async for chunk in req.stream():
            body += chunk
            if len(body) > P.MAX_BODY: raise HTTPException(413, 'picture too big')
        try: return JSONResponse(await run_in_threadpool(P.look, s, body, printing(p), focus(f), bool(o), bool(one)), headers=NOSTORE)
        except ValueError: raise HTTPException(400, 'not a picture')
        except TimeoutError: raise HTTPException(429, 'busy')

    app.include_router(r); return app
