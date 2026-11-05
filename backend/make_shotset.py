"""Build a test set of 'same pose, different takes' from the sample portrait."""
import io, sys, numpy as np, cv2
from PIL import Image
from skimage import data as skdata
sys.path.insert(0, '.')
from app.retouch import detect_face

def base_portrait():
    b = skdata.astronaut().astype(np.float32) / 255.0
    b = np.asarray(Image.fromarray((b * 255).astype(np.uint8)).resize((900, 900)), dtype=np.float32) / 255.0
    return b[:, 100:775]          # 675 x 900 (3:4)

def jpg(a, q=92):
    buf = io.BytesIO()
    Image.fromarray(np.clip(a * 255 + .5, 0, 255).astype(np.uint8)).save(buf, 'JPEG', quality=q)
    return buf.getvalue()

def motion_blur(a, k=21):
    ker = np.zeros((k, k), np.float32); ker[k // 2, :] = 1.0 / k
    return cv2.filter2D(a, -1, ker)

def close_eyes(a):
    """Stand-in for closed eyelids: smear the eye band so no eye structure remains, keep the face findable."""
    out = a.copy()
    x, y, w, h = detect_face(a)
    ys, ye = int(y + 0.30 * h), int(y + 0.46 * h)
    xs, xe = int(x + 0.14 * w), int(x + 0.86 * w)
    band = cv2.GaussianBlur(out[ys:ye, xs:xe], (0, 0), 7.0)
    skin = np.median(a[int(y + 0.55 * h): int(y + 0.75 * h), int(x + 0.25 * w): int(x + 0.75 * w)].reshape(-1, 3), axis=0)
    out[ys:ye, xs:xe] = band * 0.45 + skin * 0.55
    return out

def shot_set():
    p = base_portrait()
    # cut: shift so the head touches the top edge
    x, y, w, h = detect_face(p)
    cut = p[max(0, y - 4):, :]
    cut = cv2.resize(cut, (p.shape[1], p.shape[0]))
    return {
        "sharp": p,
        "blur_gauss": cv2.GaussianBlur(p, (0, 0), 4.0),
        "blur_motion": motion_blur(p, 25),
        "eyes_closed": close_eyes(p),
        "cut_top": cut,
        "dark": np.power(p, 3.5) * 0.35,
    }

if __name__ == "__main__":
    from app.selection import score_shot
    for name, a in shot_set().items():
        s = score_shot(jpg(a), 0)
        print(f"{name:12s} total={s.total:.2f} var={s.sharp_var:7.1f} sharp={s.sharp:.2f} eyes={s.eyes:.2f} frame={s.framing:.2f} exp={s.exposure:.2f} fail={s.hard_fail} {s.problems}")
