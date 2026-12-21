"""Loads scheme definitions once from master_schemes.json and data/rules/*.json."""
import json
import logging
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

from .core.config import settings
from .core.database import SchemeOverride, engine
from .translation.config import ALL_LANGUAGES, DEFAULT_TRANSLATIONS_DIR
from .translation.overlay import (
    OverlayCorruptError,
    empty_overlay,
    load_language_overlay,
    overlay_path,
)
from .translation.resolver import resolve_scheme_language

log = logging.getLogger(__name__)

UNION_TERRITORIES = {
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra & Nagar Haveli and Daman & Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
}

_OVERLAY_LOCK = threading.RLock()
_OVERLAY_CACHE: dict[
    tuple[Path, str],
    tuple[tuple[int, int, int, int] | None, dict[str, Any]],
] = {}


def _strip_language_suffixed_fields(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip_language_suffixed_fields(item)
            for key, item in value.items()
            if not (
                isinstance(key, str)
                and key.rpartition("_")[1]
                and key.rpartition("_")[2] in ALL_LANGUAGES
            )
        }
    if isinstance(value, list):
        return [_strip_language_suffixed_fields(item) for item in value]
    return value


def _strip_scheme_language_fields(schemes: dict[str, dict]) -> dict[str, dict]:
    return {
        scheme_id: _strip_language_suffixed_fields(scheme)
        for scheme_id, scheme in schemes.items()
    }


def _load_json_list(path) -> list[dict]:
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache
def load_base_schemes() -> dict[str, dict]:
    """Load the base read-only scheme catalog once (demo-only in tests, live master catalog otherwise)."""
    schemes: dict[str, dict] = {}
    rules_dir = settings.data_dir / "rules"
    demo_path = rules_dir / "demo_schemes.json"
    master_path = settings.data_dir / "schemes" / "processed" / "master_schemes.json"

    if settings.use_demo_catalog:
        for scheme in _load_json_list(demo_path):
            schemes[scheme["id"]] = scheme
        return _strip_scheme_language_fields(schemes)

    if master_path.is_file():
        for scheme in _load_json_list(master_path):
            schemes[scheme["id"]] = scheme

    for path in sorted(rules_dir.glob("*.json")):
        if path.name == "demo_schemes.json" and schemes:
            continue
        for scheme in _load_json_list(path):
            if scheme["id"] in schemes and not master_path.is_file():
                raise ValueError(f"Duplicate scheme id {scheme['id']} in {path.name}")
            schemes[scheme["id"]] = scheme

    if not schemes:
        for scheme in _load_json_list(demo_path):
            schemes[scheme["id"]] = scheme
    return _strip_scheme_language_fields(schemes)


def _fetch_scheme_overrides() -> dict[str, SchemeOverride]:
    from sqlalchemy import select
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    try:
        with Session(engine) as session:
            rows = session.scalars(select(SchemeOverride)).all()
            return {r.scheme_id: r for r in rows}
    except OperationalError:
        return {}


def _merge_override(base: dict[str, Any] | None, row: SchemeOverride) -> dict[str, Any] | None:
    if not row.override_json:
        return dict(base) if base is not None else None
    try:
        override = json.loads(row.override_json)
    except json.JSONDecodeError:
        return dict(base) if base is not None else None
    if not isinstance(override, dict):
        return dict(base) if base is not None else None
    merged = dict(base) if base is not None else {}
    merged.update(override)
    merged.setdefault("id", row.scheme_id)
    merged.setdefault("slug", row.scheme_id)
    merged.setdefault("level", "State")
    merged.setdefault("state", "All India")
    merged.setdefault("category", "other")
    merged.setdefault("categories", [merged["category"]])
    merged.setdefault("summary", "")
    merged.setdefault("official_url", None)
    merged.setdefault("source_document", "admin-entry")
    merged.setdefault("documents", [])
    merged.setdefault("steps", [])
    merged.setdefault("rules", [])
    merged.setdefault("verification_status", "needs_verification")
    # Ensure custom/edited schemes have searchable text for FAISS RAG indexing
    if not merged.get("pages"):
        text_parts = [
            merged.get("name", ""),
            merged.get("summary", ""),
            merged.get("benefit", ""),
            (merged.get("source_meta") or {}).get("eligibility_text", ""),
        ]
        joined = "\n".join(str(p) for p in text_parts if p)
        if joined.strip():
            merged["pages"] = [{"page": 1, "text": joined}]
    return _strip_language_suffixed_fields(merged)


