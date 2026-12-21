# FindBack Ground-Truth Data Collection Guide

This guide prepares a pilot retrieval dataset of approximately 100 distinct physical
campus objects. It describes collection and review only. No objects, reports, labels,
or images are supplied here. Keep the genuine dataset separate from the templates in
`docs/templates/ground_truth_collection/`.

The prepared first-stage ten-object workspace and its incremental image/completeness
checks are documented in [`GROUND_TRUTH_PILOT_V1_GUIDE.md`](GROUND_TRUTH_PILOT_V1_GUIDE.md).
That pilot uses the same schema and is not a separate data format.

## 1. Reuse the existing schema

Use `findback-ground-truth-v1` from
`backend/app/ai/ground_truth_dataset.py`; do not introduce a second format. The JSONL
file contains one JSON object per line, with these record kinds:

- **Report:** `record_type`, `schema_version`, `dataset_version`, `report_id`,
  `physical_object_id`, `role` (`lost` or `found`), `category`, `title`,
  `description`, `images` (a list, which may be empty), and
  `collection_provenance` with `source` and ISO-8601 `collected_at`. Optional fields
  include `report_datetime`, `campus_location` or `location_metadata`, and `split`.
- **Image entry:** globally unique `image_id`, a dataset-root-relative `path`, and
  optional object-valued `capture_metadata`. Paths must remain under the image root.
- **Pair:** `record_type`, schema and dataset versions, unique `pair_id`,
  `query_report_id` (lost) and `candidate_report_id` (found), integer `label` (0 or
  1), `label_type`, `label_provenance` (`method`, pseudonymous `reviewer_ref`,
  ISO-8601 `reviewed_at`), and boolean `complete_candidate_set`. Add boolean
  `production_eligible` when production-pipeline evaluation is planned. Pair `split`
  is assigned by the splitter; do not assign it manually.

All records in one dataset use the same dataset version. Positive labels require both
reports to use the same `physical_object_id` and `label_type="positive"`. Negative
labels require different object IDs and either `hard_negative` or
`ordinary_negative`. Every pair must reference an existing lost report and found
report. Do not add private account IDs or identities to determine production
eligibility; use a separately access-controlled review process and store only the
resulting boolean.

The files named `*.template.json` contain obvious `REPLACE_...` placeholders and are
not valid collected records. `ground_truth.empty.jsonl` is deliberately zero bytes.
Never concatenate placeholder templates into a dataset. The inventory CSV files are
header-only. Start a new genuine JSONL file at a unique path after collection begins;
never overwrite an existing dataset.

## 2. Choose varied objects

Aim for about 100 unique physical items, balanced across familiar campus categories:
water bottles, bags, earphones, headphones, notebooks, books, chargers, keys,
stationery, and other everyday objects. Vary brands, colors, materials, shapes,
wear, size, and distinctive features. Include both visually distinctive and ordinary
items. Avoid a collection made only of unusual, easy-to-match examples.

Include similar-looking but separately verified objects as hard negatives: for
example, two plain black bottles or two similar backpacks. Include ordinary negatives
from unrelated categories too. Do not select objects or labels based on model scores.
The collection target is 100 physical objects, not 100 report rows: the intended
minimum is one lost-style and one found-style report per object (about 200 reports).

Obtain the object's owner's permission before using the item or its photographs.
Record only non-identifying consent/source notes in `collection_provenance`. Do not
put names or contact details in the dataset.

## 3. Photo protocol

Capture two or three original photographs per physical object. Use distinct angles;
vary background and lighting where practical. Keep the object identity consistent
across its lost-style and found-style reports. Assign every image to one report only:
the validator requires globally unique image IDs and rejects duplicate paths. Where
possible, use at least one distinct photograph for each report and allocate a third
view to either report. Do not use the same file twice as if it were independent
evidence.

Keep untouched originals in the controlled image directory. Avoid filters, cutouts,
composites, or unnecessary edits. Store each image using a unique relative path, for
example `images/<opaque-object-id>/<opaque-image-id>.jpg`; do not put participant
names in paths. `capture_metadata` may describe a coarse angle, lighting, or
background, but must not include device owner details or GPS/EXIF identifying data.
Inspect and remove sensitive EXIF metadata from working copies while preserving the
original privately if required by the collection protocol. Do not collect faces,
phone numbers, email addresses, student IDs, personal documents, or private belongings
without permission. Do not use stock or generated images as real evidence.

