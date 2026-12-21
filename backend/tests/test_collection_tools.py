"""Synthetic software-only tests; no fixture data is part of the pilot collection."""
import csv
import json
from pathlib import Path

import pytest
from PIL import Image

from app.ai.ground_truth_dataset import DATASET_SCHEMA_VERSION, validate_dataset
from scripts.check_collection_images import inspect_dataset_images
from scripts.check_pilot_collection import check_pilot_collection


SYNTHETIC_VERSION = "SYNTHETIC_TEST_ONLY_COLLECTION_FIXTURE"
SLOT_FIELDS = ["collection_slot_id", "suggested_category", "collection_status", "physical_object_id",
               "permission_confirmed", "identity_verified", "privacy_review_passed", "quality_review_passed"]
PAIR_REVIEW_FIELDS = ["pair_id", "query_report_id", "candidate_report_id", "review_status",
                      "identity_evidence_method", "reviewer_ref", "reviewed_at", "non_personal_notes"]


def write_csv(path: Path, fields: list[str], rows: list[dict] | None = None):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows or [])


def write_jsonl(path: Path, records: list[dict]):
    path.write_text("".join(json.dumps(row, separators=(",", ":")) + "\n" for row in records), encoding="utf-8")


def make_workspace(tmp_path: Path, expected: int = 10):
    root = tmp_path / "pilot"
    image_root = root
    image_dir = root / "images"
    image_dir.mkdir(parents=True)
    dataset = root / "records.jsonl"
    dataset.write_bytes(b"")
    slots = root / "object_slots.csv"
    slot_rows = [{"collection_slot_id": f"slot-{i:02d}", "suggested_category": "Suggested only",
                  "collection_status": "NOT_COLLECTED"} for i in range(1, expected + 1)]
    write_csv(slots, SLOT_FIELDS, slot_rows)
    review = root / "pair_review.csv"
    write_csv(review, PAIR_REVIEW_FIELDS)
    return root, image_root, dataset, slots, review


def make_image(root: Path, relative: str, color: tuple[int, int, int]):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (24, 20), color).save(path, format="PNG")
    return path


def report(report_id: str, role: str, object_id: str, image_id: str, image_path: str,
           color: tuple[int, int, int]):
    return {
        "record_type": "report", "schema_version": DATASET_SCHEMA_VERSION,
        "dataset_version": SYNTHETIC_VERSION, "report_id": report_id,
        "physical_object_id": object_id, "role": role, "category": "Synthetic test category",
        "title": f"Synthetic {role} title", "description": f"Synthetic {role} description",
        "images": [{"image_id": image_id, "path": image_path,
                    "capture_metadata": {"source": "synthetic software fixture",
                                         "captured_at": "2026-01-01T12:00:00Z",
                                         "angle": "fixture"}}],
        "collection_provenance": {"source": "synthetic software fixture",
                                  "collected_at": "2026-01-01T12:00:00Z"},
        "_fixture_color": color,
    }


def pair_record(query: str, candidate: str, object_id: str):
    return {"record_type": "pair", "schema_version": DATASET_SCHEMA_VERSION,
            "dataset_version": SYNTHETIC_VERSION, "pair_id": "synthetic-pair-1",
            "query_report_id": query, "candidate_report_id": candidate, "label": 1,
            "label_type": "positive", "label_provenance": {
                "method": "synthetic fixture identity check", "reviewer_ref": "synthetic-reviewer",
                "reviewed_at": "2026-01-01T12:00:00Z"}, "complete_candidate_set": True,
            "production_eligible": True}


def ready_slot(object_id: str):
    return {"collection_slot_id": "slot-01", "suggested_category": "Synthetic test category",
            "collection_status": "COLLECTED", "physical_object_id": object_id,
            "permission_confirmed": "yes", "identity_verified": "yes",
            "privacy_review_passed": "yes", "quality_review_passed": "yes"}


def test_empty_pilot_is_reported_incomplete_not_invalid_or_approved(tmp_path):
    _, image_root, dataset, slots, review = make_workspace(tmp_path)
    result = check_pilot_collection(dataset, image_root, slots, review, expected_objects=10)
    assert result["collection_state"] == "INCOMPLETE_COLLECTION"
    assert len(result["missing_object_slots"]) == 10
    assert len(result["missing_lost_or_found_reports"]) == 10
    assert len(result["slots_missing_report_descriptions"]) == 10
    assert len(result["slots_missing_report_provenance"]) == 10
    assert len(result["objects_missing_minimum_images"]) == 10
    assert len(result["collection_slots_with_pair_labels_pending"]) == 10
    assert result["report_counts"] == {"lost": 0, "found": 0, "total": 0}
    assert result["research_approval"] == "NOT_GRANTED_BY_THIS_TOOL"
    assert result["human_review_required"] is True


