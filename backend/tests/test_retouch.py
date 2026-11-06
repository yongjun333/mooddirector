import io
import json
import os
import sys

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from skimage import data as skdata

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.main import app  # noqa: E402
from app.retouch import (  # noqa: E402
    SKIN_A_BAND,
    auto_white_balance,
    detect_face,
    encode_jpeg,
    load_image,
    retouch,
    skin_anchor,
)

from authutil import headers  # noqa: E402
client = TestClient(app, headers=headers())


def to_jpeg(arr: np.ndarray, exif_orientation: int | None = None) -> bytes:
    img = Image.fromarray(np.clip(arr * 255 + 0.5, 0, 255).astype(np.uint8))
    buf = io.BytesIO()
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        img.save(buf, format="JPEG", quality=92, exif=exif)
    else:
        img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


@pytest.fixture(scope="module")
def portrait() -> np.ndarray:
    """3:4 portrait crop of a public-domain portrait that ships with scikit-image."""
    base = skdata.astronaut().astype(np.float32) / 255.0
    base = np.asarray(Image.fromarray((base * 255).astype(np.uint8)).resize((900, 900)), dtype=np.float32) / 255.0
    return base[:, 100:775][:, :675]  # 675 x 900 (3:4)


def decode(b: bytes) -> np.ndarray:
    return load_image(b)


def test_output_is_4_5_jpeg(portrait):
    out, rep = retouch(to_jpeg(portrait))
    assert out[:2] == b"\xff\xd8"
    h, w = decode(out).shape[:2]
    assert abs(w / h - 0.8) < 0.01
    assert rep.size_out == (w, h)


def test_dark_photo_is_brightened(portrait):
    dark = np.power(portrait, 2.2)
    out, rep = retouch(to_jpeg(dark))
    assert rep.median_after > rep.median_before + 0.05
    assert decode(out).mean() > dark.mean() + 0.05


def _backdrop_br(a: np.ndarray) -> float:
    """Blue/red ratio of the neutral backdrop patch: scene content changes it far less than a light cast does."""
    m = a[20:160, 200:500].reshape(-1, 3).mean(0)
    return float(m[2] / m[0])


@pytest.mark.parametrize("cast", [[0.78, 0.95, 1.25], [1.22, 0.98, 0.72]])
def test_colour_cast_is_reduced(portrait, cast):
    ref = _backdrop_br(portrait)
    casted = np.clip(portrait * np.array(cast), 0, 1)
    out, _ = retouch(to_jpeg(casted), crop=False)
    err_before = abs(np.log(_backdrop_br(casted) / ref))
    err_after = abs(np.log(_backdrop_br(decode(out)) / ref))
    assert err_after < err_before * 0.6


def test_no_blown_highlights(portrait):
    dark = np.power(portrait, 2.0)
    out, _ = retouch(to_jpeg(dark))
    img = decode(out)
    assert (img.min(axis=-1) > 0.99).mean() < 0.02


def test_good_photo_is_not_wrecked(portrait):
    """A normal photo should come back close to itself in brightness and colour."""
    out, rep = retouch(to_jpeg(portrait), crop=False)
    img = decode(out)
    assert abs(img.mean() - portrait.mean()) < 0.10
    assert np.abs(img.reshape(-1, 3).mean(0) - portrait.reshape(-1, 3).mean(0)).max() < 0.08


def test_face_is_framed_with_headroom(portrait):
    out, rep = retouch(to_jpeg(portrait))
    assert rep.face_found
    img = decode(out)
    face = detect_face(img)
    assert face is not None
    # whole head stays in frame: face box does not touch the top edge
    assert face[1] > img.shape[0] * 0.03


def test_exif_rotation_is_applied(portrait):
    # orientation 6 = rotate 90 CW to display; a stored landscape image must come out portrait-oriented
    landscape = np.rot90(portrait)  # 900 x 675 stored
    out, _ = retouch(to_jpeg(landscape, exif_orientation=6), crop=False)
    h, w = decode(out).shape[:2]
    assert h > w


