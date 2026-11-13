"""Concept books: what a person's chosen concept says, stored as versions.

A book is created when they pick a candidate at the end of the casting meeting. "Let the manager decide"
starts a two-week test; otherwise the book runs four weeks before the manager rewrites it. Writing a new
version archives the previous one, so the history of concepts is kept.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .concepts import BEAUTIES, GENRES, GROWTH, MOODS, TOPICS
from .db import ConceptBook, User

TEST_DAYS, BOOK_DAYS = 14, 28


class BookRequest(BaseModel):
    mood: str
    genre: Optional[str] = None
    beauty: Optional[str] = None
    beauty_level: str = Field("full", pattern="^(quick|full)$")
    topics: list[str] = Field(default_factory=list, max_length=3)
    growth: str = "none"                                            # 성장 목표 (체형·자세), opt-in
    test: bool = False
    keep: list[str] = Field(default_factory=list, max_length=5)     # 살릴 것, from the first-impression report
    avoid: list[str] = Field(default_factory=list, max_length=5)    # 피할 것
    reason: str = Field("", max_length=200)


def validate(req: BookRequest) -> BookRequest:
    if req.mood not in MOODS:
        raise ValueError(f"unknown mood '{req.mood}'")
    m = MOODS[req.mood]
    req.genre = req.genre or m.default_genre
    req.beauty = req.beauty or m.default_beauty
    if req.genre not in GENRES:
        raise ValueError(f"unknown genre '{req.genre}'")
    if req.beauty not in BEAUTIES:
        raise ValueError(f"unknown beauty '{req.beauty}'")
    if req.growth not in GROWTH:
        raise ValueError(f"unknown growth '{req.growth}'")
    bad = [t for t in req.topics if t not in TOPICS]
    if bad:
        raise ValueError(f"unknown topics {bad}")
    return req


def build_content(req: BookRequest) -> dict:
    return {
        "mood": req.mood, "genre": req.genre, "beauty": req.beauty, "beauty_level": req.beauty_level,
        "swatch": 0,                                  # index into the mood's swatches
        "topics": req.topics,
        "growth": req.growth,
        "keep": req.keep, "avoid": req.avoid,
        "signature": {"poses": [], "formats": []},    # grows as the manager learns what works
        "video": {},                                  # per-person overrides of the mood's video grammar
        "reason": req.reason,
    }


def current(session: Session, user_id: str) -> Optional[ConceptBook]:
    return session.scalars(select(ConceptBook).where(ConceptBook.user_id == user_id, ConceptBook.status != "archived")
                           .order_by(ConceptBook.version.desc()).limit(1)).first()


def create(session: Session, user: User, req: BookRequest, now: Optional[datetime] = None) -> ConceptBook:
    req = validate(req)
    now = now or datetime.now(timezone.utc)
    prev = session.scalars(select(ConceptBook).where(ConceptBook.user_id == user.id)
                           .order_by(ConceptBook.version.desc()).limit(1)).first()
    for old in session.scalars(select(ConceptBook).where(ConceptBook.user_id == user.id, ConceptBook.status != "archived")):
        old.status = "archived"
    book = ConceptBook(user_id=user.id, version=(prev.version + 1) if prev else 1,
                       status="test" if req.test else "active", content=build_content(req), created_at=now,
                       review_at=now + timedelta(days=TEST_DAYS if req.test else BOOK_DAYS))
    if prev and prev.content.get("signature"):
        book.content["signature"] = prev.content["signature"]     # what worked survives a rewrite
    session.add(book)
    session.commit()
    return book


def set_swatch(session: Session, book: ConceptBook, index: int) -> ConceptBook:
    """Accent colour: only the swatches the mood allows, never a free colour picker."""
    swatches = MOODS[book.content["mood"]].swatches
    if not 0 <= index < len(swatches):
        raise ValueError(f"swatch index must be 0..{len(swatches) - 1}")
    book.content = {**book.content, "swatch": index}
    session.commit()
    return book


def body(book: ConceptBook) -> dict:
    """The book with the library entries it points to, so the app can theme itself from one call."""
    c = book.content
    m = MOODS[c["mood"]]
    return {
        "id": book.id, "version": book.version, "status": book.status,
        "created_at": book.created_at.isoformat(), "review_at": book.review_at.isoformat(),
        "content": c,
        "mood": asdict(m), "genre": asdict(GENRES[c["genre"]]), "beauty": asdict(BEAUTIES[c["beauty"]]),
        "theme": asdict(m.swatches[c.get("swatch", 0)]),
        "growth": GROWTH[c.get("growth", "none")],
    }
