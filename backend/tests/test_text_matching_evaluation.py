import pytest

from scripts.evaluate_text_matching import evaluate_records


def row(query_id, candidate_id, label, complete=True, split="test"):
    return {
        "query_id": query_id,
        "candidate_id": candidate_id,
        "query_title": "Acme X-2000 bottle",
        "query_description": "blue enamel bottle with scratched lid",
        "candidate_title": "Acme X-2000 bottle" if label else "Campus key ring",
        "candidate_description": "blue enamel bottle with scratched lid" if label else "three brass keys on a ring",
        "label": label,
        "split": split,
        "complete_candidate_set": complete,
    }


def test_pairwise_metrics_and_ranking_require_complete_candidate_sets():
    result = evaluate_records([row("lost-1", "found-a", 1), row("lost-1", "found-b", 0)], 0.5)
    assert result["available"] is True
    assert result["pairs"] == 2
    assert result["confusion_matrix"] == {"tp": 1, "fp": 0, "fn": 0, "tn": 1}
    assert result["ranking_metrics"]["recall_at_k"] == 1.0


def test_pair_metrics_do_not_claim_results_without_both_labels():
    result = evaluate_records([row("lost-1", "found-a", 1)], 0.5)
    assert result["available"] is False
    assert result["precision"] is None
    assert result["confusion_matrix"] is None


def test_ranking_metrics_unavailable_for_incomplete_pairwise_samples():
    result = evaluate_records([row("lost-1", "found-a", 1, complete=False),
                              row("lost-1", "found-b", 0, complete=False)], 0.5)
    assert result["available"] is True
    assert result["ranking_metrics"] is None
    assert "complete_candidate_set" in result["ranking_metrics_reason"]


def test_evaluation_filters_validation_and_rejects_bad_labels():
    assert evaluate_records([row("lost-1", "found-a", 1, split="validation")], 0.5)["pairs"] == 0
    bad = row("lost-1", "found-a", 2)
    with pytest.raises(ValueError, match="label must be 0 or 1"):
        evaluate_records([bad], 0.5)


def test_ranking_k_is_configurable():
    result = evaluate_records([row("lost-1", "found-a", 1), row("lost-1", "found-b", 0)], 0.5, k=1)
    assert result["ranking_metrics"]["k"] == 1
    assert "precision_at_k" in result["ranking_metrics"]
