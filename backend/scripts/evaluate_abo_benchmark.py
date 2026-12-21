"""Exploratory ABO product-catalogue retrieval evaluation using production scorers.

This adapter deliberately does not convert commercial catalogue rows into the
ground-truth lost/found report schema. It assigns one catalogue image per identity
to query and one to gallery, then evaluates the same gallery with image, text, and
production hybrid component scoring.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import numpy as np
from PIL import Image

from app.ai.candidate_retrieval import retrieve_candidate_union
from app.ai.faiss_index import FaissSearchManager
from app.ai.image_extractor import MobileNetFeatureExtractor
from app.ai.matching_scoring import context_components, score_candidate
from app.ai.retrieval_metrics import evaluate_scored_pairs
from app.ai.text_matcher import TEXT_SCORER_VERSION, combine_item_text, compute_text_scores
from app.config import settings
from app.services.matching_service import exact_cosine_similarity, normalize_compatible_embedding

BENCHMARK_LABEL = "ABO EXTERNAL CATALOGUE PRODUCT-RETRIEVAL BENCHMARK — EXPLORATORY, 20 IDENTITIES"
DATASET_ROOT = BACKEND_DIR.parent / "data" / "external_benchmarks" / "abo_v1"
OUTPUT_DIR = DATASET_ROOT / "evaluation"
DIMENSION = 576
SPLIT_SEED = 17


def identity_key(record: dict[str, Any]) -> tuple[str, str]:
    return str(record["item_id"]), str(record["domain_name"])


def identity_id(record: dict[str, Any]) -> str:
    return json.dumps(list(identity_key(record)), ensure_ascii=False, separators=(",", ":"))


def query_catalogue_text(record: dict[str, Any]) -> str:
    """Use name and color as a short metadata-derived query representation."""
    return combine_item_text(record.get("item_name"), record.get("color"))


def gallery_catalogue_text(record: dict[str, Any]) -> str:
    """Use remaining listing fields to avoid copying one description to both sides."""
    values = [record.get("product_type"), record.get("brand"), record.get("material"),
              record.get("item_keywords"), record.get("product_description")]
    return combine_item_text(" ".join(str(value) for value in values if value), None)


def validate_abo_records(dataset_root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    records_path = dataset_root / "records.jsonl"
    manifest_path = dataset_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = [json.loads(line) for line in records_path.read_text(encoding="utf-8").splitlines() if line]
    if manifest.get("dataset_id") != "abo_v1" or manifest.get("catalogue_images_are_physical_instance_views") is not False:
        raise ValueError("ABO provenance manifest is missing or does not identify catalogue images safely")
    if manifest.get("ground_truth_labels_created") is not False:
        raise ValueError("ABO subset must not contain fabricated ground-truth labels")
    if len(records) != manifest.get("product_identity_count"):
        raise ValueError("Manifest product identity count does not match records.jsonl")

    identities: set[tuple[str, str]] = set()
    image_ids: set[str] = set()
    relative_paths: set[str] = set()
    content_hashes: set[str] = set()
    total_image_bytes = 0
    for record in records:
        identity = identity_key(record)
        if not all(identity) or identity in identities:
            raise ValueError("Missing or duplicate (item_id, domain_name) identity")
        identities.add(identity)
        images = record.get("catalog_images")
        if not isinstance(images, list) or len(images) < 2:
            raise ValueError(f"Identity {identity} has fewer than two catalogue images")
        for image in images:
            image_id = image.get("image_id")
            relative = Path(str(image.get("image_path", "")))
            if not image_id or image_id in image_ids:
                raise ValueError(f"Missing or duplicate image ID: {image_id}")
            if relative.is_absolute() or ".." in relative.parts or relative.as_posix() in relative_paths:
                raise ValueError(f"Unsafe or duplicate image path: {relative}")
            image_path = (dataset_root / relative).resolve()
            try:
                image_path.relative_to(dataset_root.resolve())
            except ValueError as exc:
                raise ValueError(f"Image path escapes dataset root: {relative}") from exc
            if not image_path.is_file():
                raise ValueError(f"Missing image file: {relative}")
            raw = image_path.read_bytes()
            if len(raw) != image.get("downloaded_bytes"):
                raise ValueError(f"Image byte count differs from record: {image_id}")
            digest = hashlib.sha256(raw).hexdigest()
            expected_digest = str(image.get("sha256", "")).lower()
            if digest != expected_digest or digest in content_hashes:
                raise ValueError(f"Image hash mismatch or duplicate image content: {image_id}")
            content_hashes.add(digest)
            with Image.open(image_path) as opened:
                opened.verify()
            with Image.open(image_path) as opened:
                if opened.format != "JPEG":
                    raise ValueError(f"Non-JPEG image payload: {image_id}")
                width, height = opened.size
            expected = image.get("downloaded_image_dimensions", {})
            if width != expected.get("width") or height != expected.get("height"):
                raise ValueError(f"Decoded dimensions differ from record: {image_id}")
            source_url = image.get("source_url", "")
            if not source_url.endswith("/" + str(image.get("source_mapping_path", ""))):
                raise ValueError(f"Image source URL does not agree with mapping path: {image_id}")
            image_ids.add(image_id)
            relative_paths.add(relative.as_posix())
            total_image_bytes += len(raw)
    if len(identities) != 20 or len(image_ids) != 40:
        raise ValueError(f"Expected 20 identities and 40 images, found {len(identities)} and {len(image_ids)}")
    if total_image_bytes != manifest.get("downloaded_image_bytes"):
        raise ValueError("Manifest image byte count does not match files")
    total_workspace_bytes = sum(path.stat().st_size for path in dataset_root.rglob("*") if path.is_file())
    if total_workspace_bytes >= 100 * 1024 * 1024:
        raise ValueError("ABO workspace exceeds the 100 MiB evaluation safety limit")
    return records, manifest


def build_query_gallery(records: list[dict[str, Any]], seed: int = SPLIT_SEED) -> list[dict[str, Any]]:
    """Assign one image to query and the other to gallery, deterministically."""
    if type(seed) is not int:
        raise ValueError("split seed must be an integer")
    ordered = sorted(records, key=identity_key)
    if len({identity_key(record) for record in ordered}) != len(ordered):
        raise ValueError("Product identities must be unique")
    assignments = []
    for ordinal, record in enumerate(ordered):
        images = record.get("catalog_images", [])
        if len(images) != 2:
            raise ValueError(f"Expected exactly two images per identity: {identity_key(record)}")
        if images[0].get("image_id") == images[1].get("image_id"):
            raise ValueError(f"Duplicate image within identity: {identity_key(record)}")
        query_index = (seed + ordinal) % 2
        assignments.append({"record": record, "query_image": images[query_index],
                            "gallery_image": images[1 - query_index]})
    return assignments


def _extract_vectors(dataset_root: Path, assignments: list[dict[str, Any]], extractor) -> dict[str, np.ndarray]:
    if extractor is None or getattr(extractor, "embedding_model_id", None) != MobileNetFeatureExtractor.EMBEDDING_MODEL_ID:
        raise RuntimeError("Cached production MobileNetV3-Small extractor is unavailable or incompatible; no download attempted")
    original_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = dataset_root.resolve()
    vectors: dict[str, np.ndarray] = {}
    try:
        for assignment in assignments:
            for image in (assignment["query_image"], assignment["gallery_image"]):
                vector = extractor.extract_from_path(image["image_path"])
                compatible = normalize_compatible_embedding(vector, MobileNetFeatureExtractor.EMBEDDING_MODEL_ID,
                                                             extractor.embedding_model_id, DIMENSION)
                if compatible is None:
                    raise ValueError(f"Invalid production embedding for {image['image_id']}")
                vectors[image["image_id"]] = compatible
    finally:
        settings.UPLOAD_DIR = original_upload_dir
    return vectors


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def evaluate_abo(dataset_root: Path = DATASET_ROOT, output_dir: Path = OUTPUT_DIR,
                 seed: int = SPLIT_SEED, extractor=None, faiss_manager=None) -> dict[str, Any]:
    records, manifest = validate_abo_records(dataset_root)
    assignments = build_query_gallery(records, seed)
    if extractor is None:
        # Guard before get_image_extractor: torchvision must never fetch weights here.
        import torch
        from torchvision import models
        weights = models.MobileNet_V3_Small_Weights.IMAGENET1K_V1
        checkpoint = Path(torch.hub.get_dir()) / "checkpoints" / Path(weights.url).name
        if not checkpoint.is_file():
            raise RuntimeError("Pinned MobileNet checkpoint is not cached; evaluation aborted without a download")
        from app.ai.image_extractor import get_image_extractor
        extractor = get_image_extractor()
    if faiss_manager is None:
        faiss_manager = FaissSearchManager(dimension=DIMENSION)

    vectors = _extract_vectors(dataset_root, assignments, extractor)
    gallery = [assignment["record"] for assignment in assignments]
    gallery_by_id = {identity_id(record): record for record in gallery}
    gallery_image_by_id = {identity_id(a["record"]): a["gallery_image"] for a in assignments}
    gallery_ids = [identity_id(record) for record in gallery]
    gallery_vectors = {identity_id(a["record"]): vectors[a["gallery_image"]["image_id"]]
                       for a in assignments}
    gallery_texts = {identity_id(record): gallery_catalogue_text(record) for record in gallery}
    method_pairs = {method: [] for method in ("image", "text", "hybrid")}
    method_rankings = {method: [] for method in method_pairs}
    per_query_rows: list[dict[str, Any]] = []
    union_candidate_counts: list[int] = []
    union_relevant_retrieved = 0
    union_image_only = union_text_only = union_both = 0
    union_image_limit = max(0, int(getattr(settings, "IMAGE_CANDIDATE_LIMIT", 100)))
    union_text_limit = max(0, int(getattr(settings, "TEXT_CANDIDATE_LIMIT", 100)))

    for assignment in assignments:
        query = assignment["record"]
        query_id = identity_id(query)
        correct_id = query_id
        query_vector = vectors[assignment["query_image"]["image_id"]]
        query_text = query_catalogue_text(query)
        text_scores_list = compute_text_scores(query_text, [gallery_texts[candidate_id] for candidate_id in gallery_ids])
        text_scores = dict(zip(gallery_ids, text_scores_list))

        # Reuse production FAISS/text top-list union for candidate-generation evidence.
        union = retrieve_candidate_union(query_vector, gallery_ids, gallery_vectors, text_scores,
                                         faiss_manager, union_image_limit, union_text_limit)
        union_ids = set(union["candidate_ids"])
        union_candidate_counts.append(len(union_ids))
        union_relevant_retrieved += int(correct_id in union_ids)
        image_set, text_set = set(union["image_candidates"]), set(union["text_candidates"])
        union_image_only += len(image_set - text_set)
        union_text_only += len(text_set - image_set)
        union_both += len(image_set & text_set)

        score_rows = {method: [] for method in method_pairs}
        hybrid_components: dict[str, dict[str, float]] = {}
        query_context = {"category": query.get("product_type")}
        for candidate_id in gallery_ids:
            candidate = gallery_by_id[candidate_id]
            image_score = exact_cosine_similarity(query_vector, gallery_vectors[candidate_id])
            text_score = float(text_scores[candidate_id])
            candidate_context = {"category": candidate.get("product_type")}
            location_score, date_score, category_score = context_components(query_context, candidate_context)
            context_score, hybrid_score = score_candidate(image_score, text_score, location_score,
                                                          date_score, category_score)
            components = {"image_similarity": image_score, "text_similarity": text_score,
                          "location_relevance": location_score, "date_relevance": date_score,
                          "category_compatibility": category_score, "context_score": context_score,
                          "hybrid_score": hybrid_score}
            hybrid_components[candidate_id] = components
            label = int(candidate_id == correct_id)
            values = {"image": image_score, "text": text_score, "hybrid": hybrid_score}
            for method, value in values.items():
                score_rows[method].append({"query_id": query_id, "candidate_id": candidate_id,
                                           "label": label, "score": value, "components": components})

        for method, pairs in score_rows.items():
            method_pairs[method].extend(pairs)
            ranked = sorted(pairs, key=lambda row: (-row["score"], row["candidate_id"]))
            method_rankings[method].append({"query_id": query_id, "candidates": ranked})
            correct_rank = next(index for index, row in enumerate(ranked, 1) if row["candidate_id"] == correct_id)
            positives = [row for row in ranked if row["label"] == 1]
            false_positive_rows = [row for row in ranked if row["label"] == 0 and row["score"] >= settings.MATCH_THRESHOLD]
            top_five = ranked[:5]
            per_query_rows.append({
                "method": method,
                "query_item_id": query["item_id"], "query_domain_name": query["domain_name"],
                "query_image_id": assignment["query_image"]["image_id"],
                "correct_gallery_item_id": query["item_id"],
                "correct_gallery_domain_name": query["domain_name"],
                "correct_gallery_image_id": gallery_image_by_id[correct_id]["image_id"],
                "correct_candidate_rank": correct_rank,
                "correct_rank1": correct_rank == 1,
                "correct_top5": correct_rank <= 5,
                "positive_score": positives[0]["score"],
                "positive_threshold_decision": positives[0]["score"] >= settings.MATCH_THRESHOLD,
                "false_positive_gallery_identities": json.dumps([
                    {"item_id": gallery_by_id[row["candidate_id"]]["item_id"],
                     "domain_name": gallery_by_id[row["candidate_id"]]["domain_name"],
                     "score": row["score"]} for row in false_positive_rows], ensure_ascii=False),
                "false_negative": positives[0]["score"] < settings.MATCH_THRESHOLD,
                "top5": json.dumps([
                    {"item_id": gallery_by_id[row["candidate_id"]]["item_id"],
                     "domain_name": gallery_by_id[row["candidate_id"]]["domain_name"],
                     "product_type": gallery_by_id[row["candidate_id"]]["product_type"],
                     "score": row["score"],
                     "components": hybrid_components[row["candidate_id"]]}
                    for row in top_five], ensure_ascii=False),
                "correct_candidate_in_production_union": correct_id in union_ids,
            })

    method_metrics = {
        method: evaluate_scored_pairs(method_pairs[method], method_rankings[method],
                                      float(settings.MATCH_THRESHOLD), k=5)
        for method in method_pairs
    }
    metrics = {
        "benchmark_label": BENCHMARK_LABEL,
        "benchmark_type": "external_product_catalogue_retrieval_not_lost_found",
        "dataset_id": manifest["dataset_id"],
        "identity_key": ["item_id", "domain_name"],
        "sample_counts": {"identities": len(assignments), "queries": len(assignments),
                          "gallery_candidates": len(gallery_ids),
                          "labeled_query_candidate_pairs": len(assignments) * len(gallery_ids),
                          "positives": len(assignments),
                          "negatives": len(assignments) * (len(gallery_ids) - 1)},
        "configuration": {"split_seed": seed,
                          "query_gallery_assignment": "sort identities by (item_id, domain_name); query image index=(seed+zero_based_ordinal)%2; other image is the single gallery representative",
                          "threshold": float(settings.MATCH_THRESHOLD),
                          "threshold_selection_performed": False,
                          "image_weight": float(settings.IMAGE_WEIGHT),
                          "text_weight": float(settings.TEXT_WEIGHT),
                          "context_weight": float(settings.CONTEXT_WEIGHT),
                          "category_weight": float(settings.CATEGORY_WEIGHT),
                          "text_scorer_version": TEXT_SCORER_VERSION,
                          "image_embedding_model": extractor.embedding_model_id,
                          "embedding_dimension": DIMENSION,
                          "text_protocol": "Query text uses item_name and color. Gallery text uses product_type, brand, material, item_keywords, and product_description where present. Fields come from one catalogue listing, not independent user-authored descriptions.",
                          "location_and_dates": "not present; production contextual components are zero",
                          "candidate_tie_break": "score descending, JSON identity key ascending",
                          "production_retrieval_limits": {"image": union_image_limit, "text": union_text_limit}},
        "candidate_union": {"queries": len(assignments),
                            "mean_candidate_count": sum(union_candidate_counts) / len(union_candidate_counts),
                            "candidate_count_by_query": union_candidate_counts,
                            "relevant_candidates_retrieved": union_relevant_retrieved,
                            "relevant_candidates_total": len(assignments),
                            "candidate_recall": union_relevant_retrieved / len(assignments),
                            "image_only_members": union_image_only,
                            "text_only_members": union_text_only,
                            "members_returned_by_both": union_both},
        "methods": method_metrics,
        "limitations": [
            "20 identities are too few for meaningful generalization or stable confidence intervals.",
            "Catalogue images are product-page assets, not verified views of physical belongings.",
            "Product metadata is catalog-derived; the text protocol does not represent independent lost/found descriptions.",
            "Location/date context is absent and therefore contributes zero.",
            "The configured production threshold is reported as-is; it was not tuned on this benchmark.",
        ],
    }
    confusion_rows = []
    for method, result in method_metrics.items():
        counts = result["confusion_matrix"]
        if counts is None:
            raise ValueError(f"Confusion matrix unavailable for {method}")
        confusion_rows.extend([
            {"method": method, "actual_class": "negative", "predicted_class": "negative", "count": counts["tn"]},
            {"method": method, "actual_class": "negative", "predicted_class": "positive", "count": counts["fp"]},
            {"method": method, "actual_class": "positive", "predicted_class": "negative", "count": counts["fn"]},
            {"method": method, "actual_class": "positive", "predicted_class": "positive", "count": counts["tp"]},
        ])

    expected_outputs = ("metrics.json", "evaluation_config.json", "confusion_matrix.csv", "per_query_results.csv")
    existing_outputs = [name for name in expected_outputs if (output_dir / name).exists()]
    if existing_outputs:
        raise FileExistsError(f"Refusing to overwrite existing ABO evaluation outputs: {existing_outputs}")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "evaluation_config.json").write_text(json.dumps(metrics["configuration"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_csv(output_dir / "confusion_matrix.csv",
               ["method", "actual_class", "predicted_class", "count"], confusion_rows)
    _write_csv(output_dir / "per_query_results.csv", list(per_query_rows[0]), per_query_rows)
    return metrics


def main() -> int:
    result = evaluate_abo()
    print(json.dumps({"benchmark_label": result["benchmark_label"],
                      "sample_counts": result["sample_counts"],
                      "candidate_union": result["candidate_union"],
                      "methods": {key: {"confusion_matrix": value["confusion_matrix"],
                                        "accuracy": value["accuracy"], "precision": value["precision"],
                                        "recall": value["recall"], "f1": value["f1"],
                                        "specificity": value["specificity"], "roc_auc": value["roc_auc"],
                                        "average_precision": value["average_precision"],
                                        "precision_at_1": value["precision_at_1"],
                                        "precision_at_5": value["precision_at_5"],
                                        "recall_at_1": value["recall_at_1"],
                                        "recall_at_5": value["recall_at_5"],
                                        "mean_reciprocal_rank": value["mean_reciprocal_rank"]}
                                  for key, value in result["methods"].items()}}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
