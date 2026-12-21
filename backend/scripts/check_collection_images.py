"""Check referenced collection images locally without altering source files."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from PIL import Image

from app.ai.ground_truth_dataset import _contained_image_path, load_jsonl


SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
SUPPORTED_FORMATS = {"JPEG", "PNG", "WEBP", "BMP", "TIFF"}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_dataset_images(records: list[dict[str, Any]], image_root: Path,
                           min_width: int = 1, min_height: int = 1) -> dict[str, Any]:
    """Check path safety, existence, decodability, format, dimensions and exact hashes.

    Exact duplicate bytes are flagged for review. No perceptual/semantic quality
    assessment is attempted, and distinct hashes are never treated as evidence that
    two photos are visually different.
    """
    if min_width < 1 or min_height < 1:
        raise ValueError("Minimum image dimensions must be positive")
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    image_ids: dict[str, str] = {}
    paths_seen: dict[str, str] = {}
    hashes: dict[str, list[dict[str, str]]] = defaultdict(list)
    inspected = []

    for report in records:
        if report.get("record_type") != "report":
            continue
        report_id = report.get("report_id")
        images = report.get("images")
        if not isinstance(images, list):
            errors.append({"code": "invalid_images", "report_id": report_id,
                           "message": "images must be a list"})
            continue
        for index, entry in enumerate(images):
            if not isinstance(entry, dict):
                errors.append({"code": "invalid_image_entry", "report_id": report_id,
                               "index": index, "message": "image entry must be an object"})
                continue
            image_id = entry.get("image_id")
            if not isinstance(image_id, str) or not image_id.strip():
                errors.append({"code": "missing_image_id", "report_id": report_id,
                               "index": index, "message": "image_id must be a nonempty string"})
                image_id = f"<missing:{report_id}:{index}>"
            elif image_id in image_ids:
                errors.append({"code": "duplicate_image_id", "report_id": report_id,
                               "image_id": image_id, "message": "image_id is not globally unique"})
            else:
                image_ids[image_id] = str(report_id)

            relative_path = entry.get("path")
            resolved, path_error = _contained_image_path(image_root, relative_path)
            if path_error:
                errors.append({"code": "invalid_image_path", "report_id": report_id,
                               "image_id": image_id, "message": path_error})
                continue
            assert resolved is not None
            canonical = str(resolved).casefold()
            if canonical in paths_seen:
                errors.append({"code": "duplicate_image_path", "report_id": report_id,
                               "image_id": image_id, "message": "image path is referenced more than once"})
            else:
                paths_seen[canonical] = str(image_id)
            if resolved.suffix.casefold() not in SUPPORTED_EXTENSIONS:
                errors.append({"code": "unsupported_extension", "report_id": report_id,
                               "image_id": image_id, "message": "unsupported image file extension"})
                continue
            if not resolved.is_file():
                errors.append({"code": "missing_image_file", "report_id": report_id,
                               "image_id": image_id, "message": "referenced image file does not exist"})
                continue
            try:
                with Image.open(resolved) as image:
                    image_format = image.format
                    image.verify()
                with Image.open(resolved) as image:
                    width, height = image.size
                if image_format not in SUPPORTED_FORMATS:
                    errors.append({"code": "unsupported_image_format", "report_id": report_id,
                                   "image_id": image_id, "format": image_format,
                                   "message": "decoded image format is not supported by this checker"})
                    continue
                if width < min_width or height < min_height:
                    errors.append({"code": "image_dimensions_too_small", "report_id": report_id,
                                   "image_id": image_id, "width": width, "height": height,
                                   "message": f"dimensions must be at least {min_width}x{min_height}"})
                    continue
                digest = _sha256_file(resolved)
                hashes[digest].append({"image_id": str(image_id), "report_id": str(report_id)})
                inspected.append({"image_id": str(image_id), "report_id": str(report_id),
                                  "format": image_format, "width": width, "height": height})
            except Exception as exc:
                errors.append({"code": "corrupt_or_unreadable_image", "report_id": report_id,
                               "image_id": image_id,
                               "message": f"{type(exc).__name__}: image could not be decoded"})

    for digest, references in hashes.items():
        if len(references) > 1:
            warnings.append({"code": "duplicate_image_content_sha256",
                             "sha256": digest, "references": references,
                             "message": "Exact byte-identical images need human review; this checker does not assess visual similarity."})
    count = sum(len(row.get("images", [])) for row in records
                if row.get("record_type") == "report" and isinstance(row.get("images"), list))
    status = "invalid" if errors else "no_image_references" if count == 0 else "review_required" if warnings else "checked"
    return {
        "status": status,
        "image_references": count,
        "images_decoded": len(inspected),
        "inspected_images": inspected,
        "errors": errors,
        "warnings": warnings,
        "supported_extensions": sorted(SUPPORTED_EXTENSIONS),
        "semantic_quality_assessed": False,
        "visual_near_duplicates_assessed": False,
        "source_files_modified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True,
                        help="Combined findback-ground-truth-v1 JSONL file")
    parser.add_argument("--image-root", type=Path, required=True,
                        help="Controlled root containing the dataset-relative image paths")
    parser.add_argument("--min-width", type=int, default=1)
    parser.add_argument("--min-height", type=int, default=1)
    args = parser.parse_args()
    try:
        records = load_jsonl(args.dataset)
        result = inspect_dataset_images(records, args.image_root, args.min_width, args.min_height)
    except (OSError, ValueError) as exc:
        result = {"status": "invalid_input", "errors": [{"code": "input_error",
                  "message": f"{type(exc).__name__}: {exc}"}],
                  "source_files_modified": False}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if result.get("errors") else 0


if __name__ == "__main__":
    raise SystemExit(main())
