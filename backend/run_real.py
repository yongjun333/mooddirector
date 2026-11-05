"""Run selection scoring + retouch over a folder of real photos and print one row per photo."""
import glob, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
import cv2, numpy as np
from app.selection import score_shot
from app.retouch import retouch

src = sys.argv[1] if len(sys.argv) > 1 else "real"
out = sys.argv[2] if len(sys.argv) > 2 else "out_real"
os.makedirs(out, exist_ok=True)
print(f"{'file':5s} {'face':4s} {'ratio':>5s} {'var':>6s} {'ear':>5s} {'frame':>5s} {'exp':>4s} {'total':>5s}  {'fail':9s} problems | wb | skin before->after | ms")
rows = []
for path in sorted(glob.glob(os.path.join(src, "p*.*"))):
    name = os.path.splitext(os.path.basename(path))[0]
    data = open(path, "rb").read()
    t = time.time()
    s = score_shot(data, 0)
    jpg, rep = retouch(data, preset="clean")
    ms = int((time.time() - t) * 1000)
    open(os.path.join(out, f"{name}_after.jpg"), "wb").write(jpg)
    fr = '  -  ' if s.framing is None else f"{s.framing:5.2f}"
    ear = '  -  ' if s.ear is None else f"{s.ear:5.2f}"
    ratio = '  -  ' if s.face_ratio is None else f"{s.face_ratio:5.2f}"
    print(f"{name:5s} {'Y' if s.face_found else '-':4s} {ratio} {s.sharp_var:6.1f} {ear} {fr} {s.exposure:4.2f} {s.total:5.2f}  {str(s.hard_fail):9s} {','.join(s.problems) or '-'} | {rep.wb_gains} | {rep.skin_ab_before}->{rep.skin_ab_after} | {ms}")
    rows.append(dict(name=name, **s.as_dict(), wb=rep.wb_gains, skin=(rep.skin_ab_before, rep.skin_ab_after), levels=rep.levels, med=(rep.median_before, rep.median_after), crop=rep.crop_box, size=rep.size_out))
json.dump(rows, open(os.path.join(out, "rows.json"), "w"), ensure_ascii=False)
