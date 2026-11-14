"""Casting meeting state: the first-impression reading and the interview answers, kept as words only.

The photos are never stored. Keeping the reading means a person who closes the app while reading their report
does not trigger (and pay for) a second analysis, and the concept candidates can always be rebuilt from what was saved.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .db import CastingProfile
from .matching import Impression, Interview, MatchInput, match


def _row(s: Session, uid: str) -> CastingProfile:
    row = s.get(CastingProfile, uid)
    if row is None:
        row = CastingProfile(user_id=uid)
        s.add(row)
    return row


def get(s: Session, uid: str) -> CastingProfile | None:
    return s.get(CastingProfile, uid)


def save_impression(s: Session, uid: str, reading: dict) -> None:
    _row(s, uid).impression = reading
    s.commit()


def save_interview(s: Session, uid: str, interview: Interview) -> None:
    _row(s, uid).interview = interview.model_dump()
    s.commit()


def body(row: CastingProfile | None) -> dict:
    return {"impression": row.impression if row else None, "interview": row.interview if row else None}


def candidates(row: CastingProfile | None) -> dict:
    """Three concept candidates from what was saved. ValueError when the meeting is not finished."""
    if row is None or not row.impression or not row.interview:
        raise ValueError("finish the photos and the interview first")
    imp = Impression.model_validate(row.impression["impression"])
    return match(MatchInput(track="rookie", impression=imp, interview=Interview.model_validate(row.interview)))
