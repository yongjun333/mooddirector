import os
import re
import sys
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app.main as main  # noqa: E402
from app import conceptbook  # noqa: E402
from app.concepts import BEAUTIES, GENRES, MOODS, library  # noqa: E402
from app.db import ConceptBook, User, make_session_factory  # noqa: E402
from app.matching import Impression, Interview, MatchInput, ABChoice, match, score_moods  # noqa: E402
from app.retouch import PRESETS  # noqa: E402
from app.retention import delete_account  # noqa: E402

HEX = re.compile(r"^#[0-9A-F]{6}$")


def _lum(hex_):
    def ch(c):
        c = int(c, 16) / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(hex_[i:i + 2]) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# ---- library ------------------------------------------------------------------------------------------------------

def test_library_is_consistent():
    assert len(MOODS) == 8
    for m in MOODS.values():
        assert m.look in PRESETS
        assert m.default_genre in GENRES and m.default_beauty in BEAUTIES
        assert all(-1 <= v <= 1 for v in m.position)
        assert 2 <= len(m.swatches) <= 3
        assert len(m.video.effects) <= 3
        for sw in m.swatches:
            assert all(HEX.match(c) for c in (sw.accent, sw.dark, sw.light))
            assert contrast(sw.dark, "#FFFFFF") >= 4.5, f"{m.id}/{sw.name}: white text on the button is unreadable"
    assert library()["moods"][0]["id"] == "calm"


def test_moods_do_not_sit_on_top_of_each_other():
    ms = list(MOODS.values())
    for i, a in enumerate(ms):
        for b in ms[i + 1:]:
            d = ((a.position[0] - b.position[0]) ** 2 + (a.position[1] - b.position[1]) ** 2) ** 0.5
            assert d >= 0.35, f"{a.id} and {b.id} are too close to tell apart"


# ---- matching -----------------------------------------------------------------------------------------------------

def imp(t="cold", e="low", s="low"):
    return Impression(temperature=t, lines="sharp", expression=e, speech=s, reasons=["눈매가 길고 표정 변화가 적음"])


def ab(temp=None, energy=None, n=3):
    out = []
    if temp is not None:
        out += [ABChoice(axis="temperature", picked=temp)] * n
    if energy is not None:
        out += [ABChoice(axis="energy", picked=energy)] * n
    return out


def test_same_answers_give_same_candidates():
    inp = MatchInput(impression=imp(), interview=Interview(ab=ab(1, 1)))
    assert match(inp) == match(inp)


def test_three_distinct_candidates_with_reasons():
    out = match(MatchInput(impression=imp("cold", "low", "low"), interview=Interview(ab=ab(1, 1))))
    cands = out["candidates"]
    assert len(cands) == 3
    assert len({c["mood"] for c in cands}) == 3
    assert [c["kind"] for c in cands] == ["recommended", "fits", "wants"]
    assert all(c["reason"] for c in cands)
    fits = next(c for c in cands if c["kind"] == "fits")
    wants = next(c for c in cands if c["kind"] == "wants")
    assert MOODS[fits["mood"]].position[0] < 0          # comes across cold
    assert MOODS[wants["mood"]].position[0] > 0         # wants warm


def test_want_outweighs_fit_for_rookies():
    out = match(MatchInput(impression=imp("cold", "low", "low"), interview=Interview(ab=ab(1, 1))))
    assert MOODS[out["candidates"][0]["mood"]].position[0] > 0


def test_refused_moods_never_appear():
    out = match(MatchInput(impression=imp(), interview=Interview(refuse_moods=["calm", "deep"])))
    assert not {"calm", "deep"} & {c["mood"] for c in out["candidates"]}


def test_refusing_everything_still_gives_three_candidates():
    out = match(MatchInput(impression=imp(), interview=Interview(refuse_moods=list(MOODS))))
    assert len(out["candidates"]) == 3


def test_cant_everything_still_gives_three_candidates_and_a_way_to_start():
    from app.concepts import ABILITIES
    iv = Interview(abilities={k: "cant" for k in ABILITIES})
    out = match(MatchInput(impression=imp(), interview=iv))
    assert len(out["candidates"]) == 3
    assert "말 없는 포맷부터: 자막과 음악으로" in out["adapt"] and out["hard_lines"] == ["revealing"]
    assert all(c["beauty"] not in ("mood", "defined") for c in out["candidates"])


