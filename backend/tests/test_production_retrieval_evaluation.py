import numpy as np
import pytest

from app.ai.candidate_retrieval import retrieve_candidate_union
from app.ai.image_extractor import MobileNetFeatureExtractor
from app.ai.ground_truth_dataset import DATASET_SCHEMA_VERSION
from app.ai.matching_scoring import score_candidate
from app.ai.threshold_selection import select_validation_threshold, validate_frozen_threshold
from app.ai.text_matcher import combine_item_text, compute_text_similarity
from scripts.evaluate_matching_dataset import evaluate_production_pipeline_split, _production_report_vector


MODEL = MobileNetFeatureExtractor.EMBEDDING_MODEL_ID


class ExactFakeFaiss:
    """Synthetic CPU test double matching IndexFlatIP top-k behavior."""
    def search_top_k(self, query_vector, corpus_vectors, item_ids, top_k=5):
        if top_k <= 0:
            return []
        scores = np.asarray(corpus_vectors) @ np.asarray(query_vector)
        ordered = sorted(zip(item_ids, scores), key=lambda row: (-float(row[1]), str(row[0])))[:top_k]
        return [(identifier, max(0.0, min(1.0, float(score)))) for identifier, score in ordered]


def vectors():
    query = np.zeros(576, dtype="float32"); query[0] = 1.0
    orthogonal = np.zeros(576, dtype="float32"); orthogonal[1] = 1.0
    similar = np.zeros(576, dtype="float32"); similar[0] = 0.8; similar[1] = 0.6
    return query, orthogonal, similar


def report(report_id, role, object_id, title, description, split="test", image=None):
    return {"record_type": "report", "schema_version": DATASET_SCHEMA_VERSION,
            "dataset_version": "synthetic-phase2b-tests-only", "report_id": report_id,
            "physical_object_id": object_id, "role": role, "category": "Accessories",
            "title": title, "description": description, "split": split,
            "report_datetime": "2026-01-01T12:00:00Z", "campus_location": "Library",
            "collection_provenance": {"source": "synthetic software fixture",
                                       "collected_at": "2026-01-02T12:00:00Z"},
            "images": ([{"image_id": image, "path": f"{image}.jpg"}] if image else [])}


def pair(pair_id, query_id, candidate_id, label, eligible=True, complete=True, kind=None):
    return {"record_type": "pair", "schema_version": DATASET_SCHEMA_VERSION,
            "dataset_version": "synthetic-phase2b-tests-only", "pair_id": pair_id,
            "query_report_id": query_id, "candidate_report_id": candidate_id,
            "label": label, "label_type": kind or ("positive" if label else "hard_negative"),
            "production_eligible": eligible, "complete_candidate_set": complete,
            "label_provenance": {"method": "synthetic software fixture", "reviewer_ref": "fixture-reviewer",
                                 "reviewed_at": "2026-01-03T12:00:00Z"}, "split": "test"}


def all_candidates_fixture():
    q, orthogonal, similar = vectors()
    records = [
        report("lost-q", "lost", "object-q", "Acme black wallet", "leather wallet with silver clasp", image="q-img"),
        report("found-image", "found", "object-i", "ceramic mug", "green mug from canteen", image="image-img"),
        report("found-text", "found", "object-q", "Acme black wallet", "leather wallet with silver clasp", image="text-img"),
        report("found-both", "found", "object-b", "black wallet", "leather wallet silver clasp", image="both-img"),
        pair("p-image", "lost-q", "found-image", 0, kind="hard_negative"),
        pair("p-text", "lost-q", "found-text", 1),
        pair("p-both", "lost-q", "found-both", 0, kind="hard_negative"),
    ]
    image_vectors = {"q-img": q, "image-img": q, "text-img": orthogonal, "both-img": similar}
    return records, image_vectors


def test_shared_production_union_has_image_only_text_only_and_deduplicated_candidates():
    q, orthogonal, similar = vectors()
    retrieved = retrieve_candidate_union(
        q,
        ["image-only", "text-only", "both"],
        {"image-only": q, "text-only": orthogonal, "both": similar},
        {"image-only": 0.0, "text-only": 0.9, "both": 0.8},
        ExactFakeFaiss(), image_limit=2, text_limit=2,
    )
    assert set(retrieved["image_candidates"]) == {"image-only", "both"}
    assert set(retrieved["text_candidates"]) == {"text-only", "both"}
    assert retrieved["candidate_ids"] == ["both", "image-only", "text-only"]
    assert len(retrieved["candidate_ids"]) == 3


