from app.services.matching_service import score_candidate, category_compatibility


def test_weighted_score_and_context_boost():
    context, score = score_candidate(0.8, 0.6, location_similarity=1, date_similarity=1, category_compatibility=1)
    assert round(context, 4) == 0.15
    assert round(score, 4) == 0.89


def test_missing_context_does_not_add_relevance():
    context, score = score_candidate(0.5, 0.5)
    assert context == 0
    assert round(score, 4) == 0.5


def test_scores_are_clamped():
    context, score = score_candidate(4, -2, location_similarity=4, date_similarity=-1)
    assert context == 0.05
    assert 0 <= score <= 1

def test_category_case_insensitive_and_missing_safe():
    assert category_compatibility("Books", " books ") == 1
    assert category_compatibility(None, "Books") == 0
    assert category_compatibility("Unknown", "Books") == 0