The existing validator checks image path containment and repeated paths, but does not
reliably detect visually near-duplicate files. Review duplicates manually (file
hashes can identify exact copies; visual review is needed for near-copies).

## 4. Write reports independently

For each object, prepare one lost-style and one found-style report. Have separate
writers create them independently where practical, without showing one writer the
other description. Preserve true identifying attributes but do not expose every
distinctive detail in both reports. Avoid turning one sentence into a synonym swap or
making positives artificially obvious.

Example wording only (not a dataset record):

- Lost-style: “I misplaced my silver stainless-steel flask.”
- Found-style: “A metallic water bottle was found near the library.”

These can describe the same object despite vocabulary differences. A shared category
or similar appearance alone does not prove shared identity. Labels must come from
verified physical-object identity, not wording or image similarity.

## 5. Label pairs from verified identity

For a complete ranking dataset, label every lost query against every found report in
the source pool. With 100 objects and one report of each role per object, this is
about 10,000 pair rows: 100 positives and 9,900 negatives. This full pair grid allows
the splitter to remove cross-split negative edges while retaining complete
within-split candidate sets. If full coverage is unavailable, mark every pair for a
query `complete_candidate_set=false`; do not claim complete ranking labels.

- **Positive:** same verified object ID; label `1`, type `positive`.
- **Hard negative:** different verified object IDs that look alike or have similar
  descriptions; label `0`, type `hard_negative`.
- **Ordinary negative:** different verified object IDs with unrelated appearance or
  description; label `0`, type `ordinary_negative`.

Record a pseudonymous reviewer reference, the evidence/review method, and review time.
Resolve disagreements through a second review where possible. Exclude ambiguous or
disputed examples from the labeled dataset until adjudicated; never infer a label from
similarity scores. `production_eligible` is query/candidate-specific and should be
true only when that candidate would pass production's opposing-role, active-report,
and different-reporter filters. False means it remains a ground-truth pair but is not
in that query's production candidate pool. If this cannot be established safely,
leave the field out; production-pipeline evaluation will explicitly skip affected
queries.

## 6. Collection templates and progress

Use the header-only inventory templates to track opaque object IDs, category, consent
review, report/image IDs, image quality, and labeling status. Keep any separate
identity-to-object-ID key encrypted and access controlled; it does not belong in the
dataset or these templates. Use the label review checklist before release.

The quality checklist is a human review gate, not an automatic approval. Schema
validation can catch structure, references, common PII patterns, and some path
problems; it cannot establish consent, object identity, description independence,
image usefulness, or correct labels.

## 7. Prepare, validate, split, and evaluate

Run commands from the project root in PowerShell. Create a unique directory for each
collection run; stop if the proposed run directory or output files already exist.
These commands create the directory structure only. Copy the empty JSONL template to
a new dataset file, then add genuine records and place consented original images under
the image root.

```powershell
$projectRoot = (Get-Location).Path
$run = Join-Path $projectRoot "data/ground_truth_pilot_100_2026-12-18"
if (Test-Path $run) { throw "Collection run already exists; choose a new unique path." }
New-Item -ItemType Directory -Path "$run/images" -Force | Out-Null
New-Item -ItemType File -Path "$run/ground_truth.jsonl" | Out-Null
$dataset = Join-Path $run "ground_truth.jsonl"
```

Do not overwrite the empty dataset file when initializing it. Append one UTF-8 JSON
object per line after records are reviewed. `dataset_version` and schema version must
be supplied on every report and pair; the pair grid can be generated only after stable
report IDs and identity-based labels are reviewed.

For each approved record, copy the corresponding JSON template to a new working file,
replace every placeholder with reviewed values, and append it from PowerShell. This
helper refuses unresolved placeholders and writes UTF-8 without a BOM, which keeps
the JSONL readable by the Python validator:

```powershell
function Add-ReviewedRecord([string]$RecordPath) {
    if (-not (Test-Path -LiteralPath $dataset -PathType Leaf)) {
        throw "Dataset file does not exist; initialize the new collection file first."
    }
    $record = Get-Content -LiteralPath $RecordPath -Raw | ConvertFrom-Json
    $line = ConvertTo-Json -InputObject $record -Depth 20 -Compress
    if ($line.Contains("REPLACE_")) { throw "Unresolved template placeholder: $RecordPath" }
    [System.IO.File]::AppendAllText(
        $dataset,
        $line + [Environment]::NewLine,
        [System.Text.UTF8Encoding]::new($false)
    )
}
```

Example for a report draft (repeat with a new filename for each report and pair):