def test_can_everything_changes_nothing():
    from app.concepts import ABILITIES
    base = match(MatchInput(impression=imp(), interview=Interview(ab=ab(temp=1, energy=1))))
    allcan = match(MatchInput(impression=imp(), interview=Interview(ab=ab(temp=1, energy=1),
                                                                    abilities={k: "can" for k in ABILITIES})))
    assert [c["mood"] for c in base["candidates"]] == [c["mood"] for c in allcan["candidates"]]
    assert allcan["adapt"] == [] and allcan["practice"] == []


def test_cant_be_cute_pushes_lovely_down_and_try_becomes_practice():
    warm_lively = Interview(ab=ab(temp=1, energy=1))
    rows = {r["mood"]: r["total"] for r in score_moods(MatchInput(impression=imp("warm", "high", "high"), interview=warm_lively))}
    iv = Interview(ab=ab(temp=1, energy=1), abilities={"cute": "cant", "talk": "try"})
    rows2 = {r["mood"]: r["total"] for r in score_moods(MatchInput(impression=imp("warm", "high", "high"), interview=iv))}
    assert rows2["lovely"] < rows["lovely"] and rows2["calm"] == rows["calm"]
    assert match(MatchInput(impression=imp(), interview=iv))["practice"] == ["카메라 보고 말하기"]


def test_unknown_ability_is_rejected():
    with pytest.raises(ValueError):
        Interview(abilities={"fly": "can"})
    with pytest.raises(ValueError):
        Interview(abilities={"talk": "maybe"})


def test_every_mood_has_a_growth_hint_without_numbers():
    from app.concepts import GROWTH, GROWTH_HINT
    assert set(GROWTH_HINT) == set(MOODS)
    for g, line in GROWTH_HINT.values():
        assert g in GROWTH and g != "none" and not re.search(r"\d", line)
        assert not re.search(r"살\s*(을\s*)?빼|살이\s*빠|다이어트|체중|몸무게|감량", line)   # "살아"(lives) is fine


def test_gap_answers_boost_the_gap_mood():
    base = Interview(ab=ab(1, 1))
    gap = Interview(ab=ab(1, 1), first_impression="cold", after_close="warm")
    s0 = {r["mood"]: r["total"] for r in score_moods(MatchInput(impression=imp(), interview=base))}
    s1 = {r["mood"]: r["total"] for r in score_moods(MatchInput(impression=imp(), interview=gap))}
    assert s1["gap"] > s0["gap"] and s1["calm"] == s0["calm"]
    assert match(MatchInput(impression=imp(), interview=gap))["candidates"][0]["mood"] == "gap"


def test_let_manager_decide_uses_fit_only_and_flags_a_test():
    out = match(MatchInput(impression=imp("warm", "high", "high"), interview=Interview(let_manager_decide=True, ab=ab(-1, -1))))
    assert out["test_first"] is True
    assert "wants" not in [c["kind"] for c in out["candidates"]]
    assert MOODS[out["candidates"][0]["mood"]].position[0] > 0


def test_recruits_follow_what_their_audience_reacted_to():
    out = match(MatchInput(track="recruit", impression=imp("cold", "low", "low"),
                           interview=Interview(ab=ab(-1, -1)), past_position=(0.4, 0.6)))
    assert out["candidates"][0]["mood"] == "fresh"


def test_beauty_follows_makeup_wish_time_and_refusals():
    out = match(MatchInput(impression=imp(), interview=Interview(wants_makeup=False)))
    assert {c["beauty"] for c in out["candidates"]} == {"groom"}
    out = match(MatchInput(impression=imp(), interview=Interview(minutes_per_day=5)))
    assert {c["beauty_level"] for c in out["candidates"]} == {"quick"}
    out = match(MatchInput(impression=imp(), interview=Interview(refuse_beauties=["shade", "mood", "defined"])))
    assert not {"shade", "mood", "defined"} & {c["beauty"] for c in out["candidates"]}


def test_picked_genre_overrides_the_mood_default():
    out = match(MatchInput(impression=imp(), interview=Interview(genre="street")))
    assert {c["genre"] for c in out["candidates"]} == {"street"}


# ---- concept books ------------------------------------------------------------------------------------------------

@pytest.fixture
def db():
    S = make_session_factory("sqlite://")
    with S() as s:
        u = User(nickname="준")
        s.add(u); s.commit()
        yield s, u


