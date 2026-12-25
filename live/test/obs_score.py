"""Test tool: score a live run of the demo reel against the hand-checked list of cards.
usage: python3 obs_score.py <helper_log.jsonl> [--since T] [--until T] [--project projects/box75k]"""
import argparse, json, os, statistics as st
HERE = os.path.dirname(os.path.abspath(__file__)); LIVE = os.path.dirname(HERE); ROOT = os.path.dirname(LIVE)
ap = argparse.ArgumentParser(); ap.add_argument('log'); ap.add_argument('--since', type=float, default=0); ap.add_argument('--until', type=float, default=9e12); ap.add_argument('--project', default=f'{ROOT}/projects/box75k'); a = ap.parse_args()
segs = json.load(open(f'{LIVE}/demo_feed.json'))['segments']
def orig(r):  # reel seconds -> seconds in the original video
    for s0, s1 in segs:
        if r <= s1 - s0: return s0 + r
        r -= s1 - s0
    return -1
ev = [json.loads(l) for l in open(a.log)]; sh = [e for e in ev if e.get('ev') == 'show' and a.since <= e['t'] <= a.until]; shown = {e['id']: e for e in ev if e.get('ev') == 'shown' and a.since <= e['t'] <= a.until}
tl = json.load(open(f'{a.project}/timeline.json')); used = set(); lat = []; extra = []
for e in sh:
    e['orig'] = orig(e['media']) if e.get('media', -1) >= 0 else -1
    c = next((c for c in tl if c['card_id'] == e['card_id'] and c['t_in'] - .6 <= e['orig'] <= c['start'] + c['dur'] + 1 and id(c) not in used), None)
    if c: used.add(id(c)); lat.append(e['orig'] - c['t_in'])
    else: extra.append(e)
    s = shown.get(e['id'], {})
    print(f"video {e['orig']:7.2f} {e['name'][:22]:<22} {e.get('set', '')[:12]:<12} {e['printing']:<9} {e['side']:<5} {e['by']:<4} | " + (f"first shows {c['t_in']:6.1f} ({e['orig'] - c['t_in']:+.2f}s)" if c else 'EXTRA                      ') + f" | seen>confirm {e['seen_to_confirm_ms']}ms wait {e['confirm_to_send_ms']}ms screen {s.get('send_to_screen_ms', '?')}ms")
o = [e['orig'] for e in sh if e['orig'] >= 0]; lo, hi = (min(o) - 3, max(o) + .5) if o else (0, 0)
span = [c for c in tl if any(s0 <= c['t_in'] <= s1 for s0, s1 in segs) and lo <= c['t_in'] <= hi]
print(f"cards due in the stretch played: {len(span)}  got a slab: {sum(id(c) in used for c in span)}  missed: {[c['name'] + ' %.1f' % c['t_in'] for c in span if id(c) not in used]}")
print(f"extra slabs: {len(extra)} {[(e['name'], e.get('set'), round(e['orig'], 1)) for e in extra]}")
if lat: print('confirming look after the card first shows: median %.2fs | seen>confirm median %d ms (max %d) | to screen median %s ms' % (st.median(lat), st.median(e['seen_to_confirm_ms'] for e in sh), max(e['seen_to_confirm_ms'] for e in sh), st.median(s['send_to_screen_ms'] for s in shown.values()) if shown else '?'))
