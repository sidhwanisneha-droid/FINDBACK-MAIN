"""Generate a compact, deterministic procedural FindBack image/retrieval fixture.

All images, report text, and pair labels produced here are synthetic. This utility
does not access the network, load pretrained models, or alter production settings.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from app.ai.ground_truth_dataset import DATASET_SCHEMA_VERSION, split_dataset, validate_dataset
from scripts.check_collection_images import inspect_dataset_images


DATASET_VERSION_PREFIX = "findback-synthetic-v1"
BASE_SEED = 2026
OBJECTS_PER_CATEGORY = 2
IMAGES_PER_OBJECT = 5
IMAGE_SIZE = (224, 224)
JPEG_QUALITY = 78
PREFERRED_TARGET_BYTES = 100 * 1024 * 1024
STOP_BEFORE_BYTES = 90 * 1024 * 1024
HARD_MAX_BYTES = 1_073_741_824
MAX_IMAGE_BYTES = 512 * 1024
FREE_SPACE_RESERVE_BYTES = 16 * 1024 * 1024
ESTIMATED_METADATA_BYTES = 8 * 1024 * 1024
SYNTHETIC_TIMESTAMP = "2000-01-01T00:00:00Z"
VARIATION_TYPES = (
    "neutral_background_centered",
    "warm_light_rotated_view",
    "cool_light_perspective_warp",
    "textured_background_scale_shift",
    "soft_blur_low_noise_scene",
)
CATEGORIES = (
    ("BAG", "Backpack"),
    ("BOTTLE", "Bottle"),
    ("WALLET", "Wallet"),
    ("LAPTOP", "Laptop"),
    ("BOOK", "Book"),
    ("HANDBAG", "Handbag"),
    ("SUITCASE", "Suitcase"),
    ("UMBRELLA", "Umbrella"),
    ("HEADPHONES", "Headphones"),
    ("LUNCHBOX", "Lunchbox"),
)
PALETTE = (
    ("#2457A7", "#E4B43B"), ("#BA3D4A", "#F1D9A7"), ("#276B54", "#D7A242"),
    ("#7652A3", "#E5B4C8"), ("#D36B2D", "#254B73"), ("#33414D", "#58A6A6"),
    ("#E4D7C5", "#426A8C"), ("#735A46", "#D4AA61"), ("#4C6C9B", "#D56C5A"),
    ("#8E354F", "#C6D978"), ("#3A786F", "#E2A8C4"), ("#C28B25", "#493F72"),
    ("#596B36", "#D9C7A1"), ("#6F7682", "#E17F62"), ("#A84F2E", "#80B8CB"),
    ("#343F73", "#CF8E39"), ("#B15C87", "#5F8055"), ("#527A9A", "#D8C749"),
    ("#725B9C", "#77B6A1"), ("#995B3E", "#8BB7D4"),
)
PATTERNS = ("diagonal stripes", "small dots", "check pattern", "solid panels")


class DiskBudgetError(RuntimeError):
    """Raised before a write that would exceed the safe output budget."""


class InsufficientDiskSpaceError(RuntimeError):
    """Raised when the preflight free-space check fails."""


def _stable_seed(base_seed: int, *parts: str) -> int:
    payload = "|".join((str(base_seed), *parts)).encode("utf-8")
    return int.from_bytes(hashlib.sha256(payload).digest()[:4], "big")


def _object_specs(seed: int) -> list[dict[str, Any]]:
    objects = []
    for category_index, (code, category) in enumerate(CATEGORIES):
        for ordinal in (1, 2):
            physical_id = f"{code}_{ordinal:03d}"
            rng = random.Random(_stable_seed(seed, "identity", physical_id))
            body_hex, accent_hex = PALETTE[(category_index * 2 + ordinal - 1) % len(PALETTE)]
            pattern = PATTERNS[(category_index + ordinal + rng.randrange(len(PATTERNS))) % len(PATTERNS)]
            detail = ("a narrow contrast band", "a small geometric badge", "two stitched seams",
                      "a contrasting clasp", "a paired button motif")[rng.randrange(5)]
            objects.append({
                "physical_object_id": physical_id,
                "category_code": code,
                "category": category,
                "body_color": body_hex,
                "accent_color": accent_hex,
                "pattern": pattern,
                "detail": detail,
                "design_variant": ordinal,
            })
    return objects


def _draw_pattern(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int],
                  pattern: str, accent: str) -> None:
    left, top, right, bottom = box
    if pattern == "diagonal stripes":
        for offset in range(-80, 160, 22):
            draw.line((left + offset, top, left + offset + 70, bottom), fill=accent, width=4)
    elif pattern == "small dots":
        for y in range(top + 11, bottom - 3, 19):
            for x in range(left + 10 + ((y // 19) % 2) * 8, right - 4, 20):
                draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=accent)
    elif pattern == "check pattern":
        for x in range(left + 9, right, 22):
            draw.line((x, top + 5, x, bottom - 4), fill=accent, width=2)
        for y in range(top + 9, bottom, 20):
            draw.line((left + 5, y, right - 5, y), fill=accent, width=2)


def _draw_object(layer: Image.Image, spec: dict[str, Any], rng: random.Random) -> None:
    draw = ImageDraw.Draw(layer)
    body, accent = spec["body_color"], spec["accent_color"]
    outline = "#26272B"
    code = spec["category_code"]

    if code == "BAG":
        draw.rounded_rectangle((63, 58, 161, 178), radius=23, fill=body, outline=outline, width=4)
        draw.arc((89, 35, 135, 82), 180, 360, fill=accent, width=8)
        draw.rounded_rectangle((77, 119, 147, 159), radius=10, fill=accent, outline=outline, width=2)
        _draw_pattern(draw, (70, 71, 153, 115), spec["pattern"], accent)
        draw.line((72, 87, 84, 166), fill=outline, width=4)
        draw.line((151, 87, 139, 166), fill=outline, width=4)
        draw.line((84, 97, 140, 97), fill=outline, width=2)
    elif code == "BOTTLE":
        draw.rounded_rectangle((101, 39, 126, 56), radius=4, fill=accent, outline=outline, width=3)
        draw.rectangle((96, 54, 132, 67), fill=body, outline=outline, width=3)
        draw.rounded_rectangle((78, 63, 150, 181), radius=24, fill=body, outline=outline, width=4)
        draw.rounded_rectangle((82, 104, 146, 131), radius=7, fill=accent, outline=outline, width=2)
        _draw_pattern(draw, (84, 72, 144, 99), spec["pattern"], accent)
        draw.line((92, 74, 92, 96), fill="#FFFFFF", width=4)
    elif code == "WALLET":
        draw.rounded_rectangle((55, 75, 169, 154), radius=13, fill=body, outline=outline, width=4)
        draw.line((112, 79, 112, 151), fill=accent, width=4)
        draw.rounded_rectangle((124, 99, 166, 131), radius=7, fill=accent, outline=outline, width=2)
        _draw_pattern(draw, (61, 81, 106, 146), spec["pattern"], accent)
        draw.line((67, 137, 103, 137), fill=outline, width=3)
    elif code == "LAPTOP":
        draw.rounded_rectangle((52, 48, 171, 145), radius=8, fill="#303945", outline=outline, width=4)
        draw.rectangle((60, 56, 163, 135), fill=body)
        draw.ellipse((104, 86, 120, 102), fill=accent)
        _draw_pattern(draw, (65, 62, 157, 129), spec["pattern"], accent)
        draw.polygon(((39, 148), (183, 148), (167, 174), (56, 174)), fill="#B7BEC5", outline=outline)
        for x in range(65, 159, 13):
            draw.line((x, 153, x - 2, 162), fill="#5D6670", width=2)
        draw.line((95, 169, 128, 169), fill=outline, width=2)
    elif code == "BOOK":
        draw.polygon(((62, 48), (155, 56), (159, 177), (67, 168)), fill=body, outline=outline)
        draw.polygon(((155, 56), (171, 47), (174, 167), (159, 177)), fill=accent, outline=outline)
        draw.line((73, 61, 145, 68), fill=accent, width=4)
        _draw_pattern(draw, (74, 78, 145, 141), spec["pattern"], accent)
        draw.line((78, 151, 143, 156), fill=outline, width=2)
        draw.line((157, 61, 160, 169), fill="#F3EAD8", width=3)
    elif code == "HANDBAG":
        draw.arc((79, 41, 145, 111), 180, 360, fill=accent, width=9)
        draw.polygon(((60, 89), (165, 89), (177, 167), (49, 167)), fill=body, outline=outline)
        draw.line((72, 99, 155, 99), fill=accent, width=4)
        draw.rounded_rectangle((103, 119, 121, 138), radius=5, fill=accent, outline=outline, width=2)
        _draw_pattern(draw, (65, 105, 158, 157), spec["pattern"], accent)
    elif code == "SUITCASE":
        draw.rounded_rectangle((61, 59, 163, 170), radius=14, fill=body, outline=outline, width=4)
        draw.rounded_rectangle((94, 39, 131, 63), radius=6, fill=accent, outline=outline, width=3)
        draw.line((80, 67, 80, 163), fill=accent, width=3)
        draw.line((144, 67, 144, 163), fill=accent, width=3)
        _draw_pattern(draw, (87, 75, 137, 150), spec["pattern"], accent)
        draw.ellipse((70, 165, 88, 183), fill=outline)
        draw.ellipse((137, 165, 155, 183), fill=outline)
    elif code == "UMBRELLA":
        draw.pieslice((48, 48, 178, 152), 180, 360, fill=body, outline=outline, width=4)
        for x in (77, 111, 145):
            draw.line((112, 99, x, 146), fill=accent, width=3)
        draw.line((112, 99, 112, 171), fill=outline, width=4)
        draw.arc((100, 158, 128, 189), 0, 180, fill=accent, width=5)
        _draw_pattern(draw, (62, 69, 164, 95), spec["pattern"], accent)
    elif code == "HEADPHONES":
        draw.arc((54, 43, 170, 160), 180, 360, fill=accent, width=15)
        draw.rounded_rectangle((53, 99, 83, 151), radius=10, fill=body, outline=outline, width=4)
        draw.rounded_rectangle((141, 99, 171, 151), radius=10, fill=body, outline=outline, width=4)
        draw.rounded_rectangle((60, 107, 77, 144), radius=8, fill=accent)
        draw.rounded_rectangle((148, 107, 165, 144), radius=8, fill=accent)
        _draw_pattern(draw, (87, 105, 137, 143), spec["pattern"], accent)
    elif code == "LUNCHBOX":
        draw.rounded_rectangle((51, 78, 173, 161), radius=17, fill=body, outline=outline, width=4)
        draw.arc((85, 46, 139, 105), 180, 360, fill=accent, width=7)
        draw.line((53, 113, 171, 113), fill=accent, width=4)
        draw.rounded_rectangle((104, 106, 121, 121), radius=3, fill="#D8DADF", outline=outline, width=2)
        _draw_pattern(draw, (61, 123, 162, 151), spec["pattern"], accent)
        draw.line((69, 160, 67, 171), fill=outline, width=4)
        draw.line((155, 160, 157, 171), fill=outline, width=4)
    # Each identity has a stable, non-alphanumeric emblem. It encodes no item ID.
    emblem = (104, 109, 120, 125)
    if spec["design_variant"] == 1:
        draw.polygon(((112, 103), (120, 117), (112, 131), (104, 117)), fill=accent, outline=outline)
    else:
        draw.ellipse(emblem, fill=accent, outline=outline, width=2)


def _background(rng: random.Random, variation_index: int) -> Image.Image:
    surfaces = [
        ("#D8D4CB", "#BEB9AE"), ("#D2B99C", "#B9946C"), ("#C9D1D6", "#AAB7C1"),
        ("#C6C2B7", "#A9A496"), ("#D6D8C9", "#B6BBA8"),
    ]
    top_hex, bottom_hex = surfaces[variation_index]
    top = tuple(bytes.fromhex(top_hex[1:]))
    bottom = tuple(bytes.fromhex(bottom_hex[1:]))
    pixels = np.zeros((IMAGE_SIZE[1], IMAGE_SIZE[0], 3), dtype=np.uint8)
    for y in range(IMAGE_SIZE[1]):
        t = y / max(1, IMAGE_SIZE[1] - 1)
        pixels[y, :, :] = [round(top[c] * (1 - t) + bottom[c] * t) for c in range(3)]
    canvas = Image.fromarray(pixels, "RGB").convert("RGBA")
    draw = ImageDraw.Draw(canvas)
    if variation_index == 1:  # wood-like tabletop lines
        for y in range(18, 224, 32):
            offset = rng.randint(-8, 8)
            draw.line((0, y + offset, 224, y - offset), fill=(116, 86, 61, 60), width=2)
            draw.line((rng.randint(0, 80), y + 6, 180, y + 4), fill=(250, 231, 200, 45), width=1)
    elif variation_index == 2:  # cool tiled surface
        for x in range(0, 225, 56):
            draw.line((x, 0, x, 224), fill=(65, 86, 100, 55), width=2)
        for y in range(0, 225, 56):
            draw.line((0, y, 224, y), fill=(65, 86, 100, 55), width=2)
    elif variation_index == 3:  # fabric-like diagonal texture
        for offset in range(-224, 225, 18):
            draw.line((offset, 0, offset + 224, 224), fill=(80, 90, 80, 24), width=1)
    elif variation_index == 4:  # placemat / scene boundary
        draw.rounded_rectangle((13, 20, 210, 206), radius=20,
                               fill=(237, 231, 211, 95), outline=(72, 77, 80, 60), width=2)
    return canvas


def _perspective_coefficients(rng: random.Random) -> tuple[float, ...]:
    width, height = IMAGE_SIZE
    jitter = [rng.uniform(-4.5, 4.5) for _ in range(8)]
    destination = [(jitter[0], jitter[1]), (width - 1 + jitter[2], jitter[3]),
                   (width - 1 + jitter[4], height - 1 + jitter[5]),
                   (jitter[6], height - 1 + jitter[7])]
    source = [(0, 0), (width - 1, 0), (width - 1, height - 1), (0, height - 1)]
    matrix, values = [], []
    for (x, y), (u, v) in zip(destination, source):
        matrix.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        values.append(u)
        matrix.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        values.append(v)
    return tuple(float(value) for value in np.linalg.solve(np.asarray(matrix), np.asarray(values)))


def render_synthetic_image(spec: dict[str, Any], variation_index: int,
                           image_seed: int) -> bytes:
    """Render one 224×224 synthetic scene and return JPEG bytes in memory."""
    rng = random.Random(image_seed)
    canvas = _background(rng, variation_index)
    object_layer = Image.new("RGBA", IMAGE_SIZE, (0, 0, 0, 0))
    _draw_object(object_layer, spec, rng)
    object_layer = object_layer.transform(
        IMAGE_SIZE, Image.Transform.PERSPECTIVE,
        _perspective_coefficients(rng), Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0),
    )
    scale = rng.uniform(0.86, 0.99)
    shift_x, shift_y = rng.randint(-12, 12), rng.randint(-10, 10)
    inverse_scale = 1.0 / scale
    center_x, center_y = IMAGE_SIZE[0] / 2, IMAGE_SIZE[1] / 2
    object_layer = object_layer.transform(
        IMAGE_SIZE, Image.Transform.AFFINE,
        (inverse_scale, 0, center_x - inverse_scale * (center_x + shift_x),
         0, inverse_scale, center_y - inverse_scale * (center_y + shift_y)),
        Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0),
    )
    angle = rng.uniform(-17, 17)
    object_layer = object_layer.rotate(angle, resample=Image.Resampling.BICUBIC,
                                       expand=False, fillcolor=(0, 0, 0, 0))
    canvas.alpha_composite(object_layer)
    brightness = (1.0, 1.10, 0.89, 1.04, 0.94)[variation_index]
    rendered = ImageEnhance.Brightness(canvas.convert("RGB")).enhance(brightness)
    if variation_index == 4:
        rendered = rendered.filter(ImageFilter.GaussianBlur(radius=0.35))
    if variation_index in (1, 4):
        noise = Image.effect_noise(IMAGE_SIZE, 4.0).convert("RGB")
        rendered = Image.blend(rendered, noise, 0.025)
    buffer = io.BytesIO()
    rendered.save(buffer, format="JPEG", quality=JPEG_QUALITY, optimize=True, progressive=False)
    return buffer.getvalue()


def _text_descriptions(spec: dict[str, Any]) -> tuple[str, str]:
    category = spec["category"].lower()
    color = spec["body_color"]
    color_names = {
        "#2457A7": "blue", "#BA3D4A": "red", "#276B54": "green", "#7652A3": "violet",
        "#D36B2D": "orange", "#33414D": "charcoal", "#E4D7C5": "cream", "#735A46": "brown",
        "#4C6C9B": "slate blue", "#8E354F": "berry", "#3A786F": "teal", "#C28B25": "gold",
        "#596B36": "olive", "#6F7682": "gray", "#A84F2E": "rust", "#343F73": "navy",
        "#B15C87": "rose", "#527A9A": "blue gray", "#725B9C": "purple", "#995B3E": "copper",
    }
    color_name = color_names[color]
    pattern = spec["pattern"]
    detail = spec["detail"]
    lost = f"SYNTHETIC lost-report query: a {color_name} {category} with {pattern} and {detail}. Generated fixture text, not a real submission."
    found = f"SYNTHETIC found-report description: {category.capitalize()} in {color_name}, marked by {detail} and {pattern}. Generated fixture text, not a real report."
    return lost, found


def _write_json(path: Path, value: Any, stage: Path, replacing: bool = False) -> None:
    payload = (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    current = path.stat().st_size if replacing and path.exists() else 0
    check_workspace_budget(stage, len(payload) - current)
    path.write_bytes(payload)


def workspace_size_bytes(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())


def check_workspace_budget(root: Path, additional_bytes: int = 0) -> int:
    projected = workspace_size_bytes(root) + additional_bytes
    if projected >= STOP_BEFORE_BYTES:
        raise DiskBudgetError(f"Projected dataset is approaching the 100 MiB target ({projected} bytes); stopped before writing.")
    if projected > HARD_MAX_BYTES:
        raise DiskBudgetError(f"Projected dataset exceeds the 1 GiB hard limit ({projected} bytes).")
    return projected


def _nearest_existing(path: Path) -> Path:
    current = path
    while not current.exists():
        current = current.parent
    return current


def preflight_disk_space(output_dir: Path) -> dict[str, int]:
    estimated_images_upper = 20 * IMAGES_PER_OBJECT * MAX_IMAGE_BYTES
    estimated_upper = estimated_images_upper + ESTIMATED_METADATA_BYTES
    probe = _nearest_existing(output_dir.parent)
    free = shutil.disk_usage(probe).free
    required = estimated_upper + FREE_SPACE_RESERVE_BYTES
    if free < required:
        raise InsufficientDiskSpaceError(
            f"Need approximately {required} free bytes for the bounded generation plus reserve; only {free} are free."
        )
    return {"available_bytes": free, "estimated_upper_bound_bytes": estimated_upper,
            "reserve_bytes": FREE_SPACE_RESERVE_BYTES, "required_free_bytes": required}


def _build_records_and_images(stage: Path, seed: int) -> list[dict[str, Any]]:
    specs = _object_specs(seed)
    all_reports: list[dict[str, Any]] = []
    for spec in specs:
        physical_id = spec["physical_object_id"]
        image_entries = []
        for variation_index, variation_type in enumerate(VARIATION_TYPES):
            image_id = f"SYN_IMG_{physical_id}_{variation_index + 1:02d}"
            image_seed = _stable_seed(seed, physical_id, f"view-{variation_index + 1}")
            relative_path = f"images/{physical_id}/{image_id}.jpg"
            payload = render_synthetic_image(spec, variation_index, image_seed)
            if len(payload) > MAX_IMAGE_BYTES:
                raise DiskBudgetError(f"{image_id} encoded to {len(payload)} bytes, over the per-image safety limit.")
            output_path = stage / relative_path
            output_path.parent.mkdir(parents=True, exist_ok=True)
            check_workspace_budget(stage, len(payload))
            output_path.write_bytes(payload)
            if workspace_size_bytes(stage) >= STOP_BEFORE_BYTES:
                raise DiskBudgetError("Dataset reached the 90 MiB early-stop threshold during image generation.")
            image_entries.append({
                "image_id": image_id,
                "path": relative_path,
                "image_path": relative_path,
                "physical_object_id": physical_id,
                "category": spec["category"],
                "image_source": "synthetic",
                "variation_type": variation_type,
                "generation_seed": image_seed,
                "capture_metadata": {"source": "synthetic procedural rendering",
                                     "variation_type": variation_type,
                                     "generation_seed": image_seed},
            })

        lost_description, found_description = _text_descriptions(spec)
        # Five files are split between two synthetic reports; no image file is copied.
        role_images = (("lost", image_entries[:2]), ("found", image_entries[2:]))
        for role, images in role_images:
            report_id = f"SYN_{role.upper()}_{physical_id}"
            title = f"SYNTHETIC {role} report: {spec['category'].lower()}"
            description = lost_description if role == "lost" else found_description
            all_reports.append({
                "record_type": "report",
                "schema_version": DATASET_SCHEMA_VERSION,
                "dataset_version": f"{DATASET_VERSION_PREFIX}-seed-{seed}",
                "report_id": report_id,
                "physical_object_id": physical_id,
                "role": role,
                "category": spec["category"],
                "title": title,
                "description": description,
                "images": images,
                "collection_provenance": {
                    "source": "synthetic procedural generator; not a genuine lost/found report",
                    "collected_at": SYNTHETIC_TIMESTAMP,
                },
            })

    lost_reports = [row for row in all_reports if row["role"] == "lost"]
    found_reports = [row for row in all_reports if row["role"] == "found"]
    object_categories = {spec["physical_object_id"]: spec["category"] for spec in specs}
    pairs = []
    for query in lost_reports:
        for candidate in found_reports:
            same_identity = query["physical_object_id"] == candidate["physical_object_id"]
            same_category = object_categories[query["physical_object_id"]] == object_categories[candidate["physical_object_id"]]
            label = int(same_identity)
            pairs.append({
                "record_type": "pair",
                "schema_version": DATASET_SCHEMA_VERSION,
                "dataset_version": f"{DATASET_VERSION_PREFIX}-seed-{seed}",
                "pair_id": f"SYN_PAIR_{query['report_id']}_{candidate['report_id']}",
                "query_report_id": query["report_id"],
                "candidate_report_id": candidate["report_id"],
                "label": label,
                "label_type": "positive" if label else "hard_negative" if same_category else "ordinary_negative",
                "label_provenance": {
                    "method": "synthetic generator identity assignment; not human annotation",
                    "reviewer_ref": "synthetic-generator-v1",
                    "reviewed_at": SYNTHETIC_TIMESTAMP,
                },
                "complete_candidate_set": True,
                # Synthetic simulation assumes separate synthetic reporters for each
                # role. It does not encode or assert any real user/account relationship.
                "production_eligible": True,
            })
    return all_reports + pairs


def generate_dataset(output_dir: Path, seed: int = BASE_SEED) -> dict[str, Any]:
    """Create a new bounded workspace; refuse to overwrite any existing path."""
    output_dir = Path(output_dir).resolve()
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing dataset directory: {output_dir}")
    preflight = preflight_disk_space(output_dir)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = output_dir.with_name(f".{output_dir.name}.staging-{uuid.uuid4().hex}")
    if staging.exists():
        raise FileExistsError(f"Unexpected staging path exists: {staging}")
    staging.mkdir()
    success = False
    try:
        records = _build_records_and_images(staging, seed)
        split_records, split_manifest = split_dataset(records, seed, image_root=staging)
        for row in split_records:
            if row.get("record_type") == "report":
                for image in row["images"]:
                    image["split"] = row["split"]

        validation = validate_dataset(split_records, image_root=staging, require_splits=True)
        image_validation = inspect_dataset_images(split_records, staging)
        if not validation["valid"]:
            raise ValueError(f"Generated dataset failed existing validator: {validation['errors'][:5]}")
        if image_validation["errors"] or image_validation["warnings"]:
            raise ValueError("Generated images failed local file verification: "
                             f"{image_validation['errors'][:3]} {image_validation['warnings'][:3]}")

        records_path = staging / "records.jsonl"
        jsonl = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                        for row in split_records).encode("utf-8")
        check_workspace_budget(staging, len(jsonl))
        records_path.write_bytes(jsonl)
        # Reload the serialized artifact and validate the actual JSONL file.
        from app.ai.ground_truth_dataset import load_jsonl
        serialized_records = load_jsonl(records_path)
        validation = validate_dataset(serialized_records, image_root=staging, require_splits=True)
        if not validation["valid"]:
            raise ValueError(f"Serialized JSONL failed existing validator: {validation['errors'][:5]}")

        image_count = sum(len(row.get("images", [])) for row in serialized_records
                          if row.get("record_type") == "report")
        object_ids = sorted({row["physical_object_id"] for row in serialized_records
                             if row.get("record_type") == "report"})
        split_image_counts = {name: sum(len(row.get("images", [])) for row in serialized_records
                                         if row.get("record_type") == "report" and row.get("split") == name)
                              for name in ("train", "validation", "test")}
        manifest = {
            **split_manifest,
            "dataset_kind": "procedural_synthetic_only",
            "synthetic_data": True,
            "genuine_photographs": False,
            "production_model_or_weights_downloaded": False,
            "dataset_version": f"{DATASET_VERSION_PREFIX}-seed-{seed}",
            "generation": {
                "generator": "FindBack procedural Pillow generator v1",
                "generation_seed": seed,
                "object_identity_count": len(object_ids),
                "images_per_identity": IMAGES_PER_OBJECT,
                "image_count": image_count,
                "image_dimensions": list(IMAGE_SIZE),
                "image_format": "JPEG",
                "jpeg_quality": JPEG_QUALITY,
                "image_metadata_fields": ["image_id", "image_path", "physical_object_id", "category",
                                          "image_source", "variation_type", "split", "generation_seed"],
                "variation_types": list(VARIATION_TYPES),
                "labels_source": "known synthetic generator identity; not human annotations",
            },
            "image_split_counts": split_image_counts,
            "validation": validation,
            "image_validation": image_validation,
            "storage": {
                "preferred_target_bytes": PREFERRED_TARGET_BYTES,
                "early_stop_bytes": STOP_BEFORE_BYTES,
                "hard_max_bytes": HARD_MAX_BYTES,
                "preflight": preflight,
            },
        }
        _write_json(staging / "manifest.json", manifest, staging)

        readme = f"""# FindBack Synthetic Dataset v1

