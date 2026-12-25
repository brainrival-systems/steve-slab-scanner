"""Test tool: connect to OBS, list what a camera could be, and time how fast pictures of one source come back.
usage: python3 obs_probe.py [source name] [seconds=6]"""
import os, sys, time, statistics as st
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obs import OBS
o = OBS(); print('connected, OBS', o.open()); src = o.sources(); print('camera candidates:', src)
v = o.call('GetVideoSettings'); print('canvas', v['baseWidth'], 'x', v['baseHeight'], '@', v['fpsNumerator'] / v['fpsDenominator'], '| program scene:', o.call('GetCurrentProgramScene').get('currentProgramSceneName'))
print('recording:', o.call('GetRecordStatus').get('outputActive'), '| streaming:', o.call('GetStreamStatus').get('outputActive'))
name = sys.argv[1] if len(sys.argv) > 1 else src[0]['name']; secs = float(sys.argv[2]) if len(sys.argv) > 2 else 6
for width in (1920, 1280):
    ms, sizes, means = [], [], []; t0 = time.time()
    while time.time() - t0 < secs / 2:
        a = time.perf_counter(); b = o.shot(name, width); ms.append((time.perf_counter() - a) * 1000); sizes.append(len(b)); f = cv2.imdecode(np.frombuffer(b, np.uint8), 1); means.append(float(f.mean()))
    print(f'{name!r} at {width} wide: {len(ms)} pictures, {st.median(ms):.0f} ms each (slowest {max(ms):.0f}), {st.median(sizes) / 1024:.0f} KB, picture {f.shape[1]}x{f.shape[0]}, brightness {min(means):.0f}-{max(means):.0f}')
try: print('media position:', o.call('GetMediaInputStatus', inputName=name))
except Exception as e: print('no media position:', e)
cv2.imwrite(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'obs_probe.jpg'), f); o.close()
