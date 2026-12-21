# ABO v1 External Retrieval Evaluation

**ABO EXTERNAL CATALOGUE PRODUCT-RETRIEVAL BENCHMARK — EXPLORATORY, 20 IDENTITIES.**
This is not genuine lost-and-found evaluation and does not measure matching of real physical belongings.

## Dataset and verification

The benchmark used `data/external_benchmarks/abo_v1/`: 20 unique product identities keyed by `(item_id, domain_name)`, with two distinct mapped catalogue JPEGs per identity. Dataset validation checked record/manifest counts, safe relative paths, recorded byte counts and SHA-256 values, decoded JPEG format and dimensions, source URL/mapping-path consistency, unique image IDs and unique image-content hashes. All 40 images passed; the dataset has 20 identities with at least two usable images.

The catalog-image workspace measured 435,826 bytes at evaluation start, below the 100 MiB cap. The already cached production MobileNetV3-Small checkpoint was used; no model or package was downloaded or installed. No database was opened for writing. No production settings, `synthetic_v1`, or `real_world_v1` were changed.

## Query/gallery design

The experiment used exactly one query image and the other image as the sole gallery representative for each identity. Identities were sorted by `(item_id, domain_name)`; with seed 17, the query image index is `(17 + zero_based_sorted_ordinal) % 2`. The opposite image is the gallery image. Thus each query has exactly one relevant gallery identity and 19 non-matching gallery identities. The same 20 queries and 20 gallery candidates were used for image-only, text-only, and hybrid scoring. No query and gallery pair used the same image ID, and all 40 image IDs were unique.

The labels mean “same catalog listing identity” versus “different selected catalog listing identity.” They are software-derived product identity labels, not independently reviewed physical-object labels.

## Text protocol

The production `findback-hash-tfidf-v1` scorer was used. To avoid making the query and gallery text identical copies of one whole listing, query text was built from `item_name` and `color`; gallery text used `product_type`, `brand`, `material`, `item_keywords`, and `product_description` when present. The values still come from the same catalog record; this is **catalog-metadata retrieval**, not a simulation of independently written lost/found descriptions.

Among the 20 selected identities, `item_name`, `product_type`, `brand`, and `item_keywords` were populated for all 20; `color` was missing for 4, `material` for 14, and `product_description` for 16. Blank fields contributed no text. No translations or generated descriptions were added.

## Production scoring and threshold

- Image embeddings use the production MobileNetV3-Small `IMAGENET1K_V1` 576-dimensional normalized feature vectors. Image-only similarity is the production clamped cosine score.
- Text-only scores use `compute_text_scores` and the fixed production hashed text feature space.
- Hybrid scores call production `context_components` and `score_candidate`; weights are image 0.70, text 0.30, context 0.10, category 0.05. Category compatibility is sourced from `product_type`.
- Campus location and lost/found dates do not exist in ABO records; their production context components are zero. They were not fabricated.
- The configured threshold was **0.70**. It was read from current settings and left unchanged. No threshold selection or tuning was run on these results.
- The production candidate-union helper was also used. With all 20 image vectors present and active top-list limits of 100, it returned all 20 gallery candidates for every query. Candidate recall was 20/20 (1.0). Across all query pools, 399 candidates appeared in both lists and one appeared only in the image list; none appeared only in the text list.

All three metric evaluations rank the full identical 20-candidate gallery using their respective scores. Ties sort by descending score and then the serialized `(item_id, domain_name)` identity key. Classification uses the 0.70 threshold; ROC and precision-recall curves use continuous scores.

## Classification metrics at threshold 0.70

Each method scored 400 query/candidate pairs: 20 positives and 380 negatives. Confusion matrix cells below use TP, FP, FN, TN; the CSV provides explicit actual/predicted labels.

