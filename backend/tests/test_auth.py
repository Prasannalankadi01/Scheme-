from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import Settings, settings
from app.core.database import (
    ApplicationRecord,
    PasswordResetToken,
    User,
    UserSession,
    engine,
)
from app.core.migrations import (
    MIGRATION_0001,
    MIGRATION_0002,
    MIGRATION_0003,
    applied_migrations,
    downgrade,
    upgrade,
)
from app.main import app


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def _signup(
    client: TestClient,
    *,
    full_name: str = "Test Citizen",
    email: str | None = None,
    mobile_number: str | None = None,
    password: str = "StrongPass!123",
    confirm_password: str | None = None,
    preferred_language: str = "en",
):
    payload = {
        "full_name": full_name,
        "password": password,
        "confirm_password": password if confirm_password is None else confirm_password,
        "preferred_language": preferred_language,
    }
    if email is not None:
        payload["email"] = email
    if mobile_number is not None:
        payload["mobile_number"] = mobile_number
    return client.post("/api/auth/signup", json=payload)


def test_signup_validation_normalization_and_duplicates(client: TestClient):
    # Neither email nor mobile
    missing_contact = _signup(client, full_name="No Contact")
    assert missing_contact.status_code == 422

    # Password > 72 UTF-8 bytes rejected
    too_long = _signup(client, email="longpw@example.com", password="A" * 73 + "!1a")
    assert too_long.status_code == 422

    # Weak password rejected
    weak = _signup(client, email="weak@example.com", password="short")
    assert weak.status_code == 422

    # Password mismatch rejected
    mismatch = _signup(
        client,
        email="mismatch@example.com",
        password="StrongPass!123",
        confirm_password="DifferentPass!123",
    )
    assert mismatch.status_code == 422

    # Valid mobile signup with +91 and spaces normalized
    r1 = _signup(client, mobile_number="+91 98111 22334", preferred_language="te")
    assert r1.status_code == 201, r1.text
    body1 = r1.json()
    assert body1["user"]["mobile_number"] == "9811122334"
    assert body1["user"]["preferred_language"] == "te"
    assert "csrf_token" in body1 and body1["csrf_token"]
    for secret_key in ("password_hash", "token_version", "failed_login_attempts", "locked_until"):
        assert secret_key not in body1["user"]

    # Cookies set properly
    assert security.SESSION_COOKIE in r1.cookies
    assert security.CSRF_COOKIE in r1.cookies
    set_cookie_headers = r1.headers.get_list("set-cookie")
    session_cookie_header = next(h for h in set_cookie_headers if h.startswith(f"{security.SESSION_COOKIE}="))
    assert "httponly" in session_cookie_header.lower()

    # Duplicate normalized mobile rejected
    dup_mobile = _signup(client, mobile_number="09811122334")
    assert dup_mobile.status_code == 409

    # Valid email signup (case-insensitive uniqueness)
    r2 = _signup(client, email="Citizen.One@Example.com")
    assert r2.status_code == 201, r2.text
    assert r2.json()["user"]["email"] == "citizen.one@example.com"

    dup_email = _signup(client, email="CITIZEN.ONE@example.com")
    assert dup_email.status_code == 409


