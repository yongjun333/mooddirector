import pytest
from fastapi.testclient import TestClient

from app import casting, impression, main
from app.db import make_session_factory
from app.matching import Impression


@pytest.fixture
def client(monkeypatch):
    sf = make_session_factory("sqlite://")
    monkeypatch.setattr(main, "SessionLocal", sf)
    from app.ratelimit import RateLimiter
    monkeypatch.setattr(main, "login_limiter", RateLimiter(10_000, 60))
    monkeypatch.setattr(main, "casting_limiter", RateLimiter(10_000, 60))
    c = TestClient(main.app)
    c.sf = sf
    return c


def _adult(client):
    r = client.post("/v1/auth/login", data={"provider": "dev", "token": "c1", "nickname": "준"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.post("/v1/me/age", headers=h, data={"birthdate": "1997-07-18"}).status_code == 200
    return h


def _reading():
    return impression.Reading(
        impression=Impression(temperature="cold", lines="sharp", expression="low", speech="mid", reasons=["표정 변화가 작아요"]),
        first_impression="사람들이 너를 처음 보면 차분하고 단단한 사람이라고 느껴.", keep=["또렷한 눈매"], avoid=["굳은 입꼬리"],
        boost="웃는 컷 하나")


def test_nothing_saved_before_the_meeting(client):
    h = _adult(client)
    me = client.get("/v1/me", headers=h).json()
    assert (me["has_impression"], me["has_interview"], me["has_conceptbook"]) == (False, False, False)
    assert client.get("/v1/me/casting", headers=h).json() == {"impression": None, "interview": None}
    assert client.get("/v1/me/casting/candidates", headers=h).status_code == 409


def test_impression_endpoint_saves_the_words_not_the_photos(client, monkeypatch):
    h = _adult(client)
    monkeypatch.setattr(main.impression, "read_impression", lambda *a, **k: _reading())
    r = client.post("/v1/casting/impression", headers=h, files=[("photos", ("a.jpg", b"x", "image/jpeg"))])
    assert r.status_code == 200
    saved = client.get("/v1/me/casting", headers=h).json()["impression"]
    assert saved["first_impression"].startswith("사람들이 너를 처음 보면")
    assert client.get("/v1/me", headers=h).json()["has_impression"] is True
    with client.sf() as s:
        from app.db import Blob
        assert s.query(Blob).count() == 0


def test_interview_is_validated_and_saved(client):
    h = _adult(client)
    bad = client.put("/v1/me/casting/interview", headers=h, json={"ab": [{"axis": "weight", "picked": 1}]})
    assert bad.status_code == 422
    ok = client.put("/v1/me/casting/interview", headers=h, json={
        "ab": [{"axis": "temperature", "picked": -1}, {"axis": "energy", "picked": 1}],
        "first_impression": "cold", "after_close": "warm", "topics": ["dailylook"]})
    assert ok.status_code == 200 and ok.json()["interview"]["after_close"] == "warm"
    assert client.put("/v1/me/casting/interview", headers=h, json={"growth": "bulk-up"}).status_code == 422
    kept = client.put("/v1/me/casting/interview", headers=h, json={"growth": "posture"})
    assert kept.json()["interview"]["growth"] == "posture"
    assert client.get("/v1/me", headers=h).json()["has_interview"] is True


def test_candidates_come_from_saved_answers_and_are_stable(client, monkeypatch):
    h = _adult(client)
    monkeypatch.setattr(main.impression, "read_impression", lambda *a, **k: _reading())
    client.post("/v1/casting/impression", headers=h, files=[("photos", ("a.jpg", b"x", "image/jpeg"))])
    client.put("/v1/me/casting/interview", headers=h, json={"ab": [{"axis": "temperature", "picked": 1}], "let_manager_decide": False})
    a = client.get("/v1/me/casting/candidates", headers=h)
    b = client.get("/v1/me/casting/candidates", headers=h)
    assert a.status_code == 200 and a.json() == b.json()
    assert len(a.json()["candidates"]) == 3


def test_casting_needs_age_check_and_goes_with_the_account(client, monkeypatch):
    r = client.post("/v1/auth/login", data={"provider": "dev", "token": "c2", "nickname": "나"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.put("/v1/me/casting/interview", headers=h, json={}).status_code == 403
    h = _adult(client)
    client.put("/v1/me/casting/interview", headers=h, json={})
    assert client.delete("/v1/me", headers=h).status_code == 204
    with client.sf() as s:
        from app.db import CastingProfile
        assert s.query(CastingProfile).count() == 0
