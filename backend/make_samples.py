"""Generate 'sloppy shot' test photos from a public-domain sample portrait (skimage astronaut)."""
import sys, numpy as np, cv2
from skimage import data

def save(name, rgb):
    out = np.clip(rgb * 255 + 0.5, 0, 255).astype(np.uint8)
    cv2.imwrite(f"samples/{name}.jpg", cv2.cvtColor(out, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])

rng = np.random.default_rng(7)
base = data.astronaut().astype(np.float32) / 255.0
base = np.clip(cv2.resize(base, (1024, 1024), interpolation=cv2.INTER_CUBIC), 0, 1)

# phone-style 3:4 portrait: crop the sides of the square portrait (no synthetic padding)
tall = base[:, 128:896]                                                      # 768 x 1024
tall = np.clip(cv2.resize(tall, (900, 1200), interpolation=cv2.INTER_CUBIC), 0, 1)

# 1) dark room, blue cast, sensor noise
a = np.power(tall, 1.9) * np.array([0.82, 0.95, 1.18])
a = a + rng.normal(0, 0.028, a.shape)
save("dark_blue_noisy", np.clip(a, 0, 1))

# 2) warm indoor tungsten cast, slightly dim
b = np.power(tall, 1.35) * np.array([1.22, 0.98, 0.70])
b = b + rng.normal(0, 0.008, b.shape)
save("orange_indoor", np.clip(b, 0, 1))

# 3) backlit: bright window gradient behind, subject underexposed
h, w = tall.shape[:2]
yy, xx = np.mgrid[0:h, 0:w]
glow = np.clip(1.0 - np.hypot((xx - w * 0.5) / (w * 0.9), (yy - h * 0.35) / (h * 0.9)), 0, 1)[..., None]
c = np.power(tall, 1.6) * (0.55 + 0.0 * glow) + 0.45 * glow ** 1.5
c = c + rng.normal(0, 0.006, c.shape)
save("backlit_flat", np.clip(c, 0, 1))

# 4) already ok but wide landscape-ish crop (tests cropping to 4:5)
d = cv2.resize(base, (1200, 800), interpolation=cv2.INTER_AREA)
save("wide_ok", np.clip(d * 0.92, 0, 1))
print("ok")
