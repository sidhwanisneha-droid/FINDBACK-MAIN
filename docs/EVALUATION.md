# Evaluation Protocol and Existing Evidence

## Evidence sources and permitted interpretation

| Source | Evidence | Interpretation |
|---|---|---|
| `data/ground_truth/synthetic_v1` | 20 procedural object identities, 100 JPEGs, grouped train/validation/test | Small synthetic pipeline fixture only; not genuine photographs or campus performance. |
| `data/external_benchmarks/abo_v1` | 20 `(item_id, domain_name)` catalogue identities, 40 catalogue images, exhaustive 20×20 pairs | Exploratory product-catalogue retrieval. Catalogue views are not verified views of separate lost/found physical instances. No held-out test split. |
| `data/experiments/abo_visual_retrieval_v1` | 20,000 embedded ABO shard rows and nearest-neighbor examples | Unlabelled engineering experiment. Accuracy metrics are not supported. |
| `data/ground_truth/real_world_v1` and pilot workspace | Empty genuine collection and planning material | No genuine campus benchmark exists. |

The detailed existing result tables and provenance are in [`FINAL_ML_EVALUATION_REPORT.md`](FINAL_ML_EVALUATION_REPORT.md). Values below reproduce existing artifacts and are not new experiment results.

## Synthetic validation/test evidence

The synthetic split assigns all images/reports of an object to one split (14 train, 3 validation, 3 test objects). A threshold of 0.73 was selected from nine validation pairs only, then frozen for the nine test pairs. Test confusion counts were image TN=4/FP=2/FN=0/TP=3, text TN=6/FP=0/FN=3/TP=0, hybrid TN=6/FP=0/FN=0/TP=3. All three methods ranked the three positives first in this tiny complete candidate pool. These are fixture-level results with three test identities, not a stable estimate. Text can rank positives first while thresholded recall is zero because the hybrid-selected threshold is not a text-specific threshold.

## ABO v1 exploratory results

The complete catalogue comparison has 400 pairs: 20 positives and 380 negatives. At the historical 0.70 threshold, image/text/hybrid F1 values are approximately 0.276/0/0.214. MRR values are approximately 0.425/0.750/0.772. The small MRR difference does not show that hybrid is superior. The split is not held out; catalogue text is not independently authored lost/found text. Full metrics and confusion counts are in the report and `data/final_ml_evaluation_v1/`.

## 20,000-image engineering run

There are no verified identity labels, so the run reports embeddings, index behavior, nearest neighbors, and timing only. Its reported 5.4 ms mean search time is for calls against a **prebuilt** FAISS index, not end-to-end production latency; production currently builds the index during a search call. Do not cite this timing as end-to-end application performance.

## Reproducibility and constraints

Evaluation code and machine-readable artifacts are retained under `backend/scripts`, `backend/app/ai`, and `data`. Grouped splits and frozen validation threshold artifacts prevent object leakage and test-label threshold selection in the synthetic workflow. Results depend on the recorded dataset, preprocessing, model provenance, candidate protocol, threshold, and candidate-set completeness.

No genuine campus performance claim is currently supportable. For meaningful evaluation, collect consented real lost/found reports, independently reviewed identity labels, and object-grouped train/validation/test splits. Keep the final test set untouched during threshold/configuration selection.
