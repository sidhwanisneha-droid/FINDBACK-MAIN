# Final FindBack ML evaluation report

## Executive result

No larger genuine lost/found labelled benchmark was recovered. The manually downloaded 20,000-image ABO shard has no product identity field and **0 of 20,000** image IDs joined to local ABO listing references. The local complete `images.csv.gz` mapping is absent. `real_world_v1` and `pilot_v1` contain zero report records. No labels were fabricated.

Two smaller, separate evidence sources remain:

1. `synthetic_v1`: a valid object-grouped synthetic software fixture with 20 generated identities, 40 reports, and 100 generated images. It supports a small, explicitly synthetic validation/test pipeline check. It is not real-world evidence.
2. `abo_v1`: 20 verified catalogue product identities `(item_id, domain_name)`, 40 catalogue images, and 400 exhaustive labelled query-candidate pairs. Its saved results are exploratory catalogue retrieval over all 20 identities together, without an independent test split.

The completed 20,000-image MobileNet/FAISS run is kept separate as an **unlabelled engineering experiment**. It reports throughput and nearest-neighbor examples only.

## Data audit and provenance

| Source | Identities / objects | Images | Labels and permitted interpretation |
|---|---:|---:|---|
| `real_world_v1` | 0 registered objects | 0 genuine photos | Empty collection workspace; not evaluable |
| `pilot_v1` | 0 report records | 0 record images | Collection planning templates only |
| `synthetic_v1` | 20 generated physical-object IDs | 100 generated JPEGs | Generator-derived identity labels; software-fixture evaluation only |
| `abo_v1` | 20 product identities | 40 catalogue images | Product-catalogue identity labels; not lost/found identity or physical-instance views |
| `train-00000.parquet` | 0 verified product identities joined | 20,000 embedded image rows | Unlabelled visual engineering only |

The synthetic grouped split validator passed and verified its object-assignment hash. Every object and its reports/images remain in one split:

| Split | Objects | Reports | Images | Pair labels |
|---|---:|---:|---:|---:|
| Train | 14 | 28 | 70 | 196 |
| Validation | 3 | 6 | 15 | 9 (3 positive, 6 negative) |
| Test | 3 | 6 | 15 | 9 (3 positive, 6 negative) |

The 186 cross-split synthetic pairs are excluded by construction. Validation and test each have three complete lost-query × found-candidate pools. These counts are too small for stable estimates.

The ABO catalogue benchmark was validated by the existing evaluator: 20 identities, 20 queries, 20 gallery candidates per query, one known same-identity positive and 19 negatives per query (400 pairs total). Candidate sets were complete. The metadata text protocol uses disjoint field groups from the same product listing; it is not independently written lost/found text. This is catalogue retrieval only.

The first Parquet shard has 20,000 unique image IDs. The recorded full local listing-reference join found 0 overlapping IDs and 0 product identities. Its image IDs/paths use a different form from the listing metadata references. No mapping was guessed. See [ABO shard audit](abo_inspection/ABO_PARQUET_SHARD_00000_AUDIT.md).

## Evaluation protocol

### Synthetic validation and test

The existing `evaluate_matching_dataset.py` implementation was reused for exhaustive image, text, hybrid, and production-style candidate-union scoring. It calls the production text scorer, image similarity helper, context components, hybrid formula, candidate-union helper, and metric functions. The MobileNet checkpoint was cached; the CPU extractor was reused. No production source, weights, threshold, or database was changed.

The threshold selector maximized **micro F1** on the nine validation production-hybrid pairs, with ties resolved by precision and then higher threshold. It selected **0.73**. The frozen artifact records split seed, scorer configuration, and a hash of validation pair labels. The evaluator verified the artifact and configuration before computing test metrics. No test scores or labels were provided to threshold selection. For bounded processing, fixed pretrained MobileNet vectors for validation and test images were prepared together without labels; test scoring occurred after threshold selection and artifact verification.

The selected threshold is an evaluation artifact only. The runtime production threshold remains **0.70**, with existing weights unchanged (image 0.70, text 0.30, context 0.10, category 0.05). The same frozen hybrid-selected threshold is used for all three synthetic classification views; image-only and text-only thresholds were not separately tuned. Ranking metrics do not depend on the threshold.

### Existing ABO v1 results

The existing saved evaluator result was reused, not rerun. It uses the configured production threshold 0.70 and a complete 20-candidate gallery per query. It does **not** have validation/test separation and did not select a threshold. These values are exploratory and must not be described as held-out performance.

ABO mAP is recoverable from saved per-query ranks: every query has exactly one relevant identity and a complete ranking, therefore per-query AP is `1 / correct_candidate_rank`. The mean equals the evaluator’s saved MRR for all three methods. This mAP derivation was checked against the saved MRR values.

### Unlabelled 20,000-image experiment

The existing MobileNet/FAISS embeddings and index were reused as recorded artifacts; the full 20,000-image embedding run was not repeated. That experiment has no verified identity labels and is excluded from all accuracy metrics.

## Synthetic v1: frozen-threshold test results

There are only 9 test pairs (3 relevant and 6 non-relevant) from three generated identities. The test candidate pool is complete. Classification metrics use the validation-selected threshold of 0.73. Ranking uses the complete three-candidate pool per query; at K=5 or 10 the denominator is `min(K, candidate_count)`, so Precision@5 and Precision@10 are over all three candidates.

| Method | TN | FP | FN | TP | Accuracy | Precision | Recall | F1 | Specificity | FPR | FNR | ROC-AUC | PR-AUC / AP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Image | 4 | 2 | 0 | 3 | 0.778 | 0.600 | 1.000 | 0.750 | 0.667 | 0.333 | 0.000 | 1.000 | 1.000 |
| Text | 6 | 0 | 3 | 0 | 0.667 | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 | 1.000 | 1.000 | 1.000 |
| Hybrid | 6 | 0 | 0 | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 | 1.000 | 1.000 |

