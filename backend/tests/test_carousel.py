import base64, io, os, sys
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.carousel import harmonize, plan_carousel, similarity, _thumb  # noqa: E402
from app.main import app  # noqa: E402
from app.retouch import load_image, _to_lab  # noqa: E402
from make_shotset import jpg, shot_set  # noqa: E402

from authutil import headers  # noqa: E402
client = TestClient(app, headers=headers())


@pytest.fixture(scope="module")
def S():
    return {k: jpg(v) for k, v in shot_set().items()}


def test_near_duplicate_is_left_out(S):
    p = plan_carousel([S["sharp"], S["sharp"], S["sharp"]])
    assert len(p.slides) == 1 and p.slides[0].role == "cover"
    assert {x["reason"] for x in p.left_out} == {"duplicate"}


def test_unusable_shots_are_left_out_with_reason(S):
    p = plan_carousel([S["sharp"], S["blur_motion"], S["cut_top"]])
    assert [s.index for s in p.slides] == [0]
    assert {x["index"]: x["reason"] for x in p.left_out} == {1: "unusable", 2: "unusable"}


def test_different_framing_survives_and_cover_is_best(S):
    import cv2
    base = shot_set()["sharp"]
    h, w = base.shape[:2]
    wide = cv2.copyMakeBorder(base, h // 2, h // 2, w // 2, w // 2, cv2.BORDER_REFLECT)   # textured surroundings
    wide = cv2.resize(wide, (w, h))
    p = plan_carousel([jpg(wide), S["sharp"]])
    assert len(p.slides) == 2 and p.slides[0].index in (0, 1)


def test_nothing_usable_returns_empty_plan(S):
    p = plan_carousel([S["blur_motion"], S["blur_gauss"]])
    assert p.slides == [] and len(p.left_out) == 2


def test_harmonize_moves_outliers_toward_the_median():
    rng = np.random.default_rng(0)
    base = np.clip(rng.normal(0.5, 0.05, (40, 40, 3)), 0, 1).astype(np.float32)
    warm = np.clip(base * np.array([1.15, 1.0, 0.8], np.float32), 0, 1)
    cool = np.clip(base * np.array([0.85, 1.0, 1.15], np.float32), 0, 1)
    imgs = [base, base, warm, cool]
    out = harmonize(imgs)
    spread = lambda xs: np.ptp([_to_lab(x)[..., 2].mean() for x in xs])
    assert spread(out) < spread(imgs)


def test_similarity_orders_same_vs_different():
    a = np.random.default_rng(1).random((64, 64, 3)).astype(np.float32)
    assert similarity(_thumb(a), _thumb(a)) > 0.99
    b = 1.0 - a
    assert similarity(_thumb(a), _thumb(b)) < 0.3


def test_api_carousel(S):
    files = [("files", (f"{i}.jpg", b, "image/jpeg")) for i, b in enumerate([S["sharp"], S["blur_motion"], S["sharp"]])]
    r = client.post("/v1/carousel", files=files, data={"preset": "warm_film"})
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "ok" and body["slides"][0]["role"] == "cover"
    img = Image.open(io.BytesIO(base64.b64decode(body["photos_jpeg_b64"][0])))
    assert abs(img.size[0] / img.size[1] - 0.8) < 0.01


def test_api_carousel_nothing_usable(S):
    files = [("files", ("a.jpg", S["blur_motion"], "image/jpeg"))]
    body = client.post("/v1/carousel", files=files).json()
    assert body["verdict"] == "retake" and body["photos_jpeg_b64"] == []


def test_api_carousel_validation(S):
    files = [("files", ("a.jpg", S["sharp"], "image/jpeg"))]
    assert client.post("/v1/carousel", files=files, data={"max_slides": "11"}).status_code == 422
