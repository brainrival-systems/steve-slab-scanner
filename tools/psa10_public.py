"""Collect PSA 10 prices from PokeTrace's public PSA 10 list (https://poketrace.com/grades/psa-10): no sign-in, and its robots.txt allows it.
usage: python3 tools/psa10_public.py collect [psa-10|psa-9]  about 25 minutes, one page a second; carries on where it stopped
One line per entry: page, slug, name, number, set slug, set name, finish, usd, updated. Entries without a dollar price are kept with usd null.
       python3 tools/psa10_public.py build                    match them to our cards and write config/psa10_public.csv
A price is used only when it also sits sensibly above the card's PSA 9 price in the same source (collect psa-9 first): a check against 195 known Gym Heroes
prices showed that the badly wrong ones mostly fail this. A price is used only when set, number, name and printing all agree. Stamped, staff, cosmos and other special versions are left out.
If the site refuses (403, 429) it stops: never work around that."""
import collections, csv, html, json, os, re, sys, time, unicodedata, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lookup
URL = 'https://poketrace.com/grades/%s?page=%d'
OUT = f'{lookup.CACHE}/psa10_public.jsonl'

def parse(t, page, label='PSA 10'):
    out = []
    for a in re.findall(r'<article\b.*?</article>', t, flags=re.S):
        s = re.search(r'href="/cards/([^"]+)"', a); h = re.search(r'<h3[^>]*>(.*?)</h3>', a, flags=re.S); st = re.search(r'href="/sets/([^"]+)"[^>]*>(.*?)</a>', a, flags=re.S); f = re.search(r'mt-2">(.*?)</p>', a, flags=re.S)
        if not (s and h and st and f): continue
        clean = lambda x: html.unescape(re.sub(r'<[^>]+>|<!-- -->', '', x)).strip()
        parts = [x.strip() for x in clean(f[1]).split('·')]
        if parts[-1] != label: continue
        m = re.match(r'(.*?)\s*#(\S+)$', clean(h[1])); usd = re.search(r'font-bold mt-3">\$([\d,.]+)</p>', a); up = re.search(r'(20\d\d-\d\d-\d\d)</p>', a)
        out.append(dict(page=page, slug=html.unescape(s[1]), name=m[1] if m else clean(h[1]), number=m[2] if m else None, set_slug=st[1], set=clean(st[2]), finish=parts[0], usd=float(usd[1].replace(',', '')) if usd else None, updated=up and up[1]))
    return out

def collect(out, grade='psa-10'):
    page = 1
    if os.path.exists(out):
        for l in open(out): page = max(page, json.loads(l)['page'] + 1)
    fails = 0
    with open(out, 'a') as f:
        while True:
            t0 = time.time()
            try: b = urllib.request.urlopen(urllib.request.Request(URL % (grade, page), headers={**lookup.UA, 'Accept-Encoding': 'gzip'}), timeout=30, context=lookup.TLS); d = b.read()
            except urllib.error.HTTPError as e:
                if e.code == 404: print(f'end of the list: {page - 1} pages', flush=True); return
                if e.code in (401, 403, 429): print(f'refused with {e.code} on page {page}: stopping', flush=True); return
                d = None
            except Exception: d = None
            if d is None:
                fails += 1
                if fails > 5: print(f'page {page} keeps failing: stopping', flush=True); return
                time.sleep(10 * fails); continue
            fails = 0
            if b.headers.get('Content-Encoding') == 'gzip': import gzip; d = gzip.decompress(d)
            rows = parse(d.decode('utf-8', 'replace'), page, grade.upper().replace('-', ' '))
            if not rows: print(f'page {page} had no entries: the page layout may have changed, stopping', flush=True); return
            for r in rows: f.write(json.dumps(r) + '\n')
            f.flush()
            if page % 50 == 0: print(page, flush=True)
            page += 1; time.sleep(max(0, 1 - (time.time() - t0)))

