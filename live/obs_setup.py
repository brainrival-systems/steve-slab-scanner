"""Sets OBS up for the live card overlay. It never edits your existing scenes or profiles.
usage: python3 obs_setup.py install [--video FILE] [--port 8765]   (re)create the demo: its own profile + scene collection, a test video as the camera
       python3 obs_setup.py install --upright [--crop-x 0.5]   the same demo on an upright 1080x1920 canvas: the video fills it, cut to a slice
                                                                centred at crop-x of its width (0.5 = the middle), as a vertical stream would be
       python3 obs_setup.py install --webcam [NAME]   the same demo scene with a camera on this Mac in place of the test video
                                                                (part of the camera's name, or no name for the built-in one). If it is not there, the scene
                                                                starts without a camera and you choose one in the control panel
       python3 obs_setup.py restore-selection    after a demo: point OBS back at the profile and scenes it was on before
       python3 obs_setup.py remove               take the demo out of OBS again
       python3 obs_setup.py websocket on|off|status   OBS's WebSocket server (Tools > WebSocket Server Settings), which lets the helper see your camera
OBS must be closed for all of these except "websocket status"."""
import argparse, json, os, shutil, subprocess, sys, time, uuid
HERE = os.path.dirname(os.path.abspath(__file__))
OBS = os.path.expanduser('~/Library/Application Support/obs-studio')
NAME, SAFE = 'Card overlay demo', 'Card_overlay_demo'  # shown in OBS's Profile and Scene Collection menus
CAM = 'Test video (stands in for the card camera)'
WEBCAM = 'Card camera (webcam test)'
PROFILE, SCENES, USER, PREV, WS = f'{OBS}/basic/profiles/{SAFE}', f'{OBS}/basic/scenes/{SAFE}.json', f'{OBS}/user.ini', f'{HERE}/obs_previous_selection.json', f'{OBS}/plugin_config/obs-websocket/config.json'
KEYS = {'profile': ('Profile', 'ProfileDir'), 'scenes': ('SceneCollection', 'SceneCollectionFile')}
MINE = {'Profile': NAME, 'ProfileDir': SAFE, 'SceneCollection': NAME, 'SceneCollectionFile': SAFE + '.json'}

def closed():
    if subprocess.run(['pgrep', '-xq', 'OBS']).returncode == 0: sys.exit('OBS is open. Quit OBS first, then run this again.')
    if not os.path.isdir(f'{OBS}/basic'): sys.exit('OBS has not been run on this Mac yet: open it once, quit, and run this again.')

def basic():  # the [Basic] section of user.ini: which profile and scene collection OBS opens
    lines = open(USER, encoding='utf-8').read().splitlines(keepends=True); sec, at = None, {}
    for i, l in enumerate(lines):
        s = l.strip()
        if s.startswith('['): sec = s
        elif sec == '[Basic]' and '=' in s: at[s.split('=', 1)[0]] = (i, s.split('=', 1)[1])
    return lines, at

def source(name, kind, settings, mixers=0):
    return {'prev_ver': 520159234, 'name': name, 'uuid': str(uuid.uuid4()), 'id': kind, 'versioned_id': kind, 'settings': settings, 'mixers': mixers, 'sync': 0, 'flags': 0, 'volume': 1.0, 'balance': 0.5, 'enabled': True, 'muted': False,
            'push-to-mute': False, 'push-to-mute-delay': 0, 'push-to-talk': False, 'push-to-talk-delay': 0, 'hotkeys': {}, 'deinterlace_mode': 0, 'deinterlace_field_order': 0, 'monitoring_type': 0, 'private_settings': {}}

def item(src, n, W, H, x=0.0, k=1.0):  # top-left corner at x,0 and scaled by k (OBS also keeps the place relative to the canvas: centre 0,0, half its height = 1)
    return {'name': src['name'], 'source_uuid': src['uuid'], 'visible': True, 'locked': True, 'rot': 0.0, 'scale_ref': {'x': float(W), 'y': float(H)}, 'align': 5, 'bounds_type': 0, 'bounds_align': 0, 'bounds_crop': False,
            'crop_left': 0, 'crop_top': 0, 'crop_right': 0, 'crop_bottom': 0, 'id': n, 'group_item_backup': False, 'pos': {'x': float(x), 'y': 0.0}, 'pos_rel': {'x': (x - W / 2) / (H / 2), 'y': -1.0}, 'scale': {'x': k, 'y': k}, 'scale_rel': {'x': k, 'y': k},
            'bounds': {'x': 0.0, 'y': 0.0}, 'bounds_rel': {'x': 0.0, 'y': 0.0}, 'scale_filter': 'disable', 'blend_method': 'default', 'blend_type': 'normal', 'show_transition': {'duration': 0}, 'hide_transition': {'duration': 0}, 'private_settings': {}}

