"""Live card recognition: one camera frame in, card sightings out, plus the rules for when a slab goes on and off.
Used by server.py (live) and sim.py (replays a recorded video at live speed to measure it)."""
import copy, http.client, json, os, re, sys, threading, time, urllib.parse
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import numpy as np, cv2
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, f'{ROOT}/tools')
from scan import load, good_quad
ALL = f'{ROOT}/cache/all_en'  # every English card: small pictures + search index (catalog.py, index_all.py)
_safe = lambda s: re.sub(r'[^A-Za-z0-9._-]', '_', s)
def img_path(c): return f"{ALL}/img/{_safe(c['set'])}/{_safe(c['id'])}.webp"
def rootsift(d): return np.sqrt(d / (d.sum(1, keepdims=True) + 1e-7)).astype(np.float32)
def art_window(im):  # the picture part of a 210x289 card, blurred, as zero-mean numbers
    w = cv2.GaussianBlur(im, (0, 0), 2)[34:142, 24:186].astype(np.float32); return w - w.mean((0, 1))

def card_region(f, gate='yellow'):
    """Where to look in a frame: around yellow card borders if there are any. gate 'auto' falls back to the whole frame (cards without a yellow border)."""
    H, W = f.shape[:2]; small = cv2.resize(f, (480, 270), interpolation=cv2.INTER_AREA)
    m = cv2.morphologyEx(cv2.inRange(cv2.cvtColor(small, cv2.COLOR_BGR2HSV), (19, 120, 130), (35, 255, 255)), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    st = [x for x in cv2.connectedComponentsWithStats(cv2.dilate(m, np.ones((9, 9), np.uint8)))[2][1:] if x[4] > 250]
    if not st: return (0, 0, W, H) if gate == 'auto' else None
    qx, qy, p = W / 480, H / 270, 12
    return (int(max(0, min(x[0] for x in st) - p) * qx), int(max(0, min(x[1] for x in st) - p) * qy), int(min(480, max(x[0] + x[2] for x in st) + p) * qx), int(min(270, max(x[1] + x[3] for x in st) + p) * qy))


def load_cards(sets, printings=('1st', 'unlimited')):
    """Facts, comps, score and art for every card of the sets: {printing: {card_id: card}}. Same numbers as the edited videos."""
    import lookup
    fresh = lookup.cached_json
    def cached(key, url, headers=None, max_age=12 * 3600):
        try: return fresh(key, url, headers, max_age)
        except Exception:
            p = f'{lookup.CACHE}/{key}.json'
            if os.path.exists(p): return json.load(open(p))  # no internet: the last saved price beats no slab
            raise
    lookup.cached_json = cached
    sp = f'{ROOT}/config/steve_scores.json'; mine = json.load(open(sp)) if os.path.exists(sp) else {}  # {"gym1-14": 10}
    key = lookup.keys().get('PPT_API_KEY'); ids = []
    for s in sets: ids += [c['id'] for c in lookup.cached_json(f'set_{s}', f'https://api.tcgdex.net/v2/en/sets/{s}', max_age=30 * 86400)['cards']]
    from concurrent.futures import ThreadPoolExecutor
    def one(i, p):
        try: return lookup.build(dict(card_id=i, printing=p, steve_score=mine.get(i)), key)
        except Exception as ex: print(f'  no data for {i} ({ex}): it will not get a slab'); return None
    out = {}
    with ThreadPoolExecutor(6) as ex:
        for p in printings: out[p] = {c['card_id']: c for c in ex.map(lambda i: one(i, p), ids) if c}
    return out


class CardData:
    """Facts, prices, score and art for any card. Fetched from TCGdex the first time a card turns up (prices are kept 12 hours), in the background,
    so the camera never waits. The numbers and the score are worked out exactly as for the edited videos (tools/lookup.py)."""
    ORDER = {'1st': ('1st', 'unlimited', 'holo', 'normal'), 'unlimited': ('unlimited', 'holo', 'normal')}  # a card without a 1st Edition falls back to what it has

    def __init__(self, printing='1st'):
        import lookup
        self.lk, self.printing, self.have, self.busy, self.failed, self.lock, self.pool, self.tls = lookup, printing, {}, set(), {}, threading.Lock(), ThreadPoolExecutor(6), threading.local()
        sp = f'{ROOT}/config/steve_scores.json'; self.mine = json.load(open(sp)) if os.path.exists(sp) else {}; self.key = lookup.keys().get('PPT_API_KEY'); os.makedirs(f'{ALL}/art', exist_ok=True)

    def _get(self, url):  # one web request on a kept-open connection (a fresh connection costs half a second)
        u = urllib.parse.urlparse(url); cons = self.tls.__dict__.setdefault('cons', {})
        for _ in (0, 1):
            try:
                if u.netloc not in cons: cons[u.netloc] = http.client.HTTPSConnection(u.netloc, timeout=15, context=self.lk.TLS)
                cons[u.netloc].request('GET', u.path, headers={'User-Agent': 'card-graphics/1.0'}); r = cons[u.netloc].getresponse(); b = r.read()
                if r.status == 200: return b
                if r.status in (400, 401, 403, 404): return None
                raise IOError(r.status)
            except Exception:
                try: cons.pop(u.netloc).close()
                except Exception: pass
        return None

    def _json(self, key, url, max_age):
        p = f'{self.lk.CACHE}/{key}.json'
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < max_age: return json.load(open(p))
        b = self._get(url)
        if b: d = json.loads(b); json.dump(d, open(p + '.part', 'w')); os.replace(p + '.part', p); return d
        return json.load(open(p)) if os.path.exists(p) else None  # no internet: the last saved price beats no slab

    def _build(self, cid, printing):
        lk = self.lk; card = self._json(f'card_{cid}', f'https://api.tcgdex.net/v2/en/cards/{urllib.parse.quote(cid)}', 12 * 3600)
        if not card: return False
        st = self._json(f"set_{card['set']['id']}", f"https://api.tcgdex.net/v2/en/sets/{urllib.parse.quote(card['set']['id'])}", 30 * 86400) or {}
        card['_release'] = st.get('releaseDate'); p, raw = 'normal', None
        for q in self.ORDER[printing]:
            r = lk.raw_price(card, q)
            if r: raw = r; break
        if raw:  # the label follows the price actually found: only cards that exist as 1st Edition are called 1st Edition or unlimited
            k = raw['key']; tp = (card.get('pricing') or {}).get('tcgplayer') or {}; both = any(x.startswith('1st-edition') for x in tp)
            p = '1st' if k.startswith('1st-edition') else 'unlimited' if both or k.startswith('unlimited') else 'reverse' if 'reverse' in k else 'holo' if 'holo' in k else 'normal'
        else:  # no ungraded price at all: say what the card is known to be, so its checked graded prices are still found
            tp = (card.get('pricing') or {}).get('tcgplayer') or {}; v = card.get('variants') or {}
            p = printing if any(x.startswith('1st-edition') for x in tp) else 'holo' if v.get('holo') and not v.get('normal') else 'normal'
        rar = lk.rarity_name(card, raw and raw['key']); gp, one = p, lk.first_edition(cid)
        if one and printing == '1st': raw, p, gp = one['raw'], '1st', '1st'  # Base Set: the feed only has the unlimited price, which must never stand in for the 1st Edition one
        elif one: p = 'unlimited'  # its graded prices stay filed under the feed's own word (gp)
        gr = lk.graded(cid, gp, raw and raw['product'], self.key); auto, parts = lk.score(card, raw and raw['usd'], p, rar); mine = self.mine.get(cid)
        if raw and gr: gr = {g: v for g, v in gr.items() if v['usd'] >= .6 * raw['usd']}  # a graded price far below the raw price is a mismatched record, not a bargain: leave it off
        if raw and gr.get('psa10', {}).get('source') == 'PokeTrace' and gr['psa10']['usd'] < 1.5 * raw['usd']: gr = {g: v for g, v in gr.items() if g != 'psa10'}  # the public list is rougher: be stricter with it
        art = f'{ROOT}/cache/art_{cid}.png'  # the big picture for the slab: already there for sets used in edited videos, else fetched now (about 90 KB)
        if not os.path.exists(art):
            art = f'{ALL}/art/{_safe(cid)}.webp'
            if not os.path.exists(art) and card.get('image'):
                b = self._get(card['image'] + '/high.webp')
                if b and b[:4] == b'RIFF': open(art + '.part', 'wb').write(b); os.replace(art + '.part', art)
            if not os.path.exists(art): art = None
        return dict(card_id=cid, printing=p, name=card['name'], number=card['localId'], set_total=(card['set'].get('cardCount') or {}).get('official'), set=card['set']['name'], year=(st.get('releaseDate') or '')[:4],
                    rarity=rar, raw=raw, graded=gr, score_auto=auto, score=mine or auto, score_by='steve' if mine else 'auto', art=art)

    def get(self, cid, printing=None):
        """The card's facts, None while they are still loading (it starts loading them), False when there are none."""
        k = (cid, printing or self.printing); c = self.have.get(k)
        if c is None or (c is False and time.time() - self.failed.get(k, 0) > 60): self.want(cid, k[1])
        return c

    def want(self, cid, printing=None):
        k = (cid, printing or self.printing)
        with self.lock:
            if k in self.busy or self.have.get(k): return
            self.busy.add(k)
        self.pool.submit(self._run, k)

    def _run(self, k):
        try: c = self._build(*k)
        except Exception as e: print(f'  no data for {k[0]}: {e}', flush=True); c = False
        if c is False: self.failed[k] = time.time()
        self.have[k] = c; self.busy.discard(k)


class Matcher:
    """Names the cards in one frame: the method of tools/scan.py plus the picture check of tools/events.py."""
    def __init__(self, sets, threads=0):
        cv2.setNumThreads(threads or cv2.getNumberOfCPUs())
        self.d, self.k, self.ci, self.ids, self.names = load(sets)
        self.fl = cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=40)); self.fl.add([self.d]); self.fl.train()
        self.sift = cv2.SIFT_create(nfeatures=2500, contrastThreshold=0.025)
        self.box = np.float32([[0, 0], [420, 0], [420, 578], [0, 578]]).reshape(-1, 1, 2); self.art = {}

    @staticmethod
    def _win(im):
        w = cv2.GaussianBlur(im, (0, 0), 2)[34:142, 24:186].astype(np.float32); return w - w.mean((0, 1))

    def _art(self, f, cid, q):
        """Does the picture itself agree? Shared frames and gym-leader icons can't fool it."""
        if cid not in self.art: self.art[cid] = self._win(cv2.resize(cv2.imread(f'{ROOT}/cache/art_{cid}.png'), (210, 289), interpolation=cv2.INTER_AREA))
        x = self._win(cv2.warpPerspective(f, cv2.getPerspectiveTransform(np.float32(q), np.float32([[0, 0], [210, 0], [210, 289], [0, 289]])), (210, 289))); y = self.art[cid]
        return float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-6))

    def look(self, f):
        """BGR frame -> sightings: one dict per card found (id, match strength, size, picture check, corners)."""
        H, W = f.shape[:2]; small = cv2.resize(f, (480, 270), interpolation=cv2.INTER_AREA)
        m = cv2.morphologyEx(cv2.inRange(cv2.cvtColor(small, cv2.COLOR_BGR2HSV), (19, 120, 130), (35, 255, 255)), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))  # yellow card borders
        st = [x for x in cv2.connectedComponentsWithStats(cv2.dilate(m, np.ones((9, 9), np.uint8)))[2][1:] if x[4] > 250]
        if not st: return []
        qx, qy, p = W / 480, H / 270, 12
        x0, y0 = int(max(0, min(x[0] for x in st) - p) * qx), int(max(0, min(x[1] for x in st) - p) * qy)
        x1, y1 = int(min(480, max(x[0] + x[2] for x in st) + p) * qx), int(min(270, max(x[1] + x[3] for x in st) + p) * qy)
        g = cv2.cvtColor(f[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY); z = min(1.0, 1000 / max(g.shape))
        if z < 1: g = cv2.resize(g, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
        kp, de = self.sift.detectAndCompute(g, None)
        if de is None or len(kp) < 12: return []
        de = np.sqrt(de / (de.sum(1, keepdims=True) + 1e-7)).astype(np.float32); by = {}; out = []
        for mm in self.fl.knnMatch(de, k=2):
            if len(mm) == 2 and mm[0].distance < .78 * mm[1].distance: by.setdefault(int(self.ci[mm[0].trainIdx]), []).append(mm[0])
        for c, ms in by.items():
            if len(ms) < 8: continue
            M, inl = cv2.findHomography(self.k[[x.trainIdx for x in ms]].reshape(-1, 1, 2), np.float32([kp[x.queryIdx].pt for x in ms]).reshape(-1, 1, 2), cv2.RANSAC, 6)
            if M is None or inl.sum() < 8: continue
            q = cv2.perspectiveTransform(self.box, M).reshape(4, 2) / z + [x0, y0]; a = good_quad(q.astype(np.float32), W, H)
            if not a: continue
            cid = str(self.ids[c]); out.append(dict(id=cid, inl=int(inl.sum()), votes=len(ms), area=round(float(a) / (W * H), 4), art=round(self._art(f, cid, q), 2), q=[[round(float(v)) for v in xy] for xy in q]))
        return out


class AllMatcher:
    """Names cards from the whole English catalog. A frame first votes for a short list of likely cards (index_all.py),
    then each likely card is checked the careful way: matching points, a sane card outline, and the picture itself."""
    BOX = np.float32([[0, 0], [245, 0], [245, 337], [0, 337]]).reshape(-1, 1, 2)

    def __init__(self, focus=(), only=False, threads=0, top=40, gate='auto', min_art=.3, soft=3, checks=32, cut=.25, ratio=.8):
        cv2.setNumThreads(threads or cv2.getNumberOfCPUs()); I = f'{ALL}/index'
        self.cards = json.load(open(f'{I}/cards.json')); self.ids = [c['id'] for c in self.cards]; self.at = {c: i for i, c in enumerate(self.ids)}
        z = np.load(f'{I}/inv.npz'); self.ptr, self.pcard, self.idf = z['ptr'], z['card'], z['idf']; self.long = np.diff(self.ptr) > 300
        self.vocab = np.load(f'{I}/vocab.npy').astype(np.float32) / 255; self.fl = cv2.flann_Index(self.vocab, dict(algorithm=1, trees=8))
        self.sift = cv2.SIFT_create(nfeatures=2500, contrastThreshold=0.025)
        self.cdesc, self.ckp, self.cn = np.load(f'{I}/check_desc.npy', mmap_mode='r'), np.load(f'{I}/check_kp.npy').astype(np.float32), z['cnt']
        self.art, self.sticky, self.top, self.gate, self.min_art, self.soft, self.checks, self.cut = OrderedDict(), {}, top, gate, min_art, soft, checks, cut; self.artlock = threading.Lock()
        self.ms, self.n, self.live, self.ratio = {}, 0, {}, ratio; self.set_focus(focus, only)

    def set_focus(self, sets, only=False):
        """Sets being opened right now: their cards win when a picture exists in several sets (reprints, energy cards).
        only=True names cards from these sets and no others, which rules out look-alikes from the rest of the catalog."""
        self.focus = set(sets); self.isfocus = np.array([c['set'] in self.focus for c in self.cards]); self.only = bool(only and self.focus)

    def view(self, focus=(), only=False, gate=None):
        """A second pair of eyes on the same index (a phone, next to the stream camera): its own memory of what it just saw
        and its own sets in focus. It shares the big tables, so it costs almost no memory. Views may look at the same moment."""
        v = copy.copy(self); v.sift = cv2.SIFT_create(nfeatures=2500, contrastThreshold=0.025); v.sticky, v.live, v.n, v.ms = {}, {}, 0, {}
        if gate: v.gate = gate
        v.set_focus(focus, only); return v

    def _feat(self, i):  # one card's strongest matching points, read from the index file
        n = int(self.cn[i]); return (self.ckp[i, :n], np.asarray(self.cdesc[i, :n], np.float32) / 255) if n >= 8 else None

    def _artcheck(self, f, i, q):
        y = self.art.get(i)
        if y is None:
            y = art_window(cv2.resize(cv2.imread(img_path(self.cards[i])), (210, 289), interpolation=cv2.INTER_AREA))
            with self.artlock:  # the stream camera and phones share this small memory of card pictures
                self.art[i] = y
                if len(self.art) > 300: self.art.popitem(last=False)
        x = art_window(cv2.warpPerspective(f, cv2.getPerspectiveTransform(np.float32(q), np.float32([[0, 0], [210, 0], [210, 289], [0, 289]])), (210, 289)))
        return float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-6))

    def shortlist(self, de):
        """Vote: every pattern in the frame names the cards that contain a similar pattern; rare patterns count more."""
        idx, dist = self.fl.knnSearch(de, self.soft, params=dict(checks=self.checks))
        w = (np.exp(-(dist - dist[:, :1]) / .05) * self.idf[idx]).ravel(); words = idx.ravel()
        keep = ~self.long[words]; words, w = words[keep], w[keep]  # a pattern found on hundreds of cards (borders, symbols) says nothing
        st, ln = self.ptr[words], self.ptr[words + 1] - self.ptr[words]; tot = int(ln.sum())
        if not tot: return [], None
        pos = np.repeat(st - np.cumsum(ln) + ln, ln) + np.arange(tot)
        score = np.bincount(self.pcard[pos], weights=np.repeat(w, ln), minlength=len(self.ids))
        if self.only: score = score * self.isfocus
        elif self.focus: score[self.isfocus] *= 1.5
        top = np.argpartition(score, -self.top)[-self.top:]; top = top[np.argsort(-score[top])]
        return [int(i) for i in top if score[i] > self.cut * score[top[0]] and score[i] > 0], score

    def verify(self, i, f, de, pts, z, x0, y0):
        ft = self._feat(i); H, W = f.shape[:2]
        if ft is None: return None
        kc, dc = ft; sim = dc @ de.T; rows = np.arange(len(dc)); j = sim.argmax(1); s1 = sim[rows, j]; sim[rows, j] = -1; s2 = sim.max(1)
        ok = np.flatnonzero(np.sqrt(np.maximum(2 - 2 * s1, 0)) < self.ratio * np.sqrt(np.maximum(2 - 2 * s2, 1e-9)))  # clearly the best match, not one of several look-alikes
        if len(ok) < 8: return None
        ok = ok[np.argsort(-s1[ok])]; _, first = np.unique(j[ok], return_index=True); a = ok[first]; b = j[a]  # one frame point per card point
        if len(a) < 8: return None
        M, inl = cv2.findHomography(kc[a].reshape(-1, 1, 2), pts[b].reshape(-1, 1, 2), cv2.RANSAC, 6)
        if M is None or inl.sum() < 8: return None
        q = cv2.perspectiveTransform(self.BOX, M).reshape(4, 2) / z + [x0, y0]; ar = good_quad(q.astype(np.float32), W, H)
        if not ar: return None
        art = self._artcheck(f, i, q)
        if art < (.6 if 'Energy' in self.cards[i]['name'] else self.min_art): return None  # energy cards all share one layout: their picture has to agree more
        return dict(id=self.ids[i], name=self.cards[i]['name'], inl=int(inl.sum()), votes=len(a), area=round(float(ar) / (W * H), 4), art=round(art, 2), q=[[round(float(v)) for v in xy] for xy in q])

    def look(self, f):
        """BGR frame -> sightings, the same shape Matcher.look gives, plus 'name' and 'alts': other cards with the same picture."""
        t0 = time.perf_counter(); r = (0, 0, f.shape[1], f.shape[0]) if self.gate == 'off' else card_region(f, self.gate)  # 'off': a phone picture is small, read all of it
        if r is None: return []
        x0, y0, x1, y1 = r; g = cv2.cvtColor(f[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY); z = min(1.0, 1000 / max(g.shape))
        if z < 1: g = cv2.resize(g, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
        kp, de = self.sift.detectAndCompute(g, None)
        if de is None or len(kp) < 12: return []
        de = rootsift(de); pts = np.float32([k.pt for k in kp]); t1 = time.perf_counter()
        cand, self.last_score = self.shortlist(de); t2 = time.perf_counter(); self.n += 1
        held = [i for i, n in self.live.items() if self.n - n <= 8 and (not self.only or self.isfocus[i])]  # cards seen in the last few frames are checked again first, short list or not
        found = [s for s in (self.verify(i, f, de, pts, z, x0, y0) for i in held + [i for i in cand if i not in held]) if s]; t3 = time.perf_counter()
        for s in found: self.live[self.at[s['id']]] = self.n
        if len(self.live) > 200: self.live = {i: n for i, n in self.live.items() if self.n - n <= 8}
        self.ms = dict(sift=(t1 - t0) * 1000, vote=(t2 - t1) * 1000, check=(t3 - t2) * 1000, checked=len(held) + len(cand))
        return self.settle(found, f.shape[1] * f.shape[0])

    def settle(self, found, px):
        """One answer per physical card. The same picture can exist in several sets: prefer the set in focus, then the answer given a moment ago."""
        found.sort(key=lambda s: -s['inl']); groups = []; now = self.n
        for s in found:
            c = np.mean(s['q'], 0); g = next((g for g in groups if np.linalg.norm(np.mean(g[0]['q'], 0) - c) < .35 * np.sqrt(g[0]['area'] * px)), None)
            g.append(s) if g else groups.append([s])
        out = []
        for g in groups:
            near = [s for s in g if s['inl'] >= .6 * g[0]['inl']]; best = max(s['art'] for s in near)
            near = [s for s in near if s['art'] >= best - .12]; ids = {s['id'] for s in near}  # a clearly better picture match beats more matching points
            pick = next((s for s in near if self.cards[self.at[s['id']]]['set'] in self.focus), None)
            if pick is None: pick = next((s for s in near if self.sticky.get(s['id'], -99) > now - 20), None)
            pick = pick or near[0]; self.sticky[pick['id']] = now
            out.append({**pick, 'alts': sorted(ids - {pick['id']})})
        if len(self.sticky) > 500: self.sticky = {k: v for k, v in self.sticky.items() if v > now - 20}
        return out


class Director:
    """Decides when a slab goes on, on which side, and when it leaves. Give it sightings with a steady clock in seconds.
    The feel matches the edited videos (tools/schedule.py): 2.6 s on screen, 3.2 s for a big card, shorter when the next card arrives."""
    FULL, BIG, MIN, FLOOR, SWAP, EXIT = 2.6, 3.2, 1.25, 1.1, .30, .34
    ZONE = {'left': (50, 720), 'right': (1200, 1870)}  # where the slab sits on a 1920x1080 picture

    def __init__(self, cards=None, ready=None, score=None, W=1920, H=1080, **over):
        """cards: {card_id: card} when every card's facts are known up front. Otherwise give ready(card_id) -> True (show it), False (never: no data, or too cheap),
        None (its facts are still loading: ask again next frame), and score(card_id)."""
        self.ready = ready or (lambda c: c in cards); self.score = score or (lambda c: cards[c]['score']); self.W, self.H, self.auto = W, H, True
        self.p = dict(min_area=.011, max_area=.6, min_art=.45, strong=20, strong_art=0, pair_gap=.5, pair_sum=0, repeat=30, back=5, share=.5, run_gap=1.5, max_wait=2.0); self.p.update(over)
        self.seen, self.run, self.big, self.prepped = {}, {}, {}, {}
        self.cur, self.queue, self.side, self.n, self.log = None, [], 'left', 0, []

    def frame(self, t, sightings):
        """One processed frame. Returns commands: ('prep', card_id), ('show', event), ('dur', event_id, seconds), ('skip', card_id)."""
        p, out = self.p, []
        good = sorted((s for s in sightings if p['min_area'] <= s['area'] < p['max_area'] and s['art'] >= p['min_art']), key=lambda s: -self.prominence(s))
        for n, s in enumerate(good):  # the most prominent card first: the slab is for the card being shown, not for one behind it or on the table
            main = n == 0 or self.prominence(s) >= p['share'] * self.prominence(good[0])  # about as prominent as the first: a card sliding off as the next appears, or a spread
            cid = s['id']; key = s.get('name') or cid; prev = self.seen.get(key); self.seen[key] = (t, s['inl'])  # by name: the same picture exists in several sets
            r = self.run.get(key); again = False  # again: the same card back in view, so its slab may return but it is not a new pull
            if r:
                if t - r['end'] <= p['run_gap']:
                    if r['pull'] == r['end']: r['pull'] = t  # 'pull': when the showing that was counted last had the card in view
                    r['end'] = t; r['area'] = max(r['area'], s['area']); continue  # still the showing that has its slab
                if t - r['end'] < p['back'] and s['area'] < r['area'] * 2.5: r['end'] = t; continue  # lost for a moment, had its slab: not a return
                again = t - r['pull'] < p['repeat']
                if s['area'] < .03 and self.big[key] > s['area'] * 1.8: continue  # already had its moment, now lying small on the table
                if again and (n or self.cur or self.queue): continue  # a new card's slab always goes first; this one gets its turn if it is still in view
            pair = prev is not None and t - prev[0] <= p['pair_gap'] and prev[1] + s['inl'] >= p['pair_sum']
            ok = self.ready(cid) if self.auto else False
            if ok is None or not ((s['inl'] >= p['strong'] and s['art'] >= p['strong_art']) or pair):  # not sure yet, or its facts are still loading: get them ready meanwhile
                if t - self.prepped.get(cid, -99) > (1 if ok is None else 5): self.prepped[cid] = t; out.append(('prep', cid))
            elif not main or (n and self.queue): continue  # not now: it gets its slab, and is counted, once it is the card being shown (or, in a spread, when its turn comes)
            elif ok: out += self._confirm(t, s, again)
            elif self.auto: self.run[key] = dict(end=t, area=s['area'], pull=r['pull'] if again else t); self.big[key] = max(self.big.get(key, 0), s['area']); self.log.append(('skipped', cid)); out += [] if again else [('skip', cid)]  # no slab (too cheap, or no data), but it was pulled
        return out + self.tick(t)

    def not_counted(self, e):
        """The tally already had this card in this pack: a look back, not a pull. A second copy in the next pack must still count, so the clock goes back to the real pull."""
        if e.get('was') and e['was'][0] in self.run: self.run[e['was'][0]]['pull'] = e['was'][1]

    def prominence(self, s):
        """How much this card is the one being shown: its size, worth up to half less toward the edge of the picture."""
        if s.get('q') is None: return s['area']
        x, y = (sum(v[i] for v in s['q']) / len(s['q']) for i in (0, 1)); d = ((x / self.W - .5) ** 2 + (y / self.H - .5) ** 2) ** .5 / .7071
        return s['area'] * (1 - .5 * min(1, d))

    def manual(self, t, cid, name=None, side=None):
        """Show a card by hand (the control panel), right now: whatever is on leaves, anything waiting is dropped. side: 'left' or 'right' to choose where."""
        out = self.hide(t); self.cur = None
        if side in self.ZONE: self.side = side
        return out + self._confirm(t, dict(id=cid, name=name, q=None, area=1.0, inl=0)) + self.tick(t)

    def hide(self, t):
        """Take the slab off now and forget anything waiting."""
        self.queue.clear(); c = self.cur
        if c and t < c['start'] + c['dur'] - self.EXIT: c['dur'] = t + self.EXIT - c['start']; return [('dur', c['id'], c['dur'])]
        return []

    def _side(self, q):
        if q is None: return self.side
        kx, ky = 1920 / self.W, 1080 / self.H; xs, ys = [x[0] * kx for x in q], [x[1] * ky for x in q]
        x0, x1, y0, y1 = max(0, min(xs)), min(1920, max(xs)), max(0, min(ys)), min(1080, max(ys)); ar = max(1, (x1 - x0) * (y1 - y0))
        cv = {s: max(0, min(x1, z[1]) - max(x0, z[0])) * max(0, min(y1, 870) - max(y0, 190)) / ar for s, z in self.ZONE.items()}
        other = 'right' if self.side == 'left' else 'left'
        if cv[self.side] > .08 and cv[other] < cv[self.side] - .05: self.side = other  # don't sit on top of the real card
        return self.side

    def _confirm(self, t, s, again=False):
        cid, out = s['id'], []; key = s.get('name') or cid; self.n += 1
        e = dict(id=self.n, card_id=cid, side=self._side(s['q']), t_confirm=t, area=s['area'], inl=s['inl'], dur=self.BIG if (self.score(cid) or 0) >= 6 else self.FULL)
        if again: e['again'] = True  # the helper shows it without counting it
        elif key in self.run: e['was'] = (key, self.run[key]['pull'])
        self.run[key] = dict(end=t, area=s['area'], pull=self.run[key]['pull'] if again else t); self.big[key] = max(self.big.get(key, 0), s['area'])
        last = self.queue[-1] if self.queue else self.cur
        if last is None or t >= last['start'] + last['dur'] - self.SWAP: e['start'] = t
        else:  # a slab is on: let it have its minimum, then swap
            end = max(last['start'] + (self.FLOOR if last['late'] > .4 else self.MIN), t + self.EXIT)
            if end < last['start'] + last['dur']:
                last['dur'] = end - last['start']
                if last is self.cur: out.append(('dur', last['id'], last['dur']))
            e['start'] = max(t, last['start'] + last['dur'] - self.SWAP)
        e['late'] = e['start'] - t; self.queue.append(e)
        return out

    def tick(self, t):
        """Call often (also between frames): starts queued slabs on time."""
        out = []
        while self.queue and t >= self.queue[0]['start']:
            e = self.queue.pop(0)
            if t - e['t_confirm'] > self.p['max_wait']: self.log.append(('dropped_stale', e)); continue  # the stream has moved on
            self.cur = e; self.log.append(('show', e)); out.append(('show', e))
        if self.cur and t >= self.cur['start'] + self.cur['dur']: self.cur = None
        return out