This directory contains a **procedurally generated synthetic software fixture**.
It does not contain genuine photographs of belongings, real lost/found reports, or
human-verified labels. Its synthetic identity labels are derived from generator IDs.
It must not be used to claim real-world retrieval accuracy.

## Contents and identity labels

- `images/`: {image_count} locally rendered {IMAGE_SIZE[0]}×{IMAGE_SIZE[1]} JPEG scenes.
- `records.jsonl`: existing `{DATASET_SCHEMA_VERSION}` report and pair records.
- `manifest.json`: existing object-group split manifest plus generator metadata.
- `generation_report.json`: counts, validation status, and measured workspace size.

The dataset has {len(object_ids)} stable physical-object IDs, five unique image files
per ID, and two synthetic descriptions per ID (lost-style and found-style). Positive
labels mean the generator assigned the same physical-object ID; different IDs produce
hard negatives within category and ordinary negatives across categories. These are
software labels, not claims about physical objects or people. Reports explicitly
mark their text as synthetic. Five images are split across the two reports without
duplicating a file. Image-level `split` always matches its physical object's report.

## Synthetic versus other image types

- **Synthetic:** every pixel in these scenes is drawn procedurally with Pillow; there
  is no source photograph.
- **Augmented:** transformations applied to an existing source photograph. That is
  not what this dataset contains.
