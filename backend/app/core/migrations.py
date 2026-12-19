"""Explicit, reversible SQLite migrations for JanSahayak AI."""
from __future__ import annotations

import sys
from datetime import datetime, timezone

from sqlalchemy import Engine, create_engine, text

from .config import settings

MIGRATION_0001 = "0001_auth_and_app_ownership"
MIGRATION_0002 = "0002_user_sessions"


def _ensure_migration_table(conn) -> None:
    conn.execute(text(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version VARCHAR(64) PRIMARY KEY,
            applied_at VARCHAR(40) NOT NULL
        )
        """
    ))


def _table_exists(conn, table: str) -> bool:
    row = conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"),
        {"name": table},
    ).fetchone()
    return row is not None


def _column_names(conn, table: str) -> set[str]:
    rows = conn.execute(text(f'PRAGMA table_info("{table}")')).fetchall()
    return {r[1] for r in rows}


def applied_migrations(target_engine: Engine) -> list[str]:
    with target_engine.begin() as conn:
        _ensure_migration_table(conn)
        rows = conn.execute(
            text("SELECT version FROM schema_migrations ORDER BY version")
        ).fetchall()
        return [r[0] for r in rows]


def upgrade(target_engine: Engine) -> list[str]:
    """Apply pending schema migrations safely and idempotently."""
    applied_now: list[str] = []
    with target_engine.begin() as conn:
        _ensure_migration_table(conn)
        done = {
            r[0] for r in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        }

        if not _table_exists(conn, "agent_logs"):
            conn.execute(text(
                """
                CREATE TABLE agent_logs (
                    id INTEGER NOT NULL PRIMARY KEY,
                    run_id VARCHAR(36) NOT NULL,
                    agent VARCHAR(40) NOT NULL,
                    status VARCHAR(20) NOT NULL,
                    created_at DATETIME NOT NULL
                )
                """
            ))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_agent_logs_run_id ON agent_logs (run_id)"))

        if not _table_exists(conn, "applications"):
            conn.execute(text(
                """
                CREATE TABLE applications (
                    id INTEGER NOT NULL PRIMARY KEY,
                    application_id VARCHAR(24) NOT NULL,
                    scheme_id VARCHAR(160) NOT NULL,
                    scheme_name VARCHAR(300) NOT NULL,
                    scheme_level VARCHAR(40) NOT NULL,
                    scheme_state VARCHAR(80) NOT NULL,
                    eligibility_status VARCHAR(30) NOT NULL,
                    official_apply_url VARCHAR(500),
                    myscheme_url VARCHAR(500),
                    status VARCHAR(30) NOT NULL,
                    applicant_name VARCHAR(120) NOT NULL,
                    form_data_json TEXT NOT NULL,
                    uploaded_docs_json TEXT NOT NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            ))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_applications_application_id "
                "ON applications (application_id)"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_applications_scheme_id ON applications (scheme_id)"
            ))

        if MIGRATION_0001 not in done:
            conn.execute(text(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER NOT NULL PRIMARY KEY,
                    full_name VARCHAR(120) NOT NULL,
                    email VARCHAR(255),
                    mobile_number VARCHAR(15),
                    password_hash VARCHAR(255) NOT NULL,
                    preferred_language VARCHAR(8) NOT NULL DEFAULT 'en',
                    age INTEGER,
                    gender VARCHAR(20),
                    state VARCHAR(60),
                    district VARCHAR(60),
                    occupation_category VARCHAR(40),
                    annual_income_range VARCHAR(40),
                    is_active BOOLEAN NOT NULL DEFAULT 1,
                    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
                    locked_until DATETIME,
                    token_version INTEGER NOT NULL DEFAULT 1,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            ))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_mobile_number ON users (mobile_number)"
            ))

            conn.execute(text(
                """
                CREATE TABLE IF NOT EXISTS password_reset_tokens (
                    id INTEGER NOT NULL PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    token_hash VARCHAR(64) NOT NULL,
                    expires_at DATETIME NOT NULL,
                    used_at DATETIME,
                    created_at DATETIME NOT NULL
                )
                """
            ))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_password_reset_tokens_token_hash "
                "ON password_reset_tokens (token_hash)"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_password_reset_tokens_user_id "
                "ON password_reset_tokens (user_id)"
            ))

            if "user_id" not in _column_names(conn, "applications"):
                conn.execute(text(
                    "ALTER TABLE applications ADD COLUMN user_id INTEGER REFERENCES users(id)"
                ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_applications_user_id ON applications (user_id)"
            ))

            conn.execute(
                text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, :ts)"),
                {"v": MIGRATION_0001, "ts": datetime.now(timezone.utc).isoformat()},
            )
            applied_now.append(MIGRATION_0001)

        if MIGRATION_0002 not in done:
            conn.execute(text(
                """
                CREATE TABLE IF NOT EXISTS user_sessions (
                    id INTEGER NOT NULL PRIMARY KEY,
                    jti VARCHAR(64) NOT NULL,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    expires_at DATETIME NOT NULL,
                    created_at DATETIME NOT NULL
                )
                """
            ))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_user_sessions_jti ON user_sessions (jti)"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_user_sessions_user_id ON user_sessions (user_id)"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_user_sessions_expires_at ON user_sessions (expires_at)"
            ))
            conn.execute(
                text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, :ts)"),
                {"v": MIGRATION_0002, "ts": datetime.now(timezone.utc).isoformat()},
            )
            applied_now.append(MIGRATION_0002)
    return applied_now


