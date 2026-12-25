"""Test tool: a sheet of OBS pictures from an obs_stage.py watch run: the picture just before and just after each pack move, plus chosen moments.
usage: python3 watch_sheet.py <watch_dir> <out.jpg> [--at 446,452] [--cols 4] [--width 360]"""
import argparse, bisect, glob, json, os
from PIL import Image, ImageDraw, ImageFont
ap = argparse.ArgumentParser(); ap.add_argument('dir'); ap.add_argument('out'); ap.add_argument('--at', default=''); ap.add_argument('--cols', type=int, default=4); ap.add_argument('--width', type=int, default=360); a = ap.parse_args()
d = json.load(open(f'{a.dir}/watch.json')); rows = d['rows']
pics = sorted((float(os.path.basename(p)[:-4]), p) for p in glob.glob(f'{a.dir}/pics/*.jpg')); ts = [t for t, _ in pics]
pack = lambda t: next((r['pack'] for r in reversed(rows) if r['media'] <= t), rows[0]['pack'])
want = []
for r0, r1 in zip(rows, rows[1:]):
    if r1['pack'] != r0['pack']:
        i = bisect.bisect_right(ts, r1['media']) - 1  # the last picture taken while the old number still showed, and the first with the new one
        while i >= 0 and pack(ts[i]) == r1['pack']: i -= 1
        if i >= 0: want.append((pics[i], f"{ts[i]:.1f}s  pack {pack(ts[i])}, quiet"))
        j = bisect.bisect_left(ts, r1['media'])
        while j < len(ts) and pack(ts[j]) != r1['pack']: j += 1
        if j < len(ts): want.append((pics[j], f"{ts[j]:.1f}s  moved to pack {r1['pack']}"))
for t in [float(x) for x in a.at.split(',') if x]:
    k = min(range(len(ts)), key=lambda k: abs(ts[k] - t)); want.append((pics[k], f'{ts[k]:.1f}s  pack {pack(ts[k])}'))
W = a.width; Hh = round(W * d['canvas'][1] / d['canvas'][0]); cap = 40; F = ImageFont.truetype('/System/Library/Fonts/Avenir Next Condensed.ttc', 24)
S = Image.new('RGB', (a.cols * W, ((len(want) + a.cols - 1) // a.cols) * (Hh + cap)), '#1b1b1b'); dr = ImageDraw.Draw(S)
for n, ((t, p), label) in enumerate(want):
    x, y = (n % a.cols) * W, (n // a.cols) * (Hh + cap); S.paste(Image.open(p).convert('RGB').resize((W, Hh)), (x, y + cap)); dr.text((x + 8, y + 7), label, font=F, fill='white')
S.save(a.out, quality=88); print(len(want), 'pictures ->', a.out)
