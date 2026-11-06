import numpy as np

from app.reshape import LEVELS, refine_face
from tests.test_checkins import client, login, shots  # noqa: F401


def test_off_and_unknown_faces_change_nothing():
    img = np.random.default_rng(0).random((300, 300, 3)).astype(np.float32)
    out, info = refine_face(img, 0)
    assert info == {} and out is img
    out, info = refine_face(img, 1)                      # noise: no face to work on
    assert info == {} and np.array_equal(out, img)


def test_levels_are_capped_small():
    for eye, jaw in LEVELS.values():
        assert eye <= 0.08 and jaw <= 0.04               # hard ceiling: it must still read as the same person


def test_face_level_setting_roundtrip_and_validation(client, shots):
    _, h = login(client)
    assert client.get("/v1/me", headers=h).json()["face_level"] == 1
    assert client.put("/v1/me/face_level", data={"level": 2}, headers=h).json() == {"face_level": 2}
    assert client.get("/v1/me", headers=h).json()["face_level"] == 2
    assert client.put("/v1/me/face_level", data={"level": 5}, headers=h).status_code == 422
    c = client.post("/v1/me/checkins", files=[("files", ("a.jpg", shots["sharp"], "image/jpeg"))], headers=h)
    assert c.status_code == 201 and c.json()["verdict"] == "ok"                     # the photo path works at level 2
    r = client.post("/v1/carousel", files=[("files", ("a.jpg", shots["sharp"], "image/jpeg"))],
                    data={"face_level": 0}, headers=h)
    assert r.status_code == 200
