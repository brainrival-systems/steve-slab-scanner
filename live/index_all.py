"""Build the search index over every English card picture, so one camera frame can be narrowed to a short list of likely cards.
usage: python3 -I index_all.py [--feats 300] [--words 500000] [--check 150]      (heavy: run it through guard.py; about 6 minutes)
Reads cache/all_en/catalog.json + img/.  Writes cache/all_en/index/:
  cards.json      the cards, in index order
  vocab.npy       the "words": half a million sample patterns
  inv.npz         for each word, the cards that contain a pattern like it
  check_desc.npy  each card's strongest patterns, for the careful check of a short-listed card
  check_kp.npy    where those patterns sit on the card
How it works: each card picture is described by a few hundred small patterns. A frame's patterns vote for the cards that own similar ones."""
import argparse, json, os, re, time
import numpy as np, cv2
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); ALL = f'{ROOT}/cache/all_en'; OUT = f'{ALL}/index'
safe = lambda s: re.sub(r'[^A-Za-z0-9._-]', '_', s)
def img_path(c): return f"{ALL}/img/{safe(c['set'])}/{safe(c['id'])}.webp"
def rootsift(d): return np.sqrt(d / (d.sum(1, keepdims=True) + 1e-7)).astype(np.float32)
u8 = lambda x: np.clip(np.rint(x * 255), 0, 255).astype(np.uint8)

def main(a):
    os.makedirs(OUT, exist_ok=True); t0 = time.time(); cv2.setNumThreads(cv2.getNumberOfCPUs())
    cards = [c for c in json.load(open(f'{ALL}/catalog.json')) if c['image'] and os.path.exists(img_path(c))]; N = len(cards); F, V = a.feats, a.check
    print(N, 'card pictures', flush=True)
    sift = cv2.SIFT_create(nfeatures=F, contrastThreshold=0.03); tmp = f'{ALL}/desc_tmp.u8'
    D = np.lib.format.open_memmap(tmp, mode='w+', dtype=np.uint8, shape=(N * F, 128)); cnt = np.zeros(N, np.int32); KP = np.zeros((N, V, 2), np.float16)
    for i, c in enumerate(cards):
        im = cv2.imread(img_path(c), cv2.IMREAD_GRAYSCALE)
        if im is None: continue
        if im.shape != (337, 245): im = cv2.resize(im, (245, 337), interpolation=cv2.INTER_AREA)
        k, d = sift.detectAndCompute(im, None)
        if d is None: continue
        o = np.argsort([-x.response for x in k])[:F]; d = rootsift(d[o]); cnt[i] = len(o)  # strongest first
        D[i * F:i * F + len(o)] = u8(d); KP[i, :min(V, len(o))] = np.float32([k[j].pt for j in o[:V]])
        if (i + 1) % 4000 == 0: print(f'  patterns: {i + 1}/{N}  {time.time() - t0:.0f}s', flush=True)
    rows = np.concatenate([np.arange(i * F, i * F + cnt[i]) for i in range(N)]); M = len(rows); print(M, 'patterns,', f'{M / N:.0f} a card', f'{time.time() - t0:.0f}s', flush=True)
    # the "words": a large random sample of the patterns themselves. Fine-grained on purpose: a coarse vocabulary drowned the right card in noise.
    rng = np.random.default_rng(7); vocab = D[np.sort(rng.choice(rows, min(M, a.words), replace=False))].astype(np.float32) / 255; K = len(vocab)
    fl = cv2.flann_Index(vocab, dict(algorithm=1, trees=8)); word = np.empty(M, np.int32)
    for j in range(0, M, 200000):
        idx, _ = fl.knnSearch(D[rows[j:j + 200000]].astype(np.float32) / 255, 1, params=dict(checks=64)); word[j:j + 200000] = idx[:, 0]
    card = np.repeat(np.arange(N, dtype=np.int64), cnt); pair = np.unique(card * K + word); pc, pw = (pair // K).astype(np.uint16 if N < 65536 else np.int32), (pair % K).astype(np.int32)
    order = np.argsort(pw, kind='stable'); pc, pw = pc[order], pw[order]; df = np.bincount(pw, minlength=K); ptr = np.concatenate([[0], np.cumsum(df)]).astype(np.int64)
    idf = np.log(N / np.maximum(df, 1)).astype(np.float32); idf[df == 0] = 0
    check = np.lib.format.open_memmap(f'{OUT}/check_desc.npy', mode='w+', dtype=np.uint8, shape=(N, V, 128))
    for i in range(N): n = min(V, cnt[i]); check[i, :n] = D[i * F:i * F + n]
    check.flush(); del check
    np.save(f'{OUT}/check_kp.npy', KP); np.save(f'{OUT}/vocab.npy', u8(vocab)); np.savez(f'{OUT}/inv.npz', ptr=ptr, card=pc, idf=idf, cnt=np.minimum(cnt, V))
    json.dump([dict(id=c['id'], name=c['name'], set=c['set'], set_name=c['set_name'], number=c['number'], total=c['total'], year=c['year'], image=c['image']) for c in cards], open(f'{OUT}/cards.json', 'w'), ensure_ascii=False)
    del D; os.remove(tmp)
    print(f'index built: {N} cards, {K} words, {len(pc)} entries, longest list {df.max()}, {time.time() - t0:.0f}s')

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--feats', type=int, default=300); ap.add_argument('--words', type=int, default=500000); ap.add_argument('--check', type=int, default=150); main(ap.parse_args())
