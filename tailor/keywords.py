"""ATS keyword coverage: do the posting's must-haves literally appear in the PDF?

This is a measurement only. It never writes a claim, never edits the resume and
never touches the bank: it reads the finished docx, looks for each must-have
skill by name, and says whether it appears as posted, under a different name the
dictionary recognises, or not at all.

"Under a different name" is the useful case: the posting says "REST APIs" and
the resume says "RESTful APIs". The dictionary already knows they are the same
skill, so the report can name both spellings instead of showing a false miss --
and it still never invents the term.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence

from .audit import extract_paragraphs
from .taxonomy import Taxonomy


def _normalise(term: str) -> str:
    return " ".join(str(term).lower().replace("-", " ").split())


def _posting_term(skill: Mapping, taxonomy: Taxonomy) -> str:
    """The wording the posting itself used, when the evidence sentence has it."""
    evidence = str(skill.get("evidence") or "")
    for hit in taxonomy.find(evidence):
        if hit.skill.id == skill.get("id"):
            return hit.matched
    return str(skill.get("name") or skill.get("id") or "")


def keyword_coverage(
    docx_path: Path | str,
    analysis: Mapping,
    taxonomy: Taxonomy,
) -> dict:
    """Report must-have skills found in the rendered document, and those missing."""
    paragraphs = extract_paragraphs(docx_path)

    found: dict[str, dict] = {}
    for paragraph in paragraphs:
        for hit in taxonomy.find(paragraph):
            if hit.skill.id not in found:
                found[hit.skill.id] = {"term": hit.matched, "context": paragraph}

    musts = [
        skill
        for skill in analysis.get("skills") or []
        if skill.get("importance") == "must"
    ]

    rows: list[dict] = []
    covered = 0
    for skill in musts:
        skill_id = str(skill["id"])
        posting_term = _posting_term(skill, taxonomy)
        hit = found.get(skill_id)
        if hit is None:
            rows.append(
                {
                    "id": skill_id,
                    "name": str(skill.get("name") or skill_id),
                    "status": "missing",
                    "found": None,
                    "posting_term": posting_term,
                    "evidence": str(skill.get("evidence") or ""),
                }
            )
            continue

        covered += 1
        same = _normalise(hit["term"]) == _normalise(posting_term)
        rows.append(
            {
                "id": skill_id,
                "name": str(skill.get("name") or skill_id),
                "status": "named" if same else "renamed",
                "found": hit["term"],
                "posting_term": posting_term,
                "context": hit["context"],
            }
        )

    total = len(musts)
    return {
        "coverage": round(covered / total, 3) if total else 1.0,
        "covered": covered,
        "must_total": total,
        "missing": [row["id"] for row in rows if row["status"] == "missing"],
        "skills": rows,
    }
