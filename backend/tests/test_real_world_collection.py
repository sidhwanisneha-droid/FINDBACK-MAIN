"""Real-world collection workflow tests; all records/images are isolated test fixtures."""
import csv
import json
from pathlib import Path

import pytest
from PIL import Image

from app.ai.ground_truth_dataset import DATASET_SCHEMA_VERSION, load_jsonl, split_dataset, validate_dataset
from scripts import real_world_collection as collection


def _workspace(tmp_path: Path) -> Path:
    target = tmp_path / "real-world"
    collection.initialize_workspace(target)
    return target


def _camera_fixture(path: Path, color=(80, 110, 140)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (320, 300), color).save(path, format="JPEG", quality=78)
    return path


def _register(target: Path, object_id="BAG_001", category="Backpack", collector="collector-A"):
    return collection.register_object(target, object_id, category, collector, True)


def test_initialize_creates_empty_workspace_without_images_or_labels(tmp_path):
    target = _workspace(tmp_path)
    assert (target / "images").is_dir()
    assert (target / "records.jsonl").read_bytes() == b""
    assert len(list((target / "images").iterdir())) == 1  # .gitkeep only
    result = collection.check_workspace(target)
    assert result["collection_state"] == "EMPTY"
    assert result["registered_physical_objects"] == 0
    assert result["verified_identities"] == 0
    assert result["genuine_photographs"] == 0
    assert result["fabricated_identity_labels"] == 0
    assert result["evaluation_ready"] is False
    assert len(result["missing_views"]) == 30
    assert len(result["missing_descriptions_by_slot"]) == 30
    assert len(result["missing_provenance_by_slot"]) == 30
    assert len(result["identity_review_slots_pending"]) == 30


def test_initialization_refuses_overwrite_and_storage_preflight(tmp_path, monkeypatch):
    target = _workspace(tmp_path)
    with pytest.raises(FileExistsError):
        collection.initialize_workspace(target)
    monkeypatch.setattr(collection.shutil, "disk_usage", lambda _: type("U", (), {"free": 1})())
    with pytest.raises(OSError, match="Insufficient free disk space"):
        collection.initialize_workspace(tmp_path / "low-space")
    assert not (tmp_path / "low-space").exists()


def test_storage_cap_stops_a_write_before_any_output(tmp_path, monkeypatch):
    target = _workspace(tmp_path)
    before = collection.workspace_size_bytes(target)
    monkeypatch.setattr(collection, "MAX_WORKSPACE_BYTES", before)
    with pytest.raises(ValueError, match="cap would be exceeded"):
        collection._safe_write(target / "too-large.txt", b"x", target)
    assert not (target / "too-large.txt").exists()


def test_registration_requires_permission_stable_unique_identity_and_keeps_pending(tmp_path):
    target = _workspace(tmp_path)
    with pytest.raises(ValueError, match="permission"):
        collection.register_object(target, "BAG_001", "Backpack", "collector-A", False)
    with pytest.raises(ValueError, match="stable category prefix"):
        collection.register_object(target, "BOTTLE_001", "Backpack", "collector-A", True)
    result = _register(target)
    assert result["identity_verification_status"] == "PENDING"
    with pytest.raises(ValueError, match="already registered"):
        _register(target)


def test_identity_verification_must_be_independent(tmp_path):
    target = _workspace(tmp_path)
    _register(target)
    with pytest.raises(ValueError, match="someone other than the collector"):
        collection.review_identity(target, "BAG_001", "VERIFIED", "collector-A", "physical inspection")
    collection.review_identity(target, "BAG_001", "VERIFIED", "reviewer-B", "physical inspection")
    row = next(row for row in collection._read_csv(target / "collection_inventory.csv")[0]
               if row["physical_object_id"] == "BAG_001")
    assert row["identity_verification_status"] == "VERIFIED"
    assert row["identity_verified_by_ref"] == "reviewer-B"


def test_photo_ingest_requires_genuine_provenance_and_records_hash_metadata(tmp_path):
    target = _workspace(tmp_path)
    _register(target)
    source = _camera_fixture(tmp_path / "camera.jpg")
    with pytest.raises(ValueError, match="camera origin"):
        collection.ingest_genuine_photo(target, "BAG_001", "img-front", source,
                                        "2026-12-19T10:00:00Z", "FRONT", "daylight", "table",
                                        "collector-A", True, False)
    result = collection.ingest_genuine_photo(target, "BAG_001", "img-front", source,
                                             "2026-12-19T10:00:00Z", "FRONT", "daylight", "table",
                                             "collector-A", True, True)
    assert result["image_source"] == "genuine_camera"
    assert len(result["sha256"]) == 64
    assert (target / result["relative_path"]).is_file()
    image_row = collection._read_csv(target / "image_inventory.csv")[0][0]
    assert image_row["physical_object_id"] == "BAG_001"
    assert image_row["image_readable"] == "pending"


