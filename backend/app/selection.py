"""Best-shot selection for Mood Director.

The user sends 3-5 frames of the same pose. We score each one with plain image
measurements (no LLM), rank them, and decide: post the best one, or ask for ONE more
frame with ONE concrete fix. Numbers here are internal; the user only sees the verdict
and a one-line reason.

Calibrated on 21 real phone photos (originals vs. the same photos blurred on purpose);
see README "known limits" before trusting the thresholds on other cameras.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

import cv2
import numpy as np

from .face import Face, detect_face_info, eye_openness, landmarks
from .retouch import _luma, load_image

NORM_WIDTH = 800
BLUR_FLOOR = 70.0        # p99 block sharpness; sharp real photos >= 80, see README on scene dependence
SHARP_LO, SHARP_HI = 60.0, 200.0   # maps sharpness to a 0..1 score
SCREENSHOT_FLAT = 0.45   # share of perfectly flat pixels; photos <= 0.26, app screenshot 0.59
FACE_BLUR_FLOOR = 65.0   # eye-region edge strength (p95 gradient at 256px); sharp real faces >= 102, clearly blurred <= 54
EAR_CLOSED = 0.13        # most-open eye below this = eyes closed
EAR_SQUINT = 0.19
BLINK_RATIO = 0.80       # EAR below this share of the set's most open frame = blink
OK_SCORE = 0.55          # best shot below this -> ask for a retake

# BlazeFace box height / image height that still reads well, per shot type
FACE_RATIO = {
    "full": (0.03, 0.20),
    "half": (0.10, 0.40),
    "face": (0.28, 0.90),
    "any": (0.02, 0.95),
}
CLOSE_UP = 0.35          # above this the shot is an intentional close-up: no head-cut check

WEIGHTS = {"sharp": 0.45, "eyes": 0.20, "framing": 0.20, "exposure": 0.15}


@dataclass
class ShotScore:
    index: int
    total: float = 0.0
    sharp_var: float = 0.0
    sharp: float = 0.0
    eyes: Optional[float] = None
    ear: Optional[float] = None
    face_sharp: Optional[float] = None
    framing: Optional[float] = None
    exposure: float = 0.5
    face_found: bool = False
    face_ratio: Optional[float] = None
    hard_fail: Optional[str] = None     # "blur" | "cut" | "not_photo" | "no_face" | None
    problems: list = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        for k in ("total", "sharp", "eyes", "ear", "face_sharp", "framing", "exposure", "face_ratio"):
            if d[k] is not None:
                d[k] = round(d[k], 3)
        d["sharp_var"] = round(d["sharp_var"], 1)
        return d


@dataclass
class PickResult:
    scores: list
    best_index: int
    verdict: str            # "ok" | "retake"
    message: str            # one line for the user
    retake_reason: Optional[str] = None

    def as_dict(self) -> dict:
        return {
            "best_index": self.best_index,
            "verdict": self.verdict,
            "message": self.message,
            "retake_reason": self.retake_reason,
            "scores": [s.as_dict() for s in self.scores],
        }


# --------------------------------------------------------------------------- measurements
def _norm(rgb: np.ndarray) -> np.ndarray:
    h, w = rgb.shape[:2]
    s = NORM_WIDTH / w
    if s >= 1.0:
        return rgb
    return cv2.resize(rgb, (NORM_WIDTH, int(h * s)), interpolation=cv2.INTER_AREA)


def block_sharpness(gray: np.ndarray, block: int = 40, pct: float = 99.0) -> float:
    """Sharpness of the best-focused parts of the frame.

    Gradient energy is measured per 40px block, along x and along y separately. We take the
    99th percentile over blocks (so a plain wall or smooth skin does not drag the score down,
    only 'nothing in the frame is sharp' does) and then the WEAKER axis, which catches
    one-directional camera shake.
    """
    g = gray.astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) ** 2
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) ** 2
    H, W = g.shape
    bh, bw = H // block, W // block
    if bh < 2 or bw < 2:
        return float(np.sqrt(min(gx.mean(), gy.mean())))
    ex = gx[:bh * block, :bw * block].reshape(bh, block, bw, block).mean(axis=(1, 3))
    ey = gy[:bh * block, :bw * block].reshape(bh, block, bw, block).mean(axis=(1, 3))
    return float(np.sqrt(min(np.percentile(ex, pct), np.percentile(ey, pct))))


def eye_region_sharpness(rgb_full: np.ndarray, small: np.ndarray, face: Face, gain: float = 1.0) -> Optional[float]:
    """Edge strength around the eyes/brows, measured at full resolution and a fixed crop width.

    Focus matters most on the face, and this region has lashes, brows and lid lines to measure.
    Returns None when the face is too small or FaceMesh cannot place it.
    """
    if face.box[2] < 48:
        return None
    pts = landmarks(small, face)
    if pts is None:
        return None
    s = rgb_full.shape[1] / small.shape[1]
    e = pts[[33, 133, 362, 263, 159, 386, 145, 374, 70, 300, 105, 334]]
    x0, y0 = e.min(0)
    x1, y1 = e.max(0)
    pad = 0.25 * (x1 - x0)
    x0, x1, y0, y1 = x0 - pad, x1 + pad, y0 - 0.6 * pad, y1 + 0.6 * pad
    H, W = rgb_full.shape[:2]
    x0, x1 = int(max(0, x0 * s)), int(min(W, x1 * s))
    y0, y1 = int(max(0, y0 * s)), int(min(H, y1 * s))
    crop = rgb_full[y0:y1, x0:x1]
    if crop.shape[1] < 24 or crop.shape[0] < 8:
        return None
    crop = cv2.resize(crop, (256, max(8, int(crop.shape[0] * 256 / crop.shape[1]))), interpolation=cv2.INTER_AREA)
    g = np.clip(_luma(crop) * 255 * gain, 0, 255).astype(np.float32)
    mag = np.sqrt(cv2.Sobel(g, cv2.CV_32F, 1, 0) ** 2 + cv2.Sobel(g, cv2.CV_32F, 0, 1) ** 2)
    return float(np.percentile(mag, 95))


def flat_fraction(rgb_small: np.ndarray) -> float:
    """Share of pixels whose neighbours are identical. High = UI screenshot / graphic, not a camera photo."""
    g = (rgb_small * 255).astype(np.int16).mean(axis=-1)
    dx = np.abs(np.diff(g, axis=1))[:-1, :]
    dy = np.abs(np.diff(g, axis=0))[:, :-1]
    return float(((dx < 0.5) & (dy < 0.5)).mean())


# --------------------------------------------------------------------------- scoring
def score_shot(data: bytes, index: int, shot_type: str = "any") -> ShotScore:
    sc = ShotScore(index=index)
    rgb = load_image(data)                 # EXIF-aware, dark bars stripped
    small = _norm(rgb)
    h, w = small.shape[:2]
    luma = _luma(small)

    # not a camera photo (app screenshot, graphic)
    if flat_fraction(small) > SCREENSHOT_FLAT:
        sc.hard_fail = "not_photo"
        sc.problems.append("not_photo")

    info: Optional[Face] = detect_face_info(small)
    sc.face_found = info is not None

    # exposure: meter on the face when we have one, else the whole frame
    ref = float(np.median(luma))
    if info is not None:
        x, y, fw, fh = info.box
        x0, y0 = max(0, x + fw // 6), max(0, y + fh // 6)
        x1, y1 = min(w, x + fw - fw // 6), min(h, y + fh - fh // 6)
        if (x1 - x0) > 8 and (y1 - y0) > 8:
            ref = float(np.median(luma[y0:y1, x0:x1]))
    sc.exposure = float(np.clip(1.0 - abs(ref - 0.52) / 0.40, 0.0, 1.0))
    if ref < 0.14:
        sc.problems.append("dark")
    if float((small.min(axis=-1) > 0.985).mean()) > 0.08:
        sc.exposure *= 0.6
        sc.problems.append("blown")

    # sharpness: brightness-normalised (a dark frame has weak gradients just by being dark and
    # the retouch step will brighten it anyway), then the block metric above
    gain = float(np.clip(0.45 / max(float(np.median(luma)), 0.02), 1.0, 5.0))
    gray_n = np.clip(luma * 255.0 * gain, 0, 255)
    sc.sharp_var = block_sharpness(gray_n)
    sc.sharp = float(np.clip((np.log(max(sc.sharp_var, 1.0)) - np.log(SHARP_LO)) /
                             (np.log(SHARP_HI) - np.log(SHARP_LO)), 0.0, 1.0))
    if sc.sharp_var < BLUR_FLOOR:
        sc.hard_fail = sc.hard_fail or "blur"
        sc.problems.append("blur")

    if info is None:
        sc.problems.append("no_face")
        if shot_type in ("face", "half"):
            sc.hard_fail = sc.hard_fail or "no_face"
    else:
        x, y, fw, fh = info.box
        sc.face_ratio = fh / h

        # eyes: EAR from FaceMesh landmarks; the MORE open eye decides, so a profile view with one
        # eye hidden is not mistaken for closed eyes. Too small / not frontal -> no opinion.
        fs = eye_region_sharpness(rgb, small, info, min(gain, 1.6))
        if fs is not None:
            sc.face_sharp = fs
            if fs < FACE_BLUR_FLOOR:
                sc.hard_fail = sc.hard_fail or "blur"
                if "blur" not in sc.problems:
                    sc.problems.append("blur")
        ear = eye_openness(small, info)
        if ear is not None:
            best = max(ear)
            sc.ear = best
            if best < EAR_CLOSED:
                sc.eyes = 0.15
                sc.problems.append("eyes")
            elif best < EAR_SQUINT:
                sc.eyes = 0.6
            else:
                sc.eyes = 1.0

        # framing
        lo, hi = FACE_RATIO.get(shot_type, FACE_RATIO["any"])
        sc.framing = 1.0
        if sc.face_ratio < lo:
            sc.framing -= min(0.5, (lo - sc.face_ratio) / lo)
            sc.problems.append("too_far")
        elif sc.face_ratio > hi:
            sc.framing -= min(0.5, (sc.face_ratio - hi) / hi)
            sc.problems.append("too_close")
        if sc.face_ratio <= CLOSE_UP:
            # normal framing: the face box must not be clipped by the frame
            clipped_side = x < -0.10 * fw or x + fw > w + 0.10 * fw
            head_top = y - 0.12 * fh      # BlazeFace box starts around the brow, the head reaches higher
            if head_top < 0 or clipped_side:
                sc.framing = min(sc.framing, 0.2)
                sc.hard_fail = sc.hard_fail or "cut"
                sc.problems.append("cut")
            elif head_top < 0.02 * h:
                sc.framing -= 0.2
                sc.problems.append("headroom")
        sc.framing = max(sc.framing, 0.0)

    # weighted total over the components that exist (no face -> no penalty, just no opinion)
    parts = {"sharp": sc.sharp, "exposure": sc.exposure}
    if sc.eyes is not None:
        parts["eyes"] = sc.eyes
    if sc.framing is not None:
        parts["framing"] = sc.framing
    wsum = sum(WEIGHTS[k] for k in parts)
    sc.total = sum(WEIGHTS[k] * v for k, v in parts.items()) / wsum
    sc.total *= 0.8 + 0.2 * sc.exposure      # a badly exposed frame cannot win on sharpness alone
    if sc.hard_fail:
        sc.total *= 0.5
    return sc


# --------------------------------------------------------------------------- messages
RETAKE_MESSAGE = {
    "not_photo": "카메라로 찍은 사진이 아니라 화면 캡처 같아요. 직접 찍은 사진으로 보내주세요.",
    "blur": "사진이 흔들렸어요. 팔을 몸에 붙이고 숨 참고 한 장만 더 찍어볼까요?",
    "cut": "얼굴이 프레임 가장자리에 걸렸어요. 한 걸음 뒤로 가서 한 장만 더요.",
    "eyes": "눈을 감은 컷이 많아요. 셔터 누르기 직전에 한 번 깜빡이고 다시 한 장요.",
    "dark": "너무 어두워요. 창문 쪽을 보고 서서 한 장만 더 찍어볼까요?",
    "too_far": "조금 멀어요. 두 걸음만 가까이 와서 한 장 더요.",
    "too_close": "너무 가까워요. 한 걸음 뒤로 가서 한 장 더요.",
    "no_face": "얼굴이 잘 안 보여요. 얼굴이 가려지지 않게 한 장만 더요.",
}
# which problem to name first when several apply
PRIORITY = ["not_photo", "blur", "cut", "no_face", "dark", "eyes", "too_far", "too_close"]


def _top_problem(problems: list) -> Optional[str]:
    for p in PRIORITY:
        if p in problems:
            return p
    return None


def pick_best(shots: list[bytes], shot_type: str = "any") -> PickResult:
    if not shots:
        raise ValueError("no shots")
    scores = [score_shot(d, i, shot_type) for i, d in enumerate(shots)]

    # relative sharpness among frames of the same scene: the sharpest one gets a small bonus,
    # so ties are broken toward the crisper frame instead of noise.
    top_var = max(s.sharp_var for s in scores) or 1.0
    for s in scores:
        s.total += 0.05 * (s.sharp_var / top_var)

    # blinks: absolute EAR cannot separate closed eyes from small or glasses-covered open eyes
    # (closed 0.19-0.20 vs open 0.20-0.54 on real photos), but within one set of the same person
    # a closed-eye frame sits far below its siblings (0.20 vs 0.33).
    ears = [s.ear for s in scores if s.ear is not None]
    if len(ears) >= 2:
        ref = max(ears)
        for s in scores:
            if s.ear is not None and s.ear < BLINK_RATIO * ref and "eyes" not in s.problems:
                s.eyes = 0.15
                s.problems.append("eyes")
                s.total *= 0.6

    best = max(scores, key=lambda s: s.total)
    # eyes: when even the best frame has closed eyes, every frame is worse, so ask for a retake
    blocking = best.hard_fail is not None or best.total < OK_SCORE or "eyes" in best.problems
    if blocking:
        reason = _top_problem(best.problems) or "blur"
        return PickResult(scores, best.index, "retake", RETAKE_MESSAGE[reason], reason)
    return PickResult(scores, best.index, "ok", "이 컷으로 올려도 돼요. 보정까지 끝냈어요.")
