"""Build or validate the Stage E priority-scheme manifest without external APIs."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.translation.overlay import atomic_write_json  # noqa: E402
from app.translation.priority import (  # noqa: E402
    MASTER_DATASET_PATH,
    PRIORITY_MANIFEST_PATH,
    build_priority_manifest,
    validate_priority_manifest,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build or validate the deterministic Stage E 50+50 scheme manifest."
    )
    parser.add_argument("--output", type=Path, default=PRIORITY_MANIFEST_PATH)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate the existing manifest against the current master dataset without writing.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    master_schemes = json.loads(MASTER_DATASET_PATH.read_text(encoding="utf-8"))
    if args.check:
        manifest = json.loads(args.output.read_text(encoding="utf-8"))
        validate_priority_manifest(manifest, master_schemes)
    else:
        manifest = build_priority_manifest(master_schemes)
        validate_priority_manifest(manifest, master_schemes)
        atomic_write_json(args.output, manifest)

    central = [row for row in manifest["schemes"] if row["level"] == "Central"]
    ap = [row for row in manifest["schemes"] if row["state"] == "Andhra Pradesh"]
    print(json.dumps({
        "manifest": str(args.output),
        "validated": True,
        "central_count": len(central),
        "central_category_distribution": manifest["central_category_distribution"],
        "andhra_pradesh_count": len(ap),
        "andhra_pradesh_ids": [row["scheme_id"] for row in ap],
        "unique_ids": len({row["scheme_id"] for row in manifest["schemes"]}),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
