"""Pure metric helpers for the evaluation harness (roadmap Phase 0).

No file or network access in here, so the maths can be unit-tested before a
single labelled posting exists. A prediction is analysis-shaped:

    {"skills": [{"id": "react", "importance": "must" | "nice" | "mentioned"}],
     "role_type": {"label": "cloud-devops" | None}}

A label is hand-written by a person:

    {"role_type": "cloud-devops", "must": ["react"], "nice": ["docker"]}
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence

IMPORTANCE_KEYS = ("must", "nice")


def as_set(values: Iterable[str] | None) -> set[str]:
    """Coerce a list of ids (or None) to a set; duplicates count once."""
    return {str(v) for v in (values or [])}


def precision_recall(
    predicted: Iterable[str] | None,
    actual: Iterable[str] | None,
) -> tuple[float, float]:
    """Precision = share of predictions that are correct; recall = share of labels found.

    No predictions scores precision 0.0 (nothing to be right about). An empty
    label scores recall 1.0, so a posting that simply has no "nice" skills is
    not punished.
    """
    pred, act = as_set(predicted), as_set(actual)
    hits = len(pred & act)
    precision = hits / len(pred) if pred else 0.0
    recall = hits / len(act) if act else 1.0
    return precision, recall


def predicted_ids(prediction: Mapping, importance: str) -> list[str]:
    """Skill ids the extractor marked must/nice, in prediction order."""
    return [
        s["id"]
        for s in prediction.get("skills", [])
        if s.get("importance") == importance and s.get("id")
    ]


def score_posting(prediction: Mapping, label: Mapping) -> dict:
    """Score one posting: precision/recall per importance plus role-type correctness."""
    out: dict = {}
    for key in IMPORTANCE_KEYS:
        precision, recall = precision_recall(predicted_ids(prediction, key), label.get(key))
        out[key] = {"precision": precision, "recall": recall}

    predicted_role = (prediction.get("role_type") or {}).get("label")
    expected_role = label.get("role_type")
    out["role"] = {
        "predicted": predicted_role,
        "expected": expected_role,
        "correct": bool(expected_role) and predicted_role == expected_role,
    }
    return out


def macro_average(values: Sequence[float]) -> float:
    """Unweighted mean; 0.0 for an empty sequence instead of a ZeroDivisionError."""
    return sum(values) / len(values) if values else 0.0


def role_accuracy(scores: Sequence[Mapping]) -> tuple[float, int]:
    """Accuracy over postings that carry a role label; returns (accuracy, n_labelled).

    Unlabelled postings are excluded rather than counted as misses, so the
    number always states how much evidence stands behind it.
    """
    labelled = [s for s in scores if s["role"]["expected"]]
    if not labelled:
        return 0.0, 0
    correct = sum(1 for s in labelled if s["role"]["correct"])
    return correct / len(labelled), len(labelled)


def totals(scores: Sequence[Mapping]) -> dict:
    """Macro precision/recall per importance, plus overall role accuracy."""
    result: dict = {}
    for key in IMPORTANCE_KEYS:
        result[f"{key}_precision"] = macro_average([s[key]["precision"] for s in scores])
        result[f"{key}_recall"] = macro_average([s[key]["recall"] for s in scores])
    accuracy, labelled = role_accuracy(scores)
    result["role_accuracy"] = accuracy
    result["role_labelled"] = labelled
    return result
