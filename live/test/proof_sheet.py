"""Test tool: one picture per slab the live helper showed, taken a moment after it came on, to check by eye.
usage: python3 proof_sheet.py <helper_log.jsonl> <out.jpg> --shots <dir of headless.mjs pictures>          [--after 0.7] [--since T] [--until T]
       python3 proof_sheet.py <helper_log.jsonl> <out.jpg> --video <recording> --video-start <unix time>   [--after 0.7] [--since T]"""
import argparse, glob, json, os, subprocess
from PIL import Image, ImageDraw, ImageFont
ap = argparse.ArgumentParser(); ap.add_argument('log'); ap.add_argument('out'); ap.add_argument('--shots'); ap.add_argument('--video'); ap.add_argument('--video-start', type=float)
ap.add_argument('--after', type=float, default=.7); ap.add_argument('--since', type=float, default=0); ap.add_argument('--until', type=float, default=9e12); ap.add_argument('--cols', type=int, default=3); a = ap.parse_args()
ev = [json.loads(l) for l in open(a.log)]; shows = [e for e in ev if e.get('ev') == 'show' and a.since <= e['t'] <= a.until]
F = ImageFont.truetype('/System/Library/Fonts/Avenir Next Condensed.ttc', 24); CW, CH = 640, 360
files = sorted((os.path.getmtime(f), f) for f in glob.glob(f'{a.shots}/*.jpg')) if a.shots else []
def grab(t):
    if a.shots:
        m = min(files, key=lambda x: abs(x[0] - t)); return (Image.open(m[1]), m[0] - t) if abs(m[0] - t) < .5 else (None, 0)
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{t - a.video_start:.3f}', '-i', a.video, '-frames:v', '1', '-f', 'image2pipe', '-c:v', 'png', '-'], capture_output=True).stdout
    return (Image.open(__import__('io').BytesIO(raw)), 0) if raw else (None, 0)
rows = (len(shows) + a.cols - 1) // a.cols; S = Image.new('RGB', (a.cols * CW, rows * (CH + 34)), '#222'); d = ImageDraw.Draw(S); n = 0
for j, e in enumerate(shows):
    im, off = grab(e['t'] + a.after); x, y = (j % a.cols) * CW, (j // a.cols) * (CH + 34)
    d.text((x + 6, y + 3), f"{j + 1}. {e['name']}  video {e['media']:.1f}s  {e['side']}" + ('' if im else '  NO PICTURE'), font=F, fill='white')
    if im: S.paste(im.convert('RGB').resize((CW, CH)), (x, y + 34)); n += 1
S.save(a.out, quality=88); print(len(shows), 'slabs,', n, 'pictures ->', a.out)
