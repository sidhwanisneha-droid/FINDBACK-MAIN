import pytest

from scripts.evaluate_abo_benchmark import build_query_gallery, gallery_catalogue_text, query_catalogue_text


def record(item_id, domain="amazon.test", images=None):
    return {
        "item_id": item_id,
        "domain_name": domain,
        "item_name": f"Item {item_id}",
        "product_type": "BACKPACK",
        "brand": "Example Brand",
        "color": "Blue",
        "material": "Canvas",
        "item_keywords": "student bag",
        "product_description": "Catalog description for retrieval test",
        "catalog_images": images or [
            {"image_id": f"{item_id}-a"}, {"image_id": f"{item_id}-b"}
        ],
    }


def test_query_gallery_assignment_is_deterministic_and_identity_grouped():
    records = [record("B"), record("A", "amazon.other")]
    first = build_query_gallery(records, seed=17)
    repeated = build_query_gallery(records, seed=17)
    changed = build_query_gallery(records, seed=18)
    assert [(x["record"]["item_id"], x["record"]["domain_name"],
             x["query_image"]["image_id"], x["gallery_image"]["image_id"]) for x in first] == [
        (x["record"]["item_id"], x["record"]["domain_name"],
         x["query_image"]["image_id"], x["gallery_image"]["image_id"]) for x in repeated
    ]
    assert len(first) == 2
    for row in first:
        assert row["query_image"]["image_id"] != row["gallery_image"]["image_id"]
        assert row["query_image"]["image_id"].rsplit("-", 1)[0] == row["record"]["item_id"]
        assert row["gallery_image"]["image_id"].rsplit("-", 1)[0] == row["record"]["item_id"]
    assert all(a["query_image"]["image_id"] == b["gallery_image"]["image_id"]
               and a["gallery_image"]["image_id"] == b["query_image"]["image_id"]
               for a, b in zip(first, changed))


def test_query_and_gallery_text_use_disjoint_catalogue_field_groups():
    source = record("A")
    query = query_catalogue_text(source)
    gallery = gallery_catalogue_text(source)
    assert "item a" in query
    assert "blue" in query
    assert "catalog description" not in query
    assert "catalog description" in gallery
    assert "example brand" in gallery
    assert "backpack" in gallery


def test_query_gallery_assignment_rejects_duplicate_identities_and_bad_image_counts():
    duplicate = [record("A", "amazon.test"), record("A", "amazon.test")]
    with pytest.raises(ValueError, match="unique"):
        build_query_gallery(duplicate)
    with pytest.raises(ValueError, match="exactly two images"):
        build_query_gallery([record("A", images=[{"image_id": "only-one"}])])


def test_query_gallery_assignment_requires_integer_seed():
    with pytest.raises(ValueError, match="integer"):
        build_query_gallery([record("A")], seed="17")
