"""Deterministic English source extraction, deduplication, and hashing."""
from __future__ import annotations

import hashlib
import json
from typing import Any


def get_english_eligibility_text(scheme: dict[str, Any]) -> str:
    """Read top-level eligibility_text or source_meta.eligibility_text consistently."""
    top = str(scheme.get("eligibility_text") or "").strip()
    if top:
        return str(scheme.get("eligibility_text") or "")
    meta = scheme.get("source_meta") or {}
    if isinstance(meta, dict):
        return str(meta.get("eligibility_text") or "")
    return ""


def extract_translatable_source(scheme: dict[str, Any]) -> dict[str, Any]:
    """Extract canonical English translatable fields from a scheme record (excludes pages[])."""
    documents = {
        str(d["id"]): str(d.get("name") or "")
        for d in (scheme.get("documents") or [])
        if isinstance(d, dict) and d.get("id") is not None
    }
    steps = [
        {
            "title": str(s.get("title") or ""),
            "detail": str(s.get("detail") or ""),
        }
        for s in (scheme.get("steps") or [])
        if isinstance(s, dict)
    ]
    rules = {
        str(r["id"]): str(r.get("condition") or "")
        for r in (scheme.get("rules") or [])
        if isinstance(r, dict) and r.get("id") is not None and str(r.get("condition") or "").strip()
    }
    return {
        "name": str(scheme.get("name") or ""),
        "summary": str(scheme.get("summary") or ""),
        "description": str(scheme.get("description") or ""),
        "benefit": str(scheme.get("benefit") or ""),
        "benefits_full": str(scheme.get("benefits_full") or ""),
        "eligibility_text": get_english_eligibility_text(scheme),
        "documents": documents,
        "steps": steps,
        "rules": rules,
    }


def compute_source_hash(scheme: dict[str, Any]) -> str:
    """Return deterministic SHA-256 hex digest of English translatable fields."""
    canonical = extract_translatable_source(scheme)
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def extract_unique_prompt_payload(scheme: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Build minimal non-redundant source payload plus aliases when description/benefits_full duplicate summary/benefit."""
    src = extract_translatable_source(scheme)
    payload: dict[str, Any] = {
        "name": src["name"],
        "summary": src["summary"],
        "benefit": src["benefit"],
    }
    aliases: dict[str, str] = {}

    if src["description"].strip() == src["summary"].strip():
        aliases["description"] = "summary"
    elif src["description"].strip():
        payload["description"] = src["description"]

    if src["benefits_full"].strip() == src["benefit"].strip():
        aliases["benefits_full"] = "benefit"
    elif src["benefits_full"].strip():
        payload["benefits_full"] = src["benefits_full"]

    if src["eligibility_text"].strip():
        payload["eligibility_text"] = src["eligibility_text"]
    if src["documents"]:
        payload["documents"] = src["documents"]
    if src["steps"]:
        payload["steps"] = src["steps"]
    if src["rules"]:
        payload["rules"] = src["rules"]

    return payload, aliases


def restore_full_translated_fields(
    translated: dict[str, Any],
    aliases: dict[str, str],
) -> dict[str, Any]:
    """Expand deduplicated aliases (e.g. description -> summary) into full canonical shape."""
    out: dict[str, Any] = {
        "name": str(translated.get("name") or ""),
        "summary": str(translated.get("summary") or ""),
        "description": str(translated.get("description") or ""),
        "benefit": str(translated.get("benefit") or ""),
        "benefits_full": str(translated.get("benefits_full") or ""),
        "eligibility_text": str(translated.get("eligibility_text") or ""),
        "documents": dict(translated.get("documents") or {}),
        "steps": list(translated.get("steps") or []),
        "rules": dict(translated.get("rules") or {}),
    }
    for target_field, source_field in aliases.items():
        if not str(out.get(target_field) or "").strip() and str(out.get(source_field) or "").strip():
            out[target_field] = out[source_field]
    return out


def count_unique_prompt_chars(scheme: dict[str, Any]) -> int:
    """Count unique English characters that need LLM translation for a scheme."""
    payload, _ = extract_unique_prompt_payload(scheme)
    total = 0
    for key in ("name", "summary", "description", "benefit", "benefits_full", "eligibility_text"):
        total += len(str(payload.get(key) or ""))
    for val in (payload.get("documents") or {}).values():
        total += len(str(val or ""))
    for step in payload.get("steps") or []:
        total += len(str(step.get("title") or "")) + len(str(step.get("detail") or ""))
    for val in (payload.get("rules") or {}).values():
        total += len(str(val or ""))
    return total
