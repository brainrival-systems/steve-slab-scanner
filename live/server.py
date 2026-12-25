"""The live helper. It watches the card camera, names the card, and tells the overlay page in OBS to show its slab.
usage: python3 server.py [--port 8765] [--settings FILE] [--camera obs|page|none] [--focus gym1,gym2] [--source "OBS source name"] [--printing 1st|unlimited] [--phone]
  Overlay for OBS (a Browser Source):  http://127.0.0.1:8765/overlay
  Control panel (browser or OBS dock): http://127.0.0.1:8765/panel
  Phone app link and QR code:          http://127.0.0.1:8765/phone      (--phone switches the phone app on at start; see phone.py)
The same overlay page also draws the stream info layers (the pack being opened, the running total, the last pulls, the top pulls): see session.py.
The camera picture comes from OBS itself, through its WebSocket server, so whatever camera OBS shows is what the helper sees.
Nothing leaves this Mac except price and picture lookups at TCGdex. With the phone app on, phones on your own network can reach
port 8766 with the private link; everything else here answers only on this Mac."""
import argparse, asyncio, json, os, statistics as st, struct, sys, threading, time
from collections import deque
from contextlib import asynccontextmanager
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
import uvicorn
from core import AllMatcher, CardData, Director, img_path
from obs import OBS, Refused
from phone import Phone, art_file, qr_svg
from session import Session, INFO

ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int, default=8765); ap.add_argument('--settings', default=f'{HERE}/settings.json', help='where the control panel choices are remembered')
ap.add_argument('--camera', default='obs', choices=['obs', 'page', 'none'], help="obs: take the picture from an OBS source. page: only from the /camera test page. none: no stream camera (phone app only)")
ap.add_argument('--phone', action='store_true', help='switch the phone app on at start'); ap.add_argument('--phone-port', type=int, default=8766)
ap.add_argument('--focus'); ap.add_argument('--source'); ap.add_argument('--want', default='', help='part of a camera name: while no camera is chosen, take this one as soon as it is plugged in'); ap.add_argument('--printing', choices=['1st', 'unlimited'])
ap.add_argument('--feed', default=f'{HERE}/demo_feed.json', help='recorded video for the /camera test page')
ap.add_argument('--session', default=f'{HERE}/session.json', help='where the tally of the stream so far is kept'); ap.add_argument('--new-session', action='store_true', help='start with an empty tally')
ap.add_argument('--pack-marks', default='', help='for a test video as the camera: "seconds:pack,..." moments where a new pack starts, for example 0:1,34.5:2')
A = ap.parse_args()
NOSTORE = {'Cache-Control': 'no-store'}; SHOWN = ('name', 'year', 'set', 'printing', 'rarity', 'number', 'set_total', 'score', 'raw', 'graded')
MARKS = sorted((float(t), int(n)) for t, n in (x.split(':') for x in A.pack_marks.split(',') if x))
CAMERAS = ('av_capture', 'macos-avcapture', 'ffmpeg_source', 'vlc_source', 'syphon', 'decklink', 'ndi')  # picked by itself when you have not chosen a source in the panel

PICKS = ('macos-avcapture', 'av_capture')  # OBS camera sources whose camera can be changed from the panel


