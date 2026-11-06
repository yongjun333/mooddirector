"""The daily check-in flow: photos in -> pick + retouch -> feedback -> stored, plus streak.

Kept free of FastAPI so it can be tested directly and moved into a worker later.
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Checkin, Feedback, Photo, User
from .ingest import normalize
from .tone import skin_hue
from .rules_feedback import rule_feedback
from .retouch import load_image
from .feedback import get_feedback
from .retouch import retouch
from .selection import pick_best

KST = ZoneInfo("Asia/Seoul")


def today_kst(now: Optional[datetime] = None) -> date:
    return (now or datetime.now(KST)).astimezone(KST).date()


def _store(session, storage, checkin_id: str, kind: str, idx: int, data: bytes) -> None:
    key = f"{checkin_id}/{kind}{idx}.jpg"
    storage.put(key, data)
    session.add(Photo(checkin_id=checkin_id, kind=kind, idx=idx, storage_key=key,
                      sha256=hashlib.sha256(data).hexdigest(), size=len(data)))


log = logging.getLogger("moodirector.feedback")


def _level(user) -> int:
    lv = getattr(user, "face_level", None)
    return 1 if lv is None else int(lv)


def feedback_enabled() -> bool:
    """Coaching card needs the paid vision API: off without a key, or when MOOD_FEEDBACK=off."""
    return bool(os.environ.get("ANTHROPIC_API_KEY")) and os.environ.get("MOOD_FEEDBACK", "on").lower() != "off"


def run_checkin(session: Session, storage, user: User, shots: list, goal: str = "",
                shot_type: str = "any", now: Optional[datetime] = None,
                feedback_fn: Callable = get_feedback) -> Checkin:
    # All slow work (pick, retouch, LLM) happens BEFORE the first write, so the SQLite write lock is held only for
    # the few milliseconds of inserts and never blocks other requests.
    t0 = time.time()
    shots = [normalize(d) for d in shots]
    result = pick_best(shots, shot_type)
    t_pick = time.time()
    final, fb, fb_failed, skip_fb = None, None, False, False
    if result.verdict == "ok":
        source = "claude" if feedback_fn is get_feedback else "custom"
        # The coaching call is network wait, the retouch is CPU: run them together so the person waits for the slower
        # one instead of both. The model looks at the shot as it was taken, which is also what the advice is about.
        use_model = not (feedback_fn is get_feedback and not feedback_enabled())
        pool = ThreadPoolExecutor(max_workers=1) if use_model else None
        fut = pool.submit(feedback_fn, shots[result.best_index], goal or None) if pool else None
        final, _ = retouch(shots[result.best_index], preset=user.preset, face_level=_level(user))
        t_retouch = time.time()

        note = None

        def _rules(why=None):
            nonlocal source, note
            note = why
            source = "rules"
            return rule_feedback(result.scores[result.best_index], goal or None, shot_type, today_kst(now).toordinal())

        if fut is None:
            fb = _rules()                        # no key: measurement-based card, nothing to wait for
        else:
            try:                                 # feedback must never block the photo she came for
                fb = fut.result()
            except Exception as exc:
                if feedback_fn is get_feedback:
                    log.warning("feedback model call failed: %s: %s", type(exc).__name__, str(exc)[:300])
                    fb = _rules(f"{type(exc).__name__}: {str(exc)[:160]}")   # model call failed: still give her a card
                else:
                    fb_failed = True
    hue = None
    if result.verdict == "ok":
        try:
            hue = skin_hue(load_image(shots[result.best_index]))
        except Exception:
            hue = None                           # a failed measurement must never block the photo
    ck = Checkin(user_id=user.id, local_date=today_kst(now), goal=goal, verdict=result.verdict,
                 retake_reason=result.retake_reason, best_index=result.best_index,
                 selection=result.as_dict(), skin_hue=hue)
    session.add(ck)
    session.flush()
    for i, data in enumerate(shots):
        _store(session, storage, ck.id, "original", i, data)
    if final is not None:
        _store(session, storage, ck.id, "final", 0, final)
        if skip_fb:
            pass
        elif fb_failed:
            session.add(Feedback(checkin_id=ck.id, status="failed", content={}))
        else:
            session.add(Feedback(checkin_id=ck.id, status="ok", content={**fb.as_dict(), "source": source, **({"note": note} if note else {})}))
    session.commit()
    log.info("checkin timing: pick+normalize %.1fs, retouch %.1fs, store+db %.1fs, total %.1fs (shots=%d)",
             t_pick - t0, (locals().get('t_retouch', t_pick) - t_pick), time.time() - locals().get('t_retouch', t_pick), time.time() - t0, len(shots))
    return ck


def streak(session: Session, user_id: str, today: Optional[date] = None) -> dict:
    """Consecutive days with at least one successful check-in. Today not done yet doesn't break yesterday's streak."""
    today = today or today_kst()
    days = set(session.scalars(select(Checkin.local_date).where(
        Checkin.user_id == user_id, Checkin.verdict == "ok")))
    cur = today if today in days else today - timedelta(days=1)
    n = 0
    while cur in days:
        n += 1
        cur -= timedelta(days=1)
    return {"current": n, "done_today": today in days, "total_days": len(days)}
