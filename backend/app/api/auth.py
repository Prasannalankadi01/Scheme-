"""Authentication and user profile API routes + session/CSRF dependencies."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.database import (
    PasswordResetToken,
    User,
    UserSession,
    engine,
    find_user_by_identifier,
    sanitize_user,
)
from ..core.security import (
    CSRF_COOKIE,
    CSRF_HEADER,
    LOCKOUT_MINUTES,
    MAX_FAILED_ATTEMPTS,
    RESET_TOKEN_MINUTES,
    SESSION_COOKIE,
    auth_rate_limiter,
    build_csrf_token,
    clear_auth_cookies,
    create_session_jwt,
    decode_session_jwt,
    hash_password,
    hash_reset_token,
    normalize_email,
    normalize_mobile,
    parse_identifier,
    sanitize_text,
    set_auth_cookies,
    validate_password_policy,
    verify_csrf_token,
    verify_dummy_password,
    verify_password,
)
from ..schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ResetPasswordRequest,
    SignupRequest,
    UserProfileUpdate,
)

auth_router = APIRouter(prefix="/api")

GENERIC_LOGIN_ERROR = "Invalid credentials"
GENERIC_FORGOT_MSG = (
    "If an account exists for that email or mobile number, password reset instructions have been prepared."
)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _prune_expired_sessions(session: Session, now: datetime) -> int:
    result = session.execute(
        delete(UserSession).where(UserSession.expires_at <= _naive_utc(now))
    )
    return int(result.rowcount or 0)


def _register_session(session: Session, user_id: int, jti: str, max_age: int, now: datetime) -> None:
    session.add(
        UserSession(
            jti=jti,
            user_id=user_id,
            expires_at=_naive_utc(now + timedelta(seconds=max_age)),
            created_at=_naive_utc(now),
        )
    )


def _authenticate_request(request: Request, enforce_csrf: bool = True) -> tuple[dict, dict]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "Authentication required")
    claims = decode_session_jwt(token)
    if not claims:
        raise HTTPException(401, "Invalid or expired session")

    jti = claims.get("jti")
    if not isinstance(jti, str) or not jti:
        raise HTTPException(401, "Invalid session")

    try:
        user_id = int(claims["sub"])
    except (TypeError, ValueError):
        raise HTTPException(401, "Invalid session")

    if enforce_csrf and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        ok = verify_csrf_token(
            request.cookies.get(CSRF_COOKIE),
            request.headers.get(CSRF_HEADER),
            jti,
        )
        if not ok:
            raise HTTPException(403, "Invalid or missing CSRF token")

    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        pruned = _prune_expired_sessions(session, now)
        session_row = session.scalar(select(UserSession).where(UserSession.jti == jti))
        session_expires = _utc(session_row.expires_at) if session_row else None
        if not session_row or session_row.user_id != user_id or not session_expires or session_expires <= now:
            if pruned:
                session.commit()
            raise HTTPException(401, "Invalid or expired session")

        user = session.get(User, user_id)
        if not user or not user.is_active:
            if pruned:
                session.commit()
            raise HTTPException(401, "Authentication required")
        if claims.get("tv") != user.token_version:
            if pruned:
                session.commit()
            raise HTTPException(401, "Session has been invalidated")
        if pruned:
            session.commit()
        return sanitize_user(user), claims


def require_user(request: Request) -> dict:
    user, _ = _authenticate_request(request, enforce_csrf=True)
    return user


def require_admin(request: Request) -> dict:
    user, _ = _authenticate_request(request, enforce_csrf=True)
    if user.get("role") != "admin":
        raise HTTPException(403, "Admin access required")
    return user


@auth_router.post("/auth/signup", status_code=201)
def signup(body: SignupRequest, request: Request, response: Response):
    auth_rate_limiter.check(f"signup:ip:{_client_ip(request)}", max_requests=10, window_seconds=300)

    full_name = sanitize_text(body.full_name, 120)
    if not full_name or len(full_name) < 2:
        raise HTTPException(422, "Full name must be at least 2 characters")

    if body.password != body.confirm_password:
        raise HTTPException(422, "Passwords do not match")
    try:
        validate_password_policy(body.password)
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    email: str | None = None
    mobile: str | None = None
    try:
        if body.email and body.email.strip():
            email = normalize_email(body.email)
        if body.mobile_number and body.mobile_number.strip():
            mobile = normalize_mobile(body.mobile_number)
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    if not email and not mobile:
        raise HTTPException(422, "Provide either an email address or a mobile number")

    pw_hash = hash_password(body.password)
    now = datetime.now(timezone.utc)

    with Session(engine) as session:
        existing = find_user_by_identifier(session, email=email, mobile_number=mobile)
        if existing:
            raise HTTPException(409, "An account with this email or mobile number already exists")

        user = User(
            full_name=full_name,
            email=email,
            mobile_number=mobile,
            password_hash=pw_hash,
            preferred_language=body.preferred_language,
            age=body.age,
            gender=sanitize_text(body.gender, 20),
            state=sanitize_text(body.state, 60),
            district=sanitize_text(body.district, 60),
            occupation_category=sanitize_text(body.occupation_category, 40),
            annual_income_range=sanitize_text(body.annual_income_range, 40),
            is_active=True,
            failed_login_attempts=0,
            locked_until=None,
            token_version=1,
            created_at=now,
            updated_at=now,
        )
        session.add(user)
        session.flush()
        user_dict = sanitize_user(user)
        jwt_token, csrf_token, jti, max_age = create_session_jwt(
            user.id, user.token_version, remember_me=False
        )
        _register_session(session, user.id, jti, max_age, now)
        session.commit()

    set_auth_cookies(response, jwt_token, csrf_token, max_age)
    return {"user": user_dict, "csrf_token": csrf_token}


@auth_router.post("/auth/login")
def login(body: LoginRequest, request: Request, response: Response):
    ip = _client_ip(request)
    auth_rate_limiter.check(f"login:ip:{ip}", max_requests=25, window_seconds=60)

    kind = None
    norm_val = None
    try:
        kind, norm_val = parse_identifier(body.identifier)
    except ValueError:
        pass

    if norm_val:
        auth_rate_limiter.check(f"login:id:{norm_val}", max_requests=10, window_seconds=60)

    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        user = (
            find_user_by_identifier(
                session,
                email=norm_val if kind == "email" else None,
                mobile_number=norm_val if kind == "mobile" else None,
            )
            if norm_val
            else None
        )

        if not user or not user.is_active:
            verify_dummy_password()
            raise HTTPException(401, GENERIC_LOGIN_ERROR)

        locked_until = _utc(user.locked_until)
        if locked_until and locked_until > now:
            verify_dummy_password()
            raise HTTPException(401, GENERIC_LOGIN_ERROR)

        if not verify_password(body.password, user.password_hash):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            user.updated_at = now
            session.commit()
            raise HTTPException(401, GENERIC_LOGIN_ERROR)

        _prune_expired_sessions(session, now)
        user.failed_login_attempts = 0
        user.locked_until = None
        user.updated_at = now
        user_dict = sanitize_user(user)
        jwt_token, csrf_token, jti, max_age = create_session_jwt(
            user.id, user.token_version, remember_me=body.remember_me
        )
        _register_session(session, user.id, jti, max_age, now)
        session.commit()

    set_auth_cookies(response, jwt_token, csrf_token, max_age)
    return {"user": user_dict, "csrf_token": csrf_token}


@auth_router.post("/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        claims = decode_session_jwt(token)
        if claims:
            jti = str(claims.get("jti", ""))
            ok = verify_csrf_token(
                request.cookies.get(CSRF_COOKIE),
                request.headers.get(CSRF_HEADER),
                jti,
            )
            if not ok:
                raise HTTPException(403, "Invalid or missing CSRF token")
            if jti:
                with Session(engine) as session:
                    session.execute(delete(UserSession).where(UserSession.jti == jti))
                    session.commit()
    clear_auth_cookies(response)
    return {"status": "ok"}


@auth_router.get("/auth/me")
def auth_me(request: Request, response: Response):
    user, claims = _authenticate_request(request, enforce_csrf=False)
    jti = str(claims["jti"])
    existing_csrf = request.cookies.get(CSRF_COOKIE)
    if existing_csrf and verify_csrf_token(existing_csrf, existing_csrf, jti):
        csrf_token = existing_csrf
    else:
        csrf_token = build_csrf_token(jti)
        secure = bool(settings.cookie_secure or settings.is_production)
        response.set_cookie(
            key=CSRF_COOKIE,
            value=csrf_token,
            httponly=False,
            secure=secure,
            samesite="lax",
            path="/",
        )
    return {"user": user, "csrf_token": csrf_token}


@auth_router.post("/auth/forgot-password")
def forgot_password(body: ForgotPasswordRequest, request: Request):
    ip = _client_ip(request)
    auth_rate_limiter.check(f"forgot:ip:{ip}", max_requests=5, window_seconds=300)

    kind = None
    norm_val = None
    try:
        kind, norm_val = parse_identifier(body.identifier)
    except ValueError:
        return {"message": GENERIC_FORGOT_MSG}

    raw_token: str | None = None
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        user = find_user_by_identifier(
            session,
            email=norm_val if kind == "email" else None,
            mobile_number=norm_val if kind == "mobile" else None,
        )
        if user and user.is_active:
            raw_token = secrets.token_urlsafe(32)
            row = PasswordResetToken(
                user_id=user.id,
                token_hash=hash_reset_token(raw_token),
                expires_at=now + timedelta(minutes=RESET_TOKEN_MINUTES),
                used_at=None,
                created_at=now,
            )
            session.add(row)
            session.commit()

    payload = {"message": GENERIC_FORGOT_MSG}
    if raw_token and settings.can_expose_dev_reset_token:
        payload["dev_reset_token"] = raw_token
    return payload


@auth_router.post("/auth/reset-password")
def reset_password(body: ResetPasswordRequest, request: Request, response: Response):
    auth_rate_limiter.check(f"reset:ip:{_client_ip(request)}", max_requests=5, window_seconds=300)

    if body.new_password != body.confirm_password:
        raise HTTPException(422, "Passwords do not match")
    try:
        validate_password_policy(body.new_password)
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    t_hash = hash_reset_token(body.token.strip())
    now = datetime.now(timezone.utc)

    with Session(engine) as session:
        token_row = session.scalar(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == t_hash)
        )
        expires_at = _utc(token_row.expires_at) if token_row else None
        if (
            not token_row
            or token_row.used_at is not None
            or not expires_at
            or expires_at <= now
        ):
            raise HTTPException(400, "Invalid or expired reset token")

        user = session.get(User, token_row.user_id)
        if not user or not user.is_active:
            raise HTTPException(400, "Invalid or expired reset token")

        token_row.used_at = now
        user.password_hash = hash_password(body.new_password)
        user.failed_login_attempts = 0
        user.locked_until = None
        user.token_version += 1  # invalidates all sessions issued before password reset
        user.updated_at = now
        session.execute(delete(UserSession).where(UserSession.user_id == user.id))
        session.commit()

    clear_auth_cookies(response)
    return {"message": "Password has been reset successfully. Please log in again."}


@auth_router.put("/auth/change-password")
def change_password(
    body: ChangePasswordRequest,
    response: Response,
    current_user: dict = Depends(require_user),
):
    if body.new_password != body.confirm_password:
        raise HTTPException(422, "Passwords do not match")
    try:
        validate_password_policy(body.new_password)
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        user = session.get(User, current_user["id"])
        if not user or not verify_password(body.current_password, user.password_hash):
            raise HTTPException(401, "Current password is incorrect")

        user.password_hash = hash_password(body.new_password)
        user.token_version += 1  # invalidates all prior sessions
        user.updated_at = now
        session.execute(delete(UserSession).where(UserSession.user_id == user.id))
        jwt_token, csrf_token, jti, max_age = create_session_jwt(
            user.id, user.token_version, remember_me=False
        )
        _register_session(session, user.id, jti, max_age, now)
        session.commit()

    set_auth_cookies(response, jwt_token, csrf_token, max_age)
    return {"message": "Password changed successfully.", "csrf_token": csrf_token}


@auth_router.get("/profile")
def get_profile(current_user: dict = Depends(require_user)):
    return {"user": current_user}


@auth_router.put("/profile")
def update_profile(
    body: UserProfileUpdate,
    current_user: dict = Depends(require_user),
):
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        user = session.get(User, current_user["id"])
        if not user:
            raise HTTPException(404, "User not found")

        if body.full_name is not None:
            cleaned = sanitize_text(body.full_name, 120)
            if not cleaned or len(cleaned) < 2:
                raise HTTPException(422, "Full name must be at least 2 characters")
            user.full_name = cleaned

        if "email" in body.model_fields_set:
            if body.email and body.email.strip():
                try:
                    new_email = normalize_email(body.email)
                except ValueError as exc:
                    raise HTTPException(422, str(exc))
                conflict = session.scalar(
                    select(User).where(User.email == new_email, User.id != user.id)
                )
                if conflict:
                    raise HTTPException(409, "Email is already registered to another account")
                user.email = new_email
            else:
                user.email = None

        if "mobile_number" in body.model_fields_set:
            if body.mobile_number and body.mobile_number.strip():
                try:
                    new_mobile = normalize_mobile(body.mobile_number)
                except ValueError as exc:
                    raise HTTPException(422, str(exc))
                conflict = session.scalar(
                    select(User).where(User.mobile_number == new_mobile, User.id != user.id)
                )
                if conflict:
                    raise HTTPException(409, "Mobile number is already registered to another account")
                user.mobile_number = new_mobile
            else:
                user.mobile_number = None

        if not user.email and not user.mobile_number:
            raise HTTPException(422, "At least one of email or mobile number must remain on account")

        if body.preferred_language is not None:
            user.preferred_language = body.preferred_language
        if "age" in body.model_fields_set:
            user.age = body.age
        if "gender" in body.model_fields_set:
            user.gender = sanitize_text(body.gender, 20)
        if "state" in body.model_fields_set:
            user.state = sanitize_text(body.state, 60)
        if "district" in body.model_fields_set:
            user.district = sanitize_text(body.district, 60)
        if "occupation_category" in body.model_fields_set:
            user.occupation_category = sanitize_text(body.occupation_category, 40)
        if "annual_income_range" in body.model_fields_set:
            user.annual_income_range = sanitize_text(body.annual_income_range, 40)

        user.updated_at = now
        session.commit()
        session.refresh(user)
        return {"user": sanitize_user(user)}