class Live:
    def __init__(self):
        self.S = dict(auto=True, min_usd=0.0, printing='1st', focus=[], only=True, source='')  # the control panel's choices
        if os.path.exists(A.settings): self.S.update({k: v for k, v in json.load(open(A.settings)).items() if k in self.S})
        if A.focus is not None: self.S['focus'] = [x for x in A.focus.split(',') if x]
        if A.source is not None: self.S['source'] = A.source
        if A.printing: self.S['printing'] = A.printing
        print('loading the card index ...', flush=True); self.m = AllMatcher(focus=self.S['focus'], only=self.S['only']); self.meta = {c['id']: c for c in self.m.cards}; sets = {}
        for c in self.m.cards: s = sets.setdefault(c['set'], dict(id=c['set'], name=c['set_name'], year=c['year'], cards=0)); s['cards'] += 1
        self.sets = sorted(sets.values(), key=lambda s: (s['year'], s['name']), reverse=True); self.S['focus'] = [s for s in self.S['focus'] if s in sets]; self.setids = set(sets)
        self.data = CardData(self.S['printing']); self.d = self.director(); self.preload()
        self.warm = next((c['id'] for c in self.m.cards if c['set'] in self.m.focus), 'gym1-14' if 'gym1-14' in self.meta else self.m.cards[0]['id']); self.data.want(self.warm)
        self.lock, self.cv, self.latest, self.loop = threading.Lock(), threading.Condition(), None, None
        self.overlays, self.feed, self.t0, self.seen, self.last_card = set(), None, time.time(), {}, 0.0
        self.sess = Session(A.session, fresh=A.new_session); self.last_media, self.mark = -1.0, -1
        self.obs = OBS(); self.cam = dict(on=A.camera == 'obs', connected=False, error='', sources=[], scene='', canvas=None, source='', media=False, device='', device_name='', devices=[], picks=False)
        self.n_in = self.n_read = 0; self.ms = deque(maxlen=300); self.stamps = deque(maxlen=300); self.shows = deque(maxlen=40); self.byid = {}
        os.makedirs(f'{HERE}/logs', exist_ok=True); self.logf = open(f"{HERE}/logs/{time.strftime('%Y-%m-%d_%H%M%S')}.jsonl", 'a')
        threading.Thread(target=self.work, daemon=True).start(); threading.Thread(target=self.watch_obs, daemon=True).start()

    def log(self, **k): self.logf.write(json.dumps(dict(t=round(time.time(), 3), **k)) + '\n'); self.logf.flush()
    def save(self): json.dump(self.S, open(A.settings, 'w'), indent=1)
    def director(self): d = Director(ready=self.ready, score=self.score, min_art=.6, strong_art=.7); d.auto = self.S['auto']; return d  # the picture itself has to agree clearly: cards of one set share their layout
    def preload(self):  # facts for the sets being opened are ready before the first card shows
        for c in self.m.cards:
            if c['set'] in self.m.focus: self.data.want(c['id'])

    def ready(self, cid):  # may this card get a slab? None: its facts are still loading
        c = self.data.get(cid)
        if not c: return c
        return not (self.S['min_usd'] and c['raw'] and c['raw']['usd'] < self.S['min_usd'])

    def score(self, cid): c = self.data.have.get((cid, self.data.printing)); return c['score'] if c else None

    def hint(self):  # what the pack plate says before the first card: the one set being opened, if one is chosen
        f = self.S['focus']; return (next((s['name'] for s in self.sets if s['id'] == f[0]), ''), '') if len(f) == 1 else ('', '')

    async def cast(self, m):
        for w in list(self.overlays):
            try: await w.send_text(json.dumps(m))
            except Exception: self.overlays.discard(w)

    async def push_session(self, after=0): await self.cast(dict(self.sess.state(self.hint()), after=after))

    def test_video(self, media):
        """The camera is a video file. When it starts over, so does the tally; and --pack-marks moves the pack on at the given moments."""
        moved = False
        if media + 3 < self.last_media: self.sess.reset(); self.mark = -1; moved = True; self.log(ev='tally_reset', why='the test video started over')
        self.last_media = media; i = sum(media >= t for t, _ in MARKS) - 1
        if i > self.mark: self.mark = i; self.sess.set_pack(MARKS[i][1]); moved = True; self.log(ev='pack', n=MARKS[i][1], why='mark', media=round(media, 2))
        if moved and self.loop: asyncio.run_coroutine_threadsafe(self.push_session(), self.loop)

    def search(self, q, focus=None):  # cards by name, set or number; the sets being opened come first
        words = [w for w in q.lower().replace("'", '').split() if w][:6]; foc = self.m.focus if focus is None else focus
        if not words: return []
        hit = [c for c in self.m.cards if all(w in (c['name'] + ' ' + c['set_name'] + ' ' + c['number']).lower().replace("'", '') for w in words)]
        hit.sort(key=lambda c: (c['set'] not in foc, not c['name'].lower().replace("'", '').startswith(words[0]), -int(c['year'] or 0) if c['set'] not in foc else 0, c['name']))
        return [dict(id=c['id'], name=c['name'], set=c['set_name'], number=c['number'], year=c['year']) for c in hit[:24]]

    def offer(self, jpg, cap, media=-1.0):  # a new camera picture; only the newest one waiting is ever read
        with self.cv: self.latest = ((cap, media), jpg); self.cv.notify()
        self.n_in += 1

    def work(self):
        while True:
            with self.cv:
                while self.latest is None: self.cv.wait()
                (cap, media), jpg = self.latest; self.latest = None
            c = time.perf_counter(); f = cv2.imdecode(np.frombuffer(jpg, np.uint8), 1)
            if f is None: continue
            s = self.m.look(f); now = time.time()
            with self.lock:
                self.d.W, self.d.H = f.shape[1], f.shape[0]; cmds = self.d.frame(now, s)
                for e in self.d.queue + [x[1] for x in cmds if x[0] == 'show']: e.setdefault('cap', cap); e.setdefault('media', media)
            if s: self.last_card = now
            if len(self.seen) > 300: self.seen = {k: v for k, v in self.seen.items() if now - v[0] < 5}
            for x in s:
                if x['art'] >= .6 and x['area'] >= .011: self.seen[x['id']] = (now, x)
            self.n_read += 1; self.ms.append((time.perf_counter() - c) * 1000); self.stamps.append(now)
            if cmds: asyncio.run_coroutine_threadsafe(self.send(cmds), self.loop)

    def look_cameras(self, src, kind):
        """For the panel's camera list. Only an OBS camera source has one (a scene or a video file does not)."""
        cam = self.cam
        if not kind.startswith(PICKS): cam.update(picks=False, device='', device_name='', devices=[]); return
        cid, name, all_ = self.obs.cameras(src); cam.update(picks=True, device=cid, device_name=name, devices=all_)
        want = next((d for d in all_ if A.want and A.want.lower() in d['name'].lower()), None)
        if want and not cid: self.pick_camera(want['id'])

    def pick_camera(self, cid):
        cam = self.cam; d = next(x for x in cam['devices'] if x['id'] == cid); self.obs.set_camera(cam['source'], d['id'], d['name']); cam.update(device=d['id'], device_name=d['name'], error='')
        self.log(ev='camera_picked', source=cam['source'], camera=d['name'])
        with self.lock: self.d = self.director()

    def watch_obs(self):
        """Keeps a connection to OBS and takes a picture of the chosen source: 15 times a second while cards are about, 8 when nothing is (easier on the Mac)."""
        o, cam, last, listed, looked = self.obs, self.cam, 0.0, 0.0, 0.0
        while True:
            if not cam['on']: time.sleep(1); continue
            try:
                if o.ws is None: o.open(); cam.update(connected=True, error=''); listed = 0; self.log(ev='obs_on')
                if time.time() - listed > 3:
                    v = o.call('GetVideoSettings'); cam.update(sources=o.sources(), scene=o.call('GetCurrentProgramScene').get('currentProgramSceneName', ''), canvas=[v['baseWidth'], v['baseHeight']]); listed = time.time()
                names = {s['name']: s['kind'] for s in cam['sources']}
                src = self.S['source'] if self.S['source'] in names else next((n for n, k in names.items() if any(k.startswith(x) for x in CAMERAS)), '')
                if src != cam['source']:
                    cam.update(source=src, media=names.get(src) in ('ffmpeg_source', 'vlc_source')); self.log(ev='camera', source=src)
                    with self.lock: self.d = self.director()
                    listed = 0  # its list of cameras, on the next turn
                if listed and time.time() - looked > 2: looked = time.time(); self.look_cameras(src, names.get(src, ''))
                if not src or (cam['picks'] and not cam['device']): time.sleep(.5); continue
                wait = last + 1 / (15 if time.time() - self.last_card < 2 else 8) - time.time()
                if wait > 0: time.sleep(wait)
                last = time.time(); jpg = o.shot(src)
                pos = o.call('GetMediaInputStatus', inputName=src).get('mediaCursor') if cam['media'] else None; media = pos / 1000 if isinstance(pos, (int, float)) else -1.0  # where a test video is, for scoring
                if media >= 0: self.test_video(media)
                self.offer(jpg, last * 1000, media); cam['error'] = ''
            except Refused as e:  # for example: the camera source is not in the scene that is live. Keep the connection and keep trying.
                cam.update(error=str(e)[:200]); time.sleep(.5)
            except Exception as e:
                if cam['connected']: self.log(ev='obs_off', why=str(e)[:200])
                cam.update(connected=False, error=str(e)[:200], source=''); o.close(); time.sleep(2)

    async def send(self, cmds):
        for c in cmds:
            if c[0] == 'prep': self.data.want(c[1]); continue
            if c[0] == 'skip':  # too cheap for a slab (the panel's minimum), but it was pulled: it still counts
                card = self.data.have.get((c[1], self.data.printing))
                if card and self.sess.add(card): self.log(ev='counted', card_id=c[1], name=card['name'], slab=False); await self.push_session()
                continue
            if c[0] == 'dur': m = dict(type='dur', id=c[1], dur=round(c[2], 3)); self.log(ev='dur', id=c[1], dur=round(c[2], 3)); await self.cast(m); continue
            e = c[1]; card = self.data.have.get((e['card_id'], self.data.printing)); now = time.time()
            if not card: continue
            by = 'hand' if e['inl'] == 0 else 'auto'; counted = None if e.get('again') else self.sess.add(card, by, now)  # None: shown again, already in the tally
            if not counted and not e.get('again'):
                with self.lock: self.d.not_counted(e)
            row = dict(id=e['id'], card_id=e['card_id'], name=card['name'], set=card['set'], number=card['number'], printing=card['printing'], usd=card['raw'] and card['raw']['usd'], side=e['side'], dur=e['dur'], media=round(e.get('media', -1), 3),
                       match=e['inl'], by=by, counted=bool(counted), seen_to_confirm_ms=round((e['t_confirm'] - e.get('cap', e['t_confirm'] * 1000) / 1000) * 1000), confirm_to_send_ms=round((now - e['t_confirm']) * 1000), at=now)
            self.shows.append(row); self.byid[e['id']] = (row, now); self.log(ev='show', **row)
            await self.cast(dict(type='show', id=e['id'], side=e['side'], dur=e['dur'], card={**{k: card[k] for k in SHOWN}, 'art_uri': f"/art/{e['card_id']}?v={'hi' if card['art'] else 'lo'}"}))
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
            if new.get('printing') in ('1st', 'unlimited'): S['printing'] = self.data.printing = new['printing']
            if 'only' in new: S['only'] = bool(new['only'])
            if 'focus' in new: S['focus'] = [s for s in new['focus'] if any(x['id'] == s for x in self.sets)]
            if 'focus' in new or 'only' in new: self.m.set_focus(S['focus'], S['only'])
            if 'source' in new: S['source'] = str(new['source'])[:200]
        self.preload(); self.save(); self.log(ev='settings', **{k: S[k] for k in new if k in S})


