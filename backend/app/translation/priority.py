"""Deterministic Stage E priority-scheme selection and manifest validation."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .config import TARGET_LANGUAGES
from .hashing import compute_source_hash, extract_translatable_source

REPO_ROOT = Path(__file__).resolve().parents[3]
MASTER_DATASET_PATH = REPO_ROOT / "data" / "schemes" / "processed" / "master_schemes.json"
PRIORITY_MANIFEST_PATH = REPO_ROOT / "data" / "schemes" / "processed" / "priority_translation_manifest.json"

CENTRAL_SCHEME_COUNT = 50
ANDHRA_PRADESH_SCHEME_COUNT = 50
_SOURCE_METADATA_FIELDS = (
    "ministry",
    "department",
    "source_dataset",
    "source_id",
    "myscheme_url",
    "scraped_at",
)


def _has_value(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple, set)):
        return bool(value)
    return value is not None and bool(value)


def _metadata_score(scheme: dict[str, Any]) -> int:
    source_meta = scheme.get("source_meta")
    if not isinstance(source_meta, dict):
        return 0
    return sum(_has_value(source_meta.get(key)) for key in _SOURCE_METADATA_FIELDS)


def _source_completeness(scheme: dict[str, Any]) -> tuple[int, int]:
    source = extract_translatable_source(scheme)
    scalar_count = sum(
        bool(str(source.get(key) or "").strip())
        for key in ("name", "summary", "description", "benefit", "benefits_full", "eligibility_text")
    )
    structured_count = len(source["documents"]) + len(source["steps"]) + len(source["rules"])
    return scalar_count, structured_count


def _selection_rank(scheme: dict[str, Any]) -> tuple[Any, ...]:
    source_meta = scheme.get("source_meta")
    has_source_document = _has_value(scheme.get("source_document"))
    if isinstance(source_meta, dict):
        has_source_document = has_source_document or _has_value(source_meta.get("source_document"))
    scalar_count, structured_count = _source_completeness(scheme)
    return (
        -int(_has_value(scheme.get("official_url"))),
        -_metadata_score(scheme),
        -int(has_source_document),
        -int(_has_value(scheme.get("apply_url"))),
        -scalar_count,
        -structured_count,
        str(scheme["id"]),
    )


def _category_counts(schemes: list[dict[str, Any]]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for scheme in schemes:
        category = scheme.get("category")
        if not isinstance(category, str) or not category.strip():
            raise ValueError(f"Scheme {scheme.get('id')!r} has no canonical category")
        counts[category] += 1
    return dict(sorted(counts.items()))


def build_priority_manifest(master_schemes: list[dict[str, Any]]) -> dict[str, Any]:
    """Build the same 50 Central and 50 Andhra Pradesh IDs for the same master data."""
    ids = [str(scheme.get("id") or "") for scheme in master_schemes]
    if any(not scheme_id for scheme_id in ids) or len(ids) != len(set(ids)):
        raise ValueError("Master dataset must contain a non-empty, unique ID for every scheme")

    central = [
        scheme for scheme in master_schemes
        if scheme.get("level") == "Central" and scheme.get("state") == "All India"
    ]
    andhra_pradesh = [
        scheme for scheme in master_schemes
        if scheme.get("level") == "State" and scheme.get("state") == "Andhra Pradesh"
    ]
    if len(andhra_pradesh) != ANDHRA_PRADESH_SCHEME_COUNT:
        raise ValueError(
            "Expected exactly 50 Andhra Pradesh schemes; "
            f"found {len(andhra_pradesh)}"
        )

    central_counts = _category_counts(central)
    if not central_counts:
        raise ValueError("No Central Government categories are available")
    if len(central_counts) > CENTRAL_SCHEME_COUNT:
        raise ValueError("Cannot represent every Central category within the 50-scheme manifest")

    base_quota, remainder = divmod(CENTRAL_SCHEME_COUNT, len(central_counts))
    extra_categories = {
        category
        for category, _ in sorted(
            central_counts.items(),
            key=lambda item: (-item[1], item[0]),
        )[:remainder]
    }
    quotas = {
        category: base_quota + int(category in extra_categories)
        for category in central_counts
    }
    if any(central_counts[category] < quota for category, quota in quotas.items()):
        raise ValueError("A Central category does not contain enough schemes for its balanced quota")

    entries: list[dict[str, Any]] = []
    for category, quota in quotas.items():
        ranked = sorted(
            (scheme for scheme in central if scheme["category"] == category),
            key=_selection_rank,
        )
        for rank, scheme in enumerate(ranked[:quota], start=1):
            entries.append({
                "scheme_id": str(scheme["id"]),
                "name": str(scheme.get("name") or ""),
                "level": "Central",
                "state": "All India",
                "category": category,
                "source_hash": compute_source_hash(scheme),
                "selection_rationale": (
                    f"Balanced Central quota {quota} from {central_counts[category]} "
                    f"{category} schemes; deterministic source-strength rank {rank} prioritizes "
                    "an official URL, populated source metadata, source document, application URL, "
                    "and source completeness, with scheme ID as the final tie-breaker. "
                    "These are selection signals only and do not imply source verification."
                ),
            })

    for scheme in sorted(andhra_pradesh, key=lambda record: str(record["id"])):
        entries.append({
            "scheme_id": str(scheme["id"]),
            "name": str(scheme.get("name") or ""),
            "level": "State",
            "state": "Andhra Pradesh",
            "category": str(scheme["category"]),
            "source_hash": compute_source_hash(scheme),
            "selection_rationale": (
                "Included as part of the complete set of 50 Andhra Pradesh schemes requested; "
                "source verification status is not inferred."
            ),
        })

    ap_counts = _category_counts(andhra_pradesh)
    return {
        "version": 1,
        "source_dataset": "data/schemes/processed/master_schemes.json",
        "selection_policy": (
            "Select 50 Central schemes with near-equal quotas across every available category "
            "(remainder goes to categories with the most records, ties by category name); "
            "rank within category by official URL, source metadata, source document, application "
            "URL, source completeness, and finally scheme ID. Include all 50 Andhra Pradesh schemes."
        ),
        "central_count": CENTRAL_SCHEME_COUNT,
        "andhra_pradesh_count": ANDHRA_PRADESH_SCHEME_COUNT,
        "target_languages": list(TARGET_LANGUAGES),
        "planned_scheme_language_combinations": (
            CENTRAL_SCHEME_COUNT + ANDHRA_PRADESH_SCHEME_COUNT
        ) * len(TARGET_LANGUAGES),
        "central_category_distribution": quotas,
        "andhra_pradesh_category_distribution": ap_counts,
        "schemes": entries,
    }


def validate_priority_manifest(
    manifest: dict[str, Any],
    master_schemes: list[dict[str, Any]],
) -> None:
    """Reject stale, incomplete, duplicate, or manually altered priority manifests."""
    if not isinstance(manifest, dict) or not isinstance(manifest.get("schemes"), list):
        raise ValueError("Priority manifest must be an object with a schemes list")

    entries = manifest["schemes"]
    entry_ids = [str(entry.get("scheme_id") or "") for entry in entries if isinstance(entry, dict)]
    if len(entries) != 100 or len(entry_ids) != len(entries) or len(set(entry_ids)) != 100:
        raise ValueError("Priority manifest must contain exactly 100 entries with unique scheme IDs")

    central_entries = [
        entry for entry in entries
        if entry.get("level") == "Central" and entry.get("state") == "All India"
    ]
    ap_entries = [
        entry for entry in entries
        if entry.get("level") == "State" and entry.get("state") == "Andhra Pradesh"
    ]
    if len(central_entries) != CENTRAL_SCHEME_COUNT or len(ap_entries) != ANDHRA_PRADESH_SCHEME_COUNT:
        raise ValueError("Priority manifest must contain exactly 50 Central and 50 Andhra Pradesh schemes")

    master_by_id = {str(scheme["id"]): scheme for scheme in master_schemes}
    missing_ids = sorted(set(entry_ids) - set(master_by_id))
    if missing_ids:
        raise ValueError(f"Priority manifest contains IDs missing from master dataset: {missing_ids}")

    expected = build_priority_manifest(master_schemes)
    if manifest != expected:
        raise ValueError(
            "Priority manifest does not match the deterministic selection and current master data; "
            "regenerate it with data/prepare_priority_manifest.py"
        )


def load_priority_schemes(
    master_schemes: list[dict[str, Any]] | None = None,
    manifest_path: Path = PRIORITY_MANIFEST_PATH,
) -> list[dict[str, Any]]:
    """Load only manifest-selected schemes after validating against the current master dataset."""
    if master_schemes is None:
        master_schemes = json.loads(MASTER_DATASET_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validate_priority_manifest(manifest, master_schemes)
    master_by_id = {str(scheme["id"]): scheme for scheme in master_schemes}
    return [master_by_id[entry["scheme_id"]] for entry in manifest["schemes"]]
