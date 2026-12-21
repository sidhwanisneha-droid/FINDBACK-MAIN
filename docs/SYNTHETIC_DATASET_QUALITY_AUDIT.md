# FindBack Synthetic v1 Quality Audit

**Audit date:** 2026-12-19
**Scope:** Existing `data/ground_truth/synthetic_v1/` and its validation-split retrieval evaluation.
**Data handling:** Read-only audit. No images were generated or changed, no packages/models were downloaded, production matching settings were not changed, and no database writes were made.

## Summary

The dataset is structurally valid and suitable for **schema, image-decoding, retrieval-pipeline, and UI/software smoke tests**. It is **not suitable for meaningful ML benchmarking or real-world performance claims**. The 100 images are five procedurally rendered scenes of each fixed, category-specific drawing. The scene changes create useful input variation, but they are not independent depictions or genuine camera photos of physical objects.

The previous perfect hybrid classification on validation is explained by a tiny, unusually easy candidate pool and templated identity-derived descriptions. The validation evaluation had three queries, three candidates per query, and nine labeled pairs. The retrieval top-list limits were 100, so the union could include the entire gallery. In addition, the run used the configured `0.70` threshold, **not a threshold selected and frozen from validation**. These results should be treated only as a pipeline smoke check.

## Audit method

- Visually inspected two contact sheets containing all five images for each of the 20 physical IDs (all 100 files).
- Checked every image path, filename, metadata field, dimensions, JPEG decoding, image hash, report identity, and split assignment.
- Re-extracted embeddings for all images with the locally cached production MobileNetV3-Small extractor. No weights were downloaded. Compared all 200 within-identity and 4,750 between-identity unordered image pairs using cosine similarity.
- Re-ran the existing evaluator on `validation` and read the evaluator and scorer implementations to verify scoring, candidate construction, and threshold provenance.
- Searched project files for SQLite databases and scanned the one discovered SQLite file in read-only mode for row counts and synthetic markers.

MobileNet cosine similarity is a semantic feature similarity signal, not a calibrated duplicate or same-object probability. The `0.95` audit flag below is a manual-review threshold for this report only; it is not used by FindBack matching.

## Dataset integrity and identity consistency

| Check | Observed result |
|---|---:|
| Physical identities | 20 |
| Images per identity | 5 each |
| Total images | 100 |
| Reports / pair labels | 40 / 214 |
| Image dimensions / format | 224 × 224 / JPEG |
| Filename, metadata path, identity, source, and split mismatches | 0 |
| Identity split leakage | 0 |
| Exact byte-identical image duplicates | 0 |
| Existing ground-truth validator | Valid, evaluation-ready, 0 errors |
| Image checker | 100 decoded, 0 errors, 0 warnings |

Each identity's five images are generated from the same identity specification, so they depict the same intended synthetic design. The identity assignment and image metadata are consistent; no misassigned image was found. This is an implementation guarantee as well as a visual observation: the generator selects a stable object specification by `physical_object_id`, then renders its five variation indices.

The object drawing itself remains essentially fixed within an identity. The differences are background/surface, light level, small perspective-like warp, rotation, scale/position, and mild blur/noise. These variations do not change into new independent object views. Within a category, the two identities reuse the same category silhouette and mainly differ by body/accent colors, pattern, and emblem. The contact sheets show these distinctions, but also show that this is icon-like procedural artwork rather than photographic surface appearance.

Several diagonal-stripe designs visibly spill past the intended object/pattern area and onto transparent/background regions. Examples visible in the contact sheets include `BOTTLE_002`, `HEADPHONES_002`, both lunchbox identities, and `WALLET_002`. This is a rendering artifact in the pattern helper; it does not change metadata labels but adds artificial visual cues.

### Image similarity findings

| Similarity check | Within the same ID | Across different IDs |
|---|---:|---:|
| Compared cosine pairs | 200 | 4,750 |
| Minimum cosine | 0.671 | 0.395 |
| 5th percentile | 0.713 | 0.498 |
| Median | 0.824 | 0.654 |
| 95th percentile | 0.898 | 0.810 |
| Maximum | 0.939 | 0.952 |

Four **different-identity** image pairs scored at least 0.95 with the production MobileNet embeddings:

| Image A | Image B | Cosine |
|---|---|---:|
| `SYN_IMG_LAPTOP_001_02` | `SYN_IMG_LAPTOP_002_02` | 0.9519 |
| `SYN_IMG_LAPTOP_001_03` | `SYN_IMG_LAPTOP_002_03` | 0.9514 |
| `SYN_IMG_BAG_001_04` | `SYN_IMG_BAG_002_04` | 0.9508 |
| `SYN_IMG_BOOK_001_04` | `SYN_IMG_BOOK_002_04` | 0.9503 |

