"""The connection to the recognition engine.
Recognition runs on a hosted engine that is not part of this repository. This file sends it camera pictures and gets back
which cards are in them, and asks it for a card's facts and pictures. Without an address and a key, DemoEngine stands in:
a handful of sample cards that come up by themselves, so the overlay, the panel and OBS can be set up and tested."""
import json, os, re, secrets, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import cv2, numpy as np, requests
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PICS = f'{ROOT}/cache'
AGENT = {'User-Agent': 'card-overlay/1.0'}


def settings():
    """CARD_ENGINE_URL and CARD_ENGINE_KEY, from the environment or from config/engine.env (which git ignores)."""
    d, p = {}, f'{ROOT}/config/engine.env'
    if os.path.exists(p):
        for l in open(p, encoding='utf-8'):
            k, eq, v = l.strip().partition('=')
            if eq and not k.startswith('#'): d[k.strip()] = v.strip().strip('"\'')
    return [(os.environ.get(k) or d.get(k, '')).strip() for k in ('CARD_ENGINE_URL', 'CARD_ENGINE_KEY')]

def words(q): return [w for w in q.lower().replace("'", '').split() if w][:6]


class Base:
    """What the helper needs from an engine: look(), facts through get()/want(), search(), picture(), and the list of sets."""
    demo = False
    def __init__(self): self.have, self.busy, self.failed, self.meta, self.lock, self.pool = {}, set(), {}, {}, threading.Lock(), ThreadPoolExecutor(3); self.printing = '1st'; os.makedirs(PICS, exist_ok=True)

    def know(self, b): self.meta[b['id']] = {k: b[k] for k in ('id', 'name', 'set', 'number', 'year')}; return b

    def get(self, cid, printing=None):
        """The card's facts, None while they are still loading (it starts loading them), False when there are none."""
        k = (cid, printing or self.printing); c = self.have.get(k)
        if c is None or (c is False and time.time() - self.failed.get(k, 0) > 60) or (c and time.time() - c['_at'] > 6 * 3600): self.want(*k)
        return c

    def want(self, cid, printing=None):
        k = (cid, printing or self.printing)
        with self.lock:
            if k in self.busy: return
            c = self.have.get(k)
            if c and time.time() - c['_at'] < 6 * 3600: return
            self.busy.add(k)
        self.pool.submit(self._run, k)

    def _run(self, k):
        try: c = self.card(*k)
        except Exception as e: print(f'  no data for {k[0]}: {type(e).__name__}', flush=True); c = False
        if c: c['_at'] = time.time(); self.picture(k[0], big=True)
        else: self.failed[k] = time.time(); c = self.have.get(k) or False  # a price from a moment ago beats no slab
        self.have[k] = c; self.busy.discard(k)

    def picture(self, cid, big=False):
        """A card picture as a file, fetched once and kept. None if there is none."""
        p = f"{PICS}/{re.sub(r'[^A-Za-z0-9._-]', '_', cid)}.{'big' if big else 'small'}.webp"
        if not os.path.exists(p):
            try: b = self.fetch(cid, big)
            except Exception: b = None
            if not b or b[:4] != b'RIFF': return None
            part = f'{p}.{threading.get_ident()}.part'
            with open(part, 'wb') as f: f.write(b)
            os.replace(part, p)
        return p


class HostedEngine(Base):
    LONGEST = 1280  # pictures are made this size before they are sent

    def __init__(self, url, key):
        super().__init__()
        if not re.match(r'https://|http://(127\.0\.0\.1|localhost)[:/]', url + '/'): raise SystemExit('CARD_ENGINE_URL has to start with https://')
        self.base, self.tls = f"{url.rstrip('/')}/k/{key}/", threading.local(); self.sid, self.memo = secrets.token_hex(10), ''
        try: h = self.ask('GET', 'api/hello', timeout=90).json(); self.sets = self.ask('GET', 'api/sets').json()  # the first call can take some seconds while the engine wakes up
        except Exception as e: raise SystemExit(f'The card engine did not answer ({type(e).__name__}). Check CARD_ENGINE_URL, CARD_ENGINE_KEY and the internet connection.')
        self.count, self.warm = h['cards'], h['warm']

    def ask(self, method, path, timeout=12, **kw):
        s = self.tls.__dict__.get('s')
        if s is None: s = self.tls.s = requests.Session(); s.headers.update(AGENT)
        r = s.request(method, self.base + path, timeout=timeout, **kw)
        if r.status_code != 200: raise IOError(r.status_code)
        return r

    def look(self, jpg, printing, focus, only):
        """One camera picture -> (the cards in it, (width, height)). Each card: id, name, q (its corners), area (share of the picture), match, ok (the engine is sure), alts."""
        f = cv2.imdecode(np.frombuffer(jpg, np.uint8), 1)
        if f is None: return [], (1920, 1080)
        z = min(1.0, self.LONGEST / max(f.shape[:2]))
        if z < 1: f = cv2.resize(f, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
        H, W = f.shape[:2]; body = cv2.imencode('.jpg', f, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
        r = self.ask('POST', 'api/look', params=dict(s=self.sid, p=printing, f=','.join(focus), o=int(only)), data=body, headers={'Content-Type': 'image/jpeg', **({'X-Look-State': self.memo} if self.memo else {})}).json()
        self.memo = r.get('state', ''); out = []
        for x in r['found']:
            self.know(x); alts = [self.know(a)['id'] for a in x['alts']]
            out.append(dict(id=x['id'], name=x['name'], q=x['q'], area=float(cv2.contourArea(np.float32(x['q']))) / (W * H), match=x['match'], ok=x['ok'], alts=alts))
        return out, (W, H)

    def card(self, cid, printing):
        r = self.ask('GET', 'api/card/' + urllib.parse.quote(cid, safe=''), params=dict(p=printing), timeout=20).json(); self.know(r['brief']); return r['card'] or False

    def search(self, q, focus=()): return [self.know(c) for c in self.ask('GET', 'api/search', params=dict(q=q, f=','.join(focus))).json()] if words(q) else []
    def fetch(self, cid, big): return self.ask('GET', ('art/' if big else 'thumb/') + urllib.parse.quote(cid, safe='')).content


class DemoEngine(Base):
    demo = True
    def __init__(self):
        super().__init__(); self.cards = {c['card_id']: c for c in json.load(open(f'{ROOT}/demo/cards.json', encoding='utf-8'))}; sets = {}
        for c in self.cards.values(): self.know(dict(id=c['card_id'], name=c['name'], set=c['set'], number=c['number'], year=c['year'])); s = sets.setdefault(c['set'], dict(id=c['card_id'].split('-')[0], name=c['set'], year=c['year'], cards=0)); s['cards'] += 1
        self.sets, self.count, self.warm = list(sets.values()), len(self.cards), next(iter(self.cards))
    def look(self, *_): return [], (1920, 1080)
    def card(self, cid, printing): return dict(self.cards[cid])
    def search(self, q, focus=()): return [m for m in self.meta.values() if words(q) and all(w in f"{m['name']} {m['set']} {m['number']}".lower().replace("'", '') for w in words(q))]
    def fetch(self, cid, big):  # sample pictures come from TCGdex's public picture server
        r = requests.get(self.cards[cid]['image'] + ('/high.webp' if big else '/low.webp'), headers=AGENT, timeout=15); return r.content if r.status_code == 200 else None


def connect(demo=False):
    url, key = settings()
    if demo or not (url and key):
        if not demo: print('No engine address and key in config/engine.env: starting in demo mode with sample cards.', flush=True)
        return DemoEngine()
    print('connecting to the card engine ...', flush=True); return HostedEngine(url, key)
