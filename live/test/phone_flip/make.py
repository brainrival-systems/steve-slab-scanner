"""A full-screen phone video of made-up 1st Edition Base Set packs flipped at Steve's pace, to hold in front of the stream camera.
python3 make.py plan | seg <n> <out> | still <t> <out>     (run.sh renders all the parts and joins them)
Card pictures: the slab art in cache/. Gaps between cards follow projects/box75k/timeline.json (Steve's real box video)."""
import json, os, subprocess, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(f'{HERE}/../../..')
W, H, FPS = 1080, 2346, 60; CW = 900; CH = round(CW * 825 / 600); cv2.setNumThreads(2)
# (card number, seconds it is the top card, how it leaves): slide = up and off, whip = thrown off in a blink, tuck = pulled off to the side, close = held up to the camera first
PACKS = [
  [(56,2.9,'slide'),(68,3.4,'close'),(43,2.4,'slide'),(65,2.1,'tuck'),(35,2.2,'slide'),(66,2.6,'slide'),(32,2.4,'tuck'),(91,1.3,'slide'),(59,1.5,'slide'),(97,.6,'whip'),(18,3.4,'close')],
  [(57,.8,'whip'),(47,1.2,'slide'),(61,.35,'whip'),(52,1.0,'slide'),(28,1.4,'tuck'),(94,.4,'whip'),(48,.9,'slide'),(38,1.3,'slide'),(23,1.6,'slide'),(102,.45,'whip'),(3,4.6,'close')],
  [(58,4.8,'close'),(50,2.1,'slide'),(53,.5,'whip'),(29,2.1,'tuck'),(63,3.0,'close'),(95,.7,'whip'),(42,2.6,'slide'),(67,.35,'whip'),(24,2.2,'slide'),(101,.8,'slide'),(10,5.2,'close')],
  [(60,.8,'whip'),(62,1.0,'slide'),(44,1.3,'slide'),(36,.9,'slide'),(69,.3,'whip'),(46,1.7,'tuck'),(93,.5,'whip'),(39,1.0,'slide'),(98,.4,'whip'),(26,1.6,'slide'),(4,7.0,'close')]]
MOVE = dict(slide=.30, close=.32, tuck=.36, whip=.13); LEAD = [4.5, 3.2, 3.2, 3.2]; TAIL = 1.2
rng = np.random.default_rng(7); JIT = {c[0]: (rng.uniform(-4.5, 4.5), rng.uniform(-16, 16), rng.uniform(-26, 26), rng.uniform(0, 6.28)) for p in PACKS for c in p}
def segs():
    t0 = 0; out = []
    for k, p in enumerate(PACKS):
        t = LEAD[k]; cs = []
        for n, hold, how in p: cs.append(dict(n=n, a=t, b=t + hold, how=how)); t += hold
        out.append(dict(t0=t0, len=t + MOVE['slide'] + TAIL, cards=cs)); t0 += out[-1]['len']
    return out
def ease(x): x = min(1, max(0, x)); return x * x * (3 - 2 * x)

def art(n):
    p = f'{ROOT}/cache/art_base1-{n}.png'; p = p if os.path.exists(p) else f'{ROOT}/cache/all_en/art/base1-{n}.webp'
    im = cv2.resize(cv2.imread(p)[:, :, :3], (CW, CH), interpolation=cv2.INTER_CUBIC)
    m = np.zeros((CH, CW), np.uint8); r = 34; cv2.rectangle(m, (r, 0), (CW - r, CH), 255, -1); cv2.rectangle(m, (0, r), (CW, CH - r), 255, -1)
    for x in (r, CW - r - 1):
        for y in (r, CH - r - 1): cv2.circle(m, (x, y), r, 255, -1, cv2.LINE_AA)
    return im, m
def table():
    y, x = np.mgrid[0:H, 0:W].astype(np.float32); g = 1.06 - .30 * np.hypot((x - W * .4) / W, (y - H * .35) / H)
    n = cv2.GaussianBlur(np.random.default_rng(1).normal(0, 9, (H, W)).astype(np.float32), (0, 0), 1.4)
    return np.clip(np.float32([112, 124, 130]) * g[..., None] + n[..., None], 0, 255).astype(np.uint8)
HOLO = {3, 4, 10}; yy, xx = np.mgrid[0:CH, 0:CW].astype(np.float32)
def sheen(im, n, t):  # a soft light band wandering over the card, stronger over a holo's picture
    c = (np.sin(t * 1.1 + JIT[n][3]) * .75 + .5) * (CW + CH); band = np.exp(-((xx + yy * .8 - c) / 190) ** 2) * (26 if n not in HOLO else 34)
    if n in HOLO: band[int(CH * .1):int(CH * .5), int(CW * .1):int(CW * .9)] *= 2.1
    return np.clip(im + band[..., None], 0, 255).astype(np.uint8)

def pose(c, t):
    """centre x, y, turn (degrees), size of a card at time t"""
    r, dx, dy, ph = JIT[c['n']]; L = c['b'] - c['a']; u = t - c['a']
    x, y = W / 2 + dx + 5 * np.sin(t * 1.7 + ph), H / 2 + dy + 6 * np.sin(t * 1.3 + ph); s = 1.0; r = r + .8 * np.sin(t * 1.1 + ph)
    if c['how'] == 'close' and u > 0: k = ease(u / .5) * (1 - ease((u - L + .45) / .45)); s += .11 * k; r *= 1 - .7 * k
    e = (t - c['b']) / MOVE[c['how']]
    if e > 0:
        e = min(1, e); e = e * e * .6 + e * .4; d = 1 if JIT[c['n']][3] > 3.14 else -1
        if c['how'] == 'tuck': x += d * 1250 * e; y -= 160 * e; r += d * 16 * e
        elif c['how'] == 'whip': x += d * 900 * e; y -= 2100 * e; r += d * 34 * e
        else: y -= 2050 * e; x += d * 240 * e; r += d * 13 * e
    return x, y, r, s
