"""Admin API routes — all protected by backend role check + CSRF on mutations."""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..catalog import (
    get_catalog_facets,
    invalidate_scheme_cache,
    load_admin_schemes,
    load_base_schemes,
)
from ..core.database import (
    Announcement,
    ApplicationRecord,
    DocumentRecord,
    SchemeOverride,
    User,
    UserSession,
    _serialize_application,
    engine,
    sanitize_user,
    serialize_announcement,
    serialize_document,
)
from ..core.security import sanitize_text
from ..schemas import (
    AdminSchemePayload,
    AnnouncementPayload,
    ApplicationStatusUpdate,
    DocumentReviewUpdate,
    SchemeVisibilityUpdate,
    UserBlockUpdate,
)
from .auth import require_admin

admin_router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])

APP_STATUSES = ["Submitted", "Under Review", "Approved", "Rejected"]
DOC_STATUSES = ["Pending", "Verified", "Rejected"]


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return (slug or "scheme")[:120]


def _public_admin_scheme(scheme: dict) -> dict:
    meta = scheme.get("_admin") or {}
    return {
        "id": scheme["id"],
        "name": scheme.get("name", ""),
        "level": scheme.get("level", "State"),
        "state": scheme.get("state", "All India"),
        "category": scheme.get("category", "other"),
        "summary": scheme.get("summary", ""),
        "benefit": scheme.get("benefit", ""),
        "official_url": scheme.get("official_url"),
        "apply_url": scheme.get("apply_url"),
        "source_document": scheme.get("source_document", "admin-entry"),
        "verification_status": scheme.get(
            "verification_status",
            "demo" if scheme.get("demo") else "needs_verification",
        ),
        "documents": scheme.get("documents", []),
        "steps": scheme.get("steps", []),
        "eligibility_text": (scheme.get("source_meta") or {}).get("eligibility_text", ""),
        "is_hidden": bool(meta.get("is_hidden", False)),
        "is_deleted": bool(meta.get("is_deleted", False)),
        "is_custom": bool(meta.get("is_custom", False)),
        "view_count": int(meta.get("view_count", 0)),
    }


def _build_scheme_override_dict(scheme_id: str, body: AdminSchemePayload) -> dict:
    summary = body.summary.strip()
    benefit = (body.benefit or "").strip()
    elig = (body.eligibility_text or "").strip()
    page_text = "\n".join(p for p in (body.name.strip(), summary, benefit, elig) if p)
    return {
        "id": scheme_id,
        "slug": scheme_id,
        "name": body.name.strip(),
        "level": body.level,
        "state": body.state.strip(),
        "category": body.category.strip(),
        "categories": [body.category.strip()],
        "summary": summary,
        "benefit": benefit,
        "official_url": (body.official_url or "").strip() or None,
        "apply_url": (body.apply_url or "").strip() or None,
        "source_document": (body.source_document or "admin-entry").strip(),
        "verification_status": body.verification_status,
        "documents": [d.model_dump() for d in body.documents],
        "steps": [s.model_dump() for s in body.steps],
        "source_meta": {"eligibility_text": elig} if elig else {},
        "pages": [{"page": 1, "text": page_text}] if page_text else [],
    }


# ---------------------------------------------------------------------------
# 1. Dashboard
# ---------------------------------------------------------------------------


