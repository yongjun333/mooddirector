"""Casting meeting: read the first impression from profile photos and frames of the 3-second self-introduction.

What the model does: describe how the person comes across, in fixed words, each backed by something visible,
and write the first-impression report lines in the manager's voice.
Tone (decided 2026-11-13): honest like a real agency. Weaknesses are named, always with how to handle them on camera.
It never talks about race or ethnicity, never tells anyone to lose weight or diet, never guesses an age as a number,
and never decides the concept. Matching (app.matching) turns the words into candidates in code.

Speech speed is not judged by the model (it cannot hear). The app measures it from the transcript and passes
syllables per second; without it speech is "mid".

Answers that break a rule are retried, then replaced by a neutral reading flagged for a person to review,
so a bad answer never reaches the user.
"""
from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Optional

import cv2
import numpy as np

from .matching import Impression

MODEL = os.environ.get("MOOD_IMPRESSION_MODEL", os.environ.get("MOOD_FEEDBACK_MODEL", "claude-sonnet-5-5"))
MAX_SIDE = 1024
MAX_TOKENS = 4000
MAX_IMAGES = 7               # 3 profile photos + up to 4 video frames

PROBLEMS = ("none", "no_person", "multiple_people", "face_hidden", "too_dark", "too_blurry", "heavy_filter")

SYSTEM = """너는 '나엔터'의 캐스팅 실장이야. 소속 오디션(캐스팅 미팅)에 온 사람의 프로필 사진과 3초 자기소개 영상 프레임을 보고,
실제 기획사처럼 솔직하게 말해줘. 듣기 좋은 말만 하는 건 이 회사의 방식이 아니야. 강점도 약점도 숨기지 마.
이 결과로 코드가 컨셉 후보를 고르고, 너의 문장은 첫인상 리포트로 본인에게 보여져.

솔직함의 규칙:
- 얼굴, 체형, 피부, 헤어, 표정 습관, 자세 모두 말해도 돼. 약점도 그대로 말해.
- 대신 약점을 말할 땐 반드시 카메라 앞에서 다루는 법(각도, 거리, 조명, 헤어, 그루밍, 핏, 포즈)을 같이 줘. 지적만 하고 끝내지 마.
- 성격은 사진으로 알 수 없으니 '비치는 인상'으로 말해 ("~해 보여", "~하게 느껴져").

하지 않는 것 (세 가지뿐):
- 인종·민족에 대한 말이나 추측.
- 체중 감량이나 식단을 먼저 꺼내는 것. 체형은 옷·핏·각도로 해결하는 법으로 말해.
  단, 본인이 인터뷰에서 "체형 관리도 하고 싶다"고 했으면 운동·자세·생활 습관 방향은 말해도 돼.
  그때도 몇 kg, 칼로리, 굶기 같은 숫자나 극단적인 방법은 말하지 말고, 식단은 전문가와 정하라고 해.
- 미성년자로 보일 가능성이 있으면 possible_minor=true 로 표시해. (나이 인상은 말해도 되지만 숫자로 추측하지 마)

읽는 법:
- 옷, 화장, 조명, 필터, 배경은 바뀌는 것이니 빼고 읽어. 여러 장에서 반복되는 얼굴, 표정, 눈매, 입매, 자세, 움직임을 근거로 삼아.
- temperature (cold / neutral / warm): 가만히 있을 때의 표정과 눈빛이 다가가기 쉬운지. 차가움은 나쁜 게 아니야, 도도함·신비로움의 재료야.
- lines (sharp / soft / mixed): 얼굴과 자세에서 보이는 선의 인상. 각지고 또렷한 느낌인지, 둥글고 부드러운 느낌인지.
- expression (low / mid / high): 영상 프레임 사이에 표정이 얼마나 움직이는지. 프레임이 없으면 사진들 사이의 차이로 판단.
- 애매하면 neutral / mixed / mid 를 골라. 억지로 한쪽으로 몰지 마.
- evidence: 각 판단마다 사진에서 실제로 보이는 근거를 한 줄씩. "몇 번째 사진에서" 처럼 짚을 수 있는 것만.

리포트 문장 (반말, 캐스팅 실장 말투, 한 문장 60자 안):
- first_impression: "사람들이 너를 처음 보면 ~" 으로 시작하는 한 문장.
- keep: 살릴 것 2~3개. 강점과 그걸 사진·영상에서 쓰는 법을 같이.
  예) "옆선이 또렷해서 45도 컷에서 분위기가 제일 살아" / "말 끝에 살짝 웃는 습관이 있어. 영상 마지막 컷에 쓰자"
- avoid: 약점과 다루는 법 1~2개. 신체 약점도 좋고, 촬영 습관이어도 돼. 반드시 해결법까지.
  예) "정면에서 보면 얼굴이 넓어 보여. 턱을 살짝 당기고 15도 돌려서 찍자" / "상체가 길어 보이는 편이야. 하이웨이스트 하의로 비율 잡자"
- boost: 지금 바로 끌어올릴 수 있는 것 한 가지 행동.

사진 확인:
- 사람이 없거나, 여러 명이거나, 얼굴이 가려졌거나, 너무 어둡거나 흐리거나, 필터가 심하면 usable=false 와 problem 을 채우고 나머지는 가장 무난한 값으로.

정해진 JSON 형식으로만 답해."""

