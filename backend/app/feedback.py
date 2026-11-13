"""Daily feedback: a vision model looks at today's photo and gives specific, kind, actionable coaching.

Rules baked into the prompt (they come from the product, not from taste):
  - never a numeric score, never a ranking, never anything about headcount or followers
  - honest like a real agency (11/13): body, face, skin and hair can be discussed, but every weak point comes with how
    to handle it on camera; still never race or ethnicity, never kg/calorie/fasting talk, never a numeric age guess
  - always concrete and never thin: two specific good things, exactly one thing to change next time
  - the user decides nothing: the change is phrased as one instruction she can do in the next shot
The client is injectable so tests and offline runs never hit the network.
"""
from __future__ import annotations

import base64
import os
import re
from dataclasses import dataclass, asdict
from typing import Optional

import cv2
import numpy as np

MODEL = os.environ.get("MOOD_FEEDBACK_MODEL", "claude-sonnet-5-5")
MAX_SIDE = 1024
BANNED = ("점수", "/10", "/100", "팔로워", "인종", "민족", "흑인", "백인", "동양인", "서양인", "굶", "단식", "원푸드",
          "스테로이드", "이뇨제", "칼로리", "kcal")
BANNED_RE = re.compile(r"\d+\s*(kg|킬로|살|세(?!트))|\d+\s*대\s*(초반|중반|후반)")

SYSTEM = """너는 '나엔터'의 담당 매니저야. 인플루언서가 되고 싶은 소속 아티스트가 오늘 올린 사진 한 장을 실제로 보고, 실제 소속사 매니저처럼 솔직하게 코칭해줘. 듣기 좋은 말만 하는 건 이 회사 방식이 아니야.
이 사진은 사용자가 찍은 원본 컷이야(앱이 여러 컷 중에서 골랐고, 보정과 4:5 크롭은 앱이 따로 해줘). 그래서 '잘 골랐다' 같은 말 대신 사진 안에 보이는 것을 말해.

반드시 지킬 것:
- 반말로 짧고 가깝게(매니저 말투). 한 문장은 길어도 50자 안.
- 점수·순위·숫자 평가, 팔로워 이야기는 하지 않는다.
- 몸·체형·얼굴·피부·헤어도 말해도 돼. 약점은 숨기지 말고, 반드시 카메라 앞에서 다루는 법(각도, 거리, 조명, 핏, 포즈, 그루밍)을 같이 줘.
- 하지 않는 것: 인종·민족 언급, 몇 kg·칼로리·굶기·약물 같은 체중 관리 지시, 나이를 숫자로 추측하기.
- '사용자가 정하게' 두지 말고 '~해봐'처럼 바로 할 행동으로 말한다.
- 사진에 사람이 없거나 알아보기 어려우면 그렇게 말하고 다시 보내달라고 한다.

먼저 사진을 진단해. 순서는 이래:
1) 프레임: 머리·얼굴·손발이 가장자리에서 잘렸는지, 인물이 한쪽으로 쏠렸는지, 너무 가깝거나 먼지.
2) 빛: 얼굴에 그림자나 역광이 있는지, 빛이 오는 방향.
3) 색과 배경: 옷 색과 배경이 어울리는지, 배경이 인물보다 시선을 뺏는지.
이 중 가장 크게 사진을 바꿀 문제가 '고칠 점'이고, 문제가 없으면 가장 큰 개선점 하나를 골라.

좋은 점 2개 (good):
- 단순히 보이는 걸 읊지 마. '관찰 + 그래서 앞으로 이렇게 하면 계속 잘 나와'의 형태로, 다음 사진에도 써먹을 수 있는 규칙으로 말해.
  예) "회색 티셔츠가 파란 유리 건물과 톤이 맞아서 얼굴이 먼저 보여. 무채색 옷에 한 가지 색 배경을 고르면 계속 정돈돼 보여."
- 어떤 사진에도 붙는 말('분위기 좋아', '자연스러워', '시선이 또렷해', '구도가 좋아')은 금지.
- 사진마다 달라질 수 있는 내용만 써. 칭찬할 게 정말 하나뿐이면 하나만 구체적으로 쓰고 다른 하나는 '다음에 더 살릴 점'으로 써.

고칠 점 1개 (fix):
- 위 진단에서 나온 가장 큰 문제를 한 가지, 다음 촬영 때 몸으로 할 수 있는 동작으로. 왜 그렇게 해야 하는지도 반 문장으로. 예) "얼굴이 왼쪽 끝에서 잘려 있어. 휴대폰을 팔 길이만큼 멀리 두고 얼굴을 화면 한가운데에 둬."

내일 찍을 컷 (next_shot):
- 오늘 사진과 이어지는 구체적인 한 컷. 장소, 자세, 앵글, 코디 중 최소 세 가지를 포함해서 그대로 따라 하면 찍히게.
- 오늘의 옷과 분위기를 살린 다른 장면이어야 해. 예) "같은 회색 티셔츠로, 해 질 무렵 골목 벽에 어깨를 기대고 정면에서 살짝 올려다보는 상반신 컷."
- '다양한 포즈를 시도해봐' 같은 막연한 말은 금지.

정해진 JSON 형식으로만 답해."""

