"""Atomic per-language overlay storage, status derivation, coverage, and demo seeding."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import (
    DEFAULT_TRANSLATIONS_DIR,
    SEEDED_BY_DEMO,
    SEEDED_PROVENANCE_NOTE,
    TARGET_LANGUAGES,
)
from .hashing import compute_source_hash
from .validator import extract_demo_telugu_fields, validate_scheme_translation


class OverlayCorruptError(RuntimeError):
    """Raised when an existing overlay JSON file is unreadable or malformed."""


def overlay_path(overlay_dir: Path, lang: str) -> Path:
    return overlay_dir / f"{lang}.json"


def empty_overlay(lang: str) -> dict[str, Any]:
    return {
        "version": 1,
        "language": lang,
        "schemes": {},
    }


def load_language_overlay(overlay_dir: Path, lang: str) -> dict[str, Any]:
    path = overlay_path(overlay_dir, lang)
    if not path.is_file():
        return empty_overlay(lang)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise OverlayCorruptError(f"Corrupt overlay JSON in {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("schemes"), dict):
        raise OverlayCorruptError(f"Invalid overlay schema in {path}")
    return data


def atomic_write_json(path: Path, payload: dict[str, Any], *, max_replace_retries: int = 5) -> None:
    """Write JSON UTF-8 cleanly via sibling temp file, fsync, .bak copy, and Windows-safe os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        bak_path = Path(f"{path}.bak")
        shutil.copy2(path, bak_path)

    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())

        for attempt in range(max_replace_retries):
            try:
                os.replace(tmp_path, path)
                return
            except PermissionError:
                if attempt == max_replace_retries - 1:
                    raise
                time.sleep(0.05 * (attempt + 1))
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def save_language_overlay(overlay_dir: Path, lang: str, data: dict[str, Any]) -> None:
    data["version"] = 1
    data["language"] = lang
    atomic_write_json(overlay_path(overlay_dir, lang), data)


def effective_entry_status(entry: dict[str, Any] | None, current_hash: str) -> str:
    """Determine live per-language status against current English source hash."""
    if not entry:
        return "pending"

    approved = entry.get("approved_fields")
    candidate = entry.get("pending_candidate")

    if isinstance(approved, dict) and approved.get("fields"):
        if approved.get("approved_source_hash") != current_hash:
            return "stale"
        return "verified"

    if isinstance(candidate, dict) and candidate.get("fields"):
        if candidate.get("source_hash") != current_hash:
            return "stale"
        val_status = candidate.get("validation_status")
        if val_status == "needs_review":
            return "needs_review"
        if val_status == "translated":
            return "translated"
        return "needs_review"

    raw_status = entry.get("status")
    if raw_status in ("pending", "translated", "needs_review", "verified", "stale"):
        return str(raw_status)
    return "pending"


def derive_scheme_status(per_lang_statuses: dict[str, str], target_langs: tuple[str, ...] = TARGET_LANGUAGES) -> str:
    """Derive scheme-level status across all 12 target languages."""
    statuses = [per_lang_statuses.get(lang, "pending") for lang in target_langs]
    if any(s == "stale" for s in statuses):
        return "stale"
    if any(s == "needs_review" for s in statuses):
        return "needs_review"
    if statuses and all(s == "verified" for s in statuses):
        return "verified"
    if statuses and all(s in ("translated", "verified") for s in statuses):
        return "translated"
    if any(s in ("translated", "verified") for s in statuses):
        return "partial"
    return "pending"


def compute_coverage_report(
    schemes: list[dict[str, Any]],
    overlay_dir: Path,
    target_langs: tuple[str, ...] = TARGET_LANGUAGES,
) -> dict[str, Any]:
    """Compute per-scheme and global status counts across all 12 target languages."""
    overlays = {lang: load_language_overlay(overlay_dir, lang)["schemes"] for lang in target_langs}
    global_lang_counts: dict[str, Counter[str]] = {lang: Counter() for lang in target_langs}
    scheme_status_counts: Counter[str] = Counter()
    scheme_rows: list[dict[str, Any]] = []

    for scheme in schemes:
        sid = str(scheme["id"])
        cur_hash = compute_source_hash(scheme)
        per_lang: dict[str, str] = {}
        counts: Counter[str] = Counter()
        for lang in target_langs:
            st = effective_entry_status(overlays[lang].get(sid), cur_hash)
            per_lang[lang] = st
            counts[st] += 1
            global_lang_counts[lang][st] += 1

        sch_status = derive_scheme_status(per_lang, target_langs)
        scheme_status_counts[sch_status] += 1
        completed = counts["translated"] + counts["verified"]
        summary_text = (
            f"{sid}: {completed} of {len(target_langs)} ready "
            f"({counts['translated']} translated, {counts['verified']} verified, "
            f"{counts['needs_review']} needs_review, {counts['stale']} stale, "
            f"{counts['pending']} pending) [scheme status: {sch_status}]"
        )
        scheme_rows.append({
            "scheme_id": sid,
            "scheme_status": sch_status,
            "completed_of_12": completed,
            "counts": dict(counts),
            "per_language": per_lang,
            "summary": summary_text,
        })

    return {
        "total_schemes": len(schemes),
        "target_languages_count": len(target_langs),
        "scheme_status_totals": dict(scheme_status_counts),
        "by_language": {lang: dict(c) for lang, c in global_lang_counts.items()},
        "schemes": scheme_rows,
    }


def seed_demo_telugu(
    demo_path: Path,
    overlay_dir: Path = DEFAULT_TRANSLATIONS_DIR,
) -> dict[str, Any]:
    """Explicitly & idempotently seed existing demo *_te text into translations/te.json."""
    demo_schemes = json.loads(demo_path.read_text(encoding="utf-8"))
    te_data = load_language_overlay(overlay_dir, "te")
    schemes_map: dict[str, Any] = te_data["schemes"]

    seeded = 0
    skipped = 0
    now = datetime.now(timezone.utc).isoformat()

    for scheme in demo_schemes:
        sid = str(scheme["id"])
        existing = schemes_map.get(sid)
        if isinstance(existing, dict) and isinstance(existing.get("approved_fields"), dict):
            skipped += 1
            continue

        cur_hash = compute_source_hash(scheme)
        te_fields = extract_demo_telugu_fields(scheme)
        val_res = validate_scheme_translation(scheme, "te", te_fields)
        schemes_map[sid] = {
            "status": "verified",
            "source_hash": cur_hash,
            "approved_fields": {
                "fields": te_fields,
                "approved_source_hash": cur_hash,
                "approved_by": SEEDED_BY_DEMO,
                "approved_at": now,
                "reviewer_note": SEEDED_PROVENANCE_NOTE,
            },
            "pending_candidate": None,
            "validation_warnings": val_res.warnings,
            "audit_log": [
                {
                    "action": "seeded_from_demo",
                    "by": SEEDED_BY_DEMO,
                    "at": now,
                    "note": SEEDED_PROVENANCE_NOTE,
                }
            ],
        }
        seeded += 1

    if seeded > 0 or not overlay_path(overlay_dir, "te").is_file():
        save_language_overlay(overlay_dir, "te", te_data)

    return {
        "seeded": seeded,
        "skipped": skipped,
        "overlay_file": str(overlay_path(overlay_dir, "te")),
    }
