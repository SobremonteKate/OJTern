"""Compose a summary from templates without generating text (roadmap Phase 4).

Assembly rules:
- the role phrase comes from data/summary_templates.yaml,
- one or two proof sentences are copied verbatim from the bank: a facts note
  first, then a sentence from an experience bullet when the bank has no facts
  notes (an imported resume never has any),
- the skills sentence names up to four of the posting's skills that the bank
  covers, tools before technical practices before qualities,
- the certificate sentence names the certificates themselves, read from the
  relevant certificate notes' `items` (issuer in brackets, dates dropped) and
  falling back to the note's label when it has no items. A note is relevant when
  its tags match the posting's tags directly or through the dictionary, or when
  it is marked `always` (a certificate the bank cannot classify prints
  everywhere),
- at most 4 sentences and 420 characters. When that does not fit, the least
  relevant certificate goes first, then the second proof sentence, then the
  lowest-ranked skill -- one at a time, so a long certificate list still leaves
  one certificate instead of none,
- with no proof sentence the resume's own summary note is kept instead of a
  role phrase followed by a list of skill names. That paragraph is the person's
  own writing, so it is not held to the composer's limits, but it is checked
  against the bank: a number no note supports, or a skill no note backs, is
  reported instead of silently passed.

verify() then checks the result: every number must appear in the bank item it
was copied from, every skill named must exist in the bank, and the limits must
hold. On any failure the composer returns the hand-written base summary note and
records why.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import yaml

from .bank import TEXT_FIELDS, Note
from .facts import Fact, load_facts
from .taxonomy import Taxonomy

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEMPLATES_PATH = ROOT / "data" / "summary_templates.yaml"
# "1,000" is one number; the comma in "Python Essentials 2, Subnetting" is not.
# The looser `\d[\d,]*` compared "2," with "2" and failed the number check.
NUMBER_RE = re.compile(r"\d+(?:,\d{3})*")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

# A skills sentence may only name something a recruiter can act on. "Hands-on
# with Attention to detail" and "Hands-on with Back end" were what made the
# paragraph read like a machine: a quality and a section heading are not tools.
# A certificate note can be an awards section (an imported resume files honors
# and awards under the same type), and an award is not a certificate.
AWARD_WORDS = ("award", "honor", "achievement")
CERT_WORDS = ("certif", "license", "licence", "training", "workshop")
VAGUE_CATEGORIES = {"process", "admin-va"}
VAGUE_IDS = {"frontend", "backend"}
# A technical practice is real work, but it is not something you hold: "Hands-on
# with Deployment" reads no better than "Hands-on with Communication". These
# still appear when the bank has no tool for the posting, sorted after tools.
CONCEPT_IDS = {
    "api-design",
    "caching",
    "ci-cd",
    "database-design",
    "deployment",
    "infrastructure-as-code",
    "load-balancing",
    "logging",
    "monitoring",
    "observability",
    "qa",
    "research-skills",
    "technical-documentation",
    "test-automation",
}
IMPORTANCE_RANK = {"must": 3, "nice": 2, "mentioned": 1}
MAX_SKILLS = 4
MAX_CERTS = 3
MAX_EVIDENCE = 2
EVIDENCE_MIN_CHARS = 40
EVIDENCE_MAX_CHARS = 190

# Words in brackets that describe how or where a certificate was earned rather
# than who issued it: "AWS Certified Practitioner (Remote)" is not issued by a
# company called Remote.
CONTEXT_BRACKETS = frozenset(
    {
        "remote",
        "online",
        "onsite",
        "hybrid",
        "virtual",
        "self paced",
        "in progress",
        "pending",
        "expired",
        "optional",
    }
)

# Frontmatter fields that state something about the person. Metadata such as
# `order` or `weight` is deliberately excluded so it cannot mask a claim.
BANK_NUMBER_FIELDS = TEXT_FIELDS + ("claim", "dates")


@dataclass(frozen=True)
class ComposedSummary:
    text: str
    source: str  # "composed", "base-summary:<id>" or "none"
    checks: dict
    segments: tuple = ()  # sentence -> the bank item it came from


@dataclass(frozen=True)
class Proof:
    """A sentence copied from the bank, with the note it came from."""

    text: str
    kind: str  # "facts" or "experience"
    note_id: str
    tags: tuple[str, ...] = ()
    label: str = ""
    weight: float = 0.0
    hits: tuple[str, ...] = ()


STOPWORDS = frozenset(
    "a an and the to of in for with on at from as is are be by or my i we you your "
    "their our this that it its into while when so not".split()
)
WORD_RE = re.compile(r"[a-z0-9+#.]+")


def _words(text: str) -> set[str]:
    return {word for word in WORD_RE.findall(text.lower()) if word not in STOPWORDS}


def _posting_words(analysis: Mapping) -> set[str]:
    """Words the posting itself uses: tags, skill names and their sentences."""
    words: set[str] = set()
    for tag in analysis.get("tags") or []:
        words |= _words(str(tag))
    for skill in analysis.get("skills") or []:
        words |= _words(str(skill.get("name") or ""))
        words |= _words(str(skill.get("evidence") or ""))
    return words


def load_templates(path: Path | str = DEFAULT_TEMPLATES_PATH) -> dict:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not data.get("sentences") or not data.get("roles"):
        raise ValueError(f"{path} is missing sentences or roles")
    return data


def _note_skill_ids(notes: Iterable[Note], taxonomy: Taxonomy) -> dict[str, set[str]]:
    """The dictionary skills each note can back, from its tags and its text.

    Summary and facts notes are prose, not evidence of a skill, so they are left
    out. This is computed once per composition: the skills sentence, its sources
    and the verification all read the same map.
    """
    found: dict[str, set[str]] = {}
    for note in notes:
        if note.type in {"summary", "facts"}:
            continue
        ids: set[str] = set()
        for tag in note.data.get("tags") or []:
            ids |= taxonomy.resolve_tag(str(tag))
        ids |= {hit.skill.id for hit in taxonomy.find(note.text())}
        found[note.id] = ids
    return found


def bank_skill_ids(notes: Iterable[Note], taxonomy: Taxonomy) -> set[str]:
    """Skills the bank can honestly claim: tags resolved to ids plus text matches."""
    return set().union(*_note_skill_ids(notes, taxonomy).values())


def _skill_note_ids(note_ids: Mapping[str, set[str]], skill_ids: Iterable[str]) -> list[str]:
    """Which notes can back these skills, so each sentence names its sources."""
    wanted = set(skill_ids)
    return [note_id for note_id, ids in note_ids.items() if ids & wanted]


def _split_items(text: str) -> list[str]:
    """Split a bank `items` field on the separators outside parentheses.

    "Ethical Hacker and Introduction to Cybersecurity (Cisco Networking
    Academy, Mar 2025)" is one certificate, not two: the comma belongs to the
    issuer.
    """
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")" and depth:
            depth -= 1
        if char in ",;" and not depth:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def _is_initialism(bracketed: str, name: str) -> bool:
    """True when the brackets spell the credential's own initials.

    "Certified Public Accountant (CPA)" ends with an abbreviation of the name,
    so the brackets are part of the certificate, not its issuer. "Data Analytics
    NC III (TESDA)" has no such relation, so TESDA there is a real issuer.
    """
    letters = re.sub(r"[^A-Za-z]", "", bracketed)
    if not letters or not letters.isupper() or not 2 <= len(letters) <= 6:
        return False
    words = [
        word
        for word in re.findall(r"[A-Za-z]+", name)
        if word.lower() not in {"of", "and", "the", "in", "for", "with"}
    ]
    initials = "".join(word[0] for word in words).upper()
    return letters in initials


def _cert_issuer(bracketed: str, name: str = "") -> str:
    """The issuer inside a certificate's brackets, or "" when there is none.

    Dates and context notes are not issuers, and an initialism of the name is
    part of the name: naming "Certified Public Accountant (CPA)" as if CPA
    issued it would read as a mistake.
    """
    pieces = [piece.strip() for piece in bracketed.split(",")]
    pieces = [piece for piece in pieces if piece and not NUMBER_RE.search(piece)]
    if not pieces:
        return ""
    issuer = ", ".join(pieces)
    if re.sub(r"[\s-]+", " ", issuer.lower()) in CONTEXT_BRACKETS:
        return ""
    if _is_initialism(issuer, name):
        return ""
    return issuer


def _cert_entries(items: str) -> list[tuple[str, str]]:
    """(name, issuer) pairs that are written in this `items` field. No guessing.

    A bank item reads "Data Analytics NC III (TESDA)", so the name is the text
    before the brackets and the issuer is what is inside them. An imported bank
    keeps its group headings in the same field, which is why a heading is peeled
    off and an awards heading is dropped instead of being named as a certificate.
    """
    entries: list[tuple[str, str]] = []
    for segment in _split_items(items):
        heading, colon, rest = segment.partition(":")
        if colon and len(heading) <= 40 and not NUMBER_RE.search(heading):
            if "award" in heading.lower():
                # Awards close an imported list, and the names that follow a
                # heading are still part of it.
                break
            segment = rest.strip()
        match = re.match(r"^(?P<name>.*?)\s*\((?P<issuer>[^()]*)\)\s*$", segment)
        if match:
            name = match.group("name").strip()
            issuer = _cert_issuer(match.group("issuer"), name)
        else:
            name, issuer = segment, ""
        if len(name) < 4:
            continue
        entries.append((name, issuer))
    return entries


def _certificate_names(
    matching_certs: Sequence[Note], skill_names: Sequence[str]
) -> list[tuple[str, str]]:
    """(sentence text, note id) for each certificate worth naming, best first.

    The caller has already decided which notes are relevant. The name is always
    bank text: the certificate names from `items` when there are any, and the
    note's own label when there are none.
    """
    spoken = ", ".join(skill_names).lower()
    chosen: list[tuple[str, str]] = []
    seen: set[str] = set()
    for note in matching_certs:
        label = str(note.data.get("label") or note.title)
        lowered = label.lower()
        if any(word in lowered for word in AWARD_WORDS) and not any(
            word in lowered for word in CERT_WORDS
        ):
            continue  # an awards note, whatever is written inside it
        items = str(note.data.get("items") or "").strip()
        if items:
            entries = _cert_entries(items)
        else:
            # A date in a bare label would be a number no facts note backs.
            entries = [] if NUMBER_RE.search(label) or "award" in label.lower() else [(label, "")]
        for name, issuer in entries:
            text = f"{name} ({issuer})" if issuer else name
            if text.lower() in seen or text.lower() in spoken:
                continue
            seen.add(text.lower())
            chosen.append((text, note.id))
    return chosen


def _tag_hits(tags, taxonomy: Taxonomy) -> set[str]:
    """Dictionary ids behind a list of tags, however the tag is worded."""
    ids: set[str] = set()
    for tag in tags or []:
        ids |= taxonomy.resolve_tag(str(tag))
    return ids


def _cert_candidates(
    notes: Sequence[Note], analysis: Mapping, taxonomy: Taxonomy
) -> list[Note]:
    """Certificate notes worth naming for this posting, most relevant first.

    A note is relevant when one of its tags is one of the posting's tags
    (exactly as written, or both resolving to the same dictionary skill, so a
    posting asking for "Amazon Web Services" still reaches an `aws` note). An
    uploaded resume has no tags at all, so its certificate note is marked
    `always`: it is already printed on every rendered resume and it is the only
    certificate evidence that bank has.
    """
    wanted_tags = {str(tag).lower() for tag in analysis.get("tags") or []}
    wanted_ids = _tag_hits(analysis.get("tags"), taxonomy) | {
        str(skill.get("id"))
        for skill in analysis.get("skills") or []
        if skill.get("importance") in {"must", "nice"}
    }
    posting_words = _posting_words(analysis)

    def overlap(note: Note) -> int:
        tags = {str(tag).lower() for tag in note.data.get("tags") or []}
        return len(tags & wanted_tags) + len(_tag_hits(tags, taxonomy) & wanted_ids)

    def word_hits(note: Note) -> int:
        return len(_words(note.text()) & posting_words)

    certs = [note for note in notes if note.type == "certs"]
    tagged = sorted(
        (note for note in certs if overlap(note)),
        key=lambda note: (-overlap(note), -word_hits(note), note.id),
    )
    always = sorted(
        (note for note in certs if note.data.get("always") and note not in tagged),
        key=lambda note: (-word_hits(note), note.id),
    )
    if not tagged:
        return always
    return tagged + always


def _article(phrase: str) -> str:
    return "an" if phrase.strip()[:1].lower() in "aeiou" else "a"


def _sentences(text: str) -> list[str]:
    return [part for part in SENTENCE_SPLIT_RE.split(text.strip()) if part.strip()]


def _skill_tier(skill: Mapping, taxonomy: Taxonomy) -> int:
    """0 for something with hands on it, 1 for a practice, 2 for a quality."""
    entry = taxonomy.get(str(skill["id"]))
    category = entry.category if entry else str(skill.get("category") or "")
    if str(skill["id"]) in VAGUE_IDS or category in VAGUE_CATEGORIES:
        return 2
    if str(skill["id"]) in CONCEPT_IDS:
        return 1
    return 0


def _skill_order(skill: Mapping, taxonomy: Taxonomy) -> tuple:
    """Tools first, then the most important, then the dictionary's own ranking."""
    entry = taxonomy.get(str(skill["id"]))
    weight = float(entry.weight) if entry else 0.0
    return (
        _skill_tier(skill, taxonomy),
        -IMPORTANCE_RANK.get(str(skill.get("importance") or ""), 0),
        -weight,
        str(skill["id"]),
    )


