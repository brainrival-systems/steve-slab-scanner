"""Test tool: one OBS session on the demo scene, for running tests in, with everything put back afterwards. It never streams.
usage: python3 obs_session.py --scratch DIR [--upright] [--crop-x .5] [--video FILE] [--pack-marks ...] -- cmd args ... [--- cmd args ...]
  1. sets the demo up in OBS (obs_setup.py install, wide or upright), 2. starts the helper with copies of the demo settings and tally in DIR,
  3. opens OBS on the demo scene, 4. runs each command in turn (each given --- separated), 5. always: stops a recording, quits OBS,
  stops the helper, points OBS back at the profile and scenes it was on, and sets the demo back up as the launcher has it (wide, demo reel).
Needs OBS closed and the helper not running."""
import argparse, json, os, shutil, subprocess, sys, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); LIVE = os.path.dirname(HERE); ROOT = os.path.dirname(LIVE); sys.path.insert(0, LIVE)
from obs import OBS
NAME = 'Card overlay demo'; CAM = 'Test video (stands in for the card camera)'; U = 'http://127.0.0.1:8765'
ap = argparse.ArgumentParser(); ap.add_argument('--scratch', required=True); ap.add_argument('--upright', action='store_true'); ap.add_argument('--crop-x', default='.5')
ap.add_argument('--video', default=f'{LIVE}/demo_reel.mp4'); ap.add_argument('--pack-marks', default=''); ap.add_argument('rest', nargs=argparse.REMAINDER)
A = ap.parse_args(); cmds, cur = [], []
for w in (A.rest[1:] if A.rest[:1] == ['--'] else A.rest):
    if w == '---': cmds.append(cur); cur = []
    else: cur.append(w)
if cur: cmds.append(cur)
say = lambda *m: print('[session]', *m, flush=True)
def state():
    try: return json.load(urllib.request.urlopen(U + '/api/state', timeout=3))
    except Exception: return None
def obs_open(): return subprocess.run(['pgrep', '-xq', 'OBS']).returncode == 0
def setup(*args): r = subprocess.run([sys.executable, f'{LIVE}/obs_setup.py', *args], capture_output=True, text=True); say((r.stdout + r.stderr).strip()); return r.returncode == 0

if obs_open(): sys.exit('OBS is open: quit it first')
if state(): sys.exit('the helper is already running')
os.makedirs(A.scratch, exist_ok=True)
for f in ('demo_settings.json', 'demo_session.json'): shutil.copy(f'{LIVE}/{f}', f'{A.scratch}/{f}')
helper = None; rc = 0
try:
    if not setup('install', '--video', A.video, *(['--upright', '--crop-x', A.crop_x] if A.upright else [])): sys.exit('could not set the demo up')
    log = open(f'{A.scratch}/helper.log', 'w')
    helper = subprocess.Popen([sys.executable, f'{LIVE}/server.py', '--settings', f'{A.scratch}/demo_settings.json', '--focus', 'gym1', '--printing', '1st', '--source', CAM,
                               '--session', f'{A.scratch}/demo_session.json', '--new-session', *(['--pack-marks', A.pack_marks] if A.pack_marks else [])], stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
    t = time.time()
    while not state():
        if helper.poll() is not None or time.time() - t > 150: sys.exit('the helper did not start: see helper.log')
        time.sleep(1)
    say(f'helper up in {time.time() - t:.0f}s; opening OBS')
    subprocess.run(['open', '-a', 'OBS', '--args', '--profile', NAME, '--collection', NAME, '--scene', NAME]); t = time.time()
    while True:
        s = state() or {}
        if s.get('obs', {}).get('source') == CAM and s.get('overlays', 0) >= 1 and s.get('frames_read', 0) > 5: break
        if time.time() - t > 90: sys.exit(f"OBS did not come up with the demo: {json.dumps(s.get('obs', {}))[:300]}")
        time.sleep(1)
    o = OBS(); o.open(); v = o.call('GetVideoSettings'); item = {i['sourceName']: i['sceneItemId'] for i in o.call('GetSceneItemList', sceneName=NAME)['sceneItems']}
    tr = o.call('GetSceneItemTransform', sceneName=NAME, sceneItemId=item[CAM])['sceneItemTransform']; o.close()
    say(f"OBS up in {time.time() - t:.0f}s: canvas {v['baseWidth']}x{v['baseHeight']}, camera at x {tr['positionX']:.1f} y {tr['positionY']:.1f}, scale {tr['scaleX']:.4f}, drawn {tr['width']:.0f}x{tr['height']:.0f}")
    time.sleep(3)
    for c in cmds:
        say('running:', ' '.join(c)); r = subprocess.run(c, cwd=HERE); rc = rc or r.returncode
        if r.returncode: say('that failed with', r.returncode)
finally:
    if obs_open():
        try:
            o = OBS(); o.open()
            if o.call('GetRecordStatus').get('outputActive'): o.call('StopRecord'); time.sleep(2)
            o.close()
        except Exception as e: say('could not check the recording:', e)
        subprocess.run(['osascript', '-e', 'tell application "OBS" to quit']); t = time.time()
        while obs_open() and time.time() - t < 45: time.sleep(1)
        say('OBS closed' if not obs_open() else 'OBS did not close by itself')
    if helper and helper.poll() is None:
        helper.terminate()
        try: helper.wait(20)
        except subprocess.TimeoutExpired: helper.kill(); helper.wait(5)
        say('helper stopped')
    if not obs_open(): setup('restore-selection'); setup('install')
sys.exit(rc)
