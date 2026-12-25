"""Test tool: make the picture stream that stands in for the phone camera in the browser test (a file of JPEG pictures, 30 a second).
usage: python3 phone_reel.py synth <out.mjpeg> <card_id> [card_id ...]        made-up phone views of card pictures we have on disk
       python3 phone_reel.py still <out.mjpeg> <card_id>                       one card that never moves (to check the outline sits on the card)
       python3 phone_reel.py video <out.mjpeg> <project_dir> <video> [n=8]    real frames of the test video, cut to a phone's view of each card
Writes <out>.json next to it: which card is in view when."""
import json, os, subprocess, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, HERE)
from phone_frames import synth, crop, table
W, H, FPS = 720, 1280, 30

def art_of(cid):
    for p in (f'{ROOT}/cache/art_{cid}.png', f"{ROOT}/cache/all_en/art/{cid}.webp"):
        if os.path.exists(p): return cv2.imread(p)
    raise SystemExit(f'no big picture on disk for {cid}')

def write(out, frames, plan):
    with open(out, 'wb') as f:
        for j in frames: f.write(j)
    json.dump(dict(fps=FPS, frames=len(frames), seconds=len(frames) / FPS, cards=plan), open(out + '.json', 'w'), indent=1)
    print(len(frames), 'pictures,', round(len(frames) / FPS, 1), 's,', round(os.path.getsize(out) / 1e6, 1), 'MB ->', out)

def do_synth(out, ids):
    rng = np.random.default_rng(1); frames, plan = [], []; empty = cv2.imencode('.jpg', table(W, H, rng), [cv2.IMWRITE_JPEG_QUALITY, 72])[1].tobytes()
    frames += [empty] * 45
    for n, cid in enumerate(ids):
        a = art_of(cid); t0 = len(frames) / FPS
        jpg, q = synth(a, W + 40, H + 40, fill=.27 * H / (H + 40), seed=100 * n, tilt=10, turn=8, shift=.03, glare=.25 if n % 2 else 0, quality=95); big = cv2.imdecode(np.frombuffer(jpg, np.uint8), 1)
        for i in range(75):  # 2.5 s: the hand drifts a little, as a held phone does
            dx, dy = int(20 + 14 * np.sin(i / 11)), int(20 + 14 * np.cos(i / 17)); frames.append(cv2.imencode('.jpg', big[dy:dy + H, dx:dx + W], [cv2.IMWRITE_JPEG_QUALITY, 72])[1].tobytes())
        plan.append(dict(card_id=cid, t_in=round(t0, 2), t_out=round(len(frames) / FPS, 2))); frames += [empty] * 36
    write(out, frames, plan)

def do_video(out, proj, video, n=8):
    tl = [c for c in json.load(open(f'{proj}/timeline.json')) if c.get('quad')]; tl.sort(key=lambda c: -c['area']); pick, seen = [], set()
    for c in tl:  # the biggest showings, one per card
        if c['card_id'] not in seen and c['t_out'] - c['t_in'] >= .8: pick.append(c); seen.add(c['card_id'])
        if len(pick) >= n: break
    pick.sort(key=lambda c: c['t_in']); frames, plan = [], []
    for c in pick:
        a, b = max(0, c['t_in'] - .4), c['t_out'] + .4; t0 = len(frames) / FPS
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-threads', '2', '-ss', f'{a:.3f}', '-t', f'{b - a:.3f}', '-i', video, '-vf', 'fps=15,scale=1920:1080', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, 1080, 1920, 3)
        for f in fr:
            jpg, q = crop(f, c['quad'], W, H, fill=.6 * 560 / H, quality=74); frames += [jpg, jpg]
        plan.append(dict(card_id=c['card_id'], name=c['name'], t_in=round(t0 + .4, 2), t_out=round(len(frames) / FPS - .4, 2), src_t=c['t_in'], area=c['area']))
        dark = cv2.imencode('.jpg', (cv2.GaussianBlur(cv2.imdecode(np.frombuffer(jpg, np.uint8), 1), (0, 0), 25) * .5).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes(); frames += [dark] * 30  # a second with no card
    write(out, frames, plan)

if __name__ == '__main__':
    if sys.argv[1] == 'synth': do_synth(sys.argv[2], sys.argv[3:])
    elif sys.argv[1] == 'still': jpg, q = synth(art_of(sys.argv[3]), W, H, fill=.27, seed=5, tilt=12, turn=10, shift=.04, quality=80); write(sys.argv[2], [jpg] * 60, [dict(card_id=sys.argv[3], quad=q.tolist())])
    else: do_video(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]) if len(sys.argv) > 5 else 8)
