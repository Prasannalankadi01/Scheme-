"""CLI helper to create or promote the first JanSahayak AI admin account.

No credentials are hardcoded. Provide ADMIN_EMAIL / ADMIN_PASSWORD / ADMIN_NAME via
environment / .env, or enter them interactively when prompted.

Usage (from backend/):
    python -m app.core.create_admin
"""
from __future__ import annotations

import getpass
import os
import sys
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from .config import ROOT
from .database import User, engine, find_user_by_identifier, init_db
from .security import hash_password, normalize_email, sanitize_text, validate_password_policy


def _read_env_file() -> dict[str, str]:
    env_path = ROOT / ".env"
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def main() -> None:
    init_db(engine)
    file_env = _read_env_file()

    raw_email = (os.getenv("ADMIN_EMAIL") or file_env.get("ADMIN_EMAIL") or "").strip()
    raw_name = (os.getenv("ADMIN_NAME") or file_env.get("ADMIN_NAME") or "").strip()
    raw_password = os.getenv("ADMIN_PASSWORD") or file_env.get("ADMIN_PASSWORD") or ""

    if not raw_email:
        raw_email = input("Admin email: ").strip()
    try:
        email = normalize_email(raw_email)
    except ValueError as exc:
        sys.exit(f"Error: {exc}")

    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        existing = find_user_by_identifier(session, email=email)
        if existing:
            existing.role = "admin"
            existing.is_active = True
            existing.failed_login_attempts = 0
            existing.locked_until = None
            if raw_password:
                try:
                    validate_password_policy(raw_password)
                except ValueError as exc:
                    sys.exit(f"Error: {exc}")
                existing.password_hash = hash_password(raw_password)
                existing.token_version += 1
            existing.updated_at = now
            session.commit()
            print(f"Promoted existing user '{email}' (id={existing.id}) to admin.")
            return

        if not raw_name:
            raw_name = input("Admin full name: ").strip()
        full_name = sanitize_text(raw_name, 120)
        if not full_name or len(full_name) < 2:
            sys.exit("Error: Full name must be at least 2 characters.")

        if not raw_password:
            raw_password = getpass.getpass("Admin password (min 8 chars, letter + number): ")
            confirm = getpass.getpass("Confirm password: ")
            if raw_password != confirm:
                sys.exit("Error: Passwords do not match.")

        try:
            validate_password_policy(raw_password)
        except ValueError as exc:
            sys.exit(f"Error: {exc}")

        user = User(
            full_name=full_name,
            email=email,
            mobile_number=None,
            password_hash=hash_password(raw_password),
            preferred_language="en",
            is_active=True,
            role="admin",
            failed_login_attempts=0,
            token_version=1,
            created_at=now,
            updated_at=now,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        print(f"Created admin account '{email}' (id={user.id}).")


if __name__ == "__main__":
    main()