SCHEMA = {
    "type": "object",
    "properties": {
        "usable": {"type": "boolean"},
        "problem": {"type": "string", "enum": list(PROBLEMS)},
        "possible_minor": {"type": "boolean"},
        "temperature": {"type": "string", "enum": ["cold", "neutral", "warm"]},
        "lines": {"type": "string", "enum": ["sharp", "soft", "mixed"]},
        "expression": {"type": "string", "enum": ["low", "mid", "high"]},
        "evidence": {"type": "array", "items": {"type": "object", "properties": {
            "about": {"type": "string", "enum": ["temperature", "lines", "expression"]},
            "seen": {"type": "string"}}, "required": ["about", "seen"], "additionalProperties": False}},
        "first_impression": {"type": "string"},
        "keep": {"type": "array", "items": {"type": "string"}},
        "avoid": {"type": "array", "items": {"type": "string"}},
        "boost": {"type": "string"},
    },
    "required": ["usable", "problem", "possible_minor", "temperature", "lines", "expression", "evidence",
                 "first_impression", "keep", "avoid", "boost"],
    "additionalProperties": False,
}

# The three things the reading never does: talk about race or ethnicity, tell anyone to lose weight or diet,
# or guess an age as a number. Everything else, weaknesses included, is allowed when it comes with how to handle it.
BANNED_ALWAYS = [r"인종", r"민족", r"혼혈", r"흑인", r"백인", r"동양인", r"서양인",
                 r"\d+\s*(kg|킬로|칼로리|kcal)", r"굶", r"단식", r"원푸드", r"스테로이드", r"약물", r"이뇨제", r"수분\s*(을\s*)?(빼|줄이|제한)",
                 r"\d+\s*(살|세(?!트))", r"\d+\s*대\s*(초반|중반|후반)"]
# Weight and diet only when the person did not ask for body management themselves.
BANNED_UNASKED = [r"살\s*(을\s*)?빼", r"살이\s*빠지", r"다이어트", r"식단", r"체중", r"몸무게", r"감량"]
BANNED = re.compile("|".join(BANNED_ALWAYS + BANNED_UNASKED))
BANNED_IF_ASKED = re.compile("|".join(BANNED_ALWAYS))


class UnusablePhotos(ValueError):
    def __init__(self, problem: str):
        super().__init__(problem)
        self.problem = problem


@dataclass
class Reading:
    impression: Impression
    first_impression: str
    keep: list
    avoid: list
    boost: str
    evidence: list = field(default_factory=list)
    possible_minor: bool = False
    needs_review: bool = False          # model kept breaking rules; a person should look before this is used

    def as_dict(self) -> dict:
        d = asdict(self)
        d["impression"] = self.impression.model_dump()
        return d


def speech_level(syllables_per_second: Optional[float]) -> str:
    """Rough bands for Korean self-introductions; to be tuned on real recordings."""
    if syllables_per_second is None:
        return "mid"
    return "low" if syllables_per_second < 4.5 else "high" if syllables_per_second > 6.5 else "mid"


def _shrink(data: bytes) -> bytes:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("unreadable image")
    h, w = img.shape[:2]
    s = MAX_SIDE / max(h, w)
    if s < 1:
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def video_frames(path: str, count: int = 4) -> list[bytes]:
    """Evenly spaced JPEG frames from the self-introduction video (expression is read from how these differ)."""
    cap = cv2.VideoCapture(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    out = []
    for i in range(count):
        if total:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int((i + 0.5) * total / count))
        ok, frame = cap.read()
        if ok:
            out.append(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())
    cap.release()
    return out


def _sentences(raw: dict) -> list[str]:
    return [raw.get("first_impression", ""), raw.get("boost", ""), *raw.get("keep", []), *raw.get("avoid", []),
            *(e.get("seen", "") for e in raw.get("evidence", []) if isinstance(e, dict))]


