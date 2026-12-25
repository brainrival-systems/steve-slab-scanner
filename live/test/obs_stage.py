"""Test tool for the info overlays, with the helper running and OBS open on the demo scene. It never streams.
usage: python3 obs_stage.py live <seconds> <out_dir> [--every 1.5]     restart the test video and let the helper count by itself; small pictures of OBS's output; prints the tally
       python3 obs_stage.py stage <plan.json> <out_dir> [--video FILE]   full-size pictures of OBS's output at chosen moments of a video
       python3 obs_stage.py watch <start> <end> <out_dir> --pause 25 [--video FILE] [--board 415:470] [--record] [--every 2]
            the pause rule: play the box video from start to end seconds with the helper counting by itself and the pause set; note every pack move
            against where the video is, take small pictures, and record OBS's output (--record, a local file only). Compares with the hand-checked list.
  plan: [{"shot": file name, "t": seconds into the video, "pack": n, "layers": {...}, "slab": card id or null, "side": "left"|"right", "upto": seconds (tally as of then, default t), "name": the name on the total}]
  For "stage" the tally is filled from the hand-checked card list of the box video (box_truth.py), with the helper's own prices."""
import argparse, base64, json, os, sys, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
from obs import OBS
from obs_setup_names import CAM
import box_truth
U = 'http://127.0.0.1:8765'; SCENE = 'Card overlay demo'
def api(path, body=None):
    r = urllib.request.Request(U + path, data=None if body is None else json.dumps(body).encode(), headers={'Content-Type': 'application/json', 'X-Card-Panel': '1'}, method='GET' if body is None else 'POST')
    return json.load(urllib.request.urlopen(r, timeout=30))
def media(o, action): o.call('TriggerMediaInputAction', inputName=CAM, mediaAction='OBS_WEBSOCKET_MEDIA_INPUT_ACTION_' + action)
def cursor(o): return (o.call('GetMediaInputStatus', inputName=CAM).get('mediaCursor') or 0) / 1000
def canvas(o): v = o.call('GetVideoSettings'); return v['baseWidth'], v['baseHeight']
def picture(o, path, w, h, fmt='png', q=-1):
    d = o.call('GetSourceScreenshot', sourceName=SCENE, imageFormat=fmt, imageWidth=w, imageHeight=h, imageCompressionQuality=q)['imageData'].split(',', 1)[1]; open(path, 'wb').write(base64.b64decode(d))
def safe(o):
    assert not o.call('GetStreamStatus').get('outputActive'), 'OBS is streaming: not touching it'
    assert o.call('GetCurrentProgramScene')['currentProgramSceneName'] == SCENE, 'OBS is not on the demo scene: not touching it'
def use_video(o, path):
    if path: o.call('SetInputSettings', inputName=CAM, inputSettings={'local_file': os.path.abspath(path), 'looping': False, 'restart_on_activate': False}, overlay=True); time.sleep(2.5)
def seek(o, t):
    """Play up to the moment t. The seek lands on a key frame a little earlier, and after a jump back OBS still reports the old place for a moment."""
    media(o, 'PLAY'); o.call('SetMediaInputCursor', inputName=CAM, mediaCursor=int(max(0, t - .6) * 1000)); end = time.time() + 20; time.sleep(.4)
    while time.time() < end:
        c = cursor(o)
        if t - .02 <= c <= t + .5: return c
        if c > t + .5: o.call('SetMediaInputCursor', inputName=CAM, mediaCursor=int(max(0, t - .6) * 1000)); time.sleep(.4)
        time.sleep(.008)
    return cursor(o)

