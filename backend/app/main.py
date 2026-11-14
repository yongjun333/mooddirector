"""Mood Director API (phase-1 slice): photo in, feed-ready photo out.

Run:  uvicorn app.main:app --reload   (from backend/)
In production this endpoint becomes a Celery task fed by a presigned-URL upload; the
synchronous form here is for the MVP prototype and for tests.
"""
from __future__ import annotations

import asyncio
import base64
import threading
import json
import os
from datetime import date, datetime, timezone
from typing import List

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select

from .carousel import build_carousel
from . import age as agecheck
from . import conceptbook
from .concepts import library
from .matching import Interview, MatchInput, match
from . import casting
from . import impression
from . import auth
from .checkins import _level, feedback_enabled, run_checkin, streak, today_kst
from .looks import render_looks
from .tone import recommend
from .ratelimit import RateLimiter
from .retention import delete_account
from .db import Checkin, Feedback, Photo, User, make_session_factory
from .storage import make_storage
from .feedback import MODEL, get_feedback
from .retouch import PRESETS, retouch
from .selection import FACE_RATIO, pick_best

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_SHOTS = 8
MAX_CAROUSEL_INPUT = 20
MAX_TOTAL_BYTES = 40 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}

app = FastAPI(title="Mood Director API", version="0.1.0")
SessionLocal = make_session_factory()
# Limits protect the paid vision-model calls and the login endpoint.
login_limiter = RateLimiter(10, 60)                 # per client address, per minute
checkin_limiter = RateLimiter(20, 24 * 3600)        # per user, per day (retakes count)
casting_limiter = RateLimiter(5, 24 * 3600)        # per user, per day: first-impression reads
paid_limiter = RateLimiter(40, 24 * 3600)           # per user, per day: stateless pick/retouch/carousel/feedback
storage = make_storage(SessionLocal)
heavy = threading.BoundedSemaphore(1)
_looks_cache: dict = {}


def _locked(fn, *a, **k):
    with heavy:                                     # one heavy image job at a time keeps the 512 MB instance alive
        return fn(*a, **k)


async def run_heavy(fn, *a, **k):
    """Run CPU-heavy image work off the event loop. On the free plan's slice of a CPU a check-in takes 30+ s;
    done inline it froze /health, and Render killed the instance for failing health checks."""
    return await asyncio.to_thread(_locked, fn, *a, **k)


def current_user_id(authorization: str = Header(default="")) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="login required")
    try:
        return auth.decode_token(token)
    except auth.AuthError as exc:
        raise HTTPException(status_code=401, detail="login required") from exc


def adult_user(uid: str = Depends(current_user_id)) -> str:
    """Casting and the concept book are for people whose age check passed (만 19세 이상 at launch)."""
    with SessionLocal() as s:
        if _me(s, uid).age_verified_at is None:
            raise HTTPException(status_code=403, detail={"age_check": "required", "min_age": agecheck.MIN_AGE})
    return uid


def paid_user(uid: str = Depends(current_user_id)) -> str:
    paid_limiter.check(uid)
    return uid


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "index.html"),
                        headers={"Cache-Control": "no-cache"})


_WEB_APP = os.path.join(os.path.dirname(__file__), "static", "app")


@app.get("/app", include_in_schema=False)
@app.get("/app/{path:path}", include_in_schema=False)
def web_app(path: str = "") -> FileResponse:
    """The Expo app's web build (frontend: npm run build:web), so it can be tried in a phone browser.
    Real files are served as they are; any other path is a screen route and gets the single-page index."""
    root = os.path.realpath(_WEB_APP)
    target = os.path.realpath(os.path.join(root, path))
    if path and target.startswith(root + os.sep) and os.path.isfile(target):
        cache = "public, max-age=31536000, immutable" if "/_expo/static/" in "/" + path else "no-cache"
        return FileResponse(target, headers={"Cache-Control": cache})
    index = os.path.join(root, "index.html")
    if not os.path.isfile(index):
        raise HTTPException(status_code=404, detail="web app is not built")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health() -> dict:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    return {"status": "ok", "presets": sorted(PRESETS),
            # enough to diagnose a mis-pasted key without revealing it
            "feedback": {"enabled": feedback_enabled(), "key_set": bool(key.strip()),
                         "key_format_ok": key.strip().startswith("sk-ant-"),
                         "key_has_stray_whitespace": key != key.strip(), "model": MODEL}}


