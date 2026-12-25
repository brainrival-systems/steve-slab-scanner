"""Replay a recorded video as if it were a live camera, and score the live rules against the hand-checked timeline.
usage: python3 sim.py scan <video> <out_dir> --sets gym1|all [--fps 15] [--start S --end E]    slow part, once -> frames.jsonl
       python3 sim.py replay <out_dir> <project_dir> [--focus gym1] [--set key=value ...]      instant -> report, live_events.json
       python3 sim.py sheet <video> <out_dir> [--only extra]                                 pictures of what each slab was shown for"""
import argparse, json, os, statistics as st, subprocess, sys, time
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)

def scan(a):
    from core import AllMatcher, Matcher
    os.makedirs(a.out, exist_ok=True); W, H = 1920, 1080; m = AllMatcher(focus=[x for x in a.focus.split(',') if x], only=a.only, top=a.top) if a.sets == 'all' else Matcher(a.sets.split(','))
    cmd = ['ffmpeg', '-v', 'error', '-ss', str(a.start)] + (['-t', str(a.end - a.start)] if a.end else []) + ['-i', a.video, '-vf', f'fps={a.fps},scale={W}:{H}', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=W * H * 3); n = 0; t0 = time.time()
    with open(f'{a.out}/frames.jsonl', 'w') as o:
        while True:
            b = p.stdout.read(W * H * 3)
            if len(b) < W * H * 3: break
            jpg = cv2.imencode('.jpg', np.frombuffer(b, np.uint8).reshape(H, W, 3), [cv2.IMWRITE_JPEG_QUALITY, a.quality])[1]  # what the browser would send
            c = time.perf_counter(); s = m.look(cv2.imdecode(jpg, 1)); ms = (time.perf_counter() - c) * 1000
            o.write(json.dumps(dict(t=round(a.start + n / a.fps, 3), ms=round(ms, 1), s=s)) + '\n'); n += 1
            if n % 1500 == 0: print(f'{n} frames, {time.time() - t0:.0f}s', flush=True)
    p.wait(); print(n, 'frames scanned in', f'{time.time() - t0:.0f}s', 'ffmpeg rc', p.returncode)

def replay(a):
    from core import Director, load_cards
    frames = [json.loads(l) for l in open(f'{a.out}/frames.jsonl')]; cards = load_cards(a.sets.split(','), (a.printing,))[a.printing]
    over = {k: float(v) for k, v in (x.split('=') for x in a.set)}
    ip = f'{ROOT}/cache/all_en/index/cards.json'; cat = {c['id']: c for c in json.load(open(ip))} if os.path.exists(ip) else {}; foc = set(x for x in a.focus.split(',') if x)
    for fr in frames:  # a frame scanned against every card: with sets in focus, a picture that exists in several sets is named from those sets
        for s in fr['s']:
            alt = next((x for x in s.get('alts', []) if cat.get(x, {}).get('set') in foc), None)
            if alt and cat.get(s['id'], {}).get('set') not in foc: s['id'] = alt
            if s['id'] in cat: s['name'] = cat[s['id']]['name']
    d = Director(ready=lambda c: True, score=lambda c: cards.get(c, {}).get('score', 3), **over)
    CAP = .03; free = tick = 0.0; used = 0
    for i, fr in enumerate(frames):
        arrive = fr['t'] + CAP
        if arrive < free and i + 1 < len(frames) and frames[i + 1]['t'] + CAP <= free: continue  # busy, and a newer frame will be waiting
        done = max(arrive, free) + fr['ms'] / 1000; free = done; used += 1
        while tick < done: d.tick(tick); tick += .02
        d.frame(done, fr['s'])
        for e in d.queue + [x[1] for x in d.log]: e.setdefault('tf', fr['t'])  # the frame that confirmed it
    ev = [e for k, e in d.log if k == 'show']; stale = [e for k, e in d.log if k == 'dropped_stale']
    tp = f'{a.project}/timeline.json'; tl = json.load(open(tp)) if os.path.exists(tp) else []; left = list(ev); rows = []
    for c in tl:
        m = next((e for e in left if e['card_id'] == c['card_id'] and c['t_in'] - .5 <= e['start'] <= c['start'] + c['dur'] + 1.0), None)
        if m: left.remove(m); m['truth'] = c['t_in']
        rows.append((c, m))
    for e in left: e['extra'] = 'repeat' if any(c['card_id'] == e['card_id'] and abs(c['t_in'] - e['start']) < 90 for c in tl) else 'other'
    json.dump(ev, open(f'{a.out}/live_events.json', 'w'), indent=1)
    late = [m['start'] - c['t_in'] for c, m in rows if m]; ms = [f['ms'] for f in frames if f['s']]
    if not a.quiet:
        for c, m in rows: print(f"{c['t_in']:7.1f} {c['name']:<24} " + (f"slab at {m['start']:7.2f} ({m['start'] - c['t_in']:+.2f}s, edited video {c['late']:+.2f}s) {m['side']:<5} {m['dur']:.2f}s match {m['inl']}" if m else '-- MISSED'))
        for e in left: c = cat.get(e['card_id']) or {}; print(f"  extra {e['start']:7.2f} {(cards.get(e['card_id']) or c).get('name', e['card_id']):<24} {c.get('set_name', '') if e['card_id'] not in cards else '':<16} {e['extra']:<6} match {e['inl']} size {e['area'] * 100:.1f}%")
    if tl:
        print(f"caught {len(late)}/{len(tl)}  extra slabs {len(left)} ({sum(e['extra'] == 'other' for e in left)} not near a known showing)  dropped as too late {len(stale)}")
        print(f"slab start after the card first shows: median {st.median(late):.2f}s, 90% within {np.percentile(late, 90):.2f}s, worst {max(late):.2f}s")
    else: print(len(ev), 'slabs (no hand-checked list to compare with)')
    print(f"frames used {used}/{len(frames)}; time to read a frame with cards: median {st.median(ms):.0f} ms, slowest 5% {np.percentile(ms, 95):.0f} ms")

