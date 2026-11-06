"""Close-range lens distortion fix.

A phone held at arm's length magnifies whatever is closest to it: the middle of the face (nose, cheeks) looks bigger
and the face wider than it does in person. This pulls the face centre back in with a smooth, bounded radial warp
that fades to nothing at the edge of the face region, so background lines stay straight.

It is an approximation of that perspective effect, not a depth-aware correction, and at these sizes it also reads as
a slightly narrower face. Hence the hard cap and no effect at all on shots where the face is not close.
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

CLOSE_FROM = 0.22        # face box height / image height below which the lens barely matters: no change
CLOSE_FULL = 0.57        # ... and at which the full (capped) correction applies
MAX_PULL = 0.05          # centre of the face ends up ~5% smaller at most
REACH = 1.1              # warp radius in face-box sizes


def strength(face_ratio: float) -> float:
    t = float(np.clip((face_ratio - CLOSE_FROM) / (CLOSE_FULL - CLOSE_FROM), 0.0, 1.0))
    return MAX_PULL * t


def fix_close_distortion(rgb: np.ndarray, face: Optional[tuple]) -> tuple:
    """Returns (rgb, applied_strength). rgb is float32 RGB; face is the (x, y, w, h) box."""
    if face is None:
        return rgb, 0.0
    h, w = rgb.shape[:2]
    x, y, fw, fh = face
    k = strength(fh / h)
    if k <= 0.002:
        return rgb, 0.0
    cx, cy = x + fw / 2.0, y + fh * 0.55
    R = REACH * max(fw, fh)
    x0, x1 = int(max(0, cx - R)), int(min(w, cx + R + 1))
    y0, y1 = int(max(0, cy - R)), int(min(h, cy + R + 1))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return rgb, 0.0
    gx, gy = np.meshgrid(np.arange(x0, x1, dtype=np.float32), np.arange(y0, y1, dtype=np.float32))
    dx, dy = gx - cx, gy - cy
    u2 = np.clip((dx * dx + dy * dy) / (R * R), 0.0, 1.0)
    scale = 1.0 + k * (1.0 - u2) ** 2             # sample from farther out: the centre shrinks, the rim is untouched
    patch = np.clip(cv2.remap(rgb, cx + dx * scale, cy + dy * scale, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT), 0.0, 1.0)
    out = rgb.copy()
    out[y0:y1, x0:x1] = patch
    return out, float(k)
