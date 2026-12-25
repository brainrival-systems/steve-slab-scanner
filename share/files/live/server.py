"""The live helper. It takes pictures of the card camera from OBS, asks the hosted engine which card is in them, and tells the overlay page to show its slab.
usage: python live/server.py [--demo] [--port 8765] [--source "OBS source name"] [--printing 1st|unlimited] [--new-session]
  Overlay for OBS (a Browser Source):  http://127.0.0.1:8765/overlay
  Control panel (browser or OBS dock): http://127.0.0.1:8765/panel
Both pages answer only on this computer. Camera pictures go to the engine set in config/engine.env, and nowhere else."""
import argparse, asyncio, json, os, statistics as st, sys, threading, time
from collections import deque
from contextlib import asynccontextmanager
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
import uvicorn
from engine import connect
from obs import OBS, Refused
from session import Session, INFO
from slabs import Director

ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int, default=8765); ap.add_argument('--demo', action='store_true', help='sample cards come up by themselves; no engine needed')
ap.add_argument('--settings', default=f'{HERE}/settings.json', help='where the control panel choices are remembered'); ap.add_argument('--session', default=f'{HERE}/session.json', help='where the tally of the stream so far is kept')
ap.add_argument('--new-session', action='store_true', help='start with an empty tally'); ap.add_argument('--source'); ap.add_argument('--printing', choices=['1st', 'unlimited'])
A = ap.parse_args()
NOSTORE = {'Cache-Control': 'no-store'}; SHOWN = ('name', 'year', 'set', 'printing', 'rarity', 'number', 'set_total', 'score', 'raw', 'graded')
CAMERAS = ('av_capture', 'macos-avcapture', 'dshow_input', 'v4l2_input', 'ffmpeg_source', 'vlc_source', 'syphon', 'decklink', 'ndi')  # picked by itself when no source is chosen in the panel
BUSY, IDLE = 4, 2  # most pictures a second sent to the engine: while cards are about, and when nothing is


