"""Daily feedback: a vision model looks at today's photo and gives specific, kind, actionable coaching.

Rules baked into the prompt (they come from the product, not from taste):
  - never a numeric score, never a ranking, never anything about headcount or followers
  - never comment on body, weight, face shape or skin; talk about light, pose, framing, styling, mood
  - always concrete and never thin: two specific good things, exactly one thing to change next time
  - the user decides nothing: the change is phrased as one instruction she can do in the next shot
The client is injectable so tests and offline runs never hit the network.
"""
from __future__ import annotations

import base64
import os
from dataclasses import dataclass, asdict
from typing import Optional

import cv2
import numpy as np

MODEL = os.environ.get("MOOD_FEEDBACK_MODEL", "claude-sonnet-5-5")
MAX_SIDE = 1024
BANNED = ("점수", "/10", "/100", "팔로워", "몸무게", "살쪄", "뚱", "얼굴형", "피부가 안")

SYSTEM = """너는 '무드디렉터'의 코치야. 20대 한국 여성이 인플루언서가 되도록 매일 사진 한 장에 피드백을 줘.
규칙:
- 말투는 따뜻한 반말 존댓말 중 '해요체'. 짧고 구체적으로.
- 점수·순위·숫자 평가는 절대 하지 않는다. 팔로워나 다른 사람 수 이야기도 하지 않는다.
- 몸, 체형, 얼굴형, 피부, 나이에 대한 평가는 하지 않는다. 빛, 포즈, 구도, 코디, 배경, 분위기만 말한다.
- 칭찬은 사진에서 실제로 보이는 구체적인 것 2개. 빈말 금지.
- 고칠 점은 딱 1개이고, 다음 촬영에서 바로 할 수 있는 행동 한 문장으로 말한다.
- 사용자가 결정할 게 없게 해줘. '~해도 좋아요' 대신 '~해보세요'.
- 사진에 사람이 없거나 알아보기 어려우면 그렇다고 솔직히 말하고 다시 보내달라고 해."""

TOOL = {
    "name": "give_feedback",
    "description": "오늘 사진에 대한 코칭 피드백",
    "input_schema": {
        "type": "object",
        "properties": {
            "headline": {"type": "string", "description": "사진의 분위기를 한 줄로(30자 안팎)"},
            "good": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2,
                     "description": "사진에서 실제로 보이는 잘한 점 2개"},
            "fix": {"type": "string", "description": "다음 촬영에서 바로 할 행동 한 문장"},
            "next_shot": {"type": "string", "description": "내일 찍을 컷 제안 한 문장"},
        },
        "required": ["headline", "good", "fix", "next_shot"],
    },
}


@dataclass
class Feedback:
    headline: str
    good: list
    fix: str
    next_shot: str

    def as_dict(self) -> dict:
        return asdict(self)


def _shrink(data: bytes) -> bytes:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("unreadable image")
    h, w = img.shape[:2]
    s = MAX_SIDE / max(h, w)
    if s < 1:
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def validate(raw: dict) -> Feedback:
    """Reject answers that break the product rules instead of showing them to the user."""
    try:
        fb = Feedback(str(raw["headline"]).strip(), [str(x).strip() for x in raw["good"]],
                      str(raw["fix"]).strip(), str(raw["next_shot"]).strip())
    except (KeyError, TypeError) as exc:
        raise ValueError("incomplete feedback") from exc
    if len(fb.good) != 2 or not all(fb.good) or not fb.headline or not fb.fix or not fb.next_shot:
        raise ValueError("feedback is thin")
    text = " ".join([fb.headline, *fb.good, fb.fix, fb.next_shot])
    if any(b in text for b in BANNED):
        raise ValueError("feedback breaks a content rule")
    return fb


def make_client():
    import anthropic
    # a stalled call must not hold the photo hostage: short timeout, no hidden SDK retries
    return anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", "").strip() or None, timeout=20.0, max_retries=0)


def _json_from_text(content) -> Optional[dict]:
    """Fallback when the model answers in text instead of calling the tool: pull the first JSON object."""
    import json
    text = "".join(getattr(b, "text", "") for b in content if getattr(b, "type", "") == "text")
    a, z = text.find("{"), text.rfind("}")
    if a < 0 or z <= a:
        return None
    try:
        obj = json.loads(text[a:z + 1])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def get_feedback(photo: bytes, context: Optional[str] = None, client=None, retries: int = 1) -> Feedback:
    """One photo (and optional one-line context such as today's goal) in, validated Feedback out."""
    client = client or make_client()
    b64 = base64.b64encode(_shrink(photo)).decode("ascii")
    note = f"오늘의 목표/상황: {context}" if context else "오늘 올린 사진에 피드백해줘."
    last: Optional[Exception] = None
    for _ in range(retries + 1):
        msg = client.messages.create(
            model=MODEL, max_tokens=600, system=SYSTEM,
            tools=[TOOL], tool_choice={"type": "auto"},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
                {"type": "text", "text": note},
            ]}],
        )
        block = next((b for b in msg.content if getattr(b, "type", "") == "tool_use"), None)
        data = block.input if block is not None else _json_from_text(msg.content)
        if data is None:
            last = ValueError("no tool output")
            continue
        try:
            return validate(data)
        except ValueError as exc:
            last = exc
    raise RuntimeError(f"feedback failed: {last}")
