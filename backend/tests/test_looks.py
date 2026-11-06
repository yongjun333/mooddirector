from tests.test_checkins import client, login, shots  # noqa: F401


def _checkin(client, shots, h):
    r = client.post("/v1/me/checkins", files=[("files", ("a.jpg", shots["sharp"], "image/jpeg"))], headers=h)
    assert r.status_code == 201
    return r.json()


def test_looks_then_choose_remakes_photo_and_sticks(client, shots):
    _, h = login(client)
    assert client.get("/v1/me", headers=h).json()["look_chosen"] is False
    c = _checkin(client, shots, h)
    looks = client.get(f"/v1/me/checkins/{c['id']}/looks", headers=h).json()["looks"]
    assert {l["preset"] for l in looks} == {"clean", "warm_film", "cool_mute", "soft_bright"}
    before = client.get(c["photo_url"], headers=h).content
    r = client.put("/v1/me/preset", data={"preset": "warm_film", "checkin_id": c["id"]}, headers=h)
    assert r.status_code == 200 and r.json()["look_chosen"] is True
    after = client.get(r.json()["photo_url"], headers=h).content
    assert after[:2] == b"\xff\xd8" and after != before
    me = client.get("/v1/me", headers=h).json()
    assert me["preset"] == "warm_film" and me["look_chosen"] is True


def test_preset_validation_and_isolation(client, shots):
    _, h1 = login(client, "a")
    _, h2 = login(client, "b")
    assert client.put("/v1/me/preset", data={"preset": "nope"}, headers=h1).status_code == 422
    c = _checkin(client, shots, h1)
    assert client.get(f"/v1/me/checkins/{c['id']}/looks", headers=h2).status_code == 404
    assert client.put("/v1/me/preset", data={"preset": "clean", "checkin_id": c["id"]}, headers=h2).status_code == 404
