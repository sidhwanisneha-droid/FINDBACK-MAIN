# FindBack 10-Object Pilot Workspace

This is a preparation workspace for the first ten-object collection. **No physical
objects, reports, labels, or photographs have been collected here.** The ten inventory
rows are collection slots with category suggestions only. They are not
`physical_object_id` values. Research approval is separate and is never granted by
the scripts.

## Existing schema and current workspace

The validator uses the versioned `findback-ground-truth-v1` schema in
`backend/app/ai/ground_truth_dataset.py`. It accepts one JSONL stream containing both
report and pair records. The pilot therefore uses one `records.jsonl`, rather than
separate `reports.jsonl` and `pairs.jsonl` files that the existing validation and
split scripts cannot consume directly.

Current workspace:

```text
data/ground_truth/pilot_v1/
  records.jsonl                       # empty; only approved genuine records go here
  images/                             # original consented files, kept local
  inventories/
    object_slots.csv                  # ten uncollected category suggestions
    image_inventory.csv               # header only
    collection_progress.csv           # ten blank progress rows
    pair_review.csv                   # header only; unresolved labels stay here
  validation/                         # reserved for human-reviewed outputs
```

Audit of implementation and templates: each report has a unique nonempty
`report_id`, `physical_object_id`, role exactly `lost` or `found`, `category`, `title`,
`description`, an `images` list, and `collection_provenance.source` plus ISO-8601
`collected_at`. The schema version must be `findback-ground-truth-v1`; all records
must share a nonempty `dataset_version`. Category/title/description keys are required
by the validator, although it permits empty title/description with a warning if both
are blank. This pilot checker requires meaningful title and description and a
nonempty category for review readiness.

Image entries require a globally unique `image_id` and a path relative to the supplied
image root; optional `capture_metadata` must be an object. The pilot checker requires
non-identifying `capture_metadata.source` and ISO-8601 `captured_at` for each image.
The existing schema validator checks path containment and existence (a missing file
is a warning there); the new local image checker reports missing, unsupported,
corrupt, undersized, and exact byte-duplicate files. It does not judge semantic photo
quality or visual near-duplicates.

Pair records require a unique `pair_id`, lost `query_report_id`, found
`candidate_report_id`, integer label `0` or `1`, label type `positive`,
`hard_negative`, or `ordinary_negative`, provenance (`method`, pseudonymous
`reviewer_ref`, ISO-8601 `reviewed_at`), and boolean `complete_candidate_set`.
Positive labels must connect reports with the same physical-object ID; negative labels
must connect different IDs. Optional `production_eligible` must be boolean when
present. Ambiguous is not a valid dataset label: keep uncertain/disputed pairs in
`inventories/pair_review.csv` until adjudicated, or exclude them.

The report template includes optional `report_datetime`, `campus_location`, and
`location_metadata`; the validator checks an optional date's ISO-8601 syntax and
requires `location_metadata` to be an object. `split` is optional during collection
and is assigned only by the grouped splitter. The existing command arguments are
verified below and in the scripts' `--help` output.

## Initialize a new workspace safely

The workspace at `data/ground_truth/pilot_v1` is already prepared. Do not rerun the
following initialization against it. For a fresh checkout, choose a new directory
name and stop if it exists; the commands copy only the empty/placeholder templates:

```powershell
$project = (Get-Location).Path
$pilot = Join-Path $project "data/ground_truth/pilot_v1"
if (Test-Path $pilot) { throw "Pilot directory exists; inspect it and never overwrite it." }
New-Item -ItemType Directory -Path (Join-Path $project "data/ground_truth") -Force | Out-Null
New-Item -ItemType Directory -Path "$pilot/images", "$pilot/inventories", "$pilot/validation" -Force | Out-Null
Copy-Item "docs/templates/ground_truth_collection/ground_truth.empty.jsonl" "$pilot/records.jsonl"
Copy-Item "docs/templates/ground_truth_collection/object_slots_10.template.csv" "$pilot/inventories/object_slots.csv"
Copy-Item "docs/templates/ground_truth_collection/image_inventory.template.csv" "$pilot/inventories/image_inventory.csv"
Copy-Item "docs/templates/ground_truth_collection/collection_progress_10.template.csv" "$pilot/inventories/collection_progress.csv"
Copy-Item "docs/templates/ground_truth_collection/pair_review.template.csv" "$pilot/inventories/pair_review.csv"
```