def test_photo_ingest_rejects_duplicate_hash_and_short_image(tmp_path):
    target = _workspace(tmp_path)
    _register(target)
    source = _camera_fixture(tmp_path / "camera.jpg")
    collection.ingest_genuine_photo(target, "BAG_001", "img-front", source,
                                    "2026-12-19T10:00:00Z", "FRONT", "daylight", "table",
                                    "collector-A", True, True)
    with pytest.raises(ValueError, match="Exact duplicate"):
        collection.ingest_genuine_photo(target, "BAG_001", "img-front-duplicate", source,
                                        "2026-12-19T10:00:00Z", "SIDE", "daylight", "table",
                                        "collector-A", True, True)
    small = tmp_path / "small.jpg"
    Image.new("RGB", (100, 100), (1, 2, 3)).save(small)
    with pytest.raises(ValueError, match="dimensions"):
        collection.ingest_genuine_photo(target, "BAG_001", "img-small", small,
                                        "2026-12-19T10:00:00Z", "SIDE", "daylight", "table",
                                        "collector-A", True, True)


def test_report_is_pending_until_independent_review_and_description_must_differ(tmp_path):
    target = _workspace(tmp_path)
    _register(target)
    collection.review_identity(target, "BAG_001", "VERIFIED", "reviewer-ID", "physical inspection")
    for image_id, angle in (("img-lost", "FRONT"), ("img-found", "SIDE")):
        source = _camera_fixture(tmp_path / f"{image_id}.jpg", (20, 40, 60) if angle == "FRONT" else (60, 40, 20))
        collection.ingest_genuine_photo(target, "BAG_001", image_id, source,
                                        "2026-12-19T10:00:00Z", angle, "daylight", "table",
                                        "collector-A", True, True)
    lost = collection.add_genuine_report(target, "lost-001", "BAG_001", "lost", "Lost pack",
                                         "Navy pack with torn side pocket", ["img-lost"], "writer-L",
                                         "2026-12-19T09:00:00Z", genuine_status="VERIFIED")
    assert lost["genuine_status"] == "PENDING"  # creation cannot self-approve
    with pytest.raises(ValueError, match="independently"):
        collection.add_genuine_report(target, "found-copy", "BAG_001", "found", "Found pack",
                                       "Navy pack with torn side pocket", ["img-found"], "writer-F",
                                       "2026-12-19T10:00:00Z")
    collection.add_genuine_report(target, "found-001", "BAG_001", "found", "Found bag",
                                  "A blue backpack has a ripped pocket seam", ["img-found"], "writer-F",
                                  "2026-12-19T10:00:00Z")
    records = load_jsonl(target / "records.jsonl")
    assert validate_dataset(records, image_root=target)["valid"]
    for report_id, reviewer, writer in (("lost-001", "reviewer-L", "writer-L"),
                                        ("found-001", "reviewer-F", "writer-F")):
        with pytest.raises(ValueError, match="independent"):
            collection.review_report(target, report_id, "VERIFIED", writer,
                                     "VERIFIED", "VERIFIED", "VERIFIED", "physical inspection")
        collection.review_report(target, report_id, "VERIFIED", reviewer,
                                 "VERIFIED", "VERIFIED", "VERIFIED", "physical inspection")


