"""CLI for scheme translation, demo Telugu seeding, validator calibration, and cost reporting."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.translation import (  # noqa: E402
    DEFAULT_TRANSLATIONS_DIR,
    TARGET_LANGUAGES,
    calibrate_demo_validator,
    load_dataset_records,
    revalidate_overlays,
    run_translation_pipeline,
    seed_demo_telugu,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Translate JanSahayak AI government schemes.")
    parser.add_argument("--dataset", choices=["demo", "master", "priority"], default="demo")
    parser.add_argument("--limit", type=int, default=None, help="Translate at most N schemes.")
    parser.add_argument(
        "--scheme-id",
        action="append",
        dest="scheme_ids",
        default=None,
        help="Target specific scheme ID (repeatable).",
    )
    parser.add_argument(
        "--languages",
        default=",".join(TARGET_LANGUAGES),
        help="Comma-separated target language codes (default: all 12).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Plan batches & costs without calling Gemini or writing.")
    parser.add_argument("--overlay-dir", type=Path, default=DEFAULT_TRANSLATIONS_DIR)
    parser.add_argument("--max-api-calls", type=int, default=None, help="Hard cap on Gemini API requests.")
    parser.add_argument("--model", default=None, help="Gemini model ID (e.g. gemini-3.1-flash-lite, gemini-3.8-flash).")
    parser.add_argument("--seed-demo", action="store_true", help="Seed existing demo *_te into translations/te.json.")
    parser.add_argument(
        "--verify-backtranslation",
        action="store_true",
        help="Run back-translation signal check on eligibility_text and benefits.",
    )
    parser.add_argument(
        "--backtranslation-langs",
        default=None,
        help="Optional comma-separated subset of languages for back-translation.",
    )
    parser.add_argument(
        "--backtranslation-fields",
        default="eligibility_text,benefit,benefits_full",
        help="Comma-separated fields for back-translation.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=180,
        help="Per-request timeout in seconds (default: 180).",
    )
    parser.add_argument(
        "--retry-429-backoff",
        type=float,
        default=5.0,
        help="Backoff seconds before single retry on HTTP 429 (default: 5.0).",
    )
    parser.add_argument(
        "--max-503-retries",
        type=int,
        default=1,
        help="Maximum bounded retries on HTTP 503 UNAVAILABLE (default: 1; set 0 to disable).",
    )
    parser.add_argument(
        "--retry-503-backoff",
        type=float,
        default=10.0,
        help="Backoff seconds before bounded retry on HTTP 503 UNAVAILABLE (default: 10.0).",
    )
    parser.add_argument(
        "--max-langs-per-batch",
        type=int,
        default=None,
        help="Optional cap on target languages per batch (e.g. 6).",
    )
    parser.add_argument(
        "--revalidate-only",
        action="store_true",
        help="Re-run offline validator against existing overlay candidates without calling Gemini.",
    )
    parser.add_argument(
        "--calibrate-demo",
        action="store_true",
        help="Run validator in report-only mode against data/rules/demo_schemes.json.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    demo_path = REPO_ROOT / "data" / "rules" / "demo_schemes.json"

    if args.calibrate_demo:
        report = calibrate_demo_validator(demo_path)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    if args.seed_demo:
        if args.dry_run:
            print(json.dumps({"dry_run": True, "action": "seed_demo", "demo_path": str(demo_path)}, indent=2))
            return 0
        seeded = seed_demo_telugu(demo_path, args.overlay_dir)
        print(json.dumps(seeded, ensure_ascii=False, indent=2))
        return 0

    langs = [x.strip() for x in args.languages.split(",") if x.strip()]
    invalid = [l for l in langs if l not in TARGET_LANGUAGES]
    if invalid:
        raise SystemExit(f"Unsupported target language(s): {invalid}. Allowed: {list(TARGET_LANGUAGES)}")

    bt_langs = (
        [x.strip() for x in args.backtranslation_langs.split(",") if x.strip()]
        if args.backtranslation_langs
        else None
    )
    if bt_langs:
        invalid_bt = [l for l in bt_langs if l not in TARGET_LANGUAGES]
        if invalid_bt:
            raise SystemExit(f"Unsupported backtranslation language(s): {invalid_bt}")
    bt_fields = tuple(x.strip() for x in args.backtranslation_fields.split(",") if x.strip())

    schemes = load_dataset_records(dataset=args.dataset, scheme_ids=args.scheme_ids, limit=args.limit)
    if args.revalidate_only:
        report = revalidate_overlays(
            schemes=schemes,
            languages=langs,
            overlay_dir=args.overlay_dir,
            dry_run=args.dry_run,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    res = run_translation_pipeline(
        schemes=schemes,
        languages=langs,
        overlay_dir=args.overlay_dir,
        model_id=args.model,
        max_api_calls=args.max_api_calls,
        dry_run=args.dry_run,
        verify_backtranslation=args.verify_backtranslation,
        backtranslation_languages=bt_langs,
        backtranslation_fields=bt_fields or ("eligibility_text", "benefit", "benefits_full"),
        timeout_seconds=args.timeout,
        retry_429_backoff_seconds=args.retry_429_backoff,
        max_503_retries=args.max_503_retries,
        retry_503_backoff_seconds=args.retry_503_backoff,
        max_langs_per_batch=args.max_langs_per_batch,
    )

    output = {
        "dry_run": res.dry_run,
        "model_id": res.model_id,
        "model_status": res.model_status,
        "effective_request_params": res.effective_request_params,
        "schemes_considered": res.schemes_considered,
        "schemes_processed": res.schemes_processed,
        "schemes_skipped": res.schemes_skipped,
        "stopped_due_to_budget": res.stopped_due_to_budget,
        "budget_message": res.budget_message,
        "unfinished_languages": res.unfinished_languages,
        "failed_requests": res.failed_requests,
        "planned_batches": res.planned_batches,
        "coverage_report": res.coverage_report,
        "cost_report": res.cost_report,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