def sheet(a):
    from PIL import Image, ImageDraw, ImageFont
    ev = [e for e in json.load(open(f'{a.out}/live_events.json')) if a.only == 'all' or e.get('extra')]; F = ImageFont.truetype('/System/Library/Fonts/Avenir Next Condensed.ttc', 22)
    names = {c['id']: c['name'] for f in os.listdir(f'{ROOT}/cache') if f.startswith('set_') for c in json.load(open(f'{ROOT}/cache/{f}'))['cards']}
    CW, CH, cols, rows = 640, 400, 3, 4
    for s in range(0, len(ev), cols * rows):
        S = Image.new('RGB', (cols * CW, rows * CH), '#222')
        for j, e in enumerate(ev[s:s + cols * rows]):
            raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f"{e['tf']:.3f}", '-i', a.video, '-frames:v', '1', '-vf', 'scale=640:360', '-f', 'image2pipe', '-c:v', 'png', '-'], capture_output=True).stdout
            fr = Image.open(__import__('io').BytesIO(raw)).convert('RGB'); x, y = (j % cols) * CW, (j // cols) * CH; S.paste(fr, (x, y + 34)); d = ImageDraw.Draw(S)
            art = Image.open(f"{ROOT}/cache/art_{e['card_id']}.png").convert('RGB').resize((116, 160)); S.paste(art, (x + 520, y + 34 + 196))
            d.text((x + 6, y + 4), f"{e['start']:.1f}s  {names.get(e['card_id'], e['card_id'])}  {e.get('extra', 'ok')}  match {e['inl']}  {e['area'] * 100:.1f}%", font=F, fill='white')
        S.save(f"{a.out}/sheet_{a.only}_{s // (cols * rows) + 1:02d}.jpg", quality=86)
    print(len(ev), 'slabs drawn')

ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='cmd', required=True)
x = sub.add_parser('scan'); x.add_argument('video'); x.add_argument('out'); x.add_argument('--sets', required=True, help='set ids, or "all" for every English card'); x.add_argument('--focus', default=''); x.add_argument('--only', action='store_true', help='with --focus: name cards from those sets only'); x.add_argument('--top', type=int, default=16, help='how many short-listed cards get the careful check'); x.add_argument('--fps', type=float, default=15); x.add_argument('--start', type=float, default=0); x.add_argument('--end', type=float); x.add_argument('--quality', type=int, default=85)
x = sub.add_parser('replay'); x.add_argument('out'); x.add_argument('project'); x.add_argument('--sets', default='gym1'); x.add_argument('--focus', default=''); x.add_argument('--printing', default='1st'); x.add_argument('--set', nargs='*', default=[]); x.add_argument('--quiet', action='store_true')
x = sub.add_parser('sheet'); x.add_argument('video'); x.add_argument('out'); x.add_argument('--only', default='extra')
a = ap.parse_args(); dict(scan=scan, replay=replay, sheet=sheet)[a.cmd](a)