def test_image_and_pair_reviews_are_human_gated(tmp_path):
    target = _workspace(tmp_path)
    _register(target)
    collection.review_identity(target, "BAG_001", "VERIFIED", "reviewer-ID", "physical inspection")
    for image_id, angle in (("img-lost", "FRONT"), ("img-found", "SIDE")):
        source = _camera_fixture(tmp_path / f"{image_id}.jpg", (25, 80, 100) if angle == "FRONT" else (100, 80, 25))
        collection.ingest_genuine_photo(target, "BAG_001", image_id, source,
                                        "2026-12-19T10:00:00Z", angle, "daylight", "table",
                                        "collector-A", True, True)
        with pytest.raises(ValueError, match="independent"):
            collection.review_image(target, image_id, "collector-A", True, True, "REVIEWED_DISTINCT")
        collection.review_image(target, image_id, "reviewer-image", True, True, "REVIEWED_DISTINCT")
    collection.add_genuine_report(target, "lost-001", "BAG_001", "lost", "Lost pack", "Navy pack with seam",
                                  ["img-lost"], "writer-L", "2026-12-19T09:00:00Z")
    collection.add_genuine_report(target, "found-001", "BAG_001", "found", "Found bag", "Blue bag with seam",
                                  ["img-found"], "writer-F", "2026-12-19T10:00:00Z")
    for report_id, reviewer in (("lost-001", "reviewer-L"), ("found-001", "reviewer-F")):
        collection.review_report(target, report_id, "VERIFIED", reviewer,
                                 "VERIFIED", "VERIFIED", "VERIFIED", "physical inspection")
    with pytest.raises(ValueError, match="independent"):
        collection.review_pair(target, "lost-001", "found-001", 1, "APPROVED_POSITIVE",
                               "writer-L", "direct physical identity")
    with pytest.raises(ValueError, match="Negative labels require different"):
        collection.review_pair(target, "lost-001", "found-001", 0, "APPROVED_ORDINARY_NEGATIVE",
                               "reviewer-pair", "different physical objects", "ordinary_negative")
    pending = collection.review_pair(target, "lost-001", "found-001", None, "AMBIGUOUS",
                                     "reviewer-pair", "insufficient evidence")
    assert pending["label_written"] is False
    approved = collection.review_pair(target, "lost-001", "found-001", 1, "APPROVED_POSITIVE",
                                      "reviewer-pair-2", "direct physical identity")
    assert approved["label_written"] is True
    rows = load_jsonl(target / "records.jsonl")
    assert sum(row.get("record_type") == "pair" for row in rows) == 1
    validation = validate_dataset(rows, image_root=target)
    assert validation["valid"], validation["errors"]


def test_checker_reports_privacy_and_unresolved_pair_review(tmp_path):
    target = _workspace(tmp_path)
    result = collection.check_workspace(target)
    assert result["collection_state"] == "EMPTY"
    rows = collection._read_csv(target / "collection_inventory.csv")[0]
    rows[0]["notes_without_personal_data"] = "person@example.edu"
    with (target / "collection_inventory.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=collection.INVENTORY_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    result = collection.check_workspace(target)
    assert result["collection_state"] == "IN_PROGRESS"
    assert any("Privacy violation" in error for error in result["errors"])
    assert result["research_approval_status"] == "NOT_GRANTED_BY_THIS_TOOL"


def test_split_is_blocked_until_collection_is_review_ready(tmp_path):
    target = _workspace(tmp_path)
    with pytest.raises(ValueError, match="COMPLETE_REVIEW_READY"):
        collection.prepare_grouped_split(target, target / "validation" / "records.split.jsonl")


def test_existing_grouped_split_keeps_all_object_records_together():
    reports = []
    for index in range(6):
        object_id = f"BAG_{index + 1:03d}"
        for role in ("lost", "found"):
            reports.append({"record_type": "report", "schema_version": DATASET_SCHEMA_VERSION,
                            "dataset_version": "SYNTHETIC_TEST_ONLY_SPLIT", "report_id": f"{role}-{index}",
                            "physical_object_id": object_id, "role": role, "category": "Backpack",
                            "title": f"Fixture {role}", "description": f"Synthetic software fixture {role}",
                            "images": [], "collection_provenance": {"source": "synthetic test fixture",
                                                                         "collected_at": "2026-01-01T00:00:00Z"}})
    report_rows = [row for row in reports if row["role"] == "lost"]
    found_rows = [row for row in reports if row["role"] == "found"]
    pairs = []
    for query in report_rows:
        for candidate in found_rows:
            same = query["physical_object_id"] == candidate["physical_object_id"]
            pairs.append({"record_type": "pair", "schema_version": DATASET_SCHEMA_VERSION,
                          "dataset_version": "SYNTHETIC_TEST_ONLY_SPLIT",
                          "pair_id": f"pair-{query['report_id']}-{candidate['report_id']}",
                          "query_report_id": query["report_id"], "candidate_report_id": candidate["report_id"],
                          "label": int(same), "label_type": "positive" if same else "ordinary_negative",
                          "label_provenance": {"method": "synthetic test fixture identity assignment",
                                               "reviewer_ref": "fixture-reviewer",
                                               "reviewed_at": "2026-01-01T00:00:00Z"},
                          "complete_candidate_set": True})
    split_rows, manifest = split_dataset(reports + pairs, seed=19)
    by_object = {}
    for row in split_rows:
        if row["record_type"] == "report":
            by_object.setdefault(row["physical_object_id"], set()).add(row["split"])
    assert all(len(splits) == 1 for splits in by_object.values())
    assert validate_dataset(split_rows, require_splits=True)["valid"]
    assert manifest["evaluation_ready"] is True
