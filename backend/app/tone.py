"""Look recommendation from the skin colour of her own photos.

Deliberately modest. Casual phone photos swing the measured skin hue by about 7 degrees (sd) with the light alone,
so one photo says almost nothing. We only speak after several check-ins, use the median, and stay silent unless the
estimate is both stable and clearly off the middle. The result is a badge in the look picker, never an automatic
change. Cut-offs come from one person's photos and are NOT validated across skin tones.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .retouch import _skin_lab, detect_face, guarded_white_balance

MIN_PHOTOS = 8
MAX_SE = 2.0                 # degrees; standard error of the median hue
NEUTRAL = 52.0               # centre of the one-person sample
BAND = 4.0                   # |hue - NEUTRAL| must exceed this to call warm/cool


def skin_hue(rgb: np.ndarray) -> Optional[float]:
    """Hue angle (deg) of the face's skin in Lab (a*, b*) after a skin-guarded white balance; None without a face."""
    face = detect_face(rgb)
    if face is None:
        return None
    balanced, _ = guarded_white_balance(rgb, face)
    ab = _skin_lab(balanced, face)
    if ab is None:
        return None
    return math.degrees(math.atan2(ab[1], ab[0]))


def recommend(hues: list) -> Optional[dict]:
    """{'preset', 'undertone', 'n', 'se'} or None when there is not enough, or not clear enough, evidence."""
    h = np.array([x for x in hues if x is not None], dtype=float)
    if len(h) < MIN_PHOTOS:
        return None
    med = float(np.median(h))
    se = 1.4826 * float(np.median(np.abs(h - med))) / math.sqrt(len(h))
    if se > MAX_SE or abs(med - NEUTRAL) <= BAND:
        return None
    warm = med > NEUTRAL
    return {"preset": "warm_film" if warm else "cool_mute", "undertone": "warm" if warm else "cool",
            "n": int(len(h)), "se": round(se, 2), "hue": round(med, 1)}
