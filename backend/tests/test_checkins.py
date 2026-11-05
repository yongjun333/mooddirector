import os, sys
from datetime import date, datetime
from types import SimpleNamespace as NS
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app.main as main  # noqa: E402
from app.checkins import KST, run_checkin, streak  # noqa: E402
from app.db import Checkin, Photo, User, make_session_factory  # noqa: E402
from app.storage import LocalStorage  # noqa: E402
from make_shotset import jpg, shot_set  # noqa: E402

FB = NS(as_dict=lambda: {"headline": "h", "good": ["a", "b"], "fix": "f", "next_shot": "n"})


@pytest.fixture
def env(tmp_path):
    S = make_session_factory("sqlite://")
    store = LocalStorage(str(tmp_path))
    with S() as s:
        u = User(nickname="수아", preset="warm_film")
        s.add(u); s.commit()
        yield s, store, u


@pytest.fixture(scope="module")
def shots():
    S = shot_set()
    return {k: jpg(v) for k, v in S.items()}


def at(y, m, d, h=12):
    return datetime(y, m, d, h, tzinfo=KST)


def test_ok_checkin_stores_everything(env, shots):
    s, store, u = env
    ck = run_checkin(s, store, u, [shots["blur_motion"], shots["sharp"]], "첫 인증", now=at(2026, 11, 5),
                     feedback_fn=lambda photo, goal: FB)
    assert ck.verdict == "ok" and ck.best_index == 1 and ck.local_date == date(2026, 11, 5)
    kinds = sorted((p.kind, p.idx) for p in ck.photos)
    assert kinds == [("final", 0), ("original", 0), ("original", 1)]
    final = next(p for p in ck.photos if p.kind == "final")
    assert store.get(final.storage_key)[:2] == b"\xff\xd8" and len(final.sha256) == 64
    assert ck.feedback.status == "ok" and ck.feedback.content["fix"] == "f"


def test_retake_has_no_final_or_feedback(env, shots):
    s, store, u = env
    called = []
    ck = run_checkin(s, store, u, [shots["blur_motion"]], feedback_fn=lambda *a: called.append(1))
    assert ck.verdict == "retake" and ck.retake_reason == "blur"
    assert ck.feedback is None and not called and all(p.kind == "original" for p in ck.photos)


def test_feedback_failure_never_blocks_the_photo(env, shots):
    s, store, u = env
    def boom(*a): raise RuntimeError("api down")
    ck = run_checkin(s, store, u, [shots["sharp"]], feedback_fn=boom)
    assert ck.verdict == "ok" and ck.feedback.status == "failed"
    assert any(p.kind == "final" for p in ck.photos)


def test_streak_counts_consecutive_ok_days_only(env, shots):
    s, store, u = env
    for d in (2, 3, 4, 6):                      # gap on the 5th
        run_checkin(s, store, u, [shots["sharp"]], now=at(2026, 11, d), feedback_fn=lambda *a: FB)
    run_checkin(s, store, u, [shots["blur_motion"]], now=at(2026, 11, 5))   # retake does not count
    assert streak(s, u.id, date(2026, 11, 6)) == {"current": 1, "done_today": True, "total_days": 4}
    assert streak(s, u.id, date(2026, 11, 7))["current"] == 1      # yesterday still alive
    assert streak(s, u.id, date(2026, 11, 8))["current"] == 0      # missed a full day
    assert streak(s, u.id, date(2026, 11, 4))["current"] == 3


def test_midnight_boundary_uses_seoul_day(env, shots):
    s, store, u = env
    from datetime import timezone
    utc_evening = datetime(2026, 11, 5, 16, 30, tzinfo=timezone.utc)      # 01:30 KST on the 6th
    ck = run_checkin(s, store, u, [shots["sharp"]], now=utc_evening, feedback_fn=lambda *a: FB)
    assert ck.local_date == date(2026, 11, 6)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "SessionLocal", make_session_factory("sqlite://"))
    monkeypatch.setattr(main, "storage", LocalStorage(str(tmp_path)))
    from app.ratelimit import RateLimiter
    for name in ("login_limiter", "checkin_limiter", "paid_limiter"):     # fresh budgets per test
        monkeypatch.setattr(main, name, RateLimiter(10_000, 60))
    import app.checkins as c
    orig = c.run_checkin
    monkeypatch.setattr(main, "run_checkin", lambda *a, **k: orig(*a, **{**k, "feedback_fn": lambda *x: FB}))
    return TestClient(main.app)