For the already-prepared directory, set paths from the project root and keep the
variables in the same PowerShell session:

```powershell
$project = (Get-Location).Path
$pilot = Join-Path $project "data/ground_truth/pilot_v1"
$records = Join-Path $pilot "records.jsonl"
$slots = Join-Path $pilot "inventories/object_slots.csv"
$pairReview = Join-Path $pilot "inventories/pair_review.csv"
if (!(Test-Path $records) -or !(Test-Path $slots)) { throw "Pilot workspace is incomplete." }
```

## Add a real report and its image references

First obtain permission, confirm the physical object's identity, and assign a stable
opaque object ID. Never use names, student IDs, contact information, or other personal
data in IDs, file names, paths, descriptions, or metadata.

Copy each original photo into a unique, local relative path without modifying or
overwriting the original. This command checks path-safe IDs, supported filename
extensions, source existence, and destination nonexistence:

```powershell
$objectId = Read-Host "Opaque verified physical-object ID"
$imageId = Read-Host "Globally unique opaque image ID"
$sourcePhoto = Read-Host "Path to the consented original photo"
if ($objectId -notmatch '^[A-Za-z0-9_-]+$' -or $imageId -notmatch '^[A-Za-z0-9_-]+$') { throw "Use opaque path-safe IDs." }
if (!(Test-Path -LiteralPath $sourcePhoto -PathType Leaf)) { throw "Source photo not found." }
$extension = [IO.Path]::GetExtension($sourcePhoto).ToLowerInvariant()
if ($extension -notin @('.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff')) { throw "Unsupported image extension." }
$relativeImagePath = "images/$objectId/$imageId$extension"
$destination = Join-Path (Join-Path (Join-Path $pilot "images") $objectId) "$imageId$extension"
if (Test-Path -LiteralPath $destination) { throw "Image destination exists; choose a new unique image ID." }
New-Item -ItemType Directory -Path (Split-Path $destination) -Force | Out-Null
Copy-Item -LiteralPath $sourcePhoto -Destination $destination
Write-Output "Record this relative image path: $relativeImagePath"
```

Capture two or three genuine distinct views per physical object, normally allocating
at least one different image to each report. The validator requires globally unique
image IDs and paths, so do not reference the same photo twice. For every report, copy
`report.template.json` to a new draft path, replace placeholders with the collected
report and image metadata, and include every image reference in that report's `images`
array. Include non-identifying `capture_metadata.source` and ISO-8601 `captured_at`.
Write one independent lost-style and one independent found-style description. Set the
slot's physical object ID only after identity verification and mark permission,
identity, privacy, and quality review fields as each check is completed.

Append reviewed JSON records to the **single combined** JSONL. The helper below
preserves UTF-8 without a BOM and refuses unresolved template placeholders; it does
not invent or validate the truth of the record:

```powershell
function Add-ReviewedPilotRecord([string]$DraftPath) {
    if (!(Test-Path -LiteralPath $records -PathType Leaf)) { throw "Pilot JSONL does not exist." }
    $record = Get-Content -LiteralPath $DraftPath -Raw | ConvertFrom-Json
    $line = ConvertTo-Json -InputObject $record -Depth 20 -Compress
    if ($line.Contains("REPLACE_")) { throw "Replace all template placeholders first." }
    [IO.File]::AppendAllText($records, $line + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
}
```

Create each draft from the appropriate report or pair template under a new filename,
edit it locally, review it, then run `Add-ReviewedPilotRecord $draft`. Make pair
`label` an unquoted integer and `complete_candidate_set` / `production_eligible`
unquoted JSON booleans. For ambiguous or pending pairs, record the review status in
`pair_review.csv` and do not append a pair row. For a positive pair, identity must be
confirmed by physical-object evidence; never use similarity scores or category as
label evidence.

