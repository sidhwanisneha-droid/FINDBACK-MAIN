from app.ai.retrieval_metrics import evaluate_scored_pairs


def test_classification_metrics_curves_and_confusion_match_manual_calculation():
    # Scores sorted high-to-low: positive, negative, positive, negative.
    pairs = [
        {"query_id": "q", "candidate_id": "p1", "label": 1, "score": 0.9},
        {"query_id": "q", "candidate_id": "n1", "label": 0, "score": 0.8},
        {"query_id": "q", "candidate_id": "p2", "label": 1, "score": 0.4},
        {"query_id": "q", "candidate_id": "n2", "label": 0, "score": 0.1},
    ]
    result = evaluate_scored_pairs(pairs, [], 0.5)
    assert result["confusion_matrix"] == {"tp": 1, "fp": 1, "fn": 1, "tn": 1}
    assert result["confusion_matrix_2x2"] == {
        "row_axis": "actual label", "column_axis": "predicted label",
        "labels": ["negative (0)", "positive (1)"], "values": [[1, 1], [1, 1]],
    }
    assert result["accuracy"] == 0.5
    assert result["precision"] == 0.5
    assert result["recall"] == 0.5
    assert result["f1"] == 0.5
    assert result["specificity"] == 0.5
    assert result["false_positive_rate"] == 0.5
    assert result["false_negative_rate"] == 0.5
    assert result["negative_predictive_value"] == 0.5
    assert result["balanced_accuracy"] == 0.5
    assert result["matthews_correlation_coefficient"] == 0.0
    assert result["roc_auc"] == 0.75
    assert abs(result["average_precision"] - (5 / 6)) < 1e-12
    # Trapezoidal PR-AUC differs from step-wise average precision (5/6).
    assert abs(result["pr_auc"] - (19 / 24)) < 1e-12
    assert result["classification_metrics"]["threshold_analysis"]["selection_source"] == "not_selected_by_metric_calculation"


def test_tied_scores_are_one_curve_step_and_missing_retrieval_is_negative():
    pairs = [
        {"query_id": "q", "candidate_id": "p", "label": 1, "score": 0.8},
        {"query_id": "q", "candidate_id": "n", "label": 0, "score": 0.8},
    ]
    result = evaluate_scored_pairs(pairs, [], 0.5)
    assert result["confusion_matrix"] == {"tp": 1, "fp": 1, "fn": 0, "tn": 0}
    assert result["roc_auc"] == 0.5
    points = result["classification_metrics"]["roc_curve"]
    assert len(points) == 2
    missed = evaluate_scored_pairs([
        {"query_id": "q", "candidate_id": "p", "label": 1, "score": 0.8, "retrieved": False},
        {"query_id": "q", "candidate_id": "n", "label": 0, "score": 0.2},
    ], [], 0.5)
    assert missed["classification_metrics"]["confusion_matrix"] == {"tp": 0, "fp": 0, "fn": 1, "tn": 1}
    assert missed["confusion_matrix"] == {"tp": 0, "fp": 0, "fn": 1, "tn": 1}


def test_single_class_has_accuracy_but_class_sensitive_metrics_are_unavailable():
    result = evaluate_scored_pairs(
        [{"query_id": "q", "candidate_id": "p", "label": 1, "score": 0.7}], [], 0.5
    )
    assert result["accuracy"] == 1.0
    assert result["confusion_matrix"] is None
    assert result["classification_metrics"]["confusion_matrix"] == {"tp": 1, "fp": 0, "fn": 0, "tn": 0}
    assert result["precision"] is None
    assert result["specificity"] is None
    assert result["roc_auc"] is None
    assert result["average_precision"] is None


def test_duplicate_ranking_candidates_are_rejected():
    query = {"query_id": "q", "candidates": [
        {"candidate_id": "c", "label": 1, "score": 0.9},
        {"candidate_id": "c", "label": 1, "score": 0.8},
    ]}
    try:
        evaluate_scored_pairs([], [query], 0.5)
    except ValueError as exc:
        assert "duplicate candidate IDs" in str(exc)
    else:
        raise AssertionError("duplicate ranking candidates should be rejected")


def test_complete_candidate_ranking_metrics_and_error_analysis():
    candidates = [
        {"candidate_id": "fp-hard", "label": 0, "label_kind": "hard_negative", "score": 0.95},
        {"candidate_id": "positive", "label": 1, "label_kind": "positive", "score": 0.80},
        {"candidate_id": "ordinary", "label": 0, "label_kind": "ordinary_negative", "score": 0.1},
    ]
    pairs = [{"query_id": "query", **candidate} for candidate in candidates]
    result = evaluate_scored_pairs(pairs, [{"query_id": "query", "candidates": candidates}], 0.7, 1)
    assert result["confusion_matrix"] == {"tp": 1, "fp": 1, "fn": 0, "tn": 1}
    assert result["precision"] == 0.5
    assert result["recall"] == 1.0
    assert result["f1"] == (2 / 3)
    assert result["accuracy"] == (2 / 3)
    assert result["precision_at_k"] == 0.0
    assert result["recall_at_1"] == 0.0
    assert result["recall_at_5"] == 1.0
    assert result["mean_reciprocal_rank"] == 0.5
    assert result["error_analysis"]["false_positives"][0]["candidate_id"] == "fp-hard"
    assert result["error_analysis"]["confusing_hard_negatives_in_top_k"][0]["candidate_id"] == "fp-hard"


def test_incomplete_queries_do_not_enter_ranking_denominators():
    pairs = [{"query_id": "q", "candidate_id": "c", "label": 1, "score": 0.9}]
    result = evaluate_scored_pairs(pairs, [], 0.5, incomplete_query_ids=["q"])
    assert result["ranking_available"] is False
    assert result["recall_at_5"] is None
    assert result["error_analysis"]["incomplete_queries"] == ["q"]


def test_no_relevant_queries_are_reported_and_recall_denominator_is_explicit():
    candidates = [{"candidate_id": "c", "label": 0, "score": 0.1}]
    result = evaluate_scored_pairs([], [{"query_id": "q", "candidates": candidates}], 0.5)
    assert result["ranking_available"] is True
    assert result["error_analysis"]["queries_without_relevant_candidates"] == ["q"]
    assert result["ranking_denominators"]["recall_at_5_queries_with_relevant"] == 0
    assert result["recall_at_5"] is None


def test_multiple_relevant_candidates_use_relevant_item_denominator():
    candidates = [
        {"candidate_id": "p1", "label": 1, "score": 0.9},
        {"candidate_id": "n1", "label": 0, "score": 0.8},
        {"candidate_id": "p2", "label": 1, "score": 0.7},
        {"candidate_id": "n2", "label": 0, "score": 0.6},
    ]
    result = evaluate_scored_pairs([], [{"query_id": "q", "candidates": candidates}], 0.5, 2)
    assert result["recall_at_1"] == 0.5
    assert result["recall_at_5"] == 1.0
    assert result["precision_at_k"] == 0.5
    assert result["mean_reciprocal_rank"] == 1.0


def test_empty_pairs_and_empty_complete_candidate_set_have_explicit_denominators():
    empty = evaluate_scored_pairs([], [], 0.5)
    assert empty["classification_available"] is False
    assert empty["confusion_matrix"] is None
    assert empty["ranking_available"] is False
    assert empty["precision_at_k"] is None
    no_candidates = evaluate_scored_pairs([], [{"query_id": "q", "candidates": []}], 0.5)
    assert no_candidates["precision_at_k"] == 0.0
    assert no_candidates["recall_at_5"] is None
    assert no_candidates["mean_reciprocal_rank"] is None