def downgrade(target_engine: Engine) -> list[str]:
    """Revert the latest applied migration cleanly while preserving existing data."""
    reverted: list[str] = []
    with target_engine.begin() as conn:
        _ensure_migration_table(conn)
        done = {
            r[0] for r in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        }
        if MIGRATION_0002 in done:
            conn.execute(text("DROP INDEX IF EXISTS ix_user_sessions_expires_at"))
            conn.execute(text("DROP INDEX IF EXISTS ix_user_sessions_user_id"))
            conn.execute(text("DROP INDEX IF EXISTS ix_user_sessions_jti"))
            conn.execute(text("DROP TABLE IF EXISTS user_sessions"))
            conn.execute(
                text("DELETE FROM schema_migrations WHERE version = :v"),
                {"v": MIGRATION_0002},
            )
            reverted.append(MIGRATION_0002)
            return reverted

        if MIGRATION_0001 not in done:
            return reverted

        conn.execute(text("DROP TABLE IF EXISTS password_reset_tokens"))

        if _table_exists(conn, "applications") and "user_id" in _column_names(conn, "applications"):
            conn.execute(text("DROP INDEX IF EXISTS ix_applications_user_id"))
            conn.execute(text(
                """
                CREATE TABLE applications_rollback (
                    id INTEGER NOT NULL PRIMARY KEY,
                    application_id VARCHAR(24) NOT NULL,
                    scheme_id VARCHAR(160) NOT NULL,
                    scheme_name VARCHAR(300) NOT NULL,
                    scheme_level VARCHAR(40) NOT NULL,
                    scheme_state VARCHAR(80) NOT NULL,
                    eligibility_status VARCHAR(30) NOT NULL,
                    official_apply_url VARCHAR(500),
                    myscheme_url VARCHAR(500),
                    status VARCHAR(30) NOT NULL,
                    applicant_name VARCHAR(120) NOT NULL,
                    form_data_json TEXT NOT NULL,
                    uploaded_docs_json TEXT NOT NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            ))
            conn.execute(text(
                """
                INSERT INTO applications_rollback (
                    id, application_id, scheme_id, scheme_name, scheme_level,
                    scheme_state, eligibility_status, official_apply_url, myscheme_url,
                    status, applicant_name, form_data_json, uploaded_docs_json,
                    created_at, updated_at
                )
                SELECT
                    id, application_id, scheme_id, scheme_name, scheme_level,
                    scheme_state, eligibility_status, official_apply_url, myscheme_url,
                    status, applicant_name, form_data_json, uploaded_docs_json,
                    created_at, updated_at
                FROM applications
                """
            ))
            conn.execute(text("DROP TABLE applications"))
            conn.execute(text("ALTER TABLE applications_rollback RENAME TO applications"))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_applications_application_id "
                "ON applications (application_id)"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_applications_scheme_id ON applications (scheme_id)"
            ))

        conn.execute(text("DROP TABLE IF EXISTS users"))
        conn.execute(
            text("DELETE FROM schema_migrations WHERE version = :v"),
            {"v": MIGRATION_0001},
        )
        reverted.append(MIGRATION_0001)
    return reverted


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    eng = create_engine(settings.database_url, connect_args={"check_same_thread": False})
    if action == "upgrade":
        print("Applied:", upgrade(eng))
    elif action == "downgrade":
        print("Reverted:", downgrade(eng))
    elif action == "status":
        print("Applied migrations:", applied_migrations(eng))
    else:
        raise SystemExit(f"Unknown action: {action}. Use upgrade|downgrade|status.")
