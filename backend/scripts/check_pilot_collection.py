"""Report incremental 10-object pilot completeness; never approves research data."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.ground_truth_dataset import load_jsonl, validate_dataset
from scripts.check_collection_images import inspect_dataset_images


SLOT_FIELDS = {
    "collection_slot_id", "suggested_category", "collection_status", "physical_object_id",
    "permission_confirmed", "identity_verified", "privacy_review_passed", "quality_review_passed",
}
REVIEW_STATES = {"PENDING", "AMBIGUOUS", "DISPUTED", "NEEDS_REVIEW",
                 "APPROVED_POSITIVE", "APPROVED_HARD_NEGATIVE",
                 "APPROVED_ORDINARY_NEGATIVE", "EXCLUDED"}
UNRESOLVED_STATES = {"PENDING", "AMBIGUOUS", "DISPUTED", "NEEDS_REVIEW"}
COLLECTION_STATES = {"NOT_COLLECTED", "IN_PROGRESS", "COLLECTED", "EXCLUDED"}


def _read_csv(path: Path, required_fields: set[str] | None = None) -> tuple[list[dict[str, str]], list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = set(reader.fieldnames or [])
        missing = sorted((required_fields or set()) - headers)
        return list(reader), missing


def _truthy(value: Any) -> bool:
    return str(value or "").strip().casefold() in {"true", "yes", "1", "confirmed", "pass", "passed"}


def _complete_provenance(report: dict[str, Any]) -> bool:
    provenance = report.get("collection_provenance")
    return isinstance(provenance, dict) and bool(provenance.get("source")) and bool(provenance.get("collected_at"))


def check_pilot_collection(dataset_path: Path, image_root: Path, slots_path: Path,
                           pair_review_path: Path | None = None,
                           expected_objects: int = 10) -> dict[str, Any]:
    """Summarize missing evidence and invalid rows for an incremental pilot.

    Collection slots are inventory placeholders only. Only a human-verified,
    nonempty physical_object_id connects a slot to report records.
    """
    if expected_objects < 1:
        raise ValueError("expected_objects must be at least one")
    records = load_jsonl(dataset_path)
    slots, missing_slot_columns = _read_csv(slots_path, SLOT_FIELDS)
    tracker_errors = []
    if missing_slot_columns:
        tracker_errors.append({"code": "missing_slot_columns", "columns": missing_slot_columns})
    slot_ids = [row.get("collection_slot_id", "").strip() for row in slots]
    if any(not value for value in slot_ids) or len(slot_ids) != len(set(slot_ids)):
        tracker_errors.append({"code": "invalid_slot_ids", "message": "Collection slot IDs must be nonempty and unique"})
    if len(slots) != expected_objects:
        tracker_errors.append({"code": "slot_count_mismatch", "expected": expected_objects, "actual": len(slots)})

    reports = [row for row in records if row.get("record_type") == "report"]
    pairs = [row for row in records if row.get("record_type") == "pair"]
    reports_by_object: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for report in reports:
        physical_id = report.get("physical_object_id")
        if isinstance(physical_id, str) and physical_id.strip():
            reports_by_object[physical_id].append(report)

    slot_by_object: dict[str, dict[str, str]] = {}
    duplicate_object_assignments = []
    missing_slot_objects = []
    pending_human_checks = []
    for slot in slots:
        slot_id = slot.get("collection_slot_id")
        collection_status = str(slot.get("collection_status") or "").strip().upper()
        if collection_status not in COLLECTION_STATES:
            tracker_errors.append({"code": "invalid_collection_status", "slot_id": slot_id})
        physical_id = str(slot.get("physical_object_id") or "").strip()
        if not physical_id:
            missing_slot_objects.append(slot.get("collection_slot_id", ""))
            if collection_status != "NOT_COLLECTED":
                pending_human_checks.append({"slot_id": slot_id, "check": "physical object identity not assigned"})
            continue
        if physical_id in slot_by_object:
            duplicate_object_assignments.append(physical_id)
        else:
            slot_by_object[physical_id] = slot
        if not _truthy(slot.get("permission_confirmed")):
            pending_human_checks.append({"slot_id": slot_id, "check": "owner permission not confirmed"})
        if not _truthy(slot.get("identity_verified")):
            pending_human_checks.append({"slot_id": slot_id, "check": "physical object identity not verified"})
        if collection_status != "COLLECTED":
            pending_human_checks.append({"slot_id": slot_id, "check": "collection not marked collected"})
    if duplicate_object_assignments:
        tracker_errors.append({"code": "duplicate_object_slot_assignment",
                               "physical_object_ids": sorted(set(duplicate_object_assignments))})

    unassigned_objects = sorted(set(reports_by_object) - set(slot_by_object))
    role_counter: dict[str, Counter] = defaultdict(Counter)
    missing_reports = []
    missing_descriptions = []
    missing_categories = []
    missing_provenance = []
    missing_image_provenance = []
    missing_image_evidence = []
    slots_missing_report_descriptions = []
    slots_missing_report_provenance = []
    pair_labels_pending_slots = []
    image_counts = {}
    object_quality_flags = {}
    review_ready_checks = []
    for physical_id, slot in slot_by_object.items():
        object_reports = reports_by_object.get(physical_id, [])
        for report in object_reports:
            role_counter[physical_id][str(report.get("role"))] += 1
            if not str(report.get("title") or "").strip() or not str(report.get("description") or "").strip():
                missing_descriptions.append(report.get("report_id"))
            if not str(report.get("category") or "").strip():
                missing_categories.append(report.get("report_id"))
            if not _complete_provenance(report):
                missing_provenance.append(report.get("report_id"))
        absent_roles = [role for role in ("lost", "found") if role_counter[physical_id][role] == 0]
        if absent_roles:
            missing_reports.append({"collection_slot_id": slot.get("collection_slot_id"),
                                    "physical_object_id": physical_id, "roles": absent_roles})
        image_count = sum(len(row.get("images", [])) for row in object_reports
                          if isinstance(row.get("images"), list))
        image_counts[physical_id] = image_count
        for report in object_reports:
            report_images = report.get("images")
            if not isinstance(report_images, list):
                continue
            for image in report_images:
                metadata = image.get("capture_metadata") if isinstance(image, dict) else None
                source = metadata.get("source") if isinstance(metadata, dict) else None
                captured_at = metadata.get("captured_at") if isinstance(metadata, dict) else None
                try:
                    datetime.fromisoformat(str(captured_at).replace("Z", "+00:00"))
                    valid_capture_time = bool(captured_at)
                except ValueError:
                    valid_capture_time = False
                if not source or not valid_capture_time:
                    missing_image_provenance.append({"report_id": report.get("report_id"),
                                                     "image_id": image.get("image_id") if isinstance(image, dict) else None})
        if image_count < 2:
            missing_image_evidence.append({"physical_object_id": physical_id,
                                           "image_references": image_count, "minimum": 2})
        elif image_count > 3:
            object_quality_flags.setdefault(physical_id, []).append("More than three image references; review protocol deviation")
        if not _truthy(slot.get("privacy_review_passed")):
            object_quality_flags.setdefault(physical_id, []).append("Privacy review is not marked passed")
        if not _truthy(slot.get("quality_review_passed")):
            object_quality_flags.setdefault(physical_id, []).append("Human quality review is not marked passed")

    for slot in slots:
        physical_id = str(slot.get("physical_object_id") or "").strip()
        slot_id = slot.get("collection_slot_id", "")
        if not physical_id:
            missing_reports.append({"collection_slot_id": slot_id, "physical_object_id": None,
                                    "roles": ["lost", "found"]})
            slots_missing_report_descriptions.append({"collection_slot_id": slot_id,
                                                       "roles": ["lost", "found"]})
            slots_missing_report_provenance.append({"collection_slot_id": slot_id,
                                                     "roles": ["lost", "found"]})
            missing_image_evidence.append({"collection_slot_id": slot_id, "physical_object_id": None,
                                           "image_references": 0, "minimum": 2})
            pair_labels_pending_slots.append(slot_id)
            continue
        object_reports = reports_by_object.get(physical_id, [])
        missing_text_roles = [role for role in ("lost", "found") if not any(
            report.get("role") == role and str(report.get("title") or "").strip()
            and str(report.get("description") or "").strip() for report in object_reports)]
        if missing_text_roles:
            slots_missing_report_descriptions.append({"collection_slot_id": slot_id,
                                                       "physical_object_id": physical_id,
                                                       "roles": missing_text_roles})
        missing_provenance_roles = [role for role in ("lost", "found") if not any(
            report.get("role") == role and _complete_provenance(report) for report in object_reports)]
        if missing_provenance_roles:
            slots_missing_report_provenance.append({"collection_slot_id": slot_id,
                                                     "physical_object_id": physical_id,
                                                     "roles": missing_provenance_roles})
        if any(report.get("role") == "lost" for report in object_reports) and not any(
            query_report.get("role") == "found" and
            (query_report.get("report_id"), found_report.get("report_id")) in {
                (pair.get("query_report_id"), pair.get("candidate_report_id")) for pair in pairs
            }
            for query_report in object_reports for found_report in reports if found_report.get("role") == "found"
        ):
            pair_labels_pending_slots.append(slot_id)

    report_by_id = {row.get("report_id"): row for row in reports}
    found_ids = [row.get("report_id") for row in reports if row.get("role") == "found"]
    lost_ids = [row.get("report_id") for row in reports if row.get("role") == "lost"]
    labeled_edges = {(row.get("query_report_id"), row.get("candidate_report_id")) for row in pairs}
    missing_pair_labels = [
        {"query_report_id": lost_id, "candidate_report_id": found_id}
        for lost_id in lost_ids for found_id in found_ids
        if (lost_id, found_id) not in labeled_edges
    ]
    incomplete_candidate_sets = sorted({str(row.get("query_report_id")) for row in pairs
                                         if row.get("complete_candidate_set") is not True})
    dangling_pair_references = [row.get("pair_id") for row in pairs
                                if row.get("query_report_id") not in report_by_id or
                                row.get("candidate_report_id") not in report_by_id]

    pair_review_rows: list[dict[str, str]] = []
    review_tracker_errors = []
    if pair_review_path is not None:
        pair_review_rows, missing_review_columns = _read_csv(pair_review_path, {"pair_id", "review_status"})
        if missing_review_columns:
            review_tracker_errors.append({"code": "missing_pair_review_columns",
                                          "columns": missing_review_columns})
        for index, row in enumerate(pair_review_rows, start=2):
            state = str(row.get("review_status") or "").strip().upper()
            if state not in REVIEW_STATES:
                review_tracker_errors.append({"line": index, "code": "invalid_review_status"})
    unresolved_labels = [
        {"pair_id": row.get("pair_id", ""), "review_status": row.get("review_status", "").upper()}
        for row in pair_review_rows
        if str(row.get("review_status") or "").strip().upper() in UNRESOLVED_STATES
    ]

    schema_validation = validate_dataset(records, image_root)
    image_validation = inspect_dataset_images(records, image_root)
    all_schema_errors = schema_validation.get("errors", [])
    incomplete_schema_codes = {"empty_dataset", "missing_field", "missing_provenance",
                               "missing_label_provenance", "incomplete_candidate_labels"}
    schema_errors = [error for error in all_schema_errors
                     if error.get("code") not in incomplete_schema_codes]
    invalid_references = [error for error in schema_validation.get("errors", [])
                          if error.get("code") in {"unknown_pair_report", "invalid_pair_reference",
                                                     "invalid_pair_roles", "unsafe_image_path",
                                                     "missing_image_path", "duplicate_image_path"}]
    invalid_references.extend(image_validation.get("errors", []))

    missing_slot_objects = sorted(missing_slot_objects)
    expected_pair_count = len(lost_ids) * len(found_ids)
    coverage = (len(labeled_edges & {(lost_id, found_id) for lost_id in lost_ids for found_id in found_ids})
                / expected_pair_count if expected_pair_count else 0.0)
    complete_slots = len(slots) == expected_objects and not missing_slot_objects
    assigned_physical_objects = len(slot_by_object) == expected_objects and not unassigned_objects
    descriptions_complete = bool(reports) and not missing_descriptions and all(
        role_counter[obj]["lost"] == 1 and role_counter[obj]["found"] == 1 for obj in slot_by_object
    )
    categories_complete = bool(reports) and not missing_categories
    provenance_complete = bool(reports) and not missing_provenance and not missing_image_provenance
    images_complete = bool(slot_by_object) and not missing_image_evidence and not image_validation.get("errors") and not image_validation.get("warnings")
    labels_complete = (bool(lost_ids and found_ids) and not missing_pair_labels and
                       not dangling_pair_references and not incomplete_candidate_sets)
    human_checks_complete = (
        all(str(slot.get("collection_status") or "").strip().upper() == "COLLECTED" and
            _truthy(slot.get("permission_confirmed")) and _truthy(slot.get("identity_verified")) and
            _truthy(slot.get("privacy_review_passed")) and _truthy(slot.get("quality_review_passed"))
            for slot in slots if str(slot.get("physical_object_id") or "").strip())
        and not unresolved_labels and not review_tracker_errors
    )
    complete_review_ready = (
        complete_slots and assigned_physical_objects and descriptions_complete and categories_complete and provenance_complete
        and images_complete and labels_complete and human_checks_complete
        and not tracker_errors and not schema_errors and schema_validation.get("valid")
    )
    if tracker_errors or review_tracker_errors or schema_errors or invalid_references:
        collection_state = "INVALID_RECORDS_OR_TRACKER"
    elif complete_review_ready:
        collection_state = "COMPLETE_REVIEW_READY"
    else:
        collection_state = "INCOMPLETE_COLLECTION"

    return {
        "collection_state": collection_state,
        "expected_physical_objects": expected_objects,
        "collection_slots": len(slots),
        "verified_object_slots": len(slot_by_object),
        "missing_object_slots": missing_slot_objects,
        "pending_human_checks": pending_human_checks,
        "unassigned_dataset_objects": unassigned_objects,
        "report_counts": {"lost": len(lost_ids), "found": len(found_ids), "total": len(reports)},
        "missing_lost_or_found_reports": missing_reports,
        "slots_missing_report_descriptions": slots_missing_report_descriptions,
        "slots_missing_report_provenance": slots_missing_report_provenance,
        "reports_missing_title_or_description": sorted(value for value in missing_descriptions if value),
        "reports_missing_category": sorted(value for value in missing_categories if value),
        "reports_missing_provenance": sorted(value for value in missing_provenance if value),
        "images_missing_provenance": missing_image_provenance,
        "image_references_by_object": image_counts,
        "objects_missing_minimum_images": missing_image_evidence,
        "object_quality_review_flags": object_quality_flags,
        "pair_label_coverage": {"labeled_edges": len(labeled_edges), "expected_current_pool_edges": expected_pair_count,
                                "coverage": coverage, "missing_pair_labels": missing_pair_labels,
                                "queries_with_incomplete_candidate_sets": incomplete_candidate_sets,
                                "queries_without_any_pair_labels": sorted(
                                    str(query_id) for query_id in lost_ids
                                    if not any(pair.get("query_report_id") == query_id for pair in pairs)
                                )},
        "collection_slots_with_pair_labels_pending": sorted(set(pair_labels_pending_slots)),
        "unresolved_ambiguous_or_pending_labels": unresolved_labels,
        "invalid_references": invalid_references,
        "tracker_errors": tracker_errors + review_tracker_errors,
        "schema_validation": schema_validation,
        "image_validation": image_validation,
        "research_approval": "NOT_GRANTED_BY_THIS_TOOL",
        "human_review_required": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--image-root", type=Path, required=True)
    parser.add_argument("--object-slots", type=Path, required=True)
    parser.add_argument("--pair-review", type=Path)
    parser.add_argument("--expected-objects", type=int, default=10)
    args = parser.parse_args()
    try:
        result = check_pilot_collection(args.dataset, args.image_root, args.object_slots,
                                        args.pair_review, args.expected_objects)
    except (OSError, ValueError, csv.Error) as exc:
        result = {"collection_state": "INVALID_RECORDS_OR_TRACKER",
                  "error": f"{type(exc).__name__}: {exc}", "human_review_required": True,
                  "research_approval": "NOT_GRANTED_BY_THIS_TOOL"}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result.get("collection_state") == "COMPLETE_REVIEW_READY":
        return 0
    return 1 if result.get("collection_state") == "INVALID_RECORDS_OR_TRACKER" else 2


if __name__ == "__main__":
    raise SystemExit(main())