def load_schemes() -> dict[str, dict]:
    """Return active schemes with admin overrides applied (hidden/deleted excluded)."""
    base = load_base_schemes()
    overrides = _fetch_scheme_overrides()
    if not overrides:
        return base

    result: dict[str, dict] = {}
    for sid, scheme in base.items():
        ov = overrides.get(sid)
        if ov is None:
            result[sid] = scheme
            continue
        if ov.is_deleted or ov.is_hidden:
            continue
        merged = _merge_override(scheme, ov)
        if merged is not None:
            result[sid] = merged

    for sid, ov in overrides.items():
        if sid in base or ov.is_deleted or ov.is_hidden:
            continue
        merged = _merge_override(None, ov)
        if merged is not None:
            result[sid] = merged
    return result


def load_schemes_cache_clear() -> None:
    load_base_schemes.cache_clear()
    get_catalog_facets.cache_clear()


load_schemes.cache_clear = load_schemes_cache_clear  # type: ignore[attr-defined]


def load_admin_schemes(*, include_deleted: bool = False) -> list[dict]:
    """Return all schemes with admin metadata (is_hidden, is_deleted, is_custom, view_count)."""
    base = load_base_schemes()
    overrides = _fetch_scheme_overrides()
    items: list[dict] = []

    for sid, scheme in base.items():
        ov = overrides.get(sid)
        if ov and ov.is_deleted and not include_deleted:
            continue
        merged = _merge_override(scheme, ov) if (ov and ov.override_json) else dict(scheme)
        if merged is None:
            continue
        merged["_admin"] = {
            "is_hidden": bool(ov.is_hidden) if ov else False,
            "is_deleted": bool(ov.is_deleted) if ov else False,
            "is_custom": False,
            "view_count": int(ov.view_count) if ov else 0,
        }
        items.append(merged)

    for sid, ov in overrides.items():
        if sid in base:
            continue
        if ov.is_deleted and not include_deleted:
            continue
        merged = _merge_override(None, ov)
        if merged is None:
            continue
        merged["_admin"] = {
            "is_hidden": bool(ov.is_hidden),
            "is_deleted": bool(ov.is_deleted),
            "is_custom": True,
            "view_count": int(ov.view_count),
        }
        items.append(merged)
    return items


def increment_scheme_view(scheme_id: str) -> None:
    """Increment the view counter for a scheme safely in SQLite."""
    from datetime import datetime, timezone
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    now = datetime.now(timezone.utc)
    try:
        with Session(engine) as session:
            row = session.get(SchemeOverride, scheme_id)
            if row is None:
                row = SchemeOverride(
                    scheme_id=scheme_id,
                    action="view",
                    is_hidden=False,
                    is_deleted=False,
                    override_json=None,
                    view_count=1,
                    created_at=now,
                    updated_at=now,
                )
                session.add(row)
            else:
                row.view_count = int(row.view_count or 0) + 1
                row.updated_at = now
            session.commit()
    except OperationalError:
        pass


def invalidate_scheme_cache() -> None:
    """Clear facet and RAG/FAISS caches after any admin scheme mutation."""
    get_catalog_facets.cache_clear()
    try:
        from .rag.store import invalidate_store

        invalidate_store()
    except Exception:
        pass


@lru_cache
def load_attribution() -> dict:
    """Load dataset attribution metadata if present."""
    path = settings.data_dir / "schemes" / "processed" / "attribution.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache
