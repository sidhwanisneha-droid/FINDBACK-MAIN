# ABO v1 selective catalogue-image subset

This workspace contains 20 selected Amazon Berkeley Objects catalogue product identities and 2 mapped `images/small/` catalogue image files per identity (40 JPEGs total). The stable product identity is `(item_id, domain_name)`.

## Provenance and interpretation

These are commercial product catalogue images, not FindBack lost/found reports, not verified photographs of a physical belonging, and not independent physical-object views. Multiple images for one identity are catalogue assets linked to the same product listing. No positive/negative labels were created and no ML evaluation was run. This directory is separate from `data/ground_truth/real_world_v1/`.

`records.jsonl` has one JSON object per selected product. Each `catalog_images` entry preserves `image_id`, local relative `image_path`, main/other role, source URL, mapping path, original mapping dimensions, downloaded image dimensions, byte size and SHA-256 digest. `manifest.json` records retrieval and validation totals.

## Retrieval and validation

The image IDs were joined to the public ABO `images/metadata/images.csv.gz` mapping. The corresponding S3 objects were fetched only from `images/small/{path}` after HTTP HEAD returned 200 and content sizes were measured. All 40 selected objects returned HTTP 200 with `image/jpeg`; all downloaded JPEGs decoded successfully; no duplicate image IDs or identical-content hashes were found. The actual workspace is subject to a 100 MiB cap.

## License

See `LICENSE-CC-BY-4.0.txt` and `ATTRIBUTION.md`. Review and comply with the license before reuse.