def test_production_pipeline_reports_union_recall_ranking_and_latency():
    records, image_vectors = all_candidates_fixture()
    result = evaluate_production_pipeline_split(
        records, "test", 0.7, 1, image_vectors, True, [],
        image_candidate_limit=2, text_candidate_limit=2, candidate_k=1,
        faiss_manager=ExactFakeFaiss(), image_embedding_model=MODEL,
    )
    generation = result["candidate_generation"]
    assert result["available"] is True
    assert generation["relevant_candidates_total"] == 1
    assert generation["relevant_candidates_retrieved"] == 1
    assert generation["candidate_recall"] == 1.0
    assert generation["candidate_recall_at_k"] == 1.0
    assert generation["image_only_candidates"] > 0
    assert generation["text_only_candidates"] > 0
    assert generation["duplicate_candidates_in_both"] > 0
    final = result["final_ranking"]
    positive = next(row for row in final["ranked_union_by_query"][0]["candidates"]
                    if row["candidate_id"] == "found-text")
    expected_text = compute_text_similarity(
        combine_item_text("Acme black wallet", "leather wallet with silver clasp"),
        combine_item_text("Acme black wallet", "leather wallet with silver clasp"),
    )
    expected_context, expected_score = score_candidate(0.0, expected_text, 1.0, 1.0, 1.0)
    assert positive["components"]["text_similarity"] == pytest.approx(expected_text)
    assert positive["components"]["location_relevance"] == 1.0
    assert positive["components"]["date_relevance"] == 1.0
    assert positive["components"]["category_compatibility"] == 1.0
    assert positive["score"] == pytest.approx(expected_score)
    assert final["recall_at_1"] == 0.0  # similar hard negative ranks above this positive in the synthetic fixture
    assert final["classification"]["confusion_matrix"] is not None
    latency = result["latency_ms_per_query"]
    for phase in ("image_retrieval", "text_retrieval", "hybrid_ranking", "total_pipeline"):
        assert latency[phase]["queries"] == 1
        assert latency[phase]["mean_ms"] >= 0
    assert "excludes one-time" in latency["methodology"]


def test_relevant_candidate_can_be_missed_by_production_union():
    q, orthogonal, _ = vectors()
    records = [
        report("lost-q", "lost", "o1", "blue wallet unique words", "engraved serial aa11", image="q"),
        report("found-positive", "found", "o1", "unrelated", "different terms entirely", image="positive"),
        report("found-distractor", "found", "o2", "blue wallet unique words", "engraved serial aa11", image="distractor"),
        pair("positive", "lost-q", "found-positive", 1),
        pair("negative", "lost-q", "found-distractor", 0, kind="hard_negative"),
    ]
    result = evaluate_production_pipeline_split(
        records, "test", .7, 5, {"q": q, "positive": orthogonal, "distractor": q}, True, [],
        image_candidate_limit=1, text_candidate_limit=1, faiss_manager=ExactFakeFaiss(),
        image_embedding_model=MODEL,
    )
    assert result["candidate_generation"]["relevant_candidates_retrieved"] == 0
    assert result["candidate_generation"]["relevant_candidates_missed"] == 1
    assert result["candidate_generation"]["missed_relevant_candidates"][0]["candidate_id"] == "found-positive"
    assert result["final_ranking"]["recall_at_5"] == 0.0


def test_empty_eligible_candidate_pool_and_incomplete_labels_are_explicit():
    records = [report("lost", "lost", "o1", "blue bag", "nylon bag"),
               report("found", "found", "o1", "blue bag", "nylon bag"),
               pair("p", "lost", "found", 1, eligible=False)]
    empty = evaluate_production_pipeline_split(records, "test", .7, 5, {}, False, [],
                                               faiss_manager=ExactFakeFaiss())
    assert empty["available"] is True
    assert empty["candidate_generation"]["candidate_pool_size_total"] == 0
    assert empty["candidate_generation"]["candidate_recall"] is None
    records[-1]["complete_candidate_set"] = False
    incomplete = evaluate_production_pipeline_split(records, "test", .7, 5, {}, False, [],
                                                     faiss_manager=ExactFakeFaiss())
    assert incomplete["available"] is False
    assert incomplete["queries_skipped"]


