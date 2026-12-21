import asyncio
import hashlib
import io
import json
import logging
import math
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..catalog import (
    get_catalog_facets,
    increment_scheme_view,
    load_attribution,
    load_schemes,
    localize_scheme,
)
from ..core.config import settings
from ..core.database import (
    Announcement,
    DocumentRecord,
    create_application,
    engine,
    get_application,
    list_applications,
    log_event,
    serialize_document,
)
from ..core.pdf import build_application_pdf
from ..eligibility.engine import evaluate
from ..graph.llm import get_fallback_llms, get_llm
from ..graph.workflow import LANGUAGE_NAMES, agent_graph
from ..schemas import (
    ApplicationCreate,
    ApplicationStatusUpdate,
    AssistantRequest,
    EligibilityRequest,
    LangCode,
    TranslateRequest,
)
from .auth import require_user

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)


def public(scheme: dict, *, compact: bool = False) -> dict:
    excluded = {"pages", "source_meta", "description", "benefits_full"} if compact else {"pages"}
    data = {k: v for k, v in scheme.items() if k not in excluded}
    data.setdefault(
        "verification_status",
        "demo" if scheme.get("demo") else "needs_verification",
    )
    return data


def get_or_404(scheme_id: str) -> dict:
    scheme = load_schemes().get(scheme_id)
    if not scheme:
        raise HTTPException(404, "Scheme not found")
    return scheme


def _verification_status(scheme: dict) -> str:
    return scheme.get("verification_status", "demo" if scheme.get("demo") else "needs_verification")


def _matches_query(scheme: dict, needles: list[str], lang: str = "en") -> bool:
    searchable_schemes = [scheme]
    if lang != "en":
        searchable_schemes.append(localize_scheme(scheme, lang))

    haystack_parts = []
    for searchable_scheme in searchable_schemes:
        meta = searchable_scheme.get("source_meta") or {}
        haystack_parts.extend((
            searchable_scheme.get("name", ""),
            searchable_scheme.get("slug", ""),
            searchable_scheme.get("summary", ""),
            searchable_scheme.get("state", ""),
            searchable_scheme.get("category", ""),
            " ".join(searchable_scheme.get("categories", [])),
            meta.get("ministry") or "",
            meta.get("department") or "",
        ))
    haystack = " ".join(str(part) for part in haystack_parts).lower()
    return any(all(word in haystack for word in needle.split()) for needle in needles)


def _filter_schemes(
    q: str | None = None,
    state: str | None = None,
    category: str | None = None,
    level: str | None = None,
    verification_status: str | None = None,
    lang: str = "en",
    q_native: str | None = None,
    include_central: bool = False,
) -> list[dict]:
    needles = [value.strip().lower() for value in (q, q_native) if value and value.strip()]
    return [
        s for s in load_schemes().values()
        if (
            not state
            or s["state"] == state
            or (include_central and (s["level"] == "Central" or s["state"] == "All India"))
        )
        and (not category or s["category"] == category)
        and (not level or s["level"] == level)
        and (not verification_status or _verification_status(s) == verification_status)
        and (not needles or _matches_query(s, needles, lang))
    ]


@router.get("/health")
def health():
    return {
        "status": "ok",
        "mode": "gemini" if settings.llm_enabled else "demo",
        "schemes": len(load_schemes()),
        "demo_mode": settings.use_demo_catalog,
    }


@router.get("/attribution")
def attribution():
    return load_attribution()


@router.get("/schemes")
def list_schemes(
    q: str | None = None,
    q_native: str | None = None,
    state: str | None = None,
    category: str | None = None,
    level: str | None = None,
    verification_status: str | None = None,
    lang: LangCode = "en",
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    matched = _filter_schemes(q, state, category, level, verification_status, lang, q_native)
    return [public(localize_scheme(s, lang), compact=True) for s in matched[offset:offset + limit]]


@router.get("/schemes/browse")
def browse_schemes(
    q: str | None = None,
    q_native: str | None = None,
    state: str | None = None,
    category: str | None = None,
    level: str | None = None,
    verification_status: str | None = None,
    include_central: bool = False,
    lang: LangCode = "en",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=60),
):
    matched = _filter_schemes(q, state, category, level, verification_status, lang, q_native, include_central)
    total = len(matched)
    total_pages = max(1, math.ceil(total / page_size))
    safe_page = min(page, total_pages)
    start = (safe_page - 1) * page_size
    items = [
        public(localize_scheme(s, lang), compact=True)
        for s in matched[start:start + page_size]
    ]
    return {
        "items": items,
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "facets": get_catalog_facets(),
    }


@router.get("/schemes/{scheme_id}")
def scheme_detail(scheme_id: str, lang: LangCode = "en"):
    scheme = get_or_404(scheme_id)
    increment_scheme_view(scheme_id)
    return public(localize_scheme(scheme, lang))


