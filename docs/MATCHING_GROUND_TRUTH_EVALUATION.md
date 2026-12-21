# FindBack ground-truth and retrieval evaluation

## Status

No genuine labelled dataset is bundled. The demo database has no evaluation pairs.
The scripts create no examples and calculate no performance claims in the absence of
human-labelled input. Test fixtures are synthetic software fixtures only.

## Dataset identities and JSONL schema

The schema identifier is `findback-ground-truth-v1`. Every JSONL record carries that
`schema_version` and one shared `dataset_version`. A file contains two record types:

- **Report record:** stable `report_id`, stable `physical_object_id`, `role` (`lost` or
  `found`), `category` (nullable), `title`, `description`, `images`, optional
  `report_datetime` and coarse `campus_location` or `location_metadata`, and required
  `collection_provenance` (`source`, ISO-8601 `collected_at`). A report is not the
  physical object: several reports may refer to the same object.
- **Image entry:** stable globally unique `image_id`, dataset-relative `path`, and
  optional `capture_metadata`. An image is distinct from a report; one report can
  include multiple images and one physical object can appear in multiple reports.
- **Pair record:** stable `pair_id`, `query_report_id` (lost) and
  `candidate_report_id` (found), integer `label`, `label_type`, `label_provenance`,
  and `complete_candidate_set`. The query identifier defines the retrieval query; the
  candidate report identifiers define its known candidate pool.

Pair labels are explicit: `1` with type `positive`, or `0` with type `hard_negative`
or `ordinary_negative`. Positive labels require equal physical object IDs; negative
labels require different IDs. Every pair must state labeling method, ISO-8601 review
time and a pseudonymous reviewer reference. Similar text or images are never grounds
for a positive label by themselves. Ambiguous or disputed pairs should be withheld
until adjudicated rather than forced into either class.

Each query/candidate pair should also include `production_eligible` (boolean). It is a
de-identified annotation of the production filters for that query: the candidate is an
opposing-role report, active (not RESOLVED), and owned by a different account from the
query report. The dataset does not store account IDs. A pair with `false` stays in the
ground-truth archive but is outside that query's production candidate pool. Missing
eligibility annotations permit exhaustive text/image analysis but disqualify that
query from production-pipeline candidate-recall evaluation.

Do not put student names, email, phone, student numbers, addresses, credentials, or
contact details in records. Reviewer references must be pseudonymous. The validator
rejects common personal-data field names and email-like text, and warns about
phone-like strings; human privacy review is still required for free text and images.
Use consented/approved collection sources and record that provenance without putting
participant identities into the dataset.

Image paths must be relative to a separately supplied controlled image root. Absolute
paths, Windows drive paths, traversal components, and paths resolving outside that
root (including symlinks) are rejected. The dataset JSONL references images; it does
not embed images or accept arbitrary runtime filesystem paths.

## Validation and annotation workflow

1. Assign a stable opaque physical-object ID only after an authorized person confirms
   object identity; do not derive it from similarity scores.
2. Give each report and image its own stable opaque ID. Remove personal data from
   text and image metadata before adding records.
3. Label lost/found pairs using physical-item evidence. Record positive, hard-negative,
   or ordinary-negative provenance. Exclude ambiguous pairs pending review.
4. Mark `complete_candidate_set=true` only when every found report in the eventual
   split candidate pool for that lost query has an explicit pair label. Incomplete
   pair samples remain useful for pair classification, but are excluded from ranking
   metrics.
5. Validate before splitting. The validator reports errors and warnings without
   changing source records:

```powershell
cd backend
python scripts/validate_matching_dataset.py --dataset data/ground_truth.jsonl --image-root data/images
```

Validation checks required fields, unique IDs and pairs, pair/object label consistency,
references, image containment/existence, date/provenance formats, split leakage,
candidate completeness, and common PII indicators. Missing files are warnings so text
evaluation can still be considered; image evaluation counts and reports failed images.

## Leakage-resistant split assignment

The splitter deterministically shuffles sorted physical-object IDs with the required
seed and assigns all reports/images for each object to exactly one split. Default
fractions are 70% train, 15% validation, and 15% test; when there are at least six
objects, it reserves at least two objects for each split. A negative pair whose two
objects land in different splits is excluded and counted in the manifest. This
prevents a pair from connecting train, validation, and test object groups.

The derived JSONL and adjacent manifest are written to new paths; the source is not
modified. The manifest records schema/dataset version, seed, fractions, object-count
assignment hash, excluded cross-split pairs, validation counts, and readiness limits.
Small or label-imbalanced splits are marked not ready. `--allow-limited` enables
exploratory diagnostics only and does not make the data statistically sufficient.

```powershell
python scripts/split_matching_dataset.py --dataset data/ground_truth.jsonl --image-root data/images --output data/ground_truth.split.jsonl --seed 2026
```

The validation and test splits must contain genuine positive and negative labels for
classification metrics. Tune thresholds on validation only, freeze the chosen value,
then run the test report once for final evaluation.

## Retrieval evaluation

Run from `backend/`; the split manifest is discovered from the JSONL filename unless
`--manifest` is supplied:

```powershell
python scripts/evaluate_matching_dataset.py --dataset data/ground_truth.split.jsonl --image-root data/images --select-validation-threshold --threshold-output data/validation-threshold.json
python scripts/evaluate_matching_dataset.py --dataset data/ground_truth.split.jsonl --image-root data/images --threshold-config data/validation-threshold.json --k 5
```

The second command reports validation and test separately at the same frozen
validation-selected threshold. The evaluator reports dataset and
split versions/seed, timestamp, scorer version/configuration, embedding provenance,
hybrid weights/threshold, query/candidate/relevant counts, and image failures/excluded
queries. It ranks the full found-report candidate pool in each split with exact scores;
this is an exhaustive scorer-ranking evaluation, not a production latency or truncated
FAISS top-100 benchmark.

