"""Assign deterministic splits by physical object ID and write a derived dataset."""
from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.ground_truth_dataset import load_jsonl, split_dataset


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--image-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--train", type=float, default=0.70)
    parser.add_argument("--validation", type=float, default=0.15)
    parser.add_argument("--test", type=float, default=0.15)
    args = parser.parse_args()
    if args.output.resolve() == args.dataset.resolve():
        parser.error("--output must be a different path from --dataset; source datasets are never overwritten")
    try:
        records = load_jsonl(args.dataset)
        split_records, manifest = split_dataset(records, args.seed, args.train, args.validation,
                                                args.test, args.image_root)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
                                                for row in split_records), encoding="utf-8")
        manifest_path = args.output.with_suffix(args.output.suffix + ".manifest.json")
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"dataset": str(args.output), "manifest": str(manifest_path),
                          "evaluation_ready": manifest["evaluation_ready"],
                          "object_counts": manifest["object_counts"],
                          "excluded_cross_split_pair_count": manifest["excluded_cross_split_pair_count"],
                          "limitations": manifest["limitations"]}, indent=2))
        return 0 if manifest["validation"]["valid"] else 1
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