class Live:
    def __init__(self):
        self.S = dict(auto=True, min_usd=0.0, printing='1st', focus=[], only=True, source='')  # the control panel's choices
        if os.path.exists(A.settings): self.S.update({k: v for k, v in json.load(open(A.settings)).items() if k in self.S})
        if A.source is not None: self.S['source'] = A.source
        if A.printing: self.S['printing'] = A.printing
        self.e = connect(A.demo); self.e.printing = self.S['printing']; self.setids = {s['id'] for s in self.e.sets}; self.S['focus'] = [s for s in self.S['focus'] if s in self.setids]; self.e.want(self.e.warm)
        self.lock, self.cv, self.latest, self.loop, self.d = threading.Lock(), threading.Condition(), None, None, self.director()
        self.overlays, self.t0, self.seen, self.last_card, self.trouble = set(), time.time(), {}, 0.0, ''; self.sess = Session(A.session, fresh=A.new_session)
        self.obs = OBS(); self.cam = dict(on=True, connected=False, error='', sources=[], scene='', canvas=None, source='')
        self.n_in = self.n_read = 0; self.ms, self.stamps, self.shows, self.byid = deque(maxlen=300), deque(maxlen=300), deque(maxlen=40), {}
        os.makedirs(f'{HERE}/logs', exist_ok=True); self.logf = open(f"{HERE}/logs/{time.strftime('%Y-%m-%d_%H%M%S')}.jsonl", 'a', encoding='utf-8')
        for f in (self.work, self.watch_obs) + ((self.demo,) if self.e.demo else ()): threading.Thread(target=f, daemon=True).start()

    def log(self, **k): self.logf.write(json.dumps(dict(t=round(time.time(), 3), **k)) + '\n'); self.logf.flush()
    def save(self): json.dump(self.S, open(A.settings, 'w'), indent=1)
    def director(self): d = Director(self.ready, self.score); d.auto = self.S['auto']; return d

    def ready(self, cid):  # may this card get a slab? None: its facts are still loading
        c = self.e.get(cid)
        if not c: return c
        return not (self.S['min_usd'] and c['raw'] and c['raw']['usd'] < self.S['min_usd'])

    def facts(self, cid): return self.e.have.get((cid, self.e.printing))
    def score(self, cid): c = self.facts(cid); return c['score'] if c else None
    def hint(self): f = self.S['focus']; return (next((s['name'] for s in self.e.sets if s['id'] == f[0]), ''), '') if len(f) == 1 else ('', '')  # the pack plate before the first card

    async def cast(self, m):
        for w in list(self.overlays):
            try: await w.send_text(json.dumps(m))
            except Exception: self.overlays.discard(w)
    async def push_session(self, after=0): await self.cast(dict(self.sess.state(self.hint()), after=after))
    def later(self, job): asyncio.run_coroutine_threadsafe(job, self.loop)

    def take(self, cards, size=(1920, 1080), cap=None):
        """The cards the engine found in one picture."""
        now = time.time()
        with self.lock:
            self.d.W, self.d.H = size; cmds = self.d.frame(now, cards)
            for e in self.d.queue + [x[1] for x in cmds if x[0] == 'show']: e.setdefault('cap', cap or now)
        if cards: self.last_card = now
        self.seen = {**{k: v for k, v in self.seen.items() if now - v[0] < 5}, **{x['id']: (now, x) for x in cards}}; self.n_read += 1; self.stamps.append(now)
        if cmds and self.loop: self.later(self.send(cmds))

    def work(self):
        while True:
            with self.cv:
                while self.latest is None: self.cv.wait()
                cap, jpg = self.latest; self.latest = None
            t = time.perf_counter()
            try: cards, size = self.e.look(jpg, self.S['printing'], self.S['focus'], self.S['only']); self.trouble = ''
            except Exception as e:  # no internet, or the engine is busy: say so in the panel and keep trying
                if not self.trouble: self.log(ev='engine_off', why=type(e).__name__)
                self.trouble = 'The card engine is not answering. Trying again.'; time.sleep(.5); continue
            self.ms.append((time.perf_counter() - t) * 1000); self.take(cards, size, cap)

    def demo(self):
        """Demo mode: the sample cards come up one after another."""
        while not self.loop or not self.overlays: time.sleep(.3)
        time.sleep(2)
        while True:
            for cid, m in list(self.e.meta.items()):
                t = time.time()
                while self.e.get(cid) is None and time.time() - t < 20: time.sleep(.1)
                for _ in range(4): self.take([dict(id=cid, name=m['name'], q=None, area=.1, match=40, ok=True, alts=[])]); time.sleep(.3)
                time.sleep(4)
            time.sleep(30)

    def watch_obs(self):
        """Keeps a connection to OBS and takes pictures of the chosen source."""
        o, cam, last, listed = self.obs, self.cam, 0.0, 0.0
        while True:
            try:
                if o.ws is None: o.open(); cam.update(connected=True, error=''); listed = 0; self.log(ev='obs_on')
                if time.time() - listed > 3:
                    v = o.call('GetVideoSettings'); cam.update(sources=o.sources(), scene=o.call('GetCurrentProgramScene').get('currentProgramSceneName', ''), canvas=[v['baseWidth'], v['baseHeight']]); listed = time.time()
                names = {s['name']: s['kind'] for s in cam['sources']}
                src = self.S['source'] if self.S['source'] in names else next((n for n, k in names.items() if any(k.startswith(x) for x in CAMERAS)), '')
                if src != cam['source']:
                    cam['source'] = src; self.log(ev='camera', source=src)
                    with self.lock: self.d = self.director()
                if not src or self.e.demo: time.sleep(.5); continue
                wait = last + 1 / (BUSY if time.time() - self.last_card < 2 else IDLE) - time.time()
                if wait > 0: time.sleep(wait)
                last = time.time(); jpg = o.shot(src); cam['error'] = ''; self.n_in += 1
                with self.cv: self.latest = (last, jpg); self.cv.notify()  # only the newest picture waiting is ever sent
            except Refused as e: cam.update(error=str(e)[:200]); time.sleep(.5)  # for example: the camera source is not in the scene that is live
            except Exception as e:
                if cam['connected']: self.log(ev='obs_off', why=str(e)[:200])
                cam.update(connected=False, error=str(e)[:200], source=''); o.close(); time.sleep(2)

    async def send(self, cmds):
        for c in cmds:
            if c[0] == 'prep': self.e.want(c[1]); continue
            if c[0] == 'skip':  # too cheap for a slab (the panel's minimum), but it was pulled: it still counts
                card = self.facts(c[1])
                if card and self.sess.add(card): self.log(ev='counted', card_id=c[1], name=card['name'], slab=False); await self.push_session()
                continue
            if c[0] == 'dur': await self.cast(dict(type='dur', id=c[1], dur=round(c[2], 3))); continue
            e = c[1]; card = self.facts(e['card_id']); now = time.time()
            if not card: continue
            by = 'auto' if e['match'] else 'hand'; counted = None if e.get('again') else self.sess.add(card, by, now)  # None: shown again, already in the tally
            row = dict(id=e['id'], card_id=e['card_id'], name=card['name'], set=card['set'], number=card['number'], printing=card['printing'], usd=card['raw'] and card['raw']['usd'], side=e['side'], dur=e['dur'], by=by, counted=bool(counted),
                       camera_to_send_ms=round((now - e.get('cap', now)) * 1000), at=now)
            self.shows.append(row); self.byid[e['id']] = now; self.log(ev='show', **row)
            await self.cast(dict(type='show', id=e['id'], side=e['side'], dur=e['dur'], card={**{k: card[k] for k in SHOWN}, 'art_uri': f"/art/{e['card_id']}"}))
            if counted: await self.push_session(after=.45)  # its numbers land with the slab

    async def ticker(self):
        n = 0
        while True:
            await asyncio.sleep(.02); n += 1
            with self.lock: cmds = self.d.tick(time.time())
            if cmds: await self.send(cmds)
            if n % 25 == 0 and self.sess.tick(): self.log(ev='pack', n=self.sess.S['pack'], why='pause'); await self.push_session()  # a long pause: the next pack

    def change(self, new):
        S = self.S
        with self.lock:
            if 'auto' in new: S['auto'] = bool(new['auto']); self.d.auto = S['auto']
            if 'min_usd' in new: S['min_usd'] = max(0.0, float(new['min_usd'] or 0))
            if new.get('printing') in ('1st', 'unlimited'): S['printing'] = self.e.printing = new['printing']
            if 'only' in new: S['only'] = bool(new['only'])
            if 'focus' in new: S['focus'] = [s for s in new['focus'] if s in self.setids]
            if 'source' in new: S['source'] = str(new['source'])[:200]
        self.save(); self.log(ev='settings', **{k: S[k] for k in new if k in S})


