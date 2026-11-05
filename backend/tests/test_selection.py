import base64
import io
import os
import sys

import pytest
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.main import app  # noqa: E402
from app.selection import pick_best, score_shot  # noqa: E402
from make_shotset import jpg, shot_set  # noqa: E402

from authutil import headers  # noqa: E402
client = TestClient(app, headers=headers())


@pytest.fixture(scope="module")
def shots():
    return {k: jpg(v) for k, v in shot_set().items()}


def test_sharp_shot_beats_blurry_ones(shots):
    r = pick_best([shots["blur_gauss"], shots["sharp"], shots["blur_motion"]])
    assert r.best_index == 1
    assert r.verdict == "ok"


def test_one_directional_shake_is_caught(shots):
    s = score_shot(shots["blur_motion"], 0)
    assert s.hard_fail == "blur"


def test_all_blurry_asks_for_retake(shots):
    r = pick_best([shots["blur_gauss"], shots["blur_motion"]])
    assert r.verdict == "retake" and r.retake_reason == "blur"
    assert "흔들" in r.message


@pytest.fixture
def fake_ear(monkeypatch):
    """Closed eyes cannot be faked convincingly with image edits (FaceMesh still sees an open eye),
    so drive the decision with controlled EAR values: first call closed, later calls open."""
    import app.selection as sel
    def make(values):
        it = iter(values)
        monkeypatch.setattr(sel, "eye_openness", lambda *_: next(it))
    return make


def test_closed_eyes_lose_to_open_eyes(shots, fake_ear):
    fake_ear([(0.05, 0.06), (0.32, 0.31)])
    r = pick_best([shots["sharp"], shots["sharp"]])
    assert r.best_index == 1 and r.verdict == "ok"


def test_all_closed_eyes_asks_for_retake(shots, fake_ear):
    fake_ear([(0.05, 0.06)])
    r = pick_best([shots["sharp"]])
    assert r.verdict == "retake" and r.retake_reason == "eyes"


def test_one_hidden_eye_is_not_closed_eyes(shots, fake_ear):
    fake_ear([(0.05, 0.30)])       # profile: one eye hidden, other open
    assert pick_best([shots["sharp"]]).verdict == "ok"


def test_screenshot_is_rejected():
    import io, numpy as np
    from PIL import Image
    a = np.full((900, 600, 3), 245, np.uint8); a[100:140, 50:550] = 30
    b = io.BytesIO(); Image.fromarray(a).save(b, "PNG")
    r = pick_best([b.getvalue()])
    assert r.verdict == "retake" and r.retake_reason == "not_photo"


def test_head_cut_off_is_a_hard_fail(shots):
    s = score_shot(shots["cut_top"], 0)
    assert s.hard_fail == "cut"
    r = pick_best([shots["cut_top"]])
    assert r.verdict == "retake" and r.retake_reason == "cut"


def test_dark_shot_is_not_mistaken_for_blur_and_ranks_below_a_bright_one(shots):
    dark = score_shot(shots["dark"], 0)
    assert dark.hard_fail is None          # retouch can rescue a dark frame
    r = pick_best([shots["dark"], shots["sharp"]])
    assert r.best_index == 1


def test_single_good_shot_is_ok(shots):
    r = pick_best([shots["sharp"]])
    assert r.verdict == "ok" and r.retake_reason is None


def test_scores_are_serialisable(shots):
    d = pick_best([shots["sharp"], shots["blur_gauss"]]).as_dict()
    assert len(d["scores"]) == 2 and d["scores"][0]["index"] == 0


def test_empty_input_raises():
    with pytest.raises(ValueError):
        pick_best([])


# ------------------------------------------------------------------ API
def _files(*blobs):
    return [("files", (f"{i}.jpg", b, "image/jpeg")) for i, b in enumerate(blobs)]


def test_api_picks_best_and_returns_retouched_photo(shots):
    r = client.post("/v1/pick", files=_files(shots["blur_gauss"], shots["sharp"], shots["blur_motion"]),
                    data={"preset": "warm_film"})
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "ok" and body["best_index"] == 1
    img = Image.open(io.BytesIO(base64.b64decode(body["photo_jpeg_b64"])))
    assert abs(img.size[0] / img.size[1] - 0.8) < 0.01
    assert body["retouch"]["preset"] == "warm_film"


def test_api_retake_returns_reason_and_no_photo(shots):
    r = client.post("/v1/pick", files=_files(shots["blur_gauss"], shots["blur_motion"]))
    body = r.json()
    assert r.status_code == 200
    assert body["verdict"] == "retake" and body["photo_jpeg_b64"] is None
    assert body["retake_reason"] == "blur" and body["message"]


def test_api_rejects_too_many_shots(shots):
    r = client.post("/v1/pick", files=_files(*([shots["sharp"]] * 9)))
    assert r.status_code == 422


def test_api_rejects_bad_type_and_bad_shot_type(shots):
    r = client.post("/v1/pick", files=[("files", ("a.txt", b"hi", "text/plain"))])
    assert r.status_code == 415
    r = client.post("/v1/pick", files=_files(shots["sharp"]), data={"shot_type": "nope"})
    assert r.status_code == 422


def test_api_rejects_corrupt_image():
    r = client.post("/v1/pick", files=_files(b"definitely not a jpeg"))
    assert r.status_code == 422


def test_blink_is_found_relative_to_the_other_frames(shots, fake_ear):
    fake_ear([(0.33, 0.34), (0.20, 0.20), (0.32, 0.33)])      # real numbers from a 4-photo test
    r = pick_best([shots["sharp"]] * 3)
    assert r.scores[1].problems.count("eyes") == 1 and r.best_index != 1
