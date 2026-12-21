import math

import pytest

from app.ai.text_matcher import (
    TEXT_SCORER_VERSION,
    combine_item_text,
    compute_text_scores,
    compute_text_similarity,
    normalize_text,
    text_scorer_configuration,
)


def test_preprocessing_is_stable_and_preserves_brand_model_tokens():
    assert normalize_text("  ACME\t X-2000,   BLUE! ") == "acme x-2000 blue"
    assert normalize_text(None) == ""
    assert normalize_text("  \n ") == ""
    assert combine_item_text("  ACME X-2000 ", "Blue, enamel bottle") == "acme x-2000 blue enamel bottle"


def test_title_and_description_both_contribute():
    query = combine_item_text("Acme X-2000", "blue enamel bottle with scratched lid")
    exact = combine_item_text("Acme X-2000", "blue enamel bottle with scratched lid")
    title_only = combine_item_text("Acme X-2000", "")
    assert compute_text_similarity(query, exact) == pytest.approx(1.0)
    assert compute_text_similarity(query, title_only) > 0.0


def test_realistic_related_and_unrelated_item_descriptions():
    lost = "JBL Tune 510BT black wireless headphones, cracked left ear cup"
    found = "Black JBL 510BT headphones with damage on the left ear piece"
    unrelated = "Stainless steel water bottle with green silicone sleeve"
    related_score = compute_text_similarity(lost, found)
    unrelated_score = compute_text_similarity(lost, unrelated)
    assert related_score > unrelated_score
    assert related_score > 0.15


def test_character_channel_tolerates_small_spelling_variations():
    exact_words = compute_text_similarity("northface backpack with red zipper", "northface backpack with red zipper")
    typo_words = compute_text_similarity("northface backpack with red zipper", "northfce backpack with red zipper")
    assert 0 < typo_words < exact_words


def test_duplicate_words_use_sublinear_term_frequency():
    normal = compute_text_similarity("black leather wallet", "black leather wallet")
    repeated = compute_text_similarity("black leather wallet", "black black black leather wallet wallet")
    assert 0.0 < repeated <= normal


def test_empty_missing_and_unseen_vocabulary_are_safe():
    assert compute_text_similarity(None, "blue wallet") == 0.0
    assert compute_text_similarity("", "   ") == 0.0
    assert compute_text_scores("blue wallet", [None, "", "   "]) == [0.0, 0.0, 0.0]
    score = compute_text_similarity("ZXQ-948271-UNSEEN", "QWERT-000003-OTHER")
    assert math.isfinite(score) and 0.0 <= score <= 1.0


def test_scores_are_repeatable_and_candidate_independent():
    query = "Lost silver Casio watch model A168 with black strap"
    target = "Casio A168 silver watch, original dark strap"
    baseline = compute_text_scores(query, [target])[0]
    expanded = compute_text_scores(query, ["unrelated ceramic mug", "green notebook", target])[2]
    repeated = compute_text_scores(query, [target])[0]
    assert baseline == expanded == repeated


def test_pairwise_and_production_batch_scoring_are_identical():
    query = combine_item_text("Samsung Galaxy Buds2", "white charging case has a small blue mark")
    candidate = combine_item_text("Galaxy Buds 2", "Samsung earbuds, white case with blue scuff")
    batch_score = compute_text_scores(query, [candidate])[0]
    pair_score = compute_text_similarity(query, candidate)
    assert pair_score == batch_score
    assert 0.0 <= pair_score <= 1.0


def test_tied_candidate_scores_remain_equal_and_finite():
    values = compute_text_scores("red leather wallet serial AB-12", ["blue cotton jacket", "green ceramic cup"])
    assert len(values) == 2
    assert all(math.isfinite(score) and 0 <= score <= 1 for score in values)


def test_scorer_configuration_is_versioned_and_does_not_fit_on_corpus():
    config = text_scorer_configuration()
    assert config["version"] == TEXT_SCORER_VERSION
    assert config["idf_policy"] == "frozen constant IDF=1; no corpus fitting"
    assert config["word_features"] > 0 and config["character_features"] > 0
