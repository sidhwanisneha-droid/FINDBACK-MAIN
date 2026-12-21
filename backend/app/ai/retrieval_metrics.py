"""Shared threshold and complete-candidate-set retrieval metrics."""
from __future__ import annotations

import math
from typing import Any


def _counts(labels: list[int], predictions: list[bool]) -> dict[str, int]:
    return {
        "tp": sum(pred and label == 1 for pred, label in zip(predictions, labels)),
        "fp": sum(pred and label == 0 for pred, label in zip(predictions, labels)),
        "fn": sum((not pred) and label == 1 for pred, label in zip(predictions, labels)),
        "tn": sum((not pred) and label == 0 for pred, label in zip(predictions, labels)),
    }


def _classification_summary(counts: dict[str, int]) -> dict[str, float | int | None]:
    tp, fp, fn, tn = (counts[name] for name in ("tp", "fp", "fn", "tn"))
    positive = tp + fn
    negative = tn + fp
    predicted_positive = tp + fp
    predicted_negative = tn + fn
    precision = tp / predicted_positive if predicted_positive else 0.0
    recall = tp / positive if positive else None
    specificity = tn / negative if negative else None
    f1 = (2 * precision * recall / (precision + recall)
          if recall is not None and precision + recall else 0.0 if recall is not None else None)
    accuracy = (tp + tn) / (positive + negative) if positive + negative else None
    npv = tn / predicted_negative if predicted_negative else None
    balanced = ((recall + specificity) / 2
                if recall is not None and specificity is not None else None)
    mcc_denominator = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    mcc = ((tp * tn - fp * fn) / mcc_denominator if mcc_denominator else
           0.0 if positive and negative else None)
    return {
        **counts, "accuracy": accuracy, "precision": precision, "recall": recall,
        "sensitivity": recall, "f1": f1, "specificity": specificity,
        "false_positive_rate": fp / negative if negative else None,
        "false_negative_rate": fn / positive if positive else None,
        "negative_predictive_value": npv, "balanced_accuracy": balanced,
        "matthews_correlation_coefficient": mcc,
    }


def _curve_metrics(labels: list[int], scores: list[float]) -> dict[str, Any]:
    """Build tie-aware ROC and PR curves from continuous scores.

    Average precision is the step-wise sum of precision times recall increments.
    PR-AUC is separate trapezoidal integration over the reported PR operating points.
    ROC-AUC is trapezoidal area over grouped-score ROC points.
    """
    positives = sum(labels)
    negatives = len(labels) - positives
    if positives == 0 or negatives == 0:
        return {"roc_curve": None, "roc_auc": None, "precision_recall_curve": None,
                "average_precision": None, "pr_auc": None,
                "unavailable_reason": "ROC and PR areas require both positive and negative labels."}
    ordered = sorted(zip(scores, labels), key=lambda row: -row[0])
    roc = [{"threshold": None, "false_positive_rate": 0.0, "true_positive_rate": 0.0}]
    pr = [{"threshold": None, "precision": 1.0, "recall": 0.0}]
    tp = fp = 0
    index = 0
    average_precision = 0.0
    previous_recall = 0.0
    while index < len(ordered):
        threshold = ordered[index][0]
        while index < len(ordered) and ordered[index][0] == threshold:
            if ordered[index][1] == 1:
                tp += 1
            else:
                fp += 1
            index += 1
        recall = tp / positives
        precision = tp / (tp + fp) if tp + fp else 1.0
        fpr = fp / negatives
        roc.append({"threshold": float(threshold), "false_positive_rate": fpr,
                    "true_positive_rate": recall})
        pr.append({"threshold": float(threshold), "precision": precision, "recall": recall})
        average_precision += (recall - previous_recall) * precision
        previous_recall = recall
    roc_auc = sum(
        (roc[i]["false_positive_rate"] - roc[i - 1]["false_positive_rate"])
        * (roc[i]["true_positive_rate"] + roc[i - 1]["true_positive_rate"]) / 2
        for i in range(1, len(roc))
    )
    pr_auc = sum(
        (pr[i]["recall"] - pr[i - 1]["recall"])
        * (pr[i]["precision"] + pr[i - 1]["precision"]) / 2
        for i in range(1, len(pr))
    )
    return {"roc_curve": roc, "roc_auc": float(roc_auc),
            "precision_recall_curve": pr, "average_precision": float(average_precision),
            "pr_auc": float(pr_auc), "unavailable_reason": None}


