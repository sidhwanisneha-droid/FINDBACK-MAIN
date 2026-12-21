import numpy as np
import hashlib
import json

from app.ai.ground_truth_dataset import DATASET_SCHEMA_VERSION
from scripts.evaluate_matching_dataset import evaluate_dataset, evaluate_split
from app.ai.ground_truth_dataset import split_dataset


def fixture_records(include_negative_label=True):
    common = {"schema_version": DATASET_SCHEMA_VERSION, "dataset_version": "synthetic-test-only-v1",
              "split": "test", "category": "Bottles", "report_datetime": "2026-01-01T10:00:00Z",
              "collection_provenance": {"source": "synthetic test fixture", "collected_at": "2026-01-02T00:00:00Z"}}
    query = {**common, "record_type": "report", "report_id": "lost-a", "physical_object_id": "object-a",
             "role": "lost", "title": "Acme blue bottle", "description": "blue enamel bottle with silver lid",
             "campus_location": "Library", "images": [{"image_id": "q-image", "path": "query.jpg"}]}
    positive = {**common, "record_type": "report", "report_id": "found-a", "physical_object_id": "object-a",
                "role": "found", "title": "Acme blue bottle", "description": "blue enamel bottle with silver lid",
                "campus_location": "Library", "images": [{"image_id": "p-image", "path": "positive.jpg"}]}
    negative = {**common, "record_type": "report", "report_id": "found-b", "physical_object_id": "object-b",
                "role": "found", "title": "Acme bottle copy", "description": "similar blue enamel bottle, different silver lid",
                "campus_location": "Canteen", "report_datetime": "2026-03-15T10:00:00Z",
                "images": [{"image_id": "n-image", "path": "negative.jpg"}]}
    def pair(pair_id, candidate_id, label, label_type):
        return {"record_type": "pair", "schema_version": DATASET_SCHEMA_VERSION,
                "dataset_version": "synthetic-test-only-v1", "pair_id": pair_id, "query_report_id": "lost-a",
                "candidate_report_id": candidate_id, "label": label, "label_type": label_type,
                "label_provenance": {"method": "synthetic fixture", "reviewer_ref": "fixture-reviewer",
                                     "reviewed_at": "2026-01-03T00:00:00Z"},
                "complete_candidate_set": True, "split": "test"}
    pairs = [pair("pair-positive", "found-a", 1, "positive")]
    if include_negative_label:
        pairs.append(pair("pair-hard-negative", "found-b", 0, "hard_negative"))
    return [query, positive, negative, *pairs]


def test_multimodal_evaluation_uses_real_component_scores_and_hybrid_formula():
    records = fixture_records()
    vectors = {"q-image": np.array([1.0, 0.0]), "p-image": np.array([1.0, 0.0]),
               "n-image": np.array([0.0, 1.0])}
    result = evaluate_split(records, "test", threshold=0.7, k=5,
                            image_vectors=vectors, image_method_available=True, image_failures=[])
    assert result["available"] is True, result
    assert result["complete_queries"] == 1
    assert result["methods"]["image"]["recall_at_1"] == 1.0
    hybrid_errors = result["methods"]["hybrid"]["error_analysis"]
    assert hybrid_errors["confusing_hard_negatives_in_top_k"]
    assert "image_similarity" in hybrid_errors["confusing_hard_negatives_in_top_k"][0]


def test_missing_pair_label_rejects_query_from_ranking_metrics():
    records = fixture_records(include_negative_label=False)
    result = evaluate_split(records, "test", threshold=0.7, k=5,
                            image_vectors={}, image_method_available=True, image_failures=[])
    assert result["complete_queries"] == 0
    assert result["incomplete_queries"] == 1
    assert result["methods"]["text"]["ranking_available"] is False
    assert result["methods"]["image"]["recall_at_5"] is None


def test_full_runner_reports_missing_cached_image_model_without_download(monkeypatch, tmp_path):
    import scripts.evaluate_matching_dataset as runner
    monkeypatch.setattr(runner, "_cached_image_extractor", lambda: (None, "weights not cached; no download"))
    records = fixture_records()
    records[0]["images"] = []
    records[1]["images"] = []
    records[2]["images"] = []
    manifest = {"schema_version": DATASET_SCHEMA_VERSION, "dataset_version": "synthetic-test-only-v1",
                "split_seed": 31, "fractions": {"train": 0.7, "validation": 0.15, "test": 0.15},
                "evaluation_ready": False, "limitations": ["Synthetic test fixture; not research data"]}
    manifest["object_assignment_sha256"] = hashlib.sha256(
        json.dumps({"object-a": "test", "object-b": "test"}, sort_keys=True).encode()
    ).hexdigest()
    result = evaluate_dataset(records, manifest, tmp_path, threshold=0.7, k=5, allow_limited=True)
    assert result["available"] is True, result
    assert result["embedding_provenance"] is None
    assert result["splits"]["test"]["methods"]["image"]["available"] is False
    assert result["splits"]["test"]["methods"]["text"]["available"] is True
    mismatched = {**manifest, "object_assignment_sha256": "wrong"}
    assert evaluate_dataset(records, mismatched, tmp_path, 0.7, 5, allow_limited=True)["available"] is False


def test_full_runner_detects_altered_object_assignments(monkeypatch, tmp_path):
    import scripts.evaluate_matching_dataset as runner
    monkeypatch.setattr(runner, "_cached_image_extractor", lambda: (None, "weights not cached"))
    records = fixture_records()
    records = [row for row in records if row["record_type"] == "report"]
    assignments = {"object-a": "train", "object-b": "validation"}
    for row in records:
        row["split"] = assignments[row["physical_object_id"]]
        row["images"] = []
    original_hash = hashlib.sha256(json.dumps(assignments, sort_keys=True).encode()).hexdigest()
    manifest = {"schema_version": DATASET_SCHEMA_VERSION, "dataset_version": "synthetic-test-only-v1",
                "split_seed": 31, "fractions": {"train": 0.5, "validation": 0.5, "test": 0.0},
                "evaluation_ready": False, "limitations": ["Synthetic fixture"],
                "object_assignment_sha256": original_hash}
    for row in records:
        if row["physical_object_id"] == "object-a":
            row["split"] = "test"
    result = evaluate_dataset(records, manifest, tmp_path, threshold=0.7, k=5, allow_limited=True)
    assert result["available"] is False
    assert "assignment hash" in result["reason"]