`pair_review.csv` accepts `PENDING`, `AMBIGUOUS`, `DISPUTED`, `NEEDS_REVIEW`,
`APPROVED_POSITIVE`, `APPROVED_HARD_NEGATIVE`, `APPROVED_ORDINARY_NEGATIVE`, or
`EXCLUDED`. The first four are unresolved and prevent review readiness. An excluded
pair remains outside the labeled JSONL; do not force an ambiguous example into a
positive or negative class.

While collecting, keep `complete_candidate_set=false` for all pair rows. Only after
the candidate pool is frozen and every lost query is labeled against every found
candidate should those rows be marked true. With ten objects, one report of each role
per object, and a complete all-query/all-candidate grid, expect 20 report rows, 20–30
unique image references, 100 pair rows (10 positives and 90 negatives). These are
planning counts only, not collected data. Some negatives should be hard negatives;
others should be ordinary negatives.

## Incremental checks and validation commands

Run commands from the project root, then `Set-Location backend`. The image checker
uses Pillow, already present in this environment; no dependency installation is
needed. It checks referenced files locally only and never modifies them:

```powershell
Set-Location backend
python scripts/check_collection_images.py --dataset ../data/ground_truth/pilot_v1/records.jsonl --image-root ../data/ground_truth/pilot_v1
```

It verifies image references, safe relative paths, existence, supported extensions
and decoded formats, dimensions, corrupt files, and SHA-256 duplicate bytes. Exact
duplicates are flagged for human review. Different hashes are not proof that images
show different content, and no semantic image quality is claimed.

Run the schema validator to see exact errors and warnings. It is read-only and checks
schema fields, roles, labels, references, common PII signals, provenance dates, and
image path containment. For incremental status, use the pilot checker, which
distinguishes incomplete collection from malformed records:

```powershell
python scripts/validate_matching_dataset.py --dataset ../data/ground_truth/pilot_v1/records.jsonl --image-root ../data/ground_truth/pilot_v1
python scripts/check_pilot_collection.py --dataset ../data/ground_truth/pilot_v1/records.jsonl --image-root ../data/ground_truth/pilot_v1 --object-slots ../data/ground_truth/pilot_v1/inventories/object_slots.csv --pair-review ../data/ground_truth/pilot_v1/inventories/pair_review.csv --expected-objects 10
```

The validator prints JSON `errors`, `warnings`, and counts. To display just errors in
PowerShell:

```powershell
$validationJson = python scripts/validate_matching_dataset.py --dataset ../data/ground_truth/pilot_v1/records.jsonl --image-root ../data/ground_truth/pilot_v1 | Out-String
$validationExit = $LASTEXITCODE
$validation = $validationJson | ConvertFrom-Json
$validation.errors | Format-List
Write-Output "validator exit code: $validationExit"
```

The pilot checker reports missing slots/objects, lost/found reports, descriptions,
categories, image counts and image provenance, report provenance, all current
lost/found pair edges, incomplete candidate-set flags, ambiguous/pending reviews,
invalid references, and tracker issues. Exit status is `2` while collection is
incomplete, `1` for invalid records or tracker structure, and `0` only when complete
and review-ready. Research approval is always `NOT_GRANTED_BY_THIS_TOOL`; a person
must perform and record separate review. Schema validity alone is not approval.

Do not run `split_matching_dataset.py` or ML evaluation on an incomplete pilot. Even
when collection becomes review-ready, ten objects are a process-validation pilot,
not a basis for strong performance claims. Keep the test split untouched and obtain
separate human/research approval before any later split/evaluation work. The splitter
and evaluator commands remain documented in
`GROUND_TRUTH_DATA_COLLECTION_GUIDE.md` for a future approved dataset.

## Privacy and manual work remaining

Obtain permission before photographing or using belongings. Avoid faces, student
IDs, contact information, documents, and identifying EXIF metadata. Keep originals
private and do not upload images to external services. The local tools do not infer
consent, verify identity, judge description independence, assess semantic image
quality, or approve research. Those steps, as well as collecting the actual ten
objects, writing reports, and reviewing labels, remain manual.