| Method | P@1 | P@5 | P@10 | R@1 | R@5 | R@10 | MRR | mAP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Image | 1.000 | 0.333 | 0.333 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Text | 1.000 | 0.333 | 0.333 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Hybrid | 1.000 | 0.333 | 0.333 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |

Text’s ranking metrics and AUC are perfect while its thresholded recall is zero: its relevant item ranks first, but all text scores fall below the hybrid-selected 0.73 threshold. This illustrates why a shared hybrid operating threshold is not a text-only threshold calibration.

The production-style union retrieved all 3 relevant candidates (candidate recall 1.0), with 9/9 candidates in the complete pool and no misses. The hybrid production-pipeline confusion matrix matched exhaustive hybrid scoring. Reported per-query pipeline timing is in `resource_usage.json`/`metrics.json`; only three queries were timed, so it is not a stable latency estimate.

**Interpretation:** the perfect synthetic hybrid result is a software/fixture result on three test objects, not a real-world estimate. The generated data and labels are controlled and may be unusually separable. Do not use these values as a showcase accuracy claim.

## ABO v1: existing exploratory results

Threshold: 0.70 (historical production default; no threshold selection). Counts are on 400 exhaustive catalogue pairs, 20 positive and 380 negative.

| Method | TN | FP | FN | TP | Accuracy | Precision | Recall | F1 | Specificity | FPR | FNR | ROC-AUC | PR-AUC | Average precision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Image | 350 | 30 | 12 | 8 | 0.895 | 0.211 | 0.400 | 0.276 | 0.921 | 0.079 | 0.600 | 0.809 | 0.170 | 0.189 |
| Text | 380 | 0 | 20 | 0 | 0.950 | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 | 1.000 | 0.915 | 0.464 | 0.475 |
| Hybrid | 375 | 5 | 17 | 3 | 0.945 | 0.375 | 0.150 | 0.214 | 0.987 | 0.013 | 0.850 | 0.939 | 0.362 | 0.378 |

| Method | P@1 | P@5 | P@10 | R@1 | R@5 | R@10 | MRR | mAP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Image | 0.150 | 0.140 | 0.085 | 0.150 | 0.700 | 0.850 | 0.425 | 0.425 |
| Text | 0.600 | 0.190 | 0.095 | 0.600 | 0.950 | 0.950 | 0.750 | 0.750 |
| Hybrid | 0.600 | 0.190 | 0.100 | 0.600 | 0.950 | 1.000 | 0.772 | 0.772 |

Saved confusion counts were reconciled against the saved per-query positive/false-positive rows. Accuracy, precision, recall, and F1 were recomputed from those counts and matched. The separate retrieval metrics were taken from the existing evaluator output. Small sample size and catalogue-derived field overlap limit interpretation.

## Runtime, resources, and integrity checks

- CPU-only; final synthetic scoring limited PyTorch to two CPU threads.
- Cached MobileNet weights used; no package/model/data downloads.
- Synthetic validation/test image extraction: 30 fixture images, about 0.334 seconds. Peak process RSS sampled during final evaluation: about 470 MB.
- Existing 20,000-image experiment was not rerun; its workspace is about 95.35 MB.
- New consolidated evaluation outputs, including the runner, total **1,029,639 bytes**; below the 500 MiB cap. C: had about 114.7 GB free at final verification.
- Existing `abo_v1` workspace remains 1,201,676 bytes.
- Synthetic validator passed: 20 objects, 40 reports, 100 images, no validation errors/warnings, grouped assignment hash valid.
- Existing ABO evaluator validator passed: 20 identities and 40 images.
- Confusion-matrix totals were checked (9 pairs per synthetic test method; 400 pairs per ABO method). Precision, recall, F1, accuracy, specificity, FPR, and FNR were recomputed from counts. ABO mAP derivation matched MRR.
- Focused test suite: **64 passed**.

## Remaining blockers and reliability

There is still no genuine campus lost/found evaluation set. `real_world_v1` and `pilot_v1` are empty. The 20,000-row shard cannot be paired with listing identities using available local metadata. The only catalogue benchmark has 20 identities and no held-out split. The synthetic test has only three identities and nine pairs. These limits prevent scientifically reliable claims about real FindBack accuracy, generalization, calibrated thresholds, or deployment performance.

The final experimental comparison is therefore:

- **Synthetic test:** technically complete, properly grouped, validation threshold frozen; extremely small and synthetic.
- **ABO v1:** complete exploratory catalogue ranking with exact identity labels; no independent test split.
- **20,000-image shard:** embedding/index engineering only; no identity labels and no accuracy metrics.
- **Real-world FindBack:** not evaluable until genuine, consented lost/found pairs are collected and independently labelled.

## Machine-readable artifacts

All final output artifacts are under `data/final_ml_evaluation_v1/`:

- `dataset_audit.json`
- `dataset_manifest.json`
- `evaluation_config.json`
- `metrics.json`
- `confusion_matrices.csv`
- `per_query_results.csv`
- `threshold_selection.json`
- `synthetic_validation_results.json`
- `resource_usage.json`
- `run_final_evaluation.py`

`per_query_results.csv` contains every test candidate × method row for synthetic exhaustive test scoring (27 rows), plus the existing 60 ABO query-level positive summaries. The ABO full 400-pair confusion and ranking statistics are represented in `metrics.json`; the existing ABO per-query artifact remains unchanged.
