"""Several real card pictures in one shot, read by the real scanner: who gets the slab, and what is counted. usage: spread.py <out_dir>"""
import os, sys, numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(f'{HERE}/../../..'); sys.path.insert(0, f'{ROOT}/live')
from core import AllMatcher, Director
m = AllMatcher(focus=['base1'], only=True); names = {c['id']: c['name'] for c in m.cards}; os.makedirs(sys.argv[1], exist_ok=True)
def shot(cards, seed):  # (number, x, y, height, turn)
    r = np.random.default_rng(seed); f = np.full((1080, 1920, 3), (90, 100, 105), np.uint8)
    for n, x, y, h, deg in cards:
        p = f'{ROOT}/cache/art_base1-{n}.png'; im = cv2.imread(p if os.path.exists(p) else f'{ROOT}/cache/all_en/art/base1-{n}.webp')[:, :, :3]; k = h / im.shape[0]
        M = cv2.getRotationMatrix2D((im.shape[1] / 2, im.shape[0] / 2), deg, k); M[:, 2] += (x - im.shape[1] / 2, y - im.shape[0] / 2)
        a = cv2.warpAffine(np.full(im.shape[:2], 255, np.uint8), M, (1920, 1080)); f[a > 128] = cv2.warpAffine(im, M, (1920, 1080), flags=cv2.INTER_AREA)[a > 128]
    return np.clip(cv2.GaussianBlur(f, (0, 0), 1) + r.normal(0, 5, f.shape), 0, 255).astype(np.uint8)
S = dict(big_and_pile=[(58, 330, 300, 270, 10), (63, 380, 760, 270, -14), (46, 1590, 330, 270, 8), (4, 960, 560, 760, 3)],
         fan_of_five=[(44, 330, 560, 430, 14), (42, 650, 520, 430, 7), (3, 970, 500, 430, 0), (24, 1290, 520, 430, -7), (35, 1610, 560, 430, -14)],
         two_equal=[(10, 650, 540, 640, 4), (15, 1270, 540, 640, -4)])
for name, cards in S.items():
    v = m.view(focus=['base1'], only=True, gate='auto'); fr = [v.look(shot(cards, i)) for i in range(8)]; d = Director(ready=lambda c: True, score=lambda c: 3, min_art=.6, strong_art=.7); t, out = 0, []
    while t < 8: out += [f"{names[c[1]['card_id']]} {t:.1f}s" for c in d.frame(t, fr[int(t * 15) % 8]) if c[0] == 'show']; t += 1 / 15
    cv2.imwrite(f'{sys.argv[1]}/{name}.jpg', cv2.resize(shot(cards, 0), (960, 540))); print(name, '| in the shot', len(cards), '| named', sorted({names[s['id']] for x in fr for s in x}), '| slabs', out, '| slowest look', round(max(v.ms.values())), 'ms')
