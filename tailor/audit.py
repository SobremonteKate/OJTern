"""Audit the rendered docx: every number and skill must trace to the bank.

`verify()` guards the composed summary. This guards the whole file, including
bullets Kate edits in the UI, because the same rule should hold everywhere: a
number is allowed when it appears in a bank note or facts note, and a skill is
allowed when some bank note can back it. Contact details come from profile.json
(which Python never reads), so contact-looking lines are skipped rather than
guessed at.

Deterministic and offline: it only reads the docx and the Markdown bank.
"""

from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from .bank import Note
from .compose import bank_skill_ids
from .taxonomy import Taxonomy

NUMBER_RE = re.compile(r"\d[\d,]*")
TAG_RE = re.compile(r"<[^>]+>")
# Lines that belong to the contact block, which profile.json supplies.
CONTACT_RE = re.compile(
    r"@|https?://|www\.|linkedin|github|portfolio|\+\d|\(\d{2,}\)|\b\d{3,}[\s-]\d{3,}|(?<!\d)\d{7,}(?!\d)",
    re.IGNORECASE,
)

# Frontmatter fields that state something about the person. Metadata such as
# `order` or `weight` is deliberately excluded so it cannot mask a claim.
PROSE_FIELDS = (
    "title", "label", "tech", "org", "degree", "school", "items", "text",
    "dates", "claim", "name", "url",
)


class AuditError(RuntimeError):
    """The docx could not be read."""


def extract_paragraphs(docx_path: Path | str) -> list[str]:
    """Plain paragraphs from the rendered docx, run text joined per paragraph."""
    path = Path(docx_path)
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml").decode("utf-8", errors="replace")
    except (KeyError, OSError, zipfile.BadZipFile) as error:
        raise AuditError(f"cannot read {path.name}: {error}") from error

    xml = xml.replace("</w:p>", "\n").replace("<w:tab/>", "\t").replace("<w:br/>", "\n")
    text = html.unescape(TAG_RE.sub("", xml))
    paragraphs = [" ".join(chunk.split()) for chunk in text.split("\n")]
    return [paragraph for paragraph in paragraphs if paragraph]


def _numbers_in(value) -> set[str]:
    if isinstance(value, str):
        return set(NUMBER_RE.findall(value))
    if isinstance(value, (list, tuple, set)):
        found: set[str] = set()
        for item in value:
            found |= _numbers_in(item)
        return found
    if isinstance(value, Mapping):
        found = set()
        for item in value.values():
            found |= _numbers_in(item)
        return found
    return set()


def _allowed_numbers(notes: Sequence[Note]) -> set[str]:
    allowed: set[str] = set()
    for note in notes:
        allowed.update(NUMBER_RE.findall(note.text()))
        for field in PROSE_FIELDS:
            value = note.data.get(field)
            if value is not None:
                allowed |= _numbers_in(value)
    return allowed


def audit_document(
    docx_path: Path | str,
    notes: Iterable[Note],
    taxonomy: Taxonomy,
    verified_summary: str = "",
    verified_sentences: Sequence[str] = (),
    exempt_lines: Sequence[str] = (),
) -> dict:
    """Check every rendered number and skill against the bank; report what fails."""
    paragraphs = extract_paragraphs(docx_path)
    notes = list(notes)
    allowed_numbers = _allowed_numbers(notes)
    allowed_skills = bank_skill_ids(notes, taxonomy)

    # The summary already passed verify(); auditing it twice would only produce
    # the same role-phrase exemption questions again.
    skipped = {" ".join(text.split()) for text in (*verified_sentences, verified_summary) if text.strip()}
    # The renderer records the lines it filled from profile.json. Python never
    # reads that file, so a headline such as "Full Stack Developer" is the
    # person's own wording and cannot be judged against the bank.
    skipped |= {" ".join(line.split()) for line in exempt_lines if line.strip()}

    violations: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    numbers_checked = 0
    skills_checked = 0

    for paragraph in paragraphs:
        if paragraph in skipped or CONTACT_RE.search(paragraph):
            continue

        for number in NUMBER_RE.findall(paragraph):
            numbers_checked += 1
            if number in allowed_numbers:
                continue
            key = ("number", number, paragraph)
            if key not in seen:
                seen.add(key)
                violations.append({"kind": "number", "value": number, "context": paragraph})

        for hit in taxonomy.find(paragraph):
            skills_checked += 1
            if hit.skill.id in allowed_skills:
                continue
            key = ("skill", hit.skill.id, paragraph)
            if key not in seen:
                seen.add(key)
                violations.append(
                    {
                        "kind": "skill",
                        "value": hit.skill.id,
                        "name": hit.skill.name,
                        "context": paragraph,
                    }
                )

    return {
        "ok": not violations,
        "violations": violations,
        "checked": {
            "paragraphs": len(paragraphs),
            "numbers": numbers_checked,
            "skills": skills_checked,
            "bank_numbers": len(allowed_numbers),
            "bank_skills": len(allowed_skills),
        },
    }
