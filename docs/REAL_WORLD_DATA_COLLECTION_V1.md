# FindBack Real-World Data Collection v1

## Purpose and approval boundary

This workflow prepares a controlled workspace for collecting genuine camera photographs
and independently authored lost/found reports about physical belongings. It does not
generate photographs, reports, identity labels, or evaluation results. The workspace
starts empty. Its 30 category rows are planning slots only. A syntactically valid
collection, or a grouped split created by the helper, is **not research approval**.
Research use requires separate human, institutional, and data-governance approval.

The data format remains the existing `findback-ground-truth-v1` combined JSONL schema
implemented in `backend/app/ai/ground_truth_dataset.py`. Inventory CSVs are workflow
trackers, not a competing evaluation schema. Reports and pairs enter `records.jsonl`
only through reviewed workflow functions. Source photos are copied once into the
controlled `images/` directory; originals are not altered.

## Workspace and storage

Default workspace: `data/ground_truth/real_world_v1/`.

- `images/`: initially empty except for a zero-byte `.gitkeep`.
- `records.jsonl`: initially zero bytes.
- `manifest.json`: targets and explicit zero counts; approval false.
- `collection_inventory.csv`: 30 category-planning slots, no registered objects.
- `annotation_progress.csv`: 30 empty progress rows.
- `image_inventory.csv`: header only.
- `pair_review.csv`: header only.
- `README.md`: workspace state and pointer to this guide.

The complete workspace cap is 100 MiB. Initialization checks free disk space first.
Each input photo is limited to 10 MiB; each photo copy and tracker/data write checks
the aggregate cap. Exact duplicates are rejected before copying. Existing destinations
are never overwritten. Do not put exports, backups, caches, or model artifacts in
this workspace.

Initialize once (the command refuses an existing destination):

```powershell
python backend/scripts/real_world_collection.py init
```

Check collection progress without writing:

```powershell
python backend/scripts/real_world_collection.py check
```

## Collection targets and identity assignment

The initial target is 30 physical objects, with slots for 6–8 categories: backpack,
bottle, wallet, laptop, book, handbag, headphones, and keys. The exact per-category
slot counts are recorded in `manifest.json`. Aim for 4–6 genuine photographs per
object, approximately 120–180 photos total.

Only a collector who has physically inspected an object and obtained permission may
assign its stable opaque ID, for example `BAG_001`, `BOTTLE_001`, or `WALLET_001`.
Do not derive identity from image similarity, filenames from people, account data,
or model output. `register_object` records the ID but leaves its identity status
`PENDING`. A different pseudonymous reviewer must record `VERIFIED`, `REJECTED`, or
`NEEDS_REVIEW` with a physical evidence method and timestamp. Similarity scores alone
are not identity evidence.

Use pseudonymous references such as `collector-03` or `reviewer-07`; do not enter
names, email, phone, student IDs, or contact information in IDs, paths, metadata,
reports, or CSV notes. Keep any real-person-to-reference key separate, encrypted,
and access-controlled under the approved protocol.

## Photography guide

Use natural photographs from a camera or phone of the same actual object assigned to
the physical ID. Do not use synthetic drawings, generated images, internet product
images, stock photos, screenshots, collages, or augmented copies as genuine evidence.
Do not apply filters or transformations to create extra “views.”

Capture 4–6 meaningfully different views per object where feasible:

1. Front view showing overall shape and color.
2. Side view showing thickness, seams, ports, closures, or straps.
3. Back view, including wear or identifying construction details.
4. Close-up of a distinguishing but non-sensitive feature.
5. Optional additional angle or distance with a different background.
6. Optional scene/context view that still clearly shows the item.

Vary background, lighting, and distance naturally. Avoid repeated shots that differ
only by a tiny camera movement or file encoding. Keep all views assigned to that same
object identity. Record coarse angle, lighting, and background values in the inventory;
never record GPS or personal/device metadata.

Before collection, obtain explicit permission from the owner or authorized custodian.
Do not photograph people or faces, IDs, financial documents, screens containing
personal data, keys that expose access codes, sensitive personal belongings, or
anything without permission. Review each photo for visible personal information.
The ingestion helper rejects GPS and common owner/device/serial EXIF fields; remove
such metadata from a consented working copy before ingest. Do not erase or modify the
source original in place.

## Register and ingest

