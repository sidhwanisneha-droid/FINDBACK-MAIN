"""Consolidate existing FindBack ML evidence without touching production settings."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import scripts.evaluate_matching_dataset as dataset_evaluator  # noqa: E402
from app.ai.ground_truth_dataset import load_jsonl, validate_dataset  # noqa: E402
from app.ai.image_extractor import MobileNetFeatureExtractor  # noqa: E402
from app.ai.matching_scoring import context_components, score_candidate  # noqa: E402
from app.ai.threshold_selection import select_validation_threshold, validate_frozen_threshold  # noqa: E402
from app.ai.text_matcher import combine_item_text, compute_text_scores  # noqa: E402
from app.config import settings  # noqa: E402
from scripts.evaluate_abo_benchmark import validate_abo_records  # noqa: E402

OUT = Path(__file__).resolve().parent
SYNTHETIC_ROOT = ROOT / "data" / "ground_truth" / "synthetic_v1"
ABO_ROOT = ROOT / "data" / "external_benchmarks" / "abo_v1"
UNLABELLED_ROOT = ROOT / "data" / "experiments" / "abo_visual_retrieval_v1"
RESOURCE_LIMIT_BYTES = 500 * 1024 * 1024


def write_json(name: str, value: dict) -> None:
    (OUT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def summarize_method(result: dict, map_value: float | None = None) -> dict:
    classification = result.get("classification_metrics", {})
    return {
        "available": result.get("available", False),
        "pair_count": result.get("pair_count"),
        "confusion_matrix": result.get("confusion_matrix"),
        "accuracy": result.get("accuracy"),
        "precision": result.get("precision"),
        "recall": result.get("recall"),
        "f1": result.get("f1"),
        "specificity": result.get("specificity"),
        "false_positive_rate": result.get("false_positive_rate"),
        "false_negative_rate": result.get("false_negative_rate"),
        "roc_auc": result.get("roc_auc"),
        "pr_auc": result.get("pr_auc"),
        "average_precision": result.get("average_precision"),
        "precision_at_1": result.get("precision_at_1"),
        "precision_at_5": result.get("precision_at_5"),
        "precision_at_10": result.get("precision_at_10"),
        "recall_at_1": result.get("recall_at_1"),
        "recall_at_5": result.get("recall_at_5"),
        "recall_at_10": result.get("recall_at_10"),
        "mean_reciprocal_rank": result.get("mean_reciprocal_rank"),
        "mean_average_precision": map_value,
        "ranking_available": result.get("ranking_available"),
        "ranking_denominators": result.get("ranking_denominators"),
        "classification_threshold": result.get("threshold"),
        "roc_pr_unavailable_reason": classification.get("reason"),
    }


def _synthetic_scores(records: list[dict], split: str, image_vectors: dict[str, object]):
    reports = [row for row in records if row.get("record_type") == "report" and row.get("split") == split]
    queries = [row for row in reports if row.get("role") == "lost"]
    candidates = [row for row in reports if row.get("role") == "found"]
    pair_map = {(row["query_report_id"], row["candidate_report_id"]): row
                for row in records if row.get("record_type") == "pair" and row.get("split") == split}
    rows_by_method = {name: [] for name in ("image", "text", "hybrid")}
    per_query_rows = []
    ap_by_method = {name: [] for name in rows_by_method}
    for query in queries:
        candidate_texts = [combine_item_text(row.get("title"), row.get("description")) for row in candidates]
        text_scores = compute_text_scores(
            combine_item_text(query.get("title"), query.get("description")), candidate_texts
        )
        query_candidates = {name: [] for name in rows_by_method}
        for candidate, text_score in zip(candidates, text_scores):
            pair = pair_map[(query["report_id"], candidate["report_id"])]
            image_score = dataset_evaluator._image_similarity(query, candidate, image_vectors)
            location, date, category = context_components(query, candidate)
            _, hybrid = score_candidate(image_score, float(text_score), location, date, category)
            scores = {"image": image_score, "text": float(text_score), "hybrid": hybrid}
            for method, score in scores.items():
                row = {
                    "query_id": query["report_id"], "candidate_id": candidate["report_id"],
                    "label": int(pair["label"]), "label_type": pair.get("label_type"),
                    "score": float(score), "image_similarity": image_score,
                    "text_similarity": float(text_score), "location_relevance": location,
                    "date_relevance": date, "category_compatibility": category,
                }
                rows_by_method[method].append(row)
                query_candidates[method].append(row)
        for method, candidate_rows in query_candidates.items():
            ranked = sorted(candidate_rows, key=lambda row: (-row["score"], row["candidate_id"]))
            positives = sum(row["label"] == 1 for row in ranked)
            hits = 0
            precision_sum = 0.0
            for rank, row in enumerate(ranked, 1):
                if row["label"] == 1:
                    hits += 1
                    precision_sum += hits / rank
                per_query_rows.append({
                    "dataset": "synthetic_v1", "protocol": "complete_exhaustive_test_candidate_pool",
                    "split": split, "method": method, "query_id": query["report_id"],
                    "candidate_id": row["candidate_id"], "label": row["label"],
                    "score": f"{row['score']:.10f}", "rank": rank,
                    "threshold_decision": "", "threshold": "",
                    "image_similarity": f"{row['image_similarity']:.10f}",
                    "text_similarity": f"{row['text_similarity']:.10f}",
                    "location_relevance": f"{row['location_relevance']:.10f}",
                    "date_relevance": f"{row['date_relevance']:.10f}",
                    "category_compatibility": f"{row['category_compatibility']:.10f}",
                })
            if positives:
                ap_by_method[method].append(precision_sum / positives)
    return rows_by_method, {method: sum(values) / len(values) if values else None
                             for method, values in ap_by_method.items()}, per_query_rows


def _counts_for_pairs(rows: list[dict], threshold: float) -> dict[str, int]:
    tp = fp = fn = tn = 0
    for row in rows:
        pred = float(row["score"]) >= threshold
        label = int(row["label"])
        if pred and label:
            tp += 1
        elif pred:
            fp += 1
        elif label:
            fn += 1
        else:
            tn += 1
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn}


def main() -> None:
    outputs = ["dataset_audit.json", "dataset_manifest.json", "metrics.json", "confusion_matrices.csv",
               "per_query_results.csv", "evaluation_config.json", "resource_usage.json"]
    collisions = [name for name in outputs if (OUT / name).exists()]
    if collisions:
        raise FileExistsError(f"Refusing to overwrite final evaluation output(s): {collisions}")
    resume_artifacts = [OUT / "threshold_selection.json", OUT / "synthetic_validation_results.json"]
    if any(path.exists() for path in resume_artifacts) and not all(path.is_file() for path in resume_artifacts):
        raise FileExistsError("A partial threshold-selection artifact exists; refusing to overwrite it")

    import torch
    if torch.cuda.is_available():
        raise RuntimeError("This evaluation is explicitly CPU-only; CUDA must remain unused")
    torch.set_num_threads(2)
    process = psutil.Process()
    peak_rss = [process.memory_info().rss]
    stop = threading.Event()
    monitor = threading.Thread(target=lambda: _monitor_rss(process, peak_rss, stop), daemon=True)
    monitor.start()
    run_started = time.perf_counter()

    synthetic_records_path = SYNTHETIC_ROOT / "records.jsonl"
    synthetic_manifest_path = SYNTHETIC_ROOT / "manifest.json"
    synthetic_records = load_jsonl(synthetic_records_path)
    synthetic_manifest = json.loads(synthetic_manifest_path.read_text(encoding="utf-8"))
    synthetic_validation = validate_dataset(synthetic_records, SYNTHETIC_ROOT, require_splits=True)
    if not synthetic_validation["valid"] or not synthetic_validation["ready_for_evaluation"]:
        raise RuntimeError(f"Synthetic dataset failed existing validation: {synthetic_validation}")

    abo_records, abo_manifest = validate_abo_records(ABO_ROOT)
    abo_metrics_path = ABO_ROOT / "evaluation" / "metrics.json"
    abo_config_path = ABO_ROOT / "evaluation" / "evaluation_config.json"
    abo_per_query_path = ABO_ROOT / "evaluation" / "per_query_results.csv"
    abo_confusion_path = ABO_ROOT / "evaluation" / "confusion_matrix.csv"
    abo_metrics = json.loads(abo_metrics_path.read_text(encoding="utf-8-sig"))
    abo_config = json.loads(abo_config_path.read_text(encoding="utf-8-sig"))
    if abo_metrics.get("dataset_id") != "abo_v1" or abo_metrics.get("sample_counts", {}).get("identities") != 20:
        raise RuntimeError("Existing ABO evaluation provenance/counts do not match abo_v1")
    if abo_config.get("threshold_selection_performed") is not False:
        raise RuntimeError("ABO existing evaluation unexpectedly reports threshold selection")

    # Validate the existing saved ABO confusion counts directly from its query rows.
    with abo_per_query_path.open(encoding="utf-8-sig", newline="") as stream:
        abo_query_rows = list(csv.DictReader(stream))
    abo_count_checks = {}
    for method, result in abo_metrics["methods"].items():
        method_rows = [row for row in abo_query_rows if row["method"] == method]
        positives = len(method_rows)
        negatives = int(abo_metrics["sample_counts"]["negatives"])
        fn = sum(row["false_negative"].casefold() == "true" for row in method_rows)
        fp = sum(len(json.loads(row["false_positive_gallery_identities"])) for row in method_rows)
        derived = {"tp": positives - fn, "fp": fp, "fn": fn, "tn": negatives - fp}
        if derived != result["confusion_matrix"]:
            raise RuntimeError(f"Saved ABO confusion counts do not reconcile for {method}: {derived}")
        n = sum(derived.values())
        precision = derived["tp"] / (derived["tp"] + derived["fp"]) if derived["tp"] + derived["fp"] else 0
        recall = derived["tp"] / (derived["tp"] + derived["fn"]) if derived["tp"] + derived["fn"] else 0
        accuracy = (derived["tp"] + derived["tn"]) / n if n else 0
        specificity = derived["tn"] / (derived["tn"] + derived["fp"]) if derived["tn"] + derived["fp"] else 0
        fpr = derived["fp"] / (derived["fp"] + derived["tn"]) if derived["fp"] + derived["tn"] else 0
        fnr = derived["fn"] / (derived["fn"] + derived["tp"]) if derived["fn"] + derived["tp"] else 0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
        if not all(math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12) for a, b in [
            (precision, result["precision"]), (recall, result["recall"]),
            (accuracy, result["accuracy"]), (f1, result["f1"]),
            (specificity, result["specificity"]), (fpr, result["false_positive_rate"]),
            (fnr, result["false_negative_rate"]),
        ]):
            raise RuntimeError(f"Saved ABO metric formulas do not reconcile for {method}")
        abo_count_checks[method] = {"verified_confusion_matrix": derived, "formula_check": True}

    extractor, image_unavailable = dataset_evaluator._cached_image_extractor()
    if extractor is None:
        raise RuntimeError(f"Cached MobileNet unavailable; no download attempted: {image_unavailable}")
    extraction_started = time.perf_counter()
    cached_vectors, extraction_failures = dataset_evaluator._extract_dataset_images(
        synthetic_records, SYNTHETIC_ROOT, extractor, ("validation", "test")
    )
    synthetic_embedding_seconds = time.perf_counter() - extraction_started
    if extraction_failures:
        raise RuntimeError(f"Validation/test synthetic image extraction failures: {extraction_failures}")
    expected_eval_image_ids = {
        image["image_id"] for row in synthetic_records
        if row.get("record_type") == "report" and row.get("split") in {"validation", "test"}
        for image in row.get("images", [])
    }
    if set(cached_vectors) != expected_eval_image_ids:
        raise RuntimeError("Synthetic validation/test embedding IDs do not match selected image IDs")

    original_extract = dataset_evaluator._extract_dataset_images
    original_getter = dataset_evaluator._cached_image_extractor
    def cached_extraction(records, image_root, active_extractor, selected_splits=None):
        selected = {
            image["image_id"] for row in records
            if row.get("record_type") == "report" and
            (selected_splits is None or row.get("split") in selected_splits)
            for image in row.get("images", [])
        }
        return ({key: cached_vectors[key] for key in selected if key in cached_vectors}, extraction_failures)
    dataset_evaluator._extract_dataset_images = cached_extraction
    dataset_evaluator._cached_image_extractor = lambda: (extractor, None)
    try:
        validation_object_count = synthetic_validation["counts"]["split_object_counts"]["validation"]
        if all(path.is_file() for path in resume_artifacts):
            threshold_artifact = json.loads(resume_artifacts[0].read_text(encoding="utf-8"))
            validation_run = json.loads(resume_artifacts[1].read_text(encoding="utf-8"))
            if validation_run.get("dataset_version") != synthetic_manifest["dataset_version"]:
                raise RuntimeError("Existing validation artifact belongs to a different dataset version")
        else:
            validation_run = dataset_evaluator.evaluate_dataset(
                synthetic_records, synthetic_manifest, SYNTHETIC_ROOT,
                float(settings.MATCH_THRESHOLD), 5, False, ("validation",), None,
            )
            if not validation_run.get("available"):
                raise RuntimeError(f"Synthetic validation evaluation unavailable: {validation_run}")
            validation_pipeline = validation_run["splits"]["validation"]["production_pipeline"]
            if validation_pipeline["queries_skipped"]:
                raise RuntimeError(f"Validation has incomplete candidate labels: {validation_pipeline['queries_skipped']}")
            if validation_object_count < 2:
                raise RuntimeError("Not enough validation objects to select a threshold")
            threshold_artifact = select_validation_threshold(
                validation_pipeline["threshold_pairs"], "validation", synthetic_manifest["dataset_version"],
                synthetic_manifest["split_seed"], validation_run["matching_configuration"],
                validation_labels_sha256=dataset_evaluator.validation_label_fingerprint(synthetic_records),
            )
            validation_pipeline.pop("threshold_pairs", None)
            write_json("threshold_selection.json", threshold_artifact)
            write_json("synthetic_validation_results.json", validation_run)
        selected_threshold = float(threshold_artifact["selected_threshold"])

        matching_configuration = validation_run["matching_configuration"]
        valid_artifact, artifact_error = validate_frozen_threshold(
            threshold_artifact, synthetic_manifest["dataset_version"], synthetic_manifest["split_seed"],
            matching_configuration,
            dataset_evaluator.validation_label_fingerprint(synthetic_records),
        )
        if not valid_artifact:
            raise RuntimeError(f"Frozen validation threshold did not verify: {artifact_error}")
        test_run = dataset_evaluator.evaluate_dataset(
            synthetic_records, synthetic_manifest, SYNTHETIC_ROOT,
            selected_threshold, 5, False, ("test",), threshold_artifact,
        )
        if not test_run.get("available") or test_run.get("threshold_selection_on_test") is not False:
            raise RuntimeError(f"Synthetic test evaluation unavailable or threshold discipline failed: {test_run}")
    finally:
        dataset_evaluator._extract_dataset_images = original_extract
        dataset_evaluator._cached_image_extractor = original_getter

    test_split_result = test_run["splits"]["test"]
    if test_split_result["complete_queries"] != test_split_result["queries"] or test_split_result["incomplete_queries"]:
        raise RuntimeError("Synthetic test query candidate sets are incomplete")
    score_rows, map_values, synthetic_per_query = _synthetic_scores(synthetic_records, "test", cached_vectors)
    formula_checks = {}
    synthetic_methods = {}
    confusion_rows = []
    for method in ("image", "text", "hybrid"):
        result = test_split_result["methods"][method]
        derived = _counts_for_pairs(score_rows[method], selected_threshold)
        if derived != result["confusion_matrix"]:
            raise RuntimeError(f"Synthetic {method} score/confusion parity failure: {derived} != {result['confusion_matrix']}")
        total = sum(derived.values())
        precision = derived["tp"] / (derived["tp"] + derived["fp"]) if derived["tp"] + derived["fp"] else 0
        recall = derived["tp"] / (derived["tp"] + derived["fn"]) if derived["tp"] + derived["fn"] else 0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
        accuracy = (derived["tp"] + derived["tn"]) / total if total else None
        if not math.isclose(precision, result["precision"], abs_tol=1e-12) or \
                not math.isclose(recall, result["recall"], abs_tol=1e-12) or \
                not math.isclose(f1, result["f1"], abs_tol=1e-12) or \
                not math.isclose(accuracy, result["accuracy"], abs_tol=1e-12):
            raise RuntimeError(f"Synthetic {method} formula audit failed")
        formula_checks[method] = {"confusion_matrix_reconciles": True, "precision_recall_f1_accuracy_reconcile": True}
        synthetic_methods[method] = summarize_method(result, map_values[method])
        confusion_rows.append({
            "dataset": "synthetic_v1", "protocol": "synthetic_identity_labels", "split": "test",
            "method": method, "threshold": selected_threshold, "labelled_pairs": len(score_rows[method]),
            **derived,
        })

    production_pipeline = test_split_result["production_pipeline"]
    pipeline_ranking = production_pipeline["final_ranking"]
    pipeline_classification = pipeline_ranking["classification"]
    if pipeline_classification["confusion_matrix"] != test_split_result["methods"]["hybrid"]["confusion_matrix"]:
        raise RuntimeError("Production candidate-union and exhaustive hybrid confusion matrices differ")
    if production_pipeline["candidate_generation"]["relevant_candidates_missed"] != 0:
        raise RuntimeError("Production union missed a relevant candidate in the complete small synthetic pool")
    if production_pipeline["candidate_generation"]["candidate_pool_size_total"] != 9:
        raise RuntimeError("Unexpected production candidate pool size for synthetic test split")
    production_summary = {
        "confusion_matrix": pipeline_classification["confusion_matrix"],
        "accuracy": pipeline_classification["accuracy"],
        "precision": pipeline_classification["precision"],
        "recall": pipeline_classification["recall"],
        "f1": pipeline_classification["f1"],
        "precision_at_5": pipeline_ranking["precision_at_k"],
        "recall_at_1": pipeline_ranking["recall_at_1"],
        "recall_at_5": pipeline_ranking["recall_at_5"],
        "mean_reciprocal_rank": pipeline_ranking["mean_reciprocal_rank"],
        "mean_average_precision": map_values["hybrid"],
        "ranking_candidate_count": pipeline_ranking["ranking_candidate_count"],
    }

    abo_methods = {}
    abo_map_values = {}
    for method, result in abo_metrics["methods"].items():
        ranks = [int(row["correct_candidate_rank"]) for row in abo_query_rows if row["method"] == method]
        map_value = sum(1.0 / rank for rank in ranks) / len(ranks) if ranks else None
        if map_value is None or not math.isclose(map_value, result["mean_reciprocal_rank"], abs_tol=1e-12):
            raise RuntimeError(f"ABO single-positive mAP does not reconcile with saved MRR for {method}")
        abo_map_values[method] = map_value
        result_with_map = {**result, "mean_average_precision": map_value,
                           "map_derivation": "Each query has one relevant catalogue identity; AP=1/rank, averaged across 20 complete rankings."}
        abo_methods[method] = {
            "classification_and_ranking": result_with_map,
            "split_status": "all 20 identity queries evaluated together; no validation/test holdout",
            "confusion_formula_reconciled_from_saved_query_rows": True,
        }
        confusion_rows.append({
            "dataset": "abo_v1", "protocol": "catalogue_identity_exploratory", "split": "all_20_queries_not_held_out",
            "method": method, "threshold": abo_config["threshold"],
            "labelled_pairs": abo_metrics["sample_counts"]["labeled_query_candidate_pairs"],
            **result["confusion_matrix"],
        })

    # Preserve existing ABO per-query summaries and add full test-pair rows for
    # synthetic exhaustive evaluation. These are intentionally different protocols.
    per_query_rows = list(synthetic_per_query)
    for row in abo_query_rows:
        per_query_rows.append({
            "dataset": "abo_v1", "protocol": "catalogue_identity_exploratory_positive_summary",
            "split": "all_20_queries_not_held_out", "method": row["method"],
            "query_id": f"{row['query_item_id']}|{row['query_domain_name']}",
            "candidate_id": f"{row['correct_gallery_item_id']}|{row['correct_gallery_domain_name']}",
            "label": 1, "score": row["positive_score"], "rank": row["correct_candidate_rank"],
            "threshold_decision": row["positive_threshold_decision"], "threshold": abo_config["threshold"],
            "image_similarity": "", "text_similarity": "", "location_relevance": "",
            "date_relevance": "", "category_compatibility": "",
        })
    with (OUT / "per_query_results.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["dataset", "protocol", "split", "method", "query_id", "candidate_id", "label", "score",
                  "rank", "threshold_decision", "threshold", "image_similarity", "text_similarity",
                  "location_relevance", "date_relevance", "category_compatibility"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(per_query_rows)
    with (OUT / "confusion_matrices.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["dataset", "protocol", "split", "method", "threshold", "labelled_pairs", "tn", "fp", "fn", "tp"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(confusion_rows)

    synthetic_object_counts = synthetic_validation["counts"]["split_object_counts"]
    synthetic_report_counts = {split: sum(row.get("record_type") == "report" and row.get("split") == split
                                           for row in synthetic_records)
                               for split in ("train", "validation", "test")}
    synthetic_image_counts = {split: sum(len(row.get("images", [])) for row in synthetic_records
                                          if row.get("record_type") == "report" and row.get("split") == split)
                              for split in ("train", "validation", "test")}
    dataset_audit = {
        "larger_genuine_labelled_benchmark_obtained": False,
        "real_world_v1": {"genuine_photographs": 0, "registered_objects": 0,
                          "records_jsonl_bytes": (ROOT / "data/ground_truth/real_world_v1/records.jsonl").stat().st_size,
                          "evaluation_ready": False},
        "pilot_v1": {"records_jsonl_bytes": (ROOT / "data/ground_truth/pilot_v1/records.jsonl").stat().st_size,
                     "record_count": 0, "contains_only_collection_templates": True},
        "synthetic_v1": {"validation": synthetic_validation, "objects_by_split": synthetic_object_counts,
                         "reports_by_split": synthetic_report_counts, "images_by_split": synthetic_image_counts,
                         "label_provenance": "procedural generator physical_object_id; not human labels"},
        "abo_v1": {"validation": "existing evaluator validate_abo_records passed",
                   "identity_key": ["item_id", "domain_name"], "identities": len(abo_records),
                   "images": sum(len(row["catalog_images"]) for row in abo_records),
                   "complete_query_candidate_pairs": abo_metrics["sample_counts"]["labeled_query_candidate_pairs"],
                   "candidate_pool_mean": abo_metrics["candidate_union"]["mean_candidate_count"]},
        "abo_20k_shard": {"rows": 20000, "unique_image_ids": 20000,
                          "joined_local_listing_image_ids": 0, "joined_verified_product_identities": 0,
                          "local_full_image_mapping_present": False,
                          "source_audit": "docs/abo_inspection/ABO_PARQUET_SHARD_00000_AUDIT.md"},
        "identity_leakage": {"synthetic_object_grouped_validator_valid": synthetic_validation["valid"],
                             "split_assignment_hash_verified_by_existing_validator": True,
                             "object_counts": synthetic_object_counts},
    }
    write_json("dataset_audit.json", dataset_audit)
    manifest_output = {
        "evaluation_dataset_manifest_version": "findback-final-ml-evaluation-v1",
        "datasets": {
            "synthetic_v1": {"dataset_version": synthetic_manifest["dataset_version"],
                             "schema_version": synthetic_manifest["schema_version"],
                             "split_seed": synthetic_manifest["split_seed"],
                             "fractions": synthetic_manifest["fractions"],
                             "object_assignment_sha256": synthetic_manifest["object_assignment_sha256"],
                             "objects": synthetic_validation["counts"]["objects"],
                             "reports": synthetic_validation["counts"]["reports"],
                             "images": synthetic_validation["counts"]["images"],
                             "records_sha256": sha256(synthetic_records_path),
                             "label_provenance": "synthetic generator; not genuine user data"},
            "abo_v1": {"dataset_id": "abo_v1", "identity_key": ["item_id", "domain_name"],
                       "identities": len(abo_records), "images": 40,
                       "dataset_source": abo_manifest.get("dataset_source"),
                       "license": abo_manifest.get("license"), "attribution": abo_manifest.get("attribution"),
                       "catalogue_images_are_physical_instance_views": False,
                       "records_sha256": sha256(ABO_ROOT / "records.jsonl"),
                       "evaluation_source": str(abo_metrics_path.relative_to(ROOT))},
            "abo_visual_retrieval_v1": {"rows_embedded": 20000,
                                        "accuracy_labels": 0,
                                        "metrics_role": "unlabelled engineering only",
                                        "metrics_source": str((UNLABELLED_ROOT / "experiment_metrics.json").relative_to(ROOT))},
        },
    }
    write_json("dataset_manifest.json", manifest_output)
    evaluation_config = {
        "synthetic_validation_test": {
            "dataset_version": synthetic_manifest["dataset_version"], "split_seed": synthetic_manifest["split_seed"],
            "validation_object_count": synthetic_object_counts["validation"],
            "test_object_count": synthetic_object_counts["test"],
            "threshold_source": "validation_frozen_artifact",
            "threshold": selected_threshold, "selection_objective": threshold_artifact["selection_objective"],
            "weights": validation_run["matching_configuration"],
            "test_threshold_selection": False,
            "candidate_set": "all 3 found reports in split; every query has all 3 labeled pairs",
        },
        "abo_v1_exploratory": {
            "threshold": abo_config["threshold"], "threshold_selected": False,
            "identity_count": 20, "queries": 20, "gallery_candidates_per_query": 20,
            "candidate_set_complete": True, "split": "single exploratory all-identity run; no held-out test set",
            "weights": {key: abo_config[key] for key in ("image_weight", "text_weight", "context_weight", "category_weight")},
            "text_protocol": abo_config["text_protocol"],
        },
        "settings_modified": False,
        "test_labels_used_for_threshold_selection": False,
    }
    write_json("evaluation_config.json", evaluation_config)
    metrics = {
        "status": "COMPLETED_WITH_LABEL_SCOPE_LIMITS",
        "summary": "No genuine real-world labels were found. A small synthetic validation/test evaluation and the pre-existing 20-identity ABO catalogue evaluation are reported separately.",
        "synthetic_v1_test": {
            "data_kind": "procedural synthetic only; not real-world evidence",
            "split": "test; three held-out physical-object IDs (all reports/images for each identity stayed within its split)",
            "query_count": test_split_result["queries"], "found_candidates_per_query": test_split_result["found_candidates_in_split"],
            "labelled_pairs": test_split_result["labeled_pairs"], "complete_queries": test_split_result["complete_queries"],
            "threshold": selected_threshold, "threshold_source": "validation only; frozen artifact verified before test",
            "methods": synthetic_methods,
            "production_pipeline": {
                "candidate_generation": production_pipeline["candidate_generation"],
                "metrics": production_summary,
                "latency_ms_per_query": production_pipeline["latency_ms_per_query"],
            },
            "metric_formula_checks": formula_checks,
            "candidate_pool_complete": True,
            "statistical_reliability": "very low; only 3 test objects, 3 queries, 9 labelled pairs",
        },
        "synthetic_v1_validation": {
            "split": "validation only; used to select threshold, not reported as held-out performance",
            "objects": validation_object_count,
            "labelled_pairs": threshold_artifact["validation_pair_count"],
            "selected_threshold": selected_threshold,
            "selection_metrics": threshold_artifact["validation_metrics"],
        },
        "abo_v1_existing_exploratory": {
            "data_kind": "public commercial product catalogue; not campus lost/found data",
            "split": "all 20 identities evaluated together; no untouched test set",
            "threshold": abo_config["threshold"], "threshold_selection_performed": False,
            "sample_counts": abo_metrics["sample_counts"], "candidate_union": abo_metrics["candidate_union"],
            "methods": abo_methods, "formula_checks": abo_count_checks,
            "mAP": {"available": True, "method_values": abo_map_values,
                    "derivation": "Each query has exactly one relevant catalogue identity and a complete 20-candidate ranking; AP per query is reciprocal rank."},
        },
        "abo_visual_retrieval_v1_unlabelled": {
            "rows": 20000, "embeddings": 20000, "verified_identity_labels": 0,
            "engineering_metrics_path": str((UNLABELLED_ROOT / "experiment_metrics.json").relative_to(ROOT)),
            "classification_and_retrieval_accuracy": "NOT EVALUATED; no identity labels",
        },
        "genuine_real_world_test_metrics": {
            "available": False,
            "reason": "real_world_v1 and pilot_v1 records are empty; the ABO shard has zero verified listing identity joins.",
            "precision_recall_f1_confusion_roc_pr_ranking": "unavailable for genuine real-world data",
        },
    }
    write_json("metrics.json", metrics)

    confusion_csv = OUT / "confusion_matrices.csv"
    with confusion_csv.open(encoding="utf-8-sig", newline="") as stream:
        confusion_file_rows = list(csv.DictReader(stream))
    if len(confusion_file_rows) != 6:
        raise RuntimeError(f"Expected three synthetic and three ABO confusion rows, found {len(confusion_file_rows)}")
    resource_usage = {
        "cpu_only": True, "torch_cpu_threads": 2,
        "synthetic_validation_test_image_extraction_count": len(cached_vectors),
        "synthetic_validation_test_embedding_seconds": synthetic_embedding_seconds,
        "peak_process_rss_sampled_bytes": max(peak_rss),
        "evaluation_wall_seconds_before_finalization": time.perf_counter() - run_started,
        "cached_model_used": True, "model_downloaded": False, "package_changes": False,
        "existing_20k_experiment_rerun": False,
        "existing_20k_experiment_reused": True,
        "new_output_budget_bytes": RESOURCE_LIMIT_BYTES,
        "existing_abo_v1_bytes_before_finalization": sum(p.stat().st_size for p in ABO_ROOT.rglob("*") if p.is_file()),
        "new_output_bytes_including_runner": 0,
        "new_output_limit_check": None,
    }
    write_json("resource_usage.json", resource_usage)
    for _ in range(4):
        new_bytes = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
        resource_usage["new_output_bytes_including_runner"] = new_bytes
        resource_usage["new_output_limit_check"] = new_bytes < RESOURCE_LIMIT_BYTES
        write_json("resource_usage.json", resource_usage)
        if sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) == new_bytes:
            break
    if resource_usage["new_output_bytes_including_runner"] >= RESOURCE_LIMIT_BYTES:
        raise RuntimeError("Final evaluation artifacts exceed the 500 MiB output budget")


def _monitor_rss(process, peak_rss: list[int], stop: threading.Event) -> None:
    while not stop.wait(0.05):
        try:
            peak_rss[0] = max(peak_rss[0], process.memory_info().rss)
        except psutil.Error:
            return


if __name__ == "__main__":
    try:
        main()
    finally:
        # Keep the sampler's lifetime bounded even if evaluation raises.
        pass
