"""Test tool: checks of the stream tally (session.py), and of the helper's tally routes when a helper is running.
usage: python3 session_test.py            the tally's own rules, no helper needed
       python3 session_test.py --helper   also the routes of a helper started with a scratch --session file (it clears that tally)"""
import json, os, sys, tempfile, time, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
from session import Session
import box_truth
ok = []
def check(name, cond, detail=''): ok.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (f'  [{detail}]' if detail and not cond else ''))

# ---- the tally's own rules
got = box_truth.cards(); by = {c['card_id']: c for c, _ in got}; d = tempfile.mkdtemp(); f = f'{d}/s.json'
s = Session(f); st = s.state(('Gym Heroes', ''))
check('empty tally: pack 1, nothing counted, three layers on and the board off', st['pack']['n'] == 1 and st['totals'] == dict(usd=0, cards=0, packs=0, best=None) and st['layers'] == dict(pack=True, totals=True, strip=True, board=False))
check('before the first card the pack plate is named after the one set chosen', st['pack']['title'] == 'Gym Heroes' and st['pack']['first'] is False)
for c, p in got[:11]: s.add(c)
st = s.state(); check('11 cards counted into pack 1', st['totals']['cards'] == 11 and st['pack']['usd'] == 101.74 and len(st['pack']['cards']) == 11, st['totals'])
check('best pull is the dearest card', st['totals']['best']['name'] == "Erika's Victreebel")
check('pack plate: set name and 1st Edition from the cards', st['pack']['title'] == 'Gym Heroes' and st['pack']['first'] is True)
check('the same card again in the same pack is not counted twice', s.add(got[3][0]) is None and len(s.cards) == 11)
check('...unless it is counted on purpose', s.add(got[3][0], again=True) is not None and len(s.cards) == 12); s.remove(s.cards[-1]['n'])
other = dict(got[3][0], card_id='x-1', set='Another Set'); twin = dict(got[3][0], card_id='gym1-x', number='999')
check('the same card misread as another set is not counted again', s.add(other) is None and len(s.cards) == 11)
check('...but a different card of the same set with that name is', s.add(twin) is not None and len(s.cards) == 12); s.remove(s.cards[-1]['n'])
check('remove takes one card off', len(s.cards) == 11 and not s.remove(999))
s.set_pack(2); st = s.state(); check('next pack: empty, keeps the name, totals stay', st['pack']['n'] == 2 and st['pack']['cards'] == [] and st['pack']['title'] == 'Gym Heroes' and st['pack']['first'] and st['totals']['cards'] == 11)
check('a card pulled again in a later pack counts', s.add(got[1][0]) is not None and s.state()['totals']['packs'] == 2)
check('recent is newest first, 16 at most', s.state()['recent'][0]['card_id'] == got[1][0]['card_id'] and len(s.state()['recent']) == 12)
s.change(dict(layers=dict(board=True, nonsense=True), name=' STEVEWILLDOIT ', packs='36', pack_size=11, pause=-5, junk=1)); S = s.S
check('settings: layers, names and numbers, nothing else', S['layers'] == dict(pack=True, totals=True, strip=True, board=True) and S['name'] == 'STEVEWILLDOIT' and S['packs'] == 36 and S['pack_size'] == 11 and S['pause'] == 0 and 'junk' not in S)
t = Session(f); check('the tally is kept across a restart', len(t.cards) == 12 and t.S['pack'] == 2 and t.S['name'] == 'STEVEWILLDOIT' and t.n == s.n)
t = Session(f, fresh=True); check('a fresh start keeps the settings and drops the cards', t.cards == [] and t.S['pack'] == 1 and t.S['name'] == 'STEVEWILLDOIT' and t.S['layers']['board'])
j = json.load(open(f)); j['touched'] = time.time() - 7 * 3600; json.dump(j, open(f, 'w')); t = Session(f); check('a tally older than six hours is not carried into a new stream', t.cards == [] and t.S['pack'] == 1)
open(f, 'w').write('{broken'); t = Session(f); check('a damaged file does not stop the helper', t.cards == [] and t.S['pack'] == 1)
s = Session(None); s.change(dict(pause=20)); now = 1000.0
for c, p in got[:11]: s.add(c, now=now); now += 2
check('pause rule: no move while cards keep coming', not s.tick(now + 5) and s.S['pack'] == 1)
check('pause rule: a long quiet spell moves to the next pack, once', s.tick(now + 30) and s.S['pack'] == 2 and not s.tick(now + 300) and s.S['pack'] == 2)
s = Session(None)
for c, p in got: s.add(c, pack=p, again=True)
st = s.state(); check('whole video: 53 cards, six packs with cards, $2,100.81', st['totals']['cards'] == 53 and st['totals']['packs'] == 6 and st['totals']['usd'] == 2100.81, st['totals'])
check('top pulls in order', [c['name'] for c in st['top']] == ["Sabrina's Gengar", "Rocket's Snorlax", "Brock's Rhydon", "Misty's Tentacruel", "Misty's Wrath"], [c['name'] for c in st['top']])
check('top pull carries its graded prices', st['top'][0]['psa10'] == 62227.32 and st['top'][0]['g9'] == 3700)
check('pack by pack', [(p['n'], p['cards']) for p in st['packs']] == [(1, 11), (2, 11), (3, 11), (4, 11), (5, 2), (7, 7)])
s.reset(); check('reset: no cards, pack 1', s.cards == [] and s.S['pack'] == 1 and s.state()['totals']['cards'] == 0)
from core import Director
d = Director(ready=lambda c: False, score=lambda c: 3); see = dict(id='gym1-88', name="Misty's Seel", area=.05, art=.8, inl=30, q=[[900, 400], [1100, 400], [1100, 700], [900, 700]])  # every card is under the panel's minimum value
out = d.frame(10.0, [see]) + d.frame(10.1, [see]) + d.frame(10.2, [see])
check('a card too cheap for a slab is reported once, so it is still counted', [c for c in out if c[0] == 'skip'] == [('skip', 'gym1-88')] and not [c for c in out if c[0] == 'show'], out)
d = Director(ready=lambda c: True, score=lambda c: 3); d.manual(5.0, 'gym1-14', "Sabrina's Gengar", 'right'); check('a slab shown by hand can be told its side', d.cur and d.cur['side'] == 'right' and d.side == 'right')