# their set page name -> our set id, where the names alone don't say it
SETS = {'base-set': 'base1', 'base-set-shadowless': 'base1', 'wotc-promo': 'basep', 'expedition': 'ecard1', 'nintendo-promos': 'np', 'diamond-and-pearl': 'dp1', 'diamond-and-pearl-promos': 'dpp', 'hgss-promos': 'hgssp', 'black-and-white-promos': 'bwp', 'xy-promos': 'xyp', 'sm-promos': 'smp',
        'swsh-sword-and-shield-promo-cards': 'swshp', 'sv-scarlet-and-violet-promo-cards': 'svp', 'sm-base-set': 'sm1', 'xy-base-set': 'xy1', 'swsh01-sword-and-shield-base-set': 'swsh1', 'sv01-scarlet-and-violet-base-set': 'sv01', 'sv-scarlet-and-violet-151': 'sv03.5',
        'hidden-fates-shiny-vault': 'sma', 'generations-radiant-collection': 'g1', 'legendary-treasures-radiant-collection': 'bw11', 'shining-fates-shiny-vault': 'swsh4.5', 'swsh-crown-zenith-galarian-gallery': 'swsh12.5', 'rumble': 'ru1', 'southern-islands': 'si1', 'me-30th-celebration': '30th', 'black-and-white': 'bw1', 'arceus': 'pl4', 'platinum': 'pl1',
        'deoxys': 'ex8', 'emerald': 'ex9', 'dragon': 'ex3', 'sandstorm': 'ex2', 'futsal-promos': 'fut2020', 'celebrations': 'cel25', 'swsh09-brilliant-stars-trainer-gallery': 'swsh9', 'swsh10-astral-radiance-trainer-gallery': 'swsh10', 'swsh11-lost-origin-trainer-gallery': 'swsh11', 'swsh12-silver-tempest-trainer-gallery': 'swsh12'}
FINISH = {'Holofoil': 'holo', 'Unlimited_Holofoil': 'unlimited', 'Unlimited': 'unlimited', '1st_Edition': '1st', '1st_Edition_Holofoil': '1st', 'Reverse_Holofoil': 'reverse', 'Normal': 'normal'}
PLAIN = re.compile(r'(?i)^(\d+|[a-z]+\d+|secret|secret rare|full art|alternate (full )?art|alternate art secret|alt art|hyper rare|rainbow rare|shiny|gold|ultra rare|illustration rare|special illustration rare|delta species|[a-z]|trainer gallery|galarian gallery)$')

TOP = 10000  # dearer than this is often one odd sale or an asking price: written to config/psa10_to_check.csv instead, for a person to check
LEAVE = {('gym1-1', '1st')}  # Blaine's Moltres: the listed $17,400 was already doubted on 20 Dec 2026, see the README
def sane(ten, nine, year):  # how many times the PSA 9 price a PSA 10 may cost
    lo, hi = (3, 15) if int(year or 0) <= 2007 else (1.3, 12); return lo <= ten / nine <= hi

def words(x): return re.sub(r'[^a-z0-9]+', ' ', unicodedata.normalize('NFKD', x.lower().replace('&', 'and').replace('δ', ' ').replace('☆', ' star ').replace('★', ' star ').replace("'", '').replace('’', '')).encode('ascii', 'ignore').decode()).strip()
def num(x):
    x = (x or '').split('/')[0].upper(); m = re.match(r'([A-Z]*)0*(\d+)([A-Z]*)$', x); return ''.join(m.groups()) if m else x

def set_map(cards):
    ours = {}
    for c in cards: ours.setdefault(words(c['set_name']), set()).add(c['set'])
    def find(slug):
        if slug in SETS: return SETS[slug]
        n = words(slug.replace('-', ' '))
        for t in (n, re.sub(r'^(me|sv|swsh|sm|xy|ex|sun and moon)\d* ', '', n)):
            hit = {x for x in ours.get(t, ()) if not re.match(r'[AB]\d|P-A', x)}
            if len(hit) == 1: return next(iter(hit))
        return None
    return find