- **Genuine:** photographs of actual belongings. None are included here.

Scenes vary color/pattern identity, category-specific geometry, backgrounds, lighting,
rotation, scale, small perspective-like warps, positioning, mild blur, and noise.
Those changes do not represent independent real-world camera viewpoints.

## Generation and safety

From the project root:

```powershell
python backend/scripts/generate_synthetic_dataset.py --seed {seed}
```

The generator uses installed Pillow and NumPy only. It downloads no assets or model
weights, creates no embeddings/cache, checks free disk space before writing, enforces
a 90 MiB early-stop threshold and a 1 GiB hard limit, validates every output image,
and refuses to overwrite an existing output directory. To generate another copy,
choose a new `--output` path; never point it at this directory.

## Validation

From the project root:

```powershell
Set-Location backend
python scripts/validate_matching_dataset.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --require-splits
```

The generator uses the existing `split_dataset` and `validate_dataset` functions.
All reports, image entries, and pair rows for a physical-object ID remain in one
split. With 20 IDs, the expected grouped split is 14 train, 3 validation, and 3 test
objects; inspect `manifest.json` for actual counts and readiness. The test split is
not used for the documented validation-only smoke evaluation.

## Supported synthetic retrieval smoke evaluation

The existing dataset evaluator supports this schema and reports exhaustive text,
image, and hybrid results plus production-style candidate retrieval. It uses the
currently configured production threshold without changing weights or settings. It
only loads MobileNet weights if the exact checkpoint is already cached; otherwise it
reports image matching unavailable and does not download weights.

