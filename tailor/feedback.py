"""Learning from the user's own corrections (roadmap Phase 6).

Two kinds of data, deliberately kept separate:
- overrides: pairwise preferences implied by dropping, adding or reordering a
  project ("this one over that one"), stored with the feature vectors that
  produced the choice;
- outcomes: what happened after an application, used for descriptive counts only.

Training is gated and never automatic:
- at least 30 override pairs before any weight is learned,
- a 5-fold cross-validation must show the tuned weights clearly better than the
  defaults, or the defaults stay,
- `suggest_weights()` only returns a proposal; writing data/config.local.yaml is
  a separate, explicit step, and ranking reads it only with --local-weights.

Outcomes are never used to claim causation. Until 50 of them exist the report is
plain counts with no rates at all.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FEEDBACK_DB = ROOT / "data" / "feedback.db"
LOCAL_WEIGHTS_PATH = ROOT / "data" / "config.local.yaml"

FEATURES = ("skill", "tfidf", "semantic", "prior")
MIN_OVERRIDE_PAIRS = 30
MIN_OUTCOMES = 50
IMPROVEMENT_MARGIN = 0.05
OUTCOMES = ("none", "rejected", "oa_interview", "offer")
INTERVIEW_OUTCOMES = ("oa_interview", "offer")

SCHEMA = """
CREATE TABLE IF NOT EXISTS overrides (
  id INTEGER PRIMARY KEY,
  created_at TEXT NOT NULL,
  posting_hash TEXT,
  action TEXT NOT NULL,            -- drop | add | reorder
  kept_id TEXT NOT NULL,
  dropped_id TEXT NOT NULL,
  kept_features TEXT NOT NULL,     -- JSON of the four ranking features
  dropped_features TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outcomes (
  id INTEGER PRIMARY KEY,
  created_at TEXT NOT NULL,
  application_id INTEGER,
  posting_hash TEXT,
  outcome TEXT NOT NULL,           -- none | rejected | oa_interview | offer
  features TEXT,                   -- JSON, e.g. {"coverage": 0.44, "match_score": 44}
  notes TEXT
);
"""


class NotEnoughData(RuntimeError):
    """Too few records to learn anything honestly."""


@dataclass(frozen=True)
class Preference:
    kept_id: str
    kept: Mapping[str, float]
    dropped_id: str
    dropped: Mapping[str, float]


def connect(path: Path | str = DEFAULT_FEEDBACK_DB) -> sqlite3.Connection:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(target)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    return connection


# ---------- logging overrides ----------

def pairs_from_selection(
    ranking: Sequence[Mapping],
    *,
    drop: str | None = None,
    add: str | None = None,
    order: Sequence[str] | None = None,
) -> list[Preference]:
    """Turn one manual edit into explicit pairwise preferences."""
    projects = [entry for entry in ranking if entry.get("type") == "project"]
    by_id = {entry["id"]: entry for entry in projects}

    if drop:
        target = by_id.get(drop)
        if target is None:
            raise ValueError(f"{drop} is not a ranked project")
        return [
            Preference(entry["id"], entry["features"], drop, target["features"])
            for entry in projects
            if entry["id"] != drop
        ]

    if add:
        target = by_id.get(add)
        if target is None:
            raise ValueError(f"{add} is not a ranked project")
        return [
            Preference(add, target["features"], entry["id"], entry["features"])
            for entry in projects
            if entry["id"] != add and entry["score"] > target["score"]
        ]

    if order:
        ids = [project_id for project_id in order if project_id in by_id]
        if len(ids) < 2:
            raise ValueError("order needs at least two known project ids")
        return [
            Preference(first, by_id[first]["features"], second, by_id[second]["features"])
            for first, second in zip(ids, ids[1:])
        ]

    raise ValueError("give exactly one of drop=, add= or order=")


def log_preferences(
    connection: sqlite3.Connection,
    preferences: Sequence[Preference],
    *,
    posting_hash: str | None = None,
    action: str = "drop",
) -> int:
    created = datetime.now().isoformat(timespec="seconds")
    connection.executemany(
        """
        INSERT INTO overrides
          (created_at, posting_hash, action, kept_id, dropped_id, kept_features, dropped_features)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                created, posting_hash, action, pref.kept_id, pref.dropped_id,
                json.dumps(pref.kept), json.dumps(pref.dropped),
            )
            for pref in preferences
        ],
    )
    connection.commit()
    return len(preferences)


