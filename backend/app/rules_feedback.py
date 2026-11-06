"""Coaching card from measurements alone: no API key, no cost, same answer for the same photo.

Every sentence is chosen from what the pipeline actually measured about the picked shot (sharpness, eyes, framing,
face size, exposure), so it is specific to the photo, not a generic tip. It cannot judge outfit, background or mood;
that is what the vision model adds when a key is configured. Same product rules as the model path: no numbers, no
body comments, 해요체, two praises, one fix, one idea for tomorrow.
"""
from __future__ import annotations

from typing import Optional

from .feedback import Feedback, validate
from .selection import EAR_SQUINT, ShotScore

NEXT_SHOTS = [
    "창가에서 몸을 살짝 옆으로 돌린 반측면 컷을 찍어보세요.",
    "전신이 다 나오는 컷을 한 장 찍어보세요. 발끝까지 프레임 안에 넣어서요.",
    "손이나 소품이 들어간 디테일 컷을 찍어보세요. 커피잔이나 가방도 좋아요.",
    "걷다가 뒤돌아보는 자연스러운 컷을 찍어보세요.",
    "시선을 카메라 밖 한 곳에 두고 살짝 웃는 컷을 찍어보세요.",
]
AFTER_CLOSE_UP = "한 걸음 물러나서 상반신이 보이는 컷을 찍어보세요. 옷 분위기까지 담겨요."
AFTER_FULL = "이번엔 얼굴이 크게 보이는 클로즈업을 찍어보세요. 표정이 더 잘 전달돼요."


def _praises(s: ShotScore) -> list:
    out = []
    if s.sharp >= 0.6:
        out.append("초점이 또렷하게 맞아서 표정이 선명하게 보여요.")
    if s.eyes is not None and s.eyes >= 1.0:
        out.append("눈이 또렷하게 떠 있어서 시선에 힘이 있어요.")
    if s.exposure >= 0.7 and "dark" not in s.problems and "blown" not in s.problems:
        out.append("얼굴 밝기가 고르게 잘 나왔어요.")
    if s.framing is not None and s.framing >= 0.9:
        out.append("얼굴 크기와 여백이 안정적으로 잡혔어요.")
    if s.face_ratio is not None and s.face_ratio > 0.35:
        out.append("가까이서 담아서 표정이 그대로 전해져요.")
    # always two, and always true of any photo that passed selection
    for filler in ("얼굴이 프레임 안에 안정적으로 들어왔어요.", "보정하기 좋은 컷으로 골랐어요."):
        if len(out) >= 2:
            break
        if filler not in out:
            out.append(filler)
    return out[:2]


def _fix(s: ShotScore, day: int) -> str:
    p = set(s.problems)
    if "too_far" in p:
        return "얼굴이 조금 작게 나왔어요. 두 걸음만 가까이 다가가서 찍어보세요."
    if "too_close" in p:
        return "얼굴이 프레임을 꽉 채웠어요. 한 걸음 뒤로 가서 찍어보세요."
    if "headroom" in p:
        return "머리 위 여백이 거의 없어요. 카메라를 살짝 위로 들어서 찍어보세요."
    if "dark" in p or s.exposure < 0.55:
        return "얼굴이 조금 어두워요. 창문 쪽을 바라보고 서서 찍어보세요."
    if "blown" in p:
        return "밝은 부분이 하얗게 날아갔어요. 직사광선을 피해서 그늘 쪽에서 찍어보세요."
    if s.ear is not None and s.ear < EAR_SQUINT:
        return "눈이 살짝 가늘게 찍혔어요. 셔터 누르기 직전에 눈을 크게 한 번 떠보세요."
    if s.sharp < 0.45:
        return "손이 아주 살짝 흔들렸어요. 팔꿈치를 몸에 붙이고 숨을 멈춘 채 찍어보세요."
    tips = [
        "카메라를 눈높이보다 살짝 위에 두고 찍어보세요. 사진에 생기가 더해져요.",
        "시선을 렌즈 대신 살짝 옆 한 점에 두고 찍어보세요. 더 자연스러워요.",
        "턱을 살짝 당기고 어깨 힘을 빼고 찍어보세요. 자세가 편안하게 보여요.",
    ]
    return tips[day % len(tips)]


def _headline(s: ShotScore, goal: Optional[str]) -> str:
    if s.sharp >= 0.6:
        base = "또렷하고 깔끔한 컷이에요"
    elif s.exposure >= 0.7:
        base = "밝고 산뜻한 컷이에요"
    else:
        base = "자연스러운 한 컷이에요"
    return f"오늘의 {goal.strip()[:12]}, {base}" if goal and goal.strip() else f"오늘은 {base}"


def rule_feedback(score: ShotScore, goal: Optional[str] = None, shot_type: str = "any", day: int = 0) -> Feedback:
    if shot_type == "full":
        nxt = AFTER_FULL
    elif score.face_ratio is not None and score.face_ratio > 0.35:
        nxt = AFTER_CLOSE_UP
    else:
        nxt = NEXT_SHOTS[day % len(NEXT_SHOTS)]
    fb = Feedback(_headline(score, goal), _praises(score), _fix(score, day), nxt)
    return validate(fb.as_dict())          # the same product rules every card must pass
