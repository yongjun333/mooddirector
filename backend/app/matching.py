"""Concept matching: from casting-meeting answers to three concept candidates.

Inputs (decided 2026-11-13):
  1. fit       - impression read from profile photos and the 3-second video. Only fixed words, never a looks score.
  2. want      - which photo of each A/B pair they liked. Each pair differs on one axis only.
  3. refuse    - moods or beauty directions they never want; removed from the candidates.
  4. gap       - "first impression" vs "after you get close". A big gap boosts the temperature-gap mood.
Recruits (already posting) also bring the direction their best-reacting posts point to.

The AI only produces the impression words (with reasons); every number here is computed in code,
so the same answers always give the same candidates and every candidate can say why.
"""
from __future__ import annotations

import math
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from .concepts import ABILITIES, ABILITY_ANSWERS, BEAUTIES, GENRES, GROWTH, MOODS

Temperature = Literal["cold", "neutral", "warm"]
Level = Literal["low", "mid", "high"]
TEMP_VALUE = {"cold": -1.0, "neutral": 0.0, "warm": 1.0}
LEVEL_VALUE = {"low": -1.0, "mid": 0.0, "high": 1.0}
MAX_DIST = 2 * math.sqrt(2)          # corner to corner of the [-1, 1] square

WEIGHTS = {"rookie": (0.4, 0.6, 0.0), "recruit": (0.2, 0.3, 0.5)}   # fit, want, past reactions
GAP_BONUS = 0.15


class Impression(BaseModel):
    """What the vision model may say about first impression. Words only, each with a reason."""
    temperature: Temperature
    lines: Literal["sharp", "soft", "mixed"]
    expression: Level                  # how much the face moves
    speech: Level                      # how fast and lively the voice is (from the 3-second video)
    reasons: list[str] = Field(default_factory=list, max_length=4)


class ABChoice(BaseModel):
    axis: Literal["temperature", "energy"]
    picked: Literal[-1, 1]             # -1: the cold / still photo, 1: the warm / lively one


class Interview(BaseModel):
    ab: list[ABChoice] = Field(default_factory=list, max_length=12)
    refuse_moods: list[str] = Field(default_factory=list)
    refuse_beauties: list[str] = Field(default_factory=list)
    first_impression: Optional[Temperature] = None     # "친구들이 처음 봤을 때"
    after_close: Optional[Temperature] = None          # "친해진 뒤"
    genre: Optional[str] = None                        # genre they picked, if any
    wants_makeup: bool = True                          # False: grooming only
    minutes_per_day: int = Field(10, ge=0, le=120)
    makeup_experience: bool = True
    topics: list[str] = Field(default_factory=list, max_length=3)
    let_manager_decide: bool = False                   # "모르겠어요, 정해주세요"
    growth: str = "none"                               # 성장 목표 (체형·자세), kept so the concept book can be written after a restart
    abilities: dict[str, str] = Field(default_factory=dict)   # 할 수 있는 것: ability id -> can | try | cant
    motivation: str = Field("", max_length=120)        # 왜 시작하는지, the manager brings it back later

    @field_validator("abilities")
    @classmethod
    def _known_abilities(cls, v: dict) -> dict:
        bad = [k for k, a in v.items() if k not in ABILITIES or a not in ABILITY_ANSWERS]
        if bad:
            raise ValueError(f"unknown abilities or answers {bad}")
        return v

    @field_validator("growth")
    @classmethod
    def _known_growth(cls, v: str) -> str:
        if v not in GROWTH:
            raise ValueError(f"unknown growth '{v}'")
        return v


class MatchInput(BaseModel):
    track: Literal["rookie", "recruit"] = "rookie"
    impression: Impression
    interview: Interview = Field(default_factory=Interview)
    past_position: Optional[tuple[float, float]] = None   # recruits: where the best-reacting posts sit on the axes


def fit_position(imp: Impression) -> tuple[float, float]:
    energy = (LEVEL_VALUE[imp.expression] + LEVEL_VALUE[imp.speech]) / 2
    return TEMP_VALUE[imp.temperature], energy


def want_position(iv: Interview) -> Optional[tuple[float, float]]:
    pos = []
    for axis in ("temperature", "energy"):
        picks = [c.picked for c in iv.ab if c.axis == axis]
        pos.append(sum(picks) / len(picks) if picks else None)
    if pos == [None, None]:
        return None
    return pos[0] or 0.0, pos[1] or 0.0


def closeness(a: tuple[float, float], b: tuple[float, float]) -> float:
    return 1 - math.dist(a, b) / MAX_DIST


def has_gap(iv: Interview) -> bool:
    if not iv.first_impression or not iv.after_close:
        return False
    return abs(TEMP_VALUE[iv.first_impression] - TEMP_VALUE[iv.after_close]) >= 2   # cold one way, warm the other


def cant(iv: Interview) -> list[str]:
    return [k for k, a in iv.abilities.items() if a == "cant"]


