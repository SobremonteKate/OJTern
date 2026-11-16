"""Unit tests for eval.metrics.

These are the only real proof of the harness in Phase 0: the labelled set is
empty, so synthetic cases pin the maths down now.
"""

import pytest

from eval.metrics import (
    macro_average,
    predicted_ids,
    precision_recall,
    role_accuracy,
    score_posting,
)


def test_perfect_match_scores_full_marks():
    assert precision_recall(["a", "b"], ["a", "b"]) == (1.0, 1.0)


def test_empty_prediction_scores_zero_recall_without_crashing():
    assert precision_recall([], ["a"]) == (0.0, 0.0)


def test_empty_label_gives_full_recall():
    precision, recall = precision_recall(["a"], [])
    assert precision == 0.0
    assert recall == 1.0


def test_partial_overlap():
    precision, recall = precision_recall(["a", "b"], ["b", "c", "d"])
    assert precision == 0.5
    assert recall == pytest.approx(1 / 3)


def test_duplicates_count_once():
    assert precision_recall(["a", "a"], ["a"]) == (1.0, 1.0)


def test_predicted_ids_filters_by_importance_and_skips_blank_ids():
    prediction = {
        "skills": [
            {"id": "a", "importance": "must"},
            {"id": "b", "importance": "nice"},
            {"id": "c", "importance": "nice"},
            {"id": "", "importance": "must"},
            {"id": "d", "importance": "mentioned"},
        ]
    }
    assert predicted_ids(prediction, "must") == ["a"]
    assert predicted_ids(prediction, "nice") == ["b", "c"]


def test_score_posting_reports_a_hit_and_a_miss():
    label = {"role_type": "cloud-devops", "must": ["a"], "nice": []}
    hit = score_posting(
        {"skills": [{"id": "a", "importance": "must"}], "role_type": {"label": "cloud-devops"}},
        label,
    )
    assert hit["must"] == {"precision": 1.0, "recall": 1.0}
    assert hit["role"]["correct"] is True

    miss = score_posting({"skills": [], "role_type": {"label": "fullstack"}}, label)
    assert miss["role"]["predicted"] == "fullstack"
    assert miss["role"]["correct"] is False


def test_role_accuracy_ignores_postings_without_a_label():
    accuracy, labelled = role_accuracy(
        [
            {"role": {"expected": "a", "correct": True}},
            {"role": {"expected": "b", "correct": False}},
            {"role": {"expected": None, "correct": False}},
        ]
    )
    assert labelled == 2
    assert accuracy == 0.5


def test_macro_average_of_nothing_is_zero():
    assert macro_average([]) == 0.0