These are high-similarity cross-identity pairs, not byte duplicates. The images are visibly different in color/emblem/pattern, but share their category drawing and scene layout. MobileNet is an ImageNet feature extractor, not an instance-recognition model, so this high similarity demonstrates likely confusion for this representation rather than proving duplicate imagery. Of 100 images, the nearest other image belonged to the same identity for only **37**; a same-identity image appeared among the top five other-image neighbors for **83**. This is weak instance separation for image-only identity retrieval.

## Evaluation audit

### Labels and candidate construction

| Split | Physical IDs | Queries | Found candidates per query | Positive pairs | Negative pairs | Total pairs |
|---|---:|---:|---:|---:|---:|---:|
| Train | 14 | 14 | 14 | 14 | 182 | 196 |
| Validation | 3 | 3 | 3 | 6 | 9 |
| Test | 3 | 3 | 3 | 6 | 9 |
| **Total** | **20** | **20** | — | **20** | **194** | **214** |

The negatives are 10 same-category hard negatives and 184 ordinary negatives. Every identity has one generated lost-style report and one found-style report. The positive label is therefore known from the generator's identity assignment, not independently judged. The corresponding query and positive candidate descriptions are paired templates using the same category, color, pattern, and detail. This makes the positive text highly aligned by construction. Every report and its images remain in one split, and cross-split pairs are excluded by the existing splitter.

For validation, the complete found candidate set has only three reports per query. Since `K=5`, Recall@5 examines the entire set and cannot distinguish a strong top-five system from any ranking that returns all three. Precision@5 uses `min(K, candidate_count)`, therefore its denominator is three. The configured image/text retrieval limits are 100, also larger than the entire gallery. Candidate generation recall of 1.0 is consequently guaranteed here whenever those three candidates are eligible and returned; it does not establish scalable retrieval quality.

### Re-run metrics (synthetic validation only)

The evaluator was re-run with its default configured threshold (`0.70`) and returned successfully. There were 3 complete queries, 3 found candidates per query, and 9 labels (3 positive, 6 negative).

| Method | Precision | Recall | F1 | Accuracy | Confusion matrix (TP, FP, FN, TN) | Recall@1 | Recall@5 | Precision@5 | MRR |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| Text only | 0.000 | 0.000 | 0.000 | 0.667 | (0, 0, 3, 6) | 1.000 | 1.000 | 0.333 | 1.000 |
| Image only | 0.750 | 1.000 | 0.857 | 0.889 | (3, 1, 0, 5) | 1.000 | 1.000 | 0.333 | 1.000 |
| Hybrid exhaustive | 1.000 | 1.000 | 1.000 | 1.000 | (3, 0, 0, 6) | 1.000 | 1.000 | 0.333 | 1.000 |
| Production candidate union + hybrid rerank | 1.000 | 1.000 | 1.000 | 1.000 | (3, 0, 0, 6) | 1.000 | 1.000 | 0.333 | 1.000 |

Production candidate generation retrieved 3/3 relevant candidates; mean union size was 3. Image and text lists contained all three candidates, so there were no image-only or text-only candidates in this validation run. These figures are the observed outputs on this fixture and should not be generalized.

### Why text F1 is zero while text ranking looks perfect

At threshold `0.70`, all three positive text-only scores fell below threshold (approximately 0.652, 0.664, and 0.663). Thus text-only classification predicted no match: 3 false negatives and 6 true negatives, giving zero precision, recall, and F1 under the evaluator's zero-denominator convention. Its ranking still placed each positive first, so Recall@1, Recall@5, and MRR were 1.0. Recall@5 is especially uninformative with only three candidates.

Hybrid positives exceeded `0.70` while all six negatives did not. The generated category compatibility signal is present; location and date are missing in these report records, so location and date scores are zero. The perfect classification is thus a consequence of this small, separable, identity-derived fixture and the configured threshold, not evidence of general matching quality.

### Threshold handling

The run output reports `threshold_source = explicit_or_existing_default; not selected by this run`, threshold `0.70`, and no frozen threshold artifact version. Therefore these metrics **did not use a validation-selected frozen threshold**. They used the existing configured default for a validation-only diagnostic.

The evaluator source contains safeguards: threshold selection rejects any split other than validation; test evaluation requires a threshold artifact; frozen artifacts are checked against dataset version, split seed, matching configuration, and validation-label fingerprint. The safeguard implementation is covered by the existing threshold and production-evaluation tests. No threshold was selected or written during this audit, and runtime defaults remain unchanged. A three-query validation set would in any case be inadequate for a defensible threshold choice.

### Metric candidate-set behavior

The existing validator confirms complete labels for all found reports **within each grouped split**. Exhaustive ranking scores all three validation candidates per query. `evaluate_scored_pairs` computes ranking metrics from complete query lists; Recall@K/MRR average only over queries with relevant candidates, while Precision@K uses `min(K, candidates)` as its denominator. For production-pipeline evaluation, the evaluator tracks eligible candidates separately, counts unretrieved labeled candidates as negative threshold decisions, and uses the full relevant count as the ranking-recall denominator. This handling is consistent for this dataset. However, the tiny complete candidate universe and `K > gallery size` make its retrieval metrics weak evidence.