def _sentence_skills(
    analysis: Mapping,
    covered: Iterable[str],
    taxonomy: Taxonomy,
    limit: int = MAX_SKILLS,
) -> list[Mapping]:
    """Posting skills the bank covers, best first, never more than `limit`.

    The old rule took the first three that survived an alphabetical sort, so a
    posting asking for React and Node.js produced "Hands-on with Adaptability,
    Attention to detail, Back end". A tool always comes before a practice, and a
    quality only fills the sentence when the posting itself is about one (admin
    and VA roles) and the bank has no tool or practice to name.
    """
    covered = set(covered)
    candidates = [skill for skill in analysis.get("skills") or [] if skill["id"] in covered]
    ordered = sorted(candidates, key=lambda skill: _skill_order(skill, taxonomy))
    concrete = [skill for skill in ordered if _skill_tier(skill, taxonomy) < 2]
    pool = concrete or ordered

    chosen: list[Mapping] = []
    seen: set[str] = set()
    for skill in pool:
        name = str(skill.get("name") or skill["id"])
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        chosen.append(skill)
        if len(chosen) == limit:
            break
    return chosen


def _joined(names: Sequence[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _evidence(
    analysis: Mapping,
    notes: Sequence[Note],
    facts: Sequence[Fact],
    taxonomy: Taxonomy,
    skill_names: Sequence[str],
    drop_cert_claims: bool,
) -> list[Proof]:
    """Sentences the summary may quote, best first.

    A facts note is written for this job and always wins. An imported resume has
    no facts notes at all, which used to leave the summary with a list of skills
    and nothing to prove them, so a sentence from one of the person's own
    experience bullets stands in. Either way the sentence is copied word for
    word: the composer reformats nothing and invents nothing.
    """
    posting_skill_ids = {str(skill["id"]) for skill in analysis.get("skills") or []}
    strong_posting_ids = {
        str(skill["id"])
        for skill in analysis.get("skills") or []
        if skill.get("importance") in {"must", "nice"}
    }
    must_ids = {
        str(skill["id"])
        for skill in analysis.get("skills") or []
        if skill.get("importance") == "must"
    }
    wanted = {str(tag).lower() for tag in analysis.get("tags") or []} | strong_posting_ids
    posting_words = _posting_words(analysis)

    candidates: list[Proof] = [
        Proof(
            text=fact.claim.strip(),
            kind="facts",
            note_id=fact.id,
            tags=fact.tags,
            label=f"facts note {fact.id}",
            weight=10.0,
        )
        for fact in facts
        if fact.claim.strip()
    ]

    for note in notes:
        if note.type != "experience":
            continue
        note_ids: set[str] = set()
        for tag in note.data.get("tags") or []:
            note_ids |= taxonomy.resolve_tag(str(tag))
        try:
            weight = float(note.data.get("weight") or 0.0)
        except (TypeError, ValueError):
            weight = 0.0
        for bullet in note.bullets:
            for sentence in _sentences(str(bullet)):
                sentence = sentence.strip()
                if not (EVIDENCE_MIN_CHARS <= len(sentence) <= EVIDENCE_MAX_CHARS):
                    continue  # too short to say anything, too long for a summary
                hits = {hit.skill.id for hit in taxonomy.find(sentence)}
                # Prefer a number: "Built 2 systems ..." beats "Built systems".
                if not NUMBER_RE.search(sentence) and not (hits & must_ids):
                    continue
                candidates.append(
                    Proof(
                        text=sentence,
                        kind="experience",
                        note_id=note.id,
                        tags=tuple(sorted(note_ids | hits)),
                        label=f"{note.title} bullet",
                        weight=weight,
                        hits=tuple(sorted(hits)),
                    )
                )

    lowered = [name.lower() for name in skill_names]

    def usable(proof: Proof) -> bool:
        if drop_cert_claims and "certif" in proof.text.lower():
            return False
        # A proof sentence that repeats the skills sentence reads like padding.
        return sum(name in proof.text.lower() for name in lowered) < 2

    def proves_fit(proof: Proof) -> bool:
        """Does this sentence show the person fits *this* posting?

        A named posting skill is the strong signal. A posting whose skills the
        dictionary cannot name at all (a marketing or finance role, where the
        taxonomy has nothing to match) would otherwise never get a proof
        sentence, so two shared content words are accepted there and nowhere
        else -- one shared word is usually an accident ("requirements",
        "retrieval").
        """
        if set(proof.hits) & posting_skill_ids:
            return True
        if strong_posting_ids:
            return False
        return len(_words(proof.text) & posting_words) >= 2

    def relevance(proof: Proof) -> int:
        """How much this sentence has to do with the posting.

        Tag overlap is the strong signal; shared words cover the ordinary case,
        because an imported bank has no tags on its notes at all.
        """
        return len(set(proof.tags) & wanted) * 2 + len(_words(proof.text) & posting_words)

    # A facts note is curated for this job, so it takes the first slot with the
    # same rule as before (best tag overlap, then id so runs repeat).
    fact_proofs = [proof for proof in candidates if proof.kind == "facts" and usable(proof)]
    chosen: list[Proof] = []
    if fact_proofs:
        chosen.append(max(fact_proofs, key=lambda proof: (len(set(proof.tags) & wanted), proof.note_id)))

    # A bullet sentence that never names a skill this posting asks for is not
    # evidence of fit, however strong the claim is: "Processed 100+ student
    # applications" has no place in a React summary. Shared words alone are not
    # enough -- "requirements" and "retrieval" match by accident.
    bullet_proofs = sorted(
        (proof for proof in candidates if proof.kind != "facts" and usable(proof) and proves_fit(proof)),
        key=lambda proof: (
            -relevance(proof),
            -proof.weight,
            0 if NUMBER_RE.search(proof.text) else 1,
            len(proof.text),
            proof.note_id,
        ),
    )
    if not chosen and bullet_proofs:
        chosen.append(bullet_proofs[0])

    for proof in bullet_proofs:
        if len(chosen) >= MAX_EVIDENCE:
            break
        # A second sentence has to say something about this posting and come
        # from a different note; the same opening words at another length is
        # the same claim twice.
        if any(proof.note_id == other.note_id for other in chosen):
            continue
        if any(proof.text.lower().startswith(other.text.lower()[:24]) for other in chosen):
            continue
        chosen.append(proof)
    return chosen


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


def _bank_numbers(notes: Sequence[Note]) -> set[str]:
    """Every number the bank states outside its summary notes.

    A summary note is what a saved paragraph is checked against, so its own
    numbers are excluded: otherwise "12 years of experience" written only in the
    summary would vouch for itself.
    """
    allowed: set[str] = set()
    for note in notes:
        if note.type == "summary":
            continue
        allowed.update(NUMBER_RE.findall(note.text()))
        for field in BANK_NUMBER_FIELDS:
            value = note.data.get(field)
            if value is None:
                continue
            allowed.update(NUMBER_RE.findall(str(value)))
    return allowed


def verify_prose(
    text: str,
    *,
    notes: Sequence[Note],
    bank_skills: Iterable[str],
    taxonomy: Taxonomy,
) -> tuple[list[str], list[str]]:
    """Check a paragraph the person wrote, without imposing the composer's limits.

    The saved summary is their own wording, so sentence and character limits do
    not apply to it, and it is never rewritten. What is checked is the part that
    can be checked objectively: every number must appear in a bank note other
    than the summary itself. A dictionary skill that no note mentions is
    returned separately as a note, not a failure -- "I build full stack web
    apps with React, Next.js and MySQL" is backed by the technologies even when
    no note happens to use the phrase "full stack", and the dictionary is a
    fixed vocabulary rather than a judge of the person's own sentence.
    """
    reasons: list[str] = []
    if not text.strip():
        return ["summary is empty"], []

    allowed = _bank_numbers(notes)
    for number in NUMBER_RE.findall(text):
        if number not in allowed:
            reasons.append(f"number {number} does not appear in any bank note")

    known_skills = set(bank_skills)
    notes_out: list[str] = []
    for hit in taxonomy.find(text):
        if hit.skill.id not in known_skills:
            notes_out.append(
                f'your notes never use the word "{hit.skill.name}", which this paragraph mentions'
            )
    return reasons, notes_out


def _saved_summary(notes: Sequence[Note], posting_tags: Sequence[str]) -> tuple[str, Note | None]:
    """The bank's own summary paragraph, chosen by tag overlap, and its note."""
    summaries = [note for note in notes if note.type == "summary"]
    if not summaries:
        return "", None
    wanted = {str(tag).lower() for tag in posting_tags}

    def overlap(note: Note) -> int:
        return len({str(tag).lower() for tag in (note.data.get("tags") or [])} & wanted)

    note = max(summaries, key=lambda note: (overlap(note), -len(note.id)))
    return str(note.data.get("text") or "").strip(), note


def _empty_used() -> dict:
    return {"fact": None, "evidence": [], "skills": [], "certificates": []}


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
    saved_text, saved_note = _saved_summary(notes, posting_tags)

    note_ids = _note_skill_ids(notes, taxonomy)
    covered = set().union(*note_ids.values())
    chosen_skills = _sentence_skills(analysis, covered, taxonomy)
    skill_names = [str(skill.get("name") or skill["id"]) for skill in chosen_skills]

    cert_candidates = _cert_candidates(notes, analysis, taxonomy)
    cert_entries = _certificate_names(cert_candidates, skill_names)[:MAX_CERTS]

    facts = list(facts if facts is not None else load_facts(notes))
    evidence = _evidence(
        analysis,
        notes,
        facts,
        taxonomy,
        skill_names,
        drop_cert_claims=bool(cert_entries),
    )

    role_sentence = str(templates["sentences"]["role"]).format(
        article=_article(role_phrase), role=role_phrase
    )
    role_part = {
        "slot": "role",
        "text": role_sentence,
        "source": {
            "kind": "template",
            "id": "data/summary_templates.yaml",
            "label": "role sentence template",
        },
    }

    # Sentences are trimmed to fit one at a time, least relevant first, so a long
    # certificate list still leaves a certificate instead of losing the whole
    # sentence. The order is certs, then the second proof, then the skills.
    kept_certs = list(cert_entries)
    kept_skills = list(chosen_skills)
    proof_count = len(evidence)
    dropped: list[str] = []

    def assemble() -> list[dict]:
        parts: list[dict] = [role_part]
        for index in range(proof_count):
            proof = evidence[index]
            parts.append(
                {
                    "slot": "proof" if index == 0 else "proof2",
                    "text": proof.text.rstrip(".") + ".",
                    "source": {"kind": proof.kind, "id": proof.note_id, "label": proof.label},
                }
            )
        if kept_skills:
            names = [str(skill.get("name") or skill["id"]) for skill in kept_skills]
            sources = _skill_note_ids(note_ids, [skill["id"] for skill in kept_skills])
            parts.append(
                {
                    "slot": "skills",
                    "text": str(templates["sentences"]["skills"]).format(skills=_joined(names)),
                    "source": {
                        "kind": "skills",
                        "ids": sources,
                        "label": "skill notes: " + ", ".join(sources) if sources else "bank skill notes",
                    },
                }
            )
        if kept_certs:
            cert_note_ids = sorted({note_id for _, note_id in kept_certs})
            parts.append(
                {
                    "slot": "certs",
                    "text": str(templates["sentences"]["certs"]).format(
                        certs=_joined([text for text, _ in kept_certs])
                    ),
                    "source": {
                        "kind": "certs",
                        "ids": cert_note_ids,
                        "label": "certificate notes: " + ", ".join(cert_note_ids),
                    },
                }
            )
        return parts

    while True:
        parts = assemble()
        text = " ".join(part["text"].strip() for part in parts if part["text"].strip())
        if len(parts) <= max_sentences and len(text) <= max_chars:
            break
        if kept_certs:
            dropped.append(kept_certs[-1][0])
            kept_certs.pop()
            continue
        if proof_count > 1:
            dropped.append("the second proof sentence")
            proof_count = 1
            continue
        if kept_skills:
            dropped.append(str(kept_skills[-1].get("name") or kept_skills[-1]["id"]))
            kept_skills.pop()
            continue
        break  # role plus one proof is over the limit; verify() reports it

    # Without a proof sentence the paragraph is a role phrase and a list of
    # skill names -- a list, not a summary, and one the rest of the resume
    # already makes. The person's own saved paragraph reads better, so it wins
    # whenever the bank has one.
    if not evidence:
        if saved_note and saved_text:
            # The person wrote it, so the composer's limits do not apply -- but
            # its numbers still have to be ones the bank states somewhere, or
            # the resume would carry a figure no note supports. Skill wording is
            # reported as a note instead: it is their sentence, and the
            # dictionary is not a judge of it.
            prose_reasons, prose_notes = verify_prose(
                saved_text, notes=notes, bank_skills=covered, taxonomy=taxonomy
            )
            checks = {
                "passed": not prose_reasons,
                "reasons": prose_reasons,
                "used": _empty_used(),
                "mode": "summary-note",
                "checked": ["numbers"],
            }
            if prose_notes:
                checks["notes"] = prose_notes
            return ComposedSummary(
                text=saved_text,
                source=f"base-summary:{saved_note.id}",
                checks=checks,
                segments=(
                    {
                        "text": saved_text,
                        "source": {
                            "kind": "summary",
                            "id": saved_note.id,
                            "label": f"summary note {saved_note.id}",
                        },
                    },
                ),
            )
        if len(parts) == 1:
            return ComposedSummary(
                text="",
                source="none",
                checks={
                    "passed": True,
                    "reasons": [],
                    "used": _empty_used(),
                    "mode": "nothing",
                },
                segments=(),
            )

    segments = tuple(parts)

    # Quoted bullets carry numbers too, so verify() has to know their source
    # before it can judge the numbers that reached the paragraph.
    proof_facts = list(facts) + [
        Fact(
            id=f"{proof.kind}:{proof.note_id}:{index}",
            claim=proof.text,
            tags=proof.tags,
            source=proof.label,
        )
        for index, proof in enumerate(evidence[:proof_count])
        if proof.kind != "facts"
    ]
    # Certificate names carry numbers too ("Introduction to Cloud 101"), so they
    # are checked against the bank field they were read from, like a quote.
    proof_facts += [
        Fact(
            id=f"certs:{note_id}:{index}",
            claim=cert_text,
            tags=(),
            source=f"certificate note {note_id}",
        )
        for index, (cert_text, note_id) in enumerate(kept_certs)
    ]
    reasons = verify(
        text,
        facts=proof_facts,
        bank_skills=covered,
        taxonomy=taxonomy,
        max_sentences=max_sentences,
        max_chars=max_chars,
        exempt_phrases=(role_sentence,),
    )

    used = {
        "fact": evidence[0].note_id if evidence and evidence[0].kind == "facts" else None,
        "evidence": [
            {"kind": proof.kind, "note": proof.note_id} for proof in evidence[:proof_count]
        ],
        "skills": [skill["id"] for skill in kept_skills],
        "certificates": [cert_text for cert_text, _ in kept_certs],
    }

    if reasons:
        fallback_source = {
            "kind": "summary",
            "id": saved_note.id if saved_note else "none",
            "label": f"hand-written summary note {saved_note.id}" if saved_note else "no summary source",
        }
        return ComposedSummary(
            text=saved_text,
            source=f"base-summary:{saved_note.id}" if saved_note else "none",
            checks={
                "passed": False,
                "reasons": reasons,
                "used": used,
                "mode": "fallback",
                "dropped": dropped,
            },
            segments=(({"text": saved_text, "source": fallback_source},) if saved_text else ()),
        )

    checks = {"passed": True, "reasons": [], "used": used, "mode": "composed"}
    if dropped:
        # Which sentence (or which item inside one) was left out to fit, so the
        # result is explainable instead of quietly shorter.
        checks["dropped"] = dropped
    return ComposedSummary(
        text=text,
        source="composed",
        checks=checks,
        segments=segments,
    )
