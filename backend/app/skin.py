"""Skin smoothing that keeps the person looking like themselves.

Frequency separation inside a face mask: the low band (tone, colour) is evened out with an edge-preserving
guided filter, the high band (pores, stubble dots, tiny blemishes) is turned down but not removed, so the
skin stays skin instead of turning to plastic. Eyes, brows, lips and hair are excluded, so those stay crisp.
The same mask later damps the local-contrast and sharpening steps, which are what make pores pop.
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from .face import detect_face_info, landmarks

OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148,
        176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
EYE_R = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]
EYE_L = [362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398]
BROW_R = [70, 63, 105, 66, 107, 55, 65, 52, 53, 46]
BROW_L = [336, 296, 334, 293, 300, 276, 283, 282, 295, 285]
LIPS = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185]

SMALL_W = 800


def _poly(mask: np.ndarray, pts: np.ndarray, idx: list, value: float) -> None:
    cv2.fillPoly(mask, [np.round(pts[idx]).astype(np.int32)], value)


def skin_mask(rgb: np.ndarray) -> Optional[np.ndarray]:
    """Soft float mask (0..1, same size as rgb) of smoothable facial skin, or None when no usable face."""
    h, w = rgb.shape[:2]
    s = min(1.0, SMALL_W / w)
    small = cv2.resize(rgb, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else rgb
    face = detect_face_info(small)
    if face is None or face.box[2] < 40:
        return None
    pts = landmarks(small, face)
    if pts is None:
        return None
    sh, sw = small.shape[:2]
    m = np.zeros((sh, sw), np.float32)
    _poly(m, pts, OVAL, 1.0)
    fw = face.box[2]
    pad = max(3, int(fw * 0.035))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad + 1, 2 * pad + 1))
    holes = np.zeros_like(m)
    for idx in (EYE_R, EYE_L, BROW_R, BROW_L, LIPS):
        _poly(holes, pts, idx, 1.0)
    holes = cv2.dilate(holes, k)
    m = np.clip(m - holes, 0, 1)
    # keep skin-coloured pixels only (drops hair falling over the forehead, glasses frames, shadows under the chin)
    ycc = cv2.cvtColor(np.clip(small * 255, 0, 255).astype(np.uint8), cv2.COLOR_RGB2YCrCb)
    cr, cb = ycc[..., 1], ycc[..., 2]
    colour = ((cr >= 128) & (cr <= 180) & (cb >= 72) & (cb <= 130) & (ycc[..., 0] > 40)).astype(np.float32)
    m = m * colour
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    m = cv2.GaussianBlur(m, (0, 0), max(1.5, fw * 0.03))
    return cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR).clip(0, 1) if s < 1 else m


def _guided(guide: np.ndarray, src: np.ndarray, r: int, eps: float) -> np.ndarray:
    box = lambda x: cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REFLECT)
    mg, ms = box(guide), box(src)
    cov = box(guide * src) - mg * ms
    var = box(guide * guide) - mg * mg
    a = cov / (var + eps)
    b = ms - a * mg
    return box(a) * guide + box(b)


def smooth_skin(rgb: np.ndarray, mask: Optional[np.ndarray], strength: float = 0.7,
                keep_texture: float = 0.35) -> np.ndarray:
    """Even out tone and soften pores/stubble inside the mask. strength 0..1; keep_texture is the share of fine detail kept."""
    if mask is None or strength <= 0 or float(mask.max()) < 0.2:
        return rgb
    lab = cv2.cvtColor(rgb.astype(np.float32), cv2.COLOR_RGB2LAB)
    face_px = float(np.sqrt((mask > 0.5).sum()))                  # ~ face size in pixels
    r = int(np.clip(face_px * 0.022, 3, 22))
    out = lab.copy()
    # the guide is pre-blurred so fine grain (pores, stubble) cannot steer the filter, only real edges do
    L = cv2.GaussianBlur(lab[..., 0] / 100.0, (0, 0), max(1.0, r * 0.4))
    for c, eps in ((0, 0.0016), (1, 0.0030), (2, 0.0030)):
        ch = lab[..., c]
        scale = 100.0 if c == 0 else 128.0
        src = cv2.GaussianBlur(ch / scale, (0, 0), max(0.8, r * 0.3))
        low = _guided(L, src, r, eps) * scale
        high = ch - low
        out[..., c] = low + high * keep_texture
    m = (mask * strength)[..., None]
    mixed = lab * (1 - m) + out * m
    return np.clip(cv2.cvtColor(mixed.astype(np.float32), cv2.COLOR_LAB2RGB), 0.0, 1.0)
