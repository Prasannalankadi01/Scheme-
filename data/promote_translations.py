"""Dry-run-first promotion of explicitly approved Stage E translations."""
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
    load_dataset_records,
    promote_approved_records,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Promote validated, approved translations from staging to active overlays."
    )
    parser.add_argument("--staging-overlay-dir", type=Path, required=True)
    parser.add_argument("--active-overlay-dir", type=Path, default=DEFAULT_TRANSLATIONS_DIR)
    parser.add_argument(
        "--scheme-id",
        action="append",
        dest="scheme_ids",
        default=None,
        help="Limit to a priority scheme ID (repeatable); defaults to all manifest schemes.",
    )
    parser.add_argument(
        "--languages",
        default=",".join(TARGET_LANGUAGES),
        help="Comma-separated target language codes.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write eligible records. Without this flag, the command only reports a dry run.",
    )
    parser.add_argument("--promoter", default="stage-e-promotion")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.scheme_ids and len(args.scheme_ids) != len(set(args.scheme_ids)):
        raise SystemExit("Duplicate --scheme-id values are not allowed")

    schemes = load_dataset_records(dataset="priority", scheme_ids=args.scheme_ids)
    if args.scheme_ids and len(schemes) != len(args.scheme_ids):
        found = {str(scheme["id"]) for scheme in schemes}
        missing = [scheme_id for scheme_id in args.scheme_ids if scheme_id not in found]
        raise SystemExit(f"Scheme IDs are not in the validated priority manifest: {missing}")

    languages = [value.strip() for value in args.languages.split(",") if value.strip()]
    report = promote_approved_records(
        schemes=schemes,
        staging_dir=args.staging_overlay_dir,
        active_dir=args.active_overlay_dir,
        languages=languages,
        dry_run=not args.apply,
        promoter=args.promoter,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