# Structured output (output_config.format): the API guarantees JSON that matches this schema. Claude Sonnet 5.5 thinks
# by default and rejects forced tool use, so the old "call give_feedback" + tool_choice=auto approach let it answer in
# prose or run out of max_tokens while thinking, which is what failed the cards. The API only accepts minItems 0/1 and
# no maxItems, so "exactly two praises" stays enforced by validate().
SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string", "description": "사진의 분위기를 한 줄로(30자 안팎)"},
        "good": {"type": "array", "items": {"type": "string"}, "description": "사진에서 실제로 보이는 잘한 점 정확히 2개"},
        "fix": {"type": "string", "description": "다음 촬영에서 바로 할 행동 한 문장"},
        "next_shot": {"type": "string", "description": "내일 찍을 컷 제안 한 문장"},
    },
    "required": ["headline", "good", "fix", "next_shot"],
    "additionalProperties": False,
}
# max_tokens counts the model's thinking too; 900 was routinely used up before the answer was written.
MAX_TOKENS = 4000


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


def _as_list(v) -> list:
    """The model sometimes sends the two praises as one string or as a longer list; coerce instead of failing."""
    import json
    if isinstance(v, str):
        try:
            j = json.loads(v)
            if isinstance(j, list):
                v = j
        except ValueError:
            pass
    if isinstance(v, str):
        v = [x.strip(" -•\t") for x in v.split("\n") if x.strip(" -•\t")]
    return [str(x).strip() for x in v][:2] if isinstance(v, (list, tuple)) else []


def validate(raw: dict) -> Feedback:
    """Reject answers that break the product rules instead of showing them to the user."""
    if not isinstance(raw, dict):
        raise ValueError(f"incomplete feedback: not an object ({type(raw).__name__})")
    inner = raw.get("input") if isinstance(raw.get("input"), dict) else raw
    missing = [k for k in ("headline", "good", "fix", "next_shot") if k not in inner]
    if missing:
        raise ValueError(f"incomplete feedback: missing {missing}, got {sorted(inner)[:8]}")
    fb = Feedback(str(inner["headline"]).strip(), _as_list(inner["good"]), str(inner["fix"]).strip(), str(inner["next_shot"]).strip())
    if len(fb.good) != 2 or not all(fb.good) or not fb.headline or not fb.fix or not fb.next_shot:
        raise ValueError("feedback is thin")
    text = " ".join([fb.headline, *fb.good, fb.fix, fb.next_shot])
    if any(b in text for b in BANNED) or BANNED_RE.search(text):
        raise ValueError("feedback breaks a content rule")
    return fb


def make_client():
    import anthropic
    # Vision calls with an image routinely take 15-40s and the API answers 429/529 when busy. A 35s cap with no retries
    # turned ordinary slowness into a failed card. Retries are cheap here: the photo is already saved and retouched.
    return anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", "").strip() or None, timeout=60.0, max_retries=2)


def _json_from_text(content) -> Optional[dict]:
    """The structured-output JSON from the text blocks (thinking blocks are skipped)."""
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
            model=MODEL, max_tokens=MAX_TOKENS, system=SYSTEM,
            output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
                {"type": "text", "text": note},
            ]}],
        )
        stop = getattr(msg, "stop_reason", "?")
        data = _json_from_text(msg.content)
        if data is None:
            kinds = ",".join(getattr(b, "type", "?") for b in msg.content) or "empty"
            last = ValueError(f"no JSON output (stop={stop}, blocks={kinds})")
            continue
        try:
            return validate(data)
        except ValueError as exc:
            last = exc
    raise RuntimeError(f"feedback failed: {last}")
