"""Evaluate the text-only baseline on genuine labelled JSONL pairs.

Run from backend/: python scripts/evaluate_text_matching.py --dataset data/text_pairs.jsonl
The tool never creates examples and never treats incomplete candidate pools as ranking truth.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Support direct invocation as `python scripts/evaluate_text_matching.py` from backend/.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.text_matcher import (
    combine_item_text,
    compute_text_scores,
    text_scorer_configuration,
)
from app.config import settings
from app.ai.retrieval_metrics import evaluate_scored_pairs


def evaluate_records(records: list[dict[str, Any]], threshold: float, split: str = "test", k: int = 5) -> dict[str, Any]:
    if k < 1:
        raise ValueError("k must be at least 1")
    rows = [row for row in records if row.get("split", "test") == split]
    if not rows:
        return {"available": False, "reason": f"No labelled pairs in split '{split}'.", "pairs": 0}

    by_query: dict[str, list[dict[str, Any]]] = {}
    for index, row in enumerate(rows):
        label = row.get("label")
        if label not in (0, 1, False, True):
            raise ValueError(f"Record {index + 1}: label must be 0 or 1")
        for field in ("query_id", "candidate_id"):
            if field not in row:
                raise ValueError(f"Record {index + 1}: missing {field}")
        query_text = combine_item_text(row.get("query_title"), row.get("query_description"))
        candidate_text = combine_item_text(row.get("candidate_title"), row.get("candidate_description"))
        row_copy = dict(row)
        row_copy["_query_text"] = query_text
        row_copy["_candidate_text"] = candidate_text
        by_query.setdefault(str(row["query_id"]), []).append(row_copy)

    scored_pairs = []
    ranking_queries = []
    for query_id, group in by_query.items():
        scores = compute_text_scores(group[0]["_query_text"], [row["_candidate_text"] for row in group])
        scored_group = []
        for row, score in zip(group, scores):
            scored = {"query_id": query_id, "candidate_id": str(row["candidate_id"]),
                      "label": int(row["label"]), "label_kind": row.get("label_kind"), "score": score}
            scored_pairs.append(scored)
            scored_group.append({key: scored[key] for key in ("candidate_id", "label", "label_kind", "score")})
        if all(row.get("complete_candidate_set") is True for row in group):
            ranking_queries.append({"query_id": query_id, "candidates": scored_group})

    metrics = evaluate_scored_pairs(scored_pairs, ranking_queries, threshold, k,
                                    [query_id for query_id in by_query if query_id not in {q["query_id"] for q in ranking_queries}])
    return {
        "available": metrics["classification_available"],
        "reason": None if metrics["classification_available"] else "Pair metrics require both positive and negative labels.",
        "split": split,
        "pairs": len(rows),
        "threshold": metrics["threshold"],
        "precision": metrics["precision"],
        "recall": metrics["recall"],
        "f1": metrics["f1"],
        "accuracy": metrics["accuracy"],
        "confusion_matrix": metrics["confusion_matrix"],
        "ranking_metrics": ({"k": metrics["k"], "precision_at_k": metrics["precision_at_k"],
                             "recall_at_k": metrics["recall_at_k"],
                             "mean_reciprocal_rank": metrics["mean_reciprocal_rank"],
                             "queries": metrics["ranking_denominators"]["precision_at_k_queries"]}
                            if metrics["ranking_available"] else None),
        "ranking_metrics_reason": None if metrics["ranking_available"] else
            "Ranking metrics require complete_candidate_set=true for every query candidate group.",
        "error_analysis": metrics["error_analysis"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("data/labeled_text_pairs.jsonl"))
    parser.add_argument("--split", choices=("validation", "test"), default="test")
    parser.add_argument("--threshold", type=float, default=settings.MATCH_THRESHOLD)
    parser.add_argument("--k", type=int, default=5, help="K for Precision@K and Recall@K")
    args = parser.parse_args()
    if not args.dataset.exists():
        print(json.dumps({"available": False, "reason": f"Dataset not found: {args.dataset}", "pairs": 0,
                          "scorer": text_scorer_configuration()}, indent=2))
        return 0
    try:
        records = [json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
        result = evaluate_records(records, args.threshold, args.split, args.k)
    except (json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    result["scorer"] = text_scorer_configuration()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
