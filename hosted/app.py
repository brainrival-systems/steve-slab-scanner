"""The phone app, hosted on Vercel: the same pages, matching, prices and score as the Mac's phone app (live/phone.py), reached over the internet.
make.py puts this file next to copies of the shared code. What differs from the Mac, and why:
  - A hosted copy may be stopped or doubled at any moment, so nothing about a phone is remembered here. The short memory of what a phone
    just saw travels with the phone: each answer carries a "state", and the phone sends it back with its next picture.
  - The disk is read-only apart from /tmp, so fetched prices and big card pictures are kept there, for as long as this copy lives.
  - The link's key comes from the project's environment variable SC_LINK_KEY. Without the key nothing answers.
  - No certificate, control panel or OBS code is here."""
import base64, contextvars, json, os, re, sys, threading, time, urllib.parse
from collections import deque
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [f'{HERE}/live', f'{HERE}/tools']
TMP = os.environ.get('SC_TMP', '/tmp/steve-cards')
import anyio
import core, lookup, phone

def writable_places():
    """Send everything the shared code writes to /tmp. The index and card pictures stay where they were shipped (linked, not copied)."""
    os.makedirs(f'{TMP}/all_en/art', exist_ok=True)
    for d in ('img', 'index'):
        try: os.symlink(f'{HERE}/cache/all_en/{d}', f'{TMP}/all_en/{d}')
        except FileExistsError: pass
    core.ALL = phone.ALL = f'{TMP}/all_en'; lookup.CACHE = TMP
writable_places()

phone.GONE = phone.GONE.replace('On the Mac, open the phone page of the card helper and scan the new code.', 'Ask for the new link.')


class Cards:
    """The card index and prices: what the Mac's helper (class Live in live/server.py) gives its phone side. Loaded once per hosted copy."""
    def __init__(self):  # the card list and prices are there at once; only naming a picture needs the big index, which loads behind
        self.ready, self.error, self.took = threading.Event(), '', 0; self.cards = json.load(open(f'{core.ALL}/index/cards.json')); self.meta = {c['id']: c for c in self.cards}; sets = {}
        for c in self.cards: s = sets.setdefault(c['set'], dict(id=c['set'], name=c['set_name'], year=c['year'], cards=0)); s['cards'] += 1
        self.sets = sorted(sets.values(), key=lambda s: (s['year'], s['name']), reverse=True); self.setids = set(sets)
        self.data = core.CardData('1st'); self.warm = 'gym1-14' if 'gym1-14' in self.meta else self.cards[0]['id']
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        t0 = time.time()
        try: self.m = core.AllMatcher(gate='off')
        except Exception as e: self.error = repr(e)[:300]
        self.took = round(time.time() - t0, 2); self.log(ev='index_loaded', seconds=self.took, error=self.error); self.ready.set()

    def log(self, **k): print(json.dumps(k), flush=True)  # card names and timings only, never pictures

    def search(self, q, focus=()):  # the same search as Live.search in live/server.py
        words = [w for w in q.lower().replace("'", '').split() if w][:6]
        if not words: return []
        hit = [c for c in self.cards if all(w in (c['name'] + ' ' + c['set_name'] + ' ' + c['number']).lower().replace("'", '') for w in words)]
        hit.sort(key=lambda c: (c['set'] not in focus, not c['name'].lower().replace("'", '').startswith(words[0]), -int(c['year'] or 0) if c['set'] not in focus else 0, c['name']))
        return [dict(id=c['id'], name=c['name'], set=c['set_name'], number=c['number'], year=c['year']) for c in hit[:24]]


# ---- the phone's short memory, carried by the phone ----
STATE = contextvars.ContextVar('state', default='')

def pack(s):
    """What Session and AllMatcher keep between two pictures, as a short text."""
    m = s.m; now = time.time()
    d = dict(n=m.n, st={k: v for k, v in m.sticky.items() if v > m.n - 20}, li={str(k): v for k, v in m.live.items() if m.n - v <= 8},
             pv=[[round(t, 3), sorted(names)] for t, names in s.prev if now - t <= 2], h=s.hit, ht=round(s.hit_t, 3))
    return base64.urlsafe_b64encode(json.dumps(d, separators=(',', ':')).encode()).decode()

def unpack(text, s, L):
    """Read it back. It comes from outside, so anything odd is dropped and the phone simply starts afresh."""
    if not text or len(text) > 6000: return
    try:
        d = json.loads(base64.urlsafe_b64decode(text)); n = int(d['n']); N = len(L.m.ids)
        if not 0 <= n < 1 << 40: return
        st = {k: int(v) for k, v in list(d['st'].items())[:60] if k in L.meta}; li = {int(k): int(v) for k, v in list(d['li'].items())[:40] if 0 <= int(k) < N}
        pv = [(float(t), {str(x)[:80] for x in names[:20]}) for t, names in d['pv'][-4:]]; hit = None if d['h'] is None else str(d['h'])[:80]; ht = float(d['ht'])
    except Exception: return
    s.m.n, s.m.sticky, s.m.live, s.hit, s.hit_t = n, st, li, hit, ht; s.prev.extend(pv)


class HostedPhone(phone.Phone):
    MAX_BODY = 3_000_000  # Vercel itself stops at 4.5 MB

    def __init__(self, L, key):
        self.L, self.key, self.host, self.lock, self.slots = L, key, 'online', threading.Lock(), threading.BoundedSemaphore(3)
        self.sessions, self.looks, self.last, self.local = {}, deque(maxlen=10), None, threading.local(); self.app = phone.build_app(self)

    def session(self, sid):
        s = phone.Session(self.L.m.view(gate='off'))
        if not sid.endswith('/photo'): unpack(STATE.get(), s, self.L)
        self.local.s = s; return s

    def look(self, sid, jpg, printing, focus, only, one=False):
        r = super().look(sid, jpg, printing, focus, only, one)
        if not one: r['state'] = pack(self.local.s)
        return r


_art_file = phone.art_file
def art_file(L, cid):
    """The big picture. It may have been fetched by another hosted copy, so fetch it here when it is missing."""
    m = L.meta.get(cid); p = f'{core.ALL}/art/{core._safe(cid)}.webp'
    if m and m.get('image') and not os.path.exists(p):
        b = L.data._get(m['image'] + '/high.webp')
        if b and b[:4] == b'RIFF':
            part = f'{p}.{threading.get_ident()}.part'
            with open(part, 'wb') as f: f.write(b)
            os.replace(part, p)
    return _art_file(L, cid)
phone.art_file = art_file


def link_key():
    k = os.environ.get('SC_LINK_KEY', '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{20,64}', k): raise RuntimeError('SC_LINK_KEY is missing or too short')
    return k

L = Cards(); P = HostedPhone(L, link_key())
P.app.router.routes[:] = [r for r in P.app.router.routes if not getattr(r, 'path', '').endswith('/ca.cer')]  # the Mac's certificate has no place here


class Door:
    """In front of the shared app: hands over the phone's memory, and holds pictures to be named until the index is loaded (pages, prices and card pictures don't wait)."""
    def __init__(self, inner): self.inner = inner
    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http':
            STATE.set(next((v.decode('latin-1') for k, v in scope['headers'] if k == b'x-look-state'), ''))
            if re.match(re.escape(f'/k/{P.key}/') + 'api/(look|hello)$', scope['path']) and not L.ready.is_set(): await anyio.to_thread.run_sync(L.ready.wait, 120)
        await self.inner(scope, receive, send)

app = Door(P.app)