def build(src, out):
    cards = json.load(open(f'{lookup.CACHE}/all_en/index/cards.json')); find = set_map(cards); by = {(c['set'], num(c['number'])): c for c in cards}
    nine = {(r['slug'], r['finish']): r['usd'] for r in map(json.loads, open(src.replace('psa10', 'psa9'))) if r['usd']}
    why = collections.Counter(); left = collections.Counter(); got = {}; seen = set()
    for l in open(src):
        r = json.loads(l)
        if (r['slug'], r['finish']) in seen: why['listed twice'] += 1; continue
        seen.add((r['slug'], r['finish']))
        if r['usd'] is None: why['no dollar price'] += 1; continue
        sid = find(r['set_slug'])
        if not sid: why['a set we do not have (Japanese, decks, sealed)'] += 1; left[r['set_slug']] += 1; continue
        if r['set_slug'] == 'base-set-shadowless' and not r['finish'].startswith('1st'): why['shadowless without the 1st Edition stamp'] += 1; continue  # its own printing, which the slab has no word for
        c = by.get((sid, num(r['number']))); f = FINISH.get(r['finish'])
        if not c: why['no such number in our set'] += 1; left[f"{sid} number {r['number']}"] += 1; continue
        if not f: why['unknown printing'] += 1; left[r['finish']] += 1; continue
        extra = re.findall(r'[(\[]([^)\]]*)[)\]]', r['name']); base = re.sub(r'\s+-\s+\S*\d+\S*$', '', re.sub(r'\s*[(\[][^)\]]*[)\]]', '', r['name']).strip()); a, b = words(base), words(re.sub(r'\s*[(\[][^)\]]*[)\]]', '', c['name']))
        if any(not PLAIN.match(e.strip()) and words(e) not in words(c['name']) for e in extra): why['a special version'] += 1; left['special: ' + '; '.join(extra)] += 1; continue
        if a.replace(' ', '') != b.replace(' ', ''): why['name differs'] += 1; left[f"name: {r['name']} | {c['id']} {c['name']}"] += 1; continue
        got.setdefault((c['id'], f), []).append(r)
    n = 0; check = []; names = {c['id']: (c['name'], c['set_name']) for c in cards}
    with open(out + '.part', 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['card_id', 'printing', 'price_usd', 'source', 'as_of'])
        year = {c['id']: c['year'] for c in cards}
        for (cid, f), rs in sorted(got.items()):
            if (cid, f) in LEAVE: why['left blank on purpose'] += 1; continue
            if len({x['usd'] for x in rs}) > 1: why['two different prices for one card'] += 1; continue  # can't tell which is right: leave it blank
            n9 = nine.get((rs[0]['slug'], rs[0]['finish']))
            if not n9: why['no PSA 9 price to check against'] += 1; continue
            if not sane(rs[0]['usd'], n9, year[cid]): why['does not fit its PSA 9 price'] += 1; continue
            if rs[0]['usd'] > TOP: why[f'over ${TOP:,}: needs checking by hand'] += 1; check.append([cid, *names[cid], f, rs[0]['usd'], n9, rs[0]['updated']]); continue
            w.writerow([cid, f, rs[0]['usd'], 'PokeTrace', rs[0]['updated'] or '']); n += 1
    os.replace(out + '.part', out)
    with open(os.path.join(os.path.dirname(out), 'psa10_to_check.csv'), 'w', newline='') as fh: w = csv.writer(fh); w.writerow(['card_id', 'name', 'set', 'printing', 'price_usd', 'psa9_usd', 'as_of']); w.writerows(sorted(check, key=lambda x: -x[4]))
    return n, why, left

if __name__ == '__main__' and sys.argv[1:2] == ['collect']: grade = sys.argv[2] if len(sys.argv) > 2 else 'psa-10'; collect(OUT.replace('psa10', grade.replace('-', '')), grade)
elif __name__ == '__main__' and sys.argv[1:2] == ['build']:
    n, why, left = build(OUT, f'{lookup.ROOT}/config/psa10_public.csv'); print(n, 'prices written'); [print(f'  left out: {v} {k}') for k, v in why.most_common()]
    if '-v' in sys.argv: [print('   ', v, k) for k, v in left.most_common(120)]
