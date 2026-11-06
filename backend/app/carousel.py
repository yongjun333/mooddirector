"""Carousel builder: many photos in, an ordered, consistently graded set out.

Not top-N by score. A feed carousel needs a strong cover, shots that differ from each other
(distance, framing, scene), a rhythm when swiping, and one look across all slides. The user
decides nothing: we pick, order and grade, and say in one line why a photo was left out.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from .retouch import PRESETS, _from_lab, _to_lab, encode_jpeg, load_image, retouch
from .selection import OK_SCORE, ShotScore, score_shot

MAX_SLIDES = 10
NEAR_DUP = 0.82          # similarity above this = same pose burst, keep only the better one
DIVERSITY = 0.45         # how hard similarity is penalised when choosing the next slide
MIN_REL_SCORE = 0.70     # a slide must score at least this share of the cover
HARMONY = {"ab": 0.6, "L": 0.5}   # how far each slide moves toward the set median look
MAX_SHIFT = {"ab": 8.0, "L": 10.0}

LEFT_OUT = {
    "unusable": "흔들리거나 얼굴이 잘려서 뺐어요",
    "duplicate": "비슷한 컷이 있어서 뺐어요",
    "weaker": "다른 컷이 더 좋아서 뺐어요",
    "overflow": "한 번에 올릴 수 있는 장수를 넘어서 뺐어요",
}


@dataclass
class Slide:
    index: int
    role: str                # cover | slide
    score: float
    face_ratio: Optional[float]


@dataclass
class CarouselPlan:
    slides: list
    left_out: list = field(default_factory=list)     # [{"index", "reason", "message"}]
    scores: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "slides": [s.__dict__ | {"score": round(s.score, 3),
                                     "face_ratio": None if s.face_ratio is None else round(s.face_ratio, 3)}
                       for s in self.slides],
            "left_out": self.left_out,
            "scores": [s.as_dict() for s in self.scores],
        }


def _thumb(rgb: np.ndarray) -> np.ndarray:
    t = cv2.resize(rgb, (16, 16), interpolation=cv2.INTER_AREA)
    lab = _to_lab(t)
    return lab / np.array([100.0, 128.0, 128.0], np.float32)


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    """0..1; near 1 for two takes of the same pose in the same place, low for a different scene or framing."""
    d = float(np.abs(a - b).mean())
    return float(np.clip(1.0 - d / 0.18, 0.0, 1.0))


def plan_carousel(shots: list, shot_type: str = "any", max_slides: int = MAX_SLIDES) -> CarouselPlan:
    if not shots:
        raise ValueError("no shots")
    scores = [score_shot(d, i, shot_type) for i, d in enumerate(shots)]
    thumbs = [_thumb(load_image(d)) for d in shots]
    left, usable = [], []
    for s in scores:
        if s.hard_fail or "eyes" in s.problems or s.total < OK_SCORE:
            left.append((s.index, "unusable"))
        else:
            usable.append(s)
    if not usable:        # nothing clears the bar: hand back the least bad so the caller can ask for a retake
        best = max(scores, key=lambda s: s.total)
        return CarouselPlan([], [{"index": s.index, "reason": "unusable", "message": LEFT_OUT["unusable"]}
                                 for s in scores], scores)

    # cover: strongest frame, with a small bonus for a readable face (the thumbnail in the grid)
    def cover_value(s: ShotScore) -> float:
        return s.total + (0.06 if s.face_found and (s.face_ratio or 0) >= 0.10 else 0.0)

    cover = max(usable, key=cover_value)
    chosen = [cover]
    pool = [s for s in usable if s.index != cover.index]
    limit = min(max_slides, len(usable))
    while pool and len(chosen) < limit:
        def gain(s: ShotScore) -> float:
            sim = max(similarity(thumbs[s.index], thumbs[c.index]) for c in chosen)
            return s.total - DIVERSITY * sim
        nxt = max(pool, key=gain)
        pool.remove(nxt)
        sim = max(similarity(thumbs[nxt.index], thumbs[c.index]) for c in chosen)
        if sim >= NEAR_DUP:
            left.append((nxt.index, "duplicate"))
        elif nxt.total < MIN_REL_SCORE * cover.total:
            left.append((nxt.index, "weaker"))
        else:
            chosen.append(nxt)
    for s in pool:
        left.append((s.index, "overflow" if len(chosen) >= limit else "weaker"))

    # order: cover first, then keep swiping interesting by alternating framing (close / far)
    order, rest = [chosen[0]], chosen[1:]
    while rest:
        prev = order[-1].face_ratio or 0.12
        nxt = max(rest, key=lambda s: abs(np.log((s.face_ratio or 0.12) / prev)) + 0.5 * s.total)
        rest.remove(nxt)
        order.append(nxt)

    slides = [Slide(s.index, "cover" if k == 0 else "slide", s.total, s.face_ratio) for k, s in enumerate(order)]
    left_out = [{"index": i, "reason": r, "message": LEFT_OUT[r]} for i, r in sorted(left)]
    return CarouselPlan(slides, left_out, scores)


def _f32(im):
    return im.astype(np.float32) / 255.0 if im.dtype == np.uint8 else im


def harmonize(images: list) -> list:
    """Pull every slide a part of the way toward the set's median brightness and colour, so the grid looks like one shoot."""
    if len(images) < 2:
        return [_f32(i) for i in images]
    # Lab one slide at a time: holding every slide's Lab copy at once cost ~100 MB per slide.
    stats = np.array([(lab[..., 0].mean(), lab[..., 1].mean(), lab[..., 2].mean())
                      for lab in (_to_lab(im) for im in images)])
    target = np.median(stats, axis=0)
    out = []
    for im, st in zip(images, stats):
        d = target - st
        dL = float(np.clip(d[0] * HARMONY["L"], -MAX_SHIFT["L"], MAX_SHIFT["L"]))
        da = float(np.clip(d[1] * HARMONY["ab"], -MAX_SHIFT["ab"], MAX_SHIFT["ab"]))
        db = float(np.clip(d[2] * HARMONY["ab"], -MAX_SHIFT["ab"], MAX_SHIFT["ab"]))
        lab = _to_lab(_f32(im))
        lab[..., 0] = np.clip(lab[..., 0] + dL, 0, 100)
        lab[..., 1] += da
        lab[..., 2] += db
        out.append(_from_lab(lab))
    return out


def build_carousel(shots: list, preset: str = "clean", shot_type: str = "any",
                   max_slides: int = MAX_SLIDES, face_level: int = 1) -> tuple:
    """Returns (plan, [jpeg bytes in slide order])."""
    from .ingest import normalize
    shots = [normalize(d) for d in shots]
    plan = plan_carousel(shots, shot_type, max_slides)
    if not plan.slides:
        return plan, []
    decoded = []
    for s in plan.slides:
        jpg, _ = retouch(shots[s.index], preset=preset, face_level=face_level)
        decoded.append(np.clip(load_image(jpg) * 255.0 + 0.5, 0, 255).astype(np.uint8))   # uint8 until graded: 4x less RAM
    graded = harmonize(decoded)
    return plan, [encode_jpeg(g) for g in graded]
