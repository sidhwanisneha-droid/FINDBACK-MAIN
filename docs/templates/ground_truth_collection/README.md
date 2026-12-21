# Ground-truth collection templates

These files are templates only; they contain no collected FindBack records or
photographs. `ground_truth.empty.jsonl` is intentionally zero bytes. The two JSON
record templates contain `REPLACE_...` placeholders and are not valid dataset rows
until carefully replaced. Never copy a placeholder line into the genuine dataset.

The field names mirror `findback-ground-truth-v1` in
`backend/app/ai/ground_truth_dataset.py`. Use opaque IDs, one dataset version, relative
image paths, and the required collection and label provenance. `production_eligible`
is optional in the backward-compatible schema but should be present for every pair
when evaluating production candidate retrieval. `split` is assigned later by the
grouped splitter, not by collection annotators.
For the ten-object pilot, each image's optional-schema `capture_metadata` should also
include a non-identifying `source` and ISO-8601 `captured_at`; the pilot readiness
checker requires those collection-provenance details.

The generic CSV files are header-only trackers. `object_slots_10.template.csv` and
`collection_progress_10.template.csv` contain ten suggested collection slots. These
are collection-task IDs, not physical object IDs or collected objects. Do not put
participant identities or contact details in trackers. Keep any identity crosswalk
separately under restricted access.

See [the complete collection guide](../../GROUND_TRUTH_DATA_COLLECTION_GUIDE.md) for
the capture, labeling, review, privacy, validation, split, and evaluation workflow.
