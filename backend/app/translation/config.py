"""Constants and configuration loaders for Phase 4 scheme translations."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

TARGET_LANGUAGES: tuple[str, ...] = (
    "te", "hi", "ta", "kn", "ml", "bn", "mr", "gu", "pa", "or", "ur", "as"
)

ALL_LANGUAGES: tuple[str, ...] = ("en", *TARGET_LANGUAGES)

LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "te": "Telugu",
    "hi": "Hindi",
    "ta": "Tamil",
    "kn": "Kannada",
    "ml": "Malayalam",
    "bn": "Bengali",
    "mr": "Marathi",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "or": "Odia",
    "ur": "Urdu",
    "as": "Assamese",
}

LANGUAGE_STATUSES: tuple[str, ...] = (
    "pending",
    "translated",
    "needs_review",
    "verified",
    "stale",
)

SEEDED_BY_DEMO = "seeded_from_demo"
SEEDED_PROVENANCE_NOTE = (
    "Hand-written Telugu translation copied from the existing demo dataset; "
    "not independently reviewed as part of this phase."
)
STALE_NOTICE = "English source changed, translation under review"
MACHINE_TRANSLATED_NOTICE = "Machine-translated; English and the official site are authoritative."

SCALAR_TRANSLATABLE_FIELDS: tuple[str, ...] = (
    "name",
    "summary",
    "description",
    "benefit",
    "benefits_full",
    "eligibility_text",
)

DEFAULT_TRANSLATIONS_DIR = (
    Path(__file__).resolve().parents[3] / "data" / "schemes" / "processed" / "translations"
)
PRICING_CONFIG_PATH = Path(__file__).resolve().with_name("pricing_config.json")


@lru_cache(maxsize=4)
def load_pricing_config(config_path: str | Path | None = None) -> dict:
    """Load the external JSON pricing and estimation table."""
    path = Path(config_path) if config_path else PRICING_CONFIG_PATH
    return json.loads(path.read_text(encoding="utf-8"))
