# ABO `train-00000.parquet` shard audit

**Verdict: `PARTIALLY_USABLE`**

The downloaded shard is readable with the already-installed PyArrow and contains 20,000 unique image rows with embedded JPEG bytes. Five sampled payloads decoded successfully and matched their metadata dimensions. However, none of the shard's 20,000 `image_id` values joined to the image references in the local ABO listing metadata, and the local `images.csv.gz` mapping is absent. As provided, the shard can supply standalone catalogue images, but it cannot establish product identities for FindBack retrieval evaluation.

## Files and dependencies

| File | Exact path | Size |
|---|---|---:|
| Parquet shard | `the manually downloaded local Parquet shard (not included)` | 150,125,881 bytes (143.17 MiB) |
| Manifest | `the matching local shard manifest (not included)` | 11,548,147 bytes (11.01 MiB) |

The files were inspected in place and not moved, deleted, or copied. PyArrow was installed and used; DuckDB was not installed. No package was installed. The manifest is a JSONL-like path list: the first observed lines are paths such as `images/small/00/00000529.jpg`; it contains 398,212 lines. It does not supply product identity fields.

## Parquet schema and size

PyArrow reported 20,000 rows across two row groups (13,325 and 6,675 rows). Schema:

```text
image: struct<bytes: binary, path: string>
  bytes: binary
  path: string
image_id: string
height: int32
width: int32
path: string
```

There are no additional top-level columns. The image is embedded in the Parquet row as `image.bytes`; `image.path` and top-level `path` both provide relative image paths. The image IDs are lowercase eight-character hexadecimal-like values and the observed path basename matches the `image_id` (for example, `00834536` and `images/small/00/00834536.jpg`).

The `image` column was streamed in 256-row batches to calculate payload sizes without materializing the full shard in memory or writing image files. All 20,000 rows contained bytes, totaling **148,969,341 bytes** (mean 7,448.47 bytes; minimum 549; maximum 40,161). This is approximately 142.1 MiB if all payloads were extracted. The existing shard plus manifest occupy 161,674,028 bytes combined. These measurements are not a prediction for any additional shard.

## Initial sample and image decoding

The first 20 rows were read. All 20 had non-empty `image.bytes`, `image_id`, path, height and width. Up to five image payloads were decoded in memory with Pillow; all five were valid JPEGs. Pillow dimensions are listed as width × height and agree with the Parquet `width`/`height` columns.

| Row | Image ID | Metadata dimensions (W×H) | Decoded format | Embedded bytes |
|---:|---|---:|---|---:|
| 0 | `00834536` | 256×256 | JPEG | 9,475 |
| 1 | `001042f3` | 256×256 | JPEG | 6,863 |
| 2 | `007fb0e2` | 256×245 | JPEG | 13,679 |
| 3 | `00a627c8` | 256×154 | JPEG | 12,881 |
| 4 | `004f0a7d` | 219×256 | JPEG | 5,198 |

No image files were extracted to disk.

## Join against local ABO listings and mapping

The local listing source remains `locally extracted ABO listings metadata (not included in this repository)listings_*.json.gz`. A full streaming scan of 147,702 listing rows checked the shard image IDs against each listing's `main_image_id` and `other_image_id` references. Result:

| Join check | Result |
|---|---:|
| Distinct Parquet image IDs | 20,000 |
| First-20 sample IDs checked against local listing references | 20 |
| Sample IDs found in local listing references | **0 / 20** |
| All shard IDs checked against local listing references | 20,000 |
| Shard IDs found in local listing references | **0 / 20,000** |
| Product identities `(item_id, domain_name)` joined | **0** |

Neither `the expected local ABO image mapping file (not present during this audit)` nor an uncompressed `images.csv` exists at the expected local mapping location. The shard's own paths point to `images/small/00/<8-character-id>.jpg`, while the previously verified local-listing mapping used listing image IDs such as `91P8IlYAGuL` mapped to paths such as `3f/3fe96bf2.jpg`. The observed ID/path scheme differs; do not infer identity by filename or fabricate a join.

## Estimated contribution and selective extraction

Technically, the shard has 20,000 distinct decodable-candidate image rows and 148,969,341 bytes of embedded image payload. It has **zero verified product identities** under the local listing join. Therefore, the count of usable product identities for identity-based retrieval evaluation is currently **0**. Although 20,000 images would be a numeric ceiling of 10,000 two-image groups if valid pair identities existed, no such groups or labels can be derived from this shard's fields. That ceiling is not an estimate of valid products.

Selective extraction by `image_id` is technically feasible with PyArrow row-group/batch reads and could write only chosen embedded payloads. It is not yet evaluation-feasible because the required product-identity mapping is missing. Do not extract images for a FindBack benchmark until a reliable mapping source is found and verified.

## Recommendation for the next shard

Do **not** download another shard yet. First confirm the provenance/configuration of this manually downloaded shard and obtain an authoritative mapping that connects its eight-character image IDs (or paths) to ABO `(item_id, domain_name)` identities. If no mapping exists, further image shards will increase storage without resolving the evaluation blocker. If a mapping is found, validate a deterministic sample of joins before considering additional shards.

No production code, database, matching settings, existing benchmark, or evaluation report was changed. No package/model was downloaded and no benchmark was constructed.