def live(a):
    os.makedirs(a.out, exist_ok=True); o = OBS(); o.open(); safe(o); W, H = canvas(o); media(o, 'RESTART'); t0 = time.time(); n = 0; last = None
    while time.time() - t0 < a.seconds:
        due = t0 + n * a.every
        if time.time() < due: time.sleep(due - time.time())
        pos = cursor(o)
        try: picture(o, f'{a.out}/{pos:07.2f}.jpg', W // 2, H // 2, 'jpg', 82)
        except Exception as e: print('missed a picture:', e)
        last = api('/api/session'); n += 1
    by = {}
    for c in last['cards']: by.setdefault(c['pack'], []).append(c)
    print(json.dumps(dict(count=last['count'], usd=last['usd'], packs={p: dict(cards=len(x), usd=round(sum(c['usd'] or 0 for c in x), 2)) for p, x in sorted(by.items())})))
    json.dump(last, open(f'{a.out}/tally.json', 'w'), indent=1); o.close()

def stage(a):
    os.makedirs(a.out, exist_ok=True); o = OBS(); o.open(); safe(o); plan = json.load(open(a.plan)); W, H = canvas(o)
    if a.reload: o.call('PressInputPropertiesButton', inputName='Card overlay', propertyName='refreshnocache'); time.sleep(4)  # the overlay page as it is on disk now
    use_video(o, a.video)
    api('/api/settings', dict(auto=False))  # nothing shows by itself while the video is parked on a frame
    try:
        for s in plan:
            seek(o, s['t']); media(o, 'PAUSE'); time.sleep(.9); pos = cursor(o)
            api('/api/session', dict(reset=1, layers=dict(pack=False, totals=False, strip=False, board=False), **{k: s.get(k, d) for k, d in (('name', 'STEVEWILLDOIT'), ('packs', 36), ('pack_size', 11), ('opening', ''))}, pause=0))
            for c, p in box_truth.cards(s.get('upto', s['t'])): api('/api/session', dict(count=c['card_id'], in_pack=p))
            r = api('/api/session', dict(pack=s.get('pack') or box_truth.pack_at(s['t']), layers=s['layers'])); time.sleep(2.6)  # every layer has come to rest
            if s.get('slab'): api('/api/show', dict(id=s['slab'], again=True, side=s.get('side', 'left'))); time.sleep(1.45)
            picture(o, f"{a.out}/{s['shot']}.png", W, H); print(f"{s['shot']}: {W}x{H}, video at {pos:.2f}s, pack {r['settings']['pack']} with {r['in_pack']} cards ${r['pack_usd']}, {r['count']} cards ${r['usd']} in all", flush=True)
            if s.get('slab'): api('/api/hide', {}); time.sleep(.6)
    finally:
        api('/api/settings', dict(auto=True)); api('/api/session', dict(reset=1, layers=dict(pack=True, totals=True, strip=True, board=False))); o.close()

def watch(a):
    out = a.out; os.makedirs(f'{out}/pics', exist_ok=True); o = OBS(); o.open(); safe(o); W, H = canvas(o)
    board = tuple(float(x) for x in a.board.split(':')) if a.board else None
    api('/api/settings', dict(auto=False)); use_video(o, a.video); seek(o, a.start)
    api('/api/session', dict(reset=1, pause=a.pause, layers=dict(pack=True, totals=True, strip=True, board=False), name='STEVEWILLDOIT', packs=36, pack_size=11, opening=''))
    api('/api/settings', dict(auto=True)); rec = rec_t0 = None
    if a.record: o.call('StartRecord'); rec_t0 = time.time()
    rows, t0, pic, on = [], time.time(), 0.0, None
    try:
        while time.time() - t0 < a.end - a.start + 60:
            pos = cursor(o); s = api('/api/session'); now = time.time()
            if pos >= a.end: break
            want = bool(board and board[0] <= pos < board[1])
            if want != on: api('/api/session', dict(layers=dict(board=want))); on = want
            rows.append(dict(t=round(now, 3), media=round(pos, 3), pack=s['settings']['pack'], count=s['count'], usd=s['usd']))
            if len(rows) > 1 and rows[-1]['pack'] != rows[-2]['pack']: print(f"  video {pos:7.2f}s: pack {rows[-2]['pack']} -> {rows[-1]['pack']}", flush=True)
            if now >= pic:
                try: picture(o, f'{out}/pics/{pos:07.2f}.jpg', W // 2, H // 2, 'jpg', 80)
                except Exception as e: print('missed a picture:', e)
                pic = now + a.every
            time.sleep(max(0, .25 - (time.time() - now)))
    finally:
        if a.record:
            try: rec = o.call('StopRecord').get('outputPath')
            except Exception as e: print('could not stop the recording:', e)
        media(o, 'PAUSE'); final = api('/api/session'); api('/api/session', dict(pause=0, layers=dict(board=False))); o.close()
        json.dump(dict(rows=rows, tally=final, record=rec, rec_t0=rec_t0, start=a.start, end=a.end, pause=a.pause, canvas=[W, H]), open(f'{out}/watch.json', 'w'))
    report(f'{out}/watch.json')

def report(path):
    """Where the pack number moved, against where each pack starts in the video, and which pack each counted card landed in."""
    d = json.load(open(path)); rows, cards = d['rows'], d['tally']['cards'][::-1]
    at = lambda t: next((r['media'] for r in rows if r['t'] >= t), rows[-1]['media']) if rows else -1  # where the video was when a card was counted
    starts = [p for p in box_truth.PACKS if d['start'] - 30 < p < d['end']]
    print(f"\npause {d['pause']} s, video {d['start']}-{d['end']} s, canvas {d['canvas'][0]}x{d['canvas'][1]}, recording: {d.get('record')}")
    print('pack starts by eye:', ', '.join(f'{p:g}' for p in starts))
    print('pack moves:', ', '.join(f"{r['pack']} at {r['media']:.1f}s" for a_, r in zip(rows, rows[1:]) if r['pack'] != a_['pack']) or 'none')
    truth = {}
    for c, p in box_truth.cards(d['end']):
        if c['t_in'] >= d['start']: truth.setdefault(p, []).append(c)
    got = {}
    for c in cards: c['media'] = at(c['at']); got.setdefault(box_truth.pack_at(c['media']), []).append(c)
    print(f"{'real pack':>9} | {'checked list':>18} | counted live, by the pack number given")
    for p in sorted(set(truth) | set(got)):
        cs = got.get(p, []); given = {}
        for c in cs: given[c['pack']] = given.get(c['pack'], 0) + 1
        t = truth.get(p, [])
        print(f"{p:>9} | {len(t):>3} cards ${sum(c['raw']['usd'] for c in t):>9,.2f} | {len(cs):>3} cards ${sum(c['usd'] or 0 for c in cs):>9,.2f}  numbered " + ', '.join(f'{n} x{k}' for n, k in sorted(given.items())))
    names = lambda xs: sorted(c['name'] for c in xs)
    for p in sorted(truth):
        miss = [n for n in names(truth[p]) if n not in names(got.get(p, []))]; extra = [n for n in names(got.get(p, [])) if n not in names(truth[p])]
        if miss or extra: print(f'  real pack {p}: missed {miss}' + (f', not on the checked list {extra}' if extra else ''))
    print(f"all: {d['tally']['count']} cards ${d['tally']['usd']:,.2f} counted live; checked list {sum(len(x) for x in truth.values())} cards ${sum(c['raw']['usd'] for x in truth.values() for c in x):,.2f}")

ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='cmd', required=True)
x = sub.add_parser('live'); x.add_argument('seconds', type=float); x.add_argument('out'); x.add_argument('--every', type=float, default=1.5)
x = sub.add_parser('stage'); x.add_argument('plan'); x.add_argument('out'); x.add_argument('--video'); x.add_argument('--reload', action='store_true', help='make OBS load the overlay page afresh first')
x = sub.add_parser('watch'); x.add_argument('start', type=float); x.add_argument('end', type=float); x.add_argument('out'); x.add_argument('--pause', type=float, default=25); x.add_argument('--video')
x.add_argument('--board', help='start:end seconds of the video with Top pulls switched on'); x.add_argument('--record', action='store_true'); x.add_argument('--every', type=float, default=2)
x = sub.add_parser('report'); x.add_argument('path')
a = ap.parse_args(); dict(live=live, stage=stage, watch=watch, report=lambda a: report(a.path))[a.cmd](a)
