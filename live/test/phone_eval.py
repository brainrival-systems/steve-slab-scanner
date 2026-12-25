"""Test tool: how well does the phone app name cards? It sends phone-like pictures to the running helper, exactly as a phone would.
usage: python3 phone_eval.py video <project_dir> <video> <out_dir> [--focus gym1]   every hand-checked card of the test video, cut to a phone's view (3 looks each)
       python3 phone_eval.py synth <out_dir> [--n 60]                                 made-up phone views of cards from many sets (no real phone photos exist yet)
       python3 phone_eval.py empty <video> <out_dir> t0 t1                            a stretch of video with no card in hand: anything named is a false alarm"""
import argparse, json, os, statistics as st, subprocess, sys, time
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, HERE)
from phone_client import PhoneClient
from phone_frames import synth, crop

def frames_at(video, t, n=3, gap=2 / 15):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-threads', '2', '-ss', f'{max(0, t - gap):.3f}', '-t', f'{gap * n + .01:.3f}', '-i', video, '-vf', f'fps={1 / gap:.3f},scale=1920:1080', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 1080, 1920, 3)[:n]

def video(a):
    os.makedirs(a.out, exist_ok=True); tl = [c for c in json.load(open(f'{a.project}/timeline.json')) if c.get('quad')]; c = PhoneClient(); rows = []; ms = []; tiles = []
    for i, card in enumerate(tl):
        c.sid = f'eval{i:04d}{int(time.time()) % 100000:05d}abc'; got = None; first = None
        for k, f in enumerate(frames_at(a.video, card['best_t'])):
            jpg, q = crop(f, card['quad'])
            if k == 1: tiles.append((card, jpg))
            s, r = c.look(jpg, focus=a.focus, only=1); ms.append(r['ms'])
            if r['hit'] and got is None: got = r['hit']; first = k + 1
        right = got and got['id'] == card['card_id']; same = got and (right or got['name'] == card['name'] or card['card_id'] in [x['id'] for x in got['alts']])
        rows.append(dict(t=card['t_in'], want=card['name'], id=card['card_id'], area=card['area'], got=got and f"{got['name']} ({got['set']})", look=first, right=bool(right), same_picture=bool(same)))
        print(f"{card['t_in']:7.1f} {card['name']:<24} size in video {card['area'] * 100:4.1f}%  " + (f"look {first}: {got['name']} ({got['set']}) match {got['match']}" + ('' if right else '  <-- other set, same picture' if same else '  <-- WRONG') if got else '-- not named in 3 looks'), flush=True)
    n = len(rows); ok = sum(r['right'] for r in rows); same = sum(r['same_picture'] and not r['right'] for r in rows); wrong = sum(bool(r['got']) and not r['same_picture'] for r in rows); none = sum(not r['got'] for r in rows)
    print(f"\n{n} cards: right {ok}, right picture from another set {same}, wrong {wrong}, not named {none}.  First look was enough for {sum(r['look'] == 1 for r in rows)}.  Mac's time per look: median {st.median(ms):.0f} ms, slowest 5% {np.percentile(ms, 95):.0f} ms")
    json.dump(rows, open(f"{a.out}/video_{a.focus or 'all'}.json", 'w'), indent=1)
    S = np.zeros((6 * 280, 10 * 360, 3), np.uint8)  # what the phone "saw", for a look by eye
    for j, (card, jpg) in enumerate(tiles[:60]): S[(j // 10) * 280:(j // 10) * 280 + 280, (j % 10) * 360:(j % 10) * 360 + 360] = cv2.resize(cv2.imdecode(np.frombuffer(jpg, np.uint8), 1), (360, 280))
    cv2.imwrite(f'{a.out}/video_views.jpg', S, [cv2.IMWRITE_JPEG_QUALITY, 80])

def pick(n, seed=11):
    """Cards from across the years: a few sets per era, a mix of ordinary cards and the fancy full-picture ones at the end of modern sets."""
    cards = json.load(open(f'{ROOT}/cache/all_en/index/cards.json')); rng = np.random.default_rng(seed); by = {}
    for c in cards: by.setdefault(c['set'], []).append(c)
    sets = sorted(by, key=lambda s: (by[s][0]['year'], s)); sets = [s for s in sets if len(by[s]) >= 40]; chosen = [sets[int(i)] for i in np.linspace(0, len(sets) - 1, 20)]; out = []
    for s in chosen:
        cs = by[s]; k = max(1, n // len(chosen)); idx = list(rng.choice(len(cs) * 3 // 4, size=max(1, k - 1), replace=False)) + [len(cs) - 1 - int(rng.integers(0, max(1, len(cs) // 10)))]
        out += [cs[i] for i in idx[:k]]
    return out[:n]

def synthetic(a):
    os.makedirs(a.out, exist_ok=True); c = PhoneClient(); rows = []; tiles = []; ms = []
    for i, card in enumerate(pick(a.n)):
        s, r = c.json('api/card/' + card['id'] + '?p=1st'); s2, h, b = c.get('art/' + card['id']); art = cv2.imdecode(np.frombuffer(b, np.uint8), 1) if s2 == 200 else None
        if art is None or art.shape[0] < 500: print(f"  {card['id']}: no big picture, skipped"); continue
        hard = i % 2 == 1; c.sid = f'syn{i:04d}{int(time.time()) % 100000:05d}abcd'; got = None; first = None
        for k in range(2):
            jpg, q = synth(art, seed=1000 + i * 7 + k, fill=.55 if hard else .62, tilt=22 if hard else 14, turn=14, glare=.35 if hard else 0, blur=1.3 if hard else .8, noise=5 if hard else 3, quality=68 if hard else 80, thumb=hard)
            if k == 0: tiles.append(jpg)
            s, r = c.look(jpg); ms.append(r['ms'])
            if r['hit'] and got is None: got = r['hit']; first = k + 1
        right = got and got['id'] == card['id']; same = got and (right or card['id'] in [x['id'] for x in got['alts']] or got['name'] == card['name'])
        rows.append(dict(id=card['id'], want=card['name'], set=card['set_name'], year=card['year'], hard=hard, got=got and f"{got['name']} ({got['set']})", look=first, right=bool(right), same_picture=bool(same)))
        print(f"{card['year']} {card['set_name'][:22]:<22} {card['name'][:26]:<26} {'hard' if hard else 'easy'}  " + (f"look {first}: {got['name']} ({got['set']}) match {got['match']}" + ('' if right else '  <-- other set, same picture or name' if same else '  <-- WRONG') if got else '-- not named in 2 looks'), flush=True)
    for label, sel in (('easy', [r for r in rows if not r['hard']]), ('hard (glare, blur, tilt, a thumb)', [r for r in rows if r['hard']])):
        print(f"{label}: {len(sel)} cards: right {sum(r['right'] for r in sel)}, same picture or name from another set {sum(r['same_picture'] and not r['right'] for r in sel)}, wrong {sum(bool(r['got']) and not r['same_picture'] for r in sel)}, not named {sum(not r['got'] for r in sel)}")
    print(f"Mac's time per look: median {st.median(ms):.0f} ms, slowest 5% {np.percentile(ms, 95):.0f} ms"); json.dump(rows, open(f'{a.out}/synth.json', 'w'), indent=1)
    S = np.zeros((6 * 280, 10 * 360, 3), np.uint8)
    for j, jpg in enumerate(tiles[:60]): S[(j // 10) * 280:(j // 10) * 280 + 280, (j % 10) * 360:(j % 10) * 360 + 360] = cv2.resize(cv2.imdecode(np.frombuffer(jpg, np.uint8), 1), (360, 280))
    cv2.imwrite(f'{a.out}/synth_views.jpg', S, [cv2.IMWRITE_JPEG_QUALITY, 80])

def empty(a):
    c = PhoneClient(); c.sid = f'empty{int(time.time()) % 1000000:06d}abcdef'; n = hits = 0; named = {}
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-threads', '2', '-ss', str(a.t0), '-t', str(a.t1 - a.t0), '-i', a.video, '-vf', 'fps=4,scale=1920:1080', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], capture_output=True).stdout
    for f in np.frombuffer(raw, np.uint8).reshape(-1, 1080, 1920, 3):
        for x0 in (300, 900):  # two phone-sized windows of each frame
            s, r = c.look(cv2.imencode('.jpg', f[160:160 + 700, x0:x0 + 900], [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes()); n += 1
            if r['hit']: hits += 1; named[r['hit']['name']] = named.get(r['hit']['name'], 0) + 1
    print(f'{n} looks at video with no card held up: {hits} named a card', named or '')

ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='cmd', required=True)
x = sub.add_parser('video'); x.add_argument('project'); x.add_argument('video'); x.add_argument('out'); x.add_argument('--focus', default='')
x = sub.add_parser('synth'); x.add_argument('out'); x.add_argument('--n', type=int, default=60)
x = sub.add_parser('empty'); x.add_argument('video'); x.add_argument('out'); x.add_argument('t0', type=float); x.add_argument('t1', type=float)
a = ap.parse_args(); dict(video=video, synth=synthetic, empty=empty)[a.cmd](a)
