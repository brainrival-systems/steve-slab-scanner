"""Test tool: on stretches of a video, compare the all-cards matcher with the single-set matcher's earlier answers, frame by frame.
usage: python3 eval_all.py [--focus gym1] [--stretch 217:312 365:461] [--fps 5] [--top 12] [--gate auto]
Truth = live/test/full/frames.jsonl (the Gym-Heroes-only scan of videos/box75k.mp4)."""
import argparse, collections, json, os, statistics as st, subprocess, sys, time
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); LIVE = os.path.dirname(HERE); ROOT = os.path.dirname(LIVE); sys.path.insert(0, LIVE)
from core import AllMatcher
ap = argparse.ArgumentParser(); ap.add_argument('--focus', default=''); ap.add_argument('--stretch', nargs='*', default=['217:312', '365:461']); ap.add_argument('--fps', type=float, default=5)
ap.add_argument('--top', type=int, default=16); ap.add_argument('--soft', type=int, default=3); ap.add_argument('--checks', type=int, default=32); ap.add_argument('--cut', type=float, default=.25); ap.add_argument('--ratio', type=float, default=.8); ap.add_argument('--gate', default='auto'); ap.add_argument('--video', default=f'{ROOT}/videos/box75k.mp4'); a = ap.parse_args()
truth = {round(f['t'], 2): f['s'] for f in map(json.loads, open(f'{HERE}/full/frames.jsonl'))}
t0 = time.time(); m = AllMatcher(focus=[x for x in a.focus.split(',') if x], top=a.top, gate=a.gate, soft=a.soft, checks=a.checks, cut=a.cut, ratio=a.ratio); print(f'index loaded in {time.time() - t0:.1f}s: {len(m.ids)} cards, {len(m.vocab)} words', flush=True)
name = {c['id']: f"{c['name']} ({c['set_name']} {c['number']})" for c in m.cards}; W, H = 1920, 1080
n = good = 0; rank = []; same = wrong = none = 0; ms = collections.defaultdict(list); tot = []; extra = collections.Counter(); wrongs = collections.Counter(); inl_pairs = []; other_frames = 0
for sp in a.stretch:
    s0, s1 = map(float, sp.split(':'))
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', str(s0), '-t', str(s1 - s0), '-i', a.video, '-vf', f'fps={a.fps},scale={W}:{H}', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE, bufsize=W * H * 3); k = 0
    while True:
        b = p.stdout.read(W * H * 3)
        if len(b) < W * H * 3: break
        t = round(s0 + k / a.fps, 2); k += 1; f = cv2.imdecode(cv2.imencode('.jpg', np.frombuffer(b, np.uint8).reshape(H, W, 3), [cv2.IMWRITE_JPEG_QUALITY, 85])[1], 1)
        c = time.perf_counter(); got = m.look(f); tot.append((time.perf_counter() - c) * 1000); n += 1
        for kk, v in m.ms.items(): ms[kk].append(v)
        tr = [s for s in truth.get(t, []) if s['inl'] >= 12 and s['art'] >= .5 and s['area'] >= .011]; ids = {s['id'] for s in got if s['art'] >= .45}
        for s in tr:
            good += 1; sc = getattr(m, 'last_score', None)
            if sc is not None and s['id'] in m.at: rank.append(int((sc > sc[m.at[s['id']]]).sum()) + 1)
            else: rank.append(99999)
            g = next((x for x in got if x['id'] == s['id']), None)
            if g: same += 1; inl_pairs.append((s['inl'], g['inl']))
            elif any(s['id'] in x.get('alts', []) for x in got): wrong += 1; wrongs[name[next(x['id'] for x in got if s['id'] in x.get('alts', []))] + '  instead of  ' + name[s['id']]] += 1
            else: none += 1
        tids = {s['id'] for s in truth.get(t, [])}
        for x in got:
            if x['art'] >= .45 and x['id'] not in tids and not (set(x.get('alts', [])) & tids): extra[name[x['id']]] += 1
    p.wait()
r = np.array(rank); print(f'{n} frames; {good} clear sightings by the single-set matcher')
print(f'true card in the short list: 1st {np.mean(r == 1) * 100:.0f}%  top 5 {np.mean(r <= 5) * 100:.0f}%  top {a.top} {np.mean(r <= a.top) * 100:.0f}%  top 50 {np.mean(r <= 50) * 100:.0f}%')
print(f'all-cards answer: same card {same} ({same / good * 100:.0f}%), same picture from another set {wrong}, nothing {none}')
print('match strength (single-set vs all-cards): median', st.median(x for x, _ in inl_pairs), 'vs', st.median(y for _, y in inl_pairs))
print(f'time per frame: median {st.median(tot):.0f} ms, slowest 5% {np.percentile(tot, 95):.0f} ms  (' + ', '.join(f'{k} {st.median(v):.0f}' for k, v in ms.items()) + ')')
print(f'SUMMARY soft={a.soft} checks={a.checks} top={a.top} cut={a.cut} ratio={a.ratio} focus={a.focus or None}: same {same / good * 100:.0f}%  other-set {wrong}  none {none}  top{a.top} {np.mean(r <= a.top) * 100:.0f}%  {st.median(tot):.0f} ms')
print('same picture, other set:', wrongs.most_common(8)); print('cards named that the single-set matcher did not see:', sum(extra.values()), 'frames;', extra.most_common(12))