def test_incremental_check_reports_missing_reports_text_images_provenance_and_pairs(tmp_path):
    root, image_root, dataset, slots, review = make_workspace(tmp_path, expected=1)
    physical_id = "synthetic-physical-object-only-in-test"
    slot = ready_slot(physical_id)
    slot["collection_status"] = "IN_PROGRESS"
    write_csv(slots, SLOT_FIELDS, [slot])
    partial = {"record_type": "report", "schema_version": DATASET_SCHEMA_VERSION,
               "dataset_version": SYNTHETIC_VERSION, "report_id": "synthetic-lost-report",
               "physical_object_id": physical_id, "role": "lost", "category": "Synthetic",
               "title": "", "description": "", "images": [], "collection_provenance": {}}
    write_jsonl(dataset, [partial])
    result = check_pilot_collection(dataset, image_root, slots, review, expected_objects=1)
    assert result["collection_state"] == "INCOMPLETE_COLLECTION"
    assert result["missing_lost_or_found_reports"] == [
        {"collection_slot_id": "slot-01", "physical_object_id": physical_id, "roles": ["found"]}
    ]
    assert result["reports_missing_title_or_description"] == ["synthetic-lost-report"]
    assert result["reports_missing_provenance"] == ["synthetic-lost-report"]
    assert result["objects_missing_minimum_images"][0]["image_references"] == 0
    assert result["pair_label_coverage"]["expected_current_pool_edges"] == 0


def test_missing_pair_label_is_reported_for_each_lost_found_candidate_edge(tmp_path):
    root, image_root, dataset, slots, review = make_workspace(tmp_path, expected=1)
    object_id = "synthetic-object-only-in-this-test"
    common = {"schema_version": DATASET_SCHEMA_VERSION, "dataset_version": SYNTHETIC_VERSION,
              "physical_object_id": object_id, "category": "Synthetic",
              "description": "Synthetic test fixture", "images": [],
              "collection_provenance": {"source": "synthetic fixture", "collected_at": "2026-01-01T00:00:00Z"}}
    write_jsonl(dataset, [{**common, "record_type": "report", "report_id": "synthetic-lost",
                           "role": "lost", "title": "Synthetic lost"},
                          {**common, "record_type": "report", "report_id": "synthetic-found",
                           "role": "found", "title": "Synthetic found"}])
    result = check_pilot_collection(dataset, image_root, slots, review, expected_objects=1)
    coverage = result["pair_label_coverage"]
    assert coverage["expected_current_pool_edges"] == 1
    assert coverage["labeled_edges"] == 0
    assert coverage["missing_pair_labels"] == [
        {"query_report_id": "synthetic-lost", "candidate_report_id": "synthetic-found"}
    ]


def test_complete_review_ready_fixture_is_still_not_research_approved(tmp_path):
    root, image_root, dataset, slots, review = make_workspace(tmp_path, expected=1)
    object_id = "synthetic-physical-object-only-in-test"
    lost_path = "images/synthetic-lost.png"
    found_path = "images/synthetic-found.png"
    make_image(root, lost_path, (220, 10, 10))
    make_image(root, found_path, (10, 10, 220))
    records = [report("synthetic-lost", "lost", object_id, "synthetic-img-l", lost_path, (220, 10, 10)),
               report("synthetic-found", "found", object_id, "synthetic-img-f", found_path, (10, 10, 220)),
               pair_record("synthetic-lost", "synthetic-found", object_id)]
    for row in records:
        row.pop("_fixture_color", None)
    write_jsonl(dataset, records)
    write_csv(slots, SLOT_FIELDS, [ready_slot(object_id)])
    write_csv(review, PAIR_REVIEW_FIELDS, [{"pair_id": "synthetic-pair-1", "review_status": "APPROVED_POSITIVE"}])

    result = check_pilot_collection(dataset, image_root, slots, review, expected_objects=1)
    assert result["collection_state"] == "COMPLETE_REVIEW_READY"
    assert result["pair_label_coverage"]["coverage"] == 1.0
    assert result["research_approval"] == "NOT_GRANTED_BY_THIS_TOOL"


def test_ambiguous_label_stays_out_of_dataset_and_blocks_review_ready(tmp_path):
    _, image_root, dataset, slots, review = make_workspace(tmp_path, expected=1)
    write_csv(review, PAIR_REVIEW_FIELDS, [{"pair_id": "pending-review-only", "review_status": "AMBIGUOUS"}])
    result = check_pilot_collection(dataset, image_root, slots, review, expected_objects=1)
    assert result["collection_state"] == "INCOMPLETE_COLLECTION"
    assert result["unresolved_ambiguous_or_pending_labels"] == [
        {"pair_id": "pending-review-only", "review_status": "AMBIGUOUS"}
    ]


