"""Human review workflow for promoting or rejecting machine-translated candidates."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DEFAULT_TRANSLATIONS_DIR, TARGET_LANGUAGES
from .hashing import compute_source_hash
from .overlay import (
    load_language_overlay,
    overlay_path,
    save_language_overlay,
)
from .validator import validate_scheme_translation


def list_review_items(
    overlay_dir: Path = DEFAULT_TRANSLATIONS_DIR,
    languages: tuple[str, ...] | list[str] = TARGET_LANGUAGES,
    statuses: tuple[str, ...] = ("translated", "needs_review", "stale"),
) -> list[dict[str, Any]]:
    """List pending review items across per-language overlays."""
    wanted = set(statuses)
    items: list[dict[str, Any]] = []
    for lang in languages:
        data = load_language_overlay(overlay_dir, lang)
        for sid, entry in data["schemes"].items():
            if not isinstance(entry, dict):
                continue
            cand = entry.get("pending_candidate")
            status = entry.get("status", "pending")
            if status in wanted or (isinstance(cand, dict) and cand.get("fields") is not None):
                items.append({
                    "scheme_id": sid,
                    "lang": lang,
                    "status": status,
                    "source_hash": entry.get("source_hash"),
                    "has_approved_fields": isinstance(entry.get("approved_fields"), dict),
                    "has_pending_candidate": isinstance(cand, dict) and cand.get("fields") is not None,
                    "validation_status": cand.get("validation_status") if isinstance(cand, dict) else None,
                    "validation_errors": list(cand.get("validation_errors") or []) if isinstance(cand, dict) else [],
                    "validation_warnings": list(cand.get("validation_warnings") or []) if isinstance(cand, dict) else [],
                    "model": cand.get("model") if isinstance(cand, dict) else None,
                })
    return items


def get_review_detail(
    scheme: dict[str, Any],
    lang: str,
    overlay_dir: Path = DEFAULT_TRANSLATIONS_DIR,
) -> dict[str, Any] | None:
    """Return side-by-side English source, approved snapshot, and pending candidate metadata."""
    sid = str(scheme["id"])
    data = load_language_overlay(overlay_dir, lang)
    entry = data["schemes"].get(sid)
    if not isinstance(entry, dict):
        return None
    return {
        "scheme_id": sid,
        "lang": lang,
        "english": {
            "name": scheme.get("name", ""),
            "summary": scheme.get("summary", ""),
            "description": scheme.get("description", ""),
            "benefit": scheme.get("benefit", ""),
            "benefits_full": scheme.get("benefits_full", ""),
            "eligibility_text": (
                scheme.get("eligibility_text")
                or (scheme.get("source_meta") or {}).get("eligibility_text", "")
            ),
            "documents": scheme.get("documents", []),
            "steps": scheme.get("steps", []),
        },
        "status": entry.get("status"),
        "source_hash": entry.get("source_hash"),
        "approved_fields": entry.get("approved_fields"),
        "pending_candidate": entry.get("pending_candidate"),
    }


def approve_candidate(
    *,
    scheme: dict[str, Any],
    lang: str,
    reviewer: str,
    note: str = "",
    overlay_dir: Path = DEFAULT_TRANSLATIONS_DIR,
) -> dict[str, Any]:
    """Promote pending_candidate into approved_fields and persist atomically."""
    if not reviewer or not reviewer.strip():
        raise ValueError("Reviewer identity is required to approve a translation")

    scheme_id = str(scheme.get("id") or "")
    if not scheme_id:
        raise ValueError("Canonical scheme record must have an ID")

    data = load_language_overlay(overlay_dir, lang)
    entry = data["schemes"].get(scheme_id)
    if not isinstance(entry, dict):
        raise KeyError(f"No overlay entry for {scheme_id} in {lang}")

    cand = entry.get("pending_candidate")
    if not isinstance(cand, dict) or not isinstance(cand.get("fields"), dict):
        raise ValueError(f"No pending candidate with translated fields for {scheme_id} ({lang})")
    if (
        entry.get("status") != "translated"
        or cand.get("validation_status") != "translated"
        or cand.get("validation_errors")
    ):
        raise ValueError(f"Candidate has not passed validation for {scheme_id} ({lang})")
    if cand.get("rejected_at") or cand.get("rejected_by") or entry.get("status") == "rejected":
        raise ValueError(f"Rejected candidate cannot be approved for {scheme_id} ({lang})")

    current_hash = compute_source_hash(scheme)
    cand_hash = cand.get("source_hash")
    if cand_hash != current_hash or entry.get("source_hash") != current_hash:
        raise ValueError(f"Candidate source hash is stale for {scheme_id} ({lang})")

    validation = validate_scheme_translation(scheme, lang, cand["fields"])
    if not validation.valid:
        raise ValueError(
            f"Candidate failed current validation for {scheme_id} ({lang}): "
            f"{validation.errors}"
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    updated_entry = dict(entry)
    updated_entry["approved_fields"] = {
        "fields": cand["fields"],
        "approved_source_hash": cand_hash,
        "approved_by": reviewer.strip(),
        "approved_at": now_iso,
        "reviewer_note": note.strip(),
        "source_model": cand.get("model"),
    }
    updated_entry["status"] = "verified"
    updated_entry["source_hash"] = cand_hash
    # Clear pending_candidate cleanly only on the copy being atomically replaced
    updated_entry["pending_candidate"] = None
    audit = list(updated_entry.get("audit_log") or [])
    audit.append({
        "action": "approved",
        "by": reviewer.strip(),
        "at": now_iso,
        "note": note.strip(),
        "approved_source_hash": cand_hash,
        "source_model": cand.get("model"),
    })
    updated_entry["audit_log"] = audit
    data["schemes"][scheme_id] = updated_entry

    # Atomic replace persists approved_fields & cleared candidate together; if it fails, disk keeps previous state
    save_language_overlay(overlay_dir, lang, data)
    return updated_entry


def reject_candidate(
    *,
    scheme_id: str,
    lang: str,
    reviewer: str,
    note: str = "",
    overlay_dir: Path = DEFAULT_TRANSLATIONS_DIR,
) -> dict[str, Any]:
    """Reject pending_candidate, leaving approved_fields untouched and recording audit metadata."""
    if not reviewer or not reviewer.strip():
        raise ValueError("Reviewer identity is required to reject a translation")

    data = load_language_overlay(overlay_dir, lang)
    entry = data["schemes"].get(scheme_id)
    if not isinstance(entry, dict):
        raise KeyError(f"No overlay entry for {scheme_id} in {lang}")

    now_iso = datetime.now(timezone.utc).isoformat()
    updated_entry = dict(entry)
    existing_approved = updated_entry.get("approved_fields")
    cand = updated_entry.get("pending_candidate")

    if isinstance(cand, dict):
        cand_copy = dict(cand)
        cand_copy["validation_status"] = "needs_review"
        cand_copy["rejected_by"] = reviewer.strip()
        cand_copy["rejected_at"] = now_iso
        cand_copy["rejection_note"] = note.strip()
        updated_entry["pending_candidate"] = cand_copy

    if isinstance(existing_approved, dict) and existing_approved.get("fields"):
        updated_entry["status"] = (
            "stale"
            if existing_approved.get("approved_source_hash") != updated_entry.get("source_hash")
            else "verified"
        )
    else:
        updated_entry["status"] = "needs_review"

    audit = list(updated_entry.get("audit_log") or [])
    audit.append({
        "action": "rejected",
        "by": reviewer.strip(),
        "at": now_iso,
        "note": note.strip(),
        "candidate_source_hash": cand.get("source_hash") if isinstance(cand, dict) else None,
    })
    updated_entry["audit_log"] = audit
    data["schemes"][scheme_id] = updated_entry

    save_language_overlay(overlay_dir, lang, data)
    return {
        "scheme_id": scheme_id,
        "lang": lang,
        "status": updated_entry["status"],
        "overlay_file": str(overlay_path(overlay_dir, lang)),
        "audit_entry": audit[-1],
    }