```powershell
Set-Location backend
python scripts/evaluate_matching_dataset.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --manifest ../data/ground_truth/synthetic_v1/manifest.json --split validation --allow-limited
```

Any resulting numbers describe only this synthetic fixture and software pipeline;
they are not real-world performance estimates. The text-specific evaluator expects a
different flattened pair format, so the combined dataset evaluator is preferred and
no competing schema is generated.
"""
        readme_bytes = readme.encode("utf-8")
        check_workspace_budget(staging, len(readme_bytes))
        (staging / "README.md").write_bytes(readme_bytes)

        report = {
            "dataset_kind": "procedural_synthetic_only",
            "synthetic_data": True,
            "real_world_performance_claim": False,
            "identity_count": len(object_ids),
            "image_count": image_count,
            "report_count": sum(row.get("record_type") == "report" for row in serialized_records),
            "pair_count": sum(row.get("record_type") == "pair" for row in serialized_records),
            "object_split_counts": split_manifest["object_counts"],
            "image_split_counts": split_image_counts,
            "records_validation_valid": validation["valid"],
            "records_validation_errors": len(validation["errors"]),
            "image_validation_errors": len(image_validation["errors"]),
            "image_validation_warnings": len(image_validation["warnings"]),
            "preflight_disk_check": preflight,
            "preferred_target_bytes": PREFERRED_TARGET_BYTES,
            "early_stop_bytes": STOP_BEFORE_BYTES,
            "hard_max_bytes": HARD_MAX_BYTES,
            "workspace_size_bytes": 0,
        }
        report_path = staging / "generation_report.json"
        _write_json(report_path, report, staging)
        for _ in range(5):
            actual_size = workspace_size_bytes(staging)
            if report["workspace_size_bytes"] == actual_size:
                break
            report["workspace_size_bytes"] = actual_size
            _write_json(report_path, report, staging, replacing=True)

        actual_size = workspace_size_bytes(staging)
        if actual_size >= STOP_BEFORE_BYTES or actual_size > HARD_MAX_BYTES:
            raise DiskBudgetError(f"Completed workspace would exceed safe output budget: {actual_size} bytes")
        if not validation["valid"]:
            raise ValueError("Generated dataset failed existing grouped-split validation; "
                             f"limitations={split_manifest['limitations']}")
        if output_dir.exists():
            raise FileExistsError(f"Output directory appeared during generation; refusing to overwrite: {output_dir}")
        staging.rename(output_dir)
        success = True
        return {"output_dir": str(output_dir), "workspace_size_bytes": actual_size,
                "workspace_size_mb": actual_size / (1024 * 1024),
                "identity_count": len(object_ids), "image_count": image_count,
                "report_count": report["report_count"], "pair_count": report["pair_count"],
                "object_split_counts": split_manifest["object_counts"],
                "image_split_counts": split_image_counts,
                "validation_valid": validation["valid"],
                "evaluation_ready": split_manifest["evaluation_ready"],
                "limitations": split_manifest["limitations"],
                "storage_preflight": preflight}
    except BaseException:
        if not success and staging.exists():
            shutil.rmtree(staging)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=BASE_SEED)
    parser.add_argument("--output", type=Path,
                        default=PROJECT_ROOT / "data" / "ground_truth" / "synthetic_v1")
    args = parser.parse_args()
    try:
        result = generate_dataset(args.output, args.seed)
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"generated": False, "error": f"{type(exc).__name__}: {exc}"}, indent=2))
        return 1
    print(json.dumps({"generated": True, **result}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