L = Live(); P = Phone(L, A.phone_port)

@asynccontextmanager
async def lifespan(_):
    L.loop = asyncio.get_running_loop(); t = asyncio.ensure_future(L.ticker()); yield; t.cancel()
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

def page(name): return lambda: FileResponse(f'{HERE}/web/{name}.html', headers=NOSTORE)
for _n in ('overlay', 'overlay_classic', 'camera', 'preview', 'panel'): app.get('/' + _n)(page(_n))
app.get('/phone')(page('phone_setup'))

@app.get('/graphic.html')
def graphic(): return FileResponse(f'{ROOT}/tools/graphic.html', headers=NOSTORE)  # the cream slab: edited videos, the phone app and /overlay_classic

@app.get('/slab.html')
def slab(): return FileResponse(f'{HERE}/web/slab.html', headers=NOSTORE)  # the dark slab of the stream overlay

@app.get('/fonts/{name}')
def font(name: str):
    if name not in ('geist-latin.woff2', 'geist-mono-latin.woff2'): raise HTTPException(404)
    return FileResponse(f'{HERE}/web/fonts/{name}', media_type='font/woff2', headers={'Cache-Control': 'max-age=86400'})

def picture(p):
    if not p or not os.path.exists(p): raise HTTPException(404)
    return FileResponse(p, media_type='image/png' if p.endswith('.png') else 'image/webp', headers={'Cache-Control': 'max-age=3600'})

