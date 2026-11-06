import numpy as np
from sqlalchemy import create_engine, text

from app import tone
from app.db import Checkin, make_session_factory
from tests.test_checkins import client, login, shots  # noqa: F401


def test_needs_enough_photos():
    assert tone.recommend([60.0] * 7) is None
    assert tone.recommend([]) is None


def test_clear_stable_warm_and_cool():
    warm = tone.recommend([60.0 + d for d in (-1, 0, 1, 0.5, -0.5, 1, -1, 0)])
    cool = tone.recommend([44.0 + d for d in (-1, 0, 1, 0.5, -0.5, 1, -1, 0)])
    assert warm["preset"] == "warm_film" and cool["preset"] == "cool_mute"


def test_silent_when_unclear_or_noisy():
    assert tone.recommend([52.5] * 10) is None                                   # near the middle
    rng = np.random.default_rng(0)
    assert tone.recommend(list(rng.uniform(35, 70, 10))) is None                 # light swings too much to trust


def test_none_hues_are_ignored():
    assert tone.recommend([None] * 20) is None


def test_checkin_stores_hue_and_looks_endpoint_recommends(client, shots):
    from app import main
    _, h = login(client)
    c = client.post("/v1/me/checkins", files=[("files", ("a.jpg", shots["sharp"], "image/jpeg"))], headers=h).json()
    with main.SessionLocal() as s:
        ck = s.get(Checkin, c["id"])
        assert ck.skin_hue is None or -180 <= ck.skin_hue <= 180
        for i in range(9):                         # pretend she has been checking in with a steady warm hue
            s.add(Checkin(user_id=ck.user_id, local_date=ck.local_date, verdict="ok", skin_hue=60.0 + (i % 3) * 0.4))
        s.commit()
    r = client.get(f"/v1/me/checkins/{c['id']}/looks", headers=h).json()
    assert r["recommended"] == "warm_film"


def test_old_database_gets_new_columns(tmp_path):
    url = f"sqlite:///{tmp_path}/old.db"
    eng = create_engine(url)
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE users (id VARCHAR(32) PRIMARY KEY, nickname VARCHAR(40), preset VARCHAR(20), "
                          "provider VARCHAR(20), provider_sub VARCHAR(100), created_at DATETIME)"))
        conn.execute(text("CREATE TABLE checkins (id VARCHAR(32) PRIMARY KEY, user_id VARCHAR(32), local_date DATE, "
                          "goal VARCHAR(300), verdict VARCHAR(10), retake_reason VARCHAR(20), best_index INTEGER, "
                          "selection JSON, created_at DATETIME)"))
    make_session_factory(url)
    cols = {c[1] for c in create_engine(url).connect().exec_driver_sql("PRAGMA table_info(checkins)")}
    assert "skin_hue" in cols
