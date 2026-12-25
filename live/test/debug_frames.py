"""Test tool: for a stretch of video, print every short-listed card that passes the careful check, with its scores.
usage: python3 debug_frames.py <start> <end> [fps=5] [focus]"""
import os, subprocess, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); LIVE = os.path.dirname(HERE); ROOT = os.path.dirname(LIVE); sys.path.insert(0, LIVE)
from core import AllMatcher
a, b = float(sys.argv[1]), float(sys.argv[2]); fps = float(sys.argv[3]) if len(sys.argv) > 3 else 5; m = AllMatcher(focus=[x for x in (sys.argv[4] if len(sys.argv) > 4 else '').split(',') if x], only=len(sys.argv) > 5); W, H = 1920, 1080
found = []; orig = m.settle; m.settle = lambda f, px: (found.clear(), found.extend(f), orig(f, px))[2]
p = subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', str(a), '-t', str(b - a), '-i', f'{ROOT}/videos/box75k.mp4', '-vf', f'fps={fps},scale={W}:{H}', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE, bufsize=W * H * 3); k = 0
while True:
    buf = p.stdout.read(W * H * 3)
    if len(buf) < W * H * 3: break
    f = cv2.imdecode(cv2.imencode('.jpg', np.frombuffer(buf, np.uint8).reshape(H, W, 3), [cv2.IMWRITE_JPEG_QUALITY, 85])[1], 1); t = a + k / fps; k += 1; out = m.look(f)
    if found or out:
        sc = m.last_score; print(f'{t:7.2f}  picked: ' + ', '.join(f"{m.cards[m.at[s['id']]]['name']}/{s['id']}" for s in out) + '  | passed: ' + '; '.join(f"{s['id']} pts {s['inl']} pic {s['art']} size {s['area'] * 100:.1f}% rank {int((sc > sc[m.at[s['id']]]).sum()) + 1}" for s in found))
p.wait()
