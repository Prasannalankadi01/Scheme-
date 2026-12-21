"""Human review CLI for inspecting, approving, or rejecting scheme translations."""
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
    approve_candidate,
    get_review_detail,
    list_review_items,
    load_dataset_records,
    reject_candidate,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Review and approve/reject scheme translations.")
    parser.add_argument("--overlay-dir", type=Path, default=DEFAULT_TRANSLATIONS_DIR)
    parser.add_argument("--dataset", choices=["demo", "master", "priority"], default="master")

    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List translated, needs_review, and stale entries.")
    p_list.add_argument("--status", default="translated,needs_review,stale")

    p_show = sub.add_parser("show", help="Show English side-by-side with candidate/approved fields.")
    p_show.add_argument("--scheme-id", required=True)
    p_show.add_argument("--lang", required=True)

    p_approve = sub.add_parser("approve", help="Promote pending_candidate into approved_fields.")
    p_approve.add_argument("--scheme-id", required=True)
    p_approve.add_argument("--lang", required=True)
    p_approve.add_argument("--reviewer", required=True)
    p_approve.add_argument("--note", default="")

    p_reject = sub.add_parser("reject", help="Reject pending_candidate while keeping approved_fields untouched.")
    p_reject.add_argument("--scheme-id", required=True)
    p_reject.add_argument("--lang", required=True)
    p_reject.add_argument("--reviewer", required=True)
    p_reject.add_argument("--note", default="")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.command == "list":
        statuses = tuple(s.strip() for s in args.status.split(",") if s.strip())
        items = list_review_items(overlay_dir=args.overlay_dir, statuses=statuses)
        print(json.dumps({"count": len(items), "items": items}, ensure_ascii=False, indent=2))
        return 0

    if args.command == "show":
        recs = load_dataset_records(dataset=args.dataset, scheme_ids=[args.scheme_id])
        if not recs:
            raise SystemExit(f"Scheme {args.scheme_id!r} not found in dataset {args.dataset!r}")
        detail = get_review_detail(recs[0], args.lang, overlay_dir=args.overlay_dir)
        if not detail:
            raise SystemExit(f"No overlay entry for {args.scheme_id!r} in {args.lang!r}")
        print(json.dumps(detail, ensure_ascii=False, indent=2))
        return 0

    if args.command == "approve":
        schemes = load_dataset_records(dataset=args.dataset, scheme_ids=[args.scheme_id])
        if not schemes:
            raise SystemExit(f"Scheme {args.scheme_id!r} not found in dataset {args.dataset!r}")
        res = approve_candidate(
            scheme=schemes[0],
            lang=args.lang,
            reviewer=args.reviewer,
            note=args.note,
            overlay_dir=args.overlay_dir,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "reject":
        res = reject_candidate(
            scheme_id=args.scheme_id,
            lang=args.lang,
            reviewer=args.reviewer,
            note=args.note,
            overlay_dir=args.overlay_dir,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