@admin_router.get("/dashboard")
def admin_dashboard():
    all_schemes = load_admin_schemes(include_deleted=False)
    active_schemes = [s for s in all_schemes if not (s.get("_admin") or {}).get("is_hidden")]
    hidden_schemes = [s for s in all_schemes if (s.get("_admin") or {}).get("is_hidden")]
    custom_schemes = [s for s in all_schemes if (s.get("_admin") or {}).get("is_custom")]

    with Session(engine) as session:
        total_users = int(session.scalar(select(func.count(User.id))) or 0)
        blocked_users = int(
            session.scalar(select(func.count(User.id)).where(User.is_active.is_(False))) or 0
        )
        total_applications = int(session.scalar(select(func.count(ApplicationRecord.id))) or 0)
        total_documents = int(session.scalar(select(func.count(DocumentRecord.id))) or 0)
        active_announcements = int(
            session.scalar(
                select(func.count(Announcement.id)).where(Announcement.is_active.is_(True))
            )
            or 0
        )

        app_counts_raw = dict(
            session.execute(
                select(ApplicationRecord.status, func.count(ApplicationRecord.id)).group_by(
                    ApplicationRecord.status
                )
            ).all()
        )
        doc_counts_raw = dict(
            session.execute(
                select(DocumentRecord.status, func.count(DocumentRecord.id)).group_by(
                    DocumentRecord.status
                )
            ).all()
        )

        recent_apps_rows = session.scalars(
            select(ApplicationRecord).order_by(ApplicationRecord.id.desc()).limit(5)
        ).all()

        top_views_rows = session.scalars(
            select(SchemeOverride)
            .where(SchemeOverride.view_count > 0, SchemeOverride.is_deleted.is_(False))
            .order_by(SchemeOverride.view_count.desc())
            .limit(8)
        ).all()

    scheme_map = {s["id"]: s for s in all_schemes}
    most_viewed = []
    for ov in top_views_rows:
        s = scheme_map.get(ov.scheme_id)
        if not s:
            continue
        most_viewed.append({
            "scheme_id": ov.scheme_id,
            "name": s.get("name", ov.scheme_id),
            "category": s.get("category", "other"),
            "state": s.get("state", "All India"),
            "view_count": int(ov.view_count or 0),
        })

    return {
        "totals": {
            "users": total_users,
            "active_users": total_users - blocked_users,
            "blocked_users": blocked_users,
            "schemes": len(active_schemes),
            "hidden_schemes": len(hidden_schemes),
            "custom_schemes": len(custom_schemes),
            "applications": total_applications,
            "documents": total_documents,
            "pending_documents": int(doc_counts_raw.get("Pending", 0)),
            "active_announcements": active_announcements,
        },
        "applications_by_status": [
            {"status": status, "count": int(app_counts_raw.get(status, 0))}
            for status in APP_STATUSES
        ],
        "documents_by_status": [
            {"status": status, "count": int(doc_counts_raw.get(status, 0))}
            for status in DOC_STATUSES
        ],
        "most_viewed_schemes": most_viewed,
        "recent_applications": [_serialize_application(r) for r in recent_apps_rows],
    }


# ---------------------------------------------------------------------------
# 2. Schemes management
# ---------------------------------------------------------------------------


