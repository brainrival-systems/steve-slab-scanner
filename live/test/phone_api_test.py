"""Test tool: check the phone app's listener the way a phone (and a stranger on the Wi-Fi) would meet it.
Needs the helper running with the phone app on.   usage: python3 phone_api_test.py [--rotate]   (--rotate also tests "new link" and off/on)"""
import json, os, socket, ssl, sys, time, urllib.request, urllib.error, http.client
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, HERE)
import numpy as np, cv2
from phone_client import PhoneClient, DIR
from phone_frames import synth, table
ok = []
def check(name, cond, detail=''): ok.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (f'  [{detail}]' if detail else ''), flush=True)
def local(path, body=None, headers=None, host=None):
    r = urllib.request.Request('http://127.0.0.1:8765' + path, data=None if body is None else json.dumps(body).encode(), headers={'Content-Type': 'application/json', **(headers or {})}, method='GET' if body is None else 'POST')
    if host: r.add_header('Host', host)
    try: return 200, json.load(urllib.request.urlopen(r, timeout=30))
    except urllib.error.HTTPError as e: return e.code, None
PANEL = {'X-Card-Panel': '1'}
st = local('/api/phone')[1]; check('the helper says the phone app is on', st and st['on'], f"port {st['port']}, certificate good until {st.get('cert_until')}")
name = st['host']; ip = (st.get('link_ip') or '').split('//')[-1].split(':')[0]
c = PhoneClient(); H = lambda h, k: next((v for n, v in h.items() if n.lower() == k), '')

# 1. the encrypted connection
def tls(host, sni, cafile):
    ctx = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
    try:
        with socket.create_connection((host, 8766), timeout=6) as s:
            with ctx.wrap_socket(s, server_hostname=sni) as t: return t.version()
    except Exception as e: return 'refused: ' + str(e)[:60]
r = tls('127.0.0.1', name, f'{DIR}/ca.crt'); check("with the Mac's certificate trusted, the Mac's name checks out", r.startswith('TLS'), r)
if ip: r = tls('127.0.0.1', ip, f'{DIR}/ca.crt'); check("... and so does its network address (the certificate names it; the trip over the Wi-Fi itself needs a second device)", r.startswith('TLS'), r)
r = tls('127.0.0.1', name, None); check('a phone that has not trusted it gets the warning, as expected', r.startswith('refused'), r)
r = tls('::1', name, f'{DIR}/ca.crt'); check('it also answers on IPv6', r.startswith('TLS'), r)
try: s = socket.create_connection(('127.0.0.1', 8766), timeout=5); s.sendall(b'GET / HTTP/1.1\r\nHost: x\r\n\r\n'); plain = s.recv(200); s.close()
except Exception as e: plain = b''
check('nothing is served without encryption', not plain.startswith(b'HTTP/1.1 200'), repr(plain[:30]))

# 2. the key
s, h, b = c.get(''); check('the right link opens the app', s == 200 and b'Steve Cards' in b, f'{len(b)} bytes')
check('page tells browsers to send no address onwards and to load nothing from elsewhere', H(h, 'referrer-policy') == 'no-referrer' and "default-src 'self'" in H(h, 'content-security-policy') and H(h, 'cache-control') == 'no-store')
bad = 'A' * len(c.key); codes = [c.get(p, key=bad)[0] for p in ('', 'api/hello', 'api/sets', 'art/gym1-14', 'graphic.html', 'ca.cer', 'manifest.webmanifest')] + [c.raw('POST', f'/k/{bad}/api/look?s=abcdefgh12', body=b'x')[0]]
check('a wrong key gets nothing anywhere', all(x == 404 for x in codes), str(codes))
s, h, b = c.raw('GET', f'/k/{bad}/', headers={'Accept': 'text/html'}); check('... and a person with an old link gets a plain explanation', s == 404 and b'has been replaced' in b)
codes = [c.raw('GET', p)[0] for p in ('/', '/panel', '/overlay', '/api/state', '/status', '/api/phone', '/api/sets', '/art/gym1-14', '/phone')] + [c.raw('POST', p, body=b'{}', headers={'X-Card-Panel': '1', 'Content-Type': 'application/json'})[0] for p in ('/api/settings', '/api/show', '/api/hide', '/api/phone', '/api/obs/add_overlay')]
check('the control panel and OBS controls do not exist on the phone port', all(x in (404, 405) for x in codes), str(codes))

