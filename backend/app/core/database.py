"""SQLite storage for agent run logs, users, password reset tokens, and citizen applications."""
import json
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Engine,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    func,
    or_,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .config import settings
from .migrations import upgrade

engine = create_engine(settings.database_url, connect_args={"check_same_thread": False})


class Base(DeclarativeBase):
    pass


class AgentLog(Base):
    __tablename__ = "agent_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    agent: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    mobile_number: Mapped[str | None] = mapped_column(String(15), unique=True, index=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    preferred_language: Mapped[str] = mapped_column(String(8), default="en")
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(20), nullable=True)
    state: Mapped[str | None] = mapped_column(String(60), nullable=True)
    district: Mapped[str | None] = mapped_column(String(60), nullable=True)
    occupation_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    annual_income_range: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    token_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    jti: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )


class ApplicationRecord(Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    scheme_id: Mapped[str] = mapped_column(String(160), index=True)
    scheme_name: Mapped[str] = mapped_column(String(300))
    scheme_level: Mapped[str] = mapped_column(String(40))
    scheme_state: Mapped[str] = mapped_column(String(80))
    eligibility_status: Mapped[str] = mapped_column(String(30))
    official_apply_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    myscheme_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="Submitted")
    applicant_name: Mapped[str] = mapped_column(String(120))
    form_data_json: Mapped[str] = mapped_column(Text)
    uploaded_docs_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )


def sanitize_user(row: User) -> dict:
    """Serialize user profile without password hashes, lockout state, or token internals."""
    return {
        "id": row.id,
        "full_name": row.full_name,
        "email": row.email,
        "mobile_number": row.mobile_number,
        "preferred_language": row.preferred_language,
        "age": row.age,
        "gender": row.gender,
        "state": row.state,
        "district": row.district,
        "occupation_category": row.occupation_category,
        "annual_income_range": row.annual_income_range,
        "is_active": row.is_active,
        "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat(),
        "updated_at": row.updated_at.replace(tzinfo=timezone.utc).isoformat(),
    }


def _serialize_application(row: ApplicationRecord) -> dict:
    return {
        "application_id": row.application_id,
        "scheme_id": row.scheme_id,
        "scheme_name": row.scheme_name,
        "scheme_level": row.scheme_level,
        "scheme_state": row.scheme_state,
        "eligibility_status": row.eligibility_status,
        "official_apply_url": row.official_apply_url,
        "myscheme_url": row.myscheme_url,
        "status": row.status,
        "applicant_name": row.applicant_name,
        "form_data": json.loads(row.form_data_json or "{}"),
        "uploaded_docs": json.loads(row.uploaded_docs_json or "[]"),
        "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat(),
        "updated_at": row.updated_at.replace(tzinfo=timezone.utc).isoformat(),
    }


def init_db(target_engine: Engine | None = None) -> None:
    upgrade(target_engine or engine)


def log_event(run_id: str, agent: str, status: str) -> None:
    with Session(engine) as session:
        session.add(AgentLog(run_id=run_id, agent=agent, status=status))
        session.commit()


def find_user_by_identifier(
    session: Session, *, email: str | None = None, mobile_number: str | None = None
) -> User | None:
    filters = []
    if email:
        filters.append(User.email == email)
    if mobile_number:
        filters.append(User.mobile_number == mobile_number)
    if not filters:
        return None
    return session.scalar(select(User).where(or_(*filters)))


def create_application(payload: dict, user_id: int) -> dict:
    now = datetime.now(timezone.utc)
    year = now.year
    with Session(engine) as session:
        max_id = session.scalar(select(func.max(ApplicationRecord.id))) or 0
        seq = max_id + 1
        app_id = f"JS-{year}-{seq:04d}"
        while session.scalar(
            select(ApplicationRecord.id).where(ApplicationRecord.application_id == app_id)
        ) is not None:
            seq += 1
            app_id = f"JS-{year}-{seq:04d}"
        row = ApplicationRecord(
            application_id=app_id,
            user_id=user_id,
            scheme_id=payload["scheme_id"],
            scheme_name=payload["scheme_name"],
            scheme_level=payload["scheme_level"],
            scheme_state=payload["scheme_state"],
            eligibility_status=payload["eligibility_status"],
            official_apply_url=payload.get("official_apply_url"),
            myscheme_url=payload.get("myscheme_url"),
            status="Submitted",
            applicant_name=payload["applicant_name"],
            form_data_json=json.dumps(payload.get("form_data", {}), ensure_ascii=False),
            uploaded_docs_json=json.dumps(payload.get("uploaded_docs", []), ensure_ascii=False),
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _serialize_application(row)


def list_applications(user_id: int) -> list[dict]:
    """Return only applications owned by user_id; legacy NULL rows stay hidden."""
    with Session(engine) as session:
        rows = session.scalars(
            select(ApplicationRecord)
            .where(ApplicationRecord.user_id == user_id)
            .order_by(ApplicationRecord.id.desc())
        ).all()
        return [_serialize_application(r) for r in rows]


def get_application(application_id: str, user_id: int) -> dict | None:
    with Session(engine) as session:
        row = session.scalar(
            select(ApplicationRecord).where(
                ApplicationRecord.application_id == application_id,
                ApplicationRecord.user_id == user_id,
            )
        )
        return _serialize_application(row) if row else None


def update_application_status(application_id: str, status: str, user_id: int) -> dict | None:
    with Session(engine) as session:
        row = session.scalar(
            select(ApplicationRecord).where(
                ApplicationRecord.application_id == application_id,
                ApplicationRecord.user_id == user_id,
            )
        )
        if not row:
            return None
        row.status = status
        row.updated_at = datetime.now(timezone.utc)
        session.commit()
        session.refresh(row)
        return _serialize_application(row)
