"""Discover skill terms the dictionary does not know yet (roadmap Phase 1).

YAKE pulls keywords out of the posting; anything already covered by the
dictionary or the bank is dropped. The result is written to a review file and
is NEVER added to data/skills.yaml automatically -- the dictionary grows only
when the user approves an entry.
"""

from __future__ import annotations

from pathlib import Path

from .clean import clean
from .taxonomy import Taxonomy

# Words that make a YAKE n-gram look like a sentence fragment rather than a
# skill ("modules and container"). Cheap filter, keeps the review file useful.
STOPWORDS = frozenset(
    "a an and are as at be by for from in is of on or that the this to with your our".split()
)


def discover(
    raw_text: str,
    taxonomy: Taxonomy,
    known_terms: set[str] | None = None,
    limit: int = 25,
) -> list[tuple[str, float]]:
    """Return (term, yake_score) pairs, best first; lower score means more relevant."""
    import yake  # local import: only the candidate report needs YAKE

    cleaned = clean(raw_text)
    # Keep YAKE's sentence splitter honest: every sentence ends with a period,
    # otherwise it builds n-grams across sentence ends ("Makati Help maintain").
    text = " ".join(sentence.text.rstrip(".!?;") + "." for sentence in cleaned.sentences)
    if not text.strip():
        return []

    extractor = yake.KeywordExtractor(lan="en", n=2, dedupLim=0.9, top=max(limit * 4, 40))
    known = {term.lower() for term in (known_terms or set())}

    terms: list[tuple[str, float]] = []
    for term, score in extractor.extract_keywords(text):
        candidate = " ".join(term.split())
        if len(candidate) < 3:
            continue
        if any(token in STOPWORDS for token in candidate.lower().split()):
            continue
        if candidate.lower() in known:
            continue
        if taxonomy.find(candidate):
            continue  # already covered by a dictionary skill
        terms.append((candidate, float(score)))
        if len(terms) >= limit:
            break
    return terms


def write_candidate_file(path: str | Path, terms: list[tuple[str, float]], source: str) -> Path:
    """Write the review file; tab-separated so it is easy to skim and diff."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# Candidate skills from {source}",
        "# Lower YAKE score means more relevant. Review by hand; nothing is added automatically.",
        "",
    ]
    lines.extend(f"{term}\t{score:.4f}" for term, score in terms)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target
