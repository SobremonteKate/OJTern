"""Turn a pasted job posting into clean sections and evidence-sized sentences.

Three jobs, in order (roadmap Phase 1):
1. normalize unicode and whitespace,
2. split into sections by heading, dropping the boilerplate sections
   (about us, benefits, EEO/legal) that contain no requirements,
3. hand out sentences, each tagged with the section it came from, so the
   matcher can attach a must/nice/mentioned importance and a quotable
   evidence sentence.

The cleaner never decides what a skill is; it only decides what text is worth
looking at.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Characters postings pick up from web copy/paste. NFKC handles most of the
# compatibility forms; these are the punctuation traps NFKC leaves alone.
TRANSLATIONS = {
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00ab": '"', "\u00bb": '"',
    "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2212": "-",
    "\u2022": "-", "\u25cf": "-", "\u25aa": "-", "\u00b7": "-", "\u2023": "-",
    "\u00a0": " ", "\u2007": " ", "\u202f": " ", "\u200b": "",
    "\ufb01": "fi", "\ufb02": "fl",
}

BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d{1,2}[.)])\s+")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])")
EEO_RE = re.compile(
    r"equal opportunity|regardless of (?:race|gender|age|religion)|"
    r"all qualified applicants|reasonable accommodation|"
    r"we celebrate diversity|affirmative action|"
    r"veteran status|without regard to",
    re.IGNORECASE,
)

# Application-process lines: instructions to the applicant, never requirements.
# Kept as whole phrases so "submit reports" in a requirement is not affected.
PROCESS_RE = re.compile(
    r"\b(?:apply (?:now|via|through|at)|click (?:the )?apply|send your (?:resume|application)|"
    r"email your (?:resume|application)|submit your (?:resume|application)|"
    r"only (?:shortlisted|qualified) (?:candidates|applicants)|"
    r"we (?:will )?contact (?:only )?(?:shortlisted|successful)|"
    r"look forward to (?:hearing|receiving)|walk[- ]in applicants?|"
    r"how to apply|application process|hiring process|interview process|selection process)\b",
    re.IGNORECASE,
)

# Heading wording -> canonical section kind. Patterns are matched against the
# whole heading line (colon stripped), case-insensitively.
HEADING_KINDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "about",
        (
            r"about (?:us|the company|our team|the team)",
            r"about (?:the|this) (?:role|job|position|company|team)",
            r"the company",
            r"who we are",
            r"company overview",
            r"our (?:mission|vision|story|culture)",
            r"why join (?:us)?",
            r"why work (?:with|for) us",
            r"life at .{1,30}",
        ),
    ),
    (
        "process",
        (
            r"how to apply",
            r"(?:application|hiring|interview|selection|recruitment) process",
            r"what happens next",
            r"next steps",
        ),
    ),
    (
        "responsibilities",
        (
            r"(?:key |main |primary )?responsibilit(?:y|ies)",
            r"(?:key |main )?duties",
            r"what you(?:'|')?ll do",
            r"what you will do",
            r"the role",
            r"role overview",
            r"job description",
            r"job summary",
            r"(?:your )?day to day",
            r"what you(?:'|')?ll be doing",
        ),
    ),
    (
        "requirements",
        (
            r"(?:key )?requirements?",
            r"(?:minimum |basic |required |core )?qualifications?",
            r"must haves?",
            r"must-have(?:s)?",
            r"who you are",
            r"what we(?:'|')?re looking for",
            r"what we are looking for",
            r"(?:required |technical |core )?skills(?: and experience)?",
            r"experience(?: and skills)?",
            r"you have",
            r"you should have",
        ),
    ),
    (
        "preferred",
        (
            r"(?:preferred|additional|desired) qualifications?",
            r"(?:preferred|desired|additional) skills",
            r"preferred",
            r"nice to haves?",
            r"nice-to-haves?",
            r"bonus(?: points)?",
            r"desirable",
            r"good to have",
            r"(?:a )?(?:big )?plus",
            r"added advantage",
        ),
    ),
    (
        "benefits",
        (
            r"benefits",
            r"perks(?: and benefits)?",
            r"what we offer",
            r"compensation(?: and benefits)?",
            r"salary(?: range)?",
            r"perks",
            r"what(?:'s| is) in it for you",
        ),
    ),
    (
        "legal",
        (
            r"equal opportunity(?: employer)?(?: statement)?",
            r"eeo(?: statement)?",
            r"legal(?: notice)?",
            r"privacy(?: notice)?",
        ),
    ),
)

# Sections dropped wholesale: no requirements live in them.
DROPPED_KINDS = frozenset({"about", "benefits", "legal", "process"})

MAX_HEADING_CHARS = 60
MAX_HEADING_WORDS = 8


@dataclass(frozen=True)
class Section:
    kind: str
    heading: str
    text: str


@dataclass(frozen=True)
class Sentence:
    text: str
    section: str  # section kind, e.g. "requirements" or "other"


@dataclass
class CleanedPosting:
    text: str  # normalized, boilerplate removed
    sections: list[Section] = field(default_factory=list)
    sentences: list[Sentence] = field(default_factory=list)


def normalize(raw: str) -> str:
    """NFKC, printable punctuation, single spaces, no runs of blank lines."""
    text = unicodedata.normalize("NFKC", raw or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for src, dst in TRANSLATIONS.items():
        text = text.replace(src, dst)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]

    collapsed: list[str] = []
    for line in lines:
        if not line and collapsed and not collapsed[-1]:
            continue  # one blank line is a paragraph break; several are noise
        collapsed.append(line)
    return "\n".join(collapsed).strip()


def _heading_kind(line: str) -> tuple[str, str] | None:
    """Return (kind, heading) when the line is a recognised section heading."""
    stripped = line.strip()
    if not stripped or BULLET_RE.match(stripped):
        return None
    heading = stripped.rstrip(":").strip()
    if len(heading) > MAX_HEADING_CHARS or len(heading.split()) > MAX_HEADING_WORDS:
        return None
    for kind, patterns in HEADING_KINDS:
        for pattern in patterns:
            if re.fullmatch(pattern, heading, re.IGNORECASE):
                return kind, heading
    return None


def split_sections(text: str) -> list[Section]:
    """Split normalized text on recognised headings; leading text becomes "other"."""
    sections: list[Section] = []
    kind, heading, body = "other", "", []

    def flush() -> None:
        content = "\n".join(body).strip()
        if content or heading:
            sections.append(Section(kind=kind, heading=heading, text=content))

    for line in text.split("\n"):
        # "Requirements: 2+ years..." -> heading plus the first body line.
        inline = None
        if ":" in line:
            head, _, rest = line.partition(":")
            found = _heading_kind(head)
            if found and rest.strip():
                inline = (found, rest.strip())

        if inline:
            flush()
            (kind, heading), first = inline
            body = [first]
            continue

        found = _heading_kind(line)
        if found:
            flush()
            kind, heading = found
            body = []
            continue
        body.append(line)

    flush()
    return sections


def split_sentences(text: str) -> list[str]:
    """Bullets and lines become sentences; over-long sentences are split on . ! ?."""
    out: list[str] = []
    for line in text.split("\n"):
        stripped = BULLET_RE.sub("", line).strip()
        if not stripped:
            continue
        for sentence in SENTENCE_SPLIT_RE.split(stripped):
            sentence = sentence.strip()
            if sentence:
                out.append(sentence)
    return out


def clean(raw: str) -> CleanedPosting:
    """Full pipeline: normalize -> sections -> drop boilerplate -> sentences."""
    text = normalize(raw)
    sections = split_sections(text)

    kept: list[Section] = []
    sentences: list[Sentence] = []
    for section in sections:
        if section.kind in DROPPED_KINDS:
            continue
        kept.append(section)
        for sentence in split_sentences(section.text):
            if EEO_RE.search(sentence) or PROCESS_RE.search(sentence):
                continue  # legal/application boilerplate sometimes sits outside its section
            sentences.append(Sentence(text=sentence, section=section.kind))

    kept_text = "\n\n".join(
        f"{s.heading}\n{s.text}".strip() for s in kept if s.text or s.heading
    )
    return CleanedPosting(text=kept_text, sections=kept, sentences=sentences)
