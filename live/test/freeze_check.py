"""Test tool: find moments in a recording where the picture stops moving (repeated frames).
usage: python3 freeze_check.py <recording> [start=0] [seconds=20] [min_frozen_frames=6]"""
import subprocess, sys, numpy as np
v = sys.argv[1]; a = float(sys.argv[2]) if len(sys.argv) > 2 else 0; d = float(sys.argv[3]) if len(sys.argv) > 3 else 20; need = int(sys.argv[4]) if len(sys.argv) > 4 else 6
W, H = 320, 180
raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(a), '-t', str(d), '-i', v, '-vf', f'scale={W}:{H},format=gray', '-f', 'rawvideo', '-'], capture_output=True).stdout
f = np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(np.int16); n = len(f)
# right half of the picture only: the slab animates on the left and must not hide a frozen video
df = np.abs(f[1:, :, W // 2:] - f[:-1, :, W // 2:]).mean((1, 2)); still = df < .35; runs = []; i = 0
while i < len(still):
    if still[i]:
        j = i
        while j < len(still) and still[j]: j += 1
        if j - i >= need: runs.append((a + (i + 1) / 60, (j - i) / 60))
        i = j
    else: i += 1
print(n, 'frames checked from', a, 's;', len(runs), 'freezes of', need, 'frames or more;', f'frozen {sum(r[1] for r in runs):.2f}s in all')
for t, l in runs: print(f'  picture stops at {t:6.2f}s for {l:.2f}s')
