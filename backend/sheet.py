"""Contact sheets: original (top) vs retouched (bottom), labelled with the selection verdict."""
import json, sys, os, glob
import cv2, numpy as np
src, out = sys.argv[1], sys.argv[2]
rows = {r["name"]: r for r in json.load(open(os.path.join(out, "rows.json")))}
names = sorted(rows)
CW, CH = 230, 306
def fit(im):
    h, w = im.shape[:2]; s = min(CW / w, CH / h)
    im = cv2.resize(im, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    canvas = np.full((CH, CW, 3), 255, np.uint8)
    y, x = (CH - im.shape[0]) // 2, (CW - im.shape[1]) // 2
    canvas[y:y + im.shape[0], x:x + im.shape[1]] = im
    return canvas
def label(cell, text, color=(30, 30, 30)):
    cv2.rectangle(cell, (0, 0), (CW, 20), (255, 255, 255), -1)
    cv2.putText(cell, text, (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA)
    return cell
per = 7
for k in range(0, len(names), per):
    top, bot = [], []
    for n in names[k:k + per]:
        r = rows[n]
        path = glob.glob(os.path.join(src, n + ".*"))[0]
        from PIL import Image
        a = cv2.cvtColor(np.asarray(Image.open(path).convert("RGB")), cv2.COLOR_RGB2BGR)
        b = cv2.imread(os.path.join(out, n + "_after.jpg"))
        bad = r["hard_fail"] or r["total"] < 0.55
        top.append(label(fit(a), f"{n} {'RETAKE' if bad else 'ok'} {r['total']:.2f} {r['hard_fail'] or ''}", (0, 0, 200) if bad else (0, 120, 0)))
        bot.append(label(fit(b), f"{n} after {r['size'][0]}x{r['size'][1]}"))
    while len(top) < per:
        top.append(np.full((CH, CW, 3), 255, np.uint8)); bot.append(np.full((CH, CW, 3), 255, np.uint8))
    sheet = np.vstack([np.hstack(top), np.hstack(bot)])
    cv2.imwrite(os.path.join(out, f"sheet_{k // per + 1}.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 90])
    print("sheet", k // per + 1, sheet.shape)
