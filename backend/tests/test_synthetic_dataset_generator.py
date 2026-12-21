"""Tests for the procedural synthetic dataset tool (software fixtures only)."""
import hashlib
import json
import shutil
import uuid
from pathlib import Path

import pytest
from PIL import Image

from app.ai.ground_truth_dataset import load_jsonl, validate_dataset
from scripts import generate_synthetic_dataset as generator
from scripts.check_collection_images import inspect_dataset_images


@pytest.fixture(scope="module")
def generated_dataset():
    # Pytest's Windows sandbox temp paths can exceed legacy MAX_PATH once the
    # generator adds a staging directory and image subfolders. Keep this test-only
    # fixture short and remove only the unique directory created by this fixture.
    output = Path.cwd() / f".synthetic-generator-test-{uuid.uuid4().hex[:8]}" / "dataset"
    result = Path(generator.generate_dataset(output, seed=generator.BASE_SEED)["output_dir"])
    try:
        yield result
    finally:
        shutil.rmtree(result.parent, ignore_errors=True)


def test_generation_counts_identity_metadata_and_schema(generated_dataset):
    root = generated_dataset
    rows = load_jsonl(root / "records.jsonl")
    reports = [row for row in rows if row["record_type"] == "report"]
    pairs = [row for row in rows if row["record_type"] == "pair"]
    identities = {row["physical_object_id"] for row in reports}
    images = [image for report in reports for image in report["images"]]
    assert len(identities) == 20
    assert len(images) == 100
    assert len({image["image_id"] for image in images}) == 100
    assert len({image["image_path"] for image in images}) == 100
    assert len(pairs) > 0
    required = {"image_id", "image_path", "physical_object_id", "category", "image_source",
                "variation_type", "split", "generation_seed"}
    assert all(required <= image.keys() for image in images)
    assert all(image["image_source"] == "synthetic" for image in images)
    assert all("SYNTHETIC" in report["description"] for report in reports)
    assert validate_dataset(rows, image_root=root, require_splits=True)["valid"]
    assert all(pair["label"] == int(
        next(r for r in reports if r["report_id"] == pair["query_report_id"])["physical_object_id"] ==
        next(r for r in reports if r["report_id"] == pair["candidate_report_id"])["physical_object_id"]
    ) for pair in pairs)


def test_images_decode_and_splits_are_grouped(generated_dataset):
    root = generated_dataset
    rows = load_jsonl(root / "records.jsonl")
    reports = [row for row in rows if row["record_type"] == "report"]
    assignments = {}
    for report in reports:
        assignments.setdefault(report["physical_object_id"], set()).add(report["split"])
        assert all(image["split"] == report["split"] for image in report["images"])
        for image in report["images"]:
            with Image.open(root / image["path"]) as decoded:
                decoded.verify()
            with Image.open(root / image["path"]) as decoded:
                assert decoded.size == (224, 224)
                assert decoded.format == "JPEG"
    assert all(len(splits) == 1 for splits in assignments.values())
    image_report = inspect_dataset_images(rows, root)
    assert image_report["errors"] == []


def test_generation_is_deterministic_for_seed():
    spec = generator._object_specs(generator.BASE_SEED)[0]
    seed = generator._stable_seed(generator.BASE_SEED, spec["physical_object_id"], "view-1")
    first = generator.render_synthetic_image(spec, 0, seed)
    second = generator.render_synthetic_image(spec, 0, seed)
    assert hashlib.sha256(first).digest() == hashlib.sha256(second).digest()
    assert generator._object_specs(generator.BASE_SEED) == generator._object_specs(generator.BASE_SEED)


def test_missing_and_duplicate_files_are_detected(generated_dataset, tmp_path):
    root = generated_dataset
    rows = load_jsonl(root / "records.jsonl")
    first_image = next(row for row in rows if row["record_type"] == "report")["images"][0]
    missing = tmp_path / "missing-root"
    missing.mkdir()
    missing_rows = json.loads(json.dumps(rows))
    target = next(image for row in missing_rows if row.get("record_type") == "report"
                  for image in row["images"] if image["image_id"] == first_image["image_id"])
    target["path"] = "images/not-present.jpg"
    result = inspect_dataset_images(missing_rows, root)
    assert any(error["code"] == "missing_image_file" for error in result["errors"])

    duplicate_rows = json.loads(json.dumps(rows))
    selected = [image for row in duplicate_rows if row.get("record_type") == "report" for image in row["images"]]
    selected[1]["path"] = selected[0]["path"]
    result = inspect_dataset_images(duplicate_rows, root)
    assert any(error["code"] == "duplicate_image_path" for error in result["errors"])


def test_disk_preflight_fails_safely_before_creating_output(tmp_path, monkeypatch):
    output = tmp_path / "new-dataset"
    usage = type("Usage", (), {"free": 1, "total": 1, "used": 0})()
    monkeypatch.setattr(generator.shutil, "disk_usage", lambda _path: usage)
    with pytest.raises(generator.InsufficientDiskSpaceError):
        generator.generate_dataset(output)
    assert not output.exists()
    assert list(tmp_path.iterdir()) == []


def test_existing_output_is_never_overwritten(tmp_path):
    output = tmp_path / "existing"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("preserve", encoding="utf-8")
    with pytest.raises(FileExistsError):
        generator.generate_dataset(output)
    assert marker.read_text(encoding="utf-8") == "preserve"