def _sanitize_eligibility_results(results: list[dict]) -> list[dict]:
    sanitized = []
    for result in results:
        safe_result = dict(result)
        safe_result["checks"] = [
            {
                **check,
                "condition_te": check["condition"],
            }
            if isinstance(check, dict) and "condition_te" in check
            else check
            for check in result.get("checks", [])
        ]
        sanitized.append(safe_result)
    return sanitized


@router.post("/eligibility")
def check_eligibility(body: EligibilityRequest):
    if body.scheme_ids is None:
        ids = list(load_schemes())[:50]
    else:
        if len(body.scheme_ids) > 100:
            raise HTTPException(400, "At most 100 schemes can be evaluated per request")
        ids = body.scheme_ids
    profile = body.profile.model_dump()
    return _sanitize_eligibility_results([evaluate(get_or_404(i), profile) for i in ids])


def _uploads_dir():
    path = settings.data_dir / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_filename(raw: str | None) -> str:
    base = (raw or "document.pdf").replace("\\", "/").split("/")[-1]
    cleaned = re.sub(r"[^\w.\- ()]+", "_", base).strip()
    return (cleaned or "document.pdf")[:200]


@router.post("/documents/validate")
async def validate_document(
    file: UploadFile = File(...),
    _current_user: dict = Depends(require_user),
):
    """Checks that the upload is a readable PDF. Nothing is saved or sent anywhere."""
    limit = settings.max_upload_mb * 1024 * 1024
    try:
        data = await file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB")
        if not (file.filename or "").lower().endswith(".pdf") or not data.startswith(b"%PDF-"):
            raise HTTPException(415, "Only PDF files are accepted")
        try:
            pages = len(PdfReader(io.BytesIO(data)).pages)
        except Exception:
            raise HTTPException(422, "This PDF is damaged or password protected")
        return {"status": "provided_not_verified", "pages": pages}
    finally:
        await file.close()


@router.post("/documents/upload", status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    doc_type_id: str = Form(..., min_length=1, max_length=60),
    doc_label: str = Form(..., min_length=1, max_length=200),
    scheme_id: str | None = Form(default=None, max_length=160),
    current_user: dict = Depends(require_user),
):
    """Validate and save a PDF privately in data/uploads (never served publicly)."""
    from datetime import datetime, timezone

    limit = settings.max_upload_mb * 1024 * 1024
    try:
        data = await file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB")
        original = _safe_filename(file.filename)
        if not original.lower().endswith(".pdf") or not data.startswith(b"%PDF-"):
            raise HTTPException(415, "Only PDF files are accepted")
        try:
            pages = len(PdfReader(io.BytesIO(data)).pages)
        except Exception:
            raise HTTPException(422, "This PDF is damaged or password protected")

        storage_key = f"{uuid.uuid4().hex}.pdf"
        target = (_uploads_dir() / storage_key).resolve()
        uploads_root = _uploads_dir().resolve()
        if uploads_root not in target.parents:
            raise HTTPException(400, "Invalid upload path")
        target.write_bytes(data)

        now = datetime.now(timezone.utc)
        with Session(engine) as session:
            row = DocumentRecord(
                user_id=current_user["id"],
                scheme_id=scheme_id.strip() if scheme_id and scheme_id.strip() else None,
                doc_type_id=doc_type_id.strip()[:60],
                doc_label=doc_label.strip()[:200],
                original_filename=original,
                storage_key=storage_key,
                size_bytes=len(data),
                page_count=pages,
                status="Pending",
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return serialize_document(row)
    finally:
        await file.close()


@router.get("/documents")
def list_my_documents(current_user: dict = Depends(require_user)):
    with Session(engine) as session:
        rows = session.scalars(
            select(DocumentRecord)
            .where(DocumentRecord.user_id == current_user["id"])
            .order_by(DocumentRecord.id.desc())
        ).all()
        return [serialize_document(r) for r in rows]


@router.get("/documents/{doc_id}/file")
def download_document_file(doc_id: int, current_user: dict = Depends(require_user)):
    """Only the owning user or an admin can open a stored document."""
    with Session(engine) as session:
        row = session.get(DocumentRecord, doc_id)
        if not row:
            raise HTTPException(404, "Document not found")
        if row.user_id != current_user["id"] and current_user.get("role") != "admin":
            raise HTTPException(403, "You do not have permission to view this document")
        uploads_root = _uploads_dir().resolve()
        file_path = (uploads_root / row.storage_key).resolve()
        if uploads_root not in file_path.parents or not file_path.is_file():
            raise HTTPException(404, "Document file not found")
        content = file_path.read_bytes()
        safe_name = _safe_filename(row.original_filename)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: int, current_user: dict = Depends(require_user)):
    """Let the owning user (or an admin) delete an uploaded document and its file."""
    with Session(engine) as session:
        row = session.get(DocumentRecord, doc_id)
        if not row:
            raise HTTPException(404, "Document not found")
        if row.user_id != current_user["id"] and current_user.get("role") != "admin":
            raise HTTPException(403, "You do not have permission to delete this document")
        uploads_root = _uploads_dir().resolve()
        file_path = (uploads_root / row.storage_key).resolve()
        session.delete(row)
        session.commit()
    if uploads_root in file_path.parents and file_path.is_file():
        try:
            file_path.unlink()
        except OSError:
            log.warning("Could not delete upload file %s", file_path.name)
    return {"status": "deleted", "id": doc_id}


