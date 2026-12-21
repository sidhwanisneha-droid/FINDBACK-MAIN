"""Evaluate TF-IDF, MobileNet image, and production hybrid rankings on grouped data.

This exhaustive offline ranking evaluates scorer order over a complete split candidate
pool; it does not claim production latency or simulate a truncated top-k index.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from time import perf_counter
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import numpy as np

from app.ai.ground_truth_dataset import DATASET_SCHEMA_VERSION, load_jsonl, validate_dataset
from app.ai.image_extractor import MobileNetFeatureExtractor, get_image_extractor
from app.ai.matching_scoring import context_components, score_candidate
from app.ai.candidate_retrieval import retrieve_candidate_union
from app.ai.faiss_index import FaissSearchManager
from app.ai.retrieval_metrics import evaluate_scored_pairs
from app.ai.threshold_selection import select_validation_threshold, validate_frozen_threshold
from app.services.matching_service import normalize_compatible_embedding, exact_cosine_similarity
from app.ai.text_matcher import (
    TEXT_SCORER_VERSION,
    combine_item_text,
    compute_text_scores,
    text_scorer_configuration,
)
from app.config import settings


def _cached_image_extractor():
    """Return the current CPU MobileNet only when its weights are already cached.

    Evaluation never triggers a pretrained-weight download. Missing weights mark the
    image-only method unavailable while text and hybrid fallback evaluation continue.
    """
    try:
        import torch
        from torchvision import models
        weights = models.MobileNet_V3_Small_Weights.IMAGENET1K_V1
        checkpoint = Path(torch.hub.get_dir()) / "checkpoints" / Path(weights.url).name
        if not checkpoint.is_file():
            return None, "Pinned MobileNet weights are not present in the local Torch cache; no download attempted."
        extractor = get_image_extractor()
        if extractor.embedding_model_id != MobileNetFeatureExtractor.EMBEDDING_MODEL_ID:
            return None, "MobileNet extractor failed to load the expected embedding space."
        return extractor, None
    except Exception as exc:
        return None, f"MobileNet unavailable: {type(exc).__name__}"


def _extract_dataset_images(records: list[dict[str, Any]], image_root: Path, extractor,
                            selected_splits: tuple[str, ...] | None = None):
    original_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = image_root.resolve()
    vectors: dict[str, np.ndarray] = {}
    failures: list[dict[str, str]] = []
    try:
        for report in (row for row in records if row.get("record_type") == "report"):
            if selected_splits is not None and report.get("split") not in selected_splits:
                continue
            for image in report.get("images", []):
                try:
                    relative_path = str(image["path"]).replace("\\", "/")
                    settings.UPLOAD_DIR = (image_root.resolve() / "uploads"
                                           if relative_path.split("/", 1)[0].casefold() == "uploads"
                                           else image_root.resolve())
                    vector = np.asarray(extractor.extract_from_path(relative_path), dtype="float32").reshape(-1)
                    norm = float(np.linalg.norm(vector))
                    if (vector.size != 576 or not np.isfinite(vector).all() or
                            not np.isfinite(norm) or norm <= 1e-12):
                        raise ValueError("Invalid 576-dimensional MobileNet embedding")
                    vector /= norm
                    vectors[image["image_id"]] = vector
                except Exception as exc:
                    failures.append({"report_id": str(report.get("report_id")),
                                     "image_id": str(image.get("image_id")),
                                     "error": type(exc).__name__})
    finally:
        settings.UPLOAD_DIR = original_upload_dir
    return vectors, failures


def _report_vector(report: dict[str, Any], image_vectors: dict[str, np.ndarray]) -> list[np.ndarray]:
    return [image_vectors[image["image_id"]] for image in report.get("images", [])
            if image.get("image_id") in image_vectors]


def _production_report_vector(report: dict[str, Any], image_vectors: dict[str, np.ndarray]) -> np.ndarray | None:
    """Match production's single-image item field using only the first listed image.

    A failed first image remains unavailable; later images are not substituted, which
    would otherwise diverge from the live Item.image_path behavior.
    """
    images = report.get("images", [])
    if not images:
        return None
    return image_vectors.get(images[0].get("image_id"))


def _image_similarity(left: dict[str, Any], right: dict[str, Any], image_vectors: dict[str, np.ndarray]) -> float:
    left_vectors, right_vectors = _report_vector(left, image_vectors), _report_vector(right, image_vectors)
    if not left_vectors or not right_vectors:
        return 0.0
    return max(0.0, min(1.0, max(float(np.dot(a, b)) for a in left_vectors for b in right_vectors)))


def evaluate_split(records: list[dict[str, Any]], split: str, threshold: float, k: int,
                   image_vectors: dict[str, np.ndarray], image_method_available: bool,
                   image_failures: list[dict[str, str]]) -> dict[str, Any]:
    reports = {row["report_id"]: row for row in records if row.get("record_type") == "report" and row.get("split") == split}
    queries = [row for row in reports.values() if row.get("role") == "lost"]
    found = [row for row in reports.values() if row.get("role") == "found"]
    labels_by_query: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for pair in records:
        if pair.get("record_type") == "pair" and pair.get("split") == split:
            labels_by_query[pair["query_report_id"]][pair["candidate_report_id"]] = pair

    scored_by_method = {method: [] for method in ("text", "image", "hybrid")}
    ranking_by_method = {method: [] for method in ("text", "image", "hybrid")}
    incomplete_queries = []
    no_label_queries = []
    total_relevant = 0
    complete_pool_candidates = 0

    for query in queries:
        query_id = query["report_id"]
        candidate_labels = labels_by_query.get(query_id, {})
        if not candidate_labels:
            no_label_queries.append(query_id)
        complete = (bool(found) and set(candidate_labels) == {row["report_id"] for row in found}
                    and all(pair.get("complete_candidate_set") is True for pair in candidate_labels.values()))
        if not complete:
            incomplete_queries.append(query_id)
        text_scores = compute_text_scores(
            combine_item_text(query.get("title"), query.get("description")),
            [combine_item_text(candidate.get("title"), candidate.get("description")) for candidate in found],
        )
        candidates_for_ranking: dict[str, dict[str, Any]] = {}
        for candidate, text_score in zip(found, text_scores):
            image_score = _image_similarity(query, candidate, image_vectors)
            location, date, category = context_components(query, candidate)
            _, hybrid_score = score_candidate(image_score, text_score, location, date, category)
            pair = candidate_labels.get(candidate["report_id"])
            label = int(pair["label"]) if pair else None
            components = {"image_similarity": image_score, "text_similarity": text_score,
                          "location_relevance": location, "date_relevance": date,
                          "category_compatibility": category, "hybrid_score": hybrid_score}
            scores = {"text": text_score, "image": image_score, "hybrid": hybrid_score}
            if pair:
                for method, score in scores.items():
                    scored_by_method[method].append({
                        "query_id": query_id, "candidate_id": candidate["report_id"],
                        "label": label, "label_kind": pair["label_type"], "score": score,
                        "components": components if method == "hybrid" else {f"{method}_score": score},
                    })
            if complete and label is not None:
                candidates_for_ranking[candidate["report_id"]] = {
                    "candidate_id": candidate["report_id"], "label": label,
                    "label_kind": pair["label_type"], **scores,
                    "components": components,
                }
        if complete:
            complete_pool_candidates += len(candidates_for_ranking)
            total_relevant += sum(row["label"] == 1 for row in candidates_for_ranking.values())
            for method in ranking_by_method:
                ranking_by_method[method].append({
                    "query_id": query_id,
                    "candidates": [{"candidate_id": row["candidate_id"], "label": row["label"],
                                    "label_kind": row["label_kind"], "score": row[method],
                                    "components": row["components"]}
                                   for row in candidates_for_ranking.values()],
                })

    method_results = {}
    for method in ("text", "image", "hybrid"):
        if method == "image" and not image_method_available:
            reason = image_failures[0].get("error", "Image extractor unavailable.") if image_failures else "Image extractor unavailable."
            method_results[method] = {"available": False, "reason": reason}
            continue
        result = evaluate_scored_pairs(scored_by_method[method], ranking_by_method[method], threshold, k, incomplete_queries)
        result["available"] = bool(scored_by_method[method])
        if not scored_by_method[method]:
            result["reason"] = "No explicitly labelled pairs in this split."
        method_results[method] = result

    return {
        "split": split,
        "available": bool(queries and found and any(scored_by_method.values())),
        "queries": len(queries),
        "found_candidates_in_split": len(found),
        "labeled_pairs": len({(row["query_id"], row["candidate_id"]) for row in scored_by_method["text"]}),
        "complete_queries": len(ranking_by_method["text"]),
        "incomplete_queries": len(incomplete_queries),
        "queries_without_labels": no_label_queries,
        "complete_pool_candidates": complete_pool_candidates,
        "relevant_items_in_complete_pools": total_relevant,
        "methods": method_results,
        "excluded_or_failed_images": image_failures,
    }


def _latency_summary(samples: list[float]) -> dict[str, float | int | None]:
    if not samples:
        return {"queries": 0, "mean_ms": None, "p50_ms": None, "p95_ms": None}
    values = np.asarray(samples, dtype="float64")
    return {"queries": len(samples), "mean_ms": float(np.mean(values)),
            "p50_ms": float(np.percentile(values, 50)),
            "p95_ms": float(np.percentile(values, 95))}


def validation_label_fingerprint(records: list[dict[str, Any]]) -> str:
    """Stable digest of validation pair identities/labels and eligibility annotations."""
    rows = sorted(
        ({key: pair.get(key) for key in ("pair_id", "query_report_id", "candidate_report_id",
                                          "label", "label_type", "production_eligible",
                                          "complete_candidate_set")}
         for pair in records if pair.get("record_type") == "pair" and pair.get("split") == "validation"),
        key=lambda row: (str(row.get("query_report_id")), str(row.get("candidate_report_id")), str(row.get("pair_id"))),
    )
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def evaluate_production_pipeline_split(
    records: list[dict[str, Any]], split: str, threshold: float, k: int,
    image_vectors: dict[str, np.ndarray], image_method_available: bool,
    image_failures: list[dict[str, str]], image_candidate_limit: int = 100,
    text_candidate_limit: int = 100, candidate_k: int = 100, faiss_manager=None,
    image_embedding_model: str | None = None,
) -> dict[str, Any]:
    """Replay production filtering, two retrievers, candidate union and hybrid rerank.

    `production_eligible` is an annotation on each query/candidate pair that records
    whether production's active-status and cross-user filters would admit the report.
    Missing eligibility or incomplete pair labels makes candidate-recall metrics
    unavailable for that query rather than assuming every report is searchable.
    """
    if faiss_manager is None:
        faiss_manager = FaissSearchManager(dimension=576)
    image_method_available = (image_method_available and
                              image_embedding_model == MobileNetFeatureExtractor.EMBEDDING_MODEL_ID)
    reports = {row["report_id"]: row for row in records
               if row.get("record_type") == "report" and row.get("split") == split}
    all_queries = [row for row in reports.values() if row.get("role") == "lost"]
    all_found = [row for row in reports.values() if row.get("role") == "found"]
    labels_by_query: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for pair in records:
        if pair.get("record_type") == "pair" and pair.get("split") == split:
            labels_by_query[pair["query_report_id"]][pair["candidate_report_id"]] = pair

    ranking_queries = []
    threshold_pairs = []
    ranked_union_by_query = []
    complete_queries = []
    skipped_queries = []
    retrieval_misses = []
    image_hits = text_hits = union_hits = union_at_k_hits = 0
    relevant_total = relevant_at_k_total = 0
    candidate_pool_sizes = []
    image_latencies: list[float] = []
    text_latencies: list[float] = []
    hybrid_latencies: list[float] = []
    pipeline_latencies: list[float] = []
    image_only_count = text_only_count = both_count = 0

    for query in all_queries:
        query_id = query["report_id"]
        pairs = labels_by_query.get(query_id, {})
        is_complete = (
            bool(all_found)
            and set(pairs) == {candidate["report_id"] for candidate in all_found}
            and all(pair.get("complete_candidate_set") is True for pair in pairs.values())
        )
        if not is_complete:
            skipped_queries.append({"query_id": query_id, "reason": "Incomplete ground-truth candidate labels"})
            continue
        if any(not isinstance(pair.get("production_eligible"), bool) for pair in pairs.values()):
            skipped_queries.append({"query_id": query_id, "reason": "Missing query-specific production_eligible annotations"})
            continue
        complete_queries.append(query_id)
        eligible_found = [candidate for candidate in all_found
                          if pairs[candidate["report_id"]]["production_eligible"]]
        candidate_ids = [candidate["report_id"] for candidate in eligible_found]
        labels = {candidate_id: pairs[candidate_id] for candidate_id in candidate_ids}
        relevant_ids = {candidate_id for candidate_id, pair in labels.items() if int(pair["label"]) == 1}
        relevant_total += len(relevant_ids)

        query_text = combine_item_text(query.get("title"), query.get("description"))
        started_total = perf_counter()
        started_text = perf_counter()
        text_values = compute_text_scores(query_text, [
            combine_item_text(candidate.get("title"), candidate.get("description"))
            for candidate in eligible_found
        ])
        text_scores = dict(zip(candidate_ids, text_values))
        text_score_ms = (perf_counter() - started_text) * 1000.0

        started_image = perf_counter()
        query_vector = _production_report_vector(query, image_vectors)
        candidate_vectors = {}
        if image_method_available:
            for candidate in eligible_found:
                vector = _production_report_vector(candidate, image_vectors)
                if vector is not None:
                    # Production Item currently stores one image embedding per report.
                    candidate_vectors[candidate["report_id"]] = normalize_compatible_embedding(
                        vector, MobileNetFeatureExtractor.EMBEDDING_MODEL_ID,
                        MobileNetFeatureExtractor.EMBEDDING_MODEL_ID, 576,
                    )
        preparation_ms = (perf_counter() - started_image) * 1000.0

        retrieval = retrieve_candidate_union(
            query_vector=query_vector,
            candidate_ids=candidate_ids,
            candidate_vectors={key: value for key, value in candidate_vectors.items() if value is not None},
            text_scores=text_scores,
            faiss_manager=faiss_manager,
            image_limit=image_candidate_limit if image_method_available else 0,
            text_limit=text_candidate_limit,
        )
        image_ms = preparation_ms + retrieval["image_retrieval_ms"]
        text_ms = text_score_ms + retrieval["text_selection_ms"]
        union_ids = retrieval["candidate_ids"]
        candidate_pool_sizes.append(len(union_ids))
        image_set = set(retrieval["image_candidates"])
        text_set = set(retrieval["text_candidates"])
        image_hits += len(image_set & relevant_ids)
        text_hits += len(text_set & relevant_ids)
        union_hits += len(set(union_ids) & relevant_ids)
        candidate_at_k = set(retrieval["image_candidates"][:candidate_k]) | set(retrieval["text_candidates"][:candidate_k])
        union_at_k_hits += len(candidate_at_k & relevant_ids)
        relevant_at_k_total += len(relevant_ids)
        image_only_count += len(image_set - text_set)
        text_only_count += len(text_set - image_set)
        both_count += len(image_set & text_set)
        missed = sorted(relevant_ids - set(union_ids))
        for candidate_id in missed:
            retrieval_misses.append({"query_id": query_id, "candidate_id": candidate_id,
                                     "label_type": labels[candidate_id].get("label_type")})

        started_hybrid = perf_counter()
        final_rows = []
        candidate_by_id = {candidate["report_id"]: candidate for candidate in eligible_found}
        for candidate_id in union_ids:
            candidate = candidate_by_id[candidate_id]
            image_score = exact_cosine_similarity(query_vector, candidate_vectors.get(candidate_id))
            text_score = text_scores.get(candidate_id, 0.0)
            location, date, category = context_components(query, candidate)
            _, hybrid_score = score_candidate(image_score, text_score, location, date, category)
            components = {"image_similarity": image_score, "text_similarity": text_score,
                          "location_relevance": location, "date_relevance": date,
                          "category_compatibility": category, "hybrid_score": hybrid_score}
            final_rows.append({"candidate_id": candidate_id,
                               "label": int(labels[candidate_id]["label"]),
                               "label_kind": labels[candidate_id]["label_type"],
                               "score": hybrid_score, "components": components})
        final_rows.sort(key=lambda row: (-row["score"], str(row["candidate_id"])))
        ranked_union_by_query.append({"query_id": query_id, "candidates": final_rows})
        hybrid_ms = (perf_counter() - started_hybrid) * 1000.0
        total_ms = (perf_counter() - started_total) * 1000.0
        image_latencies.append(image_ms)
        text_latencies.append(text_ms)
        hybrid_latencies.append(hybrid_ms)
        pipeline_latencies.append(total_ms)

        # Unretrieved eligible candidates count as zero-score decisions for pair
        # classification, and remain in the recall denominator but not the ranked list.
        ranked_score_by_id = {row["candidate_id"]: row["score"] for row in final_rows}
        for candidate_id in candidate_ids:
            pair = labels[candidate_id]
            threshold_pairs.append({"query_id": query_id, "candidate_id": candidate_id,
                                    "pair_id": pair["pair_id"],
                                    "label": int(pair["label"]),
                                    "score": ranked_score_by_id.get(candidate_id, 0.0),
                                    "retrieved": candidate_id in ranked_score_by_id})
        ranking_queries.append({"query_id": query_id, "candidates": final_rows,
                                "relevant_total": len(relevant_ids)})

    # Classification must use the full explicitly labelled eligible pool, not only
    # retrieved IDs. Build its counts from threshold_pairs while keeping ranking rows
    # restricted to production's candidate union.
    pair_metrics = evaluate_scored_pairs(threshold_pairs, ranking_queries, threshold, k, skipped_queries)
    relevant_retrieved = union_hits
    return {
        "available": bool(complete_queries),
        "method": "production_candidate_union_then_hybrid_rerank",
        "ground_truth_complete_queries": len(complete_queries),
        "queries_skipped": skipped_queries,
        "candidate_generation": {
            "image_candidate_limit": image_candidate_limit if image_method_available else 0,
            "text_candidate_limit": text_candidate_limit,
            "candidate_k": candidate_k,
            "relevant_candidates_total": relevant_total,
            "relevant_candidates_retrieved": relevant_retrieved,
            "relevant_candidates_missed": len(retrieval_misses),
            "candidate_recall": relevant_retrieved / relevant_total if relevant_total else None,
            "candidate_recall_at_k": union_at_k_hits / relevant_at_k_total if relevant_at_k_total else None,
            "image_candidate_recall_at_limit": (image_hits / relevant_total
                                                 if relevant_total and image_method_available else None),
            "text_candidate_recall_at_limit": text_hits / relevant_total if relevant_total else None,
            "candidate_pool_size_total": sum(candidate_pool_sizes),
            "candidate_pool_size_mean": float(np.mean(candidate_pool_sizes)) if candidate_pool_sizes else None,
            "image_only_candidates": image_only_count,
            "text_only_candidates": text_only_count,
            "duplicate_candidates_in_both": both_count,
            "missed_relevant_candidates": retrieval_misses,
        },
        "final_ranking": {
            "threshold": threshold,
            "ranking_queries": pair_metrics["queries"],
            "ranking_candidate_count": pair_metrics["candidates"],
            "relevant_items_denominator": pair_metrics["relevant_items"],
            "recall_at_1": pair_metrics["recall_at_1"],
            "recall_at_5": pair_metrics["recall_at_5"],
            "mean_reciprocal_rank": pair_metrics["mean_reciprocal_rank"],
            "precision_at_k": pair_metrics["precision_at_k"],
            "k": k,
            "classification": {"precision": pair_metrics["precision"], "recall": pair_metrics["recall"],
                               "f1": pair_metrics["f1"], "accuracy": pair_metrics["accuracy"],
                               "confusion_matrix": pair_metrics["confusion_matrix"]},
            "error_analysis": pair_metrics["error_analysis"],
            "ranked_union_by_query": ranked_union_by_query,
        },
        "latency_ms_per_query": {
            "image_retrieval": (_latency_summary(image_latencies) if image_method_available
                                 else _latency_summary([])),
            "text_retrieval": _latency_summary(text_latencies),
            "hybrid_ranking": _latency_summary(hybrid_latencies),
            "total_pipeline": _latency_summary(pipeline_latencies),
            "methodology": "Wall-clock perf_counter; includes per-query text scoring/selection, compatible-vector preparation, FAISS search, exact union scoring and final sort; excludes one-time dataset image embedding extraction and IO outside the query loop.",
        },
        "image_method_available": image_method_available,
        "image_unavailable_reason": None if image_method_available else (
            image_failures[0].get("error") if image_failures else "Compatible MobileNet vectors unavailable"
        ),
        "threshold_pairs": threshold_pairs,
    }


def evaluate_dataset(records: list[dict[str, Any]], manifest: dict[str, Any], image_root: Path,
                     threshold: float, k: int, allow_limited: bool = False,
                     requested_splits: tuple[str, ...] = ("validation", "test"),
                     threshold_config: dict[str, Any] | None = None) -> dict[str, Any]:
    validation = validate_dataset(records, image_root, require_splits=True)
    dataset_version = manifest.get("dataset_version")
    if not validation["valid"]:
        return {"available": False, "reason": "Dataset validation failed.", "validation": validation}
    if not validation["ready_for_evaluation"] and not allow_limited:
        return {"available": False, "reason": "Dataset validation reports insufficient or imbalanced grouped data.",
                "limitations": validation.get("limitations", []), "validation": validation}
    if not dataset_version or any(row.get("dataset_version") != dataset_version for row in records):
        return {"available": False, "reason": "Manifest and JSONL dataset versions do not agree.", "validation": validation}
    if manifest.get("schema_version") != DATASET_SCHEMA_VERSION:
        return {"available": False, "reason": "Unsupported split manifest schema version.", "validation": validation}
    actual_assignment = {}
    for row in records:
        if row.get("record_type") == "report":
            actual_assignment[row["physical_object_id"]] = row["split"]
    assignment_hash = hashlib.sha256(json.dumps(actual_assignment, sort_keys=True).encode()).hexdigest()
    if type(manifest.get("split_seed")) is not int or manifest.get("object_assignment_sha256") != assignment_hash:
        return {"available": False, "reason": "Split manifest seed or object assignment hash is missing/mismatched.",
                "validation": validation}
    if not manifest.get("evaluation_ready") and not allow_limited:
        return {"available": False, "reason": "Split manifest is marked not evaluation-ready; pass --allow-limited only for exploratory diagnostics.",
                "limitations": manifest.get("limitations", []), "validation": validation}

    extractor, image_unavailable_reason = _cached_image_extractor()
    if extractor:
        image_vectors, image_failures = _extract_dataset_images(records, image_root, extractor, requested_splits)
        image_model = extractor.embedding_model_id
    else:
        image_vectors, image_failures = {}, [{"error": image_unavailable_reason or "No cached MobileNet model."}]
        image_model = None

    matching_configuration = {
        "text_scorer_version": TEXT_SCORER_VERSION,
        "image_embedding_model": image_model,
        "image_weight": float(settings.IMAGE_WEIGHT),
        "text_weight": float(settings.TEXT_WEIGHT),
        "context_weight": float(settings.CONTEXT_WEIGHT),
        "category_weight": float(settings.CATEGORY_WEIGHT),
        "image_candidate_limit": max(0, int(getattr(settings, "IMAGE_CANDIDATE_LIMIT", 100))),
        "text_candidate_limit": max(0, int(getattr(settings, "TEXT_CANDIDATE_LIMIT", 100))),
        "retrieval_union_version": "production-candidate-union-v1",
    }
    if threshold_config is not None:
        valid_config, config_error = validate_frozen_threshold(
            threshold_config, dataset_version, manifest["split_seed"], matching_configuration,
            validation_label_fingerprint(records),
        )
        if not valid_config:
            return {"available": False, "reason": config_error, "validation": validation}
        threshold = float(threshold_config["selected_threshold"])
    allowed_splits = {"validation", "test"}
    if not requested_splits or not set(requested_splits) <= allowed_splits:
        return {"available": False, "reason": "requested_splits must contain validation and/or test only"}

    splits = {}
    for split in requested_splits:
        split_result = evaluate_split(records, split, threshold, k, image_vectors,
                                      image_method_available=extractor is not None,
                                      image_failures=image_failures)
        production_pipeline = evaluate_production_pipeline_split(
            records, split, threshold, k, image_vectors, extractor is not None,
            image_failures, matching_configuration["image_candidate_limit"],
            matching_configuration["text_candidate_limit"], candidate_k=k,
            image_embedding_model=image_model,
        )
        split_result["production_pipeline"] = production_pipeline
        splits[split] = split_result
    return {
        "available": any(value["available"] for value in splits.values()),
        "dataset_schema_version": DATASET_SCHEMA_VERSION,
        "dataset_version": dataset_version,
        "split_seed": manifest.get("split_seed"),
        "split_configuration": manifest.get("fractions"),
        "scorer_version": TEXT_SCORER_VERSION,
        "text_scorer_configuration": text_scorer_configuration(),
        "embedding_provenance": image_model,
        "retrieval_method": "exhaustive exact candidate ranking within each object-grouped split",
        "evaluation_methods": {
            "exhaustive": "all found candidates in split scored and ranked",
            "production_pipeline": "active/cross-user eligible candidate pairs, shared top-list retrieval helper, image/text union, shared hybrid scorer and deterministic rerank",
        },
        "configuration": {
            "threshold": threshold,
            "k": k,
            "image_weight": settings.IMAGE_WEIGHT,
            "text_weight": settings.TEXT_WEIGHT,
            "context_weight": settings.CONTEXT_WEIGHT,
            "category_weight": settings.CATEGORY_WEIGHT,
            "match_threshold": settings.MATCH_THRESHOLD,
            "image_signals_used": image_model is not None,
        },
        "matching_configuration": matching_configuration,
        "threshold_source": ("validation_frozen_artifact" if threshold_config is not None
                             else "explicit_or_existing_default; not selected by this run"),
        "threshold_selection_on_test": False,
        "frozen_threshold_artifact_version": threshold_config.get("artifact_version") if threshold_config else None,
        "evaluation_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "validation": validation,
        "limitations": list(dict.fromkeys([*(manifest.get("limitations", [])),
                                             *(validation.get("limitations", []))])),
        "splits": splits,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--image-root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--threshold", type=float,
                        help="Exploratory threshold; test evaluation requires a validation-frozen artifact")
    parser.add_argument("--threshold-config", type=Path,
                        help="Validation-selected frozen threshold JSON required for test evaluation")
    parser.add_argument("--select-validation-threshold", action="store_true",
                        help="Select maximum-F1 hybrid threshold using validation only and write an artifact")
    parser.add_argument("--threshold-output", type=Path,
                        help="Output artifact path required with --select-validation-threshold")
    parser.add_argument("--split", choices=("both", "validation", "test"), default="both")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--allow-limited", action="store_true",
                        help="Run exploratory output despite small/imbalanced split warnings")
    args = parser.parse_args()
    if args.k < 1 or (args.threshold is not None and not 0 <= args.threshold <= 1):
        parser.error("--k must be positive and --threshold, when supplied, must be in [0,1]")
    if args.select_validation_threshold:
        if args.split == "test" or args.threshold_config is not None or args.threshold is not None:
            parser.error("Threshold selection runs on validation only; do not pass test split, threshold, or threshold config")
        if args.threshold_output is None:
            parser.error("--threshold-output is required for validation threshold selection")
    elif args.threshold_output is not None:
        parser.error("--threshold-output requires --select-validation-threshold")
    if args.split in ("test", "both") and args.threshold_config is None and not args.select_validation_threshold:
        parser.error("Test evaluation requires --threshold-config created from validation")
    if args.threshold_config is not None and args.threshold is not None:
        parser.error("Do not override the threshold stored in --threshold-config")
    manifest_path = args.manifest or args.dataset.with_suffix(args.dataset.suffix + ".manifest.json")
    try:
        records = load_jsonl(args.dataset)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if args.select_validation_threshold and args.threshold_output.resolve() in {
            args.dataset.resolve(), manifest_path.resolve()
        }:
            parser.error("Threshold output must not overwrite dataset or split manifest")
        if args.select_validation_threshold and args.threshold_output.exists():
            parser.error("Threshold output already exists; choose a new path to preserve previous artifacts")
        threshold_config = (json.loads(args.threshold_config.read_text(encoding="utf-8"))
                            if args.threshold_config else None)
        threshold = (float(threshold_config["selected_threshold"]) if threshold_config
                     else args.threshold if args.threshold is not None else float(settings.MATCH_THRESHOLD))
        splits = ("validation",) if args.select_validation_threshold else (
            ("validation",) if args.split == "validation" else
            ("test",) if args.split == "test" else ("validation", "test")
        )
        result = evaluate_dataset(records, manifest, args.image_root, threshold, args.k,
                                  args.allow_limited or args.select_validation_threshold,
                                  splits, threshold_config)
        if args.select_validation_threshold and result.get("available"):
            pipeline = result["splits"]["validation"]["production_pipeline"]
            validation_object_count = result["validation"]["counts"]["split_object_counts"]["validation"]
            if validation_object_count < 2:
                result = {"available": False,
                          "reason": "Validation threshold selection requires at least two validation physical objects.",
                          "validation_objects": validation_object_count}
            elif pipeline["queries_skipped"]:
                result = {"available": False,
                          "reason": "Cannot select a threshold: validation contains incomplete or unannotated production candidate sets.",
                          "skipped_queries": pipeline["queries_skipped"]}
            else:
                artifact = select_validation_threshold(
                    pipeline["threshold_pairs"], "validation", result["dataset_version"],
                    result["split_seed"], result["matching_configuration"],
                    validation_labels_sha256=validation_label_fingerprint(records),
                )
                args.threshold_output.parent.mkdir(parents=True, exist_ok=True)
                args.threshold_output.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
                result = {"available": True, "threshold_artifact": str(args.threshold_output),
                          "artifact": artifact,
                          "test_evaluated": False,
                          "message": "Threshold selected from validation only; runtime production defaults were not changed."}
        elif args.select_validation_threshold:
            result = {"available": False, "reason": result.get("reason", "Validation threshold selection unavailable."),
                      "validation": result}
        # Selection-only artifacts are internal threshold inputs, not user-facing metrics.
        for split_result in result.get("splits", {}).values():
            split_result.get("production_pipeline", {}).pop("threshold_pairs", None)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"available": False, "reason": f"Unable to load evaluation inputs: {type(exc).__name__}: {exc}"}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("available") else 1


if __name__ == "__main__":
    raise SystemExit(main())