# 3. the app's files
s, m = c.json('manifest.webmanifest'); check('install file names the app and its icons', s == 200 and m['name'] == 'Steve Cards' and m['display'] == 'standalone' and len(m['icons']) == 3)
sizes = {}
for n in (180, 192, 512):
    s, h, b = c.get(f'icon-{n}.png'); im = cv2.imdecode(np.frombuffer(b, np.uint8), 1) if s == 200 else None; sizes[n] = None if im is None else im.shape[:2]
check('icons are real pictures of the right size', all(sizes[n] == (n, n) for n in sizes), str(sizes))
s, h, b = c.get('sw.js'); check('offline page script', s == 200 and 'javascript' in H(h, 'content-type') and b"Can't reach the card helper" in b)
s, h, b = c.get('graphic.html'); check('the slab graphic is the shared one', s == 200 and b == open(f'{ROOT}/tools/graphic.html', 'rb').read())
s, h, b = c.get('ca.cer')
try:
    from cryptography import x509; cert = x509.load_der_x509_certificate(b); cn = cert.subject.rfc4514_string(); nc = cert.extensions.get_extension_for_class(x509.NameConstraints)
    check("the Mac's certificate downloads in the form phones install, limited to home-network names", s == 200 and 'x509' in H(h, 'content-type') and nc.critical and 'Steve Cards phone link' in cn, cn[:60])
except Exception as e: check("the Mac's certificate downloads", False, str(e))
s, h, b = c.get('ca.key'); s2 = c.get('server.key')[0]; s3 = c.get('link.json')[0]; check('its secret half does not', s == 404 and s2 == 404 and s3 == 404)

# 4. facts
s, r = c.json('api/hello'); check('hello', s == 200 and r['cards'] > 20000 and r['sets'] > 100, json.dumps(r))
s, r = c.json('api/sets'); check('set list', s == 200 and len(r) > 100 and {'id', 'name', 'year', 'cards'} <= set(r[0]), f'{len(r)} sets')
s, r = c.json('api/search?q=gengar&f=gym1'); check('search puts the chosen set first', s == 200 and r and r[0]['id'] == 'gym1-14', ', '.join(f"{x['name']} ({x['set']})" for x in r[:3]))
s, r = c.json('api/search?q=charizard%20base%20set%202'); check('search across sets', s == 200 and any(x['id'] == 'base4-4' for x in r), f'{len(r)} results')
s, r = c.json('api/search?q=%3Cscript%3E'); check('odd search text is harmless', s == 200 and r == [])
t = time.time(); s, r = c.json('api/card/gym1-14?p=1st'); k = r['card']
check('card facts: 1st Edition Gengar with raw, graded, score and picture', s == 200 and k and k['printing'] == '1st' and k['raw']['usd'] > 100 and k['graded'].get('psa10') and k['score'] > 5 and k['art_uri'].startswith('art/'), f"raw ${k['raw']['usd']}, PSA 10 ${k['graded']['psa10']['usd']}, score {k['score']}, {time.time() - t:.2f}s")
s, r = c.json('api/card/gym1-14?p=unlimited'); check('... and priced as unlimited when asked', s == 200 and r['card']['printing'] == 'unlimited' and r['card']['raw']['usd'] != k['raw']['usd'], f"${r['card']['raw']['usd']}")
t = time.time(); s, r = c.json('api/card/sv03.5-199?p=1st'); k2 = r and r.get('card')
check('a modern card nobody asked for yet (fetched on the spot)', s == 200 and k2 and k2['printing'] not in ('1st', 'unlimited') and k2['raw'], f"{k2 and k2['name']}, {k2 and k2['set']}, raw ${k2 and k2['raw'] and k2['raw']['usd']}, tag {k2 and k2['printing']!r}, {time.time() - t:.2f}s")
check('unknown card id', c.json('api/card/nope-1')[0] == 404)
for path in ('art/gym1-14', 'thumb/gym1-14', 'art/sv03.5-199'):
    s, h, b = c.get(path); kind = 'image/png' if b[:4] == b'\x89PNG' else 'image/webp' if b[:4] == b'RIFF' else '?'; check(f'picture {path}', s == 200 and H(h, 'content-type') == kind and len(b) > 3000, f'{kind}, {len(b) // 1000} KB')
