"""Test tool: with the helper running and OBS open on the demo scene, restart the test video, record through OBS for N seconds, stop.
usage: python3 obs_run.py <seconds> [--no-record]       prints the recording file and when it started"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obs import OBS
from obs_setup_names import CAM
secs = float(sys.argv[1]); rec = '--no-record' not in sys.argv; o = OBS(); o.open()
st = o.call('GetStreamStatus')
assert not st.get('outputActive'), 'OBS is streaming: not touching it'
o.call('TriggerMediaInputAction', inputName=CAM, mediaAction='OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART'); t0 = time.time(); path = None
if rec: o.call('StartRecord'); t0 = time.time()
print(json.dumps(dict(started=t0, record=rec)), flush=True); time.sleep(secs)
if rec: path = o.call('StopRecord').get('outputPath')
print(json.dumps(dict(started=t0, seconds=secs, file=path))); o.close()