@app.get('/art/{cid}')
def art(cid: str): return picture(art_file(L, cid))  # the big picture for the slab if we have it, else the small one

@app.get('/thumb/{cid}')
def thumb(cid: str):
    if cid not in L.meta: raise HTTPException(404)
    return picture(img_path(L.meta[cid]))

FEED = json.load(open(A.feed)) if os.path.exists(A.feed) else None
@app.get('/feed.json')
def feed(): return JSONResponse({**{k: v for k, v in (FEED or {}).items() if k != 'video'}, 'src': '/media/feed' if FEED else None}, headers=NOSTORE)

@app.get('/media/feed')
def media():
    if not FEED: raise HTTPException(404)
    return FileResponse(os.path.join(ROOT, FEED['video']), media_type='video/mp4')

def brief(cid):
    m = L.meta[cid]; return dict(id=cid, name=m['name'], set=m['set_name'], number=m['number'], year=m['year'])

@app.get('/api/state')
def state():
    now = time.time(); r = [x for x in L.stamps if now - x < 5]; cam = L.cam
    seen = [dict(brief(i), match=s['inl'], alts=[brief(a) for a in s.get('alts', []) if a in L.meta]) for i, (t, s) in sorted(L.seen.items(), key=lambda x: -x[1][1]['inl']) if now - t < 1.5 and i in L.meta][:6]
    return JSONResponse(dict(settings=L.S, cards=len(L.meta), up_s=round(now - L.t0), camera=A.camera, phone={k: v for k, v in P.status().items() if k in ('on', 'error', 'phones')}, obs={k: cam[k] for k in ('on', 'connected', 'error', 'sources', 'scene', 'canvas', 'source', 'device', 'device_name', 'devices', 'picks')}, feed='obs' if cam['source'] else 'page' if L.feed is not None else '',
                             overlays=len(L.overlays), frames_in=L.n_in, frames_read=L.n_read, read_per_s=round(len(r) / 5, 1), read_ms=round(st.median(L.ms)) if L.ms else None, slabs=len(L.byid), seen=seen, session=L.sess.panel(12),
                             recent=[dict(r, ago=round(now - r['at'])) for r in list(L.shows)[-12:]][::-1]), headers=NOSTORE)

