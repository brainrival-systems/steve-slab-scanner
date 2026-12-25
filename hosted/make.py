"""Put the hosted phone app together: copies exactly the files it needs into hosted/site/, which is the only folder that is uploaded.
usage: python3 hosted/make.py
Nothing outside the lists below can end up online. The app page is the local one (live/web/phone.html) with its Mac and Wi-Fi wording
changed; if the local page changes so that a replacement no longer fits, this stops and says which one."""
import os, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); SITE = f'{HERE}/site'
COPY = ['live/core.py', 'live/phone.py', 'live/web/phone_icon_180.png', 'live/web/phone_icon_192.png', 'live/web/phone_icon_512.png', 'tools/graphic.html', 'tools/lookup.py', 'tools/scan.py',
        'config/config.json', 'config/graded_comps.csv'] + [f'cache/all_en/index/{x}' for x in ('cards.json', 'check_desc.npy', 'check_kp.npy', 'inv.npz', 'vocab.npy')]
MAYBE = ['config/steve_scores.json', 'config/psa10_public.csv', 'config/first_edition.csv']; FROM_HERE = ['app.py', 'vercel.json', 'pyproject.toml', '.python-version', '.vercelignore']

PAGE = [
 ('The camera picture goes to the card helper on the Mac, which names the card;', 'The camera picture goes to the hosted card finder, which names the card;'),
 ('// ---- looking: a few pictures a second go to the Mac ----', '// ---- looking: a few pictures a second go to the card finder ----'),
 # waking up: a hosted copy that has been idle needs some seconds to load the card index, so the first answers get more time
 ("t=setTimeout(()=>c.abort(),ms||7000);", "t=setTimeout(()=>c.abort(),Math.max(ms||7000,linkOK?12000:60000));"),
 ("  try{const r=await fetch(path,Object.assign({signal:c.signal,cache:'no-store'},opt||{}));", "  try{const r=await fetch(path,Object.assign({signal:c.signal,cache:'no-store'},opt||{}));const ct=r.headers.get('content-type')||'';if(r.ok&&!ct.includes('json'))throw Error('not an answer');"),
 # card pictures come three at a time: a burst of requests makes Vercel start extra copies, each of which has to load the whole index
 ('aria-label="${esc(x.name)}, ${esc(x.set)}"><img src="thumb/', 'aria-label="${esc(x.name)}, ${esc(x.set)}"><img ${pic(x.id)}src="thumb/'),
 ('data-id="${esc(c.id)}"><img src="thumb/', 'data-id="${esc(c.id)}"><img ${pic(c.id)}src="thumb/'),
 ("const T={};window.SC=T;", "const had=new Set(),queue=[];let busy=0;const pic=id=>had.has(id)?'':`data-pic=\"${esc(id)}\" data-`;\nfunction pics(){while(busy<3&&queue.length){const im=queue.shift();if(!im.isConnected)continue;busy++;im.onload=im.onerror=e=>{if(e.type==='load')had.add(im.dataset.pic);busy--;im.onload=im.onerror=null;pics()};im.removeAttribute('loading');im.src='thumb/'+enc(im.dataset.pic)}}\nnew MutationObserver(()=>{for(const im of document.querySelectorAll('img[data-pic]:not([data-q])')){im.dataset.q=1;queue.push(im)}pics()}).observe(document.body,{childList:true,subtree:true});\nconst T={};window.SC=T;"),
 # the camera picture shows while the index is still loading
 ("(async()=>{layout();tray();requestAnimationFrame(tick);", "(async()=>{layout();tray();requestAnimationFrame(tick);startCam();"),
 # the phone carries its own short memory of what it just saw
 ("const look=(blob,one,ms)=>api(", "let memo='';const look=async(blob,one,ms)=>{const r=await api("),
 ("{method:'POST',body:blob,headers:{'Content-Type':'image/jpeg'}},ms);\n", "{method:'POST',body:blob,headers:Object.assign({'Content-Type':'image/jpeg'},one||!memo?{}:{'X-Look-State':memo})},ms);if(!one)memo=r.state||'';return r};\n"),
 ("""pill('bad',"Can't reach the Mac");b.textContent='No answer from the card helper. Is it running on the Mac, and is this phone on the same Wi-Fi?';""", """pill('bad','No connection');b.textContent="No answer from the card finder. Check this phone's signal. It carries on by itself.";"""),
 ("else pill(linkOK?'':'wait',linkOK?'Camera off':'Connecting')}", "else pill(linkOK?'':'wait',linkOK?'Camera off':'Connecting');if(linkOK===null&&performance.now()>2500)pill('wait','Waking up')}\nsetTimeout(()=>{if(linkOK===null&&!gone)pill('wait','Waking up')},2500);"),
 ("\"Open the link from the Mac's phone page again. It starts with https.\"", "'Open the link again. It starts with https.'"),
 ("\"On the Mac, open the card helper's phone page and scan the new code.\"", "'Ask for the new link.'"),
 ("Couldn't get that card from the Mac.", "Couldn't get that card. Try again."),
 ('No answer from the Mac.', 'No answer. Check the signal and try again.'),
 ('The Mac could not read that photo.', 'That photo could not be read.'),
 ('That photo did not reach the Mac.', 'That photo did not get through.'),
 ("Connected to the card helper on <b>${esc(hello?hello.mac:'the Mac')}</b>", 'Online version'),
 ('Pictures from this phone are looked at there and never saved. It works while the helper is running and this phone is on the same Wi-Fi.', 'Pictures from this phone are looked at and never saved. It works anywhere with internet.'),
]
SW = [
 ("the Mac cannot be reached", "there is no connection"),
 ("Can't reach the card helper", 'No connection'),
 ('Start "Start phone app" on the Mac, and put this phone on the same Wi-Fi as the Mac.', 'This phone has no internet right now, or the card finder is not answering.'),
]
HOME = ("${standalone?'':`<h3>Put it on your Home Screen</h3>", '   <h3>About</h3>')  # the certificate steps between these two are not needed online
HOME_TEXT = """${standalone?'':`<h3>Put it on your Home Screen</h3>${ios?`<ol class="steps"><li>In Safari open <b>Share</b> (on newer iPhones: the menu button at the bottom, then Share, then View More).</li><li>Tap <b>Add to Home Screen</b>.</li></ol>`:`<ol class="steps"><li>In the browser menu tap <b>Add to Home screen</b> or <b>Install app</b>.</li></ol>`}`}
"""

