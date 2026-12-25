"""Test tool: press the control panel's buttons by script while OBS plays the demo reel, and check what the helper did.
Needs: the helper running (camera obs), OBS open on the demo scene.   usage: python3 api_test.py"""
import json, os, sys, time, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obs import OBS
from obs_setup_names import CAM
U = 'http://127.0.0.1:8765'; ok = []
def call(path, body=None, header=True):
    r = urllib.request.Request(U + path, data=None if body is None else json.dumps(body).encode(), headers={'Content-Type': 'application/json', **({'X-Card-Panel': '1'} if header else {})}, method='GET' if body is None else 'POST')
    try: return 200, json.load(urllib.request.urlopen(r, timeout=10))
    except urllib.error.HTTPError as e: return e.code, None
def check(name, cond, detail=''): ok.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (f'  [{detail}]' if detail else ''), flush=True)
def shows(since): return [r for r in call('/api/state')[1]['recent'] if r['at'] >= since]
o = OBS(); o.open(); st = call('/api/state')[1]
check('helper sees OBS and the camera source', st['obs']['connected'] and st['obs']['source'] == CAM, f"{st['obs']['source']!r}, {st['read_per_s']} looks/s, overlay pages {st['overlays']}")
check('a button press from another web page is refused', call('/api/hide', {}, header=False)[0] == 403)
r = call('/api/search?q=gengar')[1]; check('search finds the Gengar, focus set first', r and r[0]['id'] == 'gym1-14', ', '.join(f"{x['name']} ({x['set']})" for x in r[:3]))
r = call('/api/search?q=charizard%20base')[1]; check('search across sets', any(x['id'] == 'base1-4' for x in r), f'{len(r)} results')
# 1. hide cheap cards during the first pack
call('/api/settings', {'min_usd': 20, 'printing': '1st', 'auto': True}); o.call('TriggerMediaInputAction', inputName=CAM, mediaAction='OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART'); t0 = time.time(); time.sleep(34)
s = shows(t0); check('with "hide under $20" only dearer cards get a slab', s and all((x['usd'] or 0) >= 20 for x in s), ', '.join(f"{x['name']} ${x['usd']}" for x in s) or 'no slabs')
# 2. unlimited prices during the second pack
call('/api/settings', {'min_usd': 0, 'printing': 'unlimited'}); t1 = time.time(); time.sleep(31)
s = shows(t1); check('edition switch: slabs priced as unlimited', len(s) >= 5 and all(x['printing'] == 'unlimited' for x in s), ', '.join(f"{x['name']} {x['printing']} ${x['usd']}" for x in s[:4]))
call('/api/settings', {'printing': '1st'})
# 3. auto off: nothing shows by itself
call('/api/settings', {'auto': False}); t2 = time.time(); time.sleep(12); s = shows(t2); check('auto off: no slabs by themselves', not s, f'{len(s)} slabs'); call('/api/settings', {'auto': True})
# 4. show a card by hand (one from another set, not loaded yet), then hide it
t3 = time.time(); c, r = call('/api/show', {'id': 'swsh7-215'}); took = time.time() - t3; time.sleep(.6); s = [x for x in shows(t3) if x['card_id'] == 'swsh7-215']
check('show by hand: a card from another set', c == 200 and s and s[0]['by'] == 'hand', f"{r and r['name']}, on screen {s[0].get('send_to_screen_ms') if s else '?'} ms after sending, answered in {took:.2f}s")
c, _ = call('/api/hide', {}); check('hide slab', c == 200)
# 5. the "add overlay" button, on a throwaway scene in the demo collection
tmp = 'Overlay button test'; scene = o.call('GetCurrentProgramScene')['currentProgramSceneName']
try:
    o.call('CreateScene', sceneName=tmp); o.call('SetCurrentProgramScene', sceneName=tmp); time.sleep(.5); c, r = call('/api/obs/add_overlay', {}); items = [i['sourceName'] for i in o.call('GetSceneItemList', sceneName=tmp)['sceneItems']]
    check('"add the overlay" button puts it in the live scene', c == 200 and 'Card overlay' in items, r and r['msg']); c2, r2 = call('/api/obs/add_overlay', {}); check('pressing it twice does not add it twice', c2 == 200 and 'already' in r2['msg'])
finally:
    o.call('SetCurrentProgramScene', sceneName=scene); time.sleep(.3); o.call('RemoveScene', sceneName=tmp)
st = call('/api/state')[1]; check('settings back to normal', st['settings']['auto'] and st['settings']['min_usd'] == 0 and st['settings']['printing'] == '1st', json.dumps(st['settings']))
print(f'{sum(ok)}/{len(ok)} checks passed'); o.close()