| Metric | Image | Text | Hybrid |
|---|---:|---:|---:|
| TP | 8 | 0 | 3 |
| FP | 30 | 0 | 5 |
| FN | 12 | 20 | 17 |
| TN | 350 | 380 | 375 |
| Accuracy | 0.895000 | 0.950000 | 0.945000 |
| Precision | 0.210526 | 0.000000 | 0.375000 |
| Recall / sensitivity | 0.400000 | 0.000000 | 0.150000 |
| F1 | 0.275862 | 0.000000 | 0.214286 |
| Specificity | 0.921053 | 1.000000 | 0.986842 |
| FPR | 0.078947 | 0.000000 | 0.013158 |
| FNR | 0.600000 | 1.000000 | 0.850000 |
| Negative predictive value | 0.966851 | 0.950000 | 0.956633 |
| Balanced accuracy | 0.660526 | 0.500000 | 0.568421 |
| MCC | 0.238637 | 0.000000 | 0.213029 |

Text accuracy of 0.95 is driven by 380 negative pairs; at this threshold it predicted no positive matches. This is why accuracy alone is misleading for this 1:19 pair imbalance.

## Continuous-score and ranking metrics

| Metric | Image | Text | Hybrid |
|---|---:|---:|---:|
| ROC-AUC | 0.808947 | 0.915000 | 0.938947 |
| Average Precision | 0.189172 | 0.475002 | 0.378109 |
| Trapezoidal PR-AUC | 0.170228 | 0.464500 | 0.362103 |
| Precision@1 | 0.150000 | 0.600000 | 0.600000 |
| Precision@5 | 0.140000 | 0.190000 | 0.190000 |
| Recall@1 | 0.150000 | 0.600000 | 0.600000 |
| Recall@5 | 0.700000 | 0.950000 | 0.950000 |
| MRR | 0.425080 | 0.750379 | 0.771667 |

Average Precision is the step-wise sum of precision weighted by recall increments; PR-AUC is trapezoidal integration over the grouped-score PR curve. They are reported separately because they are not interchangeable. `Precision@5` divides hits by the five returned positions; with one relevant product per query, it equals the number of queries whose positive appears in the top five divided by 100 total top-five positions.

The text and hybrid methods placed the positive at rank 1 for 12/20 queries and in the top five for 19/20. Image-only placed it at rank 1 for 3/20 and in the top five for 14/20. At threshold 0.70, text still has zero true positives, illustrating that its ranking quality and configured-threshold decisions differ.

## Error analysis and visual observations

`per_query_results.csv` contains one row per query and method, with query identity/image, correct gallery identity/image, positive score, positive rank, threshold decision, false-positive identities, and the top five identities/scores. Top-five score records retain all hybrid component values for inspection.

Image-ranking false positives most often involved visually similar travel/catalog shapes: **BACKPACK** candidates confused with other BACKPACK products, and black laptop/carrying cases confused with SUITCASE or HANDBAG products. A contact sheet of five highest image top-1 errors was inspected: red and blue backpack variants had similar silhouettes; several spiral notebooks shared a near-identical product layout; black laptop/travel cases had similar rectangular forms; and leather phone-wallet cases shared a similar fold-over shape. These are visual similarities among catalogue photos, not identity confusion between independently photographed physical objects.

Text/hybrid top-1 mistakes included OFFICE_PRODUCTS notebook variants, where titles and catalogue language overlap, as well as same-category phone-wallet case and headphone products. Product category is too coarse to distinguish different products within the same category. These examples and scores can be reproduced from the CSV and records.

## Reproducibility and output

Run from `backend` (with dependencies already installed and the exact MobileNet checkpoint already cached):

```powershell
python scripts/evaluate_abo_benchmark.py
```

The script refuses to download model weights and refuses to overwrite existing evaluation result files. It uses seed 17 and the configured threshold/weights without changing them. Machine-readable outputs are:

- `data/external_benchmarks/abo_v1/evaluation/metrics.json`
- `data/external_benchmarks/abo_v1/evaluation/per_query_results.csv`
- `data/external_benchmarks/abo_v1/evaluation/confusion_matrix.csv`
- `data/external_benchmarks/abo_v1/evaluation/evaluation_config.json`

## Limitations

This experiment has only 20 product identities and one positive per query. The product identities were selected by metadata/image availability and campus relevance, not sampled from a deployment distribution. Multiple images are catalog assets, not independent views of the same physical object. The text protocol remains derived from catalogue metadata. ABO marketplace/domain duplication and product families can create unusually close negatives. No location/date signals exist. No confidence interval, threshold tuning, production database flow, or real-world campus test was performed. Results are exploratory and must not be presented as FindBack lost-and-found performance.