def login(client, sub="u1", nickname="수아"):
    r = client.post("/v1/auth/login", data={"provider": "dev", "token": sub, "nickname": nickname})
    assert r.status_code == 200, r.text
    return r.json(), {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_login_creates_then_finds_the_same_user(client):
    a, _ = login(client)
    b, _ = login(client)
    assert a["created"] is True and b["created"] is False and a["user"]["id"] == b["user"]["id"]
    assert login(client, "u2")[0]["user"]["id"] != a["user"]["id"]


def test_login_rejects_bad_provider_and_disabled_dev(client, monkeypatch):
    assert client.post("/v1/auth/login", data={"provider": "nope", "token": "x"}).status_code == 422
    assert client.post("/v1/auth/login", data={"provider": "apple", "token": "x"}).status_code == 401
    monkeypatch.setenv("AUTH_DEV", "0")
    assert client.post("/v1/auth/login", data={"provider": "dev", "token": "x"}).status_code == 401


def test_routes_need_a_valid_token(client, shots):
    files = [("files", ("a.jpg", shots["sharp"], "image/jpeg"))]
    for call in (lambda h: client.get("/v1/me", headers=h), lambda h: client.get("/v1/me/checkins", headers=h),
                 lambda h: client.post("/v1/me/checkins", files=files, headers=h),
                 lambda h: client.post("/v1/pick", files=files, headers=h),
                 lambda h: client.post("/v1/feedback", files={"file": ("a.jpg", shots["sharp"], "image/jpeg")}, headers=h),
                 lambda h: client.delete("/v1/me", headers=h)):
        assert call({}).status_code == 401
        assert call({"Authorization": "Bearer garbage"}).status_code == 401


def test_expired_token_is_rejected(client):
    from app.auth import create_token
    old = create_token("x", now=1_000_000)
    assert client.get("/v1/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401


def test_token_for_a_deleted_account_is_rejected(client):
    from app.auth import create_token
    assert client.get("/v1/me", headers={"Authorization": f"Bearer {create_token('ghost')}"}).status_code == 401


def test_api_flow(client, shots):
    _, h = login(client)
    files = [("files", ("a.jpg", shots["sharp"], "image/jpeg"))]
    r = client.post("/v1/me/checkins", files=files, data={"goal": "출근룩"}, headers=h)
    assert r.status_code == 201
    body = r.json()
    assert body["verdict"] == "ok" and body["feedback"]["fix"] == "f" and body["streak"]["current"] == 1
    img = client.get(body["photo_url"], headers=h)
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"
    lst = client.get("/v1/me/checkins", headers=h).json()
    assert len(lst["checkins"]) == 1 and lst["streak"]["done_today"] is True
    assert client.get("/v1/me", headers=h).json()["streak"]["current"] == 1


def test_users_cannot_see_each_others_photos_or_history(client, shots):
    _, ha = login(client, "a")
    _, hb = login(client, "b")
    files = [("files", ("a.jpg", shots["sharp"], "image/jpeg"))]
    url = client.post("/v1/me/checkins", files=files, headers=ha).json()["photo_url"]
    assert client.get(url, headers=ha).status_code == 200
    assert client.get(url, headers=hb).status_code == 404            # looks like a missing photo
    assert client.get("/v1/me/checkins", headers=hb).json()["checkins"] == []


def test_validation(client, shots):
    _, h = login(client)
    files = [("files", ("a.jpg", shots["sharp"], "image/jpeg"))]
    assert client.post("/v1/me/checkins", files=files, data={"shot_type": "x"}, headers=h).status_code == 422
    assert client.post("/v1/me/checkins", files=[("files", ("a.txt", b"x", "text/plain"))], headers=h).status_code == 415
    assert client.get("/v1/photos/nope", headers=h).status_code == 404


def test_delete_account_removes_rows_and_files(client, shots, tmp_path):
    _, h = login(client)
    files = [("files", ("a.jpg", shots["sharp"], "image/jpeg"))]
    client.post("/v1/me/checkins", files=files, headers=h)
    assert any(f for _, _, fs in os.walk(tmp_path) for f in fs)
    assert client.delete("/v1/me", headers=h).status_code == 204
    assert not any(f for _, _, fs in os.walk(tmp_path) for f in fs)
    assert client.get("/v1/me", headers=h).status_code == 401


def test_purge_originals_after_retention_keeps_final(env, shots):
    from datetime import timedelta, timezone
    from app.retention import purge_originals
    s, store, u = env
    ck = run_checkin(s, store, u, [shots["sharp"]], feedback_fn=lambda *a: FB)
    keys = {p.kind: p.storage_key for p in ck.photos}
    now = ck.created_at.replace(tzinfo=timezone.utc) if ck.created_at.tzinfo is None else ck.created_at
    assert purge_originals(s, store, now + timedelta(days=29)) == 0
    assert purge_originals(s, store, now + timedelta(days=31)) == 1
    assert store.get(keys["final"])[:2] == b"\xff\xd8"
    with pytest.raises(FileNotFoundError):
        store.get(keys["original"])
    s.refresh(ck)      # the session keeps loaded collections after commit
    assert [p.kind for p in ck.photos] == ["final"]


def test_rate_limiter_window():
    from fastapi import HTTPException
    from app.ratelimit import RateLimiter
    t = [0.0]
    rl = RateLimiter(2, 10, clock=lambda: t[0])
    rl.check("a"); rl.check("a"); rl.check("b")
    with pytest.raises(HTTPException) as e:
        rl.check("a")
    assert e.value.status_code == 429 and e.value.headers["Retry-After"] == "11"
    t[0] = 10.5
    rl.check("a")                                   # window moved on


def test_login_and_checkin_are_limited(client, shots, monkeypatch):
    from app.ratelimit import RateLimiter
    monkeypatch.setattr(main, "login_limiter", RateLimiter(2, 60))
    monkeypatch.setattr(main, "checkin_limiter", RateLimiter(1, 60))
    for _ in range(2):
        login(client, "x")
    assert client.post("/v1/auth/login", data={"provider": "dev", "token": "x"}).status_code == 429
    monkeypatch.setattr(main, "login_limiter", RateLimiter(99, 60))
    _, h = login(client, "y")
    files = [("files", ("a.jpg", shots["sharp"], "image/jpeg"))]
    assert client.post("/v1/me/checkins", files=files, headers=h).status_code == 201
    assert client.post("/v1/me/checkins", files=files, headers=h).status_code == 429
