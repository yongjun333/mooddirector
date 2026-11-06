"""Subtle face refinement: the way a face looks in the mirror, not the way a phone lens renders it.

Two small, bounded warps driven by FaceMesh landmarks:
  * eyes: a gentle magnification around each eye (a phone at arm's length makes them look smaller);
  * jaw: the lower contour is eased slightly toward the centre line, which softens a prominent jaw angle.
Everything is capped, smooth and local, so the result still reads as the same person. Level 0 = off,
1 = natural (default), 2 = a little more. Skips profile views, closed eyes and faces too small to matter.
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from .face import Face, detect_face_info, landmarks

LEVELS = {0: (0.0, 0.0), 1: (0.05, 0.025), 2: (0.08, 0.04)}      # (eye magnification, jaw pull as share of face width)
MIN_FACE_PX = 160                                               # face box height below which nothing visible happens

_R_EYE = [33, 160, 158, 133, 153, 144]
_L_EYE = [362, 385, 387, 263, 373, 380]
# lower face contour, ear to ear (FaceMesh face-oval indices); weights ease the pull toward the chin
_JAW_R = [(234, 0.35), (93, 0.7), (132, 0.9), (58, 1.0), (172, 1.0), (136, 0.75), (150, 0.45), (149, 0.25), (176, 0.1)]
_JAW_L = [(454, 0.35), (323, 0.7), (361, 0.9), (288, 1.0), (397, 1.0), (365, 0.75), (379, 0.45), (378, 0.25), (400, 0.1)]


def _ear(pts: np.ndarray, idx: list) -> float:
    p = pts[idx]
    return float((np.linalg.norm(p[1] - p[5]) + np.linalg.norm(p[2] - p[4])) / (2 * np.linalg.norm(p[0] - p[3]) + 1e-6))


def refine_face(rgb: np.ndarray, level: int = 1, face: Optional[Face] = None) -> tuple:
    """Returns (rgb, info). info is {} when nothing was applied."""
    eye_k, jaw_k = LEVELS.get(level, LEVELS[1])
    if eye_k <= 0 and jaw_k <= 0:
        return rgb, {}
    h, w = rgb.shape[:2]
    face = face or detect_face_info(rgb)
    if face is None or face.box[3] < MIN_FACE_PX:
        return rgb, {}
    pts = landmarks(rgb, face)
    if pts is None:
        return rgb, {}
    # frontal enough? nose tip should sit roughly between the outer cheek points
    lx, rx, nose = pts[234, 0], pts[454, 0], pts[1, 0]
    width = float(rx - lx)
    if width < 20 or not 0.3 < (nose - lx) / width < 0.7:
        return rgb, {}

    fx0, fy0 = int(max(0, pts[:, 0].min() - 0.25 * width)), int(max(0, pts[:, 1].min() - 0.25 * width))
    fx1, fy1 = int(min(w, pts[:, 0].max() + 0.25 * width)), int(min(h, pts[:, 1].max() + 0.25 * width))
    gx, gy = np.meshgrid(np.arange(fx0, fx1, dtype=np.float32), np.arange(fy0, fy1, dtype=np.float32))
    mapx, mapy = gx.copy(), gy.copy()
    info = {}

    # --- eyes: magnify around each eye centre (skip an eye that is closed or squinting)
    if eye_k > 0:
        for idx in (_R_EYE, _L_EYE):
            if _ear(pts, idx) < 0.17:
                continue
            c = pts[idx].mean(axis=0)
            R = 0.95 * float(np.linalg.norm(pts[idx[0]] - pts[idx[3]]))
            dx, dy = gx - c[0], gy - c[1]
            u2 = np.clip((dx * dx + dy * dy) / (R * R), 0.0, 1.0)
            f = 1.0 - eye_k * (1.0 - u2) ** 2                    # sample nearer the centre: the eye grows
            mapx += (f - 1.0) * dx
            mapy += (f - 1.0) * dy
            info["eyes"] = eye_k

    # --- jaw: ease the contour toward the centre line, strongest at the jaw angle
    if jaw_k > 0:
        mid = float(pts[[10, 152]].mean(axis=0)[0])
        sigma = 0.16 * width
        for side in (_JAW_R, _JAW_L):
            for i, wt in side:
                p = pts[i]
                dirx = np.sign(mid - p[0])
                shift = dirx * jaw_k * width * wt                  # where this part of the contour should end up
                g = np.exp(-(((gx - p[0]) ** 2 + (gy - p[1]) ** 2) / (2 * sigma * sigma)))
                mapx -= shift * g * 0.55                           # 0.55: neighbouring Gaussians overlap, avoid double pull
        info["jaw"] = jaw_k

    if not info:
        return rgb, {}
    patch = np.clip(cv2.remap(rgb, mapx, mapy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT), 0.0, 1.0)   # cubic overshoots at hard edges
    out = rgb.copy()
    out[fy0:fy1, fx0:fx1] = patch
    return out, info
