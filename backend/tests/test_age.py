from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import age, main
from app.db import User, make_session_factory


def test_full_age_counts_the_birthday():
    today = date(2026, 11, 14)
    assert age.full_age(date(2007, 11, 14), today) == 19
    assert age.full_age(date(2007, 11, 15), today) == 18
    assert age.full_age(date(2008, 2, 29), date(2027, 2, 28)) == 18


def test_check_rejects_under_19_and_nonsense():
    today = date(2026, 11, 14)
    assert age.check(date(2007, 11, 14), today) == 19
    with pytest.raises(age.TooYoung):
        age.check(date(2007, 11, 15), today)
    with pytest.raises(ValueError):
        age.check(date(2030, 1, 1), today)
    with pytest.raises(ValueError):
        age.check(date(1800, 1, 1), today)


@pytest.fixture
def client(monkeypatch):
    sf = make_session_factory("sqlite://")
    monkeypatch.setattr(main, "SessionLocal", sf)
    from app.ratelimit import RateLimiter
    monkeypatch.setattr(main, "login_limiter", RateLimiter(10_000, 60))
    c = TestClient(main.app)
    c.sf = sf
    return c


def _login(client):
    r = client.post("/v1/auth/login", data={"provider": "dev", "token": "a1", "nickname": "준"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_casting_and_conceptbook_need_the_age_check(client):
    h = _login(client)
    assert client.get("/v1/me", headers=h).json()["age_verified"] is False
    r = client.post("/v1/me/conceptbook", headers=h, json={"mood": "calm"})
    assert r.status_code == 403 and r.json()["detail"]["age_check"] == "required"
    assert client.post("/v1/casting/impression", headers=h,
                       files=[("photos", ("a.jpg", b"x", "image/jpeg"))]).status_code == 403


def test_under_19_is_refused_and_nothing_is_stored(client):
    h = _login(client)
    r = client.post("/v1/me/age", headers=h, data={"birthdate": "2010-01-01"})
    assert r.status_code == 403 and r.json()["detail"] == {"too_young": True, "min_age": 19}
    with client.sf() as s:
        u = s.query(User).one()
        assert u.age_verified_at is None and u.age_method is None


def test_adult_passes_and_birthdate_is_not_kept(client):
    h = _login(client)
    r = client.post("/v1/me/age", headers=h, data={"birthdate": "1997-07-18"})
    assert r.status_code == 200 and r.json()["method"] == "self"
    assert client.get("/v1/me", headers=h).json()["age_verified"] is True
    with client.sf() as s:
        u = s.query(User).one()
        assert u.age_method == "self" and not any("1997" in str(v) for v in vars(u).values())
    assert client.post("/v1/me/conceptbook", headers=h, json={"mood": "calm"}).status_code == 201
