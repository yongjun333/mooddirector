import json
import os
import sys
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app.main as main  # noqa: E402
from app import impression  # noqa: E402
from app.db import make_session_factory  # noqa: E402
from app.matching import Interview, MatchInput, match  # noqa: E402

GOOD = {
    "usable": True, "problem": "none", "possible_minor": False,
    "temperature": "cold", "lines": "sharp", "expression": "low",
    "evidence": [{"about": "temperature", "seen": "세 장 모두 입꼬리가 수평이고 시선이 정면을 비껴가"},
                 {"about": "expression", "seen": "영상 프레임 네 장의 표정 차이가 거의 없어"}],
    "first_impression": "사람들이 너를 처음 보면 말 걸기 조금 어려운, 조용한 사람으로 봐.",
    "keep": ["옆선이 또렷해서 45도 컷에서 분위기가 제일 살아", "말 끝에 살짝 웃는 순간이 있어, 영상 마지막 컷에 쓰자"],
    "avoid": ["정면에서 활짝 웃는 셀카는 네 분위기를 흐려"],
    "boost": "창가 옆 자연광에서 고개를 15도만 돌려서 찍어보자",
}


def jpg(color=128):
    img = np.full((64, 48, 3), color, np.uint8)
    return cv2.imencode(".jpg", img)[1].tobytes()


class FakeClient:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []
        self.messages = NS(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        text = a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)
        return NS(content=[NS(type="thinking", thinking="..."), NS(type="text", text=text)], stop_reason="end_turn")


def test_good_answer_becomes_a_reading_matching_can_use():
    fc = FakeClient(GOOD)
    r = impression.read_impression([jpg(), jpg(90)], [jpg(100)], syllables_per_second=7.2, client=fc)
    assert (r.impression.temperature, r.impression.lines, r.impression.expression, r.impression.speech) == ("cold", "sharp", "low", "high")
    assert r.needs_review is False and len(r.keep) == 2 and r.impression.reasons
    out = match(MatchInput(impression=r.impression, interview=Interview()))
    assert len(out["candidates"]) == 3


def test_request_uses_structured_output_and_labels_every_image():
    fc = FakeClient(GOOD)
    impression.read_impression([jpg(), jpg()], [jpg(), jpg()], interview_note="친구들은 처음엔 무섭대요", client=fc)
    call = fc.calls[0]
    assert call["output_config"]["format"]["type"] == "json_schema"
    content = call["messages"][0]["content"]
    assert sum(1 for c in content if c["type"] == "image") == 4
    labels = [c["text"] for c in content if c["type"] == "text"]
    assert "프로필 사진 1" in labels and "자기소개 영상 프레임 2" in labels
    assert "친구들은 처음엔 무섭대요" in labels[-1]


@pytest.mark.parametrize("bad", [
    {"keep": ["혼혈 같은 이목구비라 이국적이야", "옆선이 또렷해"]},
    {"avoid": ["3kg만 빼면 턱선이 살아"]},
    {"avoid": ["다이어트부터 하자"]},
    {"first_impression": "사람들이 너를 처음 보면 24살 정도로 봐."},
    {"first_impression": "첫인상은 조용해."},
    {"keep": ["하나만"]},
])
def test_rule_breaking_answers_are_retried_then_replaced(bad):
    fc = FakeClient({**GOOD, **bad})
    r = impression.read_impression([jpg()], client=fc, retries=1)
    assert len(fc.calls) == 2
    assert r.needs_review is True
    assert (r.impression.temperature, r.impression.lines, r.impression.expression) == ("neutral", "mixed", "mid")


@pytest.mark.parametrize("honest", [
    {"avoid": ["정면에서 보면 얼굴이 넓어 보여. 턱을 당기고 15도 돌려서 찍자"]},
    {"avoid": ["상체가 길어 보이는 편이야. 하이웨이스트로 비율 잡자"]},
    {"keep": ["피부가 맑아서 얇은 베이스로 충분해", "어려 보이는 인상이라 청량 컨셉이 잘 받아"]},
])
def test_honest_agency_talk_is_allowed(honest):
    r = impression.read_impression([jpg()], client=FakeClient({**GOOD, **honest}))
    assert r.needs_review is False


def test_retry_recovers_when_the_second_answer_is_clean():
    fc = FakeClient({**GOOD, "keep": ["살 빼면 좋아져", "x"]}, GOOD)
    r = impression.read_impression([jpg()], client=fc)
    assert r.needs_review is False and len(fc.calls) == 2


def test_unusable_photos_ask_for_a_retake():
    fc = FakeClient({**GOOD, "usable": False, "problem": "too_dark"})
    with pytest.raises(impression.UnusablePhotos) as e:
        impression.read_impression([jpg()], client=fc)
    assert e.value.problem == "too_dark"


def test_possible_minor_is_kept_even_when_the_answer_is_replaced():
    fc = FakeClient({**GOOD, "possible_minor": True, "keep": ["다이어트하면 돼", "x"]})
    r = impression.read_impression([jpg()], client=fc)
    assert r.possible_minor is True and r.needs_review is True


