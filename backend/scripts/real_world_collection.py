"""Initialize and manage a genuine-photo FindBack collection workspace.

This tool never generates images or labels. A collector must attest to camera origin,
permission, and physical identity; a separate human reviewer records verification.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from PIL import ExifTags, Image

from app.ai.ground_truth_dataset import DATASET_SCHEMA_VERSION, _contained_image_path, load_jsonl, split_dataset, validate_dataset
from scripts.check_collection_images import SUPPORTED_EXTENSIONS, inspect_dataset_images


MAX_WORKSPACE_BYTES = 100 * 1024 * 1024
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MIN_FREE_RESERVE_BYTES = 2 * 1024 * 1024
MIN_IMAGE_WIDTH = 224
MIN_IMAGE_HEIGHT = 224
TARGET_OBJECTS = 30
SPLIT_SEED_DEFAULT = 2026
IDENTITY_STATES = {"PENDING", "VERIFIED", "REJECTED", "NEEDS_REVIEW"}
REVIEW_STATES = {"PENDING", "AMBIGUOUS", "DISPUTED", "NEEDS_REVIEW",
                 "APPROVED_POSITIVE", "APPROVED_HARD_NEGATIVE", "APPROVED_ORDINARY_NEGATIVE", "EXCLUDED"}
CATEGORY_PREFIX = {
    "Backpack": "BAG", "Bottle": "BOTTLE", "Wallet": "WALLET", "Laptop": "LAPTOP",
    "Book": "BOOK", "Handbag": "HANDBAG", "Headphones": "HEADPHONES", "Keys": "KEYS",
}
TARGET_CATEGORIES = (
    ("Backpack", 4), ("Bottle", 4), ("Wallet", 4), ("Laptop", 4),
    ("Book", 4), ("Handbag", 4), ("Headphones", 3), ("Keys", 3),
)
INVENTORY_FIELDS = [
    "collection_slot_id", "suggested_category", "collection_status", "physical_object_id",
    "collector_ref", "registered_at", "permission_confirmed", "identity_verification_status",
    "identity_verified", "identity_verified_by_ref", "identity_verified_at", "identity_evidence_method",
    "privacy_review_passed", "quality_review_passed", "notes_without_personal_data",
]
IMAGE_FIELDS = [
    "image_id", "physical_object_id", "category", "relative_path", "image_source", "collector_ref", "captured_at",
    "view_angle", "lighting", "background", "sha256", "file_size_bytes", "image_readable",
    "permission_confirmed", "privacy_review_passed", "exact_duplicate_checked",
    "near_duplicate_review_status", "review_notes_without_personal_data",
]
PROGRESS_FIELDS = [
    "collection_slot_id", "physical_object_id", "lost_report_id", "found_report_id",
    "lost_report_complete", "found_report_complete", "independent_writing_review_status",
    "image_evidence_complete", "report_provenance_complete", "image_provenance_complete",
    "pair_labels_complete", "privacy_review_complete", "quality_review_complete",
    "notes_without_personal_data",
]
PAIR_REVIEW_FIELDS = [
    "pair_id", "query_report_id", "candidate_report_id", "review_status",
    "identity_evidence_method", "reviewer_ref", "reviewed_at", "non_personal_notes",
]
REQUIRED_VIEWS = {"FRONT", "SIDE", "BACK", "DISTINGUISHING_DETAIL"}
SAFE_ID = re.compile(r"^[A-Z][A-Z0-9]*_[0-9]{3,}$")
SAFE_REF = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{2,63}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def _csv_bytes(fields: list[str], rows: list[dict[str, Any]]) -> bytes:
    from io import StringIO
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def workspace_size_bytes(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())


def _safe_write(path: Path, payload: bytes, root: Path, replacing: bool = False) -> None:
    old_size = path.stat().st_size if replacing and path.is_file() else 0
    projected = workspace_size_bytes(root) - old_size + len(payload)
    if projected > MAX_WORKSPACE_BYTES:
        raise ValueError(f"Workspace cap would be exceeded: projected {projected} bytes, maximum {MAX_WORKSPACE_BYTES}.")
    path.write_bytes(payload)


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]], root: Path) -> None:
    payload = _csv_bytes(fields, rows)
    temporary = path.with_name(f".{path.name}.tmp-{uuid.uuid4().hex}")
    try:
        _safe_write(temporary, payload, root)
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _existing_parent(path: Path) -> Path:
    current = path
    while not current.exists():
        current = current.parent
    return current


def initialize_workspace(workspace: Path, target_objects: int = TARGET_OBJECTS) -> dict[str, Any]:
    """Create only empty templates; refuse existing destinations and low disk space."""
    workspace = Path(workspace).resolve()
    if workspace.exists():
        raise FileExistsError(f"Refusing to overwrite existing collection workspace: {workspace}")
    if target_objects != sum(count for _, count in TARGET_CATEGORIES):
        raise ValueError(f"The category plan defines exactly {sum(count for _, count in TARGET_CATEGORIES)} slots; target_objects must match it.")
    probe = _existing_parent(workspace.parent)
    available = shutil.disk_usage(probe).free
    estimated_bytes = 128 * 1024
    if available < estimated_bytes + MIN_FREE_RESERVE_BYTES:
        raise OSError(f"Insufficient free disk space: need {estimated_bytes + MIN_FREE_RESERVE_BYTES}, have {available}.")

    workspace.parent.mkdir(parents=True, exist_ok=True)
    staging = workspace.with_name(f".{workspace.name}.staging-{uuid.uuid4().hex}")
    staging.mkdir()
    try:
        (staging / "images").mkdir()
        (staging / "images" / ".gitkeep").write_bytes(b"")
        (staging / "records.jsonl").write_bytes(b"")
        inventory = []
        progress = []
        slot = 1
        for category, count in TARGET_CATEGORIES:
            for _ in range(count):
                slot_id = f"slot-{slot:03d}"
                inventory.append({
                    "collection_slot_id": slot_id, "suggested_category": category,
                    "collection_status": "NOT_COLLECTED", "physical_object_id": "",
                    "collector_ref": "", "registered_at": "", "permission_confirmed": "",
                    "identity_verification_status": "PENDING", "identity_verified": "no",
                    "identity_verified_by_ref": "", "identity_verified_at": "",
                    "identity_evidence_method": "", "privacy_review_passed": "",
                    "quality_review_passed": "", "notes_without_personal_data": "",
                })
                progress.append({
                    "collection_slot_id": slot_id, "physical_object_id": "", "lost_report_id": "",
                    "found_report_id": "", "lost_report_complete": "no", "found_report_complete": "no",
                    "independent_writing_review_status": "PENDING", "image_evidence_complete": "no",
                    "report_provenance_complete": "no", "image_provenance_complete": "no",
                    "pair_labels_complete": "no", "privacy_review_complete": "no",
                    "quality_review_complete": "no", "notes_without_personal_data": "",
                })
                slot += 1
        _safe_write(staging / "collection_inventory.csv", _csv_bytes(INVENTORY_FIELDS, inventory), staging)
        _safe_write(staging / "annotation_progress.csv", _csv_bytes(PROGRESS_FIELDS, progress), staging)
        _safe_write(staging / "image_inventory.csv", _csv_bytes(IMAGE_FIELDS, []), staging)
        _safe_write(staging / "pair_review.csv", _csv_bytes(PAIR_REVIEW_FIELDS, []), staging)
        manifest = {
            "schema_version": DATASET_SCHEMA_VERSION,
            "dataset_version": "findback-real-world-v1",
            "dataset_kind": "consented_genuine_camera_photographs_only",
            "workspace_state_at_initialization": "EMPTY",
            "target_physical_objects": target_objects,
            "target_categories": [{"category": name, "object_slots": count} for name, count in TARGET_CATEGORIES],
            "target_photographs_per_object": {"minimum": 4, "maximum": 6},
            "required_views": sorted(REQUIRED_VIEWS),
            "actual_registered_objects": 0,
            "actual_genuine_photographs": 0,
            "fabricated_identity_labels": 0,
            "research_approval_status": "NOT_APPROVED_FOR_EVALUATION",
            "evaluation_ready": False,
            "storage": {"maximum_bytes": MAX_WORKSPACE_BYTES, "estimated_initial_bytes": estimated_bytes,
                        "preflight_available_bytes": available, "preflight_path": str(probe)},
            "notes": "Slot rows are planning targets, not objects or identity labels. No genuine images or reports are included.",
        }
        _safe_write(staging / "manifest.json", _json_bytes(manifest), staging)
        readme = (
            "# Real-world collection workspace v1\n\n"
            "Empty collection workspace using the existing `findback-ground-truth-v1` JSONL schema. "
            "Slot rows are planning placeholders only. No photographs, real object IDs, reports, or labels "
            "were fabricated. Research approval is not granted by initialization or validation.\n\n"
            "See `docs/REAL_WORLD_DATA_COLLECTION_V1.md` for collection, privacy, and review procedures.\n"
        ).encode("utf-8")
        _safe_write(staging / "README.md", readme, staging)
        actual_size = workspace_size_bytes(staging)
        if actual_size > MAX_WORKSPACE_BYTES:
            raise ValueError(f"Initial workspace would exceed 100 MiB: {actual_size} bytes")
        if workspace.exists():
            raise FileExistsError(f"Destination appeared during initialization; refusing overwrite: {workspace}")
        staging.rename(workspace)
        return {"workspace": str(workspace), "workspace_size_bytes": actual_size,
                "free_disk_bytes": available, "registered_objects": 0, "genuine_photographs": 0,
                "fabricated_identity_labels": 0, "collection_state": "EMPTY",
                "research_approval_status": "NOT_APPROVED_FOR_EVALUATION"}
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


def _read_csv(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader), list(reader.fieldnames or [])


def _write_csv_update(path: Path, required: list[str], rows: list[dict[str, str]], workspace: Path) -> None:
    fields = list(dict.fromkeys(required + list(rows[0].keys() if rows else [])))
    _write_csv(path, fields, rows, workspace)


def _refresh_progress(workspace: Path) -> None:
    """Rebuild the human-facing progress columns from current records and reviews."""
    inventory, _ = _read_csv(workspace / "collection_inventory.csv")
    progress, _ = _read_csv(workspace / "annotation_progress.csv")
    image_rows, _ = _read_csv(workspace / "image_inventory.csv")
    reviews, _ = _read_csv(workspace / "pair_review.csv")
    records = load_jsonl(workspace / "records.jsonl")
    reports = [row for row in records if row.get("record_type") == "report"]
    pairs = [row for row in records if row.get("record_type") == "pair"]
    images_by_id = {row.get("image_id"): row for row in image_rows}
    review_by_pair = {row.get("pair_id"): row for row in reviews}
    progress_by_slot = {row.get("collection_slot_id"): row for row in progress}
    for slot in inventory:
        slot_id = slot.get("collection_slot_id")
        identity = str(slot.get("physical_object_id") or "").strip()
        item_reports = [row for row in reports if row.get("physical_object_id") == identity] if identity else []
        lost = next((row for row in item_reports if row.get("role") == "lost"), None)
        found = next((row for row in item_reports if row.get("role") == "found"), None)
        item_images = [row for row in image_rows if row.get("physical_object_id") == identity] if identity else []
        linked = {image.get("image_id") for report in item_reports for image in report.get("images", [])
                  if isinstance(image, dict)}
        item_report_ids = {r.get("report_id") for r in item_reports}
        item_pairs = [pair for pair in pairs if pair.get("query_report_id") in item_report_ids
                      or pair.get("candidate_report_id") in item_report_ids]
        matching = [review_by_pair.get(pair.get("pair_id"), {}).get("review_status", "") for pair in item_pairs]
        all_edges_approved = bool(item_pairs) and all(str(status).startswith("APPROVED_") for status in matching)
        row = progress_by_slot.get(slot_id)
        if row is None:
            continue
        row.update({
            "physical_object_id": identity,
            "lost_report_id": (lost or {}).get("report_id", ""),
            "found_report_id": (found or {}).get("report_id", ""),
            "lost_report_complete": "yes" if lost and str(lost.get("title") or "").strip() and str(lost.get("description") or "").strip() else "no",
            "found_report_complete": "yes" if found and str(found.get("title") or "").strip() and str(found.get("description") or "").strip() else "no",
            "independent_writing_review_status": "VERIFIED" if lost and found
                and lost.get("writer_ref") != found.get("writer_ref")
                and lost.get("description_review_status") == found.get("description_review_status") == "VERIFIED" else "PENDING",
            "image_evidence_complete": "yes" if 4 <= len(item_images) <= 6 and REQUIRED_VIEWS <= {
                str(row.get("view_angle") or "").upper() for row in item_images} else "no",
            "report_provenance_complete": "yes" if lost and found and all(
                isinstance(report.get("collection_provenance"), dict)
                and report["collection_provenance"].get("source") == "genuine_camera"
                and report["collection_provenance"].get("collected_at") for report in (lost, found)) else "no",
            "image_provenance_complete": "yes" if item_images and all(
                image.get("image_source") == "genuine_camera" and image.get("captured_at")
                and SHA256_RE.fullmatch(str(image.get("sha256") or "")) for image in item_images) else "no",
            "pair_labels_complete": "yes" if all_edges_approved else "no",
            "privacy_review_complete": "yes" if _status(slot.get("privacy_review_passed")) == "YES"
                and item_images and all(_status(image.get("privacy_review_passed")) == "YES" for image in item_images) else "no",
            "quality_review_complete": "yes" if item_images and all(
                _status(image.get("image_readable")) == "YES"
                and _status(image.get("near_duplicate_review_status")) in {"REVIEWED_DISTINCT", "REVIEWED_NO_ISSUE"}
                for image in item_images) else "no",
        })
    _write_csv_update(workspace / "annotation_progress.csv", PROGRESS_FIELDS, progress, workspace)


def register_object(workspace: Path, physical_object_id: str, category: str,
                    collector_ref: str, permission_confirmed: bool) -> dict[str, Any]:
    """Register a collector-assigned object ID; identity remains PENDING for independent review."""
    workspace = Path(workspace).resolve()
    if not permission_confirmed:
        raise ValueError("Owner permission must be confirmed before registering an object.")
    if not SAFE_REF.fullmatch(collector_ref or ""):
        raise ValueError("collector_ref must be an opaque pseudonymous reference, not a name/contact value.")
    prefix = CATEGORY_PREFIX.get(category)
    if not prefix or not SAFE_ID.fullmatch(physical_object_id or "") or not physical_object_id.startswith(prefix + "_"):
        raise ValueError("Physical ID must use the stable category prefix and format, e.g. BAG_001.")
    path = workspace / "collection_inventory.csv"
    rows, headers = _read_csv(path)
    if not set(INVENTORY_FIELDS).issubset(headers):
        raise ValueError("Collection inventory is missing required columns.")
    if any(row.get("physical_object_id", "").strip() == physical_object_id for row in rows):
        raise ValueError(f"Physical object ID is already registered: {physical_object_id}")
    slot = next((row for row in rows if not row.get("physical_object_id", "").strip()
                 and row.get("suggested_category") == category), None)
    if slot is None:
        raise ValueError(f"No unassigned planning slot remains for category {category}.")
    slot.update({"physical_object_id": physical_object_id, "collection_status": "IN_PROGRESS",
                 "collector_ref": collector_ref, "registered_at": datetime.now(timezone.utc).isoformat(),
                 "permission_confirmed": "yes", "identity_verification_status": "PENDING",
                 "identity_verified": "no", "privacy_review_passed": "pending",
                 "quality_review_passed": "pending"})
    _write_csv_update(path, INVENTORY_FIELDS, rows, workspace)
    _refresh_progress(workspace)
    return {"physical_object_id": physical_object_id, "category": category,
            "identity_verification_status": "PENDING", "research_approval_status": "NOT_APPROVED_FOR_EVALUATION"}


def review_identity(workspace: Path, physical_object_id: str, status: str,
                    reviewer_ref: str, evidence_method: str,
                    reviewed_at: str | None = None) -> None:
    """Record an independent human identity decision; never infer from image similarity."""
    workspace = Path(workspace).resolve()
    status = status.strip().upper()
    if status not in IDENTITY_STATES:
        raise ValueError(f"Identity status must be one of {sorted(IDENTITY_STATES)}.")
    if not SAFE_REF.fullmatch(reviewer_ref or "") or not evidence_method.strip():
        raise ValueError("A pseudonymous reviewer_ref and nonempty physical evidence method are required.")
    reviewed_at = reviewed_at or datetime.now(timezone.utc).isoformat()
    try:
        datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("reviewed_at must be ISO-8601.") from exc
    path = workspace / "collection_inventory.csv"
    rows, headers = _read_csv(path)
    slot = next((row for row in rows if row.get("physical_object_id", "").strip() == physical_object_id), None)
    if slot is None:
        raise ValueError(f"Object is not registered: {physical_object_id}")
    if status == "VERIFIED" and reviewer_ref == slot.get("collector_ref"):
        raise ValueError("Identity verification must be performed by someone other than the collector.")
    slot.update({"identity_verification_status": status,
                 "identity_verified": "yes" if status == "VERIFIED" else "no",
                 "identity_verified_by_ref": reviewer_ref, "identity_verified_at": reviewed_at,
                 "identity_evidence_method": evidence_method.strip()})
    _write_csv_update(path, INVENTORY_FIELDS, rows, workspace)
    _refresh_progress(workspace)


def ingest_genuine_photo(workspace: Path, physical_object_id: str, image_id: str,
                         source_path: Path, captured_at: str, view_angle: str,
                         lighting: str, background: str, collector_ref: str,
                         permission_confirmed: bool, camera_origin_confirmed: bool) -> dict[str, Any]:
    """Copy one consented camera original once into the workspace, with no image augmentation.

    EXIF GPS is rejected to reduce privacy risk. The source image is never modified.
    Camera origin and permission are human attestations and cannot be inferred here.
    """
    workspace, source_path = Path(workspace).resolve(), Path(source_path).resolve()
    if not permission_confirmed or not camera_origin_confirmed:
        raise ValueError("Explicit human confirmation of owner permission and genuine camera origin is required.")
    if not SAFE_REF.fullmatch(collector_ref or "") or not re.fullmatch(r"[A-Za-z0-9_-]{3,80}", image_id or ""):
        raise ValueError("Use opaque path-safe image and collector references.")
    try:
        datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError("captured_at must be an ISO-8601 timestamp.") from exc
    if not source_path.is_file() or source_path.suffix.casefold() not in SUPPORTED_EXTENSIONS:
        raise ValueError("Source must be an existing supported image file.")
    file_size = source_path.stat().st_size
    if file_size <= 0 or file_size > MAX_IMAGE_BYTES:
        raise ValueError(f"Image must be between 1 byte and {MAX_IMAGE_BYTES} bytes.")
    try:
        with Image.open(source_path) as im:
            image_format = im.format
            width, height = im.size
            exif = im.getexif()
            gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo) if exif and ExifTags.IFD.GPSInfo in exif else {}
            if gps_ifd:
                raise ValueError("Remove GPS/EXIF location metadata from the collection copy before ingest.")
            sensitive_tags = {271, 272, 305, 315, 33432, 37500, 37510, 42033, 42035, 42036}
            if any(tag in sensitive_tags for tag in exif):
                raise ValueError("Remove camera/owner/serial/comment EXIF fields from the collection copy before ingest.")
            im.verify()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Source image cannot be decoded by Pillow.") from exc
    if width < MIN_IMAGE_WIDTH or height < MIN_IMAGE_HEIGHT:
        raise ValueError(f"Image dimensions must be at least {MIN_IMAGE_WIDTH}x{MIN_IMAGE_HEIGHT}.")
    if image_format not in {"JPEG", "PNG", "WEBP", "BMP", "TIFF"}:
        raise ValueError("Decoded image format is unsupported.")

    inventory_path = workspace / "collection_inventory.csv"
    objects, _ = _read_csv(inventory_path)
    obj = next((row for row in objects if row.get("physical_object_id", "").strip() == physical_object_id), None)
    if obj is None:
        raise ValueError("Register the physical object before ingesting its images.")
    image_inventory_path = workspace / "image_inventory.csv"
    image_rows, headers = _read_csv(image_inventory_path)
    if not set(IMAGE_FIELDS).issubset(headers):
        raise ValueError("Image inventory is missing required columns.")
    if any(row.get("image_id") == image_id for row in image_rows):
        raise ValueError(f"image_id already exists: {image_id}")
    digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
    if any(row.get("sha256") == digest for row in image_rows):
        raise ValueError("Exact duplicate file already exists; do not create another copy.")
    relative_path = f"images/{physical_object_id}/{image_id}{source_path.suffix.lower()}"
    destination, reason = _contained_image_path(workspace, relative_path)
    if reason or destination is None:
        raise ValueError("Unsafe destination image path.")
    if destination.exists():
        raise FileExistsError(f"Image destination already exists: {relative_path}")
    current_size = workspace_size_bytes(workspace)
    if current_size + file_size > MAX_WORKSPACE_BYTES:
        raise ValueError(f"Workspace cap would be exceeded: {current_size + file_size} > {MAX_WORKSPACE_BYTES} bytes.")
    free = shutil.disk_usage(workspace).free
    if free < file_size + MIN_FREE_RESERVE_BYTES:
        raise OSError("Insufficient free disk space for image copy plus safety reserve.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_path, destination)
    row = {
        "image_id": image_id, "physical_object_id": physical_object_id,
        "category": obj["suggested_category"], "relative_path": relative_path,
        "image_source": "genuine_camera", "collector_ref": collector_ref,
        "captured_at": captured_at, "view_angle": view_angle.upper(),
        "lighting": lighting, "background": background, "sha256": digest,
        "file_size_bytes": str(file_size), "image_readable": "pending",
        "permission_confirmed": "yes", "privacy_review_passed": "pending",
        "exact_duplicate_checked": "yes", "near_duplicate_review_status": "PENDING",
        "review_notes_without_personal_data": "",
    }
    try:
        _write_csv_update(image_inventory_path, IMAGE_FIELDS, image_rows + [row], workspace)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    _refresh_progress(workspace)
    return {"image_id": image_id, "relative_path": relative_path, "sha256": digest,
            "file_size_bytes": file_size, "image_source": "genuine_camera",
            "human_quality_review": "PENDING", "near_duplicate_review": "PENDING"}


def add_genuine_report(workspace: Path, report_id: str, physical_object_id: str, role: str,
                       title: str, description: str, image_ids: list[str], writer_ref: str,
                       report_datetime: str, campus_location: str = "",
                       genuine_status: str = "PENDING", identity_status: str = "PENDING",
                       description_review_status: str = "PENDING") -> dict[str, Any]:
    """Append a human-authored report only after all referenced images are registered.

    Description content is never copied from the opposite role and the workspace
    checker requires independent verification before any evaluation split is allowed.
    """
    workspace = Path(workspace).resolve()
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,80}", report_id or ""):
        raise ValueError("report_id must be a unique path-safe opaque identifier.")
    if role not in {"lost", "found"}:
        raise ValueError("role must be lost or found.")
    if not title.strip() or not description.strip():
        raise ValueError("A real report needs a nonempty, independently written title and description.")
    if not SAFE_REF.fullmatch(writer_ref or ""):
        raise ValueError("writer_ref must be pseudonymous.")
    if genuine_status not in IDENTITY_STATES or identity_status not in IDENTITY_STATES or description_review_status not in IDENTITY_STATES:
        raise ValueError("Human review statuses must be PENDING, VERIFIED, REJECTED, or NEEDS_REVIEW.")
    try:
        datetime.fromisoformat(report_datetime.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError("report_datetime must be ISO-8601.") from exc

    object_rows, _ = _read_csv(workspace / "collection_inventory.csv")
    object_row = next((row for row in object_rows if row.get("physical_object_id", "").strip() == physical_object_id), None)
    if object_row is None:
        raise ValueError("Register the physical object before adding reports.")
    if _status(object_row.get("identity_verification_status")) != "VERIFIED":
        raise ValueError("Report records cannot be linked to an unverified physical identity.")
    if _status(object_row.get("permission_confirmed")) not in {"YES", "TRUE", "1", "CONFIRMED"}:
        raise ValueError("Owner permission must be confirmed.")
    image_rows, _ = _read_csv(workspace / "image_inventory.csv")
    available = {row.get("image_id"): row for row in image_rows}
    if not image_ids or len(image_ids) != len(set(image_ids)):
        raise ValueError("Provide one or more unique image IDs for this report.")
    if any(image_id not in available for image_id in image_ids):
        raise ValueError("Every report image must have been ingested into the image inventory.")
    for image_id in image_ids:
        if available[image_id].get("physical_object_id") != physical_object_id:
            raise ValueError("Report images must belong to the same registered physical object.")

    path = workspace / "records.jsonl"
    existing = load_jsonl(path)
    if any(row.get("record_type") == "report" and row.get("report_id") == report_id for row in existing):
        raise ValueError(f"report_id already exists: {report_id}")
    other_role = "found" if role == "lost" else "lost"
    other = next((row for row in existing if row.get("record_type") == "report"
                  and row.get("physical_object_id") == physical_object_id and row.get("role") == other_role), None)
    if other and other.get("description", "").strip().casefold() == description.strip().casefold():
        raise ValueError("Lost and found descriptions must be written independently, not copied.")
    already_used_image_ids = {image.get("image_id") for row in existing if row.get("record_type") == "report"
                              for image in row.get("images", []) if isinstance(image, dict)}
    if already_used_image_ids.intersection(image_ids):
        raise ValueError("Each image file may be assigned to only one report; ingest another distinct genuine view.")
    by_id = {row["image_id"]: row for row in image_rows}
    images = []
    for image_id in image_ids:
        image = by_id[image_id]
        images.append({
            "image_id": image_id, "path": image["relative_path"],
            "physical_object_id": physical_object_id, "category": object_row["suggested_category"],
            "image_source": "genuine_camera", "sha256": image["sha256"],
            "file_size_bytes": int(image["file_size_bytes"]), "view_angle": image["view_angle"],
            "capture_metadata": {"source": "genuine_camera", "captured_at": image["captured_at"],
                                 "view_angle": image["view_angle"], "lighting": image["lighting"],
                                 "background": image["background"]},
        })
    now = datetime.now(timezone.utc).isoformat()
    record = {
        "record_type": "report", "schema_version": DATASET_SCHEMA_VERSION,
        "dataset_version": "findback-real-world-v1", "report_id": report_id,
        "physical_object_id": physical_object_id, "role": role,
        "category": object_row["suggested_category"], "title": title.strip(),
        "description": description.strip(), "images": images,
        "report_datetime": report_datetime, "campus_location": campus_location.strip() or None,
        # Record creation never grants a review decision, even if a caller supplies
        # VERIFIED values. Independent review is a separate operation below.
        "genuine_status": "PENDING", "identity_verification_status": "PENDING",
        "description_review_status": "PENDING", "writer_ref": writer_ref,
        "collection_provenance": {"source": "genuine_camera; consent and report origin require human verification",
                                  "collected_at": now},
    }
    payload = (json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    _safe_write(path, path.read_bytes() + payload, workspace, replacing=True)
    _refresh_progress(workspace)
    return {"report_id": report_id, "role": role, "physical_object_id": physical_object_id,
            "genuine_status": "PENDING", "identity_verification_status": "PENDING",
            "research_approval_status": "NOT_APPROVED_FOR_EVALUATION"}


def review_report(workspace: Path, report_id: str, status: str, reviewer_ref: str,
                  genuine_status: str, identity_status: str, description_status: str,
                  evidence_method: str, reviewed_at: str | None = None) -> None:
    """Independently review a report's origin, identity, and description quality."""
    workspace = Path(workspace).resolve()
    status = status.strip().upper()
    if status not in IDENTITY_STATES or any(value not in IDENTITY_STATES
                                            for value in (genuine_status, identity_status, description_status)):
        raise ValueError("Review statuses must be PENDING, VERIFIED, REJECTED, or NEEDS_REVIEW.")
    if not SAFE_REF.fullmatch(reviewer_ref or "") or not evidence_method.strip():
        raise ValueError("Independent review requires a pseudonymous reviewer and evidence method.")
    path = workspace / "records.jsonl"
    records = load_jsonl(path)
    record = next((row for row in records if row.get("record_type") == "report" and row.get("report_id") == report_id), None)
    if record is None:
        raise ValueError(f"Unknown report_id: {report_id}")
    if reviewer_ref == record.get("writer_ref"):
        raise ValueError("Report review must be independent of its writer.")
    object_rows, _ = _read_csv(workspace / "collection_inventory.csv")
    object_row = next((row for row in object_rows
                       if row.get("physical_object_id") == record.get("physical_object_id")), None)
    if object_row and reviewer_ref == object_row.get("collector_ref"):
        raise ValueError("Report review must be independent of its object collector.")
    if status == "VERIFIED" and any(value != "VERIFIED"
                                     for value in (genuine_status, identity_status, description_status)):
        raise ValueError("A verified report review requires genuine, identity, and description statuses all VERIFIED.")
    reviewed_at = reviewed_at or datetime.now(timezone.utc).isoformat()
    try:
        datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("reviewed_at must be ISO-8601.") from exc
    record["genuine_status"] = genuine_status
    record["identity_verification_status"] = identity_status
    record["description_review_status"] = description_status
    record["report_review"] = {"status": status, "reviewer_ref": reviewer_ref,
                               "evidence_method": evidence_method.strip(), "reviewed_at": reviewed_at}
    payload = b"".join((json.dumps({key: value for key, value in row.items() if key != "_line_number"},
                                ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
                       for row in records)
    _safe_write(path, payload, workspace, replacing=True)
    _refresh_progress(workspace)


def review_image(workspace: Path, image_id: str, reviewer_ref: str, readable: bool,
                 privacy_passed: bool, near_duplicate_status: str,
                 notes: str = "") -> None:
    """Record human image-quality/privacy review without automatic similarity rejection."""
    workspace = Path(workspace).resolve()
    if not SAFE_REF.fullmatch(reviewer_ref or ""):
        raise ValueError("reviewer_ref must be pseudonymous.")
    allowed = {"REVIEWED_DISTINCT", "REVIEWED_DUPLICATE", "REVIEWED_NO_ISSUE", "NEEDS_REVIEW"}
    if near_duplicate_status not in allowed:
        raise ValueError(f"near_duplicate_status must be one of {sorted(allowed)}.")
    path = workspace / "image_inventory.csv"
    rows, headers = _read_csv(path)
    image = next((row for row in rows if row.get("image_id") == image_id), None)
    if image is None:
        raise ValueError(f"Unknown image_id: {image_id}")
    image.update({"image_readable": "yes" if readable else "no",
                  "privacy_review_passed": "yes" if privacy_passed else "no",
                  "near_duplicate_review_status": near_duplicate_status,
                  "reviewed_by_ref": reviewer_ref, "reviewed_at": datetime.now(timezone.utc).isoformat(),
                  "review_notes_without_personal_data": notes.strip()})
    if reviewer_ref == image.get("collector_ref"):
        raise ValueError("Image quality/privacy review must be independent of its collector.")
    _write_csv_update(path, IMAGE_FIELDS, rows, workspace)
    _refresh_progress(workspace)


def review_pair(workspace: Path, query_report_id: str, candidate_report_id: str,
                label: int | None, review_status: str, reviewer_ref: str,
                identity_evidence_method: str, label_type: str | None = None,
                reviewed_at: str | None = None, complete_candidate_set: bool = False,
                production_eligible: bool | None = None, notes: str = "") -> dict[str, Any]:
    """Record an independently reviewed pair and append only approved binary labels."""
    workspace = Path(workspace).resolve()
    review_status = review_status.strip().upper()
    if review_status not in REVIEW_STATES:
        raise ValueError("Unsupported pair review status.")
    if not SAFE_REF.fullmatch(reviewer_ref or "") or not identity_evidence_method.strip():
        raise ValueError("Pair review requires pseudonymous reviewer and physical identity evidence method.")
    if label is None or review_status in {"PENDING", "AMBIGUOUS", "DISPUTED", "NEEDS_REVIEW", "EXCLUDED"}:
        label = None
    elif type(label) is not int or label not in (0, 1):
        raise ValueError("Approved labels must be integer 0 or 1.")
    if label == 1:
        label_type = "positive"
    elif label == 0 and label_type not in {"hard_negative", "ordinary_negative"}:
        raise ValueError("Negative labels must be explicitly classified as hard_negative or ordinary_negative.")
    expected_status = "APPROVED_POSITIVE" if label == 1 else (
        "APPROVED_HARD_NEGATIVE" if label == 0 and label_type == "hard_negative" else
        "APPROVED_ORDINARY_NEGATIVE" if label == 0 and label_type == "ordinary_negative" else None)
    if label is not None and review_status != expected_status:
        raise ValueError("Review status must agree with the proposed binary label.")
    reviewed_at = reviewed_at or datetime.now(timezone.utc).isoformat()
    try:
        datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("reviewed_at must be ISO-8601.") from exc
    dataset_path = workspace / "records.jsonl"
    records = load_jsonl(dataset_path)
    report_by_id = {row.get("report_id"): row for row in records if row.get("record_type") == "report"}
    query, candidate = report_by_id.get(query_report_id), report_by_id.get(candidate_report_id)
    if not query or not candidate or query.get("role") != "lost" or candidate.get("role") != "found":
        raise ValueError("Pair must reference an existing lost query and found candidate report.")
    same_identity = query.get("physical_object_id") == candidate.get("physical_object_id")
    if label == 1 and not same_identity:
        raise ValueError("Positive labels require independently verified same-object identity.")
    if label == 0 and same_identity:
        raise ValueError("Negative labels require different verified physical object IDs.")
    required_statuses = ("identity_verification_status", "genuine_status")
    if any(query.get(field) != "VERIFIED" or candidate.get(field) != "VERIFIED" for field in required_statuses):
        raise ValueError("Both endpoint reports and physical identities must be independently verified before pair labeling.")
    if reviewer_ref in {query.get("writer_ref"), candidate.get("writer_ref")}:
        raise ValueError("Pair review must be independent of both report writers.")
    report_reviewers = {((row.get("report_review") or {}).get("reviewer_ref"))
                        for row in (query, candidate)}
    object_rows, _ = _read_csv(workspace / "collection_inventory.csv")
    collector_refs = {row.get("collector_ref") for row in object_rows
                      if row.get("physical_object_id") in {query.get("physical_object_id"), candidate.get("physical_object_id")}}
    identity_reviewers = {row.get("identity_verified_by_ref") for row in object_rows
                          if row.get("physical_object_id") in {query.get("physical_object_id"), candidate.get("physical_object_id")}}
    if reviewer_ref in report_reviewers or reviewer_ref in collector_refs or reviewer_ref in identity_reviewers:
        raise ValueError("Pair review must be independent of report reviewers, object collectors, and identity reviewers.")
    pair_id = f"PAIR_{query_report_id}_{candidate_report_id}"
    if any(row.get("record_type") == "pair" and row.get("pair_id") == pair_id for row in records):
        raise ValueError("Pair has already been recorded.")
    tracker_path = workspace / "pair_review.csv"
    tracker, headers = _read_csv(tracker_path)
    existing_review = next((row for row in tracker if row.get("pair_id") == pair_id), None)
    previous_review = dict(existing_review) if existing_review is not None else None
    review_row = {"pair_id": pair_id, "query_report_id": query_report_id,
                  "candidate_report_id": candidate_report_id, "review_status": review_status,
                  "identity_evidence_method": identity_evidence_method.strip(),
                  "reviewer_ref": reviewer_ref, "reviewed_at": reviewed_at,
                  "non_personal_notes": notes.strip()}
    if existing_review is None:
        tracker.append(review_row)
    else:
        existing_review.update(review_row)
    _write_csv_update(tracker_path, PAIR_REVIEW_FIELDS, tracker, workspace)
    if label is None:
        _refresh_progress(workspace)
        return {"pair_id": pair_id, "review_status": review_status, "label_written": False,
                "research_approval_status": "NOT_APPROVED_FOR_EVALUATION"}
    pair = {
        "record_type": "pair", "schema_version": DATASET_SCHEMA_VERSION,
        "dataset_version": "findback-real-world-v1", "pair_id": pair_id,
        "query_report_id": query_report_id, "candidate_report_id": candidate_report_id,
        "label": label, "label_type": label_type,
        "label_provenance": {"method": identity_evidence_method.strip(), "reviewer_ref": reviewer_ref,
                             "reviewed_at": reviewed_at},
        "complete_candidate_set": bool(complete_candidate_set),
    }
    if production_eligible is not None:
        pair["production_eligible"] = bool(production_eligible)
    payload = (json.dumps(pair, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    try:
        _safe_write(dataset_path, dataset_path.read_bytes() + payload, workspace, replacing=True)
    except BaseException:
        if existing_review is None:
            tracker.pop()
        else:
            tracker[tracker.index(existing_review)] = previous_review or existing_review
        _write_csv_update(tracker_path, PAIR_REVIEW_FIELDS, tracker, workspace)
        raise
    _refresh_progress(workspace)
    return {"pair_id": pair_id, "review_status": review_status, "label_written": True,
            "research_approval_status": "NOT_APPROVED_FOR_EVALUATION"}


def _status(value: Any) -> str:
    return str(value or "").strip().upper()


def _csv_private_data(rows: list[dict[str, str]]) -> list[str]:
    email = re.compile(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b")
    found = []
    for index, row in enumerate(rows, start=2):
        for key, value in row.items():
            if key and any(term in key.casefold() for term in ("name", "email", "phone", "studentid", "address", "contact")):
                found.append(f"line {index}: personal-data column {key}")
            if value and email.search(value):
                found.append(f"line {index}: email-like value in {key}")
    return found


def check_workspace(workspace: Path) -> dict[str, Any]:
    """Read-only progress/readiness checker; never approves research evaluation."""
    workspace = Path(workspace).resolve()
    required_files = ["records.jsonl", "manifest.json", "collection_inventory.csv",
                      "annotation_progress.csv", "image_inventory.csv", "pair_review.csv"]
    missing_files = [name for name in required_files if not (workspace / name).is_file()]
    if missing_files:
        return {"collection_state": "IN_PROGRESS", "errors": [f"Missing workspace files: {missing_files}"],
                "research_approval_status": "NOT_APPROVED_FOR_EVALUATION"}

    manifest = json.loads((workspace / "manifest.json").read_text(encoding="utf-8"))
    records = load_jsonl(workspace / "records.jsonl")
    inventory, inventory_headers = _read_csv(workspace / "collection_inventory.csv")
    image_rows, image_headers = _read_csv(workspace / "image_inventory.csv")
    progress, progress_headers = _read_csv(workspace / "annotation_progress.csv")
    pair_reviews, pair_review_headers = _read_csv(workspace / "pair_review.csv")
    target = int(manifest.get("target_physical_objects", TARGET_OBJECTS))
    registered_rows = [row for row in inventory if row.get("physical_object_id", "").strip()]
    registered_ids = [row["physical_object_id"].strip() for row in registered_rows]
    unique_registered_ids = set(registered_ids)
    reports = [row for row in records if row.get("record_type") == "report"]
    pairs = [row for row in records if row.get("record_type") == "pair"]
    report_ids = {row.get("report_id") for row in reports}
    object_reports: dict[str, list[dict[str, Any]]] = {}
    for report in reports:
        object_reports.setdefault(str(report.get("physical_object_id") or ""), []).append(report)
    image_refs = [(report, image) for report in reports for image in report.get("images", [])
                  if isinstance(image, dict)]
    image_inventory_by_id = {row.get("image_id"): row for row in image_rows}
    image_count_by_id: dict[str, int] = {}
    views_by_id: dict[str, set[str]] = {}
    errors: list[str] = []
    pending: list[str] = []

    if not set(INVENTORY_FIELDS).issubset(inventory_headers):
        errors.append("Collection inventory columns are incomplete.")
    if not set(IMAGE_FIELDS).issubset(image_headers):
        errors.append("Image inventory columns are incomplete.")
    if not set(PROGRESS_FIELDS).issubset(progress_headers):
        errors.append("Annotation progress columns are incomplete.")
    if not set(PAIR_REVIEW_FIELDS).issubset(pair_review_headers):
        errors.append("Pair review columns are incomplete.")
    if len(inventory) != target or len({row.get("collection_slot_id") for row in inventory}) != len(inventory):
        errors.append("Collection inventory slot count/IDs do not match the target.")
    if len(registered_ids) != len(unique_registered_ids):
        errors.append("Duplicate physical_object_id assignment in collection inventory.")
    prefix_to_category = {prefix: category for category, prefix in CATEGORY_PREFIX.items()}
    for row in registered_rows:
        identity = row.get("physical_object_id", "").strip()
        prefix = identity.split("_", 1)[0]
        if not SAFE_ID.fullmatch(identity) or prefix_to_category.get(prefix) != row.get("suggested_category"):
            errors.append(f"Invalid ID/category assignment in slot {row.get('collection_slot_id')}.")
        if _status(row.get("identity_verification_status")) not in IDENTITY_STATES:
            errors.append(f"Invalid identity verification status for {identity}.")
        if _status(row.get("identity_verification_status")) == "VERIFIED" and (
                not row.get("identity_verified_by_ref") or row.get("identity_verified_by_ref") == row.get("collector_ref")):
            errors.append(f"Identity verification for {identity} is not independent of collection.")
        if _status(row.get("identity_verification_status")) != "VERIFIED":
            pending.append(f"Identity label pending independent verification: {identity}")
        if _status(row.get("permission_confirmed")) not in {"YES", "TRUE", "1", "CONFIRMED"}:
            pending.append(f"Owner permission pending: {identity}")

    schema_validation = validate_dataset(records, image_root=workspace) if records else {
        "valid": False, "ready_for_evaluation": False,
        "errors": [{"code": "empty_dataset", "message": "No reports or labels collected."}],
        "warnings": [], "counts": {"reports": 0, "pairs": 0, "objects": 0, "images": 0},
    }
    image_validation = inspect_dataset_images(records, workspace)
    if records and not schema_validation["valid"]:
        errors.extend(f"Schema {issue.get('code')}: {issue.get('message')}" for issue in schema_validation["errors"])
    if image_validation["errors"]:
        errors.extend(f"Image {issue.get('code')}: {issue.get('message')}" for issue in image_validation["errors"])

    used_image_ids: set[str] = set()
    hashes_seen: set[str] = set()
    actual_image_bytes = 0
    invalid_image_refs = []
    for report, image in image_refs:
        image_id = image.get("image_id")
        if not image_id or image_id in used_image_ids:
            invalid_image_refs.append(str(image_id or "<missing image_id>"))
        used_image_ids.add(image_id)
        identity = str(report.get("physical_object_id") or "")
        row = image_inventory_by_id.get(image_id)
        if not row:
            invalid_image_refs.append(str(image_id))
            continue
        if row.get("physical_object_id") != identity or row.get("relative_path") != image.get("path"):
            invalid_image_refs.append(str(image_id))
        if image.get("image_source") != "genuine_camera" or row.get("image_source") != "genuine_camera":
            errors.append(f"Image {image_id} lacks genuine-camera provenance.")
        if image.get("physical_object_id") != identity:
            errors.append(f"Image {image_id} physical identity differs from its report.")
        if image.get("category") != report.get("category"):
            errors.append(f"Image {image_id} category differs from its report.")
        capture = image.get("capture_metadata")
        if not isinstance(capture, dict) or capture.get("source") != "genuine_camera":
            errors.append(f"Image {image_id} lacks genuine camera capture metadata.")
        if not SHA256_RE.fullmatch(str(image.get("sha256") or "")):
            errors.append(f"Image {image_id} has no valid SHA-256 checksum.")
        path, reason = _contained_image_path(workspace, image.get("path"))
        if reason or path is None or not path.is_file():
            invalid_image_refs.append(str(image_id))
        else:
            actual_image_bytes += path.stat().st_size
            if path.stat().st_size > MAX_IMAGE_BYTES:
                errors.append(f"Image {image_id} exceeds the per-image size limit.")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != image.get("sha256") or digest != row.get("sha256"):
                errors.append(f"Image {image_id} checksum does not match file bytes.")
        image_count_by_id[identity] = image_count_by_id.get(identity, 0) + 1
        views_by_id.setdefault(identity, set()).add(str(image.get("view_angle") or "").strip().upper())
        if _status(row.get("privacy_review_passed")) != "YES":
            pending.append(f"Privacy review pending for image {image_id}")
        if _status(row.get("image_readable")) != "YES":
            pending.append(f"Image quality/decode review pending for image {image_id}")
        if _status(row.get("near_duplicate_review_status")) not in {"REVIEWED_DISTINCT", "REVIEWED_NO_ISSUE"}:
            pending.append(f"Near-duplicate human review pending for image {image_id}")
    if invalid_image_refs:
        errors.append(f"Invalid or unregistered image references: {sorted(set(invalid_image_refs))}")
    if used_image_ids != set(image_inventory_by_id):
        pending.append("Image inventory contains photos not yet assigned to a report, or report images are missing from inventory.")
    if len(set(row.get("sha256") for row in image_rows if row.get("sha256"))) != len([row for row in image_rows if row.get("sha256")]):
        pending.append("Exact duplicate image checksums require human review.")

    missing_views = {}
    photos_by_slot_or_identity = {}
    for slot in inventory:
        identity = str(slot.get("physical_object_id") or "").strip()
        key = identity or str(slot.get("collection_slot_id"))
        photos_by_slot_or_identity[key] = image_count_by_id.get(identity, 0) if identity else 0
        missing_views[key] = sorted(REQUIRED_VIEWS - views_by_id.get(identity, set())) if identity else sorted(REQUIRED_VIEWS)
    for identity in sorted(unique_registered_ids):
        count = image_count_by_id.get(identity, 0)
        if count < 4 or count > 6:
            pending.append(f"{identity} has {count} report-linked photos; target is 4–6.")
        if missing_views[identity]:
            pending.append(f"{identity} is missing views: {', '.join(missing_views[identity])}.")

    role_descriptions: dict[str, dict[str, list[str]]] = {}
    for report in reports:
        identity, role = str(report.get("physical_object_id") or ""), str(report.get("role") or "")
        role_descriptions.setdefault(identity, {}).setdefault(role, []).append(str(report.get("description") or "").strip())
        if report.get("genuine_status") != "VERIFIED":
            pending.append(f"Report {report.get('report_id')} is not human-verified as genuine.")
        if report.get("identity_verification_status") != "VERIFIED":
            pending.append(f"Report {report.get('report_id')} identity label is not verified.")
        if report.get("description_review_status") != "VERIFIED":
            pending.append(f"Report {report.get('report_id')} independent description review is pending.")
        provenance = report.get("collection_provenance")
        if not isinstance(provenance, dict) or provenance.get("source") != "genuine_camera" or not provenance.get("collected_at"):
            pending.append(f"Report {report.get('report_id')} provenance is incomplete or not genuine-camera sourced.")
    missing_reports_by_slot = []
    missing_descriptions_by_slot = []
    missing_provenance_by_slot = []
    for slot in inventory:
        identity = str(slot.get("physical_object_id") or "").strip()
        slot_reports = object_reports.get(identity, []) if identity else []
        absent_report_roles = [role for role in ("lost", "found")
                               if not any(report.get("role") == role for report in slot_reports)]
        absent_description_roles = [role for role in ("lost", "found") if not any(
            report.get("role") == role and str(report.get("title") or "").strip()
            and str(report.get("description") or "").strip() for report in slot_reports)]
        absent_provenance_roles = [role for role in ("lost", "found") if not any(
            report.get("role") == role and isinstance(report.get("collection_provenance"), dict)
            and report["collection_provenance"].get("source") and report["collection_provenance"].get("collected_at")
            for report in slot_reports)]
        if absent_report_roles:
            missing_reports_by_slot.append({"collection_slot_id": slot.get("collection_slot_id"),
                                            "physical_object_id": identity or None, "roles": absent_report_roles})
        if absent_description_roles:
            missing_descriptions_by_slot.append({"collection_slot_id": slot.get("collection_slot_id"),
                                                 "physical_object_id": identity or None,
                                                 "roles": absent_description_roles})
        if absent_provenance_roles:
            missing_provenance_by_slot.append({"collection_slot_id": slot.get("collection_slot_id"),
                                               "physical_object_id": identity or None,
                                               "roles": absent_provenance_roles})
    for identity, roles in role_descriptions.items():
        if len(roles.get("lost", [])) != 1 or len(roles.get("found", [])) != 1:
            pending.append(f"{identity} needs exactly one lost and one found report.")
        else:
            pair_reports = object_reports[identity]
            if roles["lost"][0].casefold() == roles["found"][0].casefold():
                errors.append(f"Lost and found descriptions are copied/identical for {identity}.")
            if pair_reports[0].get("writer_ref") == pair_reports[1].get("writer_ref"):
                pending.append(f"Lost and found reports for {identity} lack separate writer references.")

    pair_review_by_id = {row.get("pair_id"): row for row in pair_reviews}
    pair_ids = {pair.get("pair_id") for pair in pairs}
    for pair in pairs:
        review = pair_review_by_id.get(pair.get("pair_id"))
        if not review:
            pending.append(f"Pair {pair.get('pair_id')} has no human review tracker entry.")
            continue
        status = _status(review.get("review_status"))
        expected = "APPROVED_POSITIVE" if pair.get("label") == 1 else (
            "APPROVED_HARD_NEGATIVE" if pair.get("label_type") == "hard_negative" else "APPROVED_ORDINARY_NEGATIVE")
        if status != expected:
            pending.append(f"Pair {pair.get('pair_id')} review status is {status or 'missing'}, expected {expected}.")
        if not review.get("reviewer_ref") or not review.get("identity_evidence_method") or not review.get("reviewed_at"):
            pending.append(f"Pair {pair.get('pair_id')} lacks independent review provenance.")
    for review in pair_reviews:
        status = _status(review.get("review_status"))
        if status not in REVIEW_STATES:
            errors.append(f"Invalid pair review status for {review.get('pair_id')}.")
        if status in {"PENDING", "AMBIGUOUS", "DISPUTED", "NEEDS_REVIEW"}:
            pending.append(f"Pair {review.get('pair_id')} is unresolved ({status}).")
        if status.startswith("APPROVED_") and review.get("pair_id") not in pair_ids:
            errors.append(f"Approved pair review {review.get('pair_id')} has no dataset label record.")

    label_counts = {"positive": sum(pair.get("label") == 1 for pair in pairs),
                    "negative": sum(pair.get("label") == 0 for pair in pairs)}
    expected_edges = sum(row.get("role") == "lost" for row in reports) * sum(row.get("role") == "found" for row in reports)
    labeled_edges = {(pair.get("query_report_id"), pair.get("candidate_report_id")) for pair in pairs}
    if reports and len(labeled_edges) < expected_edges:
        pending.append(f"Pair labels cover {len(labeled_edges)} of {expected_edges} current lost/found edges.")
    private_inventory = _csv_private_data(inventory + image_rows + progress + pair_reviews)
    if private_inventory:
        errors.extend(f"Privacy violation: {entry}" for entry in private_inventory)
    storage_bytes = workspace_size_bytes(workspace)
    storage_ok = storage_bytes <= MAX_WORKSPACE_BYTES
    if not storage_ok:
        errors.append(f"Workspace uses {storage_bytes} bytes, above the {MAX_WORKSPACE_BYTES}-byte cap.")

    empty = not registered_ids and not reports and not image_rows and not pairs
    complete = (not empty and len(unique_registered_ids) == target and len(reports) == target * 2
                and len(image_rows) >= target * 4 and len(image_rows) <= target * 6
                and not pending and not errors and schema_validation.get("valid"))
    if empty and not errors:
        collection_state = "EMPTY"
    elif complete:
        collection_state = "COMPLETE_REVIEW_READY"
    elif any("split" in report for report in reports) and (pending or errors):
        collection_state = "NOT_APPROVED_FOR_EVALUATION"
    else:
        collection_state = "IN_PROGRESS"

    return {
        "collection_state": collection_state,
        "evaluation_approval_status": "NOT_APPROVED_FOR_EVALUATION",
        "research_approval_status": "NOT_GRANTED_BY_THIS_TOOL",
        "evaluation_ready": False,
        "target_physical_objects": target,
        "registered_physical_objects": len(unique_registered_ids),
        "verified_identities": sum(_status(row.get("identity_verification_status")) == "VERIFIED" for row in registered_rows),
        "genuine_photographs": sum(row.get("image_source") == "genuine_camera" for row in image_rows),
        "fabricated_identity_labels": 0,
        "photographs_per_identity": image_count_by_id,
        "photographs_by_object_or_slot": photos_by_slot_or_identity,
        "missing_views": missing_views,
        "report_counts": {"lost": sum(row.get("role") == "lost" for row in reports),
                          "found": sum(row.get("role") == "found" for row in reports)},
        "reports_missing_descriptions": [row.get("report_id") for row in reports if not str(row.get("description") or "").strip()],
        "missing_descriptions_by_slot": missing_descriptions_by_slot,
        "missing_reports_by_slot": missing_reports_by_slot,
        "reports_missing_provenance": [row.get("report_id") for row in reports
                                        if not isinstance(row.get("collection_provenance"), dict)
                                        or not row["collection_provenance"].get("collected_at")],
        "missing_provenance_by_slot": missing_provenance_by_slot,
        "pending_identity_reviews": [row.get("physical_object_id") for row in registered_rows
                                     if _status(row.get("identity_verification_status")) != "VERIFIED"],
        "identity_review_slots_pending": [row.get("collection_slot_id") for row in inventory
                                           if _status(row.get("identity_verification_status")) != "VERIFIED"],
        "positive_pairs": label_counts["positive"], "negative_pairs": label_counts["negative"],
        "invalid_image_references": sorted(set(invalid_image_refs)),
        "schema_validation": schema_validation,
        "image_validation": image_validation,
        "errors": errors, "pending_requirements": sorted(set(pending)),
        "storage": {"workspace_size_bytes": storage_bytes, "maximum_bytes": MAX_WORKSPACE_BYTES,
                    "actual_image_bytes": actual_image_bytes, "within_limit": storage_ok},
    }


def prepare_grouped_split(workspace: Path, output_dataset: Path, seed: int = SPLIT_SEED_DEFAULT) -> dict[str, Any]:
    """Create a derived object-grouped split only after all human review gates pass.

    Research approval remains separate and is never granted by this function.
    """
    workspace, output_dataset = Path(workspace).resolve(), Path(output_dataset).resolve()
    readiness = check_workspace(workspace)
    if readiness["collection_state"] != "COMPLETE_REVIEW_READY":
        raise ValueError("Grouped splits require COMPLETE_REVIEW_READY collection records and human reviews.")
    if output_dataset.exists() or output_dataset.with_suffix(output_dataset.suffix + ".manifest.json").exists():
        raise FileExistsError("Split dataset or manifest already exists; choose a new output path.")
    records = load_jsonl(workspace / "records.jsonl")
    split_records, split_manifest = split_dataset(records, seed, image_root=workspace)
    split_bytes = b"".join((json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
                          for row in split_records)
    output_dataset.parent.mkdir(parents=True, exist_ok=True)
    if workspace_size_bytes(workspace) + len(split_bytes) > MAX_WORKSPACE_BYTES:
        raise ValueError("Grouped split output would exceed the workspace storage cap.")
    if shutil.disk_usage(output_dataset.parent).free < len(split_bytes) + MIN_FREE_RESERVE_BYTES:
        raise OSError("Insufficient disk space for derived split output.")
    manifest = {**split_manifest, "research_approval_status": "NOT_GRANTED_BY_THIS_TOOL",
                "evaluation_ready": bool(split_manifest.get("evaluation_ready")),
                "note": "Grouped schema split only; separate human/research approval is required before research evaluation."}
    output_manifest = output_dataset.with_suffix(output_dataset.suffix + ".manifest.json")
    manifest_bytes = _json_bytes(manifest)
    if workspace_size_bytes(workspace) + len(split_bytes) + len(manifest_bytes) > MAX_WORKSPACE_BYTES:
        raise ValueError("Grouped split dataset and manifest would exceed the workspace storage cap.")
    output_dataset.write_bytes(split_bytes)
    try:
        output_manifest.write_bytes(manifest_bytes)
    except BaseException:
        output_dataset.unlink(missing_ok=True)
        raise
    return {"dataset": str(output_dataset), "manifest": str(output_manifest),
            "object_counts": split_manifest["object_counts"],
            "excluded_cross_split_pairs": split_manifest["excluded_cross_split_pair_count"],
            "research_approval_status": "NOT_GRANTED_BY_THIS_TOOL"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    init = subparsers.add_parser("init", help="Create empty collection workspace")
    init.add_argument("--workspace", type=Path, default=PROJECT_ROOT / "data/ground_truth/real_world_v1")
    init.add_argument("--target-objects", type=int, default=TARGET_OBJECTS)
    check = subparsers.add_parser("check", help="Read-only progress/readiness check")
    check.add_argument("--workspace", type=Path, default=PROJECT_ROOT / "data/ground_truth/real_world_v1")
    split = subparsers.add_parser("split", help="Prepare grouped split after human review")
    split.add_argument("--workspace", type=Path, default=PROJECT_ROOT / "data/ground_truth/real_world_v1")
    split.add_argument("--output", type=Path, required=True)
    split.add_argument("--seed", type=int, default=SPLIT_SEED_DEFAULT)
    args = parser.parse_args()
    try:
        result = initialize_workspace(args.workspace, args.target_objects) if args.command == "init" else (
            check_workspace(args.workspace) if args.command == "check" else
            prepare_grouped_split(args.workspace, args.output, args.seed))
    except (OSError, ValueError, FileExistsError, csv.Error) as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, indent=2))
        return 1
    print(json.dumps({"ok": True, **result}, indent=2, ensure_ascii=False))
    if args.command == "check" and result.get("collection_state") not in {"EMPTY", "COMPLETE_REVIEW_READY"}:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
