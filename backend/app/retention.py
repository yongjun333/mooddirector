"""Retention and deletion of photos (they are face photos, so we keep as little as we can).

  - originals (the raw takes) are deleted ORIGINAL_DAYS after the check-in; the finished photo stays
  - deleting an account removes every file and every row
Run purge_originals daily from a scheduler (cron / Celery beat).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Checkin, Photo, User

ORIGINAL_DAYS = 30


def purge_originals(session: Session, storage, now: Optional[datetime] = None, days: int = ORIGINAL_DAYS) -> int:
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    rows = session.scalars(select(Photo).join(Checkin).where(
        Photo.kind == "original", Checkin.created_at < cutoff)).all()
    for p in rows:
        storage.delete(p.storage_key)
        session.delete(p)
    session.commit()
    return len(rows)


def delete_account(session: Session, storage, user: User) -> int:
    keys = [p.storage_key for c in user.checkins for p in c.photos]
    for k in keys:
        storage.delete(k)
    session.delete(user)             # checkins, photos, feedbacks cascade
    session.commit()
    return len(keys)