def _classification_metrics(rows: list[dict[str, Any]], threshold: float,
                            threshold_step: float = 0.01) -> dict[str, Any]:
    labels = [row["label"] for row in rows]
    scores = [row["score"] for row in rows]
    retrieved = [bool(row.get("retrieved", True)) for row in rows]
    predictions = [is_retrieved and score >= threshold
                   for is_retrieved, score in zip(retrieved, scores)]
    counts = _counts(labels, predictions)
    summary = _classification_summary(counts)
    two_classes = set(labels) == {0, 1}
    confusion_matrix_2x2 = ({
        "row_axis": "actual label",
        "column_axis": "predicted label",
        "labels": ["negative (0)", "positive (1)"],
        "values": [[counts["tn"], counts["fp"]],
                   [counts["fn"], counts["tp"]]],
    } if two_classes else None)

    curve = _curve_metrics(labels, [score if is_retrieved else -1.0
                                    for score, is_retrieved in zip(scores, retrieved)])
    thresholds = {round(index * threshold_step, 8) for index in range(round(1 / threshold_step) + 1)}
    thresholds.add(float(threshold))
    threshold_curve = []
    for candidate_threshold in sorted(thresholds):
        row_counts = _counts(labels, [ok and score >= candidate_threshold
                                      for ok, score in zip(retrieved, scores)])
        row_metrics = _classification_summary(row_counts)
        threshold_curve.append({"threshold": candidate_threshold, **row_metrics})
    return {
        "available": bool(rows), "two_classes_available": two_classes,
        "threshold": threshold, "confusion_matrix": counts if rows else None,
        "confusion_matrix_2x2": confusion_matrix_2x2,
        "metrics": summary if rows else None,
        "roc_curve": curve["roc_curve"], "roc_auc": curve["roc_auc"],
        "precision_recall_curve": curve["precision_recall_curve"],
        "average_precision": curve["average_precision"], "pr_auc": curve["pr_auc"],
        "curve_unavailable_reason": curve["unavailable_reason"],
        "threshold_analysis": {"configured_threshold": threshold,
                               "configured_metrics": summary if rows else None,
                               "threshold_curve": threshold_curve if rows else None,
                               "selection_source": "not_selected_by_metric_calculation"},
        "zero_denominator_convention": {
            "precision": "0.0 when no positive predictions",
            "f1": "0.0 when precision and recall are both defined but sum to zero",
            "recall_sensitivity": "null when no actual positives",
            "specificity_fpr": "null when no actual negatives",
            "npv": "null when no negative predictions",
            "balanced_accuracy": "null unless both classes are present",
            "mcc": "0.0 for a zero denominator with both actual classes; null if one actual class is absent",
        },
    }


