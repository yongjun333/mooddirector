"""Shrink uploads right away. A 12 MP phone photo decodes to ~36 MB per copy; five of them plus the models
overran the 512 MB free instance and the server was killed mid-request."""
from __future__ import annotations

import io

from PIL import Image, ImageOps

MAX_SIDE = 1600


def normalize(data: bytes) -> bytes:
    """JPEG bytes, EXIF rotation applied, longest side <= MAX_SIDE. Unreadable input is returned unchanged
    so the normal pipeline can report it."""
    try:
        img = Image.open(io.BytesIO(data))
        if max(img.size) <= MAX_SIDE and img.format == "JPEG":
            return data
        img.draft("RGB", (MAX_SIDE, MAX_SIDE))          # JPEG: decode at 1/2, 1/4 size instead of full
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=95)
        return out.getvalue()
    except Exception:
        return data
