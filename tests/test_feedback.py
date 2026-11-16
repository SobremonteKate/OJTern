"""Phase 6 tests: gated training, weight recovery, cross-validation, outcomes."""

import json
from datetime import date

import numpy as np
import pytest

from tailor import feedback
from tailor.feedback import (
    FEATURES,
    MIN_OVERRIDE_PAIRS,
    MIN_OUTCOMES,
    NotEnoughData,
    Preference,
    connect,
    cross_validate,
    load_local_weights,
    log_outcome,
    log_preferences,
    outcome_summary,
    pairs_from_selection,
    save_local_weights,
    suggest_weights,
    train_weights,
)

TRUE_WEIGHTS = {"skill": 0.5, "tfidf": 0.2, "semantic": 0.2, "prior": 0.1}


def _features(rng):
    return {name: float(rng.random()) for name in FEATURES}


def _score(features, weights=TRUE_WEIGHTS):
    return sum(weights[name] * features[name] for name in FEATURES)


def synthetic_pairs(count=120, seed=7):
    """Pairs a user with TRUE_WEIGHTS would agree with, with clear margins."""
    rng = np.random.default_rng(seed)
    pairs: list[Preference] = []
    while len(pairs) < count:
        left, right = _features(rng), _features(rng)
        gap = _score(left) - _score(right)
        if abs(gap) < 0.08:
            continue
        better, worse = (left, right) if gap > 0 else (right, left)
        pairs.append(Preference(f"item-{len(pairs)}", better, "other", worse))
    return pairs


@pytest.fixture()
def db(tmp_path):
    connection = connect(tmp_path / "feedback.db")
    yield connection
    connection.close()


def test_training_recovers_known_weights():
    learned = train_weights(synthetic_pairs())
    for name in FEATURES:
        assert learned[name] == pytest.approx(TRUE_WEIGHTS[name], abs=0.08), (name, learned)


def test_training_is_gated_until_thirty_pairs():
    with pytest.raises(NotEnoughData) as error:
        train_weights(synthetic_pairs(MIN_OVERRIDE_PAIRS - 1))
    assert "at least" in str(error.value)


def test_cross_validation_compares_against_defaults():
    default = {"skill": 0.25, "tfidf": 0.25, "semantic": 0.25, "prior": 0.25}
    comparison = cross_validate(synthetic_pairs(), default)
    assert comparison["pairs"] == 120
    assert 0.0 <= comparison["default_accuracy"] <= 1.0
    assert comparison["tuned_accuracy"] >= comparison["default_accuracy"]


def test_suggest_is_gated_with_a_clear_message(db):
    with pytest.raises(NotEnoughData) as error:
        suggest_weights(db, {"skill": 0.25, "tfidf": 0.25, "semantic": 0.25, "prior": 0.25})
    assert "override pairs" in str(error.value)


def test_suggest_does_not_write_anything_by_itself(db, tmp_path, monkeypatch):
    monkeypatch.setattr(feedback, "LOCAL_WEIGHTS_PATH", tmp_path / "config.local.yaml")
    for pair in synthetic_pairs():
        log_preferences(db, [pair], posting_hash="abc", action="drop")
    proposal = suggest_weights(db, {"skill": 0.25, "tfidf": 0.25, "semantic": 0.25, "prior": 0.25})
    assert set(proposal["weights"]) == set(FEATURES)
    assert not (tmp_path / "config.local.yaml").exists()


def test_local_weights_round_trip(db, tmp_path):
    target = tmp_path / "config.local.yaml"
    save_local_weights({"skill": 0.4, "tfidf": 0.2, "semantic": 0.3, "prior": 0.1}, path=target)
    loaded = load_local_weights(target)
    assert loaded["skill"] == pytest.approx(0.4)
    assert sum(loaded.values()) == pytest.approx(1.0)


def test_pairs_from_drop_add_and_order():
    ranking = [
        {"id": "a", "type": "project", "score": 0.9, "features": {"skill": 0.9, "tfidf": 0.9, "semantic": 0.9, "prior": 0.9}},
        {"id": "b", "type": "project", "score": 0.5, "features": {"skill": 0.5, "tfidf": 0.5, "semantic": 0.5, "prior": 0.5}},
        {"id": "c", "type": "project", "score": 0.2, "features": {"skill": 0.2, "tfidf": 0.2, "semantic": 0.2, "prior": 0.2}},
    ]
    dropped = pairs_from_selection(ranking, drop="b")
    assert {(pair.kept_id, pair.dropped_id) for pair in dropped} == {("a", "b"), ("c", "b")}

    added = pairs_from_selection(ranking, add="c")
    assert {(pair.kept_id, pair.dropped_id) for pair in added} == {("c", "a"), ("c", "b")}

    reordered = pairs_from_selection(ranking, order=["c", "a", "b"])
    assert [(pair.kept_id, pair.dropped_id) for pair in reordered] == [("c", "a"), ("a", "b")]

    with pytest.raises(ValueError):
        pairs_from_selection(ranking)


def test_outcomes_stay_descriptive_below_fifty(db):
    for index in range(MIN_OUTCOMES - 1):
        log_outcome(db, outcome="rejected", application_id=index, features={"coverage": 0.4})
    summary = outcome_summary(db)
    assert summary["descriptive_only"] is True
    assert "buckets" not in summary
    assert summary["counts"]["rejected"] == MIN_OUTCOMES - 1
    assert "do not show" in summary["note"]


def test_outcomes_report_buckets_once_there_are_enough(db):
    for index in range(MIN_OUTCOMES):
        log_outcome(
            db,
            outcome="offer" if index % 2 else "rejected",
            application_id=index,
            features={"coverage": 0.8},
        )
    summary = outcome_summary(db)
    assert summary["descriptive_only"] is False
    assert summary["buckets"]["75%+"]["applications"] == MIN_OUTCOMES
    assert summary["buckets"]["75%+"]["interviews"] == MIN_OUTCOMES // 2


def test_unknown_outcome_is_rejected(db):
    with pytest.raises(ValueError):
        log_outcome(db, outcome="ghosted")
