"""Validation-only threshold selection and frozen-config verification."""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any


def select_validation_threshold(scored_pairs: list[dict[str, Any]], split: str,
                                dataset_version: str, split_seed: int,
                                configuration: dict[str, Any], step: float = 0.01,
                                validation_labels_sha256: str | None = None) -> dict[str, Any]:
    """Maximize micro F1 on validation labels; reject all other split names.

    Ties resolve by higher precision, then higher threshold (fewer positive predictions).
    The returned artifact is descriptive only; it never changes runtime settings.
    """
    if split != "validation":
        raise ValueError("Threshold selection is permitted only on the validation split")
    if not dataset_version or type(split_seed) is not int:
        raise ValueError("dataset_version and integer split_seed are required")
    if not scored_pairs:
        raise ValueError("Validation threshold selection requires positive and negative labels")
    for row in scored_pairs:
        try:
            score = float(row.get("score", float("nan")))
        except (TypeError, ValueError):
            score = float("nan")
        if (type(row.get("label")) is not int or row["label"] not in (0, 1)
                or not math.isfinite(score) or not 0.0 <= score <= 1.0):
            raise ValueError("Validation scores must be finite in [0,1] with integer binary labels")
    if {row["label"] for row in scored_pairs} != {0, 1}:
        raise ValueError("Validation threshold selection requires positive and negative labels")
    if not 0 < step <= 1:
        raise ValueError("step must be in (0, 1]")

    thresholds = [i * step for i in range(int(1 / step) + 1)]
    if thresholds[-1] < 1.0:
        thresholds.append(1.0)
    results = []
    for threshold in thresholds:
        tp = fp = fn = 0
        for row in scored_pairs:
            predicted = bool(row.get("retrieved", True)) and float(row["score"]) >= threshold
            label = int(row["label"])
            tp += int(predicted and label == 1)
            fp += int(predicted and label == 0)
            fn += int(not predicted and label == 1)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        results.append({"threshold": float(threshold), "precision": precision,
                        "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn})
    selected = max(results, key=lambda row: (row["f1"], row["precision"], row["threshold"]))
    return {
        "artifact_version": "findback-validation-threshold-v1",
        "source_split": "validation",
        "dataset_version": dataset_version,
        "split_seed": split_seed,
        "selection_objective": "maximum micro F1; ties use precision then higher threshold",
        "selected_threshold": selected["threshold"],
        "validation_metrics": selected,
        "validation_pair_count": len(scored_pairs),
        "threshold_grid_step": step,
        "configuration": configuration,
        "validation_labels_sha256": validation_labels_sha256,
        "selected_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_defaults_modified": False,
    }


def validate_frozen_threshold(artifact: dict[str, Any], dataset_version: str,
                              split_seed: int, configuration: dict[str, Any],
                              validation_labels_sha256: str | None = None) -> tuple[bool, str | None]:
    if artifact.get("artifact_version") != "findback-validation-threshold-v1":
        return False, "Unsupported threshold artifact version"
    if artifact.get("source_split") != "validation":
        return False, "Frozen threshold artifact must originate from validation, never test"
    if artifact.get("dataset_version") != dataset_version or artifact.get("split_seed") != split_seed:
        return False, "Threshold artifact dataset version or split seed does not match evaluation data"
    if artifact.get("configuration") != configuration:
        return False, "Threshold artifact matching configuration differs from current evaluation configuration"
    if (validation_labels_sha256 is not None and
            artifact.get("validation_labels_sha256") != validation_labels_sha256):
        return False, "Validation labels differ from the snapshot used to select the frozen threshold"
    try:
        threshold = float(artifact["selected_threshold"])
        if not 0 <= threshold <= 1:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return False, "Threshold artifact has an invalid selected threshold"
    return True, None
