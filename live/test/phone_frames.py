"""Test tool: make phone-like pictures of cards. Two kinds:
  synth(...)  a card picture laid on a table, tilted and turned, soft light, a little blur and noise (no real phone photos exist yet)
  crop(...)   a real frame of the test video cut down to what a phone held near the card would see"""
import math, numpy as np, cv2

def table(W, H, rng):
    """A plain wooden-table sort of background."""
    base = np.array([rng.integers(40, 150), rng.integers(60, 160), rng.integers(80, 190)], np.float32)  # BGR, brownish to grey
    g = np.linspace(0, 1, W, dtype=np.float32)[None, :] * rng.uniform(-30, 30) + np.linspace(0, 1, H, dtype=np.float32)[:, None] * rng.uniform(-30, 30)
    grain = cv2.GaussianBlur(rng.normal(0, 22, (H, W)).astype(np.float32), (0, 0), sigmaX=18, sigmaY=1.2)
    return np.clip(base[None, None, :] + (g + grain)[:, :, None], 0, 255).astype(np.uint8)

def synth(art, W=720, H=560, fill=.6, seed=0, tilt=16, turn=12, glare=0.0, blur=.8, noise=3.0, quality=80, bg=None, shift=.12, thumb=False):
    """art: BGR card picture. Returns (jpeg bytes, the card's corners in the picture)."""
    rng = np.random.default_rng(seed); ch = fill * H; cw = ch * 63 / 88
    a = cv2.resize(art, (int(cw * 2), int(ch * 2)), interpolation=cv2.INTER_AREA); h2, w2 = a.shape[:2]
    mask = np.zeros((h2, w2), np.uint8); r = int(w2 * .045); cv2.rectangle(mask, (r, 0), (w2 - r, h2), 255, -1); cv2.rectangle(mask, (0, r), (w2, h2 - r), 255, -1)
    for cx, cy in ((r, r), (w2 - r, r), (w2 - r, h2 - r), (r, h2 - r)): cv2.circle(mask, (cx, cy), r, 255, -1)
    yaw, pitch, roll = (math.radians(rng.uniform(-t, t)) for t in (tilt, tilt, turn)); f = 1.25 * H
    Ry = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]]); Rx = np.array([[1, 0, 0], [0, math.cos(pitch), -math.sin(pitch)], [0, math.sin(pitch), math.cos(pitch)]])
    Rz = np.array([[math.cos(roll), -math.sin(roll), 0], [math.sin(roll), math.cos(roll), 0], [0, 0, 1]]); R = Rz @ Rx @ Ry
    c3 = np.array([[-cw / 2, -ch / 2, 0], [cw / 2, -ch / 2, 0], [cw / 2, ch / 2, 0], [-cw / 2, ch / 2, 0]]) @ R.T; c3[:, 2] += f
    ctr = np.array([W / 2 + rng.uniform(-shift, shift) * W, H / 2 + rng.uniform(-shift, shift) * H]); q = (c3[:, :2] * f / c3[:, 2:3] + ctr).astype(np.float32)
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [w2, 0], [w2, h2], [0, h2]]), q)
    out = (table(W, H, rng) if bg is None else cv2.resize(bg, (W, H))).astype(np.float32)
    card = cv2.warpPerspective(a, M, (W, H), flags=cv2.INTER_AREA).astype(np.float32); m = cv2.warpPerspective(mask, M, (W, H), flags=cv2.INTER_AREA).astype(np.float32)[:, :, None] / 255
    sh = cv2.GaussianBlur(cv2.warpPerspective(mask, M @ np.float32([[1, 0, 4], [0, 1, 10], [0, 0, 1]]), (W, H)).astype(np.float32), (0, 0), 9)[:, :, None] / 255
    out = out * (1 - .45 * sh); out = out * (1 - m) + card * m
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); ang = rng.uniform(0, 2 * math.pi)
    light = 1 + rng.uniform(.08, .22) * ((xx - W / 2) * math.cos(ang) + (yy - H / 2) * math.sin(ang)) / (W / 2); out *= light[:, :, None]  # light falls across the table
    if glare > 0:  # a soft bright patch on the card, as from a lamp on a glossy sleeve
        gx, gy = q.mean(0) + rng.uniform(-.25, .25, 2) * [cw, ch]; g = np.exp(-(((xx - gx) / (cw * .32)) ** 2 + ((yy - gy) / (ch * .2)) ** 2)); out = out + (255 - out) * (glare * g)[:, :, None] * m
    if thumb:  # a thumb over the bottom edge, as when the card is held
        tx, ty = (q[2] * rng.uniform(.25, .75) + q[3] * rng.uniform(.25, .75)) / 1.0 * 0 + q[3] + (q[2] - q[3]) * rng.uniform(.2, .8); t = np.zeros((H, W), np.float32)
        cv2.ellipse(t, (int(tx), int(ty + ch * .02)), (int(cw * .13), int(ch * .17)), float(rng.uniform(-25, 25)), 0, 360, 1.0, -1); t = cv2.GaussianBlur(t, (0, 0), 2)[:, :, None]; out = out * (1 - t) + np.float32([150, 175, 225]) * t
    if blur > 0: out = cv2.GaussianBlur(out, (0, 0), blur)
    out = np.clip(out + rng.normal(0, noise, out.shape), 0, 255).astype(np.uint8)
    return cv2.imencode('.jpg', out, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes(), q

def crop(frame, quad, W=720, H=560, fill=.6, upscale_limit=2.5, quality=82):
    """Cut a 1920x1080 video frame down to a phone view centred on the card. The card is never blown up more than upscale_limit."""
    q = np.float32(quad); ch = max(np.linalg.norm(q[1] - q[2]), np.linalg.norm(q[0] - q[3])); ctr = q.mean(0)
    wh = max(ch / fill, H / upscale_limit); ww = wh * W / H; x0, y0 = ctr[0] - ww / 2, ctr[1] - wh / 2
    fh, fw = frame.shape[:2]  # keep the view inside the video frame where it fits, so the edges are real picture
    if ww <= fw: x0 = min(max(x0, 0), fw - ww)
    if wh <= fh: y0 = min(max(y0, 0), fh - wh)
    M = np.float32([[W / ww, 0, -x0 * W / ww], [0, H / wh, -y0 * H / wh]])
    out = cv2.warpAffine(frame, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101)
    return cv2.imencode('.jpg', out, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes(), (q - [x0, y0]) * [W / ww, H / wh]
