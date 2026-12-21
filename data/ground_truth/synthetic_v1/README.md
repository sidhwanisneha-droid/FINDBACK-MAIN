# FindBack Synthetic Dataset v1

This directory contains a **procedurally generated synthetic software fixture**.
It does not contain genuine photographs of belongings, real lost/found reports, or
human-verified labels. Its synthetic identity labels are derived from generator IDs.
It must not be used to claim real-world retrieval accuracy.

## Contents and identity labels

- `images/`: 100 locally rendered 224×224 JPEG scenes.
- `records.jsonl`: existing `findback-ground-truth-v1` report and pair records.
- `manifest.json`: existing object-group split manifest plus generator metadata.
- `generation_report.json`: counts, validation status, and measured workspace size.

The dataset has 20 stable physical-object IDs, five unique image files
per ID, and two synthetic descriptions per ID (lost-style and found-style). Positive
labels mean the generator assigned the same physical-object ID; different IDs produce
hard negatives within category and ordinary negatives across categories. These are
software labels, not claims about physical objects or people. Reports explicitly
mark their text as synthetic. Five images are split across the two reports without
duplicating a file. Image-level `split` always matches its physical object's report.

## Synthetic versus other image types

- **Synthetic:** every pixel in these scenes is drawn procedurally with Pillow; there
  is no source photograph.
- **Augmented:** transformations applied to an existing source photograph. That is
  not what this dataset contains.
- **Genuine:** photographs of actual belongings. None are included here.

Scenes vary color/pattern identity, category-specific geometry, backgrounds, lighting,
rotation, scale, small perspective-like warps, positioning, mild blur, and noise.
Those changes do not represent independent real-world camera viewpoints.

## Generation and safety

From the project root:

```powershell
python backend/scripts/generate_synthetic_dataset.py --seed 2026
```

The generator uses installed Pillow and NumPy only. It downloads no assets or model
weights, creates no embeddings/cache, checks free disk space before writing, enforces
a 90 MiB early-stop threshold and a 1 GiB hard limit, validates every output image,
and refuses to overwrite an existing output directory. To generate another copy,
choose a new `--output` path; never point it at this directory.

## Validation

From the project root:

```powershell
Set-Location backend
python scripts/validate_matching_dataset.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --require-splits
```

The generator uses the existing `split_dataset` and `validate_dataset` functions.
All reports, image entries, and pair rows for a physical-object ID remain in one
split. With 20 IDs, the expected grouped split is 14 train, 3 validation, and 3 test
objects; inspect `manifest.json` for actual counts and readiness. The test split is
not used for the documented validation-only smoke evaluation.

## Supported synthetic retrieval smoke evaluation

The existing dataset evaluator supports this schema and reports exhaustive text,
image, and hybrid results plus production-style candidate retrieval. It uses the
currently configured production threshold without changing weights or settings. It
only loads MobileNet weights if the exact checkpoint is already cached; otherwise it
reports image matching unavailable and does not download weights.

```powershell
Set-Location backend
python scripts/evaluate_matching_dataset.py --dataset ../data/ground_truth/synthetic_v1/records.jsonl --image-root ../data/ground_truth/synthetic_v1 --manifest ../data/ground_truth/synthetic_v1/manifest.json --split validation --allow-limited
```

Any resulting numbers describe only this synthetic fixture and software pipeline;
they are not real-world performance estimates. The text-specific evaluator expects a
different flattened pair format, so the combined dataset evaluator is preferred and
no competing schema is generated.
