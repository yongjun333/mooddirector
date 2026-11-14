"""Database models. SQLite for the prototype; set DATABASE_URL to a Postgres URL in production."""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker


def _id() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("provider", "provider_sub"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    nickname: Mapped[str] = mapped_column(String(40))
    preset: Mapped[str] = mapped_column(String(20), default="clean")
    face_level: Mapped[int] = mapped_column(Integer, default=1)                  # 0 off, 1 natural, 2 a little more
    look_chosen: Mapped[bool] = mapped_column(Boolean, default=False)           # picked a look once (A/B on her own photo)
    stage: Mapped[str] = mapped_column(String(10), default="trainee")            # trainee | rookie | rising | star
    # 나이 확인 결과만 저장, 생년월일은 저장하지 않음 (age.py)
    age_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    age_method: Mapped[str | None] = mapped_column(String(8), nullable=True)    # self | pass
    age_review: Mapped[bool] = mapped_column(Boolean, default=False)            # photos read as possibly under age
    provider: Mapped[str | None] = mapped_column(String(20), nullable=True)     # kakao | apple | dev
    provider_sub: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    checkins: Mapped[list["Checkin"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    concept_books: Mapped[list["ConceptBook"]] = relationship(cascade="all, delete-orphan")
    casting: Mapped["CastingProfile | None"] = relationship(cascade="all, delete-orphan", uselist=False)


class Checkin(Base):
    """One daily check-in: the photos she sent, what we decided, what we returned."""
    __tablename__ = "checkins"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    local_date: Mapped[date] = mapped_column(Date, index=True)          # her calendar day (Asia/Seoul)
    goal: Mapped[str] = mapped_column(String(300), default="")
    verdict: Mapped[str] = mapped_column(String(10))                    # ok | retake
    retake_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)
    best_index: Mapped[int] = mapped_column(Integer, default=0)
    selection: Mapped[dict] = mapped_column(JSON, default=dict)         # per-shot scores, internal only
    skin_hue: Mapped[float | None] = mapped_column(Float, nullable=True)  # Lab hue of her skin in the best shot (look recommendation)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    user: Mapped[User] = relationship(back_populates="checkins")
    photos: Mapped[list["Photo"]] = relationship(back_populates="checkin", cascade="all, delete-orphan")
    feedback: Mapped["Feedback | None"] = relationship(back_populates="checkin", uselist=False,
                                                       cascade="all, delete-orphan")


class Photo(Base):
    __tablename__ = "photos"
    __table_args__ = (UniqueConstraint("checkin_id", "kind", "idx"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    checkin_id: Mapped[str] = mapped_column(ForeignKey("checkins.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))                       # original | final
    idx: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    checkin: Mapped[Checkin] = relationship(back_populates="photos")


class Feedback(Base):
    __tablename__ = "feedbacks"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    checkin_id: Mapped[str] = mapped_column(ForeignKey("checkins.id", ondelete="CASCADE"), unique=True)
    status: Mapped[str] = mapped_column(String(10))                     # ok | failed
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    checkin: Mapped[Checkin] = relationship(back_populates="feedback")


class ConceptBook(Base):
    """One version of a person's concept book. A new version every four weeks (two for a test); old ones are kept."""
    __tablename__ = "concept_books"
    __table_args__ = (UniqueConstraint("user_id", "version"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10))                     # test | active | archived
    content: Mapped[dict] = mapped_column(JSON, default=dict)           # see app.conceptbook.build_content
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # when the manager rewrites it


class CastingProfile(Base):
    """What the casting meeting produced, so closing the app mid-meeting costs nothing:
    the first-impression reading (words only, never the photos) and the interview answers."""
    __tablename__ = "casting_profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    impression: Mapped[dict | None] = mapped_column(JSON, nullable=True)   # Reading.as_dict() from impression.py
    interview: Mapped[dict | None] = mapped_column(JSON, nullable=True)    # matching.Interview.model_dump()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Blob(Base):
    """Photo bytes kept in the database, so photos survive redeploys on hosts with an ephemeral disk."""
    __tablename__ = "blobs"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)


def normalize_url(url: str) -> str:
    """Hosted Postgres hands out postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg driver named."""
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg://" + url[len(old):]
    return url


def _add_missing_columns(engine) -> None:
    """create_all never alters existing tables; add the columns introduced after a database was first created."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    wanted = {"checkins": {"skin_hue": "FLOAT"}, "users": {"look_chosen": "BOOLEAN DEFAULT FALSE", "face_level": "INTEGER DEFAULT 1",
                                                  "stage": "VARCHAR(10) DEFAULT 'trainee'",
                                                  "age_verified_at": "TIMESTAMP", "age_method": "VARCHAR(8)",
                                                  "age_review": "BOOLEAN DEFAULT FALSE"}}
    with engine.begin() as conn:
        for table, cols in wanted.items():
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in cols.items():
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def make_session_factory(url: str | None = None) -> sessionmaker:
    url = normalize_url((url or os.environ.get("DATABASE_URL", "").strip() or "sqlite:///moodirector.db"))
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    if url in ("sqlite://", "sqlite:///:memory:"):
        from sqlalchemy.pool import StaticPool
        kw["poolclass"] = StaticPool
    if url.startswith("sqlite") and url not in ("sqlite://", "sqlite:///:memory:"):
        kw["connect_args"]["timeout"] = 30            # wait for a competing writer instead of failing at once
    if not url.startswith("sqlite"):
        kw.update(pool_pre_ping=True, pool_recycle=300)   # serverless Postgres drops idle connections
    engine = create_engine(url, **kw)
    if url.startswith("sqlite") and "poolclass" not in kw:
        from sqlalchemy import event

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi, _):                       # WAL: readers never block the writer, and vice versa
            cur = dbapi.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()
    Base.metadata.create_all(engine)
    _add_missing_columns(engine)
    return sessionmaker(engine, expire_on_commit=False, class_=Session)