def video_size(path):
    try: w, h = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', path], capture_output=True, text=True, timeout=20).stdout.split()[0].split(',')[:2]; return int(w), int(h)
    except Exception: return 1920, 1080  # the test videos are all this size

def camera(want):
    """A camera on this Mac, for --webcam: the one with `want` in its name, else the built-in one. Returns (name, the id OBS knows it by)."""
    try: found = json.loads(subprocess.run(['system_profiler', 'SPCameraDataType', '-json'], capture_output=True, text=True, timeout=30).stdout).get('SPCameraDataType', [])
    except Exception: found = []
    cams = [(c.get('_name', ''), c['spcamera_unique-id'], c.get('spcamera_model-id', '')) for c in found if c.get('spcamera_unique-id')]
    pick = [c for c in cams if want.lower() in c[0].lower()] if want else ([c for c in cams if not c[2].startswith('iPhone')] or cams)
    return pick[0][:2] if pick else ('', '')  # none: the scene starts without one, and it is chosen in the control panel

def install(a):
    closed(); (W, H), url = (1080, 1920) if a.upright else (1920, 1080), f'http://127.0.0.1:{a.port}'; rec = f'{HERE}/recordings'; os.makedirs(rec, exist_ok=True); os.makedirs(PROFILE, exist_ok=True)
    video = os.path.abspath(a.video)
    if not os.path.exists(video): sys.exit(f'No test video at {video}')
    vw, vh = video_size(video); k = max(W / vw, H / vh); x = min(0.0, max(W - vw * k, W / 2 - a.crop_x * vw * k))  # the video covers the canvas; on an upright one, the slice centred at crop-x shows
    _, at = basic(); now = {k: at[k][1] for k in MINE if k in at}
    if now.get('Profile') != NAME and now.get('SceneCollection') != NAME: json.dump(now, open(PREV, 'w'), indent=1)  # what OBS was on before the demo
    open(f'{PROFILE}/basic.ini', 'w').write(f"""[General]
Name={NAME}

[Output]
Mode=Simple

[SimpleOutput]
FilePath={rec}
RecFormat2=mkv
RecQuality=Small
RecEncoder=apple_h264
VBitrate=6000
ABitrate=160

[Video]
BaseCX={W}
BaseCY={H}
OutputCX={W}
OutputCY={H}
FPSType=0
FPSCommon=60

[Audio]
SampleRate=48000
ChannelSetup=Stereo
""")
    if a.webcam is None:
        cam = source(CAM, 'ffmpeg_source', {'local_file': video, 'is_local_file': True, 'looping': True, 'restart_on_activate': True, 'hw_decode': True, 'clear_on_media_end': False, 'close_when_inactive': False}, mixers=255)
        place = item(cam, 1, W, H, x, k); what = f'playing {os.path.basename(video)} as the camera'
    else:  # a real camera on this Mac, fitted inside the canvas whatever size it sends
        cname, cid = camera(a.webcam); cam = source(WEBCAM, 'macos-avcapture', {'device': cid, 'device_name': cname, 'use_preset': True, 'preset': 'AVCaptureSessionPreset1920x1080', 'buffering': False})
        place = item(cam, 1, W, H); place.update(bounds_type=2, bounds={'x': float(W), 'y': float(H)}, bounds_rel={'x': 2 * W / H, 'y': 2.0}); what = f'with the camera "{cname}"' if cid else 'with no camera yet: choose one in the control panel'
    over = source('Card overlay', 'browser_source', {'url': url + '/overlay', 'width': W, 'height': H, 'fps_custom': True, 'fps': 60, 'reroute_audio': False, 'shutdown': False, 'restart_when_active': False, 'css': '', 'webpage_control_level': 1})
    srcs = [cam, over]; scene = source(NAME, 'scene', {'id_counter': len(srcs), 'custom_size': False, 'items': [place, item(over, 2, W, H)]})
    scene['hotkeys'] = {'OBSBasic.SelectScene': [], **{f'libobs.{k}_scene_item.{i + 1}': [] for i in range(len(srcs)) for k in ('show', 'hide')}}; scene['canvas_uuid'] = '6c69626f-6273-4c00-9d88-c5136d61696e'
    doc = {'current_scene': NAME, 'current_program_scene': NAME, 'scene_order': [{'name': NAME}], 'name': NAME, 'sources': [scene] + srcs, 'groups': [],
           'quick_transitions': [{'name': 'Cut', 'duration': 300, 'hotkeys': [], 'id': 1, 'fade_to_black': False}, {'name': 'Fade', 'duration': 300, 'hotkeys': [], 'id': 2, 'fade_to_black': False}, {'name': 'Fade', 'duration': 300, 'hotkeys': [], 'id': 3, 'fade_to_black': True}],
           'transitions': [], 'saved_projectors': [], 'canvases': [], 'current_transition': 'Fade', 'transition_duration': 300, 'preview_locked': False, 'scaling_enabled': False, 'scaling_level': 0, 'scaling_off_x': 0.0, 'scaling_off_y': 0.0,
           'virtual-camera': {'type2': 3}, 'modules': {'scripts-tool': [], 'output-timer': {'streamTimerHours': 0, 'streamTimerMinutes': 0, 'streamTimerSeconds': 30, 'recordTimerHours': 0, 'recordTimerMinutes': 0, 'recordTimerSeconds': 30,
           'autoStartStreamTimer': False, 'autoStartRecordTimer': False, 'pauseRecordTimer': True}, 'auto-scene-switcher': {'interval': 300, 'non_matching_scene': '', 'switch_if_not_matching': False, 'active': False, 'switches': []}},
           'resolution': {'x': W, 'y': H}, 'version': 2}
    json.dump(doc, open(SCENES, 'w'), indent=4)
    if os.path.exists(SCENES + '.bak'): os.remove(SCENES + '.bak')
    print(f'OBS now has a profile and a scene collection called "{NAME}" ({W}x{H}{", upright" if a.upright else ""}), {what}.')