def test_missing_or_incompatible_image_provenance_disables_image_candidates():
    records, image_vectors = all_candidates_fixture()
    result = evaluate_production_pipeline_split(
        records, "test", .7, 5, image_vectors, True, [], image_candidate_limit=100,
        text_candidate_limit=100, faiss_manager=ExactFakeFaiss(), image_embedding_model="different-space:v1",
    )
    assert result["image_method_available"] is False
    assert result["candidate_generation"]["image_candidate_limit"] == 0
    assert result["candidate_generation"]["text_candidate_recall_at_limit"] is not None


def test_production_replay_uses_only_first_listed_report_image():
    records, image_vectors = all_candidates_fixture()
    query = next(row for row in records if row.get("report_id") == "lost-q")
    query["images"].append({"image_id": "later-query-image", "path": "later.jpg"})
    image_vectors["later-query-image"] = image_vectors["q-img"]
    # A report whose first image failed extraction must not silently fall back to a
    # later image when replaying production's singular image_path field.
    candidate = next(row for row in records if row.get("report_id") == "found-image")
    candidate["images"].insert(0, {"image_id": "missing-first", "path": "missing.jpg"})
    candidate["images"].append({"image_id": "later-candidate-image", "path": "later.jpg"})
    image_vectors["later-candidate-image"] = image_vectors["image-img"]
    assert np.array_equal(_production_report_vector(query, image_vectors), image_vectors["q-img"])
    assert _production_report_vector(candidate, image_vectors) is None


def test_threshold_selection_is_validation_only_and_config_freezes_test():
    pairs = [{"label": 1, "score": .9}, {"label": 0, "score": .8}, {"label": 0, "score": .2}]
    config = {"weights": "unchanged", "retrieval_union_version": "v1"}
    artifact = select_validation_threshold(pairs, "validation", "dataset-v1", 19, config, step=.1)
    assert artifact["source_split"] == "validation"
    assert artifact["runtime_defaults_modified"] is False
    assert validate_frozen_threshold(artifact, "dataset-v1", 19, config) == (True, None)
    assert validate_frozen_threshold(artifact, "dataset-v2", 19, config)[0] is False
    assert validate_frozen_threshold(artifact, "dataset-v1", 20, config)[0] is False
    assert validate_frozen_threshold(artifact, "dataset-v1", 19, {"weights": "changed"})[0] is False
    assert validate_frozen_threshold(artifact, "dataset-v1", 19, config, "different-label-snapshot")[0] is False
    forged = {**artifact, "source_split": "test"}
    assert validate_frozen_threshold(forged, "dataset-v1", 19, config)[0] is False
    with pytest.raises(ValueError, match="validation split"):
        select_validation_threshold(pairs, "test", "dataset-v1", 19, config)
    with pytest.raises(ValueError, match="positive and negative"):
        select_validation_threshold([{"label": 1, "score": .8}], "validation", "dataset-v1", 19, config)


def test_cli_rejects_test_split_threshold_selection_and_unfrozen_test_eval(monkeypatch):
    import sys
    from scripts.evaluate_matching_dataset import main
    base = ["evaluate_matching_dataset.py", "--dataset", "unused.jsonl", "--image-root", "images"]
    monkeypatch.setattr(sys, "argv", base + ["--select-validation-threshold", "--split", "test",
                                              "--threshold-output", "threshold.json"])
    with pytest.raises(SystemExit) as selection_error:
        main()
    assert selection_error.value.code == 2
    monkeypatch.setattr(sys, "argv", base + ["--split", "test"])
    with pytest.raises(SystemExit) as test_error:
        main()
    assert test_error.value.code == 2


def test_unretrieved_zero_score_is_not_a_threshold_positive():
    from app.ai.retrieval_metrics import evaluate_scored_pairs
    rows = [{"query_id": "q", "candidate_id": "missed", "label": 1, "score": 0.0, "retrieved": False},
            {"query_id": "q", "candidate_id": "retrieved", "label": 0, "score": 0.0, "retrieved": True}]
    result = evaluate_scored_pairs(rows, [], threshold=0.0)
    assert result["confusion_matrix"] == {"tp": 0, "fp": 1, "fn": 1, "tn": 0}
