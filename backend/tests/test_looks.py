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


def test_card_comes_from_measurements_without_api_key(client, shots, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from app import main
    from app.checkins import run_checkin
    monkeypatch.setattr(main, "run_checkin", lambda *a, **k: run_checkin(*a, **{x: v for x, v in k.items() if x != "feedback_fn"}))
    _, h = login(client)
    assert client.get("/v1/me", headers=h).json()["feedback_enabled"] is False
    r = client.post("/v1/me/checkins", files=[("files", ("a.jpg", shots["sharp"], "image/jpeg"))], headers=h)
    body = r.json()
    assert r.status_code == 201 and body["verdict"] == "ok"
    assert body["feedback"] is not None and body["feedback_status"] == "ok"          # measurement-based card, no key needed


def test_db_storage_roundtrip_and_url_normalizing():
    import pytest
    from app.db import make_session_factory, normalize_url
    from app.storage import DbStorage
    st = DbStorage(make_session_factory("sqlite://"))
    st.put("a/b.jpg", b"123"); st.put("a/b.jpg", b"456")
    assert st.get("a/b.jpg") == b"456"
    st.delete("a/b.jpg"); st.delete("a/b.jpg")
    with pytest.raises(FileNotFoundError):
        st.get("a/b.jpg")
    assert normalize_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"


def test_r2_storage_with_stub_client():
    import pytest
    from app.storage import R2Storage

    class NoKey(Exception):
        response = {"Error": {"Code": "NoSuchKey"}}

    class Stub:
        def __init__(self): self.d = {}
        def put_object(self, Bucket, Key, Body, ContentType): self.d[(Bucket, Key)] = Body
        def get_object(self, Bucket, Key):
            if (Bucket, Key) not in self.d: raise NoKey()
            import io
            return {"Body": io.BytesIO(self.d[(Bucket, Key)])}
        def delete_object(self, Bucket, Key): self.d.pop((Bucket, Key), None)

    st = R2Storage(client=Stub(), bucket="b")
    st.put("k", b"x"); assert st.get("k") == b"x"
    st.delete("k"); st.delete("k")
    with pytest.raises(FileNotFoundError):
        st.get("k")


def test_make_storage_prefers_r2_when_configured(monkeypatch):
    from app import storage
    for v, val in zip(storage.R2_VARS, ("acc", "id", "secret", "bucket")):
        monkeypatch.setenv(v, val)
    monkeypatch.delenv("PHOTO_STORE", raising=False)
    assert isinstance(storage.make_storage(None), storage.R2Storage)