The output now contains two distinct modes for each split:

- `methods` is the exhaustive scorer-ranking result described above.
- `production_pipeline` replays the production candidate generation and hybrid rerank.

Production candidate generation in `MatchingService.process_new_item` filters to the
opposing report type, excludes RESOLVED reports and excludes the same reporter. It
scores text against all eligible reports, retrieves compatible normalized embeddings
with CPU FAISS `IndexFlatIP` up to `IMAGE_CANDIDATE_LIMIT` (default 100), takes the
positive-score TF-IDF top list up to `TEXT_CANDIDATE_LIMIT` (default 100), unions and
deduplicates IDs, then computes exact image cosine and contextual components for every
union member. The final hybrid order is score descending with a stable ID tie break.
The image/text limits, union, positive-text filtering, and tie ordering are implemented
in `app/ai/candidate_retrieval.py` and called by both live matching and this evaluator.
The hybrid score and context calculations also share the production helpers.

Because the dataset omits account identities/status history for privacy, complete
query/candidate pair labels must carry `production_eligible`. Without it, that query is
explicitly skipped for production-pipeline recall. Candidate Recall@K is computed by
taking the first K image results and first K text results and measuring relevant
objects in their deduplicated union; its candidate budget can therefore be up to 2K.
The full-union candidate recall is reported separately, with total relevant eligible
candidates, retrieved/missed relevant candidates, candidate pool size, image-only,
text-only and duplicate counts. Final pipeline ranking uses only retrieved union
candidates; its Recall@1/5 denominator includes every relevant eligible candidate,
including those missed during generation. MRR assigns reciprocal rank zero when the
retriever missed all relevant items. Precision@K divides by `min(K, retrieved_count)`.

Production currently stores one image per report. If the dataset contains multiple
images, production-pipeline evaluation uses the first listed image only; exhaustive
image evaluation still takes the maximum pairwise image similarity. This difference is
reported by design and avoids silently changing production semantics.

Per-query latency uses `time.perf_counter()` and reports mean, p50, and p95 for image
retrieval (including compatible vector preparation and FAISS), text retrieval (TF-IDF
scoring and top-list selection), hybrid union scoring/sort, and total retrieval
pipeline. It excludes one-time dataset MobileNet embedding extraction and external
database/file IO. These are offline local timing observations, not production latency
claims.

### Validation-only threshold selection

Threshold selection maximizes micro F1 on complete, explicitly labelled, production-
eligible validation pairs only. Ineligible candidates and incomplete validation
queries cannot contribute. Ties prefer higher precision, then a higher threshold. The
command writes an artifact containing the selected threshold, dataset version, split
seed, validation label fingerprint, scorer/embedding provenance, weights, and retrieval
limits. It does not modify application defaults.

```powershell
python scripts/evaluate_matching_dataset.py --dataset data/ground_truth.split.jsonl --image-root data/images --select-validation-threshold --threshold-output data/validation-threshold.json
```

Test evaluation requires this validation artifact; the evaluator checks the source
split, dataset version, seed, validation-label fingerprint, and matching configuration.
The test command does not accept a threshold override:

```powershell
python scripts/evaluate_matching_dataset.py --dataset data/ground_truth.split.jsonl --image-root data/images --split test --threshold-config data/validation-threshold.json
```

Using `--split both` with the frozen artifact reports the validation and test metrics at
the same selected threshold. There is no test-threshold tuner, and production's
configured match threshold remains unchanged.

Methods:

- **Text:** Phase 1B fixed hashed TF-IDF similarity using the production pair scorer.
- **Image:** exact cosine for pinned MobileNetV3-Small embeddings. The evaluator only
  uses weights already cached locally and does not download model weights. If weights
  are unavailable, image metrics are explicitly unavailable; no other same-dimension
  feature space is substituted.
- **Hybrid:** the existing production `score_candidate` formula and configured image,
  text, location, date, and category contributions. Production weights and threshold
  are unchanged. Missing signals contribute zero as in the live scorer.

Classification Precision, Recall, F1, accuracy and confusion matrix use all explicitly
labelled pairs in the selected split (micro TP/FP/FN/TN counts) and are shown only when
both labels exist. Ranking results use only complete query candidate sets. Recall@1 and
Recall@5 are macro averages of hits divided by relevant candidates, over queries with
at least one relevant candidate. Precision@K is a macro average of hits divided by
`min(K, candidate_count)` across complete queries, including queries without relevant
items. MRR is the macro reciprocal rank of the first relevant item over queries with
at least one relevant item. Denominators are included in output; zero-positive query
counts are reported separately.

Error analysis lists false positives/negatives, relevant items below K, hard negatives
in the top K, queries without relevant candidates, and incomplete queries. Hybrid error
rows include component scores. Only opaque dataset report IDs are emitted, never user
account data.

## Limitations and readiness

No real metrics can be reported until an approved, de-identified dataset has been
collected and reviewed. The existing demo SQLite file has no labelled pairs. Small
object groups, cross-split negative-pair exclusions, missing images, incomplete
candidate labels, or one-class splits can make metrics unavailable or exploratory.
Image extraction may also be unavailable if the exact pretrained weights are not
already cached. The evaluator does not tune thresholds or weights; validation and test
must remain separated by the generated object split.

Before making performance claims: collect genuine pairs with hard negatives, obtain
independent label review, validate image rights and privacy, ensure each query's full
split candidate pool is labelled for ranking, generate a seeded split, inspect the
manifest/limitations, tune only on validation, and preserve the untouched test report.