def play(spans, other=(), end=60):  # one card in view during spans, another during other: the slabs that come on, as (second, name, again)
    d = Director(ready=lambda c: True, score=lambda c: 3, min_art=.6, strong_art=.7); t, out = 0.0, []
    while t < end:
        v = [dict(see, id=i, name=n, inl=40, art=.9) for i, n, sp in (('a', 'Pikachu', spans), ('b', 'Onix', other)) if any(x <= t < y for x, y in sp)]
        out += [(round(c[1]['start']), c[1]['card_id'], bool(c[1].get('again'))) for c in d.frame(t, v) if c[0] == 'show']; t += 1 / 15
    return out
check('a card held for a long time gets one slab', play([(0, 40)]) == [(0, 'a', False)], play([(0, 40)]))
check('gone for two seconds: no second slab', play([(0, 3), (5, 8)]) == [(0, 'a', False)], play([(0, 3), (5, 8)]))
check('back after ten seconds: the slab returns, marked as already counted', play([(0, 3), (13, 16)]) == [(0, 'a', False), (13, 'a', True)], play([(0, 3), (13, 16)]))
check('a returning card waits for the slab of a new one', play([(0, 3), (13, 20)], [(12.2, 14)]) == [(0, 'a', False), (12, 'b', False), (15, 'a', True)], play([(0, 3), (13, 20)], [(12.2, 14)]))

def at(n, x, y, a):  # a card centred at x, y that fills the share a of the picture
    h = (a * 1920 * 1080 * 1.4) ** .5; w = h / 1.4; return dict(id=n, name=n, inl=40, art=.9, area=a, q=[[x - w / 2, y - h / 2], [x + w / 2, y - h / 2], [x + w / 2, y + h / 2], [x - w / 2, y + h / 2]])
def scene(f, end):  # f(second) -> cards in view: the slabs that come on, and the count, one pack
    d = Director(ready=lambda c: True, score=lambda c: 3, min_art=.6, strong_art=.7); t, out = 0.0, []
    while t < end: out += [c[1]['card_id'] for c in d.frame(t, f(t)) if c[0] == 'show']; t += 1 / 15
    return out
small = [at('s1', 300, 300, .02), at('s2', 1600, 300, .02), at('s3', 1600, 800, .025)]; big = at('BIG', 960, 540, .12)
check('the slab is for the most prominent card, not the small ones around it', scene(lambda t: small + [big], 6) == ['BIG'])
check('same size: the one nearest the middle goes first', scene(lambda t: [at('edge', 250, 200, .05), at('mid', 960, 540, .05)], 3) == ['mid', 'edge'])
check('a small card gets its slab once it is the one held up', scene(lambda t: small[:1] + [big] if t < 4 else [at('s1', 960, 540, .1)], 7) == ['BIG', 's1'])
check('a spread of six: each gets a slab in turn, none twice', sorted(scene(lambda t: [at(f'c{i}', 300 + i * 260, 540, .05) for i in range(6)], 12)) == [f'c{i}' for i in range(6)])
d = Director(ready=lambda c: True, score=lambda c: 3, min_art=.6, strong_art=.7); ev = [c[1] for t in (0, 40, 55) for c in d.frame(t, [big]) if c[0] == 'show' and (t != 40 or not d.not_counted(c[1]))]
check('a look back does not stop a second copy in the next pack from counting', len(ev) == 3 and not ev[2].get('again'), ev)

