"""Calibrate the blur metric on real photos: originals vs the same photos blurred on purpose."""
import sys, glob, os
sys.path.insert(0, '.')
import cv2, numpy as np
from app.retouch import load_image, _luma

NORM = 800
def norm_gray(rgb):
    h, w = rgb.shape[:2]; s = NORM / w
    small = cv2.resize(rgb, (NORM, int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else rgb
    luma = _luma(small)
    ref = float(np.median(luma))
    gain = float(np.clip(0.45 / max(ref, 0.02), 1.0, 5.0))
    return np.clip(luma * 255.0 * gain, 0, 255).astype(np.float32), small

def block_sharp(g, block=40, pct=90):
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) ** 2
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) ** 2
    H, W = g.shape
    bh, bw = H // block, W // block
    ex = gx[:bh * block, :bw * block].reshape(bh, block, bw, block).mean(axis=(1, 3))
    ey = gy[:bh * block, :bw * block].reshape(bh, block, bw, block).mean(axis=(1, 3))
    return float(np.sqrt(min(np.percentile(ex, pct), np.percentile(ey, pct))))

def flat_fraction(small):
    g = (small * 255).astype(np.int16).mean(axis=-1)
    dx = np.abs(np.diff(g, axis=1))[:-1, :]; dy = np.abs(np.diff(g, axis=0))[:, :-1]
    return float(((dx < 0.5) & (dy < 0.5)).mean())

def motion(img, k, ang):
    ker = np.zeros((k, k), np.float32); ker[k // 2, :] = 1.0 / k
    M = cv2.getRotationMatrix2D((k / 2 - .5, k / 2 - .5), ang, 1.0)
    ker = cv2.warpAffine(ker, M, (k, k)); ker /= ker.sum()
    return cv2.filter2D(img, -1, ker)

rows = []
print(f"{'file':5s} {'orig':>6s} | {'g1.5':>6s} {'g2.5':>6s} {'g4':>6s} | {'mH9':>6s} {'mH15':>6s} {'mD15':>6s} | flat")
for p in sorted(glob.glob('../real/p*.*')):
    n = os.path.basename(p)[:3]
    rgb = load_image(open(p, 'rb').read())
    g, small = norm_gray(rgb)
    o = block_sharp(g)
    v = []
    for sig in (1.5, 2.5, 4.0):
        v.append(block_sharp(cv2.GaussianBlur(g, (0, 0), sig)))
    for k, a in ((9, 0), (15, 0), (15, 45)):
        v.append(block_sharp(motion(g, k, a)))
    ff = flat_fraction(small)
    rows.append((n, o, v, ff))
    print(f"{n:5s} {o:6.1f} | {v[0]:6.1f} {v[1]:6.1f} {v[2]:6.1f} | {v[3]:6.1f} {v[4]:6.1f} {v[5]:6.1f} | {ff:.2f}")
orig = [r[1] for r in rows if r[0] not in ('p09',)]
print('\noriginals (excl. p09 screenshot): min %.1f  median %.1f' % (min(orig), float(np.median(orig))))
print('blurred g2.5   : max %.1f median %.1f' % (max(r[2][1] for r in rows if r[0] != 'p09'), float(np.median([r[2][1] for r in rows if r[0] != 'p09']))))
print('blurred g1.5   : max %.1f' % max(r[2][0] for r in rows if r[0] != 'p09'))
print('motion H15     : max %.1f' % max(r[2][4] for r in rows if r[0] != 'p09'))
