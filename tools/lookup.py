"""Turn picks.json (which card, which printing, when) into cards.json (facts, comps, score, art).
usage: python3 lookup.py <project_dir>
Never invents a price: anything a source does not return stays null and the graphic leaves it off."""
import csv, json, math, os, ssl, sys, time, urllib.error, urllib.parse, urllib.request
import certifi
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(f'{ROOT}/config/config.json'))
CACHE = f'{ROOT}/cache'
UA = {'User-Agent': 'card-graphics/1.0'}
TLS = ssl.create_default_context(cafile=certifi.where())

def http(url, headers=None, binary=False, tries=3, timeout=40):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={**UA, **(headers or {})}), timeout=timeout, context=TLS) as r:
                b = r.read(); return b if binary else json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404): raise
            err = e
        except Exception as e: err = e
        if i + 1 < tries: time.sleep(1.5 * (i + 1))
    raise err

def cached_json(key, url, headers=None, max_age=12 * 3600, **kw):
    p = f'{CACHE}/{key}.json'
    if os.path.exists(p) and time.time() - os.path.getmtime(p) < max_age: return json.load(open(p))
    d = http(url, headers, **kw); json.dump(d, open(p, 'w')); return d

def keys():
    out = {}
    p = f'{ROOT}/config/keys.env'
    if os.path.exists(p):
        for line in open(p):
            if '=' in line and not line.startswith('#'):
                k, v = line.strip().split('=', 1); out[k] = v.strip()
    if not out.get('PPT_API_KEY') and os.environ.get('PPT_API_KEY', '').strip(): out['PPT_API_KEY'] = os.environ['PPT_API_KEY'].strip()  # the online copy has no keys.env
    return out

PRINTINGS = {  # our word -> price keys to try, best first
    '1st':       ['1st-edition-holofoil', '1st-edition-normal', '1st-edition'],
    'unlimited': ['unlimited-holofoil', 'unlimited-normal', 'unlimited', 'holofoil', 'normal'],
    'holo':      ['holofoil', 'unlimited-holofoil', 'normal'],
    'reverse':   ['reverse-holofoil'],
    'normal':    ['normal', 'unlimited-normal', 'unlimited', 'holofoil'],
}
def raw_price(card, printing):
    tp = (card.get('pricing') or {}).get('tcgplayer') or {}
    if not any(isinstance(v, dict) for v in tp.values()):
        for v in card.get('variants_detailed') or []:
            t = (v.get('pricing') or {}).get('tcgplayer') or {}
            if any(isinstance(x, dict) for x in t.values()): tp = t; break
    for k in PRINTINGS[printing]:
        p = tp.get(k)
        if isinstance(p, dict):
            val = p.get('marketPrice')  # real sales only: asking prices (mid/high) are often junk on rare cards
            if val: return dict(usd=float(val), kind='market', key=k, source='TCGplayer', as_of=str(tp.get('updated'))[:10], product=p.get('productId'))
    return None

_public = {'at': None, 'rows': {}}
def public10(card_id, printing):
    """PSA 10 price from config/psa10_public.csv (made by tools/psa10_public.py), or None."""
    p = f'{ROOT}/config/psa10_public.csv'
    try:
        at = os.path.getmtime(p)
        if at != _public['at']: _public['rows'] = {(r['card_id'], r['printing']): r for r in csv.DictReader(open(p))}; _public['at'] = at
        r = _public['rows'].get((card_id, printing)); return r and dict(usd=float(r['price_usd']), source=r['source'], as_of=r['as_of'])
    except (OSError, KeyError, ValueError): return None  # no list, or a damaged one: just no price

_first = {'at': None, 'rows': {}}
def first_edition(card_id):
    """A card from config/first_edition.csv: 1st Edition cards the price feed only knows as unlimited (Base Set). None when it isn't listed, else dict(raw=price or None)."""
    p = f'{ROOT}/config/first_edition.csv'
    try:
        at = os.path.getmtime(p)
        if at != _first['at']: _first['rows'] = {r['card_id']: r for r in csv.DictReader(open(p))}; _first['at'] = at
        r = _first['rows'].get(card_id)
        return r and dict(raw=dict(usd=float(r['price_usd']), kind='market', key='1st-edition', source=r['source'], as_of=r['as_of'], product=None) if r['price_usd'] else None)
    except (OSError, KeyError, ValueError): return None

def graded(card_id, printing, product, key):
    """Graded sold prices: your own csv row wins, then the API if a key is set, then the public PSA 10 list. Grade "PSA 9" means PSA only; "Grade 9" mixes graders (PriceCharting pools PSA, CGC and others)."""
    out = {}
    if key and product:
        try:
            d = cached_json(f'ppt_{product}', f'https://www.pokemonpricetracker.com/api/v2/cards?tcgPlayerId={product}&includeEbay=true', {'Authorization': f'Bearer {key}'}, tries=1, timeout=4)['data']  # one short try: a slow price service must not hold a slab back
            e = (d[0] if isinstance(d, list) else d).get('ebay') or {}
            by = e.get('salesByPrinting') or {}
            want = {'1st': '1st', 'unlimited': 'unlimited', 'reverse': 'reverse'}.get(printing)
            match = next((v for k, v in by.items() if want and want in k.lower()), None) if isinstance(by, dict) else None
            if want and match is None: print(f'  {card_id}: no separate {want} graded sales listed, left blank'); sales = {}  # the pooled sales mix printings
            else: sales = match or e.get('salesByGrade') or {}
            sales = sales.get('salesByGrade', sales)
            for g in ('psa10', 'psa9', 'psa8'):
                s = sales.get(g) or {}
                v = s.get('medianPrice') or s.get('averagePrice')
                if v: out[g] = dict(usd=float(v), source='eBay sold', n=s.get('count'), as_of=str(s.get('lastSaleDate'))[:10])
        except Exception as ex: print(f'  {card_id}: graded lookup failed ({ex})')
    for r in csv.DictReader(open(f'{ROOT}/config/graded_comps.csv')):
        if r['card_id'] == card_id and r['printing'] == printing:
            out[r['grade'].lower().replace(' ', '')] = dict(usd=float(r['price_usd']), source=r['source'], as_of=r['as_of'])
    if 'psa10' not in out:
        r = public10(card_id, printing)
        if r: out['psa10'] = r
    return out

