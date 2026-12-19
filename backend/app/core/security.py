"""Security primitives: bcrypt hashing, JWT cookies, signed session-bound CSRF, and rate limiting."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import HTTPException, Response

from .config import get_jwt_secret, settings

SESSION_COOKIE = "js_session"
CSRF_COOKIE = "js_csrf"
CSRF_HEADER = "X-CSRF-Token"

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
RESET_TOKEN_MINUTES = 15

# Precomputed once so missing-user login paths perform equal bcrypt work.
DUMMY_PASSWORD_HASH: str = bcrypt.hashpw(
    b"JanSahayak-Timing-Dummy-Secret-001", bcrypt.gensalt(rounds=12)
).decode("ascii")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MOBILE_RE = re.compile(r"^[6-9]\d{9}$")


def sanitize_text(value: str | None, max_len: int = 120) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"[\x00-\x1f\x7f<>]", "", value).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:max_len] if cleaned else None


def normalize_email(value: str) -> str:
    email = value.strip().lower()
    if len(email) > 255 or not EMAIL_RE.fullmatch(email):
        raise ValueError("Invalid email address")
    return email


def normalize_mobile(value: str) -> str:
    cleaned = re.sub(r"[\s\-().]", "", value.strip())
    if cleaned.startswith("+91"):
        cleaned = cleaned[3:]
    elif cleaned.startswith("91") and len(cleaned) == 12:
        cleaned = cleaned[2:]
    elif cleaned.startswith("0") and len(cleaned) == 11:
        cleaned = cleaned[1:]
    if not MOBILE_RE.fullmatch(cleaned):
        raise ValueError("Invalid 10-digit Indian mobile number")
    return cleaned


def parse_identifier(identifier: str) -> tuple[str, str]:
    raw = (identifier or "").strip()
    if not raw:
        raise ValueError("Email or mobile number is required")
    if "@" in raw:
        return "email", normalize_email(raw)
    return "mobile", normalize_mobile(raw)


def validate_password_policy(password: str) -> None:
    encoded = password.encode("utf-8")
    if len(encoded) > 72:
        raise ValueError("Password must not exceed 72 bytes")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise ValueError("Password must include at least one letter and one number")


def hash_password(password: str) -> str:
    validate_password_policy(password)
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    pw_bytes = password.encode("utf-8")
    if len(pw_bytes) > 72:
        # Still perform constant-time dummy check so >72-byte inputs don't fast-fail
        bcrypt.checkpw(DUMMY_PASSWORD_HASH.encode("ascii")[:32], DUMMY_PASSWORD_HASH.encode("ascii"))
        return False
    return bcrypt.checkpw(pw_bytes, password_hash.encode("ascii"))


def verify_dummy_password() -> None:
    bcrypt.checkpw(b"invalid-login-attempt", DUMMY_PASSWORD_HASH.encode("ascii"))


def hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _sign_csrf_payload(payload: str) -> str:
    secret = get_jwt_secret().encode("utf-8")
    return hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()


def build_csrf_token(session_jti: str) -> str:
    nonce = secrets.token_urlsafe(12)
    payload = f"{session_jti}.{nonce}"
    sig = _sign_csrf_payload(payload)
    return f"{payload}.{sig}"


def verify_csrf_token(
    cookie_token: str | None, header_token: str | None, session_jti: str
) -> bool:
    if not cookie_token or not header_token or not session_jti:
        return False
    if not hmac.compare_digest(cookie_token, header_token):
        return False
    parts = header_token.split(".")
    if len(parts) != 3:
        return False
    token_jti, nonce, provided_sig = parts
    if not nonce or not hmac.compare_digest(token_jti, session_jti):
        return False
    expected_sig = _sign_csrf_payload(f"{token_jti}.{nonce}")
    return hmac.compare_digest(provided_sig, expected_sig)


def create_session_jwt(user_id: int, token_version: int, remember_me: bool) -> tuple[str, str, str, int]:
    now = datetime.now(timezone.utc)
    ttl = (
        timedelta(days=settings.remember_me_days)
        if remember_me
        else timedelta(hours=settings.access_token_expire_hours)
    )
    exp = now + ttl
    jti = secrets.token_urlsafe(16)
    claims = {
        "sub": str(user_id),
        "jti": jti,
        "tv": token_version,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(claims, get_jwt_secret(), algorithm=settings.jwt_algorithm)
    csrf_token = build_csrf_token(jti)
    return token, csrf_token, jti, int(ttl.total_seconds())


def decode_session_jwt(token: str) -> dict | None:
    try:
        return jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "jti", "tv", "iat", "exp"]},
        )
    except jwt.PyJWTError:
        return None


def set_auth_cookies(
    response: Response, jwt_token: str, csrf_token: str, max_age: int
) -> None:
    secure = bool(settings.cookie_secure or settings.is_production)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=jwt_token,
        max_age=max_age,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE, path="/")
    response.delete_cookie(key=CSRF_COOKIE, path="/")


class SlidingWindowRateLimiter:
    """In-memory sliding-window rate limiter with explicit reset for isolated tests."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, max_requests: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please try again later.",
                headers={"Retry-After": str(window_seconds)},
            )
        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


auth_rate_limiter = SlidingWindowRateLimiter()


def reset_rate_limiter() -> None:
    auth_rate_limiter.reset()
