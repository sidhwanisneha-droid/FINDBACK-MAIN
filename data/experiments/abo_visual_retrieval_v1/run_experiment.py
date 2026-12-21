"""Reproducible, unlabelled ABO visual retrieval engineering experiment.

Uses the existing FindBack MobileNetV3-Small extractor's model and transform,
and FAISS IndexFlatIP with the same L2-normalized inner-product convention.
No network access, model installation, or source dataset extraction is used.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import statistics
import sys
import time
from collections import Counter
from io import BytesIO
from pathlib import Path

import faiss
import numpy as np
import pyarrow.parquet as pq
import psutil
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.ai.image_extractor import MobileNetFeatureExtractor, get_image_extractor  # noqa: E402

OUT = Path(__file__).resolve().parent
DIMENSION = 576
BATCH_SIZE = 32
TOP_K = 5
SEED = 20261222
WEIGHT_ENUM_NAME = "mobilenet_v3_small-047dcff4.pth"


def write_json(name: str, value: dict) -> None:
    (OUT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def normalize_rows(vectors: np.ndarray) -> np.ndarray:
    vectors = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=1)
    if vectors.shape[1] != DIMENSION or not np.isfinite(vectors).all() or np.any(norms <= 1e-12):
        raise ValueError("MobileNet generated a non-finite, zero, or incorrectly sized vector")
    return np.ascontiguousarray(vectors / norms[:, None], dtype=np.float32)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main(source: Path, manifest: Path) -> None:
    source = source.expanduser().resolve()
    manifest = manifest.expanduser().resolve()
    if not source.is_file() or not manifest.is_file():
        raise FileNotFoundError("Expected downloaded Parquet shard and manifest are not both present")
    expected_outputs = [
        "embedding_vectors.f32", "embedding_metadata.jsonl", "index.faiss",
        "experiment_metrics.json", "sample_top5_results.csv", "experiment_config.json",
        "processing_failures.csv", "top5_contact_sheet.jpg",
    ]
    collisions = [name for name in expected_outputs if (OUT / name).exists()]
    if collisions:
        raise FileExistsError(f"Refusing to overwrite existing experiment output(s): {collisions}")

    checkpoint = Path.home() / ".cache" / "torch" / "hub" / "checkpoints" / WEIGHT_ENUM_NAME
    if not checkpoint.is_file():
        raise RuntimeError(f"Pinned checkpoint is not cached; refusing network/model download: {checkpoint}")

    parquet = pq.ParquetFile(source)
    row_count = int(parquet.metadata.num_rows)
    extractor_load_start = time.perf_counter()
    extractor = get_image_extractor()
    model_load_seconds = time.perf_counter() - extractor_load_start
    if extractor.embedding_model_id != MobileNetFeatureExtractor.EMBEDDING_MODEL_ID:
        raise RuntimeError(f"Unexpected embedding provenance: {extractor.embedding_model_id}")
    if extractor.model != "MobileNetV3-Small":
        raise RuntimeError("Production MobileNetV3-Small extractor is unavailable")
    torch = extractor.torch
    if torch.cuda.is_available():
        raise RuntimeError("This run is configured for CPU; refusing an unplanned device switch")

    failures_path = OUT / "processing_failures.csv"
    metadata_path = OUT / "embedding_metadata.jsonl"
    vectors_path = OUT / "embedding_vectors.f32"
    seen: set[str] = set()
    success_count = failure_count = 0
    process = psutil.Process()
    peak_rss_bytes = process.memory_info().rss
    extraction_started = time.perf_counter()

    with failures_path.open("w", newline="", encoding="utf-8") as fail_stream, \
            metadata_path.open("w", encoding="utf-8") as metadata_stream, \
            vectors_path.open("wb") as vector_stream:
        failure_writer = csv.DictWriter(fail_stream, fieldnames=["image_id", "path", "reason"])
        failure_writer.writeheader()
        for arrow_batch in parquet.iter_batches(
            columns=["image", "image_id", "height", "width", "path"], batch_size=BATCH_SIZE
        ):
            columns = {
                name: arrow_batch.column(arrow_batch.schema.get_field_index(name)).to_pylist()
                for name in arrow_batch.schema.names
            }
            tensor_batch = []
            metadata_batch = []
            for image_struct, image_id, height, width, image_path in zip(
                columns["image"], columns["image_id"], columns["height"], columns["width"], columns["path"]
            ):
                image_id = str(image_id or "")
                image_path = str(image_path or "")
                try:
                    if not image_id:
                        raise ValueError("missing image_id")
                    if image_id in seen:
                        raise ValueError("duplicate image_id")
                    seen.add(image_id)
                    payload = image_struct.get("bytes") if isinstance(image_struct, dict) else None
                    if not isinstance(payload, (bytes, bytearray)) or not payload:
                        raise ValueError("missing embedded image bytes")
                    with Image.open(BytesIO(payload)) as image:
                        image.load()
                        if image.format != "JPEG":
                            raise ValueError(f"expected JPEG, decoded {image.format}")
                        actual_width, actual_height = image.size
                        if actual_width != int(width) or actual_height != int(height):
                            raise ValueError(
                                f"dimension mismatch: decoded {actual_width}x{actual_height}, metadata {width}x{height}"
                            )
                        tensor = extractor.transform(image.convert("RGB"))
                    tensor_batch.append(tensor)
                    metadata_batch.append({
                        "image_id": image_id, "path": image_path,
                        "source_width": int(width), "source_height": int(height),
                        "source_image_bytes": len(payload),
                    })
                except Exception as exc:
                    failure_count += 1
                    failure_writer.writerow({"image_id": image_id, "path": image_path, "reason": str(exc)})

            if tensor_batch:
                inputs = torch.stack(tensor_batch)
                with torch.inference_mode():
                    features = extractor.features(inputs)
                    pooled = extractor.avgpool(features)
                    raw = torch.flatten(pooled, 1).cpu().numpy().astype(np.float32, copy=False)
                vectors = normalize_rows(raw)
                vector_stream.write(vectors.tobytes(order="C"))
                for meta in metadata_batch:
                    metadata_stream.write(json.dumps(meta, ensure_ascii=False) + "\n")
                success_count += len(metadata_batch)

            peak_rss_bytes = max(peak_rss_bytes, process.memory_info().rss)
            if success_count and success_count % 1000 < BATCH_SIZE:
                print(f"progress: {success_count}/{row_count} embedded; failures={failure_count}", flush=True)

    extraction_seconds = time.perf_counter() - extraction_started
    if success_count == 0:
        raise RuntimeError("No valid images were embedded")
    if vectors_path.stat().st_size != success_count * DIMENSION * np.dtype(np.float32).itemsize:
        raise RuntimeError("Embedding file byte count does not match vector count and dimension")
    vectors = np.memmap(vectors_path, mode="r", dtype=np.float32, shape=(success_count, DIMENSION))
    metadata = [json.loads(line) for line in metadata_path.read_text(encoding="utf-8").splitlines()]
    image_ids = [row["image_id"] for row in metadata]
    paths = [row["path"] for row in metadata]

    index = faiss.IndexFlatIP(DIMENSION)
    index_started = time.perf_counter()
    index.add(vectors)
    index_build_seconds = time.perf_counter() - index_started
    if index.d != DIMENSION or index.ntotal != success_count:
        raise RuntimeError("FAISS index dimension or vector count verification failed")
    faiss.write_index(index, str(OUT / "index.faiss"))
    index_bytes = (OUT / "index.faiss").stat().st_size

    rng = random.Random(SEED)
    sample_indices = sorted(rng.sample(range(success_count), min(20, success_count)))
    sample_index_set = set(sample_indices)
    sample_rows: list[dict] = []
    single_query_latencies_ms: list[float] = []
    query_started = time.perf_counter()
    self_returned_before_filter = 0
    self_returned_after_filter = 0
    similar_counts: Counter[str] = Counter()
    for query_index in range(success_count):
        started = time.perf_counter()
        scores, neighbors = index.search(vectors[query_index:query_index + 1], min(TOP_K + 1, success_count))
        single_query_latencies_ms.append((time.perf_counter() - started) * 1000.0)
        candidates = []
        for position, score in zip(neighbors[0].tolist(), scores[0].tolist()):
            if position < 0:
                continue
            if image_ids[position] == image_ids[query_index]:
                self_returned_before_filter += 1
                continue
            candidates.append((position, max(0.0, min(1.0, float(score)))))
            if len(candidates) >= TOP_K:
                break
        if any(image_ids[position] == image_ids[query_index] for position, _ in candidates):
            self_returned_after_filter += 1
        if query_index in sample_index_set:
            for rank, (position, similarity) in enumerate(candidates, 1):
                similar_counts[image_ids[position]] += 1
                sample_rows.append({
                    "query_image_id": image_ids[query_index], "query_path": paths[query_index],
                    "rank": rank, "candidate_image_id": image_ids[position],
                    "candidate_path": paths[position], "cosine_similarity": f"{similarity:.8f}",
                    "query_self_excluded": True,
                })
    query_seconds = time.perf_counter() - query_started

    csv_path = OUT / "sample_top5_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "query_image_id", "query_path", "rank", "candidate_image_id", "candidate_path",
            "cosine_similarity", "query_self_excluded",
        ])
        writer.writeheader()
        writer.writerows(sample_rows)

    # Contact sheet only: decode the 20 sampled queries and their 100 returned
    # neighbors directly from Parquet batches; do not materialize the dataset.
    selected_ids = {row["query_image_id"] for row in sample_rows}
    selected_ids.update(row["candidate_image_id"] for row in sample_rows)
    selected_payloads: dict[str, bytes] = {}
    for arrow_batch in parquet.iter_batches(columns=["image", "image_id"], batch_size=128):
        batch_ids = arrow_batch.column("image_id").to_pylist()
        batch_images = arrow_batch.column("image").to_pylist()
        for image_id, image_struct in zip(batch_ids, batch_images):
            image_id = str(image_id)
            if image_id in selected_ids and image_id not in selected_payloads:
                selected_payloads[image_id] = image_struct.get("bytes")
        if len(selected_payloads) == len(selected_ids):
            break

    tile_w, tile_h, thumb_h = 160, 148, 112
    sheet = Image.new("RGB", (6 * tile_w, max(1, len(sample_indices)) * tile_h), "white")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    rows_by_query: dict[str, list[dict]] = {}
    for row in sample_rows:
        rows_by_query.setdefault(row["query_image_id"], []).append(row)
    for row_number, query_index in enumerate(sample_indices):
        query_id = image_ids[query_index]
        cells = [(query_id, "QUERY", None)] + [
            (candidate["candidate_image_id"], f"R{candidate['rank']} {candidate['cosine_similarity']}", candidate)
            for candidate in rows_by_query.get(query_id, [])
        ]
        for col, (image_id, label, _) in enumerate(cells[:6]):
            x0, y0 = col * tile_w, row_number * tile_h
            payload = selected_payloads.get(image_id)
            if payload:
                with Image.open(BytesIO(payload)) as image:
                    image.thumbnail((tile_w - 8, thumb_h - 4))
                    sheet.paste(image.convert("RGB"), (x0 + (tile_w - image.width) // 2, y0 + 2))
            draw.text((x0 + 3, y0 + thumb_h + 3), f"{label} {image_id}", fill="black", font=font)
    sheet.save(OUT / "top5_contact_sheet.jpg", format="JPEG", quality=82, optimize=True)

    latency_sorted = sorted(single_query_latencies_ms)
    def percentile(values: list[float], q: float) -> float:
        if not values:
            return 0.0
        return float(np.percentile(np.asarray(values, dtype=np.float64), q))

    workspace_bytes = sum(file.stat().st_size for file in OUT.rglob("*") if file.is_file())
    config = {
        "experiment_name": "ABO 20,000-image unlabelled visual retrieval engineering experiment",
        "labelled_accuracy_evaluated": False,
        "source_parquet": source.name, "source_manifest": manifest.name,
        "source_parquet_bytes": source.stat().st_size, "source_manifest_bytes": manifest.stat().st_size,
        "seed": SEED, "batch_size": BATCH_SIZE, "device": "CPU",
        "embedding_model_id": extractor.embedding_model_id,
        "model_name": extractor.model, "weights_enum": "MobileNet_V3_Small_Weights.IMAGENET1K_V1",
        "cached_checkpoint": checkpoint.name, "cached_checkpoint_sha256": sha256_file(checkpoint),
        "torch_version": torch.__version__, "faiss_version": getattr(faiss, "__version__", "unknown"),
        "embedding_dimension": DIMENSION,
        "preprocessing": "existing extractor.transform: PIL RGB, Resize((224,224)), ToTensor, ImageNet mean/std",
        "normalization": "existing extraction convention: per-vector float32 L2 normalization; IndexFlatIP cosine scores clamped to [0,1]",
        "faiss_index": "IndexFlatIP", "query_protocol": "self-search over all embedded image rows; query image_id removed from returned top-5",
        "top_k": TOP_K, "sample_query_seed": SEED,
        "identity_mapping_available": False,
        "accuracy_metrics_prohibited": ["precision", "recall", "F1", "ROC-AUC", "confusion matrix", "MRR", "mAP"],
    }
    write_json("experiment_config.json", config)
    metrics = {
        "status": "COMPLETED_UNLABELLED_VISUAL_RETRIEVAL_ENGINEERING_EXPERIMENT",
        "row_count": row_count, "successfully_decoded_and_embedded": success_count,
        "failed_images": failure_count, "unique_successful_image_ids": len(set(image_ids)),
        "feature_extraction_seconds": extraction_seconds,
        "model_initialization_seconds": model_load_seconds,
        "average_feature_extraction_seconds_per_success": extraction_seconds / success_count,
        "images_per_second": success_count / extraction_seconds if extraction_seconds else None,
        "embedding_storage_bytes": vectors_path.stat().st_size,
        "index_construction_seconds": index_build_seconds, "faiss_index_vectors": int(index.ntotal),
        "faiss_index_dimension": int(index.d), "faiss_serialized_bytes": index_bytes,
        "query_count": success_count, "query_total_seconds": query_seconds,
        "average_query_latency_ms": statistics.fmean(single_query_latencies_ms) if single_query_latencies_ms else None,
        "median_query_latency_ms": statistics.median(single_query_latencies_ms) if single_query_latencies_ms else None,
        "p95_query_latency_ms": percentile(single_query_latencies_ms, 95),
        "queries_per_second": success_count / query_seconds if query_seconds else None,
        "latency_method": "Each query was timed individually with perf_counter around one IndexFlatIP.search call; includes Python call overhead, excludes index build.",
        "self_results_returned_before_filter": self_returned_before_filter,
        "self_results_returned_after_filter": self_returned_after_filter,
        "sample_query_count": len(sample_indices), "sample_top5_rows": len(sample_rows),
        "most_repeated_sample_neighbor_ids": similar_counts.most_common(10),
        "peak_process_rss_bytes_sampled_after_batches": peak_rss_bytes,
        "experiment_workspace_bytes": workspace_bytes,
        "classification_or_retrieval_accuracy_evaluated": False,
        "accuracy_reason": "No verified product identity/relevance labels are available; nearest-neighbor similarity is not ground truth.",
        "limitations": [
            "The shard image IDs did not join to local ABO listing image references; no product identity evaluation is possible.",
            "Top-5 nearest neighbors are visual similarity results only and do not imply the same physical or catalogue product.",
            "Contact sheet and recurring neighbor IDs require human visual review.",
            "Timing is hardware- and load-dependent; measured on this CPU-only Windows environment.",
        ],
    }
    write_json("experiment_metrics.json", metrics)
    # Include the final metrics/config files themselves in the recorded size.
    for _ in range(3):
        final_workspace_bytes = sum(file.stat().st_size for file in OUT.rglob("*") if file.is_file())
        if metrics["experiment_workspace_bytes"] == final_workspace_bytes:
            break
        metrics["experiment_workspace_bytes"] = final_workspace_bytes
        write_json("experiment_metrics.json", metrics)
    print(json.dumps({
        "processed": success_count, "failed": failure_count,
        "extraction_seconds": extraction_seconds, "images_per_second": metrics["images_per_second"],
        "index_build_seconds": index_build_seconds, "query_seconds": query_seconds,
        "average_query_ms": metrics["average_query_latency_ms"], "p95_query_ms": metrics["p95_query_latency_ms"],
        "workspace_bytes": workspace_bytes,
    }, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parquet", type=Path, required=True, help="locally available Parquet shard")
    parser.add_argument("--manifest", type=Path, required=True, help="matching local shard manifest")
    args = parser.parse_args()
    main(args.parquet, args.manifest)
