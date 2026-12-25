"""The stream so far, for the info overlays: every card counted, pack by pack, and the totals.
A card is counted when its slab goes on (or when it is too cheap for a slab but was still pulled). The control panel can take a card off,
count one the camera missed, and move to the next pack. It is kept in a small file, so restarting the helper mid-stream loses nothing."""
import json, os, threading, time
from collections import Counter

LAYERS = ('pack', 'totals', 'strip', 'board')  # the pack being opened, the running total, the last cards pulled, the top pulls
INFO = dict(name=str, opening=str, packs=int, pack_size=int, pause=float)  # what the panel may set besides the layers
SHORT = ('n', 'card_id', 'name', 'set', 'number', 'set_total', 'rarity', 'printing', 'usd', 'g9', 'psa10', 'score', 'pack', 'by')


class Session:
    STALE = 6 * 3600  # a saved tally older than this belongs to another stream: start clean, keep the settings

    def __init__(self, path=None, fresh=False):
        self.path, self.lock, self.cards, self.n = path, threading.RLock(), [], 0
        self.S = dict(layers={k: k != 'board' for k in LAYERS}, name='', opening='', packs=0, pack_size=0, pause=0.0, pack=1); self.touched = time.time()
        if path and os.path.exists(path):
            try:
                d = json.load(open(path)); s = d.get('settings', {})
                self.S.update({k: s[k] for k in self.S if k in s and k != 'layers'}); self.S['layers'].update({k: bool(v) for k, v in s.get('layers', {}).items() if k in LAYERS})
                if not fresh and time.time() - d.get('touched', 0) < self.STALE: self.cards = d.get('cards', []); self.n = max([c['n'] for c in self.cards], default=0)
                else: self.S['pack'] = 1
            except Exception as e: print('  could not read the saved tally, starting clean:', e, flush=True)

    def _save(self):
        self.touched = time.time()
        if not self.path: return
        json.dump(dict(settings=self.S, cards=self.cards, touched=self.touched), open(self.path + '.part', 'w')); os.replace(self.path + '.part', self.path)

    @staticmethod
    def row(card):
        """What the overlays need of a card's facts (the same facts the slab shows)."""
        g = card.get('graded') or {}; v = lambda k: g[k]['usd'] if g.get(k) else None
        return dict(card_id=card['card_id'], name=card['name'], set=card['set'], number=card['number'], set_total=card.get('set_total'), year=card.get('year'), rarity=card.get('rarity') or '', printing=card.get('printing'),
                    usd=card['raw']['usd'] if card.get('raw') else None, g9=v('psa9') or v('grade9'), psa10=v('psa10'), score=card.get('score'))

    def add(self, card, by='auto', now=None, pack=None, again=False):
        """Count a card. Returns its row, or None when this card is already counted in the pack being opened (it was only shown again).
        by: 'auto' the camera, 'hand' the control panel. pack: put it in that pack instead of the current one. again: count it even if it is already there."""
        with self.lock:
            p = int(pack or self.S['pack'])
            # the same card, or the same name read from another set (a pack holds one set, so that is this card misread); two cards of one set that share a name are two pulls
            if not again and any(c['pack'] == p and (c['card_id'] == card['card_id'] or (c['name'] == card['name'] and c['set'] != card['set'])) for c in self.cards): return None
            self.n += 1; e = dict(n=self.n, **self.row(card), pack=p, at=round(now or time.time(), 2), by=by); self.cards.append(e); self._save(); return e

    def remove(self, n):
        with self.lock:
            k = len(self.cards); self.cards = [c for c in self.cards if c['n'] != n]
            if len(self.cards) != k: self._save()
            return len(self.cards) != k

    def set_pack(self, n):
        with self.lock: self.S['pack'] = max(1, min(999, int(n))); self._save()

    def reset(self):
        """A new stream: no cards, pack 1. The layers and the names stay as they are."""
        with self.lock: self.cards, self.n = [], 0; self.S['pack'] = 1; self._save()

    def change(self, new):
        with self.lock:
            for k, v in (new.get('layers') or {}).items():
                if k in LAYERS: self.S['layers'][k] = bool(v)
            for k, kind in INFO.items():
                if k in new: self.S[k] = str(new[k] or '').strip()[:40] if kind is str else max(kind(0), min(kind(new[k] or 0), kind(999)))
            self._save()

    def tick(self, now=None):
        """With a pause set: a long quiet spell after a pack's cards means the next pack is being opened. True when the pack moved on."""
        with self.lock:
            S = self.S; last = max((c['at'] for c in self.cards if c['pack'] == S['pack']), default=None)
            if S['pause'] and last is not None and (now or time.time()) - last >= S['pause']: S['pack'] += 1; self._save(); return True
        return False

    def state(self, hint=None):
        """Everything the overlay page draws. hint: (name of what is being opened, '1st' or other) for before the first card."""
        with self.lock:
            S, cs = self.S, self.cards; cur = [c for c in cs if c['pack'] == S['pack']]; total = lambda xs: round(sum(c['usd'] or 0 for c in xs), 2)
            short = lambda c: {k: c.get(k) for k in SHORT}; by = {}
            for c in cs: by.setdefault(c['pack'], []).append(c)
            src = cur or [c for c in cs if c['pack'] == max((p for p in by if p < S['pack']), default=0)] or cs[-1:]  # the pack plate keeps the last pack's name until this pack's first card
            title = S['opening'] or (Counter(c['set'] for c in src).most_common(1)[0][0] if src else (hint or ('', ''))[0])
            first = (Counter(c['printing'] for c in src).most_common(1)[0][0] if src else (hint or ('', ''))[1]) == '1st'
            # a card with no trustworthy ungraded price (1st Edition Charizard) still has to place: a rough guess from its graded prices, used only for the order, never shown
            worth = lambda c: c['usd'] or (c.get('g9') or 0) / 8 or (c.get('psa10') or 0) / 100
            priced = [c for c in cs if worth(c)]
            return dict(type='session', layers=dict(S['layers']), name=S['name'],
                        pack=dict(n=S['pack'], of=S['packs'], size=S['pack_size'], title=title, first=first, usd=total(cur), cards=[short(c) for c in cur]),
                        totals=dict(usd=total(cs), cards=len(cs), packs=len(by), best=short(max(priced, key=worth)) if priced else None),
                        recent=[short(c) for c in cs[-16:][::-1]], top=[short(c) for c in sorted(priced, key=lambda c: -worth(c))[:5]],
                        packs=[dict(n=p, usd=total(x), cards=len(x)) for p, x in sorted(by.items())][-12:])

    def panel(self, newest=200):
        """For the control panel: the settings, and the counted cards, newest first."""
        with self.lock:
            cur = [c for c in self.cards if c['pack'] == self.S['pack']]
            return dict(settings=dict(self.S, layers=dict(self.S['layers'])), cards=[dict({k: c.get(k) for k in SHORT}, at=c['at']) for c in self.cards[::-1][:newest]], count=len(self.cards),
                        usd=round(sum(c['usd'] or 0 for c in self.cards), 2), in_pack=len(cur), pack_usd=round(sum(c['usd'] or 0 for c in cur), 2))