@app.post("/v1/retouch", dependencies=[Depends(paid_user)])
async def retouch_photo(
    file: UploadFile = File(...),
    preset: str = Form("clean"),
    crop: bool = Form(True),
) -> Response:
    if preset not in PRESETS:
        raise HTTPException(status_code=422, detail=f"unknown preset '{preset}', use one of {sorted(PRESETS)}")
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="unsupported file type, send a JPEG/PNG/WebP photo")

    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="photo is larger than 15MB")
    if not data:
        raise HTTPException(status_code=422, detail="empty file")

    try:
        out, report = await run_heavy(retouch, data, preset=preset, crop=crop)
    except Exception as exc:  # corrupt / non-decodable image
        raise HTTPException(status_code=422, detail="could not read this image") from exc

    return Response(
        content=out,
        media_type="image/jpeg",
        headers={"X-Retouch-Report": json.dumps(report.as_dict(), ensure_ascii=True, separators=(",", ":"))},
    )


@app.post("/v1/pick", dependencies=[Depends(paid_user)])
async def pick_photo(
    files: List[UploadFile] = File(...),
    shot_type: str = Form("any"),
    preset: str = Form("clean"),
) -> dict:
    """Several takes of one pose in, one finished photo out (or one concrete retake request)."""
    if preset not in PRESETS:
        raise HTTPException(status_code=422, detail=f"unknown preset '{preset}', use one of {sorted(PRESETS)}")
    if shot_type not in FACE_RATIO:
        raise HTTPException(status_code=422, detail=f"unknown shot_type '{shot_type}', use one of {sorted(FACE_RATIO)}")
    if not 1 <= len(files) <= MAX_SHOTS:
        raise HTTPException(status_code=422, detail=f"send between 1 and {MAX_SHOTS} photos")

    shots, total = [], 0
    for f in files:
        if f.content_type not in ALLOWED_TYPES:
            raise HTTPException(status_code=415, detail="unsupported file type, send JPEG/PNG/WebP photos")
        data = await f.read(MAX_UPLOAD_BYTES + 1)
        total += len(data)
        if len(data) > MAX_UPLOAD_BYTES or total > MAX_TOTAL_BYTES:
            raise HTTPException(status_code=413, detail="photos are too large")
        if not data:
            raise HTTPException(status_code=422, detail="empty file")
        shots.append(data)

    try:
        result = await run_heavy(pick_best, shots, shot_type)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="could not read one of the images") from exc

    body = result.as_dict()
    body["photo_jpeg_b64"] = None
    if result.verdict == "ok":
        out, report = await run_heavy(retouch, shots[result.best_index], preset=preset)
        body["photo_jpeg_b64"] = base64.b64encode(out).decode("ascii")
        body["retouch"] = report.as_dict()
    return body


