import os, sys
from types import SimpleNamespace as NS
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app.main as main  # noqa: E402
from app.feedback import get_feedback, validate, SYSTEM  # noqa: E402
from make_shotset import jpg, shot_set  # noqa: E402

from authutil import headers  # noqa: E402
client = TestClient(main.app, headers=headers())
GOOD = {"headline": "차분한 오후 무드", "good": ["창가 빛이 얼굴에 부드럽게 닿아요", "베이지 톤 코디가 배경과 잘 맞아요"],
        "fix": "카메라를 눈높이보다 살짝 낮춰 보세요.", "next_shot": "내일은 같은 자리에서 전신 컷을 찍어봐요."}


class Fake:
    """Stands in for anthropic.Anthropic: returns queued structured-JSON answers (after a thinking block) and records the calls."""
    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), []
        self.messages = NS(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        out = self.outputs.pop(0)
        import json
        return NS(stop_reason="end_turn", content=[NS(type="thinking", thinking=""), NS(type="text", text=json.dumps(out, ensure_ascii=False))])


@pytest.fixture(scope="module")
def photo():
    return jpg(shot_set()["sharp"])


def test_returns_validated_feedback_and_sends_image(photo):
    fake = Fake(GOOD)
    fb = get_feedback(photo, "첫 번째 인증샷", client=fake)
    assert fb.good == GOOD["good"] and fb.fix.endswith("보세요.")
    msg = fake.calls[0]["messages"][0]["content"]
    assert msg[0]["type"] == "image" and "첫 번째 인증샷" in msg[1]["text"]
    fmt = fake.calls[0]["output_config"]["format"]
    assert fmt["type"] == "json_schema" and fmt["schema"]["additionalProperties"] is False
    assert "tool_choice" not in fake.calls[0] and "tools" not in fake.calls[0]   # Sonnet 5.5 rejects forced tool use
    assert fake.calls[0]["max_tokens"] >= 2000                                    # thinking counts against max_tokens


def test_retries_once_when_answer_breaks_a_rule(photo):
    bad = dict(GOOD, headline="9점이에요 점수가 높아요")
    fake = Fake(bad, GOOD)
    assert get_feedback(photo, client=fake).headline == GOOD["headline"]
    assert len(fake.calls) == 2


def test_gives_up_after_retries(photo):
    with pytest.raises(RuntimeError):
        get_feedback(photo, client=Fake(dict(GOOD, fix="팔로워가 늘 거예요"), dict(GOOD, fix="팔로워")))


@pytest.mark.parametrize("raw", [
    {**GOOD, "good": ["하나만"]},
    {**GOOD, "good": ["", "x"]},
    {**GOOD, "fix": ""},
    {k: v for k, v in GOOD.items() if k != "next_shot"},
    {**GOOD, "next_shot": "3kg만 빼면 선이 살아"},
    {**GOOD, "next_shot": "인종적으로 이국적이라 유리해"},
])
def test_validation_rejects_thin_or_rule_breaking(raw):
    with pytest.raises(ValueError):
        validate(raw)


def test_prompt_carries_the_product_rules():
    for needle in ("점수", "팔로워", "솔직하게", "고칠 점 1개"):
        assert needle in SYSTEM


def test_api_feedback(photo, monkeypatch):
    monkeypatch.setattr(main, "get_feedback", lambda data, ctx=None: validate(GOOD))
    r = client.post("/v1/feedback", files={"file": ("a.jpg", photo, "image/jpeg")}, data={"context": "출근룩"})
    assert r.status_code == 200 and r.json()["fix"] == GOOD["fix"]


def test_api_feedback_unavailable_and_bad_type(photo, monkeypatch):
    def boom(*a, **k): raise RuntimeError("down")
    monkeypatch.setattr(main, "get_feedback", boom)
    assert client.post("/v1/feedback", files={"file": ("a.jpg", photo, "image/jpeg")}).status_code == 503
    assert client.post("/v1/feedback", files={"file": ("a.txt", b"x", "text/plain")}).status_code == 415


def test_validate_coerces_loose_model_output_and_names_missing_keys():
    ok = validate({**GOOD, "good": "- 첫 번째 구체적인 칭찬이에요\n- 두 번째 구체적인 칭찬이에요"})
    assert len(ok.good) == 2
    ok2 = validate({"input": GOOD})
    assert ok2.fix == GOOD["fix"]
    with pytest.raises(ValueError, match="missing"):
        validate({"headline": "x"})


def test_body_comments_allowed_with_handling():
    ok = {**GOOD, "fix": "정면에서 턱선이 넓어 보여. 턱을 당기고 15도 돌려서 찍어봐"}
    assert validate(ok).fix.startswith("정면")
