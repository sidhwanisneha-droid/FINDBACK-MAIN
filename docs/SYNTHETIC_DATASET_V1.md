# FindBack Synthetic Dataset v1

## Purpose and limits

This dataset is a compact, procedurally generated **software fixture** for checking
FindBack's schema, image handling, grouped splitting, and retrieval tooling. It is
not evidence of real-world matching quality. It contains no real lost/found reports,
physical belongings, users, or photographs.

The images are **synthetic**: Pillow draws all pixels from category-specific shapes,
colors, patterns, and scene backgrounds. This differs from **augmented** data, where
transformations are applied to a source photograph, and from **genuine** photographs
of actual objects. Rotation, scale, perspective-like warps, blur, lighting, and
noise here create procedural variations; they do not represent independent real
camera viewpoints.

## Layout and schema

The isolated output is `data/ground_truth/synthetic_v1/`:

- `images/`: 100 JPEG files, 224 × 224, quality 78.
- `records.jsonl`: existing `findback-ground-truth-v1` report and pair records.
- `manifest.json`: grouped split manifest and synthetic generation metadata.
- `README.md`: workspace-specific quick reference.
- `generation_report.json`: actual generated counts, validation status, and workspace
  size in bytes.

There are 20 stable physical IDs (two per category: backpack, bottle, wallet, laptop,
book, handbag, suitcase, umbrella, headphones, and lunchbox), each with five image
records. Image metadata includes `image_id`, `image_path`, `physical_object_id`,
`category`, `image_source`, `variation_type`, `split`, and `generation_seed`; the
existing schema's `path` field is also retained. IDs and seeds are deterministic for
a given generator seed. The fixed timestamp in provenance exists only to satisfy the
current schema and is not a collection date.

Two explicitly `SYNTHETIC` text descriptions are generated per identity. Pair labels
are derived from equal or unequal generator-assigned physical IDs; same-ID pairs are
positive, same-category different-ID pairs are hard negatives, and other different-ID
pairs are ordinary negatives. These are not human annotations. The generated full
candidate labels are restricted by the existing object-grouped splitter to pairs
whose endpoints share a split. No identity crosses train, validation, or test.

## Generate and validate

Run from the project root, using the already installed Pillow and NumPy:

```powershell
python backend/scripts/generate_synthetic_dataset.py --seed 2026
Set-Location backend
python scripts/validate_matching_dataset.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --require-splits
python scripts/check_collection_images.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --min-width 224 --min-height 224
```

Generation checks available space and a conservative pre-write estimate, caps each
image at 512 KiB, monitors the complete workspace, stops at 90 MiB, and refuses to
overwrite an existing output directory. It does not delete files, download assets,
load pretrained weights, or create embedding caches. A second copy must use a
separate `--output` path and still remains subject to the storage limits.

The script uses the existing `split_dataset` and `validate_dataset` implementation;
it does not weaken their rules. For 20 identities the current splitter is expected
to assign 14/3/3 objects, but the generated manifest is authoritative. If a future
schema or splitter change makes the result not evaluation-ready, the generator
reports that state rather than bypassing validation.

## Supported retrieval evaluation

The existing combined evaluator can run on the validation split:

```powershell
Set-Location backend
python scripts/evaluate_matching_dataset.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --manifest ../data/ground_truth/synthetic_v1/manifest.json --split validation --allow-limited
```

It can compare the existing text, image, hybrid, and production-style retrieval
paths where their prerequisites are available. Image evaluation may be unavailable
if the exact compatible MobileNet checkpoint is not already cached; the evaluator
must not download it. No production model, score, weight, or threshold is changed.
Any output is synthetic-fixture-only. The available objects and descriptions are
too small and stylized to support a real-world performance claim. The held-out test
split is not used for threshold selection or the validation smoke evaluation.

## Reproducibility and verification

The seed defaults to `2026`; override with `--seed`. Image rendering uses deterministic
per-object/per-view seeds. The test suite checks image counts and decoding, metadata,
identity labels, split isolation, repeatable rendering, missing and duplicate paths,
compatibility with the unmodified validator, disk preflight, and refusal to overwrite.
The generated `generation_report.json` contains measured byte usage; do not infer
storage from estimated sizes.
