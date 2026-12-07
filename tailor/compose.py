"""Compose a summary from templates without generating text (roadmap Phase 4).

Assembly rules:
- the role phrase comes from data/summary_templates.yaml,
- one proof sentence is a facts claim, copied verbatim,
- the skills sentence lists at most three of the posting's must-haves that the
  bank actually covers,
- the certificate sentence lists bank certificate groups,
- at most 4 sentences and 420 characters, dropping optional sentences in a
  fixed order (certs, then skills) to fit.

verify() then checks the result: every number must appear in a facts note, every
skill named must exist in the bank, and the limits must hold. On any failure the
composer returns the hand-written base summary note and records why.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import yaml

from .bank import Note
from .facts import Fact, choose_fact, load_facts
from .taxonomy import Taxonomy

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEMPLATES_PATH = ROOT / "data" / "summary_templates.yaml"
NUMBER_RE = re.compile(r"\d[\d,]*")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class ComposedSummary:
    text: str
    source: str  # "composed" or "base-summary:<id>"
    checks: dict
    segments: tuple = ()  # sentence -> the bank item it came from


def load_templates(path: Path | str = DEFAULT_TEMPLATES_PATH) -> dict:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not data.get("sentences") or not data.get("roles"):
        raise ValueError(f"{path} is missing sentences or roles")
    return data


def _skill_note_ids(
    notes: Sequence[Note], taxonomy: Taxonomy, skill_ids: Iterable[str]
) -> list[str]:
    """Which notes can back these skills, so each sentence names its sources."""
    wanted = set(skill_ids)
    sources: list[str] = []
    for note in notes:
        if note.type in {"summary", "facts"} or not wanted:
            continue
        ids = {hit.skill.id for hit in taxonomy.find(note.text())}
        for tag in note.data.get("tags") or []:
            ids |= taxonomy.resolve_tag(str(tag))
        if ids & wanted:
            sources.append(note.id)
    return sources


def bank_skill_ids(notes: Iterable[Note], taxonomy: Taxonomy) -> set[str]:
    """Skills the bank can honestly claim: tags resolved to ids plus text matches."""
    ids: set[str] = set()
    for note in notes:
        if note.type in {"summary", "facts"}:
            continue  # prose, not evidence of a skill
        for tag in note.data.get("tags") or []:
            ids |= taxonomy.resolve_tag(str(tag))
        ids |= {hit.skill.id for hit in taxonomy.find(note.text())}
    return ids


def _article(phrase: str) -> str:
    return "an" if phrase.strip()[:1].lower() in "aeiou" else "a"


def _sentences(text: str) -> list[str]:
    return [part for part in SENTENCE_SPLIT_RE.split(text.strip()) if part.strip()]


def verify(
    text: str,
    *,
    facts: Sequence[Fact],
    bank_skills: Iterable[str],
    taxonomy: Taxonomy,
    max_sentences: int,
    max_chars: int,
    exempt_phrases: Sequence[str] = (),
) -> list[str]:
    """Return reasons the summary is not trustworthy; empty list means it passed.

    `exempt_phrases` holds template wording such as the role phrase: "seeking an
    IT support internship" names a role, not a claimed skill, so the dictionary
    hit it causes is not evidence of fabrication.
    """
    reasons: list[str] = []
    if not text.strip():
        reasons.append("summary is empty")
        return reasons

    if len(text) > max_chars:
        reasons.append(f"{len(text)} characters exceeds the {max_chars} limit")
    sentence_count = len(_sentences(text))
    if sentence_count > max_sentences:
        reasons.append(f"{sentence_count} sentences exceeds the {max_sentences} limit")

    fact_numbers = {number for fact in facts for number in NUMBER_RE.findall(fact.claim)}
    for number in NUMBER_RE.findall(text):
        if number not in fact_numbers:
            reasons.append(f"number {number} does not appear in any facts note")

    scan_text = text
    for phrase in exempt_phrases:
        if phrase:
            scan_text = scan_text.replace(phrase, " ")

    known_skills = set(bank_skills)
    for hit in taxonomy.find(scan_text):
        if hit.skill.id not in known_skills:
            reasons.append(f"skill {hit.skill.id} is not in the bank")
    return reasons


def _base_summary(notes: Sequence[Note], posting_tags: Sequence[str]) -> Note | None:
    summaries = [note for note in notes if note.type == "summary"]
    if not summaries:
        return None
    wanted = {str(tag).lower() for tag in posting_tags}

    def overlap(note: Note) -> int:
        return len({str(tag).lower() for tag in (note.data.get("tags") or [])} & wanted)

    return max(summaries, key=lambda note: (overlap(note), -len(note.id)))


def compose_summary(
    analysis: Mapping,
    notes: Sequence[Note],
    taxonomy: Taxonomy,
    templates: Mapping | None = None,
    facts: Sequence[Fact] | None = None,
) -> ComposedSummary:
    """Build, verify and (if needed) replace the summary; never invent text."""
    templates = templates or load_templates()
    limits = templates.get("limits") or {}
    max_sentences = int(limits.get("max_sentences", 4))
    max_chars = int(limits.get("max_chars", 420))

    role_label = str((analysis.get("role_type") or {}).get("label") or "default")
    role_phrase = (templates["roles"].get(role_label) or templates["roles"]["default"])
    posting_tags = [str(tag) for tag in analysis.get("tags") or []]

    covered = bank_skill_ids(notes, taxonomy)
    covered_skills = [skill for skill in analysis.get("skills") or [] if skill["id"] in covered][:3]
    skill_names = [str(skill.get("name") or skill["id"]) for skill in covered_skills]

    cert_notes = [note for note in notes if note.type == "certs"]
    wanted = {str(tag).lower() for tag in posting_tags}
    matching_certs = [note for note in cert_notes if wanted & {str(t).lower() for t in (note.data.get("tags") or [])}]
    # A certificate sentence names certificates: only groups relevant to the
    # posting, never awards, never labels carrying dates (numbers must come from
    # facts notes). No relevant group means no certificate sentence at all.
    cert_labels = [
        str(note.data.get("label") or note.title)
        for note in matching_certs
        if not NUMBER_RE.search(str(note.data.get("label") or note.title))
        and "award" not in str(note.data.get("label") or note.title).lower()
    ][:3]

    # "Hands-on with Cybersecurity ... Certified in Cybersecurity" reads badly.
    if skill_names:
        spoken = ", ".join(skill_names).lower()
        cert_labels = [label for label in cert_labels if label.lower() not in spoken]

    facts = list(facts if facts is not None else load_facts(notes))

    # No facts note means no proof sentence: an imported resume has none, and
    # inventing one would break the rule that every number comes from a note.
    fact = None
    if facts:
        # If a certificate sentence already lists the certifications, do not also
        # quote a certification claim as the proof sentence.
        proof_candidates = facts
        if cert_labels:
            proof_candidates = [item for item in facts if "certif" not in item.claim.lower()] or facts
        # A proof sentence that repeats the skills sentence reads like padding.
        if skill_names:
            names = [name.lower() for name in skill_names]
            proof_candidates = [
                candidate
                for candidate in proof_candidates
                if not any(name in candidate.claim.lower() for name in names)
            ] or proof_candidates
        fact = choose_fact(proof_candidates, posting_tags)

    role_sentence = str(templates["sentences"]["role"]).format(
        article=_article(role_phrase), role=role_phrase
    )
    fact_sentence = fact.claim.rstrip(".") + "." if fact else ""
    skills_sentence = (
        str(templates["sentences"]["skills"]).format(skills=", ".join(skill_names))
        if skill_names
        else ""
    )
    certs_sentence = (
        str(templates["sentences"]["certs"]).format(certs=", ".join(cert_labels))
        if cert_labels
        else ""
    )

    # Each sentence keeps the bank item it came from, so the UI can show the
    # source on hover instead of asking anyone to trust the paragraph.
    skill_sources = _skill_note_ids(notes, taxonomy, [s["id"] for s in covered_skills])
    parts: list[dict] = [
        {
            "text": role_sentence,
            "source": {
                "kind": "template",
                "id": "data/summary_templates.yaml",
                "label": "role sentence template",
            },
        }
    ]
    if fact_sentence:
        parts.append(
            {
                "text": fact_sentence,
                "source": {
                    "kind": "facts",
                    "id": fact.id,
                    "label": f"facts note {fact.id}",
                    "note": fact.source,
                },
            }
        )
    if skills_sentence:
        parts.append(
            {
                "text": skills_sentence,
                "source": {
                    "kind": "skills",
                    "ids": skill_sources,
                    "label": "skill notes: " + ", ".join(skill_sources) if skill_sources else "bank skill notes",
                },
            }
        )
    if certs_sentence:
        parts.append(
            {
                "text": certs_sentence,
                "source": {
                    "kind": "certs",
                    "ids": [note.id for note in matching_certs],
                    "label": "certificate notes: " + ", ".join(note.id for note in matching_certs),
                },
            }
        )

    # Drop optional sentences in a fixed order until the limits fit.
    optional_order = ["certs", "skills"]
    while len(parts) > max_sentences or len(" ".join(p["text"] for p in parts)) > max_chars:
        if not optional_order:
            break
        drop = optional_order.pop(0)
        if drop == "certs" and certs_sentence:
            parts = [part for part in parts if part["text"] != certs_sentence]
            cert_labels = []
        elif drop == "skills" and skills_sentence:
            parts = [part for part in parts if part["text"] != skills_sentence]
            skill_names = []

    # With no facts note the only content is what the posting and the bank agree
    # on. A lone role sentence says nothing about the person, so in that case the
    # resume's own summary is the better answer.
    if fact is None and len(parts) == 1:
        fallback = _base_summary(notes, posting_tags)
        fallback_text = str(fallback.data.get("text") or "").strip() if fallback else ""
        if fallback_text and fallback:
            source = {
                "kind": "summary",
                "id": fallback.id,
                "label": f"summary note {fallback.id}",
            }
            return ComposedSummary(
                text=fallback_text,
                source=f"base-summary:{fallback.id}",
                checks={
                    "passed": True,
                    "reasons": [],
                    "used": {"fact": None, "skills": [], "cert_groups": []},
                    "mode": "summary-note",
                },
                segments=(({"text": fallback_text, "source": source}),),
            )
        return ComposedSummary(
            text="",
            source="none",
            checks={
                "passed": True,
                "reasons": [],
                "used": {"fact": None, "skills": [], "cert_groups": []},
                "mode": "no-facts",
            },
            segments=(),
        )

    segments = tuple(parts)
    text = " ".join(part["text"].strip() for part in parts if part["text"].strip())
    reasons = verify(
        text,
        facts=facts,
        bank_skills=covered,
        taxonomy=taxonomy,
        max_sentences=max_sentences,
        max_chars=max_chars,
        exempt_phrases=(role_sentence,),
    )

    used = {
        "fact": fact.id if fact else None,
        "skills": [skill["id"] for skill in covered_skills][: len(skill_names)],
        "cert_groups": cert_labels,
    }

    if reasons:
        fallback = _base_summary(notes, posting_tags)
        fallback_text = str(fallback.data.get("text") or "") if fallback else ""
        fallback_source = {
            "kind": "summary",
            "id": fallback.id if fallback else "none",
            "label": f"hand-written summary note {fallback.id}" if fallback else "no summary source",
        }
        return ComposedSummary(
            text=fallback_text,
            source=f"base-summary:{fallback.id}" if fallback else "none",
            checks={"passed": False, "reasons": reasons, "used": used},
            segments=(({"text": fallback_text, "source": fallback_source},) if fallback_text else ()),
        )

    return ComposedSummary(
        text=text,
        source="composed",
        checks={"passed": True, "reasons": [], "used": used},
        segments=segments,
    )
