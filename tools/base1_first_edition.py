"""Prices for the 1st Edition Base Set box. The normal price feed has none for that printing, so a 1st Edition card used to show its much lower unlimited price.
usage: python3 tools/base1_first_edition.py <products.json> <prices.json>   (TCGplayer's "Base Set (Shadowless)" group, 1663, from tcgcsv.com, a free daily copy made for this)
Writes config/first_edition.csv: one row per card. An empty price means "exists as 1st Edition, no trustworthy ungraded price": the slab then leaves the RAW row off."""
import csv, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
prod = {p['productId']: p for p in json.load(open(sys.argv[1]))['results']}; day = sys.argv[3]; got = {}
for x in json.load(open(sys.argv[2]))['results']:
    p = prod[x['productId']]; n = next((e['value'] for e in p['extendedData'] if e['name'] == 'Number'), None)
    if not n or not x['subTypeName'].startswith('1st') or 'Red Cheeks' in p['name']: continue  # number 58 is priced as the usual yellow-cheeks Pikachu
    m, low = x['marketPrice'], x['lowPrice']
    got[int(n.split('/')[0])] = m if m and (not low or low <= 2 * m) else None  # nobody sells for less than twice the "market" price: that figure is old or from damaged cards
for n in (4,): got[n] = None  # Charizard: the listed $500 is nowhere near real sales
with open(f'{ROOT}/config/first_edition.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['card_id', 'price_usd', 'source', 'as_of'])
    for n in range(1, 103): w.writerow([f'base1-{n}', got.get(n) or '', 'TCGplayer', day])
print(sum(1 for n in range(1, 103) if got.get(n)), 'with an ungraded price; blank:', [n for n in range(1, 103) if not got.get(n)])
