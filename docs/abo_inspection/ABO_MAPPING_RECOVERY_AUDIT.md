# ABO image mapping recovery audit

**Verdict: `PARTIALLY_RECOVERED`**

The Hugging Face dataset-server mirror provides a usable image-metadata table. A deterministic sample of 20 image IDs found in the local ABO listings joined exactly to rows containing image dimensions, paths, and official small-image URLs. One representative mapped small-image URL opened successfully. This recovers a route to the mapping data, but the availability and size of all image objects were not checked, and no benchmark images were downloaded.

## Scope and safety

This was a read-only investigation. It did not write to `data/external_benchmarks/abo_v1`, modify the production database or application, install packages, or fetch an image archive. The only new file is this audit report. One representative small image was viewed through the browser to check URL reachability; it was not saved into the project.

## Local listing schema and identity

The local source is `locally extracted ABO listings metadata (not included in this repository)`, containing 16 `listings_*.json.gz` JSONL shards. Streaming inspection previously counted 147,702 listing rows and 147,702 unique `(item_id, domain_name)` identities. The selected-product CSV at `docs/abo_inspection/selected_products.csv` preserves that identity pair. Relevant local fields include `item_id`, `domain_name`, `product_type`, `item_name`, `brand`, `color`, `material`, `item_keywords`, `product_description`, `main_image_id`, and `other_image_id`. Some text attributes are localized arrays or absent; they must not be treated as verified user-authored descriptions.

The local full mapping file `the expected local ABO image mapping file (not present during this audit)` is absent. The existing `abo_v1` manifest records an earlier successful mapping HEAD (HTTP 200, 6,430,535 bytes, `text/csv`, byte ranges supported). That is historical evidence only; the prior scaled-benchmark attempt later encountered DNS failure for the S3 host.

## Hugging Face mirror schema

The mirror exposes `images` and `listings` configurations in addition to `spins` and `3dmodels`. Its dataset card describes `images` as image metadata and `listings` as product listings with normalized convenience fields plus raw listing JSON. The current dataset viewer initially displayed the `3dmodels` configuration, so viewer columns should not be mistaken for the image mapping schema.

An actual `images` split row returned these fields:

| Field | Observed meaning |
|---|---|
| `image_id` | Image reference ID used by local listing metadata |
| `height`, `width` | Original image dimensions (returned as numeric strings in viewer JSON) |
| `path` | Relative image path, e.g. `3f/3fe96bf2.jpg` |
| `small_image_url` | Official small-image S3 URL |
| `original_image_url` | Official original-image S3 URL |

The mirror thus contains the needed join key and URL fields. The URL is not constructed from the ID: it comes from the mapping row’s explicit path and URL columns.

Sources: [Hugging Face ABO dataset card](https://huggingface.co/datasets/hyper3labs/amazon-berkeley-objects), [Hugging Face dataset viewer filter API documentation](https://huggingface.co/docs/dataset-viewer/filter).

## Sample join verification

Twenty distinct image IDs were selected with a fixed-seed reservoir sample (`20261221`) from image references in the local listing metadata. They were queried together against the mirror’s `images` configuration using exact equality predicates on `image_id`.

| Result | Count |
|---|---:|
| Sample IDs queried | 20 |
| Exact mirror rows returned | 20 |
| IDs with a path and small URL | 20 |
| Missing or ambiguous exact matches | 0 |
| Join success rate | **100% (20/20)** |

Every returned row had a unique exact `image_id`, non-empty `path`, `height`, `width`, `small_image_url`, and `original_image_url`. The returned paths had the expected two-character directory prefix and `.jpg` filename shape. Examples:

| `image_id` | `path` | small URL suffix |
|---|---|---|
| `91P8IlYAGuL` | `3f/3fe96bf2.jpg` | `/images/small/3f/3fe96bf2.jpg` |
| `71qTqK9SsDL` | `9e/9ed13f2c.jpg` | `/images/small/9e/9ed13f2c.jpg` |
| `61Xub-7t8GL` | `ff/ffe97058.jpg` | `/images/small/ff/ffe97058.jpg` |

This confirms joinability for the sampled IDs. It does not prove complete coverage or uniqueness across every local image ID, nor does it validate that all product-level references correspond to distinct physical views.

## Small-image URL reachability

The mapped URL for `91P8IlYAGuL` (`https://amazon-berkeley-objects.s3.amazonaws.com/images/small/3f/3fe96bf2.jpg`) opened in the browser as an image titled `3fe96bf2.jpg (256×256)`. This is direct positive evidence that **one** mapped small-image URL is accessible from the browser environment. It is not an HTTP HEAD result and does not establish accessibility for all 20 sample URLs. The earlier shell DNS failure means command-line connectivity to S3 remains environment-dependent. No image URLs were bulk-probed or downloaded.

## Storage estimate for 1,000 identities × 2 images

The unchanged `abo_v1` benchmark has 40 small images totaling 371,180 bytes, an observed average of 9,279.5 bytes per image. Linear extrapolation to 2,000 small images is:

- **18,559,000 bytes** (about **17.7 MiB**) for image payloads.
- Metadata, manifests, and filesystem overhead are additional but expected to be small relative to the image payload.

This is only a planning estimate based on 40 already selected images. Image sizes vary, and neither the selected 2,000 objects nor their object lengths were individually measured. It is not a guaranteed upper bound. The machine previously reported roughly 107 GiB free on C:, but free space does not remove the need for a benchmark-specific cap and per-object preflight.

## Licence and attribution

The Hugging Face dataset card labels the mirror **CC BY 4.0** and lists attribution to Amazon.com and the ABO dataset authors. The existing `abo_v1` workspace also records CC BY 4.0 and includes attribution files. These are consistent at the dataset-card level. Before constructing a new external benchmark, retain the upstream license notice and attribution, verify the source README/license text as packaged by the mirror, and document that catalog images are commercial product images rather than FindBack user submissions. This investigation does not make a legal determination about any additional terms that may apply to specific assets.

Source: [Hugging Face ABO dataset card and license metadata](https://huggingface.co/datasets/hyper3labs/amazon-berkeley-objects).

## Findings and limits

| Finding | Status |
|---|---|
| Local listing identity is `(item_id, domain_name)` | Verified from local schema and existing selection file |
| Mirror exposes `image_id`, path, dimensions, and small-image URL | Verified from actual mirror image rows |
| 20 sampled local IDs join to exact mirror rows | Verified, 20/20 |
| One official small URL is reachable from this browser | Verified by opening one mapped image |
| All sampled URLs are accessible | Not verified; only one URL opened |
| Full mirror mapping size/current S3 object status | Not established in this investigation |
| 2,000-image storage is guaranteed below a cap | No; 17.7 MiB is an extrapolation, not a maximum |
| Product images are separate physical-instance views | No; they are catalogue images and must not be treated as physical-instance variation |
| FindBack ground-truth labels exist for these products | No labels were created |
| Scaled benchmark was created or evaluated | No |

## Recommended next step

The mapping recovery is sufficient to justify a controlled preflight, not to proceed automatically. After approval, a separate construction task can resolve all selected IDs from the mirror, validate every mapping row, HEAD-check and size-budget each small URL, then download only the permitted subset with decoding and content checks. Keep the resulting catalogue benchmark separate from `abo_v1` and from real-world FindBack data. Do not infer lost/found labels from catalogue identity.