@admin_router.get("/schemes")
def admin_list_schemes(
    q: str | None = None,
    category: str | None = None,
    state: str | None = None,
    level: str | None = None,
    visibility: str = Query(default="all", pattern="^(all|active|hidden)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    needle = (q or "").strip().lower()
    schemes = load_admin_schemes(include_deleted=False)
    filtered = []
    for s in schemes:
        meta = s.get("_admin") or {}
        is_hidden = bool(meta.get("is_hidden", False))
        if visibility == "active" and is_hidden:
            continue
        if visibility == "hidden" and not is_hidden:
            continue
        if category and s.get("category") != category:
            continue
        if state and s.get("state") != state:
            continue
        if level and s.get("level") != level:
            continue
        if needle:
            haystack = " ".join(
                str(x)
                for x in (
                    s.get("id", ""),
                    s.get("name", ""),
                    s.get("summary", ""),
                    s.get("state", ""),
                    s.get("category", ""),
                )
            ).lower()
            if not all(word in haystack for word in needle.split()):
                continue
        filtered.append(s)

    total = len(filtered)
    total_pages = max(1, math.ceil(total / page_size))
    safe_page = min(page, total_pages)
    start = (safe_page - 1) * page_size
    return {
        "items": [_public_admin_scheme(s) for s in filtered[start : start + page_size]],
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "facets": get_catalog_facets(),
    }


@admin_router.post("/schemes", status_code=201)
def admin_create_scheme(
    body: AdminSchemePayload,
    current_admin: dict = Depends(require_admin),
):
    base_id = _slugify(body.id or body.name)
    now = datetime.now(timezone.utc)
    existing_ids = set(load_base_schemes().keys())

    with Session(engine) as session:
        scheme_id = base_id
        suffix = 1
        while scheme_id in existing_ids or session.get(SchemeOverride, scheme_id) is not None:
            suffix += 1
            scheme_id = f"{base_id}-{suffix}"

        override_dict = _build_scheme_override_dict(scheme_id, body)
        row = SchemeOverride(
            scheme_id=scheme_id,
            action="add",
            is_hidden=False,
            is_deleted=False,
            override_json=json.dumps(override_dict, ensure_ascii=False),
            view_count=0,
            updated_by=current_admin["id"],
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        session.commit()

    invalidate_scheme_cache()
    return _public_admin_scheme({
        **override_dict,
        "_admin": {"is_hidden": False, "is_deleted": False, "is_custom": True, "view_count": 0},
    })


@admin_router.put("/schemes/{scheme_id}")
def admin_update_scheme(
    scheme_id: str,
    body: AdminSchemePayload,
    current_admin: dict = Depends(require_admin),
):
    base_schemes = load_base_schemes()
    now = datetime.now(timezone.utc)
    override_dict = _build_scheme_override_dict(scheme_id, body)

    with Session(engine) as session:
        row = session.get(SchemeOverride, scheme_id)
        if row is None and scheme_id not in base_schemes:
            raise HTTPException(404, "Scheme not found")
        if row is None:
            row = SchemeOverride(
                scheme_id=scheme_id,
                action="edit",
                is_hidden=False,
                is_deleted=False,
                override_json=json.dumps(override_dict, ensure_ascii=False),
                view_count=0,
                updated_by=current_admin["id"],
                created_at=now,
                updated_at=now,
            )
            session.add(row)
        else:
            if row.is_deleted:
                raise HTTPException(404, "Scheme not found")
            row.action = "add" if scheme_id not in base_schemes else "edit"
            row.override_json = json.dumps(override_dict, ensure_ascii=False)
            row.updated_by = current_admin["id"]
            row.updated_at = now
        session.commit()
        meta = {
            "is_hidden": bool(row.is_hidden),
            "is_deleted": False,
            "is_custom": scheme_id not in base_schemes,
            "view_count": int(row.view_count or 0),
        }

    invalidate_scheme_cache()
    return _public_admin_scheme({**override_dict, "_admin": meta})


@admin_router.patch("/schemes/{scheme_id}/visibility")
def admin_toggle_scheme_visibility(
    scheme_id: str,
    body: SchemeVisibilityUpdate,
    current_admin: dict = Depends(require_admin),
):
    base_schemes = load_base_schemes()
    now = datetime.now(timezone.utc)

    with Session(engine) as session:
        row = session.get(SchemeOverride, scheme_id)
        if row is None and scheme_id not in base_schemes:
            raise HTTPException(404, "Scheme not found")
        if row is None:
            row = SchemeOverride(
                scheme_id=scheme_id,
                action="hide" if body.is_hidden else "edit",
                is_hidden=body.is_hidden,
                is_deleted=False,
                override_json=None,
                view_count=0,
                updated_by=current_admin["id"],
                created_at=now,
                updated_at=now,
            )
            session.add(row)
        else:
            if row.is_deleted:
                raise HTTPException(404, "Scheme not found")
            row.is_hidden = body.is_hidden
            row.updated_by = current_admin["id"]
            row.updated_at = now
        session.commit()

    invalidate_scheme_cache()
    return {"scheme_id": scheme_id, "is_hidden": body.is_hidden}


@admin_router.delete("/schemes/{scheme_id}")
def admin_delete_scheme(
    scheme_id: str,
    current_admin: dict = Depends(require_admin),
):
    """Soft-delete scheme so it vanishes from public catalog & RAG while old applications stay readable."""
    base_schemes = load_base_schemes()
    now = datetime.now(timezone.utc)

    with Session(engine) as session:
        row = session.get(SchemeOverride, scheme_id)
        if row is None and scheme_id not in base_schemes:
            raise HTTPException(404, "Scheme not found")
        if row is None:
            row = SchemeOverride(
                scheme_id=scheme_id,
                action="delete",
                is_hidden=True,
                is_deleted=True,
                override_json=None,
                view_count=0,
                updated_by=current_admin["id"],
                created_at=now,
                updated_at=now,
            )
            session.add(row)
        else:
            row.action = "delete"
            row.is_hidden = True
            row.is_deleted = True
            row.updated_by = current_admin["id"]
            row.updated_at = now
        session.commit()

    invalidate_scheme_cache()
    return {"status": "deleted", "scheme_id": scheme_id}


# ---------------------------------------------------------------------------
# 3. Users management
# ---------------------------------------------------------------------------


@admin_router.get("/users")
def admin_list_users(q: str | None = None):
    needle = (q or "").strip().lower()
    with Session(engine) as session:
        rows = session.scalars(select(User).order_by(User.id.desc())).all()
        app_counts = dict(
            session.execute(
                select(ApplicationRecord.user_id, func.count(ApplicationRecord.id))
                .where(ApplicationRecord.user_id.is_not(None))
                .group_by(ApplicationRecord.user_id)
            ).all()
        )
        doc_counts = dict(
            session.execute(
                select(DocumentRecord.user_id, func.count(DocumentRecord.id)).group_by(
                    DocumentRecord.user_id
                )
            ).all()
        )

    items = []
    for u in rows:
        if needle:
            haystack = f"{u.full_name} {u.email or ''} {u.mobile_number or ''} {u.state or ''}".lower()
            if needle not in haystack:
                continue
        data = sanitize_user(u)
        data["applications_count"] = int(app_counts.get(u.id, 0))
        data["documents_count"] = int(doc_counts.get(u.id, 0))
        items.append(data)
    return items


@admin_router.get("/users/{user_id}")
def admin_get_user(user_id: int):
    with Session(engine) as session:
        user = session.get(User, user_id)
        if not user:
            raise HTTPException(404, "User not found")
        apps = session.scalars(
            select(ApplicationRecord)
            .where(ApplicationRecord.user_id == user_id)
            .order_by(ApplicationRecord.id.desc())
        ).all()
        docs = session.scalars(
            select(DocumentRecord)
            .where(DocumentRecord.user_id == user_id)
            .order_by(DocumentRecord.id.desc())
        ).all()
        return {
            "user": sanitize_user(user),
            "applications": [_serialize_application(a) for a in apps],
            "documents": [serialize_document(d) for d in docs],
        }


@admin_router.patch("/users/{user_id}/block")
def admin_set_user_active(
    user_id: int,
    body: UserBlockUpdate,
    current_admin: dict = Depends(require_admin),
):
    if user_id == current_admin["id"] and not body.is_active:
        raise HTTPException(400, "You cannot block your own admin account")

    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        user = session.get(User, user_id)
        if not user:
            raise HTTPException(404, "User not found")
        user.is_active = body.is_active
        user.updated_at = now
        if not body.is_active:
            user.token_version += 1
            session.execute(delete(UserSession).where(UserSession.user_id == user_id))
        session.commit()
        session.refresh(user)
        return sanitize_user(user)


# ---------------------------------------------------------------------------
# 4. Applications management
# ---------------------------------------------------------------------------


@admin_router.get("/applications")
def admin_list_applications(
    q: str | None = None,
    status: str | None = None,
):
    needle = (q or "").strip().lower()
    with Session(engine) as session:
        rows = session.scalars(
            select(ApplicationRecord).order_by(ApplicationRecord.id.desc())
        ).all()
        user_ids = {r.user_id for r in rows if r.user_id is not None}
        users_by_id = (
            {u.id: u for u in session.scalars(select(User).where(User.id.in_(user_ids))).all()}
            if user_ids
            else {}
        )

    items = []
    for r in rows:
        if status and r.status != status:
            continue
        owner = users_by_id.get(r.user_id) if r.user_id else None
        if needle:
            haystack = (
                f"{r.application_id} {r.scheme_name} {r.applicant_name} "
                f"{owner.full_name if owner else ''} {owner.email if owner and owner.email else ''}"
            ).lower()
            if needle not in haystack:
                continue
        item = _serialize_application(r)
        item["user_id"] = r.user_id
        item["user_name"] = owner.full_name if owner else r.applicant_name
        item["user_contact"] = (
            (owner.email or owner.mobile_number) if owner else None
        )
        items.append(item)
    return items


@admin_router.patch("/applications/{application_id}")
def admin_update_application(
    application_id: str,
    body: ApplicationStatusUpdate,
):
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        row = session.scalar(
            select(ApplicationRecord).where(ApplicationRecord.application_id == application_id)
        )
        if not row:
            raise HTTPException(404, "Application not found")
        row.status = body.status
        if body.admin_remark is not None:
            row.admin_remark = sanitize_text(body.admin_remark, 1000)
        row.reviewed_at = now
        row.updated_at = now
        session.commit()
        session.refresh(row)
        return _serialize_application(row)


# ---------------------------------------------------------------------------
# 5. Documents review
# ---------------------------------------------------------------------------


@admin_router.get("/documents")
def admin_list_documents(
    q: str | None = None,
    status: str | None = None,
):
    needle = (q or "").strip().lower()
    with Session(engine) as session:
        rows = session.scalars(select(DocumentRecord).order_by(DocumentRecord.id.desc())).all()
        user_ids = {r.user_id for r in rows}
        users_by_id = (
            {u.id: u for u in session.scalars(select(User).where(User.id.in_(user_ids))).all()}
            if user_ids
            else {}
        )

    items = []
    for r in rows:
        if status and r.status != status:
            continue
        owner = users_by_id.get(r.user_id)
        if needle:
            haystack = (
                f"{r.doc_label} {r.original_filename} {r.scheme_id or ''} "
                f"{owner.full_name if owner else ''} {owner.email if owner and owner.email else ''}"
            ).lower()
            if needle not in haystack:
                continue
        item = serialize_document(r)
        item["user_name"] = owner.full_name if owner else "Unknown"
        item["user_contact"] = (owner.email or owner.mobile_number) if owner else None
        items.append(item)
    return items


@admin_router.patch("/documents/{doc_id}")
def admin_review_document(
    doc_id: int,
    body: DocumentReviewUpdate,
    current_admin: dict = Depends(require_admin),
):
    if body.status == "Rejected" and not (body.review_reason or "").strip():
        raise HTTPException(422, "A reason is required when rejecting a document")

    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        row = session.get(DocumentRecord, doc_id)
        if not row:
            raise HTTPException(404, "Document not found")
        row.status = body.status
        row.review_reason = sanitize_text(body.review_reason, 500)
        row.reviewed_by = current_admin["id"]
        row.reviewed_at = now
        row.updated_at = now
        session.commit()
        session.refresh(row)
        return serialize_document(row)


# ---------------------------------------------------------------------------
# 6. Announcements (EN + TE)
# ---------------------------------------------------------------------------


@admin_router.get("/announcements")
def admin_list_announcements():
    with Session(engine) as session:
        rows = session.scalars(select(Announcement).order_by(Announcement.id.desc())).all()
        return [serialize_announcement(r) for r in rows]


@admin_router.post("/announcements", status_code=201)
def admin_create_announcement(
    body: AnnouncementPayload,
    current_admin: dict = Depends(require_admin),
):
    now = datetime.now(timezone.utc)
    row = Announcement(
        title_en=body.title_en.strip(),
        title_te=(body.title_te or "").strip() or None,
        body_en=body.body_en.strip(),
        body_te=(body.body_te or "").strip() or None,
        is_active=body.is_active,
        created_by=current_admin["id"],
        created_at=now,
        updated_at=now,
    )
    with Session(engine) as session:
        session.add(row)
        session.commit()
        session.refresh(row)
        return serialize_announcement(row)


@admin_router.put("/announcements/{announcement_id}")
def admin_update_announcement(
    announcement_id: int,
    body: AnnouncementPayload,
):
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        row = session.get(Announcement, announcement_id)
        if not row:
            raise HTTPException(404, "Announcement not found")
        row.title_en = body.title_en.strip()
        row.title_te = (body.title_te or "").strip() or None
        row.body_en = body.body_en.strip()
        row.body_te = (body.body_te or "").strip() or None
        row.is_active = body.is_active
        row.updated_at = now
        session.commit()
        session.refresh(row)
        return serialize_announcement(row)


@admin_router.delete("/announcements/{announcement_id}")
def admin_delete_announcement(announcement_id: int):
    with Session(engine) as session:
        row = session.get(Announcement, announcement_id)
        if not row:
            raise HTTPException(404, "Announcement not found")
        session.delete(row)
        session.commit()
    return {"status": "deleted", "id": announcement_id}