@app.post("/v1/carousel", dependencies=[Depends(paid_user)])
async def carousel(
    files: List[UploadFile] = File(...),
    shot_type: str = Form("any"),
    preset: str = Form("clean"),
    max_slides: int = Form(10),
    face_level: int = Form(1),
) -> dict:
    """Many photos in, an ordered and consistently graded carousel out (cover first)."""
    if preset not in PRESETS:
        raise HTTPException(status_code=422, detail=f"unknown preset '{preset}', use one of {sorted(PRESETS)}")
    if shot_type not in FACE_RATIO:
        raise HTTPException(status_code=422, detail=f"unknown shot_type '{shot_type}', use one of {sorted(FACE_RATIO)}")
    if not 1 <= len(files) <= MAX_CAROUSEL_INPUT or not 1 <= max_slides <= 10:
        raise HTTPException(status_code=422, detail=f"send between 1 and {MAX_CAROUSEL_INPUT} photos, max_slides 1-10")
    shots, total = [], 0
    for f in files:
        if f.content_type not in ALLOWED_TYPES:
            raise HTTPException(status_code=415, detail="unsupported file type, send JPEG/PNG/WebP photos")
        data = await f.read(MAX_UPLOAD_BYTES + 1)
        total += len(data)
        if len(data) > MAX_UPLOAD_BYTES or total > 3 * MAX_TOTAL_BYTES:
            raise HTTPException(status_code=413, detail="photos are too large")
        if not data:
            raise HTTPException(status_code=422, detail="empty file")
        shots.append(data)
    try:
        plan, photos = await run_heavy(build_carousel, shots, preset=preset, shot_type=shot_type, max_slides=max_slides, face_level=min(max(face_level, 0), 2))
    except Exception as exc:
        raise HTTPException(status_code=422, detail="could not read one of the images") from exc
    body = plan.as_dict()
    body["verdict"] = "ok" if plan.slides else "retake"
    body["message"] = ("캐러셀을 만들었어요. 첫 장이 표지예요." if plan.slides
                       else "쓸 수 있는 컷이 없어요. 흔들리지 않게 몇 장 더 찍어볼까요?")
    body["photos_jpeg_b64"] = [base64.b64encode(p).decode("ascii") for p in photos]
    return body


@app.post("/v1/feedback", dependencies=[Depends(paid_user)])
async def feedback(file: UploadFile = File(...), context: str = Form("")) -> dict:
    """Today's photo in, one short coaching card out (2 specific praises, 1 fix, 1 idea for tomorrow)."""
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="unsupported file type, send JPEG/PNG/WebP photos")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=422 if not data else 413, detail="empty or too large")
    if len(context) > 300:
        raise HTTPException(status_code=422, detail="context is too long")
    try:
        fb = get_feedback(data, context or None)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="could not read the image") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="feedback is unavailable right now, try again") from exc
    return fb.as_dict()


# ----------------------------------------------------------------------------- auth, me, check-ins
@app.post("/v1/auth/login")
def login(request: Request, provider: str = Form(...), token: str = Form(...), nickname: str = Form(""),
          preset: str = Form("clean")) -> dict:
    """Exchange a Kakao/Apple token for our access token. First login creates the account."""
    login_limiter.check(request.client.host if request.client else "unknown")
    verify = auth.VERIFIERS.get(provider)
    if verify is None or preset not in PRESETS:
        raise HTTPException(status_code=422, detail="unknown provider or preset")
    try:
        sub = verify(token)
    except auth.AuthError as exc:
        raise HTTPException(status_code=401, detail="login failed") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="login is unavailable right now, try again") from exc
    with SessionLocal() as s:
        u = s.scalar(select(User).where(User.provider == provider, User.provider_sub == sub))
        created = u is None
        if created:
            name = nickname.strip()[:40] or "새 친구"
            u = User(nickname=name, preset=preset, provider=provider, provider_sub=sub)
            s.add(u)
            s.commit()
        try:
            access = auth.create_token(u.id)
        except auth.AuthError as exc:
            raise HTTPException(status_code=503, detail="login is unavailable right now") from exc
        return {"access_token": access, "token_type": "bearer", "user": {"id": u.id, "nickname": u.nickname,
                "preset": u.preset}, "created": created}


def _me(s, uid: str) -> User:
    u = s.get(User, uid)
    if u is None:
        raise HTTPException(status_code=401, detail="login required")      # token outlived the account
    return u


@app.get("/v1/me")
def me(uid: str = Depends(current_user_id)) -> dict:
    with SessionLocal() as s:
        u = _me(s, uid)
        return {"id": u.id, "nickname": u.nickname, "preset": u.preset, "look_chosen": u.look_chosen, "face_level": 1 if u.face_level is None else u.face_level,
                "feedback_enabled": feedback_enabled(), "streak": streak(s, uid), "stage": u.stage or "trainee",
                "age_verified": u.age_verified_at is not None, "min_age": agecheck.MIN_AGE,
                "has_conceptbook": conceptbook.current(s, uid) is not None,
                "has_impression": bool(u.casting and u.casting.impression), "has_interview": bool(u.casting and u.casting.interview)}


