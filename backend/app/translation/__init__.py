"""Phase 4 multilingual scheme translation infrastructure (Stage A)."""
from .accounting import ApiCallBudgetExceeded, ApiCallLedger, compute_cost_report, extract_usage_tokens
from .batching import BatchPlan, compute_effective_safe_budget, plan_language_batches
from .config import (
    ALL_LANGUAGES,
    DEFAULT_TRANSLATIONS_DIR,
    LANGUAGE_NAMES,
    MACHINE_TRANSLATED_NOTICE,
    SEEDED_BY_DEMO,
    SEEDED_PROVENANCE_NOTE,
    STALE_NOTICE,
    TARGET_LANGUAGES,
    load_pricing_config,
)
from .hashing import compute_source_hash, count_unique_prompt_chars, extract_translatable_source
from .overlay import (
    OverlayCorruptError,
    atomic_write_json,
    compute_coverage_report,
    derive_scheme_status,
    effective_entry_status,
    load_language_overlay,
    save_language_overlay,
    seed_demo_telugu,
)
from .resolver import ResolutionResult, resolve_scheme_language
from .review import approve_candidate, get_review_detail, list_review_items, reject_candidate
from .translator import GeminiTranslationClient, TranslationClient, load_dataset_records, run_translation_pipeline
from .validator import (
    ValidationResult,
    calibrate_demo_validator,
    compare_backtranslation,
    extract_demo_telugu_fields,
    extract_number_multiset,
    normalize_digits,
    validate_scheme_translation,
)

__all__ = [
    "ALL_LANGUAGES",
    "ApiCallBudgetExceeded",
    "ApiCallLedger",
    "BatchPlan",
    "DEFAULT_TRANSLATIONS_DIR",
    "GeminiTranslationClient",
    "LANGUAGE_NAMES",
    "MACHINE_TRANSLATED_NOTICE",
    "OverlayCorruptError",
    "ResolutionResult",
    "SEEDED_BY_DEMO",
    "SEEDED_PROVENANCE_NOTE",
    "STALE_NOTICE",
    "TARGET_LANGUAGES",
    "TranslationClient",
    "ValidationResult",
    "approve_candidate",
    "atomic_write_json",
    "calibrate_demo_validator",
    "compare_backtranslation",
    "compute_cost_report",
    "compute_coverage_report",
    "compute_effective_safe_budget",
    "compute_source_hash",
    "count_unique_prompt_chars",
    "derive_scheme_status",
    "effective_entry_status",
    "extract_demo_telugu_fields",
    "extract_number_multiset",
    "extract_translatable_source",
    "extract_usage_tokens",
    "get_review_detail",
    "list_review_items",
    "load_dataset_records",
    "load_language_overlay",
    "load_pricing_config",
    "normalize_digits",
    "plan_language_batches",
    "reject_candidate",
    "resolve_scheme_language",
    "run_translation_pipeline",
    "save_language_overlay",
    "seed_demo_telugu",
    "validate_scheme_translation",
]