def test_white_balance_skips_when_no_neutral_pixels():
    saturated = np.zeros((200, 200, 3), np.float32)
    saturated[..., 0] = 0.95
    out, gains = auto_white_balance(saturated)
    assert gains == (1.0, 1.0, 1.0)


def test_skin_anchor_noop_without_face(portrait):
    out, before, after = skin_anchor(portrait, None)
    assert before is None and after is None
    assert np.array_equal(out, portrait)


def test_skin_pulled_into_band(portrait):
    grey = portrait.copy()
    grey = grey * 0.6 + grey.mean(axis=-1, keepdims=True) * 0.4  # desaturate, but still credible skin
    face = detect_face(grey)
    assert face is not None
    _, before, after = skin_anchor(grey, face)
    assert after[0] > before[0]
    assert after[0] <= SKIN_A_BAND[1] + 0.5


def test_jpeg_encoder_roundtrip():
    arr = np.random.default_rng(0).random((32, 48, 3)).astype(np.float32)
    assert Image.open(io.BytesIO(encode_jpeg(arr))).size == (48, 32)


# ------------------------------------------------------------------ API
def test_api_roundtrip(portrait):
    r = client.post("/v1/retouch", files={"file": ("a.jpg", to_jpeg(portrait), "image/jpeg")}, data={"preset": "warm_film"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/jpeg"
    rep = json.loads(r.headers["x-retouch-report"])
    assert rep["preset"] == "warm_film"
    assert Image.open(io.BytesIO(r.content)).size == tuple(rep["size_out"])


def test_api_rejects_unknown_preset(portrait):
    r = client.post("/v1/retouch", files={"file": ("a.jpg", to_jpeg(portrait), "image/jpeg")}, data={"preset": "nope"})
    assert r.status_code == 422


def test_api_rejects_non_image():
    r = client.post("/v1/retouch", files={"file": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 415


def test_api_rejects_corrupt_image():
    r = client.post("/v1/retouch", files={"file": ("a.jpg", b"not really a jpeg", "image/jpeg")})
    assert r.status_code == 422


def test_api_rejects_oversize():
    big = b"\xff\xd8" + b"0" * (15 * 1024 * 1024 + 10)
    r = client.post("/v1/retouch", files={"file": ("a.jpg", big, "image/jpeg")})
    assert r.status_code == 413


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and "clean" in r.json()["presets"]


def test_implausible_skin_sample_does_not_tint_the_frame(portrait):
    grey = portrait * 0.2 + portrait.mean(axis=-1, keepdims=True) * 0.8             # a face we cannot trust as skin
    face = detect_face(grey)
    assert face is not None
    out, before, after = skin_anchor(grey, face)
    assert np.array_equal(out, grey) and before == after


def test_anchor_leaves_neutral_walls_mostly_alone(portrait):
    from app.retouch import _to_lab
    face = detect_face(portrait)
    wall = portrait.copy()
    wall[:20, :20] = 0.8                                                             # a neutral white patch
    out, _, _ = skin_anchor(wall, face)
    shift_wall = np.abs(_to_lab(out[:20, :20]) - _to_lab(wall[:20, :20])).max()
    shift_skin = np.abs(_to_lab(out) - _to_lab(wall)).max()
    assert shift_wall <= 0.25 * max(shift_skin, 1e-6) + 0.5


def test_dark_hair_is_not_tinted_and_neutralize_leaves_bright_alone():
    import numpy as np
    from app.retouch import neutralize_shadows, _to_lab
    img = np.zeros((40, 40, 3), np.float32)
    img[:20] = (0.04, 0.05, 0.11)           # bluish near-black
    img[20:] = (0.80, 0.62, 0.52)           # skin-ish
    out = neutralize_shadows(img)
    a0, a1 = _to_lab(img), _to_lab(out)
    assert abs(a1[:20, :, 2]).mean() < abs(a0[:20, :, 2]).mean() * 0.6
    assert np.allclose(a1[25:], a0[25:], atol=0.5)