@app.post("/v1/me/age")
def verify_age(birthdate: date = Form(...), uid: str = Depends(current_user_id)) -> dict:
    """Self-declared date of birth (phone identity verification comes later). Only the result is kept."""
    try:
        agecheck.check(birthdate, today_kst())
    except agecheck.TooYoung as exc:
        raise HTTPException(status_code=403, detail={"too_young": True, "min_age": agecheck.MIN_AGE}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    with SessionLocal() as s:
        u = _me(s, uid)
        if u.age_method != "pass":
            u.age_verified_at, u.age_method = datetime.now(timezone.utc), "self"
        s.commit()
        return {"age_verified": True, "method": u.age_method}


@app.delete("/v1/me", status_code=204)
def delete_me(uid: str = Depends(current_user_id)) -> Response:
    """Delete the account and every photo we hold."""
    with SessionLocal() as s:
        delete_account(s, storage, _me(s, uid))
    return Response(status_code=204)


def _checkin_body(ck: Checkin) -> dict:
    final = next((p for p in ck.photos if p.kind == "final"), None)
    return {
        "id": ck.id, "date": ck.local_date.isoformat(), "goal": ck.goal, "verdict": ck.verdict,
        "retake_reason": ck.retake_reason, "message": (ck.selection or {}).get("message"),
        "feedback": ck.feedback.content if ck.feedback and ck.feedback.status == "ok" else None,
        "feedback_status": ck.feedback.status if ck.feedback else None,
        "photo_url": f"/v1/photos/{final.id}" if final else None,
    }


@app.post("/v1/me/checkins", status_code=201)
async def create_checkin(files: List[UploadFile] = File(...), goal: str = Form(""),
                         shot_type: str = Form("any"), uid: str = Depends(current_user_id)) -> dict:
    if shot_type not in FACE_RATIO:
        raise HTTPException(status_code=422, detail=f"unknown shot_type '{shot_type}', use one of {sorted(FACE_RATIO)}")
    if not 1 <= len(files) <= MAX_SHOTS or len(goal) > 300:
        raise HTTPException(status_code=422, detail=f"send between 1 and {MAX_SHOTS} photos, goal up to 300 characters")
    shots, total = [], 0
    for f in files:
        if f.content_type not in ALLOWED_TYPES:
            raise HTTPException(status_code=415, detail="unsupported file type, send JPEG/PNG/WebP photos")
        data = await f.read(MAX_UPLOAD_BYTES + 1)
        total += len(data)
        if len(data) > MAX_UPLOAD_BYTES or total > MAX_TOTAL_BYTES:
            raise HTTPException(status_code=413, detail="photos are too large")
        if not data:
            raise HTTPException(status_code=422, detail="empty file")
        shots.append(data)
    checkin_limiter.check(uid)
    with SessionLocal() as s:
        user = _me(s, uid)
        try:
            ck = await run_heavy(run_checkin, s, storage, user, shots, goal, shot_type)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="could not read one of the images") from exc
        body = _checkin_body(ck)
        body["streak"] = streak(s, uid)
        return body


@app.get("/v1/me/checkins")
def list_checkins(limit: int = 30, uid: str = Depends(current_user_id)) -> dict:
    with SessionLocal() as s:
        _me(s, uid)
        rows = s.scalars(select(Checkin).where(Checkin.user_id == uid)
                         .order_by(Checkin.created_at.desc()).limit(max(1, min(limit, 100)))).all()
        return {"checkins": [_checkin_body(c) for c in rows], "streak": streak(s, uid)}


@app.get("/v1/photos/{photo_id}")
def get_photo(photo_id: str, uid: str = Depends(current_user_id)) -> Response:
    with SessionLocal() as s:
        p = s.get(Photo, photo_id)
        # someone else's photo looks exactly like a missing one
        if p is None or p.kind != "final" or p.checkin.user_id != uid:
            raise HTTPException(status_code=404, detail="photo not found")
        return Response(content=storage.get(p.storage_key), media_type="image/jpeg")


