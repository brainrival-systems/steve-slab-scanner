"""Find every card in a video by matching frames to official set art (local, free).
usage: python3 scan.py <video> <project_dir> --sets gym1[,gym2] [--start S --end E] [--fps 10] [--workers 4] [--gate yellow|none]
Writes hits.jsonl: one line per card per sampled frame, with its corners in full-frame pixels."""
import argparse, json, os, subprocess, sys, time
from multiprocessing import get_context
import numpy as np, cv2
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load(sets):
    D, K, I, ids, names = [], [], [], [], []
    for s in sets:
        z = np.load(f'{ROOT}/cache/index_{s}.npz'); D.append(z['d']); K.append(z['k']); I.append(z['i'] + len(ids)); ids += list(z['ids']); names += list(z['names'])
    return np.concatenate(D), np.concatenate(K), np.concatenate(I), ids, names

def roi_of(f, gate):
    H, W = f.shape[:2]
    if gate == 'none': return 0, 0, W, H
    s = cv2.cvtColor(cv2.resize(f, (480, 270), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV)
    m = cv2.inRange(s, (19, 120, 130), (35, 255, 255)); m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(m, np.ones((9, 9), np.uint8)))
    st = [x for x in st[1:] if x[4] > 250]
    if not st: return None
    x0, y0 = min(x[0] for x in st), min(x[1] for x in st); x1, y1 = max(x[0] + x[2] for x in st), max(x[1] + x[3] for x in st)
    q = W / 480; p = 12
    return int(max(0, x0 - p) * q), int(max(0, y0 - p) * q), int(min(480, x1 + p) * q), int(min(270, y1 + p) * q)

def good_quad(q, W, H):
    a = cv2.contourArea(q)
    if a < 2500 or a > W * H * 1.5 or not cv2.isContourConvex(q): return 0
    s = [np.linalg.norm(q[i] - q[(i + 1) % 4]) for i in range(4)]
    w, h = (s[0] + s[2]) / 2, (s[1] + s[3]) / 2
    if not (.35 < w / (h + 1e-6) < 1.35) or min(s[0], s[2]) / max(s[0], s[2]) < .5 or min(s[1], s[3]) / max(s[1], s[3]) < .5: return 0
    return a

def work(job):
    video, sets, t0, t1, fps, gate, W, H, part = job
    if os.path.exists(part): return t0, 0, 0, sum(1 for _ in open(part)), 'kept'  # finished in an earlier run
    cv2.setNumThreads(1)
    d, k, ci, ids, names = load(sets)
    fl = cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=40)); fl.add([d]); fl.train()
    sift = cv2.SIFT_create(nfeatures=2500, contrastThreshold=0.025); box = np.float32([[0, 0], [420, 0], [420, 578], [0, 578]]).reshape(-1, 1, 2)
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-threads', '2', '-ss', str(t0), '-t', str(t1 - t0), '-i', video, '-vf', f'fps={fps}', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE)
    n = used = hits = 0
    with open(part + '.tmp', 'w') as out:
        while True:
            b = p.stdout.read(W * H * 3)
            if len(b) < W * H * 3: break
            f = np.frombuffer(b, np.uint8).reshape(H, W, 3); t = t0 + n / fps; n += 1
            r = roi_of(f, gate)
            if not r: continue
            used += 1; x0, y0, x1, y1 = r; g = cv2.cvtColor(f[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
            z = min(1.0, 1000 / max(g.shape))  # SIFT doubles the image internally: cap it or memory balloons
            if z < 1: g = cv2.resize(g, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
            kp, de = sift.detectAndCompute(g, None)
            if de is None or len(kp) < 12: continue
            de = np.sqrt(de / (de.sum(1, keepdims=True) + 1e-7)).astype(np.float32)
            by = {}
            for m in fl.knnMatch(de, k=2):
                if len(m) == 2 and m[0].distance < .78 * m[1].distance: by.setdefault(int(ci[m[0].trainIdx]), []).append(m[0])
            for c, ms in by.items():
                if len(ms) < 8: continue
                A = k[[m.trainIdx for m in ms]].reshape(-1, 1, 2); B = np.float32([kp[m.queryIdx].pt for m in ms]).reshape(-1, 1, 2)
                M, inl = cv2.findHomography(A, B, cv2.RANSAC, 6)
                if M is None or inl.sum() < 8: continue
                q = cv2.perspectiveTransform(box, M).reshape(4, 2) / z + [x0, y0]; a = good_quad(q.astype(np.float32), W, H)
                if not a: continue
                hits += 1; sharp = float(cv2.Laplacian(g, cv2.CV_32F).var())
                out.write(json.dumps(dict(t=round(t, 3), id=ids[c], name=names[c], inl=int(inl.sum()), votes=len(ms), area=round(a / (W * H), 4), sharp=round(sharp, 1), q=[[round(float(v)) for v in xy] for xy in q])) + '\n')
            if n % 50 == 0: out.flush()
    p.wait()
    if p.returncode == 0: os.replace(part + '.tmp', part)
    return t0, n, used, hits, p.returncode

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('video'); ap.add_argument('project'); ap.add_argument('--sets', required=True)
    ap.add_argument('--start', type=float, default=0); ap.add_argument('--end', type=float); ap.add_argument('--fps', type=float, default=10)
    ap.add_argument('--workers', type=int, default=3); ap.add_argument('--gate', default='yellow'); ap.add_argument('--out', default='hits.jsonl'); a = ap.parse_args()
    W, H, dur = [float(x) for x in subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height:format=duration', '-of', 'csv=p=0', a.video], capture_output=True, text=True).stdout.replace('\n', ',').split(',')[:3]]
    end = min(a.end or dur, dur); os.makedirs(f'{a.project}/parts', exist_ok=True); step = max(5, min(30, (end - a.start) / a.workers)); jobs = []; t = a.start
    while t < end - 1e-6: jobs.append((a.video, a.sets.split(','), t, min(t + step, end), a.fps, a.gate, int(W), int(H), f'{a.project}/parts/{t:09.3f}.jsonl')); t += step
    st = time.time(); tot = [0, 0, 0]
    with get_context('spawn').Pool(a.workers, maxtasksperchild=4) as pool:
        for t0, n, used, h, rc in pool.imap_unordered(work, jobs):
            tot = [tot[0] + n, tot[1] + used, tot[2] + h]; print(f'{t0:7.1f}s  {n} frames, {used} with cards, {h} matches, ffmpeg rc {rc}  [{time.time() - st:.0f}s]', flush=True)
    with open(f'{a.project}/{a.out}', 'w') as o:
        for j in jobs: o.write(open(j[-1]).read()); os.remove(j[-1])
    print('total frames/with cards/matches', tot, f'{time.time() - st:.0f}s')