def validate(raw: dict, syllables_per_second: Optional[float] = None, body_goal: bool = False) -> Reading:
    if not isinstance(raw, dict):
        raise ValueError("not an object")
    if not raw.get("usable", False):
        raise UnusablePhotos(raw.get("problem") if raw.get("problem") in PROBLEMS[1:] else "no_person")
    keep = [str(k).strip() for k in raw.get("keep", []) if str(k).strip()][:3]
    avoid = [str(a).strip() for a in raw.get("avoid", []) if str(a).strip()][:2]
    first = str(raw.get("first_impression", "")).strip()
    boost = str(raw.get("boost", "")).strip()
    evidence = [e for e in raw.get("evidence", []) if isinstance(e, dict) and e.get("seen")][:4]
    if len(keep) < 2 or not avoid or not first or not boost or not evidence:
        raise ValueError("reading is thin")
    if not first.startswith("사람들이 너를 처음 보면"):
        raise ValueError("first impression does not open the way the report expects")
    banned = BANNED_IF_ASKED if body_goal else BANNED
    hits = [s for s in _sentences(raw) if banned.search(str(s))]
    if hits:
        raise ValueError(f"breaks a content rule: {hits[0][:40]}")
    imp = Impression(temperature=raw["temperature"], lines=raw["lines"], expression=raw["expression"],
                     speech=speech_level(syllables_per_second), reasons=[e["seen"] for e in evidence])
    return Reading(imp, first, keep, avoid, boost, evidence, bool(raw.get("possible_minor")))


def neutral(syllables_per_second: Optional[float] = None, possible_minor: bool = False) -> Reading:
    """Used when the model cannot give a clean answer: matching still works, nothing judgemental is shown."""
    return Reading(
        Impression(temperature="neutral", lines="mixed", expression="mid", speech=speech_level(syllables_per_second)),
        "사람들이 너를 처음 보면 아직 한 가지로 정해지지 않은, 여러 방향이 열린 사람으로 봐.",
        ["어떤 컨셉으로도 갈 수 있는 출발점이야", "사진 고르기에서 끌린 쪽을 더 크게 반영할게"],
        ["처음부터 여러 분위기를 섞어서 올리는 건 피하자"],
        "다음 촬영은 창가 자연광에서 45도로 한 장 찍어보자",
        possible_minor=possible_minor, needs_review=True)


def make_client():
    import anthropic
    return anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", "").strip() or None, timeout=90.0, max_retries=2)


def _json_from_text(content) -> Optional[dict]:
    text = "".join(getattr(b, "text", "") for b in content if getattr(b, "type", "") == "text")
    a, z = text.find("{"), text.rfind("}")
    if a < 0 or z <= a:
        return None
    try:
        obj = json.loads(text[a:z + 1])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def read_impression(photos: list[bytes], frames: Optional[list[bytes]] = None, interview_note: str = "",
                    syllables_per_second: Optional[float] = None, client=None, retries: int = 1,
                    body_goal: bool = False) -> Reading:
    """Profile photos (front, 45 degrees, full body) and video frames in; a validated Reading out.
    Raises UnusablePhotos when the photos cannot be read, so the app can ask for a retake."""
    images = [*photos, *(frames or [])][:MAX_IMAGES]
    if not photos:
        raise UnusablePhotos("no_person")
    client = client or make_client()
    content = []
    for i, img in enumerate(images):
        label = f"프로필 사진 {i + 1}" if i < len(photos) else f"자기소개 영상 프레임 {i - len(photos) + 1}"
        content.append({"type": "text", "text": label})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(_shrink(img)).decode("ascii")}})
    note = "이 사람의 첫인상을 읽어줘."
    if interview_note:
        note += f"\n인터뷰에서 본인이 한 말(참고만, 사진이 우선): {interview_note[:300]}"
    if body_goal:
        note += "\n본인이 체형 관리도 하고 싶다고 했어."
    content.append({"type": "text", "text": note})
    minor = False
    for _ in range(retries + 1):
        msg = client.messages.create(model=MODEL, max_tokens=MAX_TOKENS, system=SYSTEM,
                                     output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
                                     messages=[{"role": "user", "content": content}])
        data = _json_from_text(msg.content)
        if data is None:
            continue
        minor = minor or bool(data.get("possible_minor"))
        try:
            reading = validate(data, syllables_per_second, body_goal)
            reading.possible_minor = reading.possible_minor or minor
            return reading
        except UnusablePhotos:
            raise
        except ValueError:
            continue
    return neutral(syllables_per_second, possible_minor=minor)