L = Live()

@asynccontextmanager
async def lifespan(_): L.loop = asyncio.get_running_loop(); t = asyncio.ensure_future(L.ticker()); yield; t.cancel()
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

def page(path): return lambda: FileResponse(path, headers=NOSTORE)
app.get('/overlay')(page(f'{HERE}/web/overlay.html')); app.get('/panel')(page(f'{HERE}/web/panel.html')); app.get('/graphic.html')(page(f'{HERE}/web/graphic.html'))

def picture(cid, big):
    p = (L.e.picture(cid, big) or L.e.picture(cid, not big)) if cid in L.e.meta or any(c['card_id'] == cid for c in L.sess.cards) else None
    if not p: raise HTTPException(404)
    return FileResponse(p, media_type='image/webp', headers={'Cache-Control': 'max-age=3600'})
@app.get('/art/{cid}')
def art(cid: str): return picture(cid, True)
@app.get('/thumb/{cid}')
def thumb(cid: str): return picture(cid, False)

def brief(cid): return L.e.meta[cid]

@app.get('/api/state')
def state():
    now = time.time(); r = [x for x in list(L.stamps) if now - x < 5]
    seen = [dict(brief(i), match=s['match'], alts=[brief(a) for a in s['alts'] if a in L.e.meta]) for i, (t, s) in sorted(L.seen.items(), key=lambda x: -x[1][1]['match']) if now - t < 1.5 and i in L.e.meta][:6]
    return JSONResponse(dict(settings=L.S, demo=L.e.demo, engine=L.trouble, cards=L.e.count, up_s=round(now - L.t0), obs=L.cam, overlays=len(L.overlays), pictures_in=L.n_in, pictures_read=L.n_read, read_per_s=round(len(r) / 5, 1),
                             read_ms=round(st.median(L.ms)) if L.ms else None, seen=seen, session=L.sess.panel(12), recent=[dict(r, ago=round(now - r['at'])) for r in list(L.shows)[-12:]][::-1]), headers=NOSTORE)

@app.get('/api/sets')
def sets(): return JSONResponse(L.e.sets)

@app.get('/api/search')
def search(q: str = ''):
    try: return JSONResponse(L.e.search(q, L.S['focus']))
    except Exception: raise HTTPException(503, 'The card engine is not answering')

def panel_only(req: Request):  # other web pages cannot send this header to us, so only our own panel can press buttons
    if req.headers.get('x-card-panel') != '1': raise HTTPException(403)

async def facts(cid):
    """A card's facts for a panel button, waiting a few seconds if they need fetching first."""
    if not isinstance(cid, str) or cid not in L.e.meta: raise HTTPException(404)
    for _ in range(160):
        c = L.e.get(cid)
        if c is not None: break
        await asyncio.sleep(.05)
    if not c: raise HTTPException(503, 'No price data for this card right now')
    return c

@app.post('/api/settings')
async def settings(req: Request): panel_only(req); L.change(await req.json()); return JSONResponse(L.S)