def test_versions_archive_and_signature_carries_over(db):
    s, u = db
    t0 = datetime(2026, 11, 13, tzinfo=timezone.utc)
    b1 = conceptbook.create(s, u, conceptbook.BookRequest(mood="calm", test=True), now=t0)
    assert (b1.version, b1.status, b1.content["genre"], b1.content["beauty"]) == (1, "test", "minimal", "shade")
    assert (b1.review_at.replace(tzinfo=timezone.utc) - t0).days == 14
    b1.content = {**b1.content, "signature": {"poses": ["걷다 멈춤"], "formats": []}}; s.commit()
    b2 = conceptbook.create(s, u, conceptbook.BookRequest(mood="gap", topics=["dailylook"]), now=t0)
    assert (b2.version, b2.status) == (2, "active")
    assert b2.content["signature"]["poses"] == ["걷다 멈춤"]
    s.refresh(b1)
    assert b1.status == "archived"
    assert conceptbook.current(s, u.id).id == b2.id


def test_bad_ids_are_rejected(db):
    s, u = db
    for req in (dict(mood="nope"), dict(mood="calm", genre="nope"), dict(mood="calm", beauty="nope"),
                dict(mood="calm", topics=["cooking"])):
        with pytest.raises(ValueError):
            conceptbook.create(s, u, conceptbook.BookRequest(**req))


def test_swatch_only_within_the_mood(db):
    s, u = db
    b = conceptbook.create(s, u, conceptbook.BookRequest(mood="warm"))
    assert conceptbook.body(conceptbook.set_swatch(s, b, 2))["theme"]["name"] == "머스터드"
    with pytest.raises(ValueError):
        conceptbook.set_swatch(s, b, 3)


def test_deleting_the_account_deletes_the_books(db, tmp_path):
    from app.storage import LocalStorage
    s, u = db
    conceptbook.create(s, u, conceptbook.BookRequest(mood="calm"))
    delete_account(s, LocalStorage(str(tmp_path)), u)
    assert s.query(ConceptBook).count() == 0


# ---- API ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "SessionLocal", make_session_factory("sqlite://"))
    from app.ratelimit import RateLimiter
    monkeypatch.setattr(main, "login_limiter", RateLimiter(10_000, 60))
    return TestClient(main.app)


def login(client):
    r = client.post("/v1/auth/login", data={"provider": "dev", "token": "u1", "nickname": "준"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.post("/v1/me/age", headers=h, data={"birthdate": "1997-07-18"}).status_code == 200
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_api_flow(client):
    h = login(client)
    assert len(client.get("/v1/concepts").json()["moods"]) == 8
    r = client.post("/v1/concepts/match", headers=h, json={
        "impression": {"temperature": "cold", "lines": "sharp", "expression": "low", "speech": "low"},
        "interview": {"first_impression": "cold", "after_close": "warm"}})
    assert r.status_code == 200, r.text
    top = r.json()["candidates"][0]
    assert client.get("/v1/me/conceptbook", headers=h).status_code == 404
    r = client.post("/v1/me/conceptbook", headers=h, json={"mood": top["mood"], "genre": top["genre"],
                                                            "beauty": top["beauty"], "topics": ["dailylook", "daily"]})
    assert r.status_code == 201, r.text
    body = client.get("/v1/me/conceptbook", headers=h).json()
    assert body["version"] == 1 and body["theme"]["dark"].startswith("#")
    assert client.put("/v1/me/conceptbook/swatch", headers=h, data={"index": 1}).json()["content"]["swatch"] == 1
    assert client.put("/v1/me/conceptbook/swatch", headers=h, data={"index": 9}).status_code == 422
    assert client.post("/v1/me/conceptbook", headers=h, json={"mood": "nope"}).status_code == 422
    assert client.get("/v1/me", headers=h).json()["stage"] == "trainee"


def test_api_needs_login(client):
    assert client.post("/v1/concepts/match", json={}).status_code == 401
    assert client.get("/v1/me/conceptbook").status_code == 401


def test_growth_goal_in_book():
    from app import conceptbook as cb
    req = cb.validate(cb.BookRequest(mood="calm", growth="muscle"))
    assert cb.build_content(req)["growth"] == "muscle"
    with pytest.raises(ValueError):
        cb.validate(cb.BookRequest(mood="calm", growth="extreme"))


def test_growth_habits_have_no_numbers():
    import re
    from app.concepts import GROWTH
    for g in GROWTH.values():
        assert not re.search(r"\d+\s*(kg|킬로|칼로리|kcal|g\b)", " ".join(g["habits"] + [g["show_now"]]))
