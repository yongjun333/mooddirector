"""Mood Director retouch engine.

Takes a casually shot photo and returns a feed-ready JPEG (4:5), plus a metrics
dict describing what was changed. Pure functions, no I/O besides load/save helpers,
so the same code can run inside a Celery worker later.

Pipeline:
  load (EXIF-aware) -> face detect -> white balance -> exposure/tone ->
  local contrast -> denoise (only if noisy) -> preset grade -> 4:5 crop -> sharpen
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass, field, asdict
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageOps

from .skin import skin_mask, smooth_skin

ASSETS = os.path.join(os.path.dirname(__file__), "assets")
# Face-shape warping (close-range fix, eyes, jaw) is OFF by default: it distorted faces. MOOD_FACE_WARP=on enables it.
WARP_ON = os.environ.get("MOOD_FACE_WARP", "off").lower() == "on"
MAX_SIDE = 1280
TARGET_RATIO = 4 / 5  # width / height, Instagram portrait feed
SKIN_STRENGTH = 0.75  # how much of the skin evening/softening is applied inside the face mask


# --------------------------------------------------------------------------- presets
@dataclass(frozen=True)
class Preset:
    """A tone preset. Values are deliberately mild; skin safety is enforced separately."""
    name: str
    temp_shift: float      # +warm / -cool, in Lab b* units (small)
    tint_shift: float      # +magenta / -green, in Lab a* units (small)
    saturation: float      # multiplier on chroma
    contrast: float        # S-curve strength 0..1
    fade: float            # lifted blacks 0..0.1
    exposure_target: float # target median luminance 0..1


PRESETS = {
    "clean": Preset("clean", 0.0, 0.0, 1.10, 0.34, 0.00, 0.55),
    "warm_film": Preset("warm_film", 5.0, 1.0, 1.00, 0.38, 0.035, 0.53),
    "cool_mute": Preset("cool_mute", -4.5, -0.8, 0.86, 0.36, 0.03, 0.53),
    "soft_bright": Preset("soft_bright", 1.5, 0.4, 0.98, 0.20, 0.04, 0.60),
}


def preset_for_profile(tone: Optional[str]) -> str:
    """Map a diagnosed personal-color tone to a preset name (used by the pipeline later)."""
    t = (tone or "").lower()
    if "warm" in t or "웜" in t:
        return "warm_film"
    if "cool" in t or "쿨" in t:
        return "cool_mute"
    return "clean"


# --------------------------------------------------------------------------- metrics
@dataclass
class RetouchReport:
    preset: str
    face_found: bool = False
    wb_gains: tuple = (1.0, 1.0, 1.0)
    median_before: float = 0.0
    median_after: float = 0.0
    noise_before: float = 0.0
    denoised: bool = False
    skin_smoothed: bool = False
    reshape: dict = field(default_factory=dict)   # subtle eye/jaw refinement applied ({} = none)
    lens_pull: float = 0.0           # close-range distortion fix strength actually applied (0 = none)
    levels: tuple = (0.0, 1.0)
    skin_ab_before: Optional[tuple] = None
    skin_ab_after: Optional[tuple] = None
    crop_box: tuple = (0, 0, 0, 0)   # x0,y0,x1,y1 in the working image
    size_out: tuple = (0, 0)
    notes: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- io helpers
def load_image(data: bytes) -> np.ndarray:
    """Decode bytes to float32 RGB in [0,1], honouring EXIF orientation, capped to MAX_SIDE."""
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")
    w, h = img.size
    scale = MAX_SIDE / max(w, h)
    if scale < 1:
        img = img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    return strip_bars(np.asarray(img, dtype=np.float32) / 255.0)


def strip_bars(rgb: np.ndarray) -> np.ndarray:
    """Remove solid dark letterbox/pillarbox bars (screenshots, story exports).

    Only bars that are (a) connected to the image edge, (b) near-black AND flat, and
    (c) leave at least 40% of the frame are removed, so a genuinely dark night photo is kept.
    """
    h, w = rgb.shape[:2]
    luma = _luma(rgb)
    row_ok = (luma.mean(axis=1) < 0.04) & (luma.std(axis=1) < 0.012)
    col_ok = (luma.mean(axis=0) < 0.04) & (luma.std(axis=0) < 0.012)

    def trim(ok: np.ndarray) -> tuple[int, int]:
        n = len(ok)
        lo = 0
        while lo < n and ok[lo]:
            lo += 1
        hi = n
        while hi > lo and ok[hi - 1]:
            hi -= 1
        return lo, hi

    y0, y1 = trim(row_ok)
    x0, x1 = trim(col_ok)
    if (y1 - y0) < 0.4 * h or (x1 - x0) < 0.4 * w:
        return rgb
    if y0 < 0.02 * h and h - y1 < 0.02 * h and x0 < 0.02 * w and w - x1 < 0.02 * w:
        return rgb
    return rgb[y0:y1, x0:x1]


def encode_jpeg(rgb: np.ndarray, quality: int = 92) -> bytes:
    arr = np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    from PIL import ImageFile
    ImageFile.MAXBLOCK = max(ImageFile.MAXBLOCK, 64 * 1024 * 1024)   # optimize=True needs the whole stream in one block (noisy photos)
    Image.fromarray(arr).save(buf, format="JPEG", quality=quality, subsampling=0, optimize=True)
    return buf.getvalue()


# --------------------------------------------------------------------------- colour helpers
def _to_lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb.astype(np.float32), cv2.COLOR_RGB2LAB)


def _from_lab(lab: np.ndarray) -> np.ndarray:
    return np.clip(cv2.cvtColor(lab.astype(np.float32), cv2.COLOR_LAB2RGB), 0.0, 1.0)


def _luma(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


# --------------------------------------------------------------------------- face detection
def detect_face(rgb: np.ndarray) -> Optional[tuple]:
    """Main subject's face box (x, y, w, h), clamped to the image, or None.

    Thin wrapper over app.face (BlazeFace, Haar fallback) so the rest of the pipeline keeps
    one simple contract and the detector can be swapped in one place.
    """
    from .face import detect_face_info
    info = detect_face_info(rgb)
    if info is None:
        return None
    h, w = rgb.shape[:2]
    x, y, bw, bh = info.box
    x0, y0, x1, y1 = max(0, x), max(0, y), min(w, x + bw), min(h, y + bh)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    return int(x0), int(y0), int(x1 - x0), int(y1 - y0)


# --------------------------------------------------------------------------- steps
def auto_white_balance(rgb: np.ndarray, strength: float = 0.85) -> tuple[np.ndarray, tuple]:
    """Robust gray-world on mid-tones only, with limited gains.

    Pixels near black/white or highly saturated are ignored so a red wall or a white
    shirt does not drag the estimate. Gains are clamped so a legitimately warm scene
    (golden hour) is corrected, not neutralised.
    """
    luma = _luma(rgb)
    mx, mn = rgb.max(axis=-1), rgb.min(axis=-1)
    sat = (mx - mn) / (mx + 1e-4)
    total = rgb.shape[0] * rgb.shape[1]
    # Tier 1: near-neutral surfaces (wall, white shirt, paper) are the most reliable light probes.
    mask = (luma > 0.12) & (luma < 0.90) & (sat < 0.30)
    if mask.sum() < total * 0.05:
        # Tier 2: fall back to all mid-tones, but trust the estimate less.
        mask = (luma > 0.12) & (luma < 0.88) & (sat < 0.55)
        strength *= 0.7
    if mask.sum() < total * 0.03:
        return rgb, (1.0, 1.0, 1.0)
    means = np.array([rgb[..., c][mask].mean() for c in range(3)], dtype=np.float32)
    gray = means.mean()
    gains = gray / np.maximum(means, 1e-4)

    # Second opinion: the brightest near-neutral pixels (white shirt, specular, paper) should be
    # white under any light. Blend both estimates in log space; gray-world alone is biased by
    # naturally warm scenes (wooden room, beige wall) and under-corrects them.
    top = mask & (luma >= np.percentile(luma[mask], 88)) & (luma < 0.97)
    if top.sum() > total * 0.004:
        tmeans = np.array([rgb[..., c][top].mean() for c in range(3)], dtype=np.float32)
        wgains = tmeans.mean() / np.maximum(tmeans, 1e-4)
        gains = np.exp(0.5 * np.log(gains) + 0.5 * np.log(wgains))
    gains = np.clip(gains, 0.78, 1.28)
    gains = 1.0 + (gains - 1.0) * strength
    # deadband: a tiny estimated cast is usually the subject (warm skin, coloured outfit), not the light
    gains = np.where(np.abs(gains - 1.0) < 0.035, 1.0, gains)
    out = np.clip(rgb * gains[None, None, :], 0.0, 1.0)
    return out, tuple(float(g) for g in gains)


def auto_levels(rgb: np.ndarray) -> tuple[np.ndarray, tuple]:
    """Set black/white points from luma percentiles to remove haze (backlight, glass, dirty lens).

    Same black/white point for all channels so colour balance is untouched. Both points are
    capped so an intentionally dark or high-key photo is not stretched into a harsh one.
    """
    luma = _luma(rgb)
    lo = float(np.percentile(luma, 0.5))
    hi = float(np.percentile(luma, 99.7))
    lo = min(lo, 0.22)
    hi = max(hi, 0.92)
    if lo < 0.015 and hi > 0.97:
        return rgb, (0.0, 1.0)
    out = np.clip((rgb - lo) / max(hi - lo, 1e-3), 0.0, 1.0)
    return out, (round(lo, 3), round(hi, 3))


def guarded_white_balance(rgb: np.ndarray, face: Optional[tuple]) -> tuple[np.ndarray, tuple]:
    """White balance that never washes the face out.

    A scene dominated by one colour (autumn leaves, a wood wall) fools gray-world / white-patch into 'correcting'
    the colour away, and the skin goes pale or grey with it. When the skin already sat in a healthy range and the
    correction would remove more than ~15% of its colour, the correction is weakened until it does not.
    """
    out, gains = auto_white_balance(rgb)
    if face is None:
        return out, gains
    before, after = _skin_lab(rgb, face), _skin_lab(out, face)
    if before is None or after is None:
        return out, gains
    in_band = SKIN_A_BAND[0] <= before[0] <= SKIN_A_BAND[1] + 1 and SKIN_B_BAND[0] <= before[1] <= SKIN_B_BAND[1] + 1
    if not in_band:
        return out, gains
    c0 = float(np.hypot(*before))
    for strength in (0.45, 0.2, 0.0):
        if float(np.hypot(*after)) >= 0.85 * c0:
            break
        out, gains = auto_white_balance(rgb, strength=strength)
        after = _skin_lab(out, face) or after
    return out, gains


def roll_off(rgb: np.ndarray, knee: float = 0.80) -> np.ndarray:
    """Soft shoulder on luma above `knee` so bright shirts, walls and skin highlights keep detail instead of clipping.

    Scales all channels by the same ratio, so hue does not shift.
    """
    luma = _luma(rgb)
    over = np.maximum(luma - knee, 0.0)
    span = 1.0 - knee
    mapped = np.where(luma > knee, knee + span * (1.0 - np.exp(-over / span)) * 0.97, luma)
    ratio = mapped / np.maximum(luma, 1e-4)
    return np.clip(rgb * ratio[..., None], 0.0, 1.0)


def _metering_median(rgb: np.ndarray, face: Optional[tuple]) -> float:
    luma = _luma(rgb)
    if face is not None:
        x, y, w, h = face
        h_img, w_img = luma.shape
        x0, y0 = max(0, x + w // 6), max(0, y + h // 6)
        x1, y1 = min(w_img, x + w - w // 6), min(h_img, y + h - h // 6)
        roi = luma[y0:y1, x0:x1]
        if roi.size > 100:
            # faces are meant to sit a bit above scene mid-gray
            return float(np.median(roi)) * 0.82
    return float(np.median(luma))


def auto_exposure(rgb: np.ndarray, face: Optional[tuple], target: float) -> tuple[np.ndarray, float, float]:
    """Move the metering median toward `target` with a gamma on L, then recover shadows/highlights."""
    before = _metering_median(rgb, face)
    before = float(np.clip(before, 0.04, 0.96))
    # gamma such that before ** g == target  (in luma space)
    g = np.log(target) / np.log(before)
    g = float(np.clip(g, 0.80, 1.6))
    if before >= target * 0.88:                # already bright (flash, daylight): do not push, it turns skin chalky and pink
        g = max(g, 1.0)          # lifting too hard bleaches the skin; 0.72 is about +1 stop on a dark face
    out = np.power(np.clip(rgb, 1e-5, 1.0), g)
    if g < 1.0:                                # a gamma lift pales colours: put back the colour it took (skin stays skin)
        lab = _to_lab(out)
        lab[..., 1:] *= 1.0 + 0.25 * (1.0 - g)
        out = _from_lab(lab)

    luma = _luma(out)[..., None]
    # shadow lift: only darkest tones, keeps blacks from crushing
    shadow_w = np.clip(1.0 - luma / 0.35, 0.0, 1.0) ** 2
    out = out + shadow_w * 0.06 * (1.0 - out)
    # highlight shoulder: soft compression above 0.85 so skin/sky do not clip
    hi = np.clip((luma - 0.85) / 0.15, 0.0, 1.0)
    out = out * (1.0 - hi * 0.10) + hi * 0.10 * 0.97
    out = np.clip(out, 0.0, 1.0)
    after = float(np.clip(_metering_median(out, face), 0.0, 1.0))
    return out, before, after


SKIN_A_BAND = (8.0, 19.0)    # healthy skin chroma band in OpenCV float Lab (a*)
SKIN_B_BAND = (11.0, 25.0)   # (b*)


def _skin_lab(rgb: np.ndarray, face: tuple) -> Optional[tuple]:
    """Mean (a*, b*) of skin-like pixels in the lower-centre of the face box (skips hair and eyes)."""
    x, y, w, h = face
    h_img, w_img = rgb.shape[:2]
    x0, x1 = max(0, int(x + 0.22 * w)), min(w_img, int(x + 0.78 * w))
    y0, y1 = max(0, int(y + 0.38 * h)), min(h_img, int(y + 0.92 * h))
    roi = rgb[y0:y1, x0:x1]
    if roi.size < 300:
        return None
    lab = _to_lab(roi).reshape(-1, 3)
    ycc = cv2.cvtColor((roi * 255).astype(np.uint8), cv2.COLOR_RGB2YCrCb).reshape(-1, 3)
    # skin-like in YCrCb (works across skin tones) and in a sane lightness range
    keep = ((lab[:, 0] > 22) & (lab[:, 0] < 92) & (lab[:, 1] > 2) & (lab[:, 2] > 2)
            & (ycc[:, 1] >= 133) & (ycc[:, 1] <= 177) & (ycc[:, 2] >= 77) & (ycc[:, 2] <= 127))
    if keep.sum() < 60:
        return None
    return float(np.median(lab[keep, 1])), float(np.median(lab[keep, 2]))


def skin_anchor(rgb: np.ndarray, face: Optional[tuple], strength: float = 0.75) -> tuple[np.ndarray, Optional[tuple], Optional[tuple]]:
    """Nudge the whole frame so the face lands inside a healthy skin chroma band.

    White balance removes the light's cast; this step puts back warmth the balance may have
    taken from skin. Only pushes when the skin is OUTSIDE the band, and by a clamped amount,
    so naturally deeper or lighter skin is left alone.
    """
    if face is None:
        return rgb, None, None
    before = _skin_lab(rgb, face)
    if before is None:
        return rgb, None, None
    a, b = before
    if a < SKIN_A_BAND[0] - 3.0:
        return rgb, before, before        # not credible skin (hidden face, hair, grey shadow): don't tint the frame for it
    da = (float(np.clip(a, *SKIN_A_BAND)) - a) * strength
    db = (float(np.clip(b, *SKIN_B_BAND)) - b) * strength
    da, db = float(np.clip(da, -3.5, 4.5)), float(np.clip(db, -4.5, 6.0))
    if abs(da) < 0.15 and abs(db) < 0.15:
        return rgb, before, before
    lab = _to_lab(rgb)
    # The shift is meant for skin. Applied flat it tints everything: a white wall or sofa went pink when the face
    # sample was pale. Weight it by how colourful each pixel is: neutrals keep ~20%, skin-level colour gets all of it.
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    t = np.clip((chroma - 8.0) / 6.0, 0.0, 1.0)
    w = 0.2 + 0.8 * (t * t * (3.0 - 2.0 * t))
    lab[..., 1] += da * w
    lab[..., 2] += db * w
    out = _from_lab(lab)
    return out, before, _skin_lab(out, face)


def local_contrast(rgb: np.ndarray, amount: float = 0.35, skin: Optional[np.ndarray] = None) -> np.ndarray:
    """Gentle CLAHE on L, blended in. Adds depth without the crunchy HDR look."""
    lab = _to_lab(rgb)
    l8 = np.clip(lab[..., 0] * 255.0 / 100.0, 0, 255).astype(np.uint8)
    clahe = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(6, 6))
    l_new = clahe.apply(l8).astype(np.float32) * 100.0 / 255.0
    amt = amount if skin is None else amount * (1.0 - 0.75 * skin)      # contrast on skin makes pores pop
    lab[..., 0] = lab[..., 0] * (1 - amt) + l_new * amt
    return _from_lab(lab)


def estimate_noise(rgb: np.ndarray) -> float:
    """Noise sigma (0..1 scale) from the Laplacian MAD on a luma image (Immerkaer-style)."""
    luma = _luma(rgb)
    small = cv2.resize(luma, (min(luma.shape[1], 1024), int(luma.shape[0] * min(1.0, 1024 / luma.shape[1]))),
                       interpolation=cv2.INTER_AREA)
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float32)
    resp = cv2.filter2D(small, -1, k)
    sigma = np.sqrt(np.pi / 2) * np.abs(resp).mean() / 6.0
    return float(sigma)


def denoise(rgb: np.ndarray, sigma: float) -> np.ndarray:
    u8 = np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
    bgr = cv2.cvtColor(u8, cv2.COLOR_RGB2BGR)
    h = float(np.clip(sigma * 255.0 * 1.4, 3.0, 9.0))
    out = cv2.fastNlMeansDenoisingColored(bgr, None, h, h, 5, 9)
    return cv2.cvtColor(out, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0


def apply_preset(rgb: np.ndarray, p: Preset, face: Optional[tuple]) -> np.ndarray:
    lab = _to_lab(rgb)
    l, a, b = lab[..., 0], lab[..., 1], lab[..., 2]

    # temperature / tint, scaled down in bright areas so highlights stay clean
    w = 0.6 + 0.4 * (1.0 - l / 100.0)
    b = b + p.temp_shift * w
    a = a + p.tint_shift * w

    # saturation: chroma multiplier, but never push the skin-ish hue band hard
    chroma_scale = p.saturation
    hue = np.arctan2(b, a)  # radians; skin sits roughly 0.5-1.3 rad in Lab a/b plane
    skin_band = np.exp(-((hue - 0.9) ** 2) / (2 * 0.35 ** 2))
    eff = 1.0 + (chroma_scale - 1.0) * (1.0 - 0.6 * skin_band)
    a, b = a * eff, b * eff

    # contrast: smooth S-curve on L around mid, blended by strength
    ln = l / 100.0
    s = ln + p.contrast * 0.5 * (ln - 0.5) * (1.0 - np.abs(2 * ln - 1.0) * 0.4) * 2.0 * 0.5
    ln = np.clip(s, 0.0, 1.0)
    # fade (lifted blacks)
    ln = p.fade + ln * (1.0 - p.fade)

    lab = np.stack([ln * 100.0, a, b], axis=-1)
    return _from_lab(lab)


def neutralize_shadows(rgb: np.ndarray, mask: Optional[np.ndarray] = None) -> np.ndarray:
    """Dark hair, shirts and shadows keep a neutral colour: lifting darks (gamma, grade) amplifies whatever tint
    the sensor left there, which is how black hair ends up blue. Pull chroma toward neutral below L~32."""
    lab = _to_lab(rgb)
    l = lab[..., 0]
    t = np.clip((34.0 - l) / 20.0, 0.0, 1.0)
    w = t * t * (3 - 2 * t)                       # smoothstep: 0 above L34, 1 below L14
    if mask is not None:
        w = w * (1.0 - np.clip(mask, 0.0, 1.0))   # never touch the face itself
    k = 1.0 - 0.65 * w
    lab[..., 1] *= k
    lab[..., 2] *= k
    return _from_lab(lab)


def remove_blemishes(rgb: np.ndarray, mask: Optional[np.ndarray]) -> np.ndarray:
    """Take out small red spots (pimples) inside the face mask by painting in the surrounding skin tone.

    Only isolated, small, redder-than-surroundings blobs qualify. Moles (dark, not red), freckles in a group,
    lips, brows and large patches are left alone, so the person still looks like themselves."""
    if mask is None or float(mask.max()) < 0.3:
        return rgb
    h, w = rgb.shape[:2]
    face_px = float(np.sqrt((mask > 0.5).sum()))
    if face_px < 120:
        return rgb
    lab = _to_lab(rgb)
    a, l = lab[..., 1], lab[..., 0]
    k = int(face_px * 0.12) | 1
    bg_a = cv2.medianBlur(np.clip(a * 4 + 128, 0, 255).astype(np.uint8), min(k, 255)).astype(np.float32)
    bg_a = (bg_a - 128) / 4.0
    bg_l = cv2.medianBlur(np.clip(l * 2.55, 0, 255).astype(np.uint8), min(k, 255)).astype(np.float32) / 2.55
    red = (a - bg_a) - 0.04 * np.abs(l - bg_l)      # redder than its surroundings, not merely darker
    cand = ((red > 3.2) & (mask > 0.7)).astype(np.uint8)
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, lbl, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
    max_area = (face_px * 0.07) ** 2 * 0.6
    min_area = max(6.0, (face_px * 0.008) ** 2)
    spot = np.zeros((h, w), np.float32)
    kept = 0
    for i in range(1, n):
        x0, y0, bw, bh, area = stats[i]
        if not (min_area <= area <= max_area):
            continue
        if max(bw, bh) > 2.2 * min(bw, bh):         # elongated = a crease or a scratch, not a spot
            continue
        spot[lbl == i] = 1.0
        kept += 1
        if kept >= 12:
            break
    if kept == 0:
        return rgb
    pad = max(2, int(face_px * 0.012))
    spot = cv2.dilate(spot, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad + 1, 2 * pad + 1)))
    soft = cv2.GaussianBlur(spot, (0, 0), max(1.2, pad * 0.7)).clip(0, 1)
    fill = np.clip(cv2.medianBlur(np.clip(rgb * 255, 0, 255).astype(np.uint8), min(k | 1, 255)), 0, 255).astype(np.float32) / 255.0
    # keep the local brightness texture: only the colour comes from the surroundings
    lab_f = _to_lab(fill)
    lab[..., 1] = lab[..., 1] * (1 - soft) + lab_f[..., 1] * soft
    lab[..., 2] = lab[..., 2] * (1 - soft * 0.8) + lab_f[..., 2] * soft * 0.8
    lab[..., 0] = lab[..., 0] * (1 - soft * 0.7) + lab_f[..., 0] * soft * 0.7
    return _from_lab(lab)


def even_neck(rgb: np.ndarray, face: Optional[tuple]) -> np.ndarray:
    """Neck skin sits in shadow and looks dull or dirty next to the face. Lift it part of the way toward the face
    tone and smooth the blotches, inside a soft region under the jaw limited to skin-coloured pixels.
    Works on a crop around the neck and blurs at reduced size, so it stays cheap on a slow server."""
    if face is None:
        return rgb
    h, w = rgb.shape[:2]
    x, y, fw, fh = [float(v) for v in face[:4]]
    if fw < 80:
        return rgb
    cx, top, bot = x + fw / 2, y + fh * 0.84, min(h, y + fh * 1.75)
    if bot - top < 20:
        return rgb
    x0, x1 = int(max(0, cx - fw * 0.42)), int(min(w, cx + fw * 0.42))
    y0, y1 = int(max(0, top)), int(min(h, bot))
    if x1 - x0 < 20 or y1 - y0 < 20:
        return rgb
    crop = rgb[y0:y1, x0:x1]
    ch, cw = crop.shape[:2]
    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    ex = np.clip(1.0 - np.abs(xs - cx) / (fw * 0.42), 0.0, 1.0)
    ey = np.clip((ys - top) / (fh * 0.12), 0.0, 1.0) * np.clip((bot - ys) / (fh * 0.25), 0.0, 1.0)
    u8 = np.clip(crop * 255, 0, 255).astype(np.uint8)
    ycc = cv2.cvtColor(u8, cv2.COLOR_RGB2YCrCb)
    cr, cb = ycc[..., 1], ycc[..., 2]
    skin = ((cr >= 128) & (cr <= 180) & (cb >= 72) & (cb <= 130) & (ycc[..., 0] > 35)).astype(np.float32)
    m = cv2.GaussianBlur(ex * ey * skin, (0, 0), max(2.0, fw * 0.03))
    if float(m.max()) < 0.2:
        return rgb
    ref = _skin_lab(rgb, face)
    fy0, fy1 = max(int(y + fh * 0.45), 0), int(y + fh * 0.8)
    fx0, fx1 = max(int(x + fw * 0.3), 0), int(x + fw * 0.7)
    face_l = float(np.median(_to_lab(rgb[fy0:fy1, fx0:fx1])[..., 0])) if fy1 > fy0 and fx1 > fx0 else None
    lab = _to_lab(crop)
    neck_l = float(np.median(lab[..., 0][m > 0.5])) if (m > 0.5).any() else face_l
    gap = (face_l - 6.0 - neck_l) if face_l is not None and neck_l is not None else 0.0
    sc = 4                                                  # blur at 1/4 size: same look, a fraction of the time
    sw, sh = max(1, cw // sc), max(1, ch // sc)
    r = max(2.0, fw * 0.08 / sc)
    for c in range(3):                                      # even out blotches (big blur blend, edges kept by the mask)
        small = cv2.resize(lab[..., c], (sw, sh), interpolation=cv2.INTER_AREA)
        blur = cv2.resize(cv2.GaussianBlur(small, (0, 0), r), (cw, ch), interpolation=cv2.INTER_LINEAR)
        lab[..., c] = lab[..., c] * (1 - 0.85 * m) + blur * 0.85 * m
    if gap > 0:
        lab[..., 0] += min(gap, 18.0) * 0.9 * m
    if ref is not None:                                     # pull the neck's colour toward the face's, not fully
        lab[..., 1] += (ref[0] - lab[..., 1]) * 0.5 * m
        lab[..., 2] += (ref[1] - lab[..., 2]) * 0.5 * m
    out = rgb.copy()
    out[y0:y1, x0:x1] = _from_lab(lab)
    return out


def crop_to_ratio(rgb: np.ndarray, face: Optional[tuple], ratio: float = TARGET_RATIO) -> tuple[np.ndarray, tuple]:
    """Crop to w/h = ratio. With a face, keep it around the upper third and never cut the head."""
    h, w = rgb.shape[:2]
    cur = w / h
    if abs(cur - ratio) < 0.015:
        return rgb, (0, 0, w, h)

    if cur > ratio:  # too wide -> trim sides
        new_w = int(round(h * ratio))
        cx = (face[0] + face[2] / 2) if face is not None else w / 2
        x0 = int(np.clip(cx - new_w / 2, 0, w - new_w))
        box = (x0, 0, x0 + new_w, h)
    else:            # too tall -> trim top/bottom
        new_h = int(round(w / ratio))
        if face is not None:
            fx, fy, fw, fh = face
            # want face centre at ~30% of the crop height; clamp so head room stays >= 6%
            y0 = int(fy + fh / 2 - 0.30 * new_h)
            y0 = min(y0, int(fy - 0.06 * new_h))
        else:
            y0 = int((h - new_h) * 0.35)  # bias up: heads usually sit higher than centre
        y0 = int(np.clip(y0, 0, h - new_h))
        box = (0, y0, w, y0 + new_h)
    x0, y0, x1, y1 = box
    return rgb[y0:y1, x0:x1], box


def sharpen(rgb: np.ndarray, amount: float = 0.45, skin: Optional[np.ndarray] = None) -> np.ndarray:
    """Unsharp mask on luma only, radius scaled to resolution, with a noise-aware threshold."""
    h, w = rgb.shape[:2]
    radius = max(0.8, min(h, w) / 1400.0 * 1.2)
    lab = _to_lab(rgb)
    l = lab[..., 0]
    blur = cv2.GaussianBlur(l, (0, 0), radius)
    detail = l - blur
    detail = np.where(np.abs(detail) < 0.6, 0.0, detail)  # skip pure noise / skin micro-texture
    amt = amount if skin is None else amount * (1.0 - 0.85 * skin)
    lab[..., 0] = np.clip(l + amt * detail, 0.0, 100.0)
    return _from_lab(lab)


# --------------------------------------------------------------------------- entry point
def retouch(
    data: bytes,
    preset: str = "clean",
    crop: bool = True,
    face_level: int = 1,
) -> tuple[bytes, RetouchReport]:
    """Retouch one photo. Returns (jpeg_bytes, report)."""
    p = PRESETS.get(preset, PRESETS["clean"])
    rgb = load_image(data)
    report = RetouchReport(preset=p.name)

    face = detect_face(rgb)
    report.face_found = face is not None

    from .lens import fix_close_distortion
    if WARP_ON:
        rgb, report.lens_pull = fix_close_distortion(rgb, face)
    from .reshape import refine_face
    if WARP_ON:
        rgb, report.reshape = refine_face(rgb, face_level)

    rgb, gains = guarded_white_balance(rgb, face)
    report.wb_gains = tuple(round(g, 3) for g in gains)

    noise = estimate_noise(rgb)
    report.noise_before = round(noise, 4)

    rgb, levels = auto_levels(rgb)
    report.levels = levels

    rgb, before, after = auto_exposure(rgb, face, p.exposure_target)
    report.median_before, report.median_after = round(before, 3), round(after, 3)

    # denoise after lifting shadows would amplify noise, so decide on the pre-lift estimate
    if noise > 0.012:
        rgb = denoise(rgb, noise)
        report.denoised = True

    rgb, sk_before, sk_after = skin_anchor(rgb, face)
    if sk_before is not None:
        report.skin_ab_before = tuple(round(v, 1) for v in sk_before)
        report.skin_ab_after = tuple(round(v, 1) for v in sk_after) if sk_after else None

    mask = skin_mask(rgb)
    report.skin_smoothed = mask is not None
    rgb = remove_blemishes(rgb, mask)
    rgb = smooth_skin(rgb, mask, strength=SKIN_STRENGTH)
    rgb = local_contrast(rgb, 0.30, mask)
    rgb = apply_preset(rgb, p, face)
    rgb = even_neck(rgb, face)
    rgb = neutralize_shadows(rgb, mask)
    rgb = roll_off(rgb)

    if crop:
        if mask is not None:
            mask = crop_to_ratio(mask[..., None].repeat(3, axis=2), face)[0][..., 0]
        rgb, box = crop_to_ratio(rgb, face)
        report.crop_box = tuple(int(v) for v in box)
    else:
        report.crop_box = (0, 0, rgb.shape[1], rgb.shape[0])

    rgb = sharpen(rgb, 0.45, mask)
    report.size_out = (rgb.shape[1], rgb.shape[0])
    return encode_jpeg(rgb), report