codes = [c.get(p)[0] for p in ('art/..%2F..%2F..%2Fconfig%2Fkeys.env', 'art/%2e%2e/%2e%2e/phone/ca.key', 'thumb/..%2Fx', 'art/nope')]; check('picture paths cannot be bent to other files', all(x == 404 for x in codes), str(codes))

# 5. looking
art = lambda cid: cv2.imread(f'{ROOT}/cache/art_{cid}.png'); jpg = synth(art('gym1-14'), seed=3)[0]
s, r = c.look(jpg, focus='gym1'); t = time.time(); s2, r2 = c.look(jpg, focus='gym1'); dt = (time.time() - t) * 1000
check('a phone picture of the Gengar is named, with its outline', s == 200 and r['hit'] and r['hit']['id'] == 'gym1-14' and len(r['hit']['q']) == 4 and r['w'] == 720, f"match {r['hit'] and r['hit']['match']}, second look {dt:.0f} ms there and back")
s, r = c.look(synth(art('gym1-88'), seed=4, fill=.5)[0], sid='otherphone0000001'); check('a second phone keeps its own view', s == 200 and r['found'] and r['found'][0]['id'] == 'gym1-88', str([x['name'] for x in r['found']]))
weak = cv2.imencode('.jpg', table(720, 560, np.random.default_rng(3)))[1].tobytes(); s, r = c.look(weak); check('an empty table names nothing', s == 200 and not r['found'] and not r['hit'])
check('not a picture -> refused', c.look(b'this is not a jpeg')[0] == 400); check('no phone id -> refused', c.look(jpg, sid='x')[0] == 400)
check('a picture far too big -> refused', c.raw('POST', f'/k/{c.key}/api/look?s={c.sid}', body=b'\xff\xd8' + b'0' * 3_200_000)[0] == 413)
big = np.zeros((1500, 2000, 3), np.uint8); bg = table(2000, 1500, np.random.default_rng(7))
for i, cid in enumerate(('gym1-14', 'gym1-1', 'gym1-27')):
    tile = bg[300:1200, 40 + i * 650:680 + i * 650]; bg[300:1200, 40 + i * 650:680 + i * 650] = cv2.imdecode(np.frombuffer(synth(art(cid), 640, 900, fill=.8, seed=40 + i, tilt=6, turn=9, shift=.02, blur=0, noise=0, quality=95, bg=tile)[0], np.uint8), 1)
s, r = c.look(cv2.imencode('.jpg', bg, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes(), one=1)
s2, r2 = c.json('api/card/gym1-1?p=1st'); m = r2['card']; check('a graded price far below the raw price is left off (the Moltres rows on file are wrong)', m['raw']['usd'] > 100 and not m['graded'], f"raw ${m['raw']['usd']}, graded {m['graded']}")
check('a photo of three cards lists all three', s == 200 and {x['id'] for x in r['found']} == {'gym1-14', 'gym1-1', 'gym1-27'} and r['w'] == 2000, ', '.join(x['name'] for x in r['found']))

# 6. the Mac-side buttons
check("the link page's facts are refused to a page that is not this Mac's own", local('/api/phone', host='evil.example:8765')[0] == 403)
check('a button press from another web page is refused', local('/api/phone', {'on': False})[0] == 403)
st = local('/api/state')[1]; check('control panel shows the phone app and phones using it', st['phone']['on'] and st['phone']['phones'] >= 1, json.dumps(st['phone']))
if '--rotate' in sys.argv:
    old = c.key; s, st = local('/api/phone', {'new_link': True}, PANEL); new = json.load(open(f'{DIR}/link.json'))['key']
    check('"new link": the old link stops working at once', new != old and PhoneClient(key=old).get('api/hello')[0] == 404 and PhoneClient(key=new).get('api/hello')[0] == 200)
    s, st = local('/api/phone', {'on': False}, PANEL); time.sleep(.3); r = tls('127.0.0.1', name, f'{DIR}/ca.crt'); check('"switch off": the phone port closes', s == 200 and not st['on'] and r.startswith('refused'), r)
    s, st = local('/api/phone', {'on': True}, PANEL); r = tls('127.0.0.1', name, f'{DIR}/ca.crt'); check('"switch on": it is back', s == 200 and st['on'] and r.startswith('TLS') and PhoneClient(key=new).get('api/hello')[0] == 200)
print(f'{sum(ok)}/{len(ok)} checks passed')
