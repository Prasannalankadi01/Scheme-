"""Pure scheme language resolution-order logic (Stage A; wired into API in Stage C)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import (
    MACHINE_TRANSLATED_NOTICE,
    SCALAR_TRANSLATABLE_FIELDS,
    SEEDED_BY_DEMO,
    STALE_NOTICE,
)
from .hashing import compute_source_hash, extract_translatable_source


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


def _extract_inline_fields(scheme: dict[str, Any], lang: str) -> dict[str, Any] | None:
    suffix = f"_{lang}"
    has_any = any(
        isinstance(scheme.get(f"{f}{suffix}"), str) and str(scheme.get(f"{f}{suffix}")).strip()
        for f in SCALAR_TRANSLATABLE_FIELDS
    )
    if not has_any:
        has_any = any(
            isinstance(d.get(f"name{suffix}"), str) and str(d.get(f"name{suffix}")).strip()
            for d in (scheme.get("documents") or [])
            if isinstance(d, dict)
        )
    if not has_any:
        return None

    return {
        "name": scheme.get(f"name{suffix}", ""),
        "summary": scheme.get(f"summary{suffix}", ""),
        "description": scheme.get(f"description{suffix}", ""),
        "benefit": scheme.get(f"benefit{suffix}", ""),
        "benefits_full": scheme.get(f"benefits_full{suffix}", ""),
        "eligibility_text": scheme.get(f"eligibility_text{suffix}", ""),
        "documents": {
            str(d["id"]): str(d.get(f"name{suffix}") or "")
            for d in (scheme.get("documents") or [])
            if isinstance(d, dict) and d.get("id") is not None
        },
        "steps": [
            {
                "title": str(s.get(f"title{suffix}") or ""),
                "detail": str(s.get(f"detail{suffix}") or ""),
            }
            for s in (scheme.get("steps") or [])
            if isinstance(s, dict)
        ],
        "rules": {
            str(r["id"]): str(r.get(f"condition{suffix}") or "")
            for r in (scheme.get("rules") or [])
            if isinstance(r, dict) and r.get("id") is not None
        },
    }


def resolve_scheme_language(
    scheme: dict[str, Any],
    lang: str,
    overlay_entry: dict[str, Any] | None = None,
) -> ResolutionResult:
    """Resolve scheme text for target lang following the 6-level Phase 4 resolution order."""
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

        # 3. Stale approved overlay: approved_source_hash differs from current English hash
        safe_stale_keys = {"name", "summary", "description", "documents", "steps"}
        fields = _merge_selected_fields(english_src, approved["fields"], safe_stale_keys)
        return ResolutionResult(
            lang=lang,
            status="stale",
            source_kind="stale_approved",
            fields=fields,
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
                "english_fallback_fields": ["eligibility_text", "benefit", "benefits_full", "rules"],
            },
        )

    # 2b. Inline base-record localized fields (e.g. demo_schemes.json *_te when overlay not yet seeded)
    inline = _extract_inline_fields(scheme, lang)
    if inline is not None and not candidate:
        fields = _merge_selected_fields(english_src, inline, set(english_src.keys()))
        return ResolutionResult(
            lang=lang,
            status="verified",
            source_kind="demo_inline",
            fields=fields,
            metadata={
                "lang": lang,
                "status": "verified",
                "source_hash": current_hash,
                "approved_by": SEEDED_BY_DEMO,
                "machine_translated": False,
                "machine_translation_note": None,
                "stale": False,
                "stale_notice": None,
            },
        )

    # 4 & 5. Pending machine-translated candidate (never verified)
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
        if val_status == "translated":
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

        # 6a. Candidate failed validation ("needs_review") -> English fallback
        return ResolutionResult(
            lang=lang,
            status="needs_review",
            source_kind="english",
            fields=english_src,
            metadata={
                "lang": lang,
                "status": "needs_review",
                "source_hash": current_hash,
                "validation_errors": list(candidate.get("validation_errors") or []),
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
