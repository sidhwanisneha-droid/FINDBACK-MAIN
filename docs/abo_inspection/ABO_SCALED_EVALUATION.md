# ABO scaled benchmark — blocked evaluation status

## Status

**NOT BUILT / NOT EVALUATED.** The requested 1,000-identity image benchmark cannot be constructed in the current environment because the full ABO image mapping is unavailable locally and the official S3 host did not resolve during this run. No image downloads were attempted, no scaled dataset directory was created, and no metrics or labels were generated. This avoids guessing image paths from image IDs.

## Phase 1 inspection evidence

- Existing `data/external_benchmarks/abo_v1/` remains unchanged. It contains 20 product identities and 40 catalogue images, and its full workspace measured **1,201,676 bytes** before/after this inspection.
- Existing ABO listing metadata is available at `locally extracted ABO listings metadata (not included in this repository)`: 16 compressed shards totaling **87,437,341 bytes** (about 83.4 MiB). A read-only streaming pass found **147,702 listing rows and unique `(item_id, domain_name)` keys**. **137,940** records contained at least two distinct image IDs. The listing text fields are JSON arrays of localized values and require careful flattening for any future text protocol.
- `the expected local ABO image mapping file (not present during this audit)` is **not present** locally. There is no local full image archive available to resolve additional image IDs.
- The unchanged v1 manifest records an earlier successful HEAD for the official mapping object: HTTP 200, 6,430,535 bytes, `text/csv`, byte ranges supported. In this Phase 8 run, `Invoke-WebRequest -Method Head` failed with **“No such host is known. (amazon-berkeley-objects.s3.amazonaws.com:443)”**. The web fetch tool also reported the mapping URL inaccessible. The prior manifest’s HEAD result is historical evidence, not a current download or reachability check.
- The machine reported about 115.4 GB free on C:, so the 500 MB cap is not presently constrained by available disk space. The blocker is mapping/network access. The prior 40-image v1 subset totaled 371,180 image bytes (about 9.3 KB/image); a simple 2,000-image extrapolation is about 18.6 MB, but this is only a rough estimate and cannot guarantee the scaled cap without per-object size checks.

## Evaluation protocol decisions

No query/gallery splits were emitted. No image retrieval, embedding, classification or ranking metrics were computed. Accordingly there are no scaled `metrics.json`, `per_query_results.csv`, `confusion_matrix.csv`, or `evaluation_config.json` files; creating zero-filled metric files would incorrectly suggest an experiment ran.

The existing evaluator at `backend/scripts/evaluate_abo_benchmark.py` is the reuse point for image extraction, FAISS retrieval, production text scoring, candidate union and hybrid scoring. The existing 20-product evaluation in `docs/abo_inspection/ABO_RETRIEVAL_EVALUATION.md` is an exploratory **catalogue metadata retrieval** baseline, not a campus lost-and-found benchmark. Its text protocol partitions fields from a shared catalogue listing; scaling it would retain that limitation. No natural user descriptions should be inferred from catalogue fields.

For a future run, a defensible but limited text task could be explicitly labelled catalogue-field retrieval: query from one subset of listing fields and gallery from disjoint fields on the same listing, documenting multilingual/localized values and exact overlap checks. This would not represent independently authored lost/found reports. If such a protocol is not accepted as meaningful, report text-only and hybrid as **NOT EVALUATED** while still reporting image retrieval.

## Safe next step

Run in an environment where the official mapping host is reachable, first repeat HEAD and record status, length and range support. Download only the 6.4 MB mapping file if its current length and free space remain acceptable; stream-join image IDs from a deterministic, category-diverse 1,000-product selection, and HEAD-check/downscale-budget each `images/small/{path}` object before fetching. Stop before creating `abo_scaled_v1` if mapping or image URLs remain inaccessible. Reuse cached MobileNet weights only. Preserve `abo_v1` and all source files.

## Verification

The Phase 8 listing scan used Python standard-library `gzip`, `json` and `pathlib`; it did not modify source metadata. The existing `abo_v1` workspace was not written. Focused ABO evaluator tests and the complete backend suite are reported in the implementation response for this run. No visual inspection or live ML evaluation was performed.

## URL validation and scaled-build attempt (2026-12-21)

**Status: BLOCKED BEFORE CONSTRUCTION.** This addendum preserves the earlier status above and records a later preflight. The separate recovery audit at `ABO_MAPPING_RECOVERY_AUDIT.md` verified 20 exact local-ID-to-mirror-row joins and one browser image open. In this run, a lightweight PowerShell `Invoke-WebRequest -Method Head` was attempted against that same mapped small-image URL:

`https://amazon-berkeley-objects.s3.amazonaws.com/images/small/3f/3fe96bf2.jpg`

The command failed before receiving an HTTP response with `System.Net.Http.HttpRequestException: No such host is known. (amazon-berkeley-objects.s3.amazonaws.com:443)`. Thus no status code, content type, content length, redirect chain, or image-vs-HTML response could be established by this HTTP path. Browser open success and command-line DNS failure are inconsistent access evidence. They do not support a reliable 100-URL accessibility estimate, so URL validation stopped rather than attempting to download any benchmark image.

The scaled workspace `data/external_benchmarks/abo_scaled_v1/` was not created. The existing `abo_v1` and its evaluation files were not changed. No new 100-ID URL sample was probed, no scaled identity/image counts exist, and no scaled image storage size exists. The prior 17.7 MiB extrapolation from `abo_v1` remains only a rough estimate, not a verified 500 MB budget. No scaled model extraction or evaluation ran; therefore Precision@1/5, Recall@K, MRR, mAP, ROC-AUC, PR-AUC, F1, and confusion-matrix counts are unavailable. Existing `abo_v1` metrics remain separate and are not new scaled results.

Machine-readable status artifacts were written under `docs/abo_inspection/` only. They explicitly mark evaluation as not run and contain no fabricated query rows or confusion-matrix counts. This is an environment/network blocker, not evidence that the image URLs themselves are invalid: one browser request previously succeeded while command-line DNS did not resolve the host.