def load_preferences(connection: sqlite3.Connection) -> list[Preference]:
    return [
        Preference(
            kept_id=row["kept_id"],
            kept=json.loads(row["kept_features"]),
            dropped_id=row["dropped_id"],
            dropped=json.loads(row["dropped_features"]),
        )
        for row in connection.execute("SELECT * FROM overrides ORDER BY id")
    ]


# ---------- training ----------

def _arrays(pairs: Sequence[Preference]):
    kept = np.array([[pref.kept[name] for name in FEATURES] for pref in pairs], dtype=float)
    dropped = np.array([[pref.dropped[name] for name in FEATURES] for pref in pairs], dtype=float)
    return kept - dropped


def _fit(differences: np.ndarray) -> np.ndarray:
    """Pairwise logistic regression: symmetric (+d, 1) / (-d, 0) rows, no intercept."""
    from sklearn.linear_model import LogisticRegression

    rows = np.vstack([differences, -differences])
    labels = np.concatenate([np.ones(len(differences)), np.zeros(len(differences))])
    model = LogisticRegression(fit_intercept=False, max_iter=1000).fit(rows, labels)
    return model.coef_[0]


def _normalize(vector: np.ndarray) -> dict[str, float]:
    positive = np.clip(vector, 0.0, None)
    total = float(positive.sum())
    if total <= 0:
        raise ValueError("learned weights are degenerate; keep the defaults")
    return {name: float(value / total) for name, value in zip(FEATURES, positive)}


def train_weights(pairs: Sequence[Preference], min_pairs: int = MIN_OVERRIDE_PAIRS) -> dict[str, float]:
    if len(pairs) < min_pairs:
        raise NotEnoughData(
            f"only {len(pairs)} override pairs recorded; at least {min_pairs} are needed "
            "before any weight is suggested"
        )
    return _normalize(_fit(_arrays(pairs)))


def _accuracy(weights: Mapping[str, float] | np.ndarray, differences: np.ndarray) -> float:
    vector = (
        np.array([weights[name] for name in FEATURES], dtype=float)
        if isinstance(weights, Mapping)
        else np.asarray(weights, dtype=float)
    )
    if len(differences) == 0:
        return 0.0
    return float(np.mean(vector @ differences.T > 0))


def cross_validate(
    pairs: Sequence[Preference],
    default_weights: Mapping[str, float],
    folds: int = 5,
    seed: int = 0,
    min_pairs: int = MIN_OVERRIDE_PAIRS,
) -> dict:
    """Compare tuned vs default weight sets on held-out preference pairs."""
    if len(pairs) < min_pairs:
        raise NotEnoughData(f"only {len(pairs)} override pairs recorded; at least {min_pairs} are needed")

    from sklearn.model_selection import KFold

    differences = _arrays(pairs)
    splitter = KFold(n_splits=min(folds, len(differences)), shuffle=True, random_state=seed)
    tuned_scores: list[float] = []
    default_scores: list[float] = []

    for train_index, test_index in splitter.split(differences):
        tuned = _normalize(_fit(differences[train_index]))
        tuned_scores.append(_accuracy(tuned, differences[test_index]))
        default_scores.append(_accuracy(default_weights, differences[test_index]))

    return {
        "folds": len(tuned_scores),
        "pairs": len(differences),
        "tuned_accuracy": round(float(np.mean(tuned_scores)), 3),
        "default_accuracy": round(float(np.mean(default_scores)), 3),
    }