def restore(_=None):
    closed(); lines, at = basic(); prev = json.load(open(PREV)) if os.path.exists(PREV) else {}; todo = []
    for group in KEYS.values():
        if at.get(group[0], (0, ''))[1] == MINE[group[0]] and all(k in prev and k in at for k in group): todo += group
    if not todo: print('OBS is not set to open the demo: nothing to put back.'); return
    os.makedirs(f'{HERE}/obs_backup', exist_ok=True); shutil.copy2(USER, f"{HERE}/obs_backup/user.ini.{time.strftime('%Y%m%d_%H%M%S')}")
    for k in todo: i, _old = at[k]; end = lines[i][len(lines[i].rstrip('\r\n')):]; lines[i] = f'{k}={prev[k]}{end}'
    open(USER, 'w', encoding='utf-8').write(''.join(lines)); print('OBS will open on', prev.get('Profile'), '/', prev.get('SceneCollection'), 'again.')

def remove(_=None):
    closed(); restore()
    if os.path.isdir(PROFILE): shutil.rmtree(PROFILE)
    for f in (SCENES, SCENES + '.bak'):
        if os.path.exists(f): os.remove(f)
    print(f'"{NAME}" is out of OBS.')

def websocket(a):
    """Only the on/off switch is touched. The port and the password stay as OBS made them, and the password is never shown."""
    if not os.path.exists(WS): sys.exit("OBS has no WebSocket settings file yet: open OBS once, quit, and run this again.")
    d = json.load(open(WS)); say = lambda: print('OBS WebSocket server:', 'ON' if d.get('server_enabled') else 'off', '| port', d.get('server_port'), '| password required:', bool(d.get('auth_required')))
    if a.state == 'status': return say()
    closed(); want = a.state == 'on'
    if bool(d.get('server_enabled')) != want:
        d['server_enabled'] = want; tmp = WS + '.tmp'; json.dump(d, open(tmp, 'w'), indent=4); shutil.copymode(WS, tmp); os.replace(tmp, WS)
    say()

ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='cmd', required=True)
x = sub.add_parser('install'); x.add_argument('--port', type=int, default=8765); x.add_argument('--video', default=f'{HERE}/demo_reel.mp4')
x.add_argument('--upright', action='store_true', help='a 1080x1920 canvas, as for a vertical stream'); x.add_argument('--crop-x', type=float, default=.5, help='upright: where the slice of the video is centred, 0 to 1 of its width')
x.add_argument('--webcam', nargs='?', const='', default=None, metavar='NAME', help='use a camera on this Mac in place of the test video: part of its name, or no name for the built-in one')
sub.add_parser('restore-selection'); sub.add_parser('remove'); x = sub.add_parser('websocket'); x.add_argument('state', choices=['on', 'off', 'status'])
a = ap.parse_args(); {'install': install, 'restore-selection': restore, 'remove': remove, 'websocket': websocket}[a.cmd](a)
