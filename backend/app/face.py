"""Face detection and eye-openness for Mood Director.

BlazeFace (MediaPipe short-range + full-range-sparse) finds faces, including profile, small
and partly hidden ones that the old Haar cascade missed. MediaPipe FaceMesh gives 468
landmarks, from which we compute the eye aspect ratio (EAR) to tell open from closed eyes.

Models are the MediaPipe TFLite files (Apache-2.0) shipped in app/assets and run through
ai-edge-litert on CPU. If the runtime or a model file is missing we fall back to the Haar
cascade, so the service degrades instead of failing.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

ASSETS = os.path.join(os.path.dirname(__file__), "assets")

try:  # pragma: no cover - import guard
    from ai_edge_litert.interpreter import Interpreter
except Exception:  # runtime not installed
    Interpreter = None


@dataclass
class Face:
    box: tuple            # (x, y, w, h) in image pixels
    score: float
    kps: np.ndarray       # (6, 2) pixels: right eye, left eye, nose, mouth, right ear, left ear
    source: str = "blazeface"

    @property
    def area(self) -> float:
        return self.box[2] * self.box[3]


# --------------------------------------------------------------------------- anchors
def _scale(min_s: float, max_s: float, idx: int, n: int) -> float:
    return (min_s + max_s) / 2 if n == 1 else min_s + (max_s - min_s) * idx / (n - 1)


def make_anchors(input_size: int, strides: list, min_scale=0.1484375, max_scale=0.75,
                 interpolated: float = 1.0) -> np.ndarray:
    """Re-implementation of MediaPipe's SsdAnchorsCalculator (fixed anchor size): rows of (cx, cy)."""
    n = len(strides)
    out, layer = [], 0
    while layer < n:
        per_cell, last = 0, layer
        while last < n and strides[last] == strides[layer]:
            per_cell += 1                       # aspect ratio 1.0
            if interpolated > 0:
                per_cell += 1
            last += 1
        stride = strides[layer]
        fm = math.ceil(input_size / stride)
        for y in range(fm):
            for x in range(fm):
                for _ in range(per_cell):
                    out.append(((x + 0.5) / fm, (y + 0.5) / fm))
        layer = last
    return np.asarray(out, dtype=np.float32)


_MODELS = {
    "short": dict(file="face_detection_short_range.tflite", size=128, strides=[8, 16, 16, 16],
                  interpolated=1.0, thresh=0.55),
    "full": dict(file="face_detection_full_range_sparse.tflite", size=192, strides=[4],
                 interpolated=0.0, thresh=0.60),
}
_CACHE: dict = {}


def _interp(file: str):
    if file not in _CACHE:
        path = os.path.join(ASSETS, file)
        if Interpreter is None or not os.path.exists(path):
            _CACHE[file] = None
        else:
            it = Interpreter(model_path=path, num_threads=2)
            it.allocate_tensors()
            _CACHE[file] = it
    return _CACHE[file]


def _letterbox(rgb: np.ndarray, size: int) -> tuple[np.ndarray, float, float, float]:
    h, w = rgb.shape[:2]
    s = size / max(h, w)
    nh, nw = max(1, round(h * s)), max(1, round(w * s))
    img = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    canvas = np.zeros((size, size, 3), np.float32)
    px, py = (size - nw) // 2, (size - nh) // 2
    canvas[py:py + nh, px:px + nw] = img
    return canvas, s, px, py


def _nms(dets: list, iou_thr: float = 0.3) -> list:
    dets = sorted(dets, key=lambda d: -d.score)
    keep = []
    for d in dets:
        x0, y0, w0, h0 = d.box
        ok = True
        for k in keep:
            x1, y1, w1, h1 = k.box
            iw = max(0.0, min(x0 + w0, x1 + w1) - max(x0, x1))
            ih = max(0.0, min(y0 + h0, y1 + h1) - max(y0, y1))
            inter = iw * ih
            if inter / (w0 * h0 + w1 * h1 - inter + 1e-6) > iou_thr:
                ok = False
                break
        if ok:
            keep.append(d)
    return keep


def _run_blazeface(rgb: np.ndarray, name: str) -> list:
    cfg = _MODELS[name]
    it = _interp(cfg["file"])
    if it is None:
        return []
    size = cfg["size"]
    canvas, s, px, py = _letterbox(rgb, size)
    inp = (canvas * 2.0 - 1.0)[None].astype(np.float32)
    it.set_tensor(it.get_input_details()[0]["index"], inp)
    it.invoke()
    outs = {tuple(d["shape"]): it.get_tensor(d["index"]) for d in it.get_output_details()}
    raw = next(v for k, v in outs.items() if k[-1] == 16)[0]
    logit = next(v for k, v in outs.items() if k[-1] == 1)[0, :, 0]
    key = (size, tuple(cfg["strides"]))
    if key not in _CACHE:
        _CACHE[key] = make_anchors(size, cfg["strides"], interpolated=cfg["interpolated"])
    anchors = _CACHE[key]

    score = 1.0 / (1.0 + np.exp(-np.clip(logit, -50, 50)))
    idx = np.where(score >= cfg["thresh"])[0]
    dets = []
    for i in idx:
        r, a = raw[i], anchors[i]
        cx, cy = r[0] / size + a[0], r[1] / size + a[1]
        w, h = r[2] / size, r[3] / size
        kps = np.array([[r[4 + 2 * k] / size + a[0], r[5 + 2 * k] / size + a[1]] for k in range(6)], np.float32)
        # normalised letterbox space -> image pixels
        def to_img(nx, ny):
            return (nx * size - px) / s, (ny * size - py) / s
        x0, y0 = to_img(cx - w / 2, cy - h / 2)
        x1, y1 = to_img(cx + w / 2, cy + h / 2)
        kp_img = np.array([to_img(k[0], k[1]) for k in kps], np.float32)
        dets.append(Face((int(x0), int(y0), int(x1 - x0), int(y1 - y0)), float(score[i]), kp_img))
    return dets


