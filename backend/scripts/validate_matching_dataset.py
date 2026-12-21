"""Validate FindBack ground-truth JSONL without modifying it."""
from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.ground_truth_dataset import load_jsonl, validate_dataset


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--image-root", type=Path, required=True)
    parser.add_argument("--require-splits", action="store_true")
    args = parser.parse_args()
    try:
        records = load_jsonl(args.dataset)
        report = validate_dataset(records, args.image_root, args.require_splits)
    except (OSError, ValueError) as exc:
        report = {"valid": False, "ready_for_evaluation": False,
                  "errors": [{"code": "load_error", "message": str(exc)}], "warnings": [], "counts": {}}
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("valid") else 1


if __name__ == "__main__":
    raise SystemExit(main())
