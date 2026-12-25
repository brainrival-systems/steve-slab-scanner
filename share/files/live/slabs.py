"""When a slab goes on, on which side, and when it leaves. The engine says which cards it is sure of; this file only keeps time.
2.6 s on screen, 3.2 s for a big card, shorter when the next card arrives. Give it a steady clock in seconds."""


class Director:
    FULL, BIG, MIN, FLOOR, SWAP, EXIT = 2.6, 3.2, 1.25, 1.1, .30, .34
    ZONE = {'left': (50, 720), 'right': (1200, 1870)}  # where the slab sits on a 1920x1080 picture
    AGAIN, STILL, MAX_WAIT = 30, 2.5, 2.0  # seconds: before the same card may show again, before a card counts as gone, before a waiting slab is dropped

    def __init__(self, ready, score):
        """ready(card_id) -> True (show it), False (never: no data, or too cheap), None (its facts are still loading). score(card_id) -> its Steve score."""
        self.ready, self.score, self.W, self.H, self.auto = ready, score, 1920, 1080, True
        self.last, self.cur, self.queue, self.side, self.n = {}, None, [], 'left', 0

    def frame(self, t, cards):
        """The cards in one picture. Returns commands: ('prep', card_id), ('show', event), ('dur', event_id, seconds), ('skip', card_id)."""
        out = []
        for s in cards:
            key = s['name']; r = self.last.get(key)  # by name: the same picture exists in several sets
            if r and t - r['seen'] <= self.STILL: r['seen'] = t; continue  # still the showing that has its slab
            if r and t - r['seen'] < self.AGAIN: continue
            if not self.auto: continue
            ok = self.ready(s['id'])
            if ok is None or not s['ok']: out.append(('prep', s['id'])); continue
            self.last[key] = dict(seen=t)
            if ok: out += self._confirm(t, s)
            else: out.append(('skip', s['id']))  # no slab (too cheap, or no data), but it was pulled
        return out + self.tick(t)

    def manual(self, t, cid, name=None, side=None):
        """Show a card by hand (the control panel), right now: whatever is on leaves, anything waiting is dropped."""
        out = self.hide(t); self.cur = None
        if side in self.ZONE: self.side = side
        self.last[name or cid] = dict(seen=t); return out + self._confirm(t, dict(id=cid, q=None, match=0)) + self.tick(t)

    def hide(self, t):
        """Take the slab off now and forget anything waiting."""
        self.queue.clear(); c = self.cur
        if c and t < c['start'] + c['dur'] - self.EXIT: c['dur'] = t + self.EXIT - c['start']; return [('dur', c['id'], c['dur'])]
        return []

    def _side(self, q):
        """Don't sit on top of the real card: use the other side when this one covers it more."""
        if q is None: return self.side
        kx, ky = 1920 / self.W, 1080 / self.H; xs, ys = [x[0] * kx for x in q], [x[1] * ky for x in q]
        x0, x1, y0, y1 = max(0, min(xs)), min(1920, max(xs)), max(0, min(ys)), min(1080, max(ys)); area = max(1, (x1 - x0) * (y1 - y0))
        cover = {s: max(0, min(x1, z[1]) - max(x0, z[0])) * max(0, min(y1, 870) - max(y0, 190)) / area for s, z in self.ZONE.items()}
        other = 'right' if self.side == 'left' else 'left'
        if cover[self.side] > .08 and cover[other] < cover[self.side] - .05: self.side = other
        return self.side

    def _confirm(self, t, s):
        out = []; self.n += 1; e = dict(id=self.n, card_id=s['id'], side=self._side(s['q']), t_confirm=t, match=s['match'], dur=self.BIG if (self.score(s['id']) or 0) >= 6 else self.FULL)
        last = self.queue[-1] if self.queue else self.cur
        if last is None or t >= last['start'] + last['dur'] - self.SWAP: e['start'] = t
        else:  # a slab is on: let it have its minimum, then swap
            end = max(last['start'] + (self.FLOOR if last['late'] > .4 else self.MIN), t + self.EXIT)
            if end < last['start'] + last['dur']:
                last['dur'] = end - last['start']
                if last is self.cur: out.append(('dur', last['id'], last['dur']))
            e['start'] = max(t, last['start'] + last['dur'] - self.SWAP)
        e['late'] = e['start'] - t; self.queue.append(e); return out

    def tick(self, t):
        """Call often (also between pictures): starts waiting slabs on time."""
        out = []
        while self.queue and t >= self.queue[0]['start']:
            e = self.queue.pop(0)
            if t - e['t_confirm'] <= self.MAX_WAIT: self.cur = e; out.append(('show', e))  # else the stream has moved on
        if self.cur and t >= self.cur['start'] + self.cur['dur']: self.cur = None
        return out