# --------------------------------------------------------------------------- public API
def detect_faces(rgb: np.ndarray) -> list:
    """All faces in an RGB float [0,1] image, best first."""
    dets = _run_blazeface(rgb, "short") + _run_blazeface(rgb, "full")
    h, w = rgb.shape[:2]
    clean = []
    for d in _nms(dets):
        x, y, bw, bh = d.box
        if bw < 12 or bh < 12:
            continue
        clean.append(d)
    return clean


_HAAR = None


def _haar_fallback(rgb: np.ndarray) -> Optional[Face]:
    global _HAAR
    if _HAAR is None:
        _HAAR = cv2.CascadeClassifier(os.path.join(ASSETS, "haarcascade_frontalface_alt2.xml"))
    h, w = rgb.shape[:2]
    sc = 640 / max(h, w)
    small = cv2.resize(rgb, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA) if sc < 1 else rgb
    gray = cv2.equalizeHist(cv2.cvtColor((small * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY))
    ms = max(24, int(min(gray.shape) * 0.05))
    f = _HAAR.detectMultiScale(gray, 1.1, 5, minSize=(ms, ms))
    if len(f) == 0:
        return None
    x, y, fw, fh = max(f, key=lambda r: r[2] * r[3])
    inv = 1.0 / min(sc, 1.0)
    return Face((int(x * inv), int(y * inv), int(fw * inv), int(fh * inv)), 0.5, np.zeros((6, 2), np.float32), "haar")


def detect_face_info(rgb: np.ndarray) -> Optional[Face]:
    """The main subject's face: largest confident detection (BlazeFace), else the Haar fallback."""
    faces = detect_faces(rgb)
    if faces:
        return max(faces, key=lambda f: f.area * f.score)
    if _interp(_MODELS["short"]["file"]) is None:
        return _haar_fallback(rgb)
    return None


# --------------------------------------------------------------------------- eyes
_RIGHT_EYE = [33, 160, 158, 133, 153, 144]
_LEFT_EYE = [362, 385, 387, 263, 373, 380]


def landmarks(rgb: np.ndarray, face: Face) -> Optional[np.ndarray]:
    """468 FaceMesh landmarks in image pixels for a detected face, or None."""
    it = _interp("face_landmark.tflite")
    if it is None or face.source != "blazeface":
        return None
    S = 192
    x, y, w, h = face.box
    cx, cy = x + w / 2, y + h / 2
    side = 1.5 * max(w, h)
    dx, dy = face.kps[1] - face.kps[0]          # right eye -> left eye
    theta = math.atan2(dy, dx)
    k = side / S
    a, b = math.cos(theta) * k, math.sin(theta) * k
    A = np.array([[a, -b], [b, a]], np.float32)
    t = np.array([cx, cy], np.float32) - A @ np.array([S / 2, S / 2], np.float32)
    M = np.hstack([A, t[:, None]])
    crop = cv2.warpAffine(rgb, M, (S, S), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    it.set_tensor(it.get_input_details()[0]["index"], crop[None].astype(np.float32))
    it.invoke()
    outs = {tuple(d["shape"]): it.get_tensor(d["index"]) for d in it.get_output_details()}
    lm = next(v for k_, v in outs.items() if k_[-1] == 1404).reshape(468, 3)
    flag = float(next(v for k_, v in outs.items() if k_[-1] == 1).reshape(-1)[0])
    if 1.0 / (1.0 + math.exp(-flag)) < 0.5:
        return None
    pts = (A @ lm[:, :2].T).T + t               # crop pixels -> image pixels
    return pts.astype(np.float32)


def _ear(pts: np.ndarray, idx: list) -> float:
    p = pts[idx]
    v = np.linalg.norm(p[1] - p[5]) + np.linalg.norm(p[2] - p[4])
    hz = np.linalg.norm(p[0] - p[3])
    return float(v / (2 * hz + 1e-6))


def eye_openness(rgb: np.ndarray, face: Face) -> Optional[tuple]:
    """(ear_right, ear_left) or None when the face is too small / not frontal enough to judge."""
    if face.box[2] < 48:
        return None
    pts = landmarks(rgb, face)
    if pts is None:
        return None
    return _ear(pts, _RIGHT_EYE), _ear(pts, _LEFT_EYE)