def _own_checkin(s, uid: str, checkin_id: str) -> Checkin:
    ck = s.get(Checkin, checkin_id)
    if ck is None or ck.user_id != uid or ck.verdict != "ok":
        raise HTTPException(status_code=404, detail="check-in not found")
    return ck


@app.get("/v1/me/checkins/{checkin_id}/looks")
def looks(checkin_id: str, uid: str = Depends(paid_user)) -> dict:
    """The check-in's best photo rendered in every look, to let her pick one."""
    with SessionLocal() as s:
        ck = _own_checkin(s, uid, checkin_id)
        orig = next(p for p in ck.photos if p.kind == "original" and p.idx == ck.best_index)
        data = storage.get(orig.storage_key)
        level = _level(_me(s, uid))
    rendered = _looks_cache.get((checkin_id, level))
    if rendered is None:                              # opening the picker twice costs nothing the second time
        with heavy:
            rendered = render_looks(data, level)
        _looks_cache[(checkin_id, level)] = rendered
        while len(_looks_cache) > 12:
            _looks_cache.pop(next(iter(_looks_cache)))
    with SessionLocal() as s:
        hues = [h for h in s.scalars(select(Checkin.skin_hue).where(
            Checkin.user_id == uid, Checkin.verdict == "ok").order_by(Checkin.created_at.desc()).limit(30))]
    rec = recommend(hues)
    return {"recommended": rec["preset"] if rec else None, "looks": [{"preset": n, "label": lab, "image_b64": base64.b64encode(img).decode("ascii")}
                      for n, lab, img in rendered]}


@app.put("/v1/me/preset")
def set_preset(preset: str = Form(...), checkin_id: str = Form(""), uid: str = Depends(paid_user)) -> dict:
    """Save her look. With a checkin_id the finished photo of that check-in is re-made in the chosen look."""
    if preset not in PRESETS:
        raise HTTPException(status_code=422, detail=f"unknown preset '{preset}', use one of {sorted(PRESETS)}")
    photo_url = None
    final = None
    with SessionLocal() as s:                         # read first, then render with NO transaction open
        level = _level(_me(s, uid))
        if checkin_id:
            ck = _own_checkin(s, uid, checkin_id)
            orig = next(p for p in ck.photos if p.kind == "original" and p.idx == ck.best_index)
            okey = orig.storage_key
    if checkin_id:
        final, _ = _locked(retouch, storage.get(okey), preset=preset, face_level=level)
    with SessionLocal() as s:                         # short write: only now take the lock
        u = _me(s, uid)
        u.preset, u.look_chosen = preset, True
        if final is not None:
            ck = _own_checkin(s, uid, checkin_id)
            fp = next(p for p in ck.photos if p.kind == "final")
            storage.put(fp.storage_key, final)
            import hashlib
            fp.sha256, fp.size = hashlib.sha256(final).hexdigest(), len(final)
            photo_url = f"/v1/photos/{fp.id}"
        s.commit()
        return {"preset": preset, "look_chosen": True, "photo_url": photo_url}


@app.put("/v1/me/face_level")
def set_face_level(level: int = Form(...), uid: str = Depends(current_user_id)) -> dict:
    """0 = off, 1 = natural, 2 = a little more. Applies to photos from now on."""
    if level not in (0, 1, 2):
        raise HTTPException(status_code=422, detail="level must be 0, 1 or 2")
    with SessionLocal() as s:
        u = _me(s, uid)
        u.face_level = level
        s.commit()
        return {"face_level": level}


# ---- Concept books ----------------------------------------------------------------------------------------------

@app.get("/v1/concepts")
def concepts() -> dict:
    """The concept library: moods, style genres, beauty directions."""
    return library()


