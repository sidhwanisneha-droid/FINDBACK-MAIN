"""Versioned, privacy-aware report/pair dataset validation and grouped splitting."""
from __future__ import annotations

import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Any


DATASET_SCHEMA_VERSION = "findback-ground-truth-v1"
VALID_SPLITS = {"train", "validation", "test"}
PII_KEYS = {
    "name", "fullname", "studentname", "email", "studentemail", "useremail",
    "phone", "studentphone", "userphone", "telephone", "mobile", "studentid",
    "studentnumber", "idnumber", "contact", "contactinfo", "contactdetails",
    "address", "homeaddress", "useraddress", "password", "jwt", "token",
}
EMAIL_PATTERN = re.compile(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b")
PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+?\d[\d ().-]{7,}\d)(?!\w)")


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Load JSONL without changing source bytes or records."""
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Line {line_number}: invalid JSON: {exc.msg}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"Line {line_number}: each JSONL record must be an object")
        value["_line_number"] = line_number
        records.append(value)
    return records


def _issue(code: str, record_id: str | None, field: str | None, message: str) -> dict[str, Any]:
    return {"code": code, "record_id": record_id, "field": field, "message": message}


def _walk_for_pii_keys(value: Any, prefix: str = ""):
    if isinstance(value, dict):
        for key, nested in value.items():
            if re.sub(r"[^a-z]", "", str(key).casefold()) in PII_KEYS:
                yield f"{prefix}{key}"
            yield from _walk_for_pii_keys(nested, f"{prefix}{key}.")
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            yield from _walk_for_pii_keys(nested, f"{prefix}[{index}].")


def _walk_string_values(value: Any, prefix: str = ""):
    if isinstance(value, dict):
        for key, nested in value.items():
            yield from _walk_string_values(nested, f"{prefix}{key}.")
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            yield from _walk_string_values(nested, f"{prefix}[{index}].")
    elif isinstance(value, str):
        yield prefix.rstrip("."), value


def _contained_image_path(root: Path, raw_path: Any) -> tuple[Path | None, str | None]:
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None, "Image path must be a nonempty relative path"
    if Path(raw_path).is_absolute() or PureWindowsPath(raw_path).is_absolute() or PureWindowsPath(raw_path).drive:
        return None, "Absolute image paths are not allowed"
    normalized = raw_path.replace("\\", "/")
    if any(part in ("", ".", "..") for part in normalized.split("/")):
        return None, "Image path contains an unsafe path component"
    resolved_root = root.resolve()
    resolved = (resolved_root / Path(*normalized.split("/"))).resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError:
        return None, "Image path escapes the controlled dataset root"
    return resolved, None


def validate_dataset(records: list[dict[str, Any]], image_root: Path | None = None,
                     require_splits: bool = False) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    reports: dict[str, dict[str, Any]] = {}
    pairs: dict[str, dict[str, Any]] = {}
    image_ids: dict[str, str] = {}
    image_paths: dict[str, str] = {}
    pair_edges: dict[tuple[str, str], str] = {}
    report_signatures: dict[str, str] = {}
    versions = set()
    object_splits: dict[str, set[str]] = defaultdict(set)
    query_completeness: dict[str, set[bool]] = defaultdict(set)

    def add_error(code, record_id, field, message):
        errors.append(_issue(code, record_id, field, message))

    def add_warning(code, record_id, field, message):
        warnings.append(_issue(code, record_id, field, message))

    if not records:
        return {"valid": False, "ready_for_evaluation": False,
                "errors": [_issue("empty_dataset", None, None, "Dataset contains no records")],
                "warnings": [], "counts": {"reports": 0, "pairs": 0, "objects": 0, "images": 0}}

    for row in records:
        record_type = row.get("record_type")
        record_id = row.get("report_id") if record_type == "report" else row.get("pair_id")
        if row.get("schema_version") != DATASET_SCHEMA_VERSION:
            add_error("schema_version", record_id, "schema_version", f"Expected {DATASET_SCHEMA_VERSION}")
        dataset_version = row.get("dataset_version")
        if not isinstance(dataset_version, str) or not dataset_version.strip():
            add_error("dataset_version", record_id, "dataset_version", "A nonempty dataset_version is required")
        else:
            versions.add(dataset_version)
        for pii_key in _walk_for_pii_keys(row):
            add_error("personal_data_field", record_id, pii_key, "Personal or authentication data is prohibited")
        for string_field, string_value in _walk_string_values(row):
            if EMAIL_PATTERN.search(string_value):
                add_error("possible_personal_data", record_id, string_field, "Remove email-like personal data")
        if record_type == "report":
            if not isinstance(record_id, str) or not record_id.strip():
                add_error("report_id", record_id, "report_id", "A stable report_id is required")
                continue
            if record_id in reports:
                add_error("duplicate_report_id", record_id, "report_id", "report_id must be unique")
                continue
            reports[record_id] = row
            object_id = row.get("physical_object_id")
            if not isinstance(object_id, str) or not object_id.strip():
                add_error("physical_object_id", record_id, "physical_object_id", "Stable physical_object_id is required")
            role = row.get("role")
            if role not in ("lost", "found"):
                add_error("invalid_role", record_id, "role", "role must be 'lost' or 'found'")
            for required in ("category", "title", "description"):
                if required not in row:
                    add_error("missing_field", record_id, required, f"{required} field is required (empty string is allowed)")
            for field in ("title", "description"):
                if field in row and not isinstance(row[field], str):
                    add_error("invalid_field", record_id, field, f"{field} must be a string")
            if row.get("category") is not None and not isinstance(row.get("category"), str):
                add_error("invalid_field", record_id, "category", "category must be a string or null")
            location_metadata = row.get("location_metadata")
            if location_metadata is not None and not isinstance(location_metadata, dict):
                add_error("invalid_field", record_id, "location_metadata", "location_metadata must be an object")
            if not str(row.get("title") or "").strip() and not str(row.get("description") or "").strip():
                add_warning("no_text", record_id, None, "Report has no meaningful title or description")
            provenance = row.get("collection_provenance")
            if not isinstance(provenance, dict):
                add_error("missing_provenance", record_id, "collection_provenance", "source and collected_at are required")
            else:
                for field in ("source", "collected_at"):
                    value = provenance.get(field)
                    if value is None:
                        add_error("missing_provenance", record_id, f"collection_provenance.{field}",
                                  "Must be a nonempty string")
                    elif not isinstance(value, str):
                        add_error("invalid_provenance", record_id, f"collection_provenance.{field}",
                                  "Must be a nonempty string")
                    elif not value.strip():
                        add_error("missing_provenance", record_id, f"collection_provenance.{field}",
                                  "Must be a nonempty string")
                collected_at = provenance.get("collected_at")
                if isinstance(collected_at, str) and collected_at.strip():
                    try:
                        datetime.fromisoformat(collected_at.replace("Z", "+00:00"))
                    except ValueError:
                        add_error("invalid_provenance_datetime", record_id, "collection_provenance.collected_at", "Must be ISO-8601")
            signature_payload = {key: row.get(key) for key in
                                 ("physical_object_id", "role", "category", "title", "description", "images")}
            signature = hashlib.sha256(json.dumps(signature_payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            if signature in report_signatures:
                add_warning("duplicate_report_content", record_id, None,
                            f"Report content duplicates {report_signatures[signature]}; review whether this is a duplicate record")
            else:
                report_signatures[signature] = record_id
            date_value = row.get("report_datetime")
            if date_value is not None:
                try:
                    datetime.fromisoformat(str(date_value).replace("Z", "+00:00"))
                except ValueError:
                    add_error("invalid_datetime", record_id, "report_datetime", "Must be ISO-8601 when supplied")
            text_for_pii = " ".join(str(row.get(key) or "") for key in ("title", "description"))
            if PHONE_PATTERN.search(text_for_pii):
                add_warning("possible_phone_number", record_id, "title/description", "Review possible phone-like text before release")
            if "split" in row:
                if not isinstance(row["split"], str) or row["split"] not in VALID_SPLITS:
                    add_error("invalid_split", record_id, "split", "split must be train, validation or test")
                elif isinstance(object_id, str):
                    object_splits[object_id].add(row["split"])
            elif require_splits:
                add_error("missing_split", record_id, "split", "Grouped split assignment is required")
            images = row.get("images")
            if not isinstance(images, list):
                add_error("invalid_images", record_id, "images", "images must be a list (empty is allowed)")
                continue
            if not images:
                add_warning("missing_image", record_id, "images", "Report has no image; image evaluation will exclude this report")
            for index, image in enumerate(images):
                field = f"images[{index}]"
                if not isinstance(image, dict):
                    add_error("invalid_image", record_id, field, "Image entry must be an object")
                    continue
                if "capture_metadata" in image and not isinstance(image["capture_metadata"], dict):
                    add_error("invalid_capture_metadata", record_id, field + ".capture_metadata", "capture_metadata must be an object when supplied")
                image_id = image.get("image_id")
                if not isinstance(image_id, str) or not image_id.strip():
                    add_error("image_id", record_id, field + ".image_id", "A stable image_id is required")
                elif image_id in image_ids:
                    add_error("duplicate_image_id", record_id, field + ".image_id", "image_id must be globally unique")
                else:
                    image_ids[image_id] = record_id
                raw_path = image.get("path")
                if image_root is not None:
                    safe_path, reason = _contained_image_path(image_root, raw_path)
                    if reason:
                        add_error("unsafe_image_path", record_id, field + ".path", reason)
                    elif safe_path is not None:
                        canonical = str(safe_path).casefold()
                        if canonical in image_paths:
                            add_error("duplicate_image_path", record_id, field + ".path", "Image path is duplicated")
                        else:
                            image_paths[canonical] = record_id
                        if not safe_path.is_file():
                            add_warning("missing_image_file", record_id, field + ".path", "Referenced image file does not exist")
                elif raw_path is None:
                    add_error("missing_image_path", record_id, field + ".path", "Image path is required")

        elif record_type == "pair":
            if not isinstance(record_id, str) or not record_id.strip():
                add_error("pair_id", record_id, "pair_id", "A stable pair_id is required")
                continue
            if record_id in pairs:
                add_error("duplicate_pair_id", record_id, "pair_id", "pair_id must be unique")
                continue
            pairs[record_id] = row
            query_id, candidate_id = row.get("query_report_id"), row.get("candidate_report_id")
            pair_refs_valid = isinstance(query_id, str) and isinstance(candidate_id, str)
            if not pair_refs_valid:
                add_error("invalid_pair_reference", record_id, None, "query_report_id and candidate_report_id are required")
            elif query_id == candidate_id:
                add_error("self_pair", record_id, None, "A report cannot be paired with itself")
            if pair_refs_valid:
                key = (query_id, candidate_id)
                if key in pair_edges:
                    add_error("duplicate_pair", record_id, None, f"Pair duplicates {pair_edges[key]}")
                else:
                    pair_edges[key] = record_id
            label = row.get("label")
            if type(label) is not int or label not in (0, 1):
                add_error("invalid_label", record_id, "label", "label must be integer 0 or 1")
            label_type = row.get("label_type")
            if label_type not in ("positive", "hard_negative", "ordinary_negative"):
                add_error("invalid_label_type", record_id, "label_type", "Explicit positive, hard_negative or ordinary_negative is required")
            label_provenance = row.get("label_provenance")
            if not isinstance(label_provenance, dict) or not all(label_provenance.get(field) for field in ("method", "reviewer_ref", "reviewed_at")):
                add_error("missing_label_provenance", record_id, "label_provenance", "method, pseudonymous reviewer_ref and reviewed_at are required")
            else:
                for field in ("method", "reviewer_ref", "reviewed_at"):
                    value = label_provenance.get(field)
                    if not isinstance(value, str):
                        add_error("invalid_label_provenance", record_id, f"label_provenance.{field}",
                                  "Must be a nonempty string")
                    elif not value.strip():
                        add_error("missing_label_provenance", record_id, f"label_provenance.{field}",
                                  "Must be a nonempty string")
                reviewer_ref = label_provenance.get("reviewer_ref")
                if isinstance(reviewer_ref, str) and EMAIL_PATTERN.search(reviewer_ref):
                    add_error("personal_reviewer_reference", record_id, "label_provenance.reviewer_ref", "Reviewer reference must be pseudonymous")
                reviewed_at = label_provenance.get("reviewed_at")
                if isinstance(reviewed_at, str) and reviewed_at.strip():
                    try:
                        datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
                    except ValueError:
                        add_error("invalid_review_datetime", record_id, "label_provenance.reviewed_at", "Must be ISO-8601")
            complete = row.get("complete_candidate_set")
            if not isinstance(complete, bool):
                add_error("invalid_completeness", record_id, "complete_candidate_set", "complete_candidate_set must be boolean")
            elif isinstance(query_id, str):
                query_completeness[query_id].add(complete)
            if "production_eligible" in row and not isinstance(row["production_eligible"], bool):
                add_error("invalid_production_eligibility", record_id, "production_eligible",
                          "production_eligible must be boolean when supplied")
            elif "production_eligible" not in row:
                add_warning("missing_production_eligibility", record_id, "production_eligible",
                            "Production-pipeline evaluation requires query-specific active/cross-user eligibility")
            if "split" in row and (not isinstance(row["split"], str) or row["split"] not in VALID_SPLITS):
                add_error("invalid_split", record_id, "split", "split must be train, validation or test")
            elif require_splits and "split" not in row:
                add_error("missing_split", record_id, "split", "Pair split assignment is required")
        else:
            add_error("record_type", record_id, "record_type", "record_type must be report or pair")

    if len(versions) > 1:
        add_error("mixed_dataset_versions", None, "dataset_version", "All records in one JSONL file must share dataset_version")

    for object_id, splits in object_splits.items():
        if len(splits) > 1:
            add_error("object_split_leakage", object_id, "split", "Reports/images for one physical object cross splits")
    for query_id, flags in query_completeness.items():
        if len(flags) > 1:
            add_error("inconsistent_candidate_completeness", query_id, "complete_candidate_set", "All query pairs must agree on candidate-set completeness")

    for pair_id, pair in pairs.items():
        query_id, candidate_id = pair.get("query_report_id"), pair.get("candidate_report_id")
        if not isinstance(query_id, str) or not isinstance(candidate_id, str):
            continue
        query = reports.get(query_id)
        candidate = reports.get(candidate_id)
        if query is None or candidate is None:
            add_error("unknown_pair_report", pair_id, None, "Pair references a report_id absent from the dataset")
            continue
        if query.get("role") != "lost" or candidate.get("role") != "found":
            add_error("invalid_pair_roles", pair_id, None, "Retrieval pairs must reference lost query then found candidate")
        same_object = query.get("physical_object_id") == candidate.get("physical_object_id")
        label = pair.get("label")
        label_type = pair.get("label_type")
        if label == 1 and (not same_object or label_type != "positive"):
            add_error("invalid_positive_pair", pair_id, None, "Positive labels require the same physical_object_id and label_type=positive")
        if label == 0 and (same_object or label_type not in ("hard_negative", "ordinary_negative")):
            add_error("invalid_negative_pair", pair_id, None, "Negative labels require different physical_object_id values")
        if "split" in pair and query.get("split") != candidate.get("split"):
            add_error("pair_split_leakage", pair_id, "split", "Pair endpoints must belong to the same object-grouped split")
        elif "split" in pair and pair.get("split") != query.get("split"):
            add_error("pair_split_mismatch", pair_id, "split", "Pair split must match both referenced reports")

    for query_id, completeness in query_completeness.items():
        if completeness != {True} or query_id not in reports:
            continue
        query = reports[query_id]
        query_split = query.get("split")
        candidate_ids = {report_id for report_id, report in reports.items()
                         if report.get("role") == "found" and
                         (query_split is None or report.get("split") == query_split)}
        labeled_ids = {pair.get("candidate_report_id") for pair in pairs.values()
                       if pair.get("query_report_id") == query_id and
                       (query_split is None or pair.get("split") == query_split)}
        missing = sorted(candidate_ids - labeled_ids)
        if missing:
            add_error("incomplete_candidate_labels", query_id, "complete_candidate_set",
                      f"Candidate set marked complete but {len(missing)} found report(s) lack explicit labels")

    split_objects = {split: set() for split in VALID_SPLITS}
    split_pair_labels = {split: Counter() for split in VALID_SPLITS}
    for report in reports.values():
        split = report.get("split")
        if isinstance(split, str) and split in split_objects:
            split_objects[split].add(report.get("physical_object_id"))
    for pair in pairs.values():
        split = pair.get("split")
        if isinstance(split, str) and split in split_pair_labels and pair.get("label") in (0, 1):
            split_pair_labels[split][pair["label"]] += 1
    limitations = []
    if len({row.get("physical_object_id") for row in reports.values()}) < 6:
        limitations.append("Fewer than six physical objects cannot provide at least two objects in each of train/validation/test.")
    if require_splits:
        for split in VALID_SPLITS:
            if not split_objects[split]:
                limitations.append(f"The {split} split has no physical objects.")
            if split_pair_labels[split][0] == 0 or split_pair_labels[split][1] == 0:
                limitations.append(f"The {split} split does not contain both positive and negative labeled pairs.")
    return {
        "valid": not errors,
        "ready_for_evaluation": not errors and not limitations,
        "errors": errors,
        "warnings": warnings,
        "limitations": limitations,
        "counts": {"reports": len(reports), "pairs": len(pairs),
                   "objects": len({row.get("physical_object_id") for row in reports.values()}),
                   "images": len(image_ids),
                   "split_object_counts": {split: len(values) for split, values in split_objects.items()},
                   "split_pair_label_counts": {split: {str(k): v for k, v in counts.items()}
                                                for split, counts in split_pair_labels.items()}},
    }


def split_dataset(records: list[dict[str, Any]], seed: int, train_fraction: float = 0.7,
                  validation_fraction: float = 0.15, test_fraction: float = 0.15,
                  image_root: Path | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    fractions = (train_fraction, validation_fraction, test_fraction)
    if any(value <= 0 for value in fractions) or abs(sum(fractions) - 1.0) > 1e-8:
        raise ValueError("Split fractions must be positive and sum to 1")
    base_validation = validate_dataset(records, image_root=image_root)
    if base_validation["errors"]:
        raise ValueError(f"Dataset has {len(base_validation['errors'])} validation errors")
    objects = sorted({row["physical_object_id"] for row in records if row.get("record_type") == "report"})
    shuffled = list(objects)
    random.Random(seed).shuffle(shuffled)
    count = len(shuffled)
    if count >= 6:
        validation_count = max(2, round(count * validation_fraction))
        test_count = max(2, round(count * test_fraction))
        while validation_count + test_count > count - 2:
            if validation_count >= test_count and validation_count > 2:
                validation_count -= 1
            elif test_count > 2:
                test_count -= 1
            else:
                break
        train_count = count - validation_count - test_count
    else:
        validation_count = 1 if count >= 2 else 0
        test_count = 1 if count >= 3 else 0
        train_count = count - validation_count - test_count
    assignment = {}
    assignment.update({object_id: "train" for object_id in shuffled[:train_count]})
    assignment.update({object_id: "validation" for object_id in shuffled[train_count:train_count + validation_count]})
    assignment.update({object_id: "test" for object_id in shuffled[train_count + validation_count:]})

    report_by_id = {row["report_id"]: row for row in records if row.get("record_type") == "report"}
    output = []
    excluded_cross_split_pairs = []
    for original in records:
        row = {key: value for key, value in original.items() if key != "_line_number"}
        if row.get("record_type") == "report":
            row["split"] = assignment[row["physical_object_id"]]
            output.append(row)
        else:
            query = report_by_id[row["query_report_id"]]
            candidate = report_by_id[row["candidate_report_id"]]
            query_split = assignment[query["physical_object_id"]]
            candidate_split = assignment[candidate["physical_object_id"]]
            if query_split != candidate_split:
                excluded_cross_split_pairs.append(row.get("pair_id"))
                continue
            row["split"] = query_split
            output.append(row)

    validated = validate_dataset(output, image_root=image_root, require_splits=True)
    limitations = list(validated["limitations"])
    if count < 6:
        limitations.insert(0, f"Only {count} physical objects; generated assignments are exploratory and not evaluation-ready.")
    manifest = {
        "schema_version": DATASET_SCHEMA_VERSION,
        "dataset_version": next((row.get("dataset_version") for row in records if row.get("dataset_version")), None),
        "split_seed": seed,
        "fractions": {"train": train_fraction, "validation": validation_fraction, "test": test_fraction},
        "object_assignment_sha256": hashlib.sha256(json.dumps(assignment, sort_keys=True).encode()).hexdigest(),
        "object_counts": {split: list(assignment.values()).count(split) for split in VALID_SPLITS},
        "excluded_cross_split_pair_ids": excluded_cross_split_pairs,
        "excluded_cross_split_pair_count": len(excluded_cross_split_pairs),
        "evaluation_ready": not limitations and not validated["errors"],
        "limitations": limitations,
        "validation": validated,
    }
    return output, manifest
