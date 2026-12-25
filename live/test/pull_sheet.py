"""Test tool: for the second test video, show what the camera inset looked like next to the card each slab named.
usage: python3 pull_sheet.py   (reads live/test/pull/live_events.json)"""
import io, json, os, re, subprocess
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
cat = {c['id']: c for c in json.load(open(f'{ROOT}/cache/all_en/index/cards.json'))}; safe = lambda s: re.sub(r'[^A-Za-z0-9._-]', '_', s)
ev = json.load(open(f'{HERE}/pull/live_events.json')); F = ImageFont.truetype('/System/Library/Fonts/Avenir Next Condensed.ttc', 22); CW, CH, cols = 620, 300, 4
S = Image.new('RGB', (cols * CW, ((len(ev) + cols - 1) // cols) * CH), '#222'); d = ImageDraw.Draw(S)
for j, e in enumerate(ev):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f"{e['tf']:.3f}", '-i', f'{ROOT}/videos/biggest_pull.mp4', '-frames:v', '1', '-vf', 'crop=880:520:1040:560', '-f', 'image2pipe', '-c:v', 'png', '-'], capture_output=True).stdout
    c = cat[e['card_id']]; x, y = (j % cols) * CW, (j // cols) * CH
    S.paste(Image.open(io.BytesIO(raw)).convert('RGB').resize((440, 260)), (x, y + 34)); S.paste(Image.open(f"{ROOT}/cache/all_en/img/{safe(c['set'])}/{safe(c['id'])}.webp").convert('RGB').resize((170, 234)), (x + 444, y + 34))
    d.text((x + 6, y + 4), f"{e['start']:.1f}s  {c['name']}  ({c['set_name']} {c['number']})  match {e['inl']}", font=F, fill='white')
S.save(f'{HERE}/sheet_second_video.jpg', quality=88); print(len(ev), 'slabs drawn')