# ---- the helper's routes
if '--helper' in sys.argv:
    from websockets.sync.client import connect
    U = 'http://127.0.0.1:8765'
    def call(path, body=None, header=True):
        r = urllib.request.Request(U + path, data=None if body is None else json.dumps(body).encode(), headers={'Content-Type': 'application/json', **({'X-Card-Panel': '1'} if header else {})}, method='GET' if body is None else 'POST')
        try:
            with urllib.request.urlopen(r, timeout=20) as x: return x.status, json.loads(x.read() or b'null')
        except urllib.error.HTTPError as e: return e.code, None
    ws = connect('ws://127.0.0.1:8765/ws/overlay', open_timeout=5); seen = []
    def drain(wait=.6):
        end = time.time() + wait
        while time.time() < end:
            try: seen.append(json.loads(ws.recv(timeout=max(.01, end - time.time()))))
            except TimeoutError: break
        return seen
    last = lambda kind: next((m for m in reversed(seen) if m.get('type') == kind), None)
    drain(1.0); check('an overlay page gets the tally the moment it connects', seen and seen[0].get('type') == 'session', [m.get('type') for m in seen])
    check('a page that is not the panel cannot change the tally', call('/api/session', dict(reset=1), header=False)[0] == 403)
    call('/api/session', dict(reset=1, layers=dict(pack=True, totals=True, strip=True, board=False), name='STEVEWILLDOIT', packs=36, pack_size=11, pause=0)); drain()
    st = last('session'); check('reset and settings reach the overlay', st['totals']['cards'] == 0 and st['name'] == 'STEVEWILLDOIT' and st['pack']['of'] == 36 and st['pack']['size'] == 11 and st['pack']['title'] == 'Gym Heroes')
    code, p = call('/api/session', dict(layers=dict(board=True))); drain(); check('layer switch', code == 200 and p['settings']['layers']['board'] and last('session')['layers']['board'])
    seen.clear(); code, r = call('/api/show', dict(id='gym1-33')); drain(1.2); kinds = [m.get('type') for m in seen]
    check('show by hand: a slab, then the tally with the card', code == 200 and 'show' in kinds and kinds.index('session') > kinds.index('show') and last('session')['totals']['cards'] == 1 and last('session')['recent'][0]['name'] == "Rocket's Snorlax", kinds)
    check('the card numbers are told to land with the slab', last('session').get('after') == .45 and last('session')['recent'][0]['by'] == 'hand')
    seen.clear(); call('/api/show', dict(id='gym1-33', again=True)); drain(1.2); check('"Again" shows the slab without counting it twice', any(m.get('type') == 'show' for m in seen) and not any(m.get('type') == 'session' for m in seen) and call('/api/session')[1]['count'] == 1)
    seen.clear(); call('/api/show', dict(id='gym1-33')); drain(1.2); check('the same card shown again in the same pack is not counted', call('/api/session')[1]['count'] == 1)
    call('/api/session', dict(next_pack=1)); drain(); check('next pack', last('session')['pack']['n'] == 2 and last('session')['pack']['cards'] == [])
    seen.clear(); call('/api/show', dict(id='gym1-33')); drain(1.2); check('the same card in the next pack counts', call('/api/session')[1]['count'] == 2)
    code, p = call('/api/session', dict(count='gym1-14', in_pack=7)); drain(); st = last('session')
    check('count a card without a slab, into a named pack', code == 200 and p['count'] == 3 and st['totals']['best']['name'] == "Sabrina's Gengar" and st['top'][0]['pack'] == 7 and st['top'][0]['psa10'] and [x['n'] for x in st['packs']] == [1, 2, 7])
    check('count: unknown card is refused', call('/api/session', dict(count='nope-1'))[0] == 404)
    n = p['cards'][0]['n']; code, p = call('/api/session', dict(remove=n)); drain(); check('remove', p['count'] == 2 and last('session')['totals']['best']['name'] == "Rocket's Snorlax")
    code, p = call('/api/session', dict(pack=1)); check('back to pack 1', p['settings']['pack'] == 1 and p['in_pack'] == 1)
    code, st2 = call('/api/state'); check('the panel state carries the tally', st2['session']['count'] == 2 and len(st2['session']['cards']) == 2 and 'recent' in st2)
    check('recent slabs say whether they were counted', [r['counted'] for r in st2['recent'][:4]] == [True, False, False, True], [r.get('counted') for r in st2['recent'][:4]])
    call('/api/session', dict(reset=1)); drain(); check('reset from the panel', last('session')['totals']['cards'] == 0 and last('session')['pack']['n'] == 1)
    ws.close()
print(f'{sum(ok)} of {len(ok)} passed'); sys.exit(0 if all(ok) else 1)