def ability_penalty(mood_id: str, iv: Interview) -> float:
    return sum(ABILITIES[k].penalty.get(mood_id, 0.0) for k in cant(iv))


def adaptations(iv: Interview) -> dict:
    """What the manager works around (cant) and what it practises with small missions (try)."""
    return {
        "adapt": [ABILITIES[k].adapt for k in cant(iv) if ABILITIES[k].adapt],
        "practice": [ABILITIES[k].label for k, a in iv.abilities.items() if a == "try"],
        "hard_lines": [k for k in cant(iv) if ABILITIES[k].hard],
    }


def score_moods(inp: MatchInput) -> list[dict]:
    iv = inp.interview
    fit_pos, want_pos = fit_position(inp.impression), want_position(iv)
    w_fit, w_want, w_past = WEIGHTS[inp.track]
    if iv.let_manager_decide or want_pos is None:
        w_fit, w_want = w_fit + w_want, 0.0
    if inp.past_position is None:
        w_past = 0.0
    total_w = w_fit + w_want + w_past
    w_fit, w_want, w_past = w_fit / total_w, w_want / total_w, w_past / total_w
    # Refusals remove moods, but never below three: then the refused ones come back with a heavy penalty.
    refused = set(iv.refuse_moods) if len(MOODS) - len(set(iv.refuse_moods) & set(MOODS)) >= 3 else set()
    rows = []
    for m in MOODS.values():
        if m.id in refused:
            continue
        fit = closeness(fit_pos, m.position)
        want = closeness(want_pos, m.position) if want_pos else 0.0
        past = closeness(inp.past_position, m.position) if inp.past_position else 0.0
        total = w_fit * fit + w_want * want + w_past * past
        if m.id == "gap" and has_gap(iv):
            total += GAP_BONUS
        total -= ability_penalty(m.id, iv)
        if m.id in iv.refuse_moods and m.id not in refused:
            total -= 0.5
        rows.append({"mood": m.id, "fit": round(fit, 3), "want": round(want, 3), "past": round(past, 3),
                     "total": round(total, 3)})
    return sorted(rows, key=lambda r: (-r["total"], r["mood"]))


def pick_beauty(mood_id: str, iv: Interview) -> tuple[str, str]:
    """Beauty direction and how much of it: the mood's default unless refused or they do not want makeup."""
    level = "quick" if iv.minutes_per_day < 10 or not iv.makeup_experience else "full"
    if not iv.wants_makeup:
        return "groom", level
    avoid = set(iv.refuse_beauties) | {b for k in cant(iv) for b in ABILITIES[k].avoid_beauties}
    beauty = MOODS[mood_id].default_beauty
    if beauty in avoid or beauty == "groom":
        beauty = next((b for b in BEAUTIES.values() if b.makeup and b.id not in avoid), BEAUTIES["groom"]).id
    return beauty, level


def _reason(kind: str, row: dict, inp: MatchInput) -> str:
    m = MOODS[row["mood"]]
    if m.id == "gap" and has_gap(inp.interview):
        return "처음 인상과 친해진 뒤가 크게 달라서, 그 반전을 무기로 삼는 컨셉이에요."
    return {
        "recommended": f"어울리는 인상과 끌린 사진이 함께 '{m.line}' 쪽을 가리켜요.",
        "fits": f"사진과 영상에서 보이는 첫인상이 '{m.line}' 쪽에 가장 가까워요.",
        "wants": f"사진 고르기에서 '{m.line}' 쪽을 가장 많이 골랐어요.",
    }[kind]


def match(inp: MatchInput) -> dict:
    """Three candidates with different characters: recommended, closest to how they come across, closest to what they want."""
    rows = score_moods(inp)
    if not rows:
        raise ValueError("every mood was refused")
    chosen: list[tuple[str, dict]] = [("recommended", rows[0])]
    for kind, key in (("fits", "fit"), ("wants", "want")):
        if kind == "wants" and (inp.interview.let_manager_decide or want_position(inp.interview) is None):
            continue
        taken = {r["mood"] for _, r in chosen}
        best = max((r for r in rows if r["mood"] not in taken), key=lambda r: (r[key], r["total"]), default=None)
        if best:
            chosen.append((kind, best))
    for r in rows:                                      # fill up to three when kinds collapsed
        if len(chosen) >= 3:
            break
        if r["mood"] not in {c["mood"] for _, c in chosen}:
            chosen.append(("next", r))
    iv = inp.interview
    out = []
    for kind, r in chosen:
        m = MOODS[r["mood"]]
        beauty, level = pick_beauty(m.id, iv)
        genre = iv.genre if iv.genre in GENRES else m.default_genre
        reason = _reason(kind if kind != "next" else "recommended", r, inp)
        out.append({"kind": kind, "mood": m.id, "genre": genre, "beauty": beauty, "beauty_level": level,
                    "scores": r, "reason": reason})
    return {"candidates": out, "test_first": iv.let_manager_decide, **adaptations(iv)}