@app.get('/status')  # the short version, kept for scripts
def status(): return state()

@app.get('/api/sets')
def sets(): return JSONResponse(L.sets)

@app.get('/api/search')
def search(q: str = ''): return JSONResponse(L.search(q))

def panel_only(req: Request):  # other web pages cannot send this header to us, so only our own panel can press buttons
    if req.headers.get('x-card-panel') != '1': raise HTTPException(403)

async def facts(cid):
    """A card's facts for a panel button, waiting a few seconds if they need fetching first."""
    if cid not in L.meta: raise HTTPException(404)
    for _ in range(80):
        c = L.data.get(cid)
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
        cmds = L.d.manual(time.time(), cid, L.meta[cid]['name'], b.get('side'))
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
    if 'pack' in b or b.get('next_pack'): L.log(ev='pack', n=s.S['pack'], why='panel')
    if 'remove' in b: s.remove(int(b['remove']))
    if b.get('count'):  # a card the camera missed: count it without a slab
        c = await facts(b['count']); s.add(c, 'hand', pack=b.get('in_pack'), again=True); L.log(ev='counted', card_id=b['count'], name=c['name'], slab=False)
    await L.push_session(); return JSONResponse(s.panel(), headers=NOSTORE)

@app.post('/api/hide')
async def hide(req: Request):
    panel_only(req)
    with L.lock: cmds = L.d.hide(time.time())
    await L.send(cmds); return JSONResponse(dict(ok=True))

@app.post('/api/camera')
async def camera_pick(req: Request):
    """The panel's camera list: {device: id} puts that camera in the OBS source the helper is watching. {add: true} adds a camera source, behind everything else, to the scene that is live."""
    panel_only(req); b = await req.json(); o, name = L.obs, 'Card camera (webcam test)'
    def go():
        if b.get('add'):
            v = o.call('GetVideoSettings'); scene = o.call('GetCurrentProgramScene')['currentProgramSceneName']
            if any(i['inputName'] == name for i in o.call('GetInputList')['inputs']): L.change(dict(source=name)); return
            n = o.call('CreateInput', sceneName=scene, inputName=name, inputKind='macos-avcapture', inputSettings=dict(use_preset=True, preset='AVCaptureSessionPreset1920x1080'), sceneItemEnabled=True)['sceneItemId']
            o.call('SetSceneItemTransform', sceneName=scene, sceneItemId=n, sceneItemTransform=dict(boundsType='OBS_BOUNDS_SCALE_INNER', boundsWidth=v['baseWidth'], boundsHeight=v['baseHeight']))
            o.call('SetSceneItemIndex', sceneName=scene, sceneItemId=n, sceneItemIndex=0); L.change(dict(source=name)); L.log(ev='camera_added', scene=scene)
        elif any(d['id'] == b.get('device') for d in L.cam['devices']): L.pick_camera(b['device'])
        else: raise RuntimeError('that camera is not connected any more')
    try: await asyncio.to_thread(go)
    except Exception as e: raise HTTPException(503, f'Could not change the camera: {e}')
    return JSONResponse(dict(ok=True, name=L.cam['device_name']))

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
        L.log(ev='overlay_added', scene=scene, w=W, h=H); return JSONResponse(dict(ok=True, msg=f'Added "{name}" ({W}x{H}) on top of the scene "{scene}".'))
    except Exception as e: raise HTTPException(503, f'OBS did not accept it: {e}')