def rarity_points(r):
    r = (r or '').lower()
    for pts, words in [(10, ['special illustration', 'hyper', 'secret', 'gold star', 'crown', 'mega hyper']), (8.5, ['ultra', 'illustration', 'shiny', 'amazing', 'radiant', 'ace spec', 'full art']),
                       (7, ['holo rare', 'rare holo', 'double rare', 'triple']), (5, ['rare']), (2.5, ['uncommon']), (1, ['common'])]:
        if any(w in r for w in words): return pts
    return 3

def score(card, raw, printing, rarity_label):
    c = CFG['score']; lo, hi = c['value_floor_usd'], c['value_ceiling_usd']
    v = 10 * min(1, max(0, math.log(max(raw or lo, lo) / lo) / math.log(hi / lo)))
    icon = next((int(p) for p, names in CFG['iconic'].items() if any(n.lower() in card['name'].lower() for n in names)), 3)
    year = int((card.get('_release') or '2025')[:4])
    vint = (10 if year <= 2000 else 8 if year <= 2003 else 5 if year <= 2010 else 1) if printing != '1st' else 10
    parts = dict(value=round(v, 1), rarity=rarity_points(rarity_label), icon=icon, vintage=vint)
    if not raw: parts.pop('value')  # unknown price is not a zero price: score on the rest
    w = {k: c['weights'][k] for k in parts}
    return round(sum(parts[k] * w[k] for k in w) / sum(w.values()), 1), parts

def rarity_name(card, raw_key):
    r = card.get('rarity') or ''
    holo = (card.get('variants') or {}).get('holo')
    total = (card['set'].get('cardCount') or {}).get('official') or 0
    num = card['localId']
    if r == 'Rare' and num.isdigit() and int(num) > total: return 'Secret Rare'
    if r == 'Rare' and holo and 'holofoil' in (raw_key or 'holofoil'): return 'Holo Rare'
    return r

def build(p, api_key):
    cid = p['card_id']
    card = cached_json(f'card_{cid}', f'https://api.tcgdex.net/v2/en/cards/{urllib.parse.quote(cid)}')
    st = cached_json(f"set_{card['set']['id']}", f"https://api.tcgdex.net/v2/en/sets/{card['set']['id']}", max_age=30 * 86400)
    card['_release'] = st.get('releaseDate')
    raw = raw_price(card, p['printing']); rar = rarity_name(card, raw and raw['key'])
    gr = graded(cid, p['printing'], raw and raw['product'], api_key)
    auto, parts = score(card, raw and raw['usd'], p['printing'], rar)
    art = f'{CACHE}/art_{cid}.png'
    if not os.path.exists(art) and card.get('image'): open(art, 'wb').write(http(card['image'] + '/high.png', binary=True))
    return {**p, 'name': card['name'], 'number': card['localId'], 'set_total': (card['set'].get('cardCount') or {}).get('official'), 'set': card['set']['name'],
            'year': (st.get('releaseDate') or '')[:4], 'rarity': rar, 'types': card.get('types') or [], 'category': card.get('category'), 'illustrator': card.get('illustrator'),
            'raw': raw, 'graded': gr, 'score_auto': auto, 'score_parts': parts, 'score': p.get('steve_score') or auto, 'score_by': 'steve' if p.get('steve_score') else 'auto', 'art': art}

if __name__ == '__main__':
    proj = sys.argv[1]; picks = json.load(open(f'{proj}/picks.json')); k = keys().get('PPT_API_KEY')
    for c in {p['card_id'] for p in picks}: pass
    with ThreadPoolExecutor(4) as ex: out = list(ex.map(lambda p: build(p, k), picks))
    json.dump(out, open(f'{proj}/cards.json', 'w'), indent=1, ensure_ascii=False)
    for c in out:
        r = c['raw']; print(f"{c.get('t_in', 0):8.2f}  {c['name']:<26} {c['set']} {c['number']}/{c['set_total']}  {c['printing']:<9} {c['rarity']:<14} raw {('$%.2f' % r['usd']) if r else '—':<10} " + ' '.join(f"{g.upper()} ${v['usd']:.0f}" for g, v in c['graded'].items()) + f"  score {c['score']} ({c['score_by']})")
    print(f"{len(out)} cards, {sum(1 for c in out if not c['raw'])} without a raw price, {sum(1 for c in out if not c['graded'])} without graded comps" + ('' if k else ' (no PPT_API_KEY set)'))