def evaluate_scored_pairs(
    scored_pairs: list[dict[str, Any]],
    ranking_queries: list[dict[str, Any]],
    threshold: float,
    k: int = 5,
    incomplete_query_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Compute pair classification and query-macro ranking metrics.

    Pair metrics use each explicitly labelled pair once (micro counts). Ranking
    metrics use only complete query candidate sets; Recall@K and MRR macro-average
    over queries with at least one relevant candidate. Precision@K macro-averages
    hits divided by min(K, candidate_count), including queries with no relevant item.
    """
    if k < 1:
        raise ValueError("k must be at least 1")

    if not math.isfinite(float(threshold)):
        raise ValueError("threshold must be finite")
    normalized_pairs = []
    for row in scored_pairs:
        label = row.get("label")
        score = row.get("score")
        if type(label) is not int or label not in (0, 1):
            raise ValueError("Scored pairs require integer binary labels")
        try:
            score = float(score)
        except (TypeError, ValueError) as exc:
            raise ValueError("Scored pairs require finite numeric scores") from exc
        if not math.isfinite(score):
            raise ValueError("Scored pairs require finite numeric scores")
        normalized_pairs.append({**row, "label": label, "score": score})
    scored_pairs = normalized_pairs
    classification = _classification_metrics(scored_pairs, threshold)
    predictions = [bool(row.get("retrieved", True)) and row["score"] >= threshold for row in scored_pairs]
    labels = [row["label"] for row in scored_pairs]
    has_two_classes = set(labels) == {0, 1}
    counts = classification["confusion_matrix"] or {"tp": 0, "fp": 0, "fn": 0, "tn": 0}

    false_positives = [row for row, predicted in zip(scored_pairs, predictions)
                       if predicted and int(row["label"]) == 0]
    false_negatives = [row for row, predicted in zip(scored_pairs, predictions)
                       if not predicted and int(row["label"]) == 1]
    hard_negative_pairs = {(str(row["query_id"]), str(row["candidate_id"])) for row in scored_pairs
                           if row.get("label_kind") == "hard_negative"}
    ranked_hard_negatives = []
    recalls_at_1 = []
    recalls_at_5 = []
    recalls_at_k = []
    precisions_at_k = []
    reciprocal_ranks = []
    relevant_count = candidate_count = 0
    no_relevant_queries = []
    missed_relevant = []

    included_queries = []
    rejected_incomplete_queries = [
        str(value.get("query_id")) if isinstance(value, dict) else str(value)
        for value in (incomplete_query_ids or [])
    ]
    for query in ranking_queries:
        if query.get("complete_candidate_set") is False:
            rejected_incomplete_queries.append(str(query["query_id"]))
            continue
        candidates = sorted(query["candidates"], key=lambda row: (-float(row["score"]), str(row["candidate_id"])))
        candidate_ids = [str(row["candidate_id"]) for row in candidates]
        if len(candidate_ids) != len(set(candidate_ids)):
            raise ValueError(f"Ranking query {query.get('query_id')} contains duplicate candidate IDs")
        if any(type(row.get("label")) is not int or row["label"] not in (0, 1)
               or not math.isfinite(float(row.get("score", float("nan")))) for row in candidates):
            raise ValueError("Ranking candidates require integer binary labels and finite numeric scores")
        included_queries.append(query)
        candidate_count += len(candidates)
        relevant = [row for row in candidates if int(row["label"]) == 1]
        relevant_total = int(query.get("relevant_total", len(relevant)))
        relevant_count += relevant_total
        if relevant_total == 0:
            no_relevant_queries.append(str(query["query_id"]))
        top_k = candidates[:k]
        precisions_at_k.append(sum(int(row["label"]) == 1 for row in top_k) / min(k, len(candidates)) if candidates else 0.0)
        top_1_ids = {str(row["candidate_id"]) for row in candidates[:1]}
        top_5_ids = {str(row["candidate_id"]) for row in candidates[:5]}
        relevant_ids = {str(row["candidate_id"]) for row in relevant}
        if relevant_total:
            recalls_at_1.append(len(relevant_ids & top_1_ids) / relevant_total)
            recalls_at_5.append(len(relevant_ids & top_5_ids) / relevant_total)
            recalls_at_k.append(len(relevant_ids & {str(row["candidate_id"]) for row in top_k}) / relevant_total)
            first_rank = next((i for i, row in enumerate(candidates, 1) if int(row["label"]) == 1), None)
            reciprocal_ranks.append(1.0 / first_rank if first_rank else 0.0)
            for rank, row in enumerate(candidates, 1):
                if int(row["label"]) == 1 and rank > k:
                    missed_relevant.append({"query_id": str(query["query_id"]),
                                            "candidate_id": str(row["candidate_id"]), "rank": rank,
                                            "score": float(row["score"])})
        for rank, row in enumerate(candidates[:k], 1):
            if (str(query["query_id"]), str(row["candidate_id"])) in hard_negative_pairs and int(row["label"]) == 0:
                ranked_hard_negatives.append({"query_id": str(query["query_id"]),
                                              "candidate_id": str(row["candidate_id"]),
                                              "rank": rank, "score": float(row["score"]),
                                              **row.get("components", {})})

    ranking_queries = included_queries
    ranking_available = bool(ranking_queries)
    summary = classification["metrics"] or {}
    return {
        "classification_available": has_two_classes,
        "classification_metrics": classification,
        "precision": summary.get("precision") if has_two_classes else None,
        "recall": summary.get("recall") if has_two_classes else None,
        "f1": summary.get("f1") if has_two_classes else None,
        "accuracy": summary.get("accuracy") if labels else None,
        "specificity": summary.get("specificity") if has_two_classes else None,
        "false_positive_rate": summary.get("false_positive_rate") if has_two_classes else None,
        "false_negative_rate": summary.get("false_negative_rate") if has_two_classes else None,
        "negative_predictive_value": summary.get("negative_predictive_value") if has_two_classes else None,
        "balanced_accuracy": summary.get("balanced_accuracy") if has_two_classes else None,
        "matthews_correlation_coefficient": summary.get("matthews_correlation_coefficient") if has_two_classes else None,
        "roc_auc": classification["roc_auc"], "average_precision": classification["average_precision"],
        "pr_auc": classification["pr_auc"],
        # Keep the public summary unavailable until both semantic classes exist;
        # the detailed classification block still exposes raw counts for auditing.
        "confusion_matrix": counts if has_two_classes else None,
        "confusion_matrix_2x2": classification["confusion_matrix_2x2"],
        "pair_count": len(scored_pairs),
        "threshold": threshold,
        "ranking_available": ranking_available,
        "queries": len(ranking_queries),
        "candidates": candidate_count,
        "relevant_items": relevant_count,
        "recall_at_1": sum(recalls_at_1) / len(recalls_at_1) if recalls_at_1 else None,
        "recall_at_5": sum(recalls_at_5) / len(recalls_at_5) if recalls_at_5 else None,
        "recall_at_10": _macro_recall_at(ranking_queries, 10),
        "precision_at_1": _macro_precision_at(ranking_queries, 1),
        "precision_at_5": _macro_precision_at(ranking_queries, 5),
        "precision_at_10": _macro_precision_at(ranking_queries, 10),
        "recall_at_k": sum(recalls_at_k) / len(recalls_at_k) if recalls_at_k else None,
        "precision_at_k": sum(precisions_at_k) / len(precisions_at_k) if precisions_at_k else None,
        "k": k,
        "mean_reciprocal_rank": sum(reciprocal_ranks) / len(reciprocal_ranks) if reciprocal_ranks else None,
        "ranking_denominators": {
            "recall_at_1_queries_with_relevant": len(recalls_at_1),
            "recall_at_5_queries_with_relevant": len(recalls_at_5),
            "recall_at_k_queries_with_relevant": len(recalls_at_k),
            "precision_at_k_queries": len(precisions_at_k),
            "mrr_queries_with_relevant": len(reciprocal_ranks),
        },
        "error_analysis": {
            "false_positives": [{"query_id": str(row["query_id"]), "candidate_id": str(row["candidate_id"]),
                                 "score": float(row["score"]), **row.get("components", {})} for row in false_positives],
            "false_negatives": [{"query_id": str(row["query_id"]), "candidate_id": str(row["candidate_id"]),
                                 "score": float(row["score"]), **row.get("components", {})} for row in false_negatives],
            "relevant_missed_after_k": missed_relevant,
            "confusing_hard_negatives_in_top_k": ranked_hard_negatives,
            "queries_without_relevant_candidates": no_relevant_queries,
            "incomplete_queries": sorted(set(rejected_incomplete_queries)),
        },
    }


def _macro_precision_at(queries: list[dict[str, Any]], k: int) -> float | None:
    values = []
    for query in queries:
        candidates = sorted(query["candidates"], key=lambda row: (-float(row["score"]), str(row["candidate_id"])))
        top = candidates[:k]
        values.append(sum(row["label"] == 1 for row in top) / min(k, len(candidates)) if candidates else 0.0)
    return sum(values) / len(values) if values else None


def _macro_recall_at(queries: list[dict[str, Any]], k: int) -> float | None:
    values = []
    for query in queries:
        candidates = query["candidates"]
        relevant = [row for row in candidates if row["label"] == 1]
        relevant_total = int(query.get("relevant_total", len(relevant)))
        if relevant_total:
            top_ids = {str(row["candidate_id"]) for row in sorted(
                candidates, key=lambda row: (-float(row["score"]), str(row["candidate_id"])))[:k]}
            values.append(sum(str(row["candidate_id"]) in top_ids for row in relevant) / relevant_total)
    return sum(values) / len(values) if values else None