`real_world_collection.py` provides `register_object`, `review_identity`, and
`ingest_genuine_photo` for script or Python use. Ingestion requires an existing
registered object, pseudonymous collector reference, permission and genuine-camera
attestations, ISO-8601 capture time, a supported decodable image at least 224×224,
no GPS or sensitive EXIF fields, and a file no larger than 10 MiB. It records a
SHA-256 checksum and safe relative path. A camera-origin attestation is a human
claim; software cannot prove where pixels came from.

Each image must be assigned to one report only because the existing schema requires
globally unique image IDs and file paths. Use enough distinct views to provide images
to both reports. The image inventory begins with quality and privacy status pending.
An independent reviewer should use `review_image` after inspecting readability,
privacy, exact duplicates, and near duplicates. Similar-looking images are **not**
automatically rejected. Near-duplicate review is a human decision.

## Reports and annotation

For each physical object, collect one lost-item report and one found-item report.
The reports must be independently written, ideally by different writers who have
not seen each other's text. Natural wording can differ. Do not copy text or merely
replace a few synonyms. A category, color, or similar appearance does not establish
physical identity. Do not invent a report to complete a pair.

`add_genuine_report` requires distinct registered images and writes all verification
statuses as `PENDING`, regardless of supplied status arguments. A separate reviewer
uses `review_report` to verify report origin, identity link, and description quality.
The reviewer must differ from the report writer. Keep exact identifying details
limited where disclosure could expose ownership or create a privacy risk.

For positive pairs, independent reviewers must confirm the same physical object from
collection evidence. For hard negatives, verify different objects that are plausibly
confusable; ordinary negatives connect different objects with unrelated attributes.
Record reviewer pseudonym, evidence method, and date. `review_pair` stores an
unresolved status in `pair_review.csv` without writing any label. Only an approved
positive/hard-negative/ordinary-negative status with a binary label writes a schema
pair record. A pending decision can later be updated to an approved state. Disputed
or ambiguous pairs remain out of `records.jsonl` until resolved. Mark candidate sets
complete only after the candidate pool is frozen and every current found candidate
has an approved label for that query.

## Progress and readiness

The checker reports object registration, identity verification, genuine photo count,
photos per identity, missing required views, reports/descriptions/provenance, pair
coverage, image validation, privacy/quality review status, invalid references, and
storage. Its state is one of:

- `EMPTY`: no registered objects, reports, images, or labels.
- `IN_PROGRESS`: collection exists but required evidence/reviews are missing.
- `COMPLETE_REVIEW_READY`: configured collection gates are satisfied.
- `NOT_APPROVED_FOR_EVALUATION`: split-related state is present with unresolved
  requirements.

Even `COMPLETE_REVIEW_READY` means only that automated structural and recorded review
gates are complete. The checker always returns evaluation approval false and research
approval `NOT_GRANTED_BY_THIS_TOOL`. A human must make the separate approval decision.
The existing image checker verifies supported formats, decoding, minimum dimensions,
safe paths, missing files, SHA-256 duplicates, and checksum consistency. It cannot
prove camera origin, object identity, consent, visual usefulness, or absence of all
personal data. Exact hashes are checked automatically; possible near duplicates require
visual human review.

## Grouped split preparation

The `split` command refuses incomplete or unreviewed collections, then calls the
existing `split_dataset` implementation. All reports and images for a physical ID
stay together, and cross-split pair rows are excluded. The derived dataset and
manifest use a new output path and are checked against the workspace storage cap.
No split is created by initialization or collection progress checks. A grouped split
does not grant research approval, and the tool does not change production matching
logic, weights, thresholds, or evaluation code.

```powershell
python backend/scripts/real_world_collection.py split `
  --output data/ground_truth/real_world_v1/validation/records.seed2026.jsonl `
  --seed 2026
```

## Limitations and manual work

The software cannot verify consent, genuine camera provenance, identity truth,
independent writing, or researcher qualifications. Those remain human tasks and must
be recorded. The initial 30-object workspace contains no genuine photographs, objects,
reports, or labels. Completing collection requires authorized participants/collectors,
independent reviewers, and approved privacy/research governance. Thirty objects are
still a pilot; larger, diverse, independently reviewed train/validation/test data will
be required for meaningful benchmarking. Do not describe any synthetic or incomplete
pilot metrics as real-world performance.
