"""Pure scheme language resolution-order logic (Stage A; wired into API in Stage C)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from .config import (
    MACHINE_TRANSLATED_NOTICE,
    SCALAR_TRANSLATABLE_FIELDS,
    SEEDED_BY_DEMO,
    STALE_NOTICE,
)
from .hashing import compute_source_hash, extract_translatable_source

log = logging.getLogger(__name__)


@dataclass
class ResolutionResult:
    lang: str
    status: str  # "english" | "verified" | "stale" | "translated" | "needs_review" | "pending"
    source_kind: str  # "english" | "approved_overlay" | "demo_inline" | "stale_approved" | "pending_candidate" | "stale_candidate"
    fields: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)


def _merge_selected_fields(
    english_src: dict[str, Any],
    candidate_fields: dict[str, Any],
    allowed_keys: set[str],
) -> dict[str, Any]:
    """Overlay allowed non-empty translated fields on top of English fallback."""
    resolved = {
        "name": english_src["name"],
        "summary": english_src["summary"],
        "description": english_src["description"],
        "benefit": english_src["benefit"],
        "benefits_full": english_src["benefits_full"],
        "eligibility_text": english_src["eligibility_text"],
        "documents": dict(english_src["documents"]),
        "steps": [dict(s) for s in english_src["steps"]],
        "rules": dict(english_src["rules"]),
    }

    for key in SCALAR_TRANSLATABLE_FIELDS:
        if key in allowed_keys:
            val = candidate_fields.get(key)
            if isinstance(val, str) and val.strip():
                resolved[key] = val

    if "documents" in allowed_keys and isinstance(candidate_fields.get("documents"), dict):
        for doc_id, eng_name in english_src["documents"].items():
            t_doc = candidate_fields["documents"].get(doc_id)
            if isinstance(t_doc, str) and t_doc.strip():
                resolved["documents"][doc_id] = t_doc
            else:
                resolved["documents"][doc_id] = eng_name

    if "steps" in allowed_keys and isinstance(candidate_fields.get("steps"), list):
        t_steps = candidate_fields["steps"]
        for idx, eng_step in enumerate(english_src["steps"]):
            if idx < len(t_steps) and isinstance(t_steps[idx], dict):
                title = t_steps[idx].get("title")
                detail = t_steps[idx].get("detail")
                resolved["steps"][idx] = {
                    "title": title if isinstance(title, str) and title.strip() else eng_step["title"],
                    "detail": detail if isinstance(detail, str) and detail.strip() else eng_step["detail"],
                }

    if "rules" in allowed_keys and isinstance(candidate_fields.get("rules"), dict):
        for r_id, eng_cond in english_src["rules"].items():
            t_cond = candidate_fields["rules"].get(r_id)
            if isinstance(t_cond, str) and t_cond.strip():
                resolved["rules"][r_id] = t_cond

    return resolved


def _valid_translation_fields(fields: Any) -> bool:
    if not isinstance(fields, dict):
        return False
    if any(key in fields and not isinstance(fields[key], str) for key in SCALAR_TRANSLATABLE_FIELDS):
        return False

    if "documents" in fields:
        documents = fields["documents"]
        if not isinstance(documents, dict) or any(
            not isinstance(doc_id, str) or not isinstance(name, str)
            for doc_id, name in documents.items()
        ):
            return False

    if "steps" in fields:
        steps = fields["steps"]
        if not isinstance(steps, list) or any(
            not isinstance(step, dict)
            or any(key in step and not isinstance(step[key], str) for key in ("title", "detail"))
            for step in steps
        ):
            return False

    if "rules" in fields:
        rules = fields["rules"]
        if not isinstance(rules, dict) or any(
            not isinstance(rule_id, str) or not isinstance(condition, str)
            for rule_id, condition in rules.items()
        ):
            return False

    return True


def _valid_overlay_entry(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    if "status" in entry and not isinstance(entry["status"], str):
        return False

    approved = entry.get("approved_fields")
    if approved is not None:
        if not isinstance(approved, dict) or not _valid_translation_fields(approved.get("fields")):
            return False
        if not isinstance(approved.get("approved_source_hash"), str):
            return False
        approved_by = approved.get("approved_by")
        if not isinstance(approved_by, str) or not approved_by.strip():
            return False

    candidate = entry.get("pending_candidate")
    if candidate is not None:
        if not isinstance(candidate, dict):
            return False
        fields = candidate.get("fields")
        if fields is not None and not _valid_translation_fields(fields):
            return False
        if not isinstance(candidate.get("source_hash"), str):
            return False
        errors = candidate.get("validation_errors")
        if errors is not None and (
            not isinstance(errors, list) or any(not isinstance(error, str) for error in errors)
        ):
            return False

    return True


def resolve_scheme_language(
    scheme: dict[str, Any],
    lang: str,
    overlay_entry: Any = None,
) -> ResolutionResult:
    """Resolve overlay text only when source hashes and review state allow serving it."""
    english_src = extract_translatable_source(scheme)
    current_hash = compute_source_hash(scheme)

    if lang == "en":
        return ResolutionResult(
            lang="en",
            status="english",
            source_kind="english",
            fields=english_src,
            metadata={
                "lang": "en",
                "status": "english",
                "source_hash": current_hash,
                "machine_translated": False,
                "machine_translation_note": None,
                "stale": False,
                "stale_notice": None,
            },
        )

    if overlay_entry is not None and not _valid_overlay_entry(overlay_entry):
        log.warning(
            "Ignoring malformed translation overlay entry for scheme %s in %s",
            scheme.get("id", "<unknown>"),
            lang,
        )
        overlay_entry = None

    approved = (overlay_entry or {}).get("approved_fields") if isinstance(overlay_entry, dict) else None
    candidate = (overlay_entry or {}).get("pending_candidate") if isinstance(overlay_entry, dict) else None

    # 1 & 2. Approved overlay exists (including seeded_from_demo)
    if isinstance(approved, dict) and isinstance(approved.get("fields"), dict):
        approved_hash = approved.get("approved_source_hash")
        approved_by = approved.get("approved_by")
        all_keys = set(english_src.keys())

        if approved_hash == current_hash:
            fields = _merge_selected_fields(english_src, approved["fields"], all_keys)
            return ResolutionResult(
                lang=lang,
                status="verified",
                source_kind="demo_inline" if approved_by == SEEDED_BY_DEMO else "approved_overlay",
                fields=fields,
                metadata={
                    "lang": lang,
                    "status": "verified",
                    "source_hash": current_hash,
                    "approved_by": approved_by,
                    "approved_at": approved.get("approved_at"),
                    "machine_translated": False,
                    "machine_translation_note": None,
                    "stale": False,
                    "stale_notice": None,
                },
            )

        # 3. Stale approved overlays are never served; use English for every field.
        return ResolutionResult(
            lang=lang,
            status="stale",
            source_kind="stale_approved",
            fields=english_src,
            metadata={
                "lang": lang,
                "status": "stale",
                "source_hash": current_hash,
                "approved_source_hash": approved_hash,
                "approved_by": approved_by,
                "machine_translated": False,
                "machine_translation_note": None,
                "stale": True,
                "stale_notice": STALE_NOTICE,
            },
        )

    # 4 & 5. Hash-matched pending machine-translated candidate (never verified)
    if isinstance(candidate, dict) and isinstance(candidate.get("fields"), dict):
        cand_hash = candidate.get("source_hash")
        if cand_hash != current_hash:
            # 5. Outdated candidate with NO approved snapshot -> English for ALL fields, status stale
            return ResolutionResult(
                lang=lang,
                status="stale",
                source_kind="stale_candidate",
                fields=english_src,
                metadata={
                    "lang": lang,
                    "status": "stale",
                    "source_hash": current_hash,
                    "candidate_source_hash": cand_hash,
                    "machine_translated": False,
                    "machine_translation_note": None,
                    "stale": True,
                    "stale_notice": STALE_NOTICE,
                },
            )

        val_status = candidate.get("validation_status")
        is_rejected = bool(
            candidate.get("rejected_at")
            or candidate.get("rejected_by")
            or val_status == "rejected"
            or (overlay_entry or {}).get("status") == "rejected"
        )
        if val_status == "translated" and not is_rejected:
            # 4. Matching pending candidate -> serve as "translated" with machine note
            fields = _merge_selected_fields(english_src, candidate["fields"], set(english_src.keys()))
            return ResolutionResult(
                lang=lang,
                status="translated",
                source_kind="pending_candidate",
                fields=fields,
                metadata={
                    "lang": lang,
                    "status": "translated",
                    "source_hash": current_hash,
                    "model": candidate.get("model"),
                    "machine_translated": True,
                    "machine_translation_note": MACHINE_TRANSLATED_NOTICE,
                    "stale": False,
                    "stale_notice": None,
                },
            )

        # 6a. Failed or rejected candidates are never served.
        return ResolutionResult(
            lang=lang,
            status="needs_review",
            source_kind="english",
            fields=english_src,
            metadata={
                "lang": lang,
                "status": "needs_review",
                "rejected": is_rejected,
                "source_hash": current_hash,
                "validation_errors": candidate.get("validation_errors") or [],
                "machine_translated": False,
                "machine_translation_note": None,
                "stale": False,
                "stale_notice": None,
            },
        )

    # 6b. Missing / pending -> English fallback
    status = str((overlay_entry or {}).get("status") or "pending")
    if status not in ("pending", "needs_review"):
        status = "pending"
    return ResolutionResult(
        lang=lang,
        status=status,
        source_kind="english",
        fields=english_src,
        metadata={
            "lang": lang,
            "status": status,
            "source_hash": current_hash,
            "machine_translated": False,
            "machine_translation_note": None,
            "stale": False,
            "stale_notice": None,
        },
    )