## Production alignment and data safety

- The evaluator checks for the exact cached MobileNet checkpoint and returns unavailable instead of downloading if it is absent. In this audit environment, the checkpoint was already cached and the production extractor loaded successfully on CPU.
- Embeddings used the production model ID `torchvision:mobilenet_v3_small:IMAGENET1K_V1:pil-rgb:resize224x224-bilinear-antialias:imagenet-mean-std:v1`, dimension 576. Image extraction uses the existing `get_image_extractor()` path and normalizes embeddings; provenance is checked before production-style retrieval.
- Production-pipeline evaluation calls the shared `retrieve_candidate_union`, `compute_text_scores`, `context_components`, and `score_candidate` functions used by the live matching service. It replays pair eligibility annotations because synthetic records are not live database rows.
- Image/text candidate limits were both 100. The image path used FAISS over the eligible split candidate vectors; the text path selected positive-scoring candidates; the union was reranked using the shared hybrid scorer and stable ordering.
- The reports include category but do not include `campus_location` or `report_datetime`. The audit run therefore did **not** exercise location or date relevance.
- The generator is an offline Pillow/NumPy script and does not import or call the application database. Project search found one SQLite file, `backend/findback_demo.sqlite3`; it was inspected read-only and contained zero rows in all tables, including `items`, `matches`, and `evaluation_pairs`. No external MySQL server was contacted. No database file was modified.

## Problems and severity

| Severity | Finding | Effect |
|---|---|---|
| **High** | Validation and test each contain only 3 identities and 3 found candidates/query; `K=5`, candidate limits=100. | Perfect Recall@5 and candidate recall are structurally easy and have little benchmark meaning. |
| **High** | Paired descriptions are generated from the same identity attributes using nearly parallel templates. | Text and hybrid evaluation can exploit generator-controlled lexical agreement absent from genuine user reports. |
| **High** | The reported evaluation uses default threshold 0.70, not a frozen validation-selected artifact. | Classification values are threshold-specific and are not a held-out test result. |
| **High** | Every image is a procedural drawing with a fixed identity template and scene transformations. | No evidence of performance on real photographs, occlusion, wear, viewpoint, or uncontrolled lighting. |
| **Medium** | MobileNet within-/between-identity score distributions overlap; nearest-other-image identity is correct for 37/100 only. | The image embedding does not reliably separate these similar same-category variants. |
| **Medium** | No report location/date fields. | Location/date ranking code is not tested by this fixture. |
| **Low** | Diagonal surface patterns spill into backgrounds in several images. | Adds rendering artifacts that models may learn as identity cues. |
| **Low** | No exact byte duplicates were found. | Positive: there is no trivial exact-file duplication across the 100 image files. |

## Suitability and next steps

**Suitable:** schema-validator regression, JSONL/image-path handling, split/leakage checks, image decode and embedding smoke tests, candidate-union execution, serialization, and end-to-end software plumbing with explicitly synthetic records.

**Not suitable:** model or threshold selection, claims about real-world retrieval, claims about actual physical-item identity recognition, or reliable comparisons of image/text/hybrid methods. The sample is too small, synthetic, template-correlated, and visually narrow.

Recommended next steps:

1. Keep synthetic v1 labeled and isolated; do not mix it into the production database or report its metrics as real-world results.
2. For an engineering-only synthetic successor, vary object design attributes within each category (shape proportions, closures, straps, ports, stitching, wear-like marks) while preserving those attributes across each identity's views. Clip surface patterns to the object mask to remove spill artifacts. This is a future generator improvement and was not performed in this audit.
3. Create substantially larger candidate galleries where `K` and production limits are below the gallery size, with a greater variety of same-category hard negatives.
4. Use independently authored/noisy descriptions and realistic missing-detail rates to reduce template leakage.
5. Add non-sensitive synthetic location/date fields only if testing those contextual paths is desired; keep their source labels explicit.
6. For meaningful benchmarking, collect consented genuine lost/found pairs with independent review, grouped physical identities, a sufficiently large validation set, and a separately held test set. Select/freeze thresholds using validation only; evaluate test labels once after configuration is frozen.

## Verification commands and outcome

From `backend/`:

```powershell
python -m pytest tests/test_ground_truth_dataset.py tests/test_retrieval_metrics.py tests/test_dataset_retrieval_evaluation.py tests/test_production_retrieval_evaluation.py -q
python scripts/validate_matching_dataset.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --require-splits
python scripts/check_collection_images.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --min-width 224 --min-height 224
python scripts/evaluate_matching_dataset.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --manifest ../data/ground_truth/synthetic_v1/manifest.json --split validation --allow-limited
```

Observed: **29 tests passed**; validator valid/evaluation-ready with no errors or warnings; all 100 images decoded; evaluator exited 0 and produced the synthetic-only results above. The existing dataset workspace remains below 100 MB (950,657 bytes at the previous generation report); this audit did not add files to it.
