"""Test tool: the same pictures and the same cards through the Mac's phone app and the hosted one, then every difference.
usage: python3 hosted/test/compare.py pictures <dir>                      make the fixed test pictures (video frames, made-up phone views, one photo of three cards)
       python3 hosted/test/compare.py collect <dir> <out.json> [--local]   ask one version (--local: the Mac's helper, else SC_URL)
       python3 hosted/test/compare.py diff <a.json> <b.json>"""
import json, os, statistics as st, subprocess, sys, time
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE, f'{ROOT}/live/test']
cmd = sys.argv[1]
QUERIES = ['gengar', 'charizard base set 2', 'pikachu jungle', 'misty', "blaine's moltres", 'energy', '199', 'xyzzy', 'umbreon vmax', 'n']

def pick(n=60, seed=11):  # the same choice as phone_eval.py
    cards = json.load(open(f'{ROOT}/cache/all_en/index/cards.json')); rng = np.random.default_rng(seed); by = {}
    for c in cards: by.setdefault(c['set'], []).append(c)
    sets = sorted(by, key=lambda s: (by[s][0]['year'], s)); sets = [s for s in sets if len(by[s]) >= 40]; chosen = [sets[int(i)] for i in np.linspace(0, len(sets) - 1, 20)]; out = []
    for s in chosen: cs = by[s]; k = max(1, n // 20); idx = list(rng.choice(len(cs) * 3 // 4, size=k - 1, replace=False)) + [len(cs) - 1 - int(rng.integers(0, max(1, len(cs) // 10)))]; out += [cs[i] for i in idx[:k]]
    return out[:n]

if cmd == 'pictures':
    from phone_frames import synth, crop, table
    d = sys.argv[2]; os.makedirs(d, exist_ok=True); plan = []
    tl = [c for c in json.load(open(f'{ROOT}/projects/box75k/timeline.json')) if c.get('quad')]; gap = 2 / 15
    for i, c in enumerate(tl):
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-threads', '2', '-ss', f"{max(0, c['best_t'] - gap):.3f}", '-t', f'{gap * 3 + .01:.3f}', '-i', f'{ROOT}/videos/box75k.mp4', '-vf', f'fps={1 / gap:.3f},scale=1920:1080', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], capture_output=True).stdout
        fs = []
        for k, f in enumerate(np.frombuffer(raw, np.uint8).reshape(-1, 1080, 1920, 3)[:3]): fs.append(f'v{i:02d}_{k}.jpg'); open(f'{d}/{fs[-1]}', 'wb').write(crop(f, c['quad'])[0])
        for focus in ('gym1', ''): plan.append(dict(kind='video', want=c['card_id'], name=c['name'], focus=focus, files=fs))
    for i, c in enumerate(pick()):
        a = cv2.imread(f"{ROOT}/cache/all_en/art/{c['id']}.webp")
        if a is None: a = cv2.imread(f"{ROOT}/cache/art_{c['id']}.png")
        if a is None: a = cv2.imread(f"{ROOT}/cache/all_en/img/{c['set']}/{c['id']}.webp"); a = cv2.resize(a, None, fx=2.45, fy=2.45, interpolation=cv2.INTER_CUBIC); print('small picture used for', c['id'])
        hard = i % 2; fs = []
        for k in range(2): fs.append(f's{i:02d}_{k}.jpg'); open(f'{d}/{fs[-1]}', 'wb').write(synth(a, seed=1000 + i * 7 + k, fill=.55 if hard else .62, tilt=22 if hard else 14, turn=14, glare=.35 if hard else 0, blur=1.3 if hard else .8, noise=5 if hard else 3, quality=68 if hard else 80, thumb=bool(hard))[0])
        plan.append(dict(kind='made-up', want=c['id'], name=c['name'], focus='', files=fs))
    big = table(2000, 1500, np.random.default_rng(7))
    for i, cid in enumerate(('gym1-14', 'gym1-1', 'gym1-27')):
        tile = big[300:1200, 40 + i * 650:680 + i * 650]; big[300:1200, 40 + i * 650:680 + i * 650] = cv2.imdecode(np.frombuffer(synth(cv2.imread(f'{ROOT}/cache/art_{cid}.png'), 640, 900, fill=.8, seed=40 + i, tilt=6, turn=9, shift=.02, blur=0, noise=0, quality=95, bg=tile)[0], np.uint8), 1)
    cv2.imwrite(f'{d}/photo3.jpg', big, [cv2.IMWRITE_JPEG_QUALITY, 88]); open(f'{d}/table.jpg', 'wb').write(cv2.imencode('.jpg', table(720, 560, np.random.default_rng(3)))[1].tobytes())
    plan += [dict(kind='photo', files=['photo3.jpg'], focus=''), dict(kind='empty', files=['table.jpg'], focus='')]
    json.dump(plan, open(f'{d}/plan.json', 'w'), indent=1); print(len(plan), 'tests in', d)

if cmd == 'collect':
    d, out = sys.argv[2:4]
    if '--local' in sys.argv: from phone_client import PhoneClient as C
    else: from hosted_client import HostedClient as C
    c = C(); plan = json.load(open(f'{d}/plan.json')); R = dict(looks=[], cards={}, search={}, trips=[], ms=[])
    t = time.time(); s, h = c.json('api/hello'); R['hello'], R['first'] = h, round(time.time() - t, 2); print('first answer', R['first'], 's', h, flush=True)
    for i, p in enumerate(plan):
        c.sid = f'cmp{i:04d}{int(time.time()) % 100000:05d}abc'; got = first = None; each = []
        for k, f in enumerate(p['files']):
            t = time.time(); s, r = c.look(open(f'{d}/{f}', 'rb').read(), focus=p['focus'], one=int(p['kind'] == 'photo')); R['trips'].append((time.time() - t) * 1000)
            if s != 200: each.append(s); continue
            R['ms'].append(r['ms']); each.append(sorted([x['id'], x['match'], bool(x['ok'])] for x in r['found']))
            if r['hit'] and not got: got, first = r['hit'], k + 1
        R['looks'].append(dict(p, got=got and got['id'], got_name=got and got['name'], alts=sorted(a['id'] for a in got['alts']) if got else [], look=first, each=each))
    ids = sorted({p['want'] for p in plan if p.get('want')} | {x['got'] for x in R['looks'] if x['got']} | {'gym1-1', 'gym1-14', 'base1-4', 'sv03.5-199'})
    for cid in ids:
        for pr in ('1st', 'unlimited'): s, r = c.json(f'api/card/{cid}?p={pr}'); k = r and r['card']; R['cards'][f'{cid} {pr}'] = k and {x: k[x] for x in ('name', 'set', 'number', 'printing', 'rarity', 'year', 'set_total', 'raw', 'graded', 'score', 'score_by')}
    for q in QUERIES:
        for f in ('', 'gym1'): R['search'][f'{q}|{f}'] = [x['id'] for x in c.json('api/search?q=' + q.replace(' ', '%20').replace("'", '%27') + '&f=' + f)[1]]
    R['sets'] = c.json('api/sets')[1]; json.dump(R, open(out, 'w'), indent=1)
    for kind, foc in (('video', 'gym1'), ('video', ''), ('made-up', '')):
        L = [x for x in R['looks'] if x['kind'] == kind and x['focus'] == foc]; ok = sum(x['got'] == x['want'] for x in L); same = sum(bool(x['got']) and x['got'] != x['want'] and (x['want'] in x['alts'] or x['got_name'] == x['name']) for x in L); none = sum(not x['got'] for x in L)
        print(f"{kind} {foc or 'no set'}: {len(L)} cards, right {ok}, same picture or name in another set {same}, wrong {len(L) - ok - same - none}, not named {none}")
    print(f"finder's own time: median {st.median(R['ms']):.0f} ms, slowest 5% {np.percentile(R['ms'], 95):.0f}; there and back: median {st.median(R['trips']):.0f} ms, slowest 5% {np.percentile(R['trips'], 95):.0f}; cards priced {sum(bool(v and v['raw']) for v in R['cards'].values())} of {len(R['cards'])}")

if cmd == 'diff':
    a, b = (json.load(open(x)) for x in sys.argv[2:4]); n = 0
    for x, y in zip(a['looks'], b['looks']):
        if x['got'] != y['got'] or x['look'] != y['look']: n += 1; print(f"  name: {x['kind']} {x['focus'] or 'no set'} {x.get('want')}: {x['got']} (look {x['look']}) | {y['got']} (look {y['look']})")
    print(f"names: {n} of {len(a['looks'])} differ; single looks with any difference in cards or match counts: {sum(p != q for x, y in zip(a['looks'], b['looks']) for p, q in zip(x['each'], y['each']))} of {sum(len(x['each']) for x in a['looks'])}")
    n = 0
    for k in sorted(set(a['cards']) | set(b['cards'])):
        p, q = a['cards'].get(k, 'not asked'), b['cards'].get(k, 'not asked')
        if p != q: n += 1; print(f'  facts: {k}: ' + ('; '.join(f'{f}: {p[f]} | {q[f]}' for f in p if p[f] != q[f]) if isinstance(p, dict) and isinstance(q, dict) else f'{str(p)[:80]} | {str(q)[:80]}'))
    print(f"prices, scores and facts: {n} of {len(a['cards'])} differ"); print('search:', sum(a['search'][k] != b['search'][k] for k in a['search']), 'of', len(a['search']), 'differ; set list the same:', a['sets'] == b['sets'])