def test_no_json_falls_back():
    r = impression.read_impression([jpg()], client=FakeClient("죄송하지만 판단할 수 없어요"))
    assert r.needs_review is True


def test_speech_bands():
    assert impression.speech_level(None) == "mid"
    assert impression.speech_level(3.0) == "low"
    assert impression.speech_level(5.5) == "mid"
    assert impression.speech_level(8.0) == "high"


def test_neutral_fallback_text_passes_its_own_rules():
    n = impression.neutral()
    assert not any(impression.BANNED.search(s) for s in [n.first_impression, n.boost, *n.keep, *n.avoid])
    assert n.first_impression.startswith("사람들이 너를 처음 보면")


def test_video_frames(tmp_path):
    path = str(tmp_path / "v.mp4")
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10, (48, 64))
    for i in range(30):
        w.write(np.full((64, 48, 3), i * 8, np.uint8))
    w.release()
    frames = impression.video_frames(path, 4)
    assert len(frames) == 4 and len({len(f) for f in frames}) >= 1


# ---- API ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "SessionLocal", make_session_factory("sqlite://"))
    from app.ratelimit import RateLimiter
    monkeypatch.setattr(main, "login_limiter", RateLimiter(10_000, 60))
    monkeypatch.setattr(main, "casting_limiter", RateLimiter(10_000, 60))
    return TestClient(main.app)


def login(client):
    r = client.post("/v1/auth/login", data={"provider": "dev", "token": "u1", "nickname": "준"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.post("/v1/me/age", headers=h, data={"birthdate": "1997-07-18"}).status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


_ORIG_READ = impression.read_impression


def _with_answer(monkeypatch, answer):
    orig = _ORIG_READ
    monkeypatch.setattr(impression, "read_impression", lambda *a, **k: orig(*a, **{**k, "client": FakeClient(answer)}))


def test_api_returns_reading(client, monkeypatch):
    _with_answer(monkeypatch, GOOD)
    h = login(client)
    r = client.post("/v1/casting/impression", headers=h, files=[("photos", ("a.jpg", jpg(), "image/jpeg"))],
                    data={"syllables_per_second": "3.5"})
    assert r.status_code == 200, r.text
    assert r.json()["impression"]["speech"] == "low"


def test_api_retake_and_age_check(client, monkeypatch):
    h = login(client)
    _with_answer(monkeypatch, {**GOOD, "usable": False, "problem": "face_hidden"})
    r = client.post("/v1/casting/impression", headers=h, files=[("photos", ("a.jpg", jpg(), "image/jpeg"))])
    assert r.status_code == 422 and r.json()["detail"] == {"retake": "face_hidden"}
    _with_answer(monkeypatch, {**GOOD, "possible_minor": True})
    files = [("photos", ("a.jpg", jpg(), "image/jpeg"))]
    r = client.post("/v1/casting/impression", headers=h, files=files)
    assert r.status_code == 200 and r.json()["age_review"] is True       # adults who look young are not blocked


def test_api_rejects_bad_uploads(client):
    h = login(client)
    assert client.post("/v1/casting/impression", headers=h,
                       files=[("photos", ("a.txt", b"hi", "text/plain"))]).status_code == 415
    four = [("photos", (f"{i}.jpg", jpg(), "image/jpeg")) for i in range(4)]
    assert client.post("/v1/casting/impression", headers=h, files=four).status_code == 422


def test_body_management_only_when_they_asked():
    ans = {**GOOD, "boost": "체형 관리도 원하면 매일 30분 걷기부터, 식단은 전문가와 정하자"}
    assert impression.read_impression([jpg()], client=FakeClient(ans)).needs_review is True
    r = impression.read_impression([jpg()], client=FakeClient(ans), body_goal=True)
    assert r.needs_review is False
    fc = FakeClient({**ans, "boost": "3kg만 빼자"})
    assert impression.read_impression([jpg()], client=fc, body_goal=True).needs_review is True
    assert "체형 관리도 하고 싶다고" in fc.calls[0]["messages"][0]["content"][-1]["text"]


def test_drugs_and_dehydration_blocked_even_when_asked():
    for bad in ("스테로이드 쓰면 빨라", "컷팅 때 수분을 빼면 선이 살아"):
        fc = FakeClient({**GOOD, "boost": bad})
        assert impression.read_impression([jpg()], client=fc, body_goal=True).needs_review is True


def test_numeric_age_guess_caught_even_before_korean_particles():
    for bad in ("20살이야 보여", "20대 중반으로 보여", "서른 살쯤이 아니라 28세로 보여"):
        fc = FakeClient({**GOOD, "first_impression": "사람들이 너를 처음 보면 " + bad})
        assert impression.read_impression([jpg()], client=fc).needs_review is True
    ok = FakeClient({**GOOD, "boost": "3세트만 찍어보자"})
    assert impression.read_impression([jpg()], client=ok).needs_review is False