def test_image_checker_flags_missing_corrupt_unsafe_and_exact_duplicates(tmp_path):
    root = tmp_path / "images-root"
    root.mkdir()
    valid = make_image(root, "a.png", (1, 2, 3))
    duplicate = root / "b.png"
    duplicate.write_bytes(valid.read_bytes())
    (root / "corrupt.png").write_bytes(b"not an image")
    (root / "unsupported.gif").write_bytes(valid.read_bytes())
    records = [{"record_type": "report", "report_id": "synthetic-r1", "images": [
        {"image_id": "synthetic-a", "path": "a.png"},
        {"image_id": "synthetic-b", "path": "b.png"},
        {"image_id": "synthetic-corrupt", "path": "corrupt.png"},
        {"image_id": "synthetic-unsupported", "path": "unsupported.gif"},
        {"image_id": "synthetic-missing", "path": "missing.png"},
        {"image_id": "synthetic-escape", "path": "../outside.png"},
    ]}]
    result = inspect_dataset_images(records, root)
    codes = {error["code"] for error in result["errors"]}
    warning_codes = {warning["code"] for warning in result["warnings"]}
    assert {"corrupt_or_unreadable_image", "missing_image_file", "invalid_image_path",
            "unsupported_extension"} <= codes
    assert result["status"] == "invalid"
    assert "duplicate_image_content_sha256" in warning_codes
    assert result["semantic_quality_assessed"] is False
    assert result["visual_near_duplicates_assessed"] is False


def test_distinct_hashes_are_not_semantic_similarity_or_quality_claims(tmp_path):
    root = tmp_path / "images-root"
    root.mkdir()
    make_image(root, "a.png", (1, 2, 3))
    make_image(root, "b.png", (3, 2, 1))
    rows = [{"record_type": "report", "report_id": "synthetic-r", "images": [
        {"image_id": "synthetic-a", "path": "a.png"}, {"image_id": "synthetic-b", "path": "b.png"}
    ]}]
    result = inspect_dataset_images(rows, root)
    assert result["errors"] == []
    assert result["warnings"] == []
    assert result["images_decoded"] == 2
    assert result["semantic_quality_assessed"] is False


def test_image_dimensions_are_reported_and_optional_minimum_is_enforced(tmp_path):
    root = tmp_path / "images-root"
    root.mkdir()
    make_image(root, "small.png", (1, 2, 3))
    records = [{"record_type": "report", "report_id": "synthetic-r", "images": [
        {"image_id": "synthetic-small", "path": "small.png"}
    ]}]
    result = inspect_dataset_images(records, root, min_width=25, min_height=20)
    assert result["errors"][0]["code"] == "image_dimensions_too_small"
    assert (result["errors"][0]["width"], result["errors"][0]["height"]) == (24, 20)


@pytest.mark.parametrize("bad_value", [["unhashable"], {"bad": "split"}])
def test_validator_reports_invalid_pair_references_and_splits_without_crashing(bad_value):
    row = {"record_type": "pair", "schema_version": DATASET_SCHEMA_VERSION,
           "dataset_version": SYNTHETIC_VERSION, "pair_id": "synthetic-bad-pair",
           "query_report_id": bad_value, "candidate_report_id": "synthetic-candidate",
           "label": 0, "label_type": "ordinary_negative",
           "label_provenance": {"method": "synthetic fixture", "reviewer_ref": "fixture-reviewer",
                                "reviewed_at": "2026-01-01T00:00:00Z"},
           "complete_candidate_set": False, "split": bad_value}
    bad_report = {"record_type": "report", "schema_version": DATASET_SCHEMA_VERSION,
                  "dataset_version": SYNTHETIC_VERSION, "report_id": "synthetic-bad-report",
                  "physical_object_id": "synthetic-object", "role": "lost", "category": "Synthetic",
                  "title": "Synthetic title", "description": "Synthetic description", "images": [],
                  "collection_provenance": {"source": "synthetic fixture",
                                             "collected_at": "2026-01-01T00:00:00Z"},
                  "split": bad_value}
    result = validate_dataset([bad_report, row])
    codes = {error["code"] for error in result["errors"]}
    assert "invalid_pair_reference" in codes
    assert "invalid_split" in codes


def test_validator_requires_string_iso8601_provenance_values():
    bad_report = {"record_type": "report", "schema_version": DATASET_SCHEMA_VERSION,
                  "dataset_version": SYNTHETIC_VERSION, "report_id": "synthetic-report",
                  "physical_object_id": "synthetic-object", "role": "lost", "category": "Synthetic",
                  "title": "Synthetic title", "description": "Synthetic description", "images": [],
                  "collection_provenance": {"source": "fixture", "collected_at": 123}}
    bad_pair = {"record_type": "pair", "schema_version": DATASET_SCHEMA_VERSION,
                "dataset_version": SYNTHETIC_VERSION, "pair_id": "synthetic-pair",
                "query_report_id": "synthetic-report", "candidate_report_id": "synthetic-found",
                "label": 0, "label_type": "ordinary_negative",
                "label_provenance": {"method": "fixture", "reviewer_ref": "reviewer-fixture",
                                     "reviewed_at": 123},
                "complete_candidate_set": False}
    result = validate_dataset([bad_report, bad_pair])
    codes = {error["code"] for error in result["errors"]}
    assert "invalid_provenance" in codes
    assert "invalid_label_provenance" in codes


def test_image_checker_rejects_invalid_minimum_dimensions(tmp_path):
    with pytest.raises(ValueError, match="dimensions must be positive"):
        inspect_dataset_images([], tmp_path, min_width=0)