def test_login_generic_errors_dummy_bcrypt_and_lockout(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    r = _signup(client, email="locktest@example.com", password="StrongPass!123")
    assert r.status_code == 201

    # Non-existent user runs dummy bcrypt check and returns generic 401
    dummy_calls = {"count": 0}
    real_dummy = security.verify_dummy_password

    def tracked_dummy() -> None:
        dummy_calls["count"] += 1
        real_dummy()

    monkeypatch.setattr("app.api.auth.verify_dummy_password", tracked_dummy)
    missing = client.post("/api/auth/login", json={"identifier": "nobody@example.com", "password": "StrongPass!123"})
    assert missing.status_code == 401
    assert dummy_calls["count"] == 1
    missing_detail = missing.json()["detail"]

    # Wrong password returns identical generic 401
    wrong = client.post("/api/auth/login", json={"identifier": "locktest@example.com", "password": "WrongPass!123"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == missing_detail

    # Trigger lockout after MAX_FAILED_ATTEMPTS
    security.reset_rate_limiter()
    for _ in range(security.MAX_FAILED_ATTEMPTS):
        security.reset_rate_limiter()
        resp = client.post("/api/auth/login", json={"identifier": "locktest@example.com", "password": "WrongPass!123"})
        assert resp.status_code == 401
        assert resp.json()["detail"] == missing_detail

    # Even with the CORRECT password while locked, returns same generic 401 (no 423)
    security.reset_rate_limiter()
    locked_correct = client.post(
        "/api/auth/login",
        json={"identifier": "locktest@example.com", "password": "StrongPass!123"},
    )
    assert locked_correct.status_code == 401
    assert locked_correct.json()["detail"] == missing_detail


def test_remember_me_session_and_csrf_binding(client: TestClient):
    r_a = _signup(client, email="csrf_a@example.com")
    assert r_a.status_code == 201
    csrf_a = r_a.json()["csrf_token"]
    cookie_a = r_a.cookies[security.SESSION_COOKIE]

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "csrf_a@example.com"
    assert me.json()["csrf_token"] == csrf_a

    # Missing CSRF header -> 403
    assert client.put("/api/profile", json={"full_name": "Changed Name"}).status_code == 403
    # Forged CSRF header -> 403
    assert client.put(
        "/api/profile",
        json={"full_name": "Changed Name"},
        headers={"X-CSRF-Token": "forged.token.sig"},
    ).status_code == 403

    # Sign up user B in separate client -> user B's CSRF token rejected for user A
    with TestClient(app) as client_b:
        r_b = _signup(client_b, email="csrf_b@example.com")
        assert r_b.status_code == 201
        csrf_b = r_b.json()["csrf_token"]

    assert client.put(
        "/api/profile",
        json={"full_name": "Changed Name"},
        headers={"X-CSRF-Token": csrf_b},
    ).status_code == 403

    # Valid CSRF succeeds
    ok = client.put(
        "/api/profile",
        json={"full_name": "Updated Citizen", "preferred_language": "hi", "state": "Andhra Pradesh"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["preferred_language"] == "hi"
    assert ok.json()["user"]["state"] == "Andhra Pradesh"

    # Logout clears session
    out = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_a})
    assert out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Remember me login returns valid token with longer exp than non-remember-me
    r_short = client.post("/api/auth/login", json={"identifier": "csrf_a@example.com", "password": "StrongPass!123", "remember_me": False})
    assert r_short.status_code == 200
    exp_short = security.decode_session_jwt(r_short.cookies[security.SESSION_COOKIE])["exp"]

    r_long = client.post("/api/auth/login", json={"identifier": "csrf_a@example.com", "password": "StrongPass!123", "remember_me": True})
    assert r_long.status_code == 200
    exp_long = security.decode_session_jwt(r_long.cookies[security.SESSION_COOKIE])["exp"]
    assert exp_long > exp_short + 24 * 3600
    assert cookie_a != r_long.cookies[security.SESSION_COOKIE]


def test_forgot_reset_and_change_password_invalidate_sessions(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    r = _signup(client, email="resetuser@example.com", password="OldPassword!123")
    assert r.status_code == 201
    old_session = r.cookies[security.SESSION_COOKIE]
    old_csrf = r.json()["csrf_token"]

    # Default EXPOSE_DEV_RESET_TOKEN is False -> no dev_reset_token in body
    fp_missing = client.post("/api/auth/forgot-password", json={"identifier": "doesnotexist@example.com"})
    fp_real_default = client.post("/api/auth/forgot-password", json={"identifier": "resetuser@example.com"})
    assert fp_missing.status_code == 200
    assert fp_real_default.status_code == 200
    assert fp_missing.json() == fp_real_default.json()
    assert "dev_reset_token" not in fp_real_default.json()

    # Even if expose_dev_reset_token=True, when env=="production" token must NOT be returned
    monkeypatch.setattr(settings, "expose_dev_reset_token", True)
    monkeypatch.setattr(settings, "env", "production")
    fp_prod = client.post("/api/auth/forgot-password", json={"identifier": "resetuser@example.com"})
    assert fp_prod.status_code == 200
    assert "dev_reset_token" not in fp_prod.json()

    # In non-production with expose_dev_reset_token=True, dev_reset_token IS returned
    monkeypatch.setattr(settings, "env", "development")
    fp_dev = client.post("/api/auth/forgot-password", json={"identifier": "resetuser@example.com"})
    assert fp_dev.status_code == 200
    raw_token = fp_dev.json()["dev_reset_token"]
    assert raw_token

    # Reset password -> unlocks/updates password and invalidates old session
    res = client.post(
        "/api/auth/reset-password",
        json={"token": raw_token, "new_password": "NewPassword!456", "confirm_password": "NewPassword!456"},
    )
    assert res.status_code == 200

    # Reusing the same token must fail
    reuse = client.post(
        "/api/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherPass!789", "confirm_password": "AnotherPass!789"},
    )
    assert reuse.status_code == 400

    # Old session issued before reset is now rejected
    client.cookies.set(security.SESSION_COOKIE, old_session)
    assert client.get("/api/auth/me").status_code == 401

    # Expired token test
    fp_dev2 = client.post("/api/auth/forgot-password", json={"identifier": "resetuser@example.com"})
    exp_token = fp_dev2.json()["dev_reset_token"]
    with Session(engine) as db:
        row = db.query(PasswordResetToken).order_by(PasswordResetToken.id.desc()).first()
        assert row is not None
        row.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
        db.commit()
    expired_resp = client.post(
        "/api/auth/reset-password",
        json={"token": exp_token, "new_password": "AnotherPass!789", "confirm_password": "AnotherPass!789"},
    )
    assert expired_resp.status_code == 400

    # Login with new password, then change password -> old session invalidated
    login_resp = client.post(
        "/api/auth/login",
        json={"identifier": "resetuser@example.com", "password": "NewPassword!456"},
    )
    assert login_resp.status_code == 200
    pre_change_cookie = login_resp.cookies[security.SESSION_COOKIE]
    csrf_now = login_resp.json()["csrf_token"]

    bad_cp = client.put(
        "/api/auth/change-password",
        json={"current_password": "WrongOld!1", "new_password": "ThirdPass!789", "confirm_password": "ThirdPass!789"},
        headers={"X-CSRF-Token": csrf_now},
    )
    assert bad_cp.status_code == 401

    good_cp = client.put(
        "/api/auth/change-password",
        json={"current_password": "NewPassword!456", "new_password": "ThirdPass!789", "confirm_password": "ThirdPass!789"},
        headers={"X-CSRF-Token": csrf_now},
    )
    assert good_cp.status_code == 200
    new_cookie = good_cp.cookies[security.SESSION_COOKIE]
    assert new_cookie != pre_change_cookie

    # Pre-change cookie is invalidated
    with TestClient(app) as stale_client:
        stale_client.cookies.set(security.SESSION_COOKIE, pre_change_cookie)
        assert stale_client.get("/api/auth/me").status_code == 401
        assert stale_client.get("/api/applications").status_code == 401
    _ = old_csrf


def test_rate_limiting_isolated(client: TestClient):
    _signup(client, email="ratelimit@example.com", password="StrongPass!123")
    security.reset_rate_limiter()

    statuses = []
    for _ in range(12):
        resp = client.post(
            "/api/auth/login",
            json={"identifier": "ratelimit@example.com", "password": "WrongPass!123"},
        )
        statuses.append(resp.status_code)
    assert 429 in statuses


def test_application_ownership_and_legacy_null_rows(client: TestClient):
    # User A creates an application
    r_a = _signup(client, email="owner_a@example.com")
    assert r_a.status_code == 201
    csrf_a = r_a.json()["csrf_token"]

    app_resp = client.post(
        "/api/applications",
        json={
            "scheme_id": "demo-student",
            "eligibility_status": "eligible",
            "form_data": {
                "full_name": "Owner A",
                "phone": "9876543210",
                "aadhaar": "123456789012",
                "age": 21,
                "state": "Andhra Pradesh",
                "annual_income": 50000,
            },
            "uploaded_docs": [{"id": "identity", "name": "ID Proof", "filename": "id.pdf"}],
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    assert app_resp.status_code == 201
    app_a_id = app_resp.json()["application_id"]

    # Insert a legacy row with user_id = NULL directly in SQLite
    legacy_id = "JS-2025-LEGACY"
    with Session(engine) as db:
        legacy = ApplicationRecord(
            application_id=legacy_id,
            user_id=None,
            scheme_id="demo-student",
            scheme_name="Legacy Scheme",
            scheme_level="Central",
            scheme_state="All",
            eligibility_status="needs_verification",
            status="Submitted",
            applicant_name="Legacy User",
            form_data_json='{"full_name": "Legacy User"}',
            uploaded_docs_json="[]",
        )
        db.add(legacy)
        db.commit()

    # User A sees own application, NOT legacy row
    list_a = client.get("/api/applications").json()
    assert any(x["application_id"] == app_a_id for x in list_a)
    assert all(x["application_id"] != legacy_id for x in list_a)

    # User A gets 403 on legacy row patch (status updates are admin-only) & 404 on pdf
    assert client.patch(
        f"/api/applications/{legacy_id}",
        json={"status": "Under Review"},
        headers={"X-CSRF-Token": csrf_a},
    ).status_code == 403
    assert client.get(f"/api/applications/{legacy_id}/pdf").status_code == 404

    # User B sees neither User A's app nor legacy row, gets 403 on PATCH & 404 on PDF
    with TestClient(app) as client_b:
        r_b = _signup(client_b, email="owner_b@example.com")
        assert r_b.status_code == 201
        csrf_b = r_b.json()["csrf_token"]

        assert client_b.get("/api/applications").json() == []
        assert client_b.patch(
            f"/api/applications/{app_a_id}",
            json={"status": "Approved"},
            headers={"X-CSRF-Token": csrf_b},
        ).status_code == 403
        assert client_b.get(f"/api/applications/{app_a_id}/pdf").status_code == 404
        assert client_b.get(f"/api/applications/{legacy_id}/pdf").status_code == 404

    # Verify legacy row is still preserved in database (not deleted)
    with Session(engine) as db:
        preserved = db.query(ApplicationRecord).filter(ApplicationRecord.application_id == legacy_id).first()
        assert preserved is not None
        assert preserved.user_id is None


def test_production_requires_jwt_secret():
    with pytest.raises(RuntimeError):
        Settings(env="production", jwt_secret="").validate_startup_security()

    Settings(env="production", jwt_secret="a-strong-production-secret-key").validate_startup_security()
    Settings(env="development", jwt_secret="").validate_startup_security()


def test_session_revocation_logout_multi_session_and_expiry(client: TestClient):
    r1 = _signup(client, email="multisess@example.com", password="StrongPass!123")
    assert r1.status_code == 201
    cookie1 = r1.cookies[security.SESSION_COOKIE]
    csrf1 = r1.json()["csrf_token"]
    assert client.get("/api/auth/me").status_code == 200

    # Independent second session
    with TestClient(app) as browser2, TestClient(app) as browser3:
        r2 = browser2.post(
            "/api/auth/login",
            json={"identifier": "multisess@example.com", "password": "StrongPass!123"},
        )
        assert r2.status_code == 200
        csrf2 = r2.json()["csrf_token"]
        assert browser2.get("/api/auth/me").status_code == 200

        # Logout session 1 only
        lo1 = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf1})
        assert lo1.status_code == 200

        # Replaying saved cookie1 fails with 401
        with TestClient(app) as replay1:
            replay1.cookies.set(security.SESSION_COOKIE, cookie1)
            assert replay1.get("/api/auth/me").status_code == 401

        # Independent session 2 remains valid
        assert browser2.get("/api/auth/me").status_code == 200

        # Create session 3, then change password on browser2 -> invalidates session 3, keeps browser2 logged in
        r3 = browser3.post(
            "/api/auth/login",
            json={"identifier": "multisess@example.com", "password": "StrongPass!123"},
        )
        assert r3.status_code == 200
        cookie3 = r3.cookies[security.SESSION_COOKIE]

        cp = browser2.put(
            "/api/auth/change-password",
            json={
                "current_password": "StrongPass!123",
                "new_password": "ChangedPass!456",
                "confirm_password": "ChangedPass!456",
            },
            headers={"X-CSRF-Token": csrf2},
        )
        assert cp.status_code == 200
        assert browser2.get("/api/auth/me").status_code == 200

        with TestClient(app) as replay3:
            replay3.cookies.set(security.SESSION_COOKIE, cookie3)
            assert replay3.get("/api/auth/me").status_code == 401

        # Expired session row rejected AND cleaned up from database
        new_cookie2 = cp.cookies[security.SESSION_COOKIE]
        new_jti2 = security.decode_session_jwt(new_cookie2)["jti"]
        stale_exp = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
        with Session(engine) as db:
            sess_row = db.scalar(select(UserSession).where(UserSession.jti == new_jti2))
            assert sess_row is not None
            sess_row.expires_at = stale_exp
            # Also insert an extra expired row to verify cleanup removes expired rows
            db.add(
                UserSession(
                    jti="expired-cleanup-test-jti",
                    user_id=sess_row.user_id,
                    expires_at=stale_exp,
                    created_at=stale_exp,
                )
            )
            db.commit()

        assert browser2.get("/api/auth/me").status_code == 401
        with Session(engine) as db:
            assert db.scalar(select(UserSession).where(UserSession.jti == new_jti2)) is None
            assert db.scalar(select(UserSession).where(UserSession.jti == "expired-cleanup-test-jti")) is None


def test_migrations_upgrade_downgrade_reupgrade(tmp_path):
    db_file = tmp_path / "mig_test.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    try:
        applied = upgrade(eng)
        assert applied == [MIGRATION_0001, MIGRATION_0002, MIGRATION_0003]
        assert applied_migrations(eng) == [MIGRATION_0001, MIGRATION_0002, MIGRATION_0003]

        # Downgrade reverts 0003_admin_panel first, preserving 0001 & 0002
        rev3 = downgrade(eng)
        assert rev3 == [MIGRATION_0003]
        assert applied_migrations(eng) == [MIGRATION_0001, MIGRATION_0002]

        # Downgrade reverts 0002_user_sessions next, preserving 0001
        rev2 = downgrade(eng)
        assert rev2 == [MIGRATION_0002]
        assert applied_migrations(eng) == [MIGRATION_0001]

        # Downgrade again reverts 0001_auth_and_app_ownership
        rev1 = downgrade(eng)
        assert rev1 == [MIGRATION_0001]
        assert applied_migrations(eng) == []

        # Re-upgrade restores all cleanly
        reup = upgrade(eng)
        assert reup == [MIGRATION_0001, MIGRATION_0002, MIGRATION_0003]
        assert applied_migrations(eng) == [MIGRATION_0001, MIGRATION_0002, MIGRATION_0003]
    finally:
        eng.dispose()
