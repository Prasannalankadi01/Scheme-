"""Safe promotion of reviewed translations from a staging overlay to active overlays."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DEFAULT_TRANSLATIONS_DIR, TARGET_LANGUAGES
from .hashing import compute_source_hash
from .overlay import load_language_overlay, save_language_overlay
from .validator import validate_scheme_translation


def promote_approved_records(
    *,
    schemes: list[dict[str, Any]],
    staging_dir: Path,
    active_dir: Path = DEFAULT_TRANSLATIONS_DIR,
    languages: tuple[str, ...] | list[str] = TARGET_LANGUAGES,
    dry_run: bool = True,
    promoter: str = "stage-e-promotion",
) -> dict[str, Any]:
    """Promote only approved, valid, current-hash records; never replace active approvals."""
    if Path(staging_dir).resolve() == Path(active_dir).resolve():
        raise ValueError("Staging and active overlay directories must be different")
    if not promoter or not promoter.strip():
        raise ValueError("Promotion actor is required")
    if len(languages) != len(set(languages)):
        raise ValueError("Duplicate target languages are not allowed")
    if not languages:
        raise ValueError("At least one target language is required")
    invalid_languages = [lang for lang in languages if lang not in TARGET_LANGUAGES]
    if invalid_languages:
        raise ValueError(f"Unsupported target languages: {invalid_languages}")

    scheme_by_id: dict[str, dict[str, Any]] = {}
    for scheme in schemes:
        scheme_id = str(scheme.get("id") or "")
        if not scheme_id:
            raise ValueError("Every canonical scheme must have an ID")
        if scheme_id in scheme_by_id:
            raise ValueError(f"Duplicate scheme ID in promotion selection: {scheme_id}")
        scheme_by_id[scheme_id] = scheme

    eligible: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    already_active = 0
    active_snapshots: dict[str, dict[str, Any]] = {}
    updates_by_language: dict[str, dict[str, Any]] = {}

    for lang in languages:
        stage_data = load_language_overlay(Path(staging_dir), lang)
        active_data = load_language_overlay(Path(active_dir), lang)
        active_snapshots[lang] = active_data
        active_schemes = dict(active_data["schemes"])
        language_updates: dict[str, Any] = {}

        for scheme_id, scheme in scheme_by_id.items():
            staged_entry = stage_data["schemes"].get(scheme_id)
            if not isinstance(staged_entry, dict):
                skipped.append({"scheme_id": scheme_id, "lang": lang, "reason": "no_staged_record"})
                continue

            approved = staged_entry.get("approved_fields")
            if (
                staged_entry.get("status") != "verified"
                or not isinstance(approved, dict)
                or not isinstance(approved.get("fields"), dict)
                or not isinstance(approved.get("approved_by"), str)
                or not approved["approved_by"].strip()
                or not isinstance(approved.get("approved_at"), str)
                or not approved["approved_at"].strip()
            ):
                skipped.append({"scheme_id": scheme_id, "lang": lang, "reason": "not_explicitly_approved"})
                continue

            current_hash = compute_source_hash(scheme)
            staged_hash = approved.get("approved_source_hash")
            if (
                staged_hash != current_hash
                or staged_entry.get("source_hash") != current_hash
            ):
                skipped.append({"scheme_id": scheme_id, "lang": lang, "reason": "stale_source_hash"})
                continue

            validation = validate_scheme_translation(scheme, lang, approved["fields"])
            if not validation.valid:
                skipped.append({
                    "scheme_id": scheme_id,
                    "lang": lang,
                    "reason": "translation_validation_failed",
                })
                continue

            stage_audit = staged_entry.get("audit_log")
            if not isinstance(stage_audit, list) or not any(
                isinstance(event, dict)
                and event.get("action") == "approved"
                and event.get("by") == approved["approved_by"]
                and event.get("approved_source_hash") == current_hash
                for event in stage_audit
            ):
                skipped.append({"scheme_id": scheme_id, "lang": lang, "reason": "missing_approval_audit"})
                continue

            existing = active_schemes.get(scheme_id)
            if existing is not None and not isinstance(existing, dict):
                skipped.append({"scheme_id": scheme_id, "lang": lang, "reason": "malformed_active_entry"})
                continue
            existing_approved = existing.get("approved_fields") if isinstance(existing, dict) else None
            if isinstance(existing_approved, dict):
                if (
                    existing_approved.get("approved_source_hash") == current_hash
                    and existing_approved.get("fields") == approved["fields"]
                ):
                    already_active += 1
                    skipped.append({"scheme_id": scheme_id, "lang": lang, "reason": "already_active"})
                else:
                    skipped.append({"scheme_id": scheme_id, "lang": lang, "reason": "active_approval_conflict"})
                continue

            active_audit = existing.get("audit_log", []) if isinstance(existing, dict) else []
            if not isinstance(active_audit, list) or any(
                not isinstance(event, dict) for event in active_audit
            ):
                skipped.append({"scheme_id": scheme_id, "lang": lang, "reason": "malformed_active_audit"})
                continue

            updated_entry = dict(existing or {})
            updated_entry["status"] = "verified"
            updated_entry["source_hash"] = current_hash
            updated_entry["approved_fields"] = dict(approved)
            updated_entry["audit_log"] = [
                *active_audit,
                *[dict(event) for event in stage_audit],
                {
                    "action": "promoted",
                    "by": promoter.strip(),
                    "at": datetime.now(timezone.utc).isoformat(),
                    "source_hash": current_hash,
                    "approved_by": approved["approved_by"],
                    "approved_at": approved["approved_at"],
                },
            ]
            active_schemes[scheme_id] = updated_entry
            language_updates[scheme_id] = updated_entry
            eligible.append({"scheme_id": scheme_id, "lang": lang})

        if language_updates:
            updates_by_language[lang] = active_schemes

    promoted: list[dict[str, str]] = []
    written_languages: list[str] = []
    if not dry_run:
        for lang, schemes_map in updates_by_language.items():
            active_data = active_snapshots[lang]
            active_data["schemes"] = schemes_map
            save_language_overlay(Path(active_dir), lang, active_data)
            written_languages.append(lang)
        promoted = eligible

    return {
        "dry_run": dry_run,
        "eligible_count": len(eligible),
        "eligible": eligible,
        "promoted_count": len(promoted),
        "promoted": promoted,
        "already_active_count": already_active,
        "skipped_count": len(skipped),
        "skipped": skipped,
        "written_languages": written_languages,
    }
