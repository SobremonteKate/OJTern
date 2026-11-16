"""Per-posting order for the items inside each Skills group.

A group like `Back end: Node.js, PHP, MySQL, ...` is a fixed bank string, so a
posting asking for REST APIs shows them seventh. This module reorders each
group's existing items so the posting's skills lead, and trims the tail that the
posting never asks for. It only moves and drops substrings that are already in
the bank -- it never adds an item, a tag or a claim, and a posting must-have that
is not in the group's items stays absent (the gap report already names it).
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from .bank import Note
from .taxonomy import Taxonomy

# Keep at most this many items per group. Items that match the posting are
# always kept, even when they alone exceed the cap.
MAX_ITEMS = 7

_IMPORTANCE_RANK = {"must": 0, "nice": 1, "mentioned": 2}
_UNMATCHED = 3
_NO_GROUP = _UNMATCHED + 1


def _wanted_skills(analysis: Mapping) -> dict[str, int]:
    wanted: dict[str, int] = {}
    for skill in analysis.get("skills") or []:
        rank = _IMPORTANCE_RANK.get(str(skill.get("importance")))
        if rank is None:
            continue
        skill_id = str(skill.get("id") or "")
        if not skill_id:
            continue
        current = wanted.get(skill_id)
        wanted[skill_id] = rank if current is None else min(current, rank)
    return wanted


def _item_rank(item: str, wanted: Mapping[str, int], taxonomy: Taxonomy) -> int:
    rank = _NO_GROUP
    for hit in taxonomy.find(item):
        wanted_rank = wanted.get(hit.skill.id)
        if wanted_rank is not None and wanted_rank < rank:
            rank = wanted_rank
    return rank


def plan_skill_groups(
    analysis: Mapping,
    notes: Iterable[Note],
    taxonomy: Taxonomy,
    max_items: int = MAX_ITEMS,
) -> dict[str, dict]:
    """Order and trim each skills note's items for this posting.

    Returns one entry per skills note: the bank order (`before`), the rendered
    order (`items`), what was dropped, and which items lead because the posting
    asks for them.
    """
    wanted = _wanted_skills(analysis)
    plan: dict[str, dict] = {}

    for note in notes:
        if note.type != "skills":
            continue
        before = [item.strip() for item in str(note.data.get("items") or "").split(",") if item.strip()]
        if not before:
            continue

        ranked = [
            (_item_rank(item, wanted, taxonomy), index, item)
            for index, item in enumerate(before)
        ]
        ranked.sort()  # tier first, then the bank's own order

        matched = [item for rank, _, item in ranked if rank != _NO_GROUP]
        rest = [item for rank, _, item in ranked if rank == _NO_GROUP]
        room = max(0, max_items - len(matched))
        items = matched + rest[:room]
        dropped = [item for item in before if item not in items]

        plan[note.id] = {
            "label": note.title,
            "before": before,
            "items": items,
            "matched": matched,
            "dropped": dropped,
            "cap": max_items,
        }

    return plan


def describe_plan(plan: Mapping[str, Mapping]) -> list[str]:
    """Plain lines for the CLI: before, after, and what was trimmed."""
    lines: list[str] = []
    for entry in plan.values():
        changed = entry["items"] != entry["before"]
        if not changed:
            continue
        lines.append(f"{entry['label']}:")
        lines.append("  before: " + ", ".join(entry["before"]))
        lines.append("  after:  " + ", ".join(entry["items"]))
        if entry["dropped"]:
            lines.append("  dropped: " + ", ".join(entry["dropped"]))
        if entry["matched"]:
            lines.append("  posting asked for: " + ", ".join(entry["matched"]))
    return lines
