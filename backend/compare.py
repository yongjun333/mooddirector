"""Run the retouch engine on every sample and write side-by-side before/after images."""
import glob, os, sys, json
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(__file__))
from app.retouch import retouch

os.makedirs("out", exist_ok=True)
preset = sys.argv[1] if len(sys.argv) > 1 else "clean"
for path in sorted(glob.glob("samples/*.jpg")):
    name = os.path.splitext(os.path.basename(path))[0]
    data = open(path, "rb").read()
    out, rep = retouch(data, preset=preset)
    open(f"out/{name}_{preset}.jpg", "wb").write(out)
    a = cv2.imread(path); b = cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_COLOR)
    h = 700
    a = cv2.resize(a, (int(a.shape[1] * h / a.shape[0]), h)); b = cv2.resize(b, (int(b.shape[1] * h / b.shape[0]), h))
    sep = np.full((h, 12, 3), 255, np.uint8)
    cv2.imwrite(f"out/{name}_{preset}_compare.jpg", np.hstack([a, sep, b]), [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(name, json.dumps(rep.as_dict(), ensure_ascii=False))