def swap(name, text, pairs):
    for a, b in pairs:
        if text.count(a) != 1: sys.exit(f'{name}: expected once, found {text.count(a)} times: {a[:90]}')
        text = text.replace(a, b)
    return text

def main():
    shutil.rmtree(SITE, ignore_errors=True)
    for f in COPY + [m for m in MAYBE if os.path.exists(f'{ROOT}/{m}')]: os.makedirs(os.path.dirname(f'{SITE}/{f}'), exist_ok=True); subprocess.run(['cp', '-c', f'{ROOT}/{f}', f'{SITE}/{f}'], check=True)  # clones: no extra disk space
    subprocess.run(['cp', '-cR', f'{ROOT}/cache/all_en/img', f'{SITE}/cache/all_en/img'], check=True)
    for f in FROM_HERE: shutil.copy(f'{HERE}/{f}', f'{SITE}/{f}')
    page = open(f'{ROOT}/live/web/phone.html', encoding='utf-8').read(); page = swap('phone.html', page, PAGE)
    i, j = page.index(HOME[0]), page.index(HOME[1]); page = page[:i] + HOME_TEXT + page[j:]
    open(f'{SITE}/live/web/phone.html', 'w', encoding='utf-8').write(page)
    sw = swap('phone_sw.js', open(f'{ROOT}/live/web/phone_sw.js', encoding='utf-8').read(), SW); open(f'{SITE}/live/web/phone_sw.js', 'w', encoding='utf-8').write(sw)
    for name, t in (('phone.html', page), ('phone_sw.js', sw)):
        for word in ('Wi-Fi', 'the Mac', 'card helper', 'ertificate'):
            if word in t: sys.exit(f'{name}: still says "{word}"')
    names = [os.path.relpath(os.path.join(d, x), SITE) for d, _, fs in os.walk(SITE) for x in fs]; size = sum(os.path.getsize(f'{SITE}/{n}') for n in names)
    bad = [n for n in names if n.endswith(('.key', '.crt', '.cer', '.env', '.mp4', '.jsonl', '.pem')) or n.startswith('live/phone/') or 'link.json' in n]
    if bad: sys.exit(f'private files in the upload folder: {bad[:5]}')
    print(f'hosted/site is ready: {len(names)} files, {size / 1e6:.0f} MB'); print('\n'.join('  ' + n for n in sorted(names) if not n.startswith('cache/all_en/img/')))

main()
