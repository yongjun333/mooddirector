"""Look picker: show her own photo in each preset and let her tap the one that suits her.

Diagnosing warm/cool undertone from casual phone photos is not reliable (on 36 photos of one person the skin hue
swung by sd 7-10 degrees with the lighting alone, about as much as real undertone differences), so the person
judges the result instead. One tap, on her own face, in her own light.
"""
from __future__ import annotations

import io

from PIL import Image

from .retouch import PRESETS, load_image, retouch

LABELS = {"clean": "깔끔하게", "warm_film": "따뜻한 필름", "cool_mute": "차분한 쿨톤", "soft_bright": "화사하게"}
PREVIEW_SIDE = 600          # a phone screen shows 2 columns; 900 px cost 2.3x the time for no visible gain


def _shrink(data: bytes) -> bytes:
    img = Image.open(io.BytesIO(data))
    img.thumbnail((PREVIEW_SIDE, PREVIEW_SIDE))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=92)
    return buf.getvalue()


def render_looks(original: bytes, face_level: int = 1) -> list:
    """[(preset, label, jpeg bytes)] for every preset, from one original photo."""
    small = _shrink(original)
    return [(name, LABELS[name], retouch(small, preset=name, face_level=face_level)[0]) for name in PRESETS]
