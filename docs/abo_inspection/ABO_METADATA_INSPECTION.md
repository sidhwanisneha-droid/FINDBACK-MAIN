# Amazon Berkeley Objects Metadata Inspection

## Scope and method

Read the 16 local `listings_*.json.gz` files as gzip-compressed UTF-8 JSONL using Python standard-library `gzip`, `json`, `pathlib`, `csv`, and `collections`. No extraction, network access, package installation, image downloads, application changes, or database access occurred.
The unique identity key is `(item_id, domain_name)`. Listing totals include every valid JSON object record; per-product metadata/category and image counts use the first record for each valid identity. Duplicate identity records are counted separately and not counted twice in the unique-product summaries.

## Results

- Valid product listing records processed: **147,702**.
- Unique product identities: **147,702**.
- Duplicate identity records after the first occurrence: **0**.
- Malformed JSON lines: **0**; non-object JSON lines: **0**.
- Unique products with a main image ID: **147,127**.
- Unique products with at least two distinct image references: **137,940**.
- Unique products with three or more distinct image references: **134,561**.
- Unique products with usable item names: **147,702**.
- Unique products with usable product descriptions: **4,239**.
- Unique products with both usable brand and color values: **116,172**.

“Usable” text means at least one non-empty string value in the field (localized `{language_tag, value}` arrays are flattened). Image-reference counts deduplicate IDs within each product. Catalogue image IDs are metadata references, not verified views of a physical object.

### Missing fields

| Field | Missing/empty unique records | Malformed non-empty values |
|---|---:|---:|
| `item_id` | 0 | 0 |
| `domain_name` | 0 | 0 |
| `product_type` | 0 | 0 |
| `item_name` | 0 | 0 |
| `brand` | 59 | 0 |
| `color` | 31,522 | 1 |
| `material` | 94,117 | 0 |
| `item_keywords` | 20,926 | 3 |
| `product_description` | 143,462 | 1 |
| `main_image_id` | 575 | 0 |
| `other_image_id` | 9,726 | 0 |

The README documents `product_type` as a string, but the first inspected record uses a localized-style list containing `{ "value": ... }`. The parser accepts both as usable category metadata; this observed representation variation is not counted as malformed. Other shape checks follow the README’s field descriptions. Missing counts refer to the first occurrence of each valid identity.

### Category distribution

See `category_summary.csv` for every observed category and unique-product count. Categories matched to campus belongings using case-insensitive product-type text are:

| Product type | Unique products |
|---|---:|
| CELLULAR_PHONE_CASE | 64,853 |
| ACCESSORY | 1,362 |
| HANDBAG | 792 |
| SUITCASE | 429 |
| AUTO_ACCESSORY | 299 |
| BACKPACK | 258 |
| LUGGAGE | 243 |
| WIRELESS_ACCESSORY | 241 |
| COMPUTER_ADD_ON | 204 |
| WALLET | 176 |
| WASTE_BAG | 165 |
| ACCESSORY_OR_PART_OR_SUPPLY | 163 |
| HEADPHONES | 156 |
| INSTRUMENT_PARTS_AND_ACCESSORIES | 152 |
| OFFICE_ELECTRONICS | 152 |
| STORAGE_BAG | 114 |
| COMPUTER_COMPONENT | 112 |
| UMBRELLA | 104 |
| SWATCH | 84 |
| BEAN_BAG_CHAIR | 73 |
| COSMETIC_CASE | 65 |
| KEYBOARDS | 61 |
| HOME_LIGHTING_ACCESSORY | 56 |
| BOTTLE | 54 |
| PHONE_ACCESSORY | 49 |
| SECURITY_ELECTRONICS | 46 |
| COMPUTER_DRIVE_OR_STORAGE | 45 |
| CAMERA_OTHER_ACCESSORIES | 44 |
| TOTE_BAG | 44 |
| CONSUMER_ELECTRONICS | 40 |
| VIDEO_GAME_ACCESSORIES | 36 |
| CE_ACCESSORY | 33 |
| CAMERA_BAGS_AND_CASES | 30 |
| CARRYING_CASE_OR_BAG | 29 |
| FOOD_STORAGE_BAG | 28 |
| WATCH | 28 |
| PERSONAL_COMPUTER | 22 |
| ABIS_ELECTRONICS | 19 |
| CE_CARRYING_CASE_OR_BAG | 17 |
| BOTTLE_RACK | 16 |

For a small, stratified catalogue-retrieval pilot, the most suitable exact product types observed include `BACKPACK` (258), `HANDBAG` (792), `LUGGAGE` (243), `SUITCASE` (429), `BOTTLE` (54), `THERMOS` (9), `WALLET` (176), and `HEADPHONES` (156). `CELLULAR_PHONE_CASE` is abundant (64,853) and relevant to campus accessories, but it dominates the catalogue and should be capped in a balanced sample. `CARRYING_CASE_OR_BAG` has 29 identities. Counts are unique listing identities, not distinct physical objects. `OFFICE_PRODUCTS` (1,152) is broad; product names should be checked before treating those rows as notebooks or school supplies.

### Proposed retrieval subset

**20 product identities** were selected (maximum 40) from products with a usable name, at least two distinct catalogue image IDs, and at least one additional useful text field (description, keywords, material, or both brand and color). Selection was category-balanced by campus-belonging buckets where matching categories were available. Bucket counts: backpacks=3, bags=3, bottles=3, wallets=3, electronics=3, accessories=2, books=3.
The full selected metadata and stable `(item_id, domain_name)` identity are in `selected_products.csv`. These are catalogue products and catalogue image references, not FindBack lost/found records or labels.

### Image mapping and required files

The local listings README says `main_image_id` and `other_image_id` refer to image IDs and points to `images/metadata/images.csv.gz`; it does not define the mapping in the extracted listing-only directory. The inspected `abo-listings` folder contains the 16 listing shards, `listings/README.md`, and the license, but no `images/metadata/images.csv.gz`, image archive, or image files. Therefore no image ID was treated as a URL or resolved to a path.
To retrieve the selected photographs, the full ABO image metadata mapping file is required to join each selected image ID to its archive-relative image path, plus the corresponding image payload files from the image archive. The mapping file’s exact columns and paths could not be confirmed locally because that file is absent; they must be inspected from the mapping metadata before any retrieval. The 3 GB image archive was not downloaded.

### Benchmark suitability and limitations

- Suitable for: a small metadata-parsing and catalogue-image-ID join prototype once the mapping metadata and a permitted small image sample are available.
- Not suitable for: a genuine lost-and-found benchmark, independent train/test instances, or claims about physical-object retrieval. Multiple catalogue images are product-page assets and do not establish that images are separate views of one physical belonging.
- No positive/negative FindBack ground-truth labels were created, and no existing FindBack dataset was changed.
- Text may be multilingual and product descriptions can contain HTML. This inspection preserved flattened text values in CSV; it did not translate, clean, or label them.

## Attribution and license note

The local README identifies the dataset as CC BY 4.0, requires appropriate credit and disclosure of changes, and attributes the data to Amazon.com and the listed dataset authors. Review the source archive's `LICENSE-CC-BY-4.0.txt` and comply with its terms before reuse. This report does not imply endorsement by Amazon or the authors.

## Output files

- `ABO_METADATA_INSPECTION.md` — this report.
- `selected_products.csv` — proposed product subset with identity and catalogue image IDs.
- `category_summary.csv` — full category counts over unique products.
- `image_reference_summary.csv` — image-reference count bands over unique products.
