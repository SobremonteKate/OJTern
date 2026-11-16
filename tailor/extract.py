"""Extract skills, importance and evidence from a posting (roadmap Phase 1).

Rules only: the dictionary decides what a skill is, the section and cue words
decide how important it is, and the sentence it came from is kept as evidence
so every claim stays traceable.
"""

from __future__ import annotations

import re

from .clean import clean
from .taxonomy import Taxonomy

# Words that mark a sentence as "you need this" or "this is a bonus". Kept small
# and literal: guessing wider would quietly inflate must-have counts.
MUST_CUES = re.compile(
    r"\b(?:required|requirements?|must(?:\s+have)?|proficien(?:t|cy)|minimum|"
    r"at least|hands[- ]on|strong)\b",
    re.IGNORECASE,
)
NICE_CUES = re.compile(
    r"\b(?:preferred|preferably|nice to have|bonus|a plus|plus|desired|desirable|"
    r"good to have|advantage)\b",
    re.IGNORECASE,
)

RANK = {"must": 3, "nice": 2, "mentioned": 1}


def decide_importance(section: str, sentence: str) -> str:
    """Importance of a skill mentioned in this sentence.

    A "preferred" cue beats the section it sits in (postings often put bonuses
    under Requirements), and a must cue beats everything else.
    """
    nice_cue = NICE_CUES.search(sentence)
    must_cue = MUST_CUES.search(sentence)
    if nice_cue and not must_cue:
        return "nice"
    if must_cue:
        return "must"
    if section == "requirements":
        return "must"
    if section == "preferred":
        return "nice"
    return "mentioned"


def analyze(
    raw_text: str,
    taxonomy: Taxonomy,
    role_typer=None,
    method: str = "blend",
) -> dict:
    """Return {"skills": [...], "tags": [...]} for one posting.

    One entry per skill: the strongest importance wins, with the sentence that
    first justified it as evidence. Passing a RoleTyper adds "role_type"
    (Phase 2); without one the output is skills only.
    """
    cleaned = clean(raw_text)
    found: dict[str, dict] = {}

    for sentence in cleaned.sentences:
        for hit in taxonomy.find(sentence.text):
            importance = decide_importance(sentence.section, sentence.text)
            current = found.get(hit.skill.id)
            if current is None:
                found[hit.skill.id] = {
                    "id": hit.skill.id,
                    "name": hit.skill.name,
                    "category": hit.skill.category,
                    "importance": importance,
                    "evidence": sentence.text,
                    "section": sentence.section,
                }
            elif RANK[importance] > RANK[current["importance"]]:
                current["importance"] = importance
                current["evidence"] = sentence.text
                current["section"] = sentence.section

    skills = sorted(found.values(), key=lambda s: (-RANK[s["importance"]], s["id"]))
    analysis = {"skills": skills, "tags": [s["id"] for s in skills]}
    if role_typer is not None:
        analysis["role_type"] = role_typer.classify(cleaned, skills, method=method)
    return analysis