def get_catalog_facets() -> dict:
    """Precompute filter dropdown options for the loaded catalog."""
    schemes = load_schemes().values()
    levels = sorted({s["level"] for s in schemes})
    all_states = sorted({s["state"] for s in schemes})
    states = sorted({s["state"] for s in schemes if s["level"] == "State"})
    union_territories = sorted({
        s["state"] for s in schemes
        if s["level"] == "Union Territory" or s["state"] in UNION_TERRITORIES
    })
    categories = sorted({s["category"] for s in schemes})
    statuses = sorted({
        s.get("verification_status", "demo" if s.get("demo") else "needs_verification")
        for s in schemes
    })
    return {
        "levels": levels,
        "states": states,
        "union_territories": union_territories,
        "all_states": all_states,
        "categories": categories,
        "verification_statuses": statuses,
    }


def _overlay_signature(path: Path) -> tuple[int, int, int, int] | None:
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino)


def _load_cached_overlay(lang: str) -> dict[str, Any]:
    if lang not in ALL_LANGUAGES:
        raise ValueError(f"Unsupported language code: {lang}")

    path = overlay_path(DEFAULT_TRANSLATIONS_DIR, lang)
    cache_key = (path.resolve(), lang)

    with _OVERLAY_LOCK:
        for _ in range(3):
            before = _overlay_signature(path)
            cached = _OVERLAY_CACHE.get(cache_key)
            if cached is not None and cached[0] == before:
                return cached[1]

            try:
                overlay = load_language_overlay(DEFAULT_TRANSLATIONS_DIR, lang)
            except OverlayCorruptError as exc:
                log.error("Ignoring corrupt %s translation overlay: %s", lang, exc)
                overlay = empty_overlay(lang)
            except FileNotFoundError:
                overlay = empty_overlay(lang)

            after = _overlay_signature(path)
            if before == after:
                _OVERLAY_CACHE[cache_key] = (after, overlay)
                return overlay

        log.warning("Translation overlay %s changed repeatedly; using English fallback", lang)
        return empty_overlay(lang)


def localize_scheme(scheme: dict[str, Any], lang: str) -> dict[str, Any]:
    """Return a copy of a scheme with only eligible overlay fields localized."""
    if lang == "en":
        return _strip_language_suffixed_fields(scheme)

    scheme_id = str(scheme["id"])
    overlay = _load_cached_overlay(lang)
    entry = overlay["schemes"].get(scheme_id)
    resolution = resolve_scheme_language(scheme, lang, entry)
    fields = resolution.fields
    localized = dict(scheme)

    for key in ("name", "summary", "description", "benefit", "benefits_full"):
        if key in scheme:
            localized[key] = fields[key]

    if "eligibility_text" in scheme:
        localized["eligibility_text"] = fields["eligibility_text"]
    else:
        source_meta = scheme.get("source_meta")
        if isinstance(source_meta, dict) and "eligibility_text" in source_meta:
            localized_meta = dict(source_meta)
            localized_meta["eligibility_text"] = fields["eligibility_text"]
            localized["source_meta"] = localized_meta

    if "documents" in scheme:
        translated_documents = fields["documents"]
        localized["documents"] = [
            {
                **document,
                "name": translated_documents.get(str(document.get("id")), document.get("name", "")),
            }
            if isinstance(document, dict)
            else document
            for document in (scheme.get("documents") or [])
        ]

    if "steps" in scheme:
        translated_steps = iter(fields["steps"])
        localized_steps = []
        for step in scheme.get("steps") or []:
            if not isinstance(step, dict):
                localized_steps.append(step)
                continue
            translated_step = next(translated_steps, {})
            localized_steps.append({
                **step,
                "title": translated_step.get("title", step.get("title", "")),
                "detail": translated_step.get("detail", step.get("detail", "")),
            })
        localized["steps"] = localized_steps

    if "rules" in scheme:
        translated_rules = fields["rules"]
        localized["rules"] = [
            {
                **rule,
                "condition": translated_rules.get(str(rule.get("id")), rule.get("condition", "")),
            }
            if isinstance(rule, dict)
            else rule
            for rule in (scheme.get("rules") or [])
        ]

    return _strip_language_suffixed_fields(localized)
