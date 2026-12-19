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

    schemes = load_dataset_records(dataset=args.dataset, scheme_ids=args.scheme_ids, limit=args.limit)
    res = run_translation_pipeline(
        schemes=schemes,
        languages=langs,
        overlay_dir=args.overlay_dir,
        model_id=args.model,
        max_api_calls=args.max_api_calls,
        dry_run=args.dry_run,
        verify_backtranslation=args.verify_backtranslation,
    )

    output = {
        "dry_run": res.dry_run,
        "model_id": res.model_id,
        "model_status": res.model_status,
        "schemes_considered": res.schemes_considered,
        "schemes_processed": res.schemes_processed,
        "schemes_skipped": res.schemes_skipped,
        "stopped_due_to_budget": res.stopped_due_to_budget,
        "budget_message": res.budget_message,
        "planned_batches": res.planned_batches,
        "coverage_report": res.coverage_report,
        "cost_report": res.cost_report,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
