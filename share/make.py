"""Put the shareable copy together in share/repo/, the only folder that goes to the shared GitHub repository (live-card-overlay).
usage: python3 share/make.py
Kept back on purpose: recognition (live/core.py, tools/scan.py), the index and its builders, prices and the score (config/, tools/lookup.py), the phone app, the hosted app.
Only the files named here can get in. It stops if something private or from the kept-back list turns up."""
import os, re, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); OUT = f'{HERE}/repo'; SRC = f'{HERE}/files'
MINE = ['README.md', 'LICENSE', 'requirements.txt', 'config/engine.env.example', 'demo/cards.json', 'live/server.py', 'live/engine.py', 'live/slabs.py', 'live/obs.py', 'live/web/panel.html']  # obs.py and panel.html are kept as shared on 22 Dec 2026: the dark look and the camera list are not in the shared copy yet
SAME = {'live/session.py': 'live/session.py', 'live/web/overlay_classic.html': 'live/web/overlay.html', 'tools/graphic.html': 'live/web/graphic.html'}
OBS = [("CFG = os.path.expanduser('~/Library/Application Support/obs-studio/plugin_config/obs-websocket/config.json')",
        "CFG = next(p for p in (os.path.expandvars(r'%APPDATA%\\obs-studio\\plugin_config\\obs-websocket\\config.json') if os.name == 'nt' else '', os.path.expanduser('~/Library/Application Support/obs-studio/plugin_config/obs-websocket/config.json') if sys.platform == 'darwin' else '', os.path.expanduser('~/.config/obs-studio/plugin_config/obs-websocket/config.json')) if p)"),
       ('import base64, hashlib, json, os, threading, time, uuid', 'import base64, hashlib, json, os, sys, threading, time, uuid')]
PANEL = [("""<h2>Phone app</h2>
<div class="row"><div class="t"><b id="phstate">–</b><span id="phsub">Point a phone at a card and see its slab and prices.</span></div><button id="phpage">Link and QR code</button><button id="phtoggle">Switch on</button></div>
""", ''),
 ("""$('#phpage').onclick=()=>window.open('/phone','_blank');$('#phtoggle').onclick=()=>post('/api/phone',{on:!(S&&S.phone.on)}).then(tick).catch(x=>note(x.message,true));""", ''),
 ("""  $('#phstate').textContent=s.phone.on?'On'+(s.phone.phones?' · '+s.phone.phones+(s.phone.phones===1?' phone':' phones')+' using it':''):s.phone.error?'Could not start: '+s.phone.error:'Off';$('#phtoggle').textContent=s.phone.on?'Switch off':'Switch on';
""", ''),
 ("ok=o.connected||s.feed==='page';$('#dot').className='dot'+(ok&&s.feed?' ok':'');", "ok=o.connected&&!s.engine;$('#dot').className='dot'+(ok?' ok':'');"),
 ("$('#obs').textContent=s.camera==='none'?'No stream camera (phone app only)':!o.on?'Test page camera':o.connected?'OBS connected':'OBS not connected';$('#cam').textContent=o.source||(s.feed==='page'?'test page':'none');",
  "$('#obs').textContent=(s.demo?'Demo · ':'')+(o.connected?'OBS connected':'OBS not connected');$('#cam').textContent=o.source||'none';"),
 ("  if(o.on&&!o.connected)why=", "  if(s.engine)why=s.engine;else if(o.on&&!o.connected)why="),
 ("else if(!s.overlays&&s.camera!=='none')why=", "else if(!s.overlays)why=")]
PRIVATE = [r'/Users/', r'\.vercel\.app', r'(?i)jamescurtis|brainrival|that90sbox|retrocapsule|nerdiac', r'(?i)steve-animations|box75k', r'BEGIN [A-Z ]*PRIVATE KEY', r'gh[opsu]_\w{20}', r'(?i)poketrace|pricecharting|tcgcsv|PPT_API|pokemonpricetracker',
           r'(?i)\bSIFT\b|rootsift|homography|knnSearch|flann|shortlist|check_desc|vocab\.npy|art_window', r'(?i)value_ceiling|"iconic"', r'\b(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.\d+\.\d+(\.\d+)?\b']

def swap(name, t, pairs):
    for a, b in pairs:
        if t.count(a) != 1: sys.exit(f'{name}: expected once, found {t.count(a)} times: {a[:90]}')
        t = t.replace(a, b)
    return t
def put(name, text): os.makedirs(os.path.dirname(f'{OUT}/{name}') or OUT, exist_ok=True); open(f'{OUT}/{name}', 'w', encoding='utf-8').write(text)
def read(p): return open(p, encoding='utf-8').read()

os.makedirs(OUT, exist_ok=True)
for n in os.listdir(OUT):  # clean, but keep the git history
    if n != '.git': shutil.rmtree(f'{OUT}/{n}') if os.path.isdir(f'{OUT}/{n}') else os.remove(f'{OUT}/{n}')
for n in MINE: put(n, read(f'{SRC}/{n}'))
put('.gitignore', read(f'{SRC}/gitignore'))
for a, b in SAME.items(): put(b, read(f'{ROOT}/{a}'))


secrets = []
for p in ('hosted/private/link.json', 'live/phone/link.json'):
    if os.path.exists(f'{ROOT}/{p}'): secrets += re.findall(r'"key":\s*"([^"]+)"', read(f'{ROOT}/{p}'))
if os.path.exists(f'{ROOT}/config/keys.env'): secrets += [v for v in re.findall(r'=\s*(\S{12,})', read(f'{ROOT}/config/keys.env'))]
names = sorted(os.path.relpath(os.path.join(d, x), OUT) for d, _, fs in os.walk(OUT) for x in fs if '/.git/' not in d + '/'); bad = []
for n in names:
    t = read(f'{OUT}/{n}'); bad += [f'{n}: a private key' for s in secrets if s in t] + [f'{n}: "{m.group(0)}"' for r in PRIVATE for m in [re.search(r, t)] if m]
if bad: sys.exit('NOT READY, private or kept-back things found:\n  ' + '\n  '.join(bad))
print(f'share/repo is ready: {len(names)} files, {sum(os.path.getsize(f"{OUT}/{n}") for n in names) // 1024} KB; checked for {len(secrets)} keys and {len(PRIVATE)} patterns'); print('\n'.join('  ' + n for n in names))
