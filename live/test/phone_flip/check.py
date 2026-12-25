"""Films the phone video with a pretend overhead camera (tilt, soft focus, noise), near and far, and runs both through the live scanner.
Both share one card index, so it needs no more memory than one. Then: sim.py replay <out>/near . --sets base1 --focus base1 --set min_art=.6 strong_art=.7"""
import json, os, subprocess, sys, threading, time
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, f'{HERE}/../..')
from core import AllMatcher
video, out = sys.argv[1:3]; FPS = 12; W, H = 1920, 1080; base = AllMatcher(focus=['base1'], only=True)
CAMS = dict(near=(880, 7, .9, 7), far=(560, -12, .9, 10))  # phone screen height in the picture, turn, softness, noise
def run(name):
    h, deg, blur, noise = CAMS[name]; w = round(h * 1080 / 2346 / 2) * 2; m = base.view(focus=['base1'], only=True, gate='auto'); os.makedirs(f'{out}/{name}', exist_ok=True)
    vf = (f'[0]fps={FPS},scale={w}:{h}:flags=area,pad={w + 28}:{h + 28}:14:14:0x101010,format=rgba,rotate={deg}*PI/180:ow=rotw(iw):oh=roth(ih):c=none[p];color=0x4a5560:s={W}x{H}:r={FPS}[b];'
          f'[b][p]overlay=(W-w)/2+90:(H-h)/2:shortest=1,perspective=30:20:1890:0:0:1080:1920:1060,gblur={blur},eq=gamma=1.08:saturation=.9,noise=alls={noise}:allf=t,format=bgr24')
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', video, '-filter_complex', vf, '-f', 'rawvideo', '-'], stdout=subprocess.PIPE); n = 0
    with open(f'{out}/{name}/frames.jsonl', 'w') as o:
        while len(b := p.stdout.read(W * H * 3)) == W * H * 3:
            f = cv2.imdecode(cv2.imencode('.jpg', np.frombuffer(b, np.uint8).reshape(H, W, 3), [1, 85])[1], 1)
            if n == 6 * FPS: cv2.imwrite(f'{out}/{name}.jpg', f)
            c = time.perf_counter(); s = m.look(f); o.write(json.dumps(dict(t=round(n / FPS, 3), ms=round((time.perf_counter() - c) * 1000, 1), s=s)) + '\n'); n += 1
    print(name, n, 'frames', 'ffmpeg', p.wait())
T = [threading.Thread(target=run, args=(k,)) for k in CAMS]; [t.start() for t in T]; [t.join() for t in T]
