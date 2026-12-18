"""SQLite storage for agent run logs and saved citizen applications."""
import json
from datetime import datetime, timezone

from sqlalchemy import DateTime, String, Text, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .config import settings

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


class ApplicationRecord(Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[str] = mapped_column(String(24), unique=True, index=True)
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


def init_db() -> None:
    Base.metadata.create_all(engine)


def log_event(run_id: str, agent: str, status: str) -> None:
    with Session(engine) as session:
        session.add(AgentLog(run_id=run_id, agent=agent, status=status))
        session.commit()


def create_application(payload: dict) -> dict:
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


def list_applications() -> list[dict]:
    with Session(engine) as session:
        rows = session.scalars(
            select(ApplicationRecord).order_by(ApplicationRecord.id.desc())
        ).all()
        return [_serialize_application(r) for r in rows]


def get_application(application_id: str) -> dict | None:
    with Session(engine) as session:
        row = session.scalar(
            select(ApplicationRecord).where(ApplicationRecord.application_id == application_id)
        )
        return _serialize_application(row) if row else None


def update_application_status(application_id: str, status: str) -> dict | None:
    with Session(engine) as session:
        row = session.scalar(
            select(ApplicationRecord).where(ApplicationRecord.application_id == application_id)
        )
        if not row:
            return None
        row.status = status
        row.updated_at = datetime.now(timezone.utc)
        session.commit()
        session.refresh(row)
        return _serialize_application(row)