def suggest_weights(
    connection: sqlite3.Connection,
    default_weights: Mapping[str, float],
    min_pairs: int = MIN_OVERRIDE_PAIRS,
    seed: int = 0,
) -> dict:
    """Whole proposal: learned weights, cross-validated comparison, verdict."""
    pairs = load_preferences(connection)
    if len(pairs) < min_pairs:
        raise NotEnoughData(
            f"only {len(pairs)} override pairs recorded; at least {min_pairs} are needed "
            "before tuning is allowed"
        )
    weights = train_weights(pairs, min_pairs)
    comparison = cross_validate(pairs, default_weights, seed=seed, min_pairs=min_pairs)
    clearly_better = comparison["tuned_accuracy"] >= comparison["default_accuracy"] + IMPROVEMENT_MARGIN
    return {"weights": weights, "comparison": comparison, "clearly_better": clearly_better}


def save_local_weights(
    weights: Mapping[str, float],
    path: Path | str = LOCAL_WEIGHTS_PATH,
    meta: Mapping | None = None,
) -> Path:
    """Write config.local.yaml. Never called automatically by analyze or apply."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ranking": {"weights": {name: round(float(weights[name]), 4) for name in FEATURES}},
        "meta": dict(meta or {}),
    }
    target.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return target


def load_local_weights(path: Path | str = LOCAL_WEIGHTS_PATH) -> dict[str, float] | None:
    target = Path(path)
    if not target.is_file():
        return None
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    weights = (data.get("ranking") or {}).get("weights") or {}
    if set(FEATURES) - set(weights):
        return None
    total = sum(float(weights[name]) for name in FEATURES)
    if total <= 0:
        return None
    return {name: float(weights[name]) / total for name in FEATURES}


# ---------- outcomes ----------

def log_outcome(
    connection: sqlite3.Connection,
    *,
    outcome: str,
    application_id: int | None = None,
    posting_hash: str | None = None,
    features: Mapping | None = None,
    notes: str | None = None,
) -> int:
    if outcome not in OUTCOMES:
        raise ValueError(f"unknown outcome {outcome!r}; expected one of {', '.join(OUTCOMES)}")
    cursor = connection.execute(
        """
        INSERT INTO outcomes (created_at, application_id, posting_hash, outcome, features, notes)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            datetime.now().isoformat(timespec="seconds"),
            application_id,
            posting_hash,
            outcome,
            json.dumps(dict(features or {})),
            notes,
        ),
    )
    connection.commit()
    return int(cursor.lastrowid)


def _bucket(coverage: float | None) -> str | None:
    if coverage is None:
        return None
    if coverage < 0.5:
        return "under 50%"
    if coverage < 0.75:
        return "50-74%"
    return "75%+"


def outcome_summary(connection: sqlite3.Connection, min_outcomes: int = MIN_OUTCOMES) -> dict:
    """Counts always; rate-by-coverage only once there are enough records.

    Even then this is descriptive: applications differ in far more than the
    resume, so nothing here supports a causal claim.
    """
    rows = list(connection.execute("SELECT * FROM outcomes ORDER BY id"))
    counts = {outcome: 0 for outcome in OUTCOMES}
    for row in rows:
        counts[row["outcome"]] = counts.get(row["outcome"], 0) + 1

    summary: dict = {
        "total": len(rows),
        "counts": counts,
        "descriptive_only": len(rows) < min_outcomes,
        "note": "Descriptive counts only; they do not show that a resume caused any outcome.",
    }
    if len(rows) >= min_outcomes:
        buckets: dict[str, dict[str, int]] = {name: {"applications": 0, "interviews": 0} for name in ("under 50%", "50-74%", "75%+")}
        for row in rows:
            try:
                coverage = json.loads(row["features"] or "{}").get("coverage")
            except json.JSONDecodeError:
                coverage = None
            name = _bucket(float(coverage) if coverage is not None else None)
            if name is None:
                continue
            buckets[name]["applications"] += 1
            if row["outcome"] in INTERVIEW_OUTCOMES:
                buckets[name]["interviews"] += 1
        summary["buckets"] = buckets
    return summary