@router.get("/announcements")
def list_public_announcements(lang: LangCode = "en"):
    """Return active Home-page notices; fall back to English if selected language lacks translation."""
    with Session(engine) as session:
        rows = session.scalars(
            select(Announcement)
            .where(Announcement.is_active.is_(True))
            .order_by(Announcement.updated_at.desc(), Announcement.id.desc())
        ).all()
        items = []
        for r in rows:
            use_te = lang == "te"
            title = (r.title_te or "").strip() if use_te else ""
            body = (r.body_te or "").strip() if use_te else ""
            items.append({
                "id": r.id,
                "title": title or r.title_en,
                "body": body or r.body_en,
                "language": "te" if (title and body) else "en",
                "updated_at": r.updated_at.isoformat(),
            })
        return items


@router.post("/assistant/stream")
async def assistant_stream(body: AssistantRequest, request: Request):
    run_id = str(uuid.uuid4())

    def sse(data: dict) -> str:
        return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

    async def events():
        state = {"message": body.message, "profile": body.profile.model_dump(),
                 "language": body.language}
        final = dict(state)
        try:
            async for mode, chunk in agent_graph.astream(state, stream_mode=["custom", "updates"]):
                if await request.is_disconnected():
                    return
                if mode == "custom":
                    if chunk["type"] == "agent" and chunk["status"] != "running":
                        log_event(run_id, chunk["agent"], chunk["status"])
                    yield sse(chunk)
                else:
                    for update in chunk.values():
                        final.update(update or {})
            yield sse({
                "type": "done",
                "result": {
                    key: (
                        _sanitize_eligibility_results(final.get(key) or [])
                        if key == "eligibility"
                        else final.get(key)
                    )
                    for key in ("answer", "citations", "scheme_ids", "eligibility")
                },
            })
        except Exception as error:
            log.exception("Assistant run failed")
            yield sse({"type": "error", "message": f"Request failed: {type(error).__name__}"})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _resolve_portal_urls(scheme: dict) -> tuple[str | None, str | None]:
    """Separate direct department/apply URL from the MyScheme reference page."""
    meta = scheme.get("source_meta") or {}
    myscheme_url = meta.get("myscheme_url") or scheme.get("official_url")
    raw_apply = scheme.get("apply_url")
    apply_url = None
    if isinstance(raw_apply, str) and raw_apply.startswith(("https://", "http://")):
        lower = raw_apply.lower()
        if "myscheme.gov.in" not in lower:
            apply_url = raw_apply
    return apply_url, myscheme_url


@router.get("/applications")
def get_applications(current_user: dict = Depends(require_user)):
    return list_applications(current_user["id"])


@router.post("/applications", status_code=201)
def submit_application(
    body: ApplicationCreate,
    current_user: dict = Depends(require_user),
):
    scheme = get_or_404(body.scheme_id)
    form = dict(body.form_data)
    full_name = str(form.get("full_name") or "").strip()
    phone = re.sub(r"\D", "", str(form.get("phone") or ""))
    aadhaar = re.sub(r"\D", "", str(form.get("aadhaar") or ""))
    if not full_name:
        raise HTTPException(422, "Full name is required")
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        raise HTTPException(422, "Valid 10-digit mobile number is required")
    if not re.fullmatch(r"\d{12}", aadhaar):
        raise HTTPException(422, "Valid 12-digit Aadhaar number is required")
    form["full_name"] = full_name
    form["phone"] = phone
    form["aadhaar"] = f"XXXX-XXXX-{aadhaar[-4:]}"  # mask Aadhaar before persisting

    apply_url, myscheme_url = _resolve_portal_urls(scheme)
    # Imported/unverified schemes never receive Eligible status
    elig_status = (
        "needs_verification"
        if scheme.get("verification_status") == "needs_verification"
        or (not scheme.get("rules") and not scheme.get("demo"))
        else body.eligibility_status
    )
    return create_application({
        "scheme_id": scheme["id"],
        "scheme_name": scheme["name"],
        "scheme_level": scheme.get("level", "State"),
        "scheme_state": scheme.get("state", "All India"),
        "eligibility_status": elig_status,
        "official_apply_url": apply_url,
        "myscheme_url": myscheme_url,
        "applicant_name": full_name,
        "form_data": form,
        "uploaded_docs": [d.model_dump() for d in body.uploaded_docs],
    }, user_id=current_user["id"])


