"""Facts notes: the only place a number or claim in a summary may come from.

A facts note looks like any other bank note but carries a `claim` in its
frontmatter (roadmap section 5):

    ---
    type: facts
    id: client-projects
    claim: "Delivered 10+ client web projects since 2020"
    tags: ["client-work", "fullstack"]
    source: "vault/bank/experience/freelance-web-dev.md"
    ---

Kate writes these. The composer may quote a claim verbatim; it may never
rephrase one or invent a new number.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from .bank import Note


@dataclass(frozen=True)
class Fact:
    id: str
    claim: str
    tags: tuple[str, ...]
    source: str = ""


def load_facts(notes: Iterable[Note]) -> list[Fact]:
    """Facts notes in deterministic order; notes without a claim are ignored."""
    facts: list[Fact] = []
    for note in notes:
        if note.type != "facts":
            continue
        claim = str(note.data.get("claim") or "").strip()
        if not claim:
            continue
        facts.append(
            Fact(
                id=note.id,
                claim=claim,
                tags=tuple(str(tag).lower() for tag in (note.data.get("tags") or [])),
                source=str(note.data.get("source") or ""),
            )
        )
    return sorted(facts, key=lambda fact: fact.id)


def choose_fact(facts: Sequence[Fact], posting_tags: Sequence[str]) -> Fact | None:
    """Best tag overlap with the posting, ties broken by id so runs repeat."""
    if not facts:
        return None
    wanted = {str(tag).lower() for tag in posting_tags}

    def score(fact: Fact) -> tuple[int, str]:
        return (len(set(fact.tags) & wanted), fact.id)

    return max(facts, key=score)
