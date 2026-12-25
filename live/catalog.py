"""List every English card and fetch its small picture from TCGdex (free, no key).
usage: python3 catalog.py [--workers 12]
Writes cache/all_en/catalog.json (id, name, set, number, year, picture address) and cache/all_en/img/<set>/<card>.webp.
Safe to stop and run again: pictures already fetched are kept."""
import argparse, http.client, json, os, re, ssl, sys, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import certifi
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, f'{ROOT}/tools')
import lookup
OUT = f'{ROOT}/cache/all_en'; TLS = ssl.create_default_context(cafile=certifi.where()); local = threading.local()
safe = lambda s: re.sub(r'[^A-Za-z0-9._-]', '_', s)
def img_path(c): return f"{OUT}/img/{safe(c['set'])}/{safe(c['id'])}.webp"

def catalog():
    sets = lookup.cached_json('sets_en', 'https://api.tcgdex.net/v2/en/sets', max_age=7 * 86400); out = []
    def one(s):
        try: return lookup.cached_json(f"set_{s['id']}", f"https://api.tcgdex.net/v2/en/sets/{urllib.parse.quote(s['id'])}", max_age=30 * 86400)
        except Exception as e: print('  set', s['id'], 'failed:', e); return None
    with ThreadPoolExecutor(6) as ex: full = [x for x in ex.map(one, sets) if x]
    for st in full:
        for c in st.get('cards', []):
            out.append(dict(id=c['id'], name=c['name'], set=st['id'], set_name=st['name'], number=c['localId'], total=(st.get('cardCount') or {}).get('official'), year=(st.get('releaseDate') or '')[:4], image=c.get('image')))
    os.makedirs(OUT, exist_ok=True); json.dump(out, open(f'{OUT}/catalog.json', 'w'), ensure_ascii=False)
    return out

def fetch(c):
    p = img_path(c)
    if os.path.exists(p): return 'kept'
    u = urllib.parse.urlparse(c['image'] + '/low.webp')
    for attempt in range(4):
        try:
            if getattr(local, 'con', None) is None: local.con = http.client.HTTPSConnection(u.netloc, timeout=30, context=TLS)
            local.con.request('GET', u.path, headers={'User-Agent': 'card-graphics/1.0', 'Connection': 'keep-alive'}); r = local.con.getresponse(); b = r.read()
            if r.status == 404: return 'missing'
            if r.status == 200 and b[:4] == b'RIFF' and b[8:12] == b'WEBP':
                os.makedirs(os.path.dirname(p), exist_ok=True); open(p + '.part', 'wb').write(b); os.replace(p + '.part', p); return len(b)
            raise IOError(f'status {r.status}, {len(b)} bytes')
        except Exception as e:
            err = e
            try: local.con.close()
            except Exception: pass
            local.con = None; time.sleep(1 + attempt * 2)
    return f'failed: {err}'

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--workers', type=int, default=12); a = ap.parse_args()
    cards = catalog(); want = [c for c in cards if c['image']]; print(len(cards), 'cards in', len({c['set'] for c in cards}), 'sets;', len(want), 'have a picture', flush=True)
    t0 = time.time(); n = got = size = miss = bad = 0
    with ThreadPoolExecutor(a.workers) as ex:
        for r in ex.map(fetch, want):
            n += 1
            if isinstance(r, int): got += 1; size += r
            elif r == 'missing': miss += 1
            elif r != 'kept': bad += 1; print('  ', r, flush=True) if bad <= 20 else None
            if n % 2000 == 0: print(f'{n}/{len(want)}  new {got} ({size / 1e6:.0f} MB)  not on the server {miss}  failed {bad}  {time.time() - t0:.0f}s', flush=True)
    print(f'done: {n} checked, {got} fetched ({size / 1e6:.0f} MB), {miss} not on the server, {bad} failed, {time.time() - t0:.0f}s')