@app.post('/api/show')
async def show(req: Request):
    panel_only(req); b = await req.json(); cid = b.get('id'); c = await facts(cid)
    with L.lock:
        cmds = L.d.manual(time.time(), cid, c['name'], b.get('side'))
        if b.get('again'):  # show it once more, but it is already in the tally
            for e in L.d.queue + [x[1] for x in cmds if x[0] == 'show']:
                if e['card_id'] == cid: e['again'] = True
    await L.send(cmds); return JSONResponse(dict(ok=True, name=c['name']))

@app.get('/api/session')
def session_get(): return JSONResponse(L.sess.panel(), headers=NOSTORE)

@app.post('/api/session')
async def session_change(req: Request):
    """The stream info buttons: {layers:{pack,totals,strip,board}} {next_pack} {pack:n} {remove:n} {count:card_id, in_pack:n} {reset} and the names and numbers in session.INFO."""
    panel_only(req); b = await req.json(); s = L.sess
    if b.get('reset'): s.reset(); L.log(ev='tally_reset', why='panel')
    if 'layers' in b or any(k in b for k in INFO): s.change(b)
    if 'pack' in b: s.set_pack(b['pack'])
    if b.get('next_pack'): s.set_pack(s.S['pack'] + 1)
    if 'remove' in b: s.remove(int(b['remove']))
    if b.get('count'): c = await facts(b['count']); s.add(c, 'hand', pack=b.get('in_pack'), again=True); L.log(ev='counted', card_id=b['count'], name=c['name'], slab=False)  # a card the camera missed: count it without a slab
    await L.push_session(); return JSONResponse(s.panel(), headers=NOSTORE)

@app.post('/api/hide')
async def hide(req: Request):
    panel_only(req)
    with L.lock: cmds = L.d.hide(time.time())
    await L.send(cmds); return JSONResponse(dict(ok=True))

@app.post('/api/obs/add_overlay')
def add_overlay(req: Request):
    """Puts the overlay on top of the scene that is live in OBS right now. Only runs when you press the button in the panel."""
    panel_only(req); o, name = L.obs, 'Card overlay'
    try:
        v = o.call('GetVideoSettings'); W, H = v['baseWidth'], v['baseHeight']; scene = o.call('GetCurrentProgramScene')['currentProgramSceneName']
        want = {'url': f'http://127.0.0.1:{A.port}/overlay', 'width': W, 'height': H, 'fps_custom': True, 'fps': 60, 'css': '', 'shutdown': False}
        if any(i['sourceName'] == name for i in o.call('GetSceneItemList', sceneName=scene)['sceneItems']): return JSONResponse(dict(ok=True, msg=f'"{name}" is already in the scene "{scene}".'))
        if any(i['inputName'] == name for i in o.call('GetInputList')['inputs']): o.call('SetInputSettings', inputName=name, inputSettings=want, overlay=True); o.call('CreateSceneItem', sceneName=scene, sourceName=name)
        else: o.call('CreateInput', sceneName=scene, inputName=name, inputKind='browser_source', inputSettings=want, sceneItemEnabled=True)
        return JSONResponse(dict(ok=True, msg=f'Added "{name}" ({W}x{H}) on top of the scene "{scene}".'))
    except Exception as e: raise HTTPException(503, f'OBS did not accept it: {e}')

@app.websocket('/ws/overlay')
async def overlay(ws: WebSocket):
    await ws.accept(); L.overlays.add(ws); L.log(ev='overlay_on', n=len(L.overlays))
    try:
        await ws.send_text(json.dumps(L.sess.state(L.hint())))
        for _ in range(200):  # the page draws one slab, too faint to see, so its first real slab is not slow
            top = L.e.get(L.e.warm)
            if top is not None: break
            await asyncio.sleep(.05)
        if top: await ws.send_text(json.dumps(dict(type='warm', card={**{k: top[k] for k in SHOWN}, 'art_uri': f'/art/{L.e.warm}'})))
        while True:
            m = json.loads(await ws.receive_text())
            if m.get('type') == 'shown' and m.get('id') in L.byid: L.log(ev='shown', id=m['id'], send_to_screen_ms=round(m['t'] - L.byid[m['id']] * 1000))
    except (WebSocketDisconnect, RuntimeError, ValueError): pass
    finally: L.overlays.discard(ws)

if __name__ == '__main__':
    print(f"ready{' (demo)' if L.e.demo else ''}.  Overlay for OBS: http://127.0.0.1:{A.port}/overlay   Control panel: http://127.0.0.1:{A.port}/panel", flush=True)
    uvicorn.run(app, host='127.0.0.1', port=A.port, log_level='warning')
