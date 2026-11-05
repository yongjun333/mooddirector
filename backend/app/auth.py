"""Login and access tokens.

Flow: the app signs in with Kakao/Apple on the phone, sends us that provider's token, we verify it with the
provider, find-or-create the user, and return OUR short-lived access token. Every other route reads the user
from that token only, so one user can never name another user's id.

Config:  JWT_SECRET (required in production)   AUTH_DEV=1 enables the 'dev' provider for local work only.
"""
from __future__ import annotations

import os
import secrets
import time
from typing import Callable, Optional

import httpx
import jwt

TOKEN_TTL = 60 * 60 * 24 * 30          # 30 days; refresh tokens are a later step
_DEV_SECRET = secrets.token_hex(32)     # per-process, so dev tokens die on restart


class AuthError(Exception):
    pass


def _secret() -> str:
    s = os.environ.get("JWT_SECRET")
    if s:
        return s
    if os.environ.get("AUTH_DEV") == "1":
        return _DEV_SECRET
    raise AuthError("JWT_SECRET is not configured")


def create_token(user_id: str, now: Optional[float] = None) -> str:
    t = int(now if now is not None else time.time())
    return jwt.encode({"sub": user_id, "iat": t, "exp": t + TOKEN_TTL}, _secret(), algorithm="HS256")


def decode_token(token: str) -> str:
    try:
        return jwt.decode(token, _secret(), algorithms=["HS256"], options={"require": ["sub", "exp"]})["sub"]
    except jwt.PyJWTError as exc:
        raise AuthError("invalid or expired token") from exc


# ---------------------------------------------------------------- provider verification
def verify_kakao(access_token: str) -> str:
    """Ask Kakao who this access token belongs to; returns the stable Kakao user id."""
    r = httpx.get("https://kapi.kakao.com/v2/user/me", headers={"Authorization": f"Bearer {access_token}"}, timeout=5)
    if r.status_code != 200 or "id" not in r.json():
        raise AuthError("kakao rejected the token")
    return str(r.json()["id"])


def verify_apple(identity_token: str) -> str:
    # Needs Apple's JWKS (https://appleid.apple.com/auth/keys), audience = our bundle id. Not wired yet.
    raise AuthError("apple sign-in is not enabled yet")


def verify_dev(token: str) -> str:
    if os.environ.get("AUTH_DEV") != "1":
        raise AuthError("dev login is disabled")
    if not token.strip():
        raise AuthError("empty dev token")
    return token.strip()


VERIFIERS: dict[str, Callable[[str], str]] = {"kakao": verify_kakao, "apple": verify_apple, "dev": verify_dev}