```powershell
$draft = Join-Path $run "reviewed-record-001.json"
if (Test-Path $draft) { throw "Draft already exists; choose a new unique filename." }
Copy-Item "docs/templates/ground_truth_collection/report.template.json" $draft
notepad $draft
# After replacing placeholders, saving, and human review:
Add-ReviewedRecord $draft
```

Call `Add-ReviewedRecord` only after a human has checked the report/pair and its IDs.
Make sure `label` is a JSON integer and the boolean fields are JSON booleans (not
quoted strings). Keep the working record files outside the final JSONL; they are
collection worksheets, not separate dataset records.

Validate without split fields first. The validator is read-only; a valid result does
not itself approve data quality:

```powershell
Set-Location backend
python scripts/validate_matching_dataset.py --dataset $dataset --image-root $run
```

Review all errors and warnings, correct the source dataset without replacing it, and
rerun validation. Once reviewers approve the dataset, generate a new derived split
file. Choose a fresh output filename if it already exists; the script refuses to use
the input path as its output but can write to an existing different output path.

```powershell
$splitDataset = Join-Path $run "ground_truth.split.seed2026.jsonl"
$splitManifest = "${splitDataset}.manifest.json"
if ((Test-Path $splitDataset) -or (Test-Path $splitManifest)) { throw "Split output already exists; choose a new unique filename." }
python scripts/split_matching_dataset.py --dataset $dataset --image-root $run --output $splitDataset --seed 2026 --train 0.70 --validation 0.15 --test 0.15
```

The splitter groups by `physical_object_id`, so every report and image for an object
stays in one split. Actual object counts can differ from 70/15/15 because assignment
is at the object level and the implementation reserves at least two objects per split
when there are at least six. It also excludes negative pairs whose objects land in
different splits. Review the printed manifest path, object counts, excluded-pair
count, and limitations. Then validate the derived data with split requirements:

```powershell
python scripts/validate_matching_dataset.py --dataset $splitDataset --image-root $run --require-splits
```

The manifest is adjacent to the split JSONL at
`ground_truth.split.seed2026.jsonl.manifest.json`. The evaluator verifies its object
assignment hash. Do not inspect or tune against test results during collection or
threshold development. After sufficient genuine labels and human review, select a
threshold on validation and run the frozen test evaluation:

```powershell
$thresholdArtifact = Join-Path $run "validation-threshold.json"
if (Test-Path $thresholdArtifact) { throw "Threshold artifact already exists; choose a new unique filename." }
python scripts/evaluate_matching_dataset.py --dataset $splitDataset --image-root $run --select-validation-threshold --threshold-output $thresholdArtifact
python scripts/evaluate_matching_dataset.py --dataset $splitDataset --image-root $run --split test --threshold-config $thresholdArtifact
```

The evaluator may report unavailable metrics when a split is small, labels are
imbalanced, candidate sets are incomplete, or compatible local MobileNet weights are
not cached. It never downloads weights. Do not report pilot performance until these
limitations and the test report have been reviewed.

## 8. Before release checklist

- [ ] Approximately 100 distinct physical objects are represented; counts use
  verified object IDs, not report or image counts.
- [ ] Each included object has a lost-style and found-style report.
- [ ] Descriptions were written independently and are not synonym-swapped.
- [ ] Each object has two or three readable, useful, distinct-view photographs.
- [ ] Images are originals, unique by path, and manually checked for exact/near copies.
- [ ] Similar-looking/detailed hard negatives and ordinary negatives are included.
- [ ] Every object, report, image, and pair ID is stable and correctly referenced.
- [ ] Every report has category/title/description fields and source/date provenance.
- [ ] Every pair has an identity-grounded label, type, reviewer provenance, and a
  reviewed timestamp; ambiguous pairs are excluded or adjudicated.
- [ ] Candidate-set completeness is true only for exhaustive labels in that query's
  source candidate pool.
- [ ] Production eligibility is verified per query/candidate pair or intentionally
  omitted with the expected evaluation limitation.
- [ ] Consent and privacy review passed for objects, photos, text, metadata, and
  image paths; no identifying details remain.
- [ ] No records or images are missing; image paths resolve within the controlled root.
- [ ] Dataset schema validation passes and all warnings have human dispositions.
- [ ] Grouped split manifest and object assignment hash are preserved and reviewed.
- [ ] The test split is held untouched until final evaluation.

## Current collection status

This toolkit does not include collected objects, labels, or photographs. The pilot
collection and all human consent, identity verification, annotation, privacy review,
and adjudication work remain to be done.