@router.patch("/applications/{application_id}")
def change_application_status(
    application_id: str,
    body: ApplicationStatusUpdate,
    current_user: dict = Depends(require_user),
):
    if current_user.get("role") != "admin":
        raise HTTPException(403, "Only administrators can update application status")
    from datetime import datetime, timezone
    from ..core.database import ApplicationRecord, _serialize_application

    with Session(engine) as session:
        row = session.scalar(
            select(ApplicationRecord).where(ApplicationRecord.application_id == application_id)
        )
        if not row:
            raise HTTPException(404, "Application not found")
        row.status = body.status
        if body.admin_remark is not None:
            row.admin_remark = body.admin_remark.strip() or None
        now = datetime.now(timezone.utc)
        row.reviewed_at = now
        row.updated_at = now
        session.commit()
        session.refresh(row)
        return _serialize_application(row)


@router.get("/applications/{application_id}/pdf")
def download_application_pdf(
    application_id: str,
    current_user: dict = Depends(require_user),
):
    record = get_application(application_id, current_user["id"])
    if not record:
        raise HTTPException(404, "Application not found")
    pdf_bytes = build_application_pdf(record)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{application_id}.pdf"'},
    )


_TRANSLATION_CACHE: dict[tuple[str, str, str], str] = {}


def _cache_key(lang: str, text: str, source_lang: str = "en") -> tuple[str, str, str]:
    return (source_lang, lang, hashlib.sha256(text.encode("utf-8")).hexdigest())


def _extract_json_array(raw: str, expected_len: int) -> list[str] | None:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    if isinstance(parsed, list) and len(parsed) == expected_len:
        return [str(x) for x in parsed]
    return None


@router.post("/translate")
async def translate_texts(body: TranslateRequest):
    lang = body.target_language
    source_lang = body.source_language or "en"
    if lang == source_lang or (lang == "en" and body.source_language is None):
        return {"translations": body.texts}

    results: list[str | None] = []
    uncached: list[str] = []
    seen_uncached: set[str] = set()

    for text in body.texts:
        if not text.strip():
            results.append(text)
            continue
        cached = _TRANSLATION_CACHE.get(_cache_key(lang, text, source_lang))
        if cached is not None:
            results.append(cached)
        else:
            results.append(None)
            if text not in seen_uncached:
                seen_uncached.add(text)
                uncached.append(text)

    translated_map: dict[str, str] = {}
    if uncached:
        primary = get_llm()
        if primary is not None:
            language_name = LANGUAGE_NAMES.get(lang, "English")
            source_language_name = LANGUAGE_NAMES.get(source_lang, "English")
            prompt = (
                f"Translate each string in the JSON array below from {source_language_name} "
                f"into {language_name} "
                "using the target language's usual script. Keep government scheme names, "
                "acronyms (like PM-KISAN, "
                "AICTE, BPL, UDID, PDF, Aadhaar), URLs, and numbers accurate. "
                "Return ONLY a valid JSON array of translated strings in the exact same order "
                f"and length ({len(uncached)} items).\n\n"
                f"{json.dumps(uncached, ensure_ascii=False)}"
            )
            candidates = [primary]
            tried_fallback = False
            while candidates:
                llm = candidates.pop(0)
                try:
                    async with asyncio.timeout(15):
                        msg = await llm.ainvoke(prompt)
                    content = msg.content
                    if isinstance(content, list):
                        content = "".join(
                            b.get("text", "") if isinstance(b, dict) else str(b) for b in content
                        )
                    parsed = _extract_json_array(str(content), len(uncached))
                    if parsed is not None:
                        if len(_TRANSLATION_CACHE) >= 10000:
                            _TRANSLATION_CACHE.clear()
                        for src, dst in zip(uncached, parsed):
                            _TRANSLATION_CACHE[_cache_key(lang, src, source_lang)] = dst
                            translated_map[src] = dst
                        break
                except Exception as error:
                    log.warning("Translate failed (%s): %s", getattr(llm, "model", "unknown"), type(error).__name__)
                if not tried_fallback:
                    tried_fallback = True
                    candidates.extend(get_fallback_llms())

    final_translations = [
        res if res is not None else translated_map.get(src, src)
        for src, res in zip(body.texts, results)
    ]
    return {"translations": final_translations}
