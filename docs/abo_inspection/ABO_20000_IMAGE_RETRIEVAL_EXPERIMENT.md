# ABO 20,000-image visual retrieval engineering experiment

**Status: completed, unlabelled engineering experiment.** This measures CPU feature extraction and exact FAISS visual-neighbor search over the manually downloaded Parquet shard. It does not measure retrieval correctness or product identity.

## Results

| Measurement | Observed result |
|---|---:|
| Parquet rows | 20,000 |
| Successfully decoded and embedded | **20,000** |
| Processing failures | **0** |
| Unique image IDs embedded | 20,000 |
| Feature extraction wall time (decode + preprocess + inference) | 142.767 s |
| Mean extraction time per image | 7.138 ms |
| Extraction throughput | **140.09 images/s** |
| FAISS index construction | 0.0649 s |
| Index type / dimension / vectors | `IndexFlatIP` / 576 / 20,000 |
| Serialized FAISS index | 46,080,045 bytes |
| Raw normalized embedding file | 46,080,000 bytes |
| All-image query count | 20,000 |
| Search-loop elapsed time | 108.946 s |
| Mean individual search call | **5.398 ms** |
| Median individual search call | 5.379 ms |
| P95 individual search call | **5.644 ms** |
| Search-loop throughput | 183.58 queries/s |
| Self ID present before filtering | 20,000 queries |
| Self ID present after filtering | **0 queries** |
| Representative sample | 20 queries × 5 neighbors = 100 rows |
| Complete experiment workspace | **95,345,121 bytes (90.88 MiB)** |
| Peak process RSS sampled after batches | 685,441,024 bytes (about 653.7 MiB) |

Query latency was timed individually around one `IndexFlatIP.search` call per query using `perf_counter`. The reported average, median, and P95 exclude index build time. Total query-loop elapsed time also includes Python neighbor-ID filtering and sample collection, so it is slightly higher than the sum of search-call timings. Timings are specific to this CPU-only Windows machine and current system load.

## Model and scoring provenance

The experiment reused FindBack's existing `MobileNetFeatureExtractor` model and `transform`:

- MobileNetV3-Small with torchvision `MobileNet_V3_Small_Weights.IMAGENET1K_V1`.
- Existing resize to 224×224, PIL RGB conversion, tensor conversion, and ImageNet mean/std normalization.
- 576-dimensional pooled feature vector.
- Per-vector float32 L2 normalization.
- FAISS inner product on unit vectors, with returned similarity clamped to `[0, 1]`, matching the production cosine convention.

The pinned checkpoint was already cached at `the locally cached torchvision checkpoint (not included)`; its SHA-256 and exact embedding model ID are recorded in `experiment_config.json`. No model or other package was downloaded. Runtime was PyTorch `2.15.0+cpu`, FAISS `1.16.0`, CPU only.

FindBack's `FaissSearchManager` uses `faiss.IndexFlatIP` but currently creates/populates the index inside each `search_top_k` call. Rebuilding a 20,000-vector index for every query would measure repeated construction rather than sustained retrieval. This experiment therefore reused the same production FAISS primitive, dimension, normalized-vector convention, and score clamping, but built one persistent `IndexFlatIP` and reused it for all queries. That operational difference is explicitly recorded; production matching behavior was not changed.

## Input handling and outputs

PyArrow read the Parquet incrementally in batches of 32 rows. Each embedded payload was decoded in memory, required to be JPEG, and checked against its row's width and height. No extracted image copies or full-dataset RAM copy were made. The source Parquet and manifest stayed in place.

For every embedded image, a normalized vector and corresponding `image_id`/path metadata were stored. Every image was queried against the complete 20,000-vector index; the matching query `image_id` was removed and up to five remaining neighbors were retained. A fixed seed (`20261222`) selected 20 representative query rows for the CSV and contact sheet.

The contact sheet was visually inspected. Some neighborhoods show broad visual grouping (for example, footwear, sofas, and phone cases), while some are simply similar product imagery or packaging. One neighbor ID appeared twice in the 100 sampled results. These observations are qualitative and unlabelled; they do not establish same-product identity or accuracy. Manual review is still needed for any suspicious or repeated neighbors.

## Deliverables

The isolated experiment directory is `data/experiments/abo_visual_retrieval_v1/`:

- `run_experiment.py` — reproducible experiment runner; refuses to overwrite existing outputs and refuses to run if the cached checkpoint is missing.
- `experiment_metrics.json` — observed processing, index, query, failure, and resource results.
- `experiment_config.json` — source paths, seed, batch size, model/checkpoint provenance, preprocessing, and FAISS protocol.
- `sample_top5_results.csv` — 100 ranked neighbor rows for 20 deterministic queries.
- `top5_contact_sheet.jpg` — query plus five retrieved images for each sample query.
- `embedding_vectors.f32` — 20,000 normalized 576-D float32 vectors (46,080,000 bytes).
- `embedding_metadata.jsonl` — image IDs and source paths aligned with vector row order.
- `index.faiss` — serialized exact inner-product index (46,080,045 bytes).
- `processing_failures.csv` — header-only failure list; no images failed.

The workspace total includes these artifacts and is under 100 MB. The source shard was not copied into it.

## Accuracy and identity limitations

The earlier shard audit found zero joins between all 20,000 shard image IDs and local listing references, and the local `images.csv.gz` mapping was absent. Therefore this experiment has no verified product identities or relevance labels. **Precision, Recall, F1, ROC-AUC, confusion matrix, MRR, and mAP were not calculated.** Visual similarity scores are model outputs, not ground truth. The existing 20-identity `abo_v1` labelled/exploratory catalogue evaluation remains separate and was not reused as scaled results.

## Reproduction

From the project root, with the already-installed dependencies and cached checkpoint:

```powershell
python data/experiments/abo_visual_retrieval_v1/run_experiment.py
```

The runner refuses to overwrite its output files. To preserve this completed run, do not rerun it into the same directory.
