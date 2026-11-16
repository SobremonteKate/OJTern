"""Gap analysis: must-have skills the bank cannot back up (roadmap Phase 5).

A skill counts as covered only when some bank note can honestly claim it, using
the same evidence rule as the summary composer (tags resolved through the
dictionary, plus skills found in note text). Anything else becomes a
missing_skill with the posting sentence that asked for it.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from .bank import Note
from .compose import bank_skill_ids
from .taxonomy import Taxonomy


def find_gaps(
    analysis: Mapping,
    notes: Sequence[Note],
    taxonomy: Taxonomy,
) -> dict:
    """Return missing must-haves plus the share of musts the bank covers."""
    covered = bank_skill_ids(notes, taxonomy)
    musts = [skill for skill in analysis.get("skills") or [] if skill.get("importance") == "must"]

    missing = [
        {
            "id": skill["id"],
            "name": skill.get("name") or skill["id"],
            "evidence": skill.get("evidence", ""),
        }
        for skill in musts
        if skill["id"] not in covered
    ]
    total = len(musts)
    return {
        "missing_skills": missing,
        "coverage": round((total - len(missing)) / total, 3) if total else 1.0,
        "must_total": total,
        "must_covered": total - len(missing),
    }