def put(f, c, t, arts, sh=None):
    x, y, r, s = pose(c, t); M = cv2.getRotationMatrix2D((CW / 2, CH / 2), r, s); M[:, 2] += (x - CW / 2, y - CH / 2)
    im, m = arts[c['n']]; m2 = cv2.warpAffine(m, M, (W, H), flags=cv2.INTER_LINEAR); ys = np.flatnonzero(m2.max(1))
    if not len(ys): return f
    a, b = ys[0], ys[-1] + 1; M2 = M.copy(); M2[1, 2] -= a
    p = cv2.warpAffine(im if sh is None else sh, M2, (W, b - a), flags=cv2.INTER_LINEAR); k = m2[a:b]
    f = f.copy(); a2, b2 = max(0, a - 20), min(H, b + 40)  # shadow
    q = cv2.resize(m2[a2:b2], None, fx=.125, fy=.125, interpolation=cv2.INTER_AREA); q = cv2.resize(cv2.GaussianBlur(q, (0, 0), 2.5), (W, b2 - a2)); q = np.roll(q, (12, 8), (0, 1))
    f[a2:b2] = cv2.multiply(f[a2:b2], cv2.merge([255 - (q // 2)] * 3), scale=1 / 255)
    k3 = cv2.merge([k] * 3); f[a:b] = cv2.add(cv2.multiply(p, k3, scale=1 / 255), cv2.multiply(f[a:b], 255 - k3, scale=1 / 255)); return f
def text(f, s, y, z, col=(245, 245, 245)):
    w = cv2.getTextSize(s, cv2.FONT_HERSHEY_DUPLEX, z, 4)[0][0]; cv2.putText(f, s, ((W - w) // 2, y), cv2.FONT_HERSHEY_DUPLEX, z, (40, 40, 40), 12, cv2.LINE_AA); cv2.putText(f, s, ((W - w) // 2, y), cv2.FONT_HERSHEY_DUPLEX, z, col, 4, cv2.LINE_AA)
def frame(k, sg, t, bg, arts):
    cs = sg['cards']; first = cs[0]['a']
    if t < first - .35:
        f = bg.copy(); text(f, f'PACK {k + 1} OF {len(PACKS)}', H // 2 - 60, 2.6)
        if k == 0: text(f, 'Aim the camera at this screen', H // 2 + 60, 1.7); text(f, f'Starting in {int(np.ceil(first - t))}', H // 2 + 170, 1.7)
        return f
    drop = 1 - ease((t - first + .35) / .35)  # the pack comes in from below
    i = next((j for j, c in enumerate(cs) if t < c['b'] + MOVE[c['how']]), len(cs)); live = cs[i:i + 3]; f = bg
    if not live: return bg.copy()
    def lay(f, c, tt, sh=None):
        if drop: M = np.float32([[1, 0, 0], [0, 1, 1900 * drop]]); g = put(bg, c, tt, arts, sh); return cv2.warpAffine(g, M, (W, H), borderMode=cv2.BORDER_REPLICATE)
        return put(f, c, tt, arts, sh)
    if drop: return lay(bg, live[0], t)
    for c in reversed(live[1:]): f = lay(f, c, t, sheen(arts[c['n']][0], c['n'], t) if c is live[1] and t > live[0]['b'] else None)
    c = live[0]; sh = sheen(arts[c['n']][0], c['n'], t)
    if t <= c['b']: return lay(f, c, t, sh)
    acc = np.zeros((H, W, 3), np.float32); N = 5  # moving fast: blur it the way a real shutter does
    for j in range(N): cv2.accumulate(lay(f, c, t + j / N * .6 / FPS, sh), acc)
    return (acc / N).astype(np.uint8)
def load(sg): return {c['n']: art(c['n']) for c in sg['cards']}
S = segs(); cmd = sys.argv[1]
if cmd == 'plan':
    names = {c['id']: c['name'] for c in json.load(open(f'{ROOT}/cache/all_en/index/cards.json')) if c['set'] == 'base1'}; tl = []
    for k, sg in enumerate(S):
        for c in sg['cards']: a, b = sg['t0'] + c['a'], sg['t0'] + c['b']; tl.append(dict(card_id=f"base1-{c['n']}", name=names[f"base1-{c['n']}"], pack=k + 1, t_in=round(a, 2), t_out=round(b, 2), how=c['how'], start=round(a, 2), dur=round(max(1.25, b - a), 2), late=0))
    json.dump(tl, open(f'{HERE}/timeline.json', 'w'), indent=1); print(len(tl), 'cards,', len({c['card_id'] for c in tl}), 'different,', round(S[-1]['t0'] + S[-1]['len'], 1), 'seconds')
elif cmd == 'still':
    t = float(sys.argv[2]); k = max(j for j, s in enumerate(S) if s['t0'] <= t); cv2.imwrite(sys.argv[3], cv2.resize(frame(k, S[k], t - S[k]['t0'], table(), load(S[k])), None, fx=.35, fy=.35, interpolation=cv2.INTER_AREA))
elif cmd == 'seg':
    k = int(sys.argv[2]); sg = S[k]; bg, arts = table(), load(sg)
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'hevc_videotoolbox', '-b:v', '1900k', '-maxrate', '6000k', '-g', '120', '-tag:v', 'hvc1', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', sys.argv[3]], stdin=subprocess.PIPE)
    for i in range(round(sg['len'] * FPS)): p.stdin.write(frame(k, sg, i / FPS, bg, arts).tobytes())
    p.stdin.close(); sys.exit(p.wait())