def this_mac(req: Request):  # the phone link holds a key: only a page opened on this Mac, at this address, may read it
    if req.headers.get('host', '').split(':')[0] not in ('127.0.0.1', 'localhost'): raise HTTPException(403)

@app.get('/api/phone')
def phone_status(req: Request): this_mac(req); return JSONResponse(P.status(), headers=NOSTORE)

@app.get('/api/phone/qr.svg')
def phone_qr(req: Request, ip: int = 0):
    this_mac(req)
    if not P.on(): raise HTTPException(404)
    return Response(qr_svg(P.link(bool(ip))), media_type='image/svg+xml', headers=NOSTORE)

@app.post('/api/phone')
async def phone_change(req: Request):
    """The phone page's buttons: on, off, new link."""
    this_mac(req); panel_only(req); b = await req.json()
    if b.get('new_link'): P.new_link()
    if 'on' in b: await asyncio.to_thread(P.start if b['on'] else P.stop)
    return JSONResponse(P.status(), headers=NOSTORE)

@app.websocket('/ws/frames')
async def frames(ws: WebSocket):
    await ws.accept()
    if L.feed is not None or L.cam['source']: await ws.close(code=4002, reason='another camera is already in use'); return  # one camera at a time: the first one keeps it
    L.feed = ws
    with L.lock: L.d = L.director()  # a new camera session starts with a clean slate
    L.log(ev='feed_on')
    try:
        while True:
            b = await ws.receive_bytes()
            if len(b) > 16 and not L.cam['source']: L.offer(b[16:], *struct.unpack('<dd', b[:16]))
    except (WebSocketDisconnect, RuntimeError): pass
    finally: L.feed = None; L.log(ev='feed_off')

@app.websocket('/ws/overlay')
async def overlay(ws: WebSocket):
    await ws.accept(); L.overlays.add(ws); L.log(ev='overlay_on', n=len(L.overlays))
    try:
        await ws.send_text(json.dumps(L.sess.state(L.hint())))
        for _ in range(60):  # the page draws one slab, too faint to see, so its first real slab is not slow
            top = L.data.get(L.warm)
            if top is not None: break
            await asyncio.sleep(.05)
        if top: await ws.send_text(json.dumps(dict(type='warm', card={**{k: top[k] for k in SHOWN}, 'art_uri': f"/art/{top['card_id']}?v=hi"})))
        while True:
            m = json.loads(await ws.receive_text())
            if m.get('type') == 'warmed': L.log(ev='overlay_warmed')
            if m.get('type') == 'shown' and m.get('id') in L.byid:  # the page says the slab is now on screen
                row, sent = L.byid[m['id']]; row.setdefault('send_to_screen_ms', round(m['t'] - sent * 1000)); L.log(ev='shown', id=m['id'], send_to_screen_ms=row['send_to_screen_ms'], w=m.get('w'), h=m.get('h'))
    except (WebSocketDisconnect, RuntimeError, ValueError): pass
    finally: L.overlays.discard(ws)

if __name__ == '__main__':
    print(f'ready: {len(L.meta)} cards.  Overlay for OBS: http://127.0.0.1:{A.port}/overlay   Control panel: http://127.0.0.1:{A.port}/panel', flush=True)
    if A.phone: print(f'phone app: on. Link and QR code: http://127.0.0.1:{A.port}/phone' if P.start() else f'phone app: could not start ({P.error})', flush=True)
    uvicorn.run(app, host='127.0.0.1', port=A.port, log_level='warning')
