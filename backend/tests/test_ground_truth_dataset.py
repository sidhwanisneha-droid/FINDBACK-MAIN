import copy
from datetime import datetime, timezone

from app.ai.ground_truth_dataset import DATASET_SCHEMA_VERSION, split_dataset, validate_dataset


def report(report_id, object_id, role, split=None, image_path=None):
    row = {
        "record_type": "report",
        "schema_version": DATASET_SCHEMA_VERSION,
        "dataset_version": "fixture-v1",
        "report_id": report_id,
        "physical_object_id": object_id,
        "role": role,
        "category": "Bags",
        "title": "Blue campus backpack",
        "description": "Navy pack with stitched yellow patch",
        "images": ([{"image_id": f"img-{report_id}", "path": image_path,
                     "capture_metadata": {"captured_at": "2026-01-01T09:00:00Z"}}]
                    if image_path is not None else []),
        "report_datetime": "2026-01-01T09:00:00Z",
        "campus_location": "Library",
        "collection_provenance": {"source": "consented campus archive", "collected_at": "2026-01-02T00:00:00Z"},
    }
    if split:
        row["split"] = split
    return row


def pair(pair_id, query, candidate, label, complete=True):
    return {
        "record_type": "pair",
        "schema_version": DATASET_SCHEMA_VERSION,
        "dataset_version": "fixture-v1",
        "pair_id": pair_id,
        "query_report_id": query,
        "candidate_report_id": candidate,
        "label": label,
        "label_type": "positive" if label else "hard_negative",
        "label_provenance": {"method": "two-reviewer physical item confirmation",
                             "reviewer_ref": "reviewer-pseudo-17",
                             "reviewed_at": "2026-01-03T00:00:00Z"},
        "complete_candidate_set": complete,
    }


def complete_synthetic_fixture():
    """Synthetic software fixture only; never a research/evaluation dataset."""
    records = []
    for index in range(6):
        records.append(report(f"lost-{index}", f"object-{index}", "lost"))
        records.append(report(f"found-{index}", f"object-{index}", "found"))
    pair_id = 0
    for index in range(6):
        for candidate in range(6):
            records.append(pair(f"pair-{pair_id}", f"lost-{index}", f"found-{candidate}", int(index == candidate)))
            pair_id += 1
    return records


def test_valid_schema_and_label_object_identity():
    records = [report("l1", "o1", "lost"), report("f1", "o1", "found"), pair("p1", "l1", "f1", 1)]
    result = validate_dataset(records)
    assert result["valid"] is True
    assert result["counts"]["objects"] == 1
    assert any(w["code"] == "missing_image" for w in result["warnings"])


def test_positive_and_negative_labels_must_agree_with_physical_object_identity():
    records = [report("l1", "o1", "lost"), report("f1", "o2", "found"), pair("p1", "l1", "f1", 1)]
    codes = {item["code"] for item in validate_dataset(records)["errors"]}
    assert "invalid_positive_pair" in codes
    records[-1]["label"] = 0
    records[-1]["label_type"] = "ordinary_negative"
    assert validate_dataset(records)["valid"] is True


def test_duplicate_report_pair_and_image_identifiers_are_flagged(tmp_path):
    records = [report("l1", "o1", "lost", image_path="images/one.jpg"),
               report("f1", "o1", "found", image_path="images/one.jpg"),
               pair("p1", "l1", "f1", 1), pair("p1-copy", "l1", "f1", 1)]
    result = validate_dataset(records, tmp_path)
    codes = {item["code"] for item in result["errors"]}
    assert "duplicate_image_path" in codes
    assert "duplicate_pair" in codes
    records.append(copy.deepcopy(records[0]))
    assert "duplicate_report_id" in {item["code"] for item in validate_dataset(records, tmp_path)["errors"]}


def test_path_traversal_and_absolute_image_paths_are_rejected(tmp_path):
    for unsafe in ("../secret.jpg", "C:\\private\\image.jpg", "images/../../secret.jpg"):
        records = [report("l1", "o1", "lost", image_path=unsafe)]
        result = validate_dataset(records, tmp_path)
        assert result["valid"] is False
        assert any(issue["code"] == "unsafe_image_path" for issue in result["errors"])


