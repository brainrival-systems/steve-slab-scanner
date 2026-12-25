"""Test tool: a stand-in for the live helper. It serves the overlay page without loading the card index, to check how the info layers look.
usage: python3 mock_helper.py [--port 8770] [--frames DIR]
  /overlay /graphic.html /art/<id> /thumb/<id>  as the real helper          /frame/<seconds>.jpg  that moment of the box video, 1920x1080
  POST /scene {"t": 446.4, "slab": "gym1-33", "side": "left", "layers": {...}, "name": "...", "packs": 36, "pack_size": 11}   the stream as it stood at that moment of the video
  POST /push <any overlay message>"""
import argparse, json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); LIVE = os.path.dirname(HERE); ROOT = os.path.dirname(LIVE); sys.path.insert(0, LIVE); sys.path.insert(0, HERE)
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
import uvicorn
from session import Session
import box_truth
ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int, default=8770); ap.add_argument('--frames', default='/tmp/card_frames'); A = ap.parse_args(); os.makedirs(A.frames, exist_ok=True)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None); overlays = set(); last = {}; NOSTORE = {'Cache-Control': 'no-store'}
SHOWN = ('name', 'year', 'set', 'printing', 'rarity', 'number', 'set_total', 'score', 'raw', 'graded')

@app.get('/overlay')
def overlay_page(): return FileResponse(f'{LIVE}/web/overlay.html', headers=NOSTORE)
@app.get('/slab.html')
def slab(): return FileResponse(f'{LIVE}/web/slab.html', headers=NOSTORE)
@app.get('/fonts/{name}')
def font(name: str): return FileResponse(f'{LIVE}/web/fonts/{os.path.basename(name)}')
@app.get('/graphic.html')
def graphic(): return FileResponse(f'{ROOT}/tools/graphic.html', headers=NOSTORE)
@app.get('/art/{cid}')
def art(cid: str):
    for p in (f'{ROOT}/cache/art_{cid}.png', f"{ROOT}/cache/all_en/art/{cid}.webp", f"{ROOT}/cache/all_en/img/{cid.rsplit('-', 1)[0]}/{cid}.webp"):
        if os.path.exists(p): return FileResponse(p)
    raise HTTPException(404)
@app.get('/thumb/{cid}')
def thumb(cid: str):
    p = f"{ROOT}/cache/all_en/img/{cid.rsplit('-', 1)[0]}/{cid}.webp"
    if not os.path.exists(p): raise HTTPException(404)
    return FileResponse(p)
@app.get('/frame/{t}.jpg')
def frame(t: float):
    p = f'{A.frames}/{t:.2f}.jpg'
    if not os.path.exists(p): subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{t:.3f}', '-i', f'{ROOT}/videos/box75k.mp4', '-frames:v', '1', '-q:v', '2', p], check=True)
    return FileResponse(p)

async def push(m):
    for w in list(overlays):
        try: await w.send_text(json.dumps(m))
        except Exception: overlays.discard(w)

@app.post('/push')
async def push_raw(req: Request): await push(await req.json()); return JSONResponse(dict(ok=True, pages=len(overlays)))

@app.post('/scene')
async def scene(req: Request):
    b = await req.json(); t = float(b.get('t', 1e9)); s = Session(None); s.change(dict(layers=b.get('layers') or {}, **{k: b[k] for k in ('name', 'opening', 'packs', 'pack_size', 'pause') if k in b}))
    got = box_truth.cards(t)
    for c, p in got: s.add(c, pack=p, now=time.time(), again=True)
    s.set_pack(b.get('pack') or box_truth.pack_at(t)); st = s.state(hint=('Gym Heroes', '1st')); last.clear(); last.update(st); await push(dict(st, after=b.get('after', 0)))
    if b.get('slab'):
        c = next(c for c, _ in box_truth.cards() if c['card_id'] == b['slab'])
        await push(dict(type='show', id=int(time.time() * 10) % 10 ** 9, side=b.get('side', 'left'), dur=float(b.get('dur', 600)), card={**{k: c[k] for k in SHOWN}, 'art_uri': f"/art/{c['card_id']}"}))
    elif b.get('hide', True): await push(dict(type='hide'))
    return JSONResponse(dict(ok=True, pages=len(overlays), cards=len(got), usd=st['totals']['usd'], pack=st['pack']['n']))

@app.websocket('/ws/overlay')
async def ws_overlay(ws: WebSocket):
    await ws.accept(); overlays.add(ws)
    try:
        if last: await ws.send_text(json.dumps(last))
        while True: await ws.receive_text()
    except (WebSocketDisconnect, RuntimeError): pass
    finally: overlays.discard(ws)

if __name__ == '__main__': uvicorn.run(app, host='127.0.0.1', port=A.port, log_level='warning')
