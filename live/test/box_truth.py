"""Test data: the hand-checked card list of the $75,000 box video as a stream tally, for trying the info overlays without the camera.
The opening teaser (a preview of the last pack) and one card held up a second time are left out. Pack starts were read off the video by eye."""
import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKS = [213.5, 280.5, 365.5, 400, 501.5, 529, 595]  # when each pack shown in the video starts (pack 6's cards never come close to the camera)

def pack_at(t): return max(1, sum(t >= p for p in PACKS))

def cards(until=1e9, project='box75k'):
    """[(card, pack)] for every card first shown before `until` seconds into the video."""
    tl = json.load(open(f'{ROOT}/projects/{project}/timeline.json'))
    return [(c, pack_at(c['t_in'])) for c in tl if 10 <= c['t_in'] <= until and abs(c['t_in'] - 475.5) > .1]

if __name__ == '__main__':
    by = {}
    for c, p in cards(): by.setdefault(p, []).append(c)
    for p, cs in sorted(by.items()): print(f"pack {p}: {len(cs):2d} cards  ${sum(c['raw']['usd'] for c in cs):8.2f}  ", ', '.join(c['name'] for c in cs if c['raw']['usd'] >= 20))
    print('all:', sum(len(x) for x in by.values()), 'cards', round(sum(c['raw']['usd'] for x in by.values() for c in x), 2))