@app.post("/v1/concepts/match")
def concepts_match(inp: MatchInput, uid: str = Depends(current_user_id)) -> dict:
    """Three concept candidates from the casting-meeting answers. Pure computation, no model call."""
    try:
        return match(inp)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/me/conceptbook", status_code=201)
def create_conceptbook(req: conceptbook.BookRequest, uid: str = Depends(adult_user)) -> dict:
    with SessionLocal() as s:
        user = _me(s, uid)
        try:
            book = conceptbook.create(s, user, req)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return conceptbook.body(book)


@app.get("/v1/me/conceptbook")
def get_conceptbook(uid: str = Depends(current_user_id)) -> dict:
    with SessionLocal() as s:
        _me(s, uid)
        book = conceptbook.current(s, uid)
        if book is None:
            raise HTTPException(status_code=404, detail="no concept book yet")
        return conceptbook.body(book)


@app.put("/v1/me/conceptbook/swatch")
def set_conceptbook_swatch(index: int = Form(...), uid: str = Depends(current_user_id)) -> dict:
    with SessionLocal() as s:
        _me(s, uid)
        book = conceptbook.current(s, uid)
        if book is None:
            raise HTTPException(status_code=404, detail="no concept book yet")
        try:
            return conceptbook.body(conceptbook.set_swatch(s, book, index))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/me/casting")
def get_casting(uid: str = Depends(current_user_id)) -> dict:
    with SessionLocal() as s:
        _me(s, uid)
        return casting.body(casting.get(s, uid))


@app.put("/v1/me/casting/interview")
def put_casting_interview(interview: Interview, uid: str = Depends(adult_user)) -> dict:
    with SessionLocal() as s:
        _me(s, uid)
        casting.save_interview(s, uid, interview)
        return casting.body(casting.get(s, uid))


@app.get("/v1/me/casting/candidates")
def casting_candidates(uid: str = Depends(adult_user)) -> dict:
    """Three concept candidates from the saved reading and interview (no model call)."""
    with SessionLocal() as s:
        _me(s, uid)
        try:
            return casting.candidates(casting.get(s, uid))
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/v1/casting/impression")
async def casting_impression(photos: List[UploadFile] = File(...), video: UploadFile | None = File(None),
                             syllables_per_second: float | None = Form(None), interview_note: str = Form(""),
                             body_goal: bool = Form(False), uid: str = Depends(adult_user)) -> dict:
    """First impression from 1-3 profile photos and the 3-second video. Nothing is stored here.
    Only after the age check. If the photos still read as possibly under age, the reading is returned but the account
    is flagged: a flagged account must pass phone identity verification before the contract (payment)."""
    if not 1 <= len(photos) <= 3 or len(interview_note) > 300:
        raise HTTPException(status_code=422, detail="send 1 to 3 profile photos, note up to 300 characters")
    shots = []
    for f in photos:
        if f.content_type not in ALLOWED_TYPES:
            raise HTTPException(status_code=415, detail="unsupported file type, send JPEG/PNG/WebP photos")
        data = await f.read(MAX_UPLOAD_BYTES + 1)
        if not data or len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="photo is empty or too large")
        shots.append(data)
    frames = []
    if video is not None:
        import tempfile
        raw = await video.read(30 * 1024 * 1024 + 1)
        if len(raw) > 30 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="video is too large")
        with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp:
            tmp.write(raw); tmp.flush()
            frames = impression.video_frames(tmp.name)
    with SessionLocal() as s:
        _me(s, uid)
    casting_limiter.check(uid)
    try:
        reading = await asyncio.to_thread(impression.read_impression, shots, frames, interview_note, syllables_per_second,
                                          body_goal=body_goal)
    except impression.UnusablePhotos as exc:
        raise HTTPException(status_code=422, detail={"retake": exc.problem}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="could not read one of the images") from exc
    out = reading.as_dict()
    with SessionLocal() as s:
        casting.save_impression(s, uid, out)                # words only; the photos are not kept
    if reading.possible_minor:
        with SessionLocal() as s:
            u = _me(s, uid)
            if u.age_method != "pass":
                u.age_review = True
                s.commit()
                out["age_review"] = True
    return out