def test_missing_image_and_provenance_are_reported_without_mutation(tmp_path):
    records = [report("l1", "o1", "lost", image_path="images/missing.png")]
    original = copy.deepcopy(records)
    result = validate_dataset(records, tmp_path)
    assert result["valid"] is True
    assert any(issue["code"] == "missing_image_file" for issue in result["warnings"])
    assert records == original
    records[0]["collection_provenance"] = {}
    assert "missing_provenance" in {issue["code"] for issue in validate_dataset(records, tmp_path)["errors"]}


def test_personal_fields_and_invalid_labels_are_rejected():
    records = [report("l1", "o1", "lost"), report("f1", "o1", "found"), pair("p1", "l1", "f1", 1)]
    records[0]["student_email"] = "private@example.invalid"
    records[-1]["label"] = "yes"
    codes = {item["code"] for item in validate_dataset(records)["errors"]}
    assert "personal_data_field" in codes
    assert "invalid_label" in codes


def test_group_split_is_reproducible_and_never_splits_an_object(tmp_path):
    records = complete_synthetic_fixture()
    repeated_report = report("lost-0-followup", "object-0", "lost", image_path="images/object-0-followup.jpg")
    records.insert(12, repeated_report)
    first, manifest1 = split_dataset(records, seed=91, image_root=tmp_path)
    second, manifest2 = split_dataset(records, seed=91, image_root=tmp_path)
    assert first == second
    assert manifest1["object_assignment_sha256"] == manifest2["object_assignment_sha256"]
    assignments = {}
    for row in first:
        if row["record_type"] == "report":
            assignments.setdefault(row["physical_object_id"], set()).add(row["split"])
    assert all(len(splits) == 1 for splits in assignments.values())
    by_object = {}
    for row in first:
        if row["record_type"] == "report":
            by_object.setdefault(row["physical_object_id"], set()).add(row["split"])
            # Images are nested in their report record and cannot receive a separate split.
            if row["images"]:
                assert row["split"] == next(iter(by_object[row["physical_object_id"]]))
    assert {row["split"] for row in first if row.get("report_id") in {"lost-0", "lost-0-followup"}} == {next(iter(assignments["object-0"]))}
    split_object_sets = {split: {obj for obj, values in assignments.items() if split in values}
                         for split in ("train", "validation", "test")}
    assert not (split_object_sets["train"] & split_object_sets["validation"])
    assert not (split_object_sets["validation"] & split_object_sets["test"])
    assert manifest1["excluded_cross_split_pair_count"] > 0
    assert manifest1["evaluation_ready"] is True


def test_small_or_imbalanced_data_is_marked_not_ready():
    records = [report("l1", "o1", "lost"), report("f1", "o1", "found"), pair("p1", "l1", "f1", 1)]
    split, manifest = split_dataset(records, seed=1)
    assert manifest["evaluation_ready"] is False
    assert manifest["limitations"]
    assert all("split" in row for row in split)


def test_empty_dataset_and_split_parameter_validation():
    assert validate_dataset([])["valid"] is False
    try:
        split_dataset(complete_synthetic_fixture(), seed=1, train_fraction=0.8,
                      validation_fraction=0.2, test_fraction=0.2)
    except ValueError as exc:
        assert "sum to 1" in str(exc)
    else:
        raise AssertionError("invalid split fractions should fail")


def test_complete_candidate_set_must_have_a_label_for_every_found_report():
    records = [report("l1", "o1", "lost"), report("f1", "o1", "found"),
               report("f2", "o2", "found"), pair("p1", "l1", "f1", 1, complete=True)]
    assert "incomplete_candidate_labels" in {issue["code"] for issue in validate_dataset(records)["errors"]}


def test_validator_detects_object_split_leakage():
    records = [report("l1", "same-object", "lost", split="train"),
               report("f1", "same-object", "found", split="test")]
    assert "object_split_leakage" in {issue["code"] for issue in validate_dataset(records, require_splits=True)["errors"]}
