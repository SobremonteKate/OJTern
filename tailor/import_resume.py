"""Turn an uploaded resume into bank notes (deterministic, offline).

A new user should not have to hand-write a vault before the tool is useful, so
this module reads a .docx / .pdf / .txt / .md resume and writes one Markdown
note per section into a *separate* imported bank. The hand-written `vault/bank` is never
modified; the API points a request at the imported bank instead.

Rules kept from the rest of the tool:
- no network, no LLM: headings, bullets and dates are recognised by pattern;
- text is copied, never paraphrased, so the audit still traces every claim to
  a note written from the user's own resume;
- `profile.json` is only ever *written* (and only when it does not exist), from
  contact lines in the uploaded file. This module never reads it.

The parser is deliberately conservative: a section it does not recognise is
reported as a warning and left out rather than guessed into the wrong place.
"""

from __future__ import annotations

import html
import io
import json
import re
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import yaml
from pypdf import PdfReader

from .taxonomy import Taxonomy

TAG_RE = re.compile(r"<[^>]+>")
BULLET_RE = re.compile(r"^(?:[\u2022\u2023\u25cf\u25aa\u2027\-*]|\d{1,2}[.)])\s+")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
URL_RE = re.compile(r"(?:https?://|www\.)[^\s,;]+", re.IGNORECASE)
PROFILE_URL_RE = re.compile(r"(?:linkedin\.com|github\.com)/[^\s|,;]+", re.IGNORECASE)
PHONE_RE = re.compile(r"(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?)?\d{3}[\s.-]\d{3}[\s.-]\d{4}|\+\d[\d\s().-]{7,}\d")
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_TOKEN = rf"(?:{MONTH}\s*\d{{4}}|\d{{1,2}}/\d{{4}}|\d{{4}})"
DATE_RANGE_RE = re.compile(
    rf"(?P<start>{DATE_TOKEN})\s*(?:-|–|—|to)\s*(?P<end>{DATE_TOKEN}|present|current|now)",
    re.IGNORECASE,
)
SINGLE_DATE_RE = re.compile(rf"\b{DATE_TOKEN}\b", re.IGNORECASE)

# Recognised section headings. Keys are lowercase with punctuation stripped.
HEADINGS: dict[str, tuple[str, str]] = {
    "summary": ("summary", "Summary"),
    "profile": ("summary", "Summary"),
    "objective": ("summary", "Summary"),
    "about": ("summary", "Summary"),
    "about me": ("summary", "Summary"),
    "skills": ("skills", "Skills"),
    "technical skills": ("skills", "Technical Skills"),
    "core skills": ("skills", "Core Skills"),
    "skills and tools": ("skills", "Skills and Tools"),
    "skills & tools": ("skills", "Skills and Tools"),
    "technologies": ("skills", "Technologies"),
    "tech stack": ("skills", "Tech Stack"),
    "experience": ("experience", "Experience"),
    "work experience": ("experience", "Work Experience"),
    "professional experience": ("experience", "Professional Experience"),
    "employment": ("experience", "Experience"),
    "employment history": ("experience", "Experience"),
    "work history": ("experience", "Experience"),
    "internships": ("experience", "Internships"),
    "projects": ("projects", "Projects"),
    "project experience": ("projects", "Projects"),
    "personal projects": ("projects", "Projects"),
    "selected projects": ("projects", "Projects"),
    "academic projects": ("projects", "Projects"),
    "education": ("education", "Education"),
    "educational background": ("education", "Education"),
    "academics": ("education", "Education"),
    "certifications": ("certs", "Certifications"),
    "certificates": ("certs", "Certifications"),
    "licenses": ("certs", "Licenses"),
    "licenses and certifications": ("certs", "Licenses and Certifications"),
    "licenses & certifications": ("certs", "Licenses and Certifications"),
    "certifications and licenses": ("certs", "Certifications and Licenses"),
    "certifications and awards": ("certs", "Certifications and Awards"),
    "certifications & awards": ("certs", "Certifications and Awards"),
    "awards and certifications": ("certs", "Certifications and Awards"),
    "certificates and awards": ("certs", "Certifications and Awards"),
    "trainings and certifications": ("certs", "Trainings and Certifications"),
    "training and certifications": ("certs", "Trainings and Certifications"),
    "seminars and trainings": ("certs", "Seminars and Trainings"),
    "awards": ("certs", "Awards"),
    "achievements": ("certs", "Achievements"),
    "honors": ("certs", "Honors"),
}

# Resume wording follows the site that produced the file: Workday writes "Work
# Experience", LinkedIn "Experience", Canva "Technical Proficiencies", a school
# template "MY JOURNEY". A section the exact table above does not know is read
# by the words it is made of, so a new template needs no new table entry.
# A line only counts as such a heading when every one of its (at most four)
# words is a heading word: "Certificate in Cybersecurity" is content, because
# "cybersecurity" is not one, and a job title such as "Software Engineer" never
# matches at all.
HEADING_WORDS = frozenset(
    """
    summary profile objective about me details information background
    skills skill technical soft core key additional other relevant professional
    proficiencies proficiency competencies technologies technology tools tool stack
    experience work employment history career internships internship practicum ojt
    projects project portfolio selected personal academic
    education educational coursework
    certifications certification certificates certificate licenses license
    training trainings seminars seminar workshops workshop awards award honors honor
    achievements achievement languages language interests interest hobbies hobby
    references reference and of my the
    """.split()
)

# First fragment found in the line decides its section.
HEADING_FRAGMENTS: tuple[tuple[str, str, str], ...] = (
    ("skill", "skills", "Skills"),
    ("proficienc", "skills", "Technical Skills"),
    ("competenci", "skills", "Competencies"),
    ("technolog", "skills", "Technologies"),
    ("tool", "skills", "Tools"),
    ("stack", "skills", "Tech Stack"),
    ("languag", "skills", "Languages"),
    ("experience", "experience", "Experience"),
    ("employment", "experience", "Work Experience"),
    ("work history", "experience", "Work Experience"),
    ("career history", "experience", "Work Experience"),
    ("history", "experience", "Work History"),
    ("internship", "experience", "Internships"),
    ("practicum", "experience", "Internships"),
    ("ojt", "experience", "Internships"),
    ("project", "projects", "Projects"),
    ("portfolio", "projects", "Projects"),
    ("education", "education", "Education"),
    ("academic", "education", "Education"),
    ("coursework", "education", "Coursework"),
    ("certificat", "certs", "Certifications"),
    ("license", "certs", "Licenses"),
    ("training", "certs", "Trainings"),
    ("seminar", "certs", "Seminars"),
    ("workshop", "certs", "Workshops"),
    ("award", "certs", "Awards"),
    ("honor", "certs", "Honors"),
    ("achievement", "certs", "Achievements"),
    ("summary", "summary", "Summary"),
    ("profile", "summary", "Summary"),
    ("objective", "summary", "Summary"),
    ("about", "summary", "Summary"),
    # A resume's own closing sections have no place in a one-page resume, so
    # they are skipped with a warning instead of becoming a school or a skill.
    ("interest", "ignore", "Interests"),
    ("hobb", "ignore", "Interests"),
    ("reference", "ignore", "References"),
)

# Words that open a heading without naming a section themselves:
# "Professional Experience", "Key Technologies".
QUALIFIER_WORDS = frozenset(
    "my other core key additional relevant technical professional personal "
    "selected academic soft work employment career".split()
)

DEGREE_WORDS = (
    "bs", "b.s", "ba", "b.a", "bsc", "bachelor", "associate", "master", "msc",
    "ms", "m.s", "phd", "diploma", "senior high", "junior high", "shs",
    "information systems", "computer science", "engineering",
)

IMPORT_MARKER = "imported from an uploaded resume"
# Claims Kate made in the app while using an imported bank live in that bank, so
# a re-import has to keep them even while it replaces the parsed notes.
ATTESTED_SOURCE = "attested by Kate"
ATTESTED_NOTE = Path("skills") / "attested.md"

# A PDF made from a screenshot or a scanner carries no text at all. Saying so
# plainly is the difference between a person retrying the same file forever and
# getting a readable copy from whoever sent it.
PDF_NO_TEXT = (
    "This PDF is a picture of your resume, not text, so there is nothing to read. "
    "It was probably scanned or saved as an image. Open it in Word or Google Docs, "
    "type the text in, and save it as .docx — or ask for the original Word file."
)


@dataclass
class Entry:
    title: str
    org: str = ""
    dates: str = ""
    tech: str = ""
    bullets: list[str] = field(default_factory=list)


@dataclass
class Education:
    school: str
    degree: str = ""
    dates: str = ""


@dataclass
class SkillGroup:
    label: str
    items: list[str]


@dataclass
class CertGroup:
    label: str
    items: list[str]


@dataclass
class ParsedResume:
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    headline: str = ""
    linkedin: str = ""
    github: str = ""
    portfolio: str = ""
    summary: str = ""
    experience: list[Entry] = field(default_factory=list)
    projects: list[Entry] = field(default_factory=list)
    education: list[Education] = field(default_factory=list)
    skill_groups: list[SkillGroup] = field(default_factory=list)
    cert_groups: list[CertGroup] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def has_content(self) -> bool:
        return bool(
            self.summary
            or self.experience
            or self.projects
            or self.education
            or self.skill_groups
            or self.cert_groups
        )


# ---------- reading files ----------

def docx_text(data: bytes) -> str:
    """Paragraph text from a .docx, without touching the filesystem.

    Word stores bullets as list formatting rather than a character, so a
    paragraph carrying <w:numPr> is prefixed with "- " to keep the resume's
    bullets visible to the parser.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8", errors="replace")
    except (KeyError, zipfile.BadZipFile, OSError) as error:
        raise ValueError(
            "That file could not be read as a Word document. Save it again as .docx "
            "(or save an older .doc as .docx), then upload it again."
        ) from error

    paragraphs: list[str] = []
    for chunk in xml.split("</w:p>"):
        chunk = chunk.replace("<w:tab/>", "\t").replace("<w:br/>", "\n")
        text = html.unescape(TAG_RE.sub("", chunk)).strip()
        if not text:
            continue
        if "<w:numPr>" in chunk:
            text = "- " + text
        paragraphs.append(text)
    return "\n".join(paragraphs)


def pdf_text(data: bytes) -> str:
    """Selectable text from a .pdf, page by page, without touching the filesystem.

    pypdf reads the text a PDF actually stores. A scanned resume stores a picture
    instead, so the result is empty and the caller gets PDF_NO_TEXT rather than a
    blank vault.
    """
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError(
                "This PDF is password-protected, so it cannot be read. Open it, save "
                "a copy without the password, and upload that one."
            )
        pages = [page.extract_text() or "" for page in reader.pages]
    except ValueError:
        raise
    except Exception as error:  # pypdf raises its own error types for bad files
        raise ValueError(
            "That file could not be read as a PDF. It may be damaged or not a PDF at "
            "all — open it to check, or save it again as .docx and upload that."
        ) from error

    text = "\n".join(pages)
    if not text.strip():
        raise ValueError(PDF_NO_TEXT)
    # A PDF stores visual lines, not paragraphs: a sentence wrapped at the right
    # margin arrives as two lines, and the second one then looked like a new
    # heading (a project titled "tokens, login lockout, and safe file uploads.").
    return _rejoin_wrapped(text)


def read_resume(filename: str, data: bytes) -> str:
    """Plain text from the uploaded file; raises ValueError with a usable message."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".docx":
        return docx_text(data)
    if suffix == ".pdf":
        return pdf_text(data)
    if suffix in {".txt", ".md", ".markdown"}:
        return data.decode("utf-8-sig", errors="replace")
    raise ValueError(
        "Upload your resume as a PDF, a Word file (.docx) or a plain text file (.txt or .md)."
    )


# ---------- parsing ----------

def _clean_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = " ".join(raw.replace("\t", " ").split())
        if line:
            lines.append(line)
    return lines


def _opens_a_section(words: Sequence[str]) -> bool:
    """True when a line made of heading words actually introduces a section.

    Every word of "Information Technology" is a heading word, but the line is a
    field of study: reading it as a heading dropped the line and pushed the
    school and its dates into a section of their own. A heading names its
    section in the first word ("Certifications and Training") or after a
    qualifier ("Professional Experience"). It can also end with a name the
    table above already knows ("Information Technology Skills") — "Technology"
    is not one of them, which is what keeps the field of study content.
    """
    if words[0] in QUALIFIER_WORDS or words[-1] in HEADINGS:
        return True
    return any(fragment in words[0] for fragment, _, _ in HEADING_FRAGMENTS)


def _heading_for(line: str) -> tuple[str, str] | None:
    key = line.strip().strip(":").strip().lower()
    key = " ".join(key.split())
    known = HEADINGS.get(key)
    if known:
        return known
    if not key or ":" in line or len(line) > 48:
        return None
    words = [word for word in re.split(r"[\s&/,]+", key) if word]
    if not 1 <= len(words) <= 4:
        return None
    if not all(word in HEADING_WORDS for word in words):
        return None
    if not _opens_a_section(words):
        return None
    for fragment, kind, label in HEADING_FRAGMENTS:
        if fragment in key:
            return kind, label
    return None


def _strip_bullet(line: str) -> str:
    return BULLET_RE.sub("", line, count=1).strip()


def _is_bullet(line: str) -> bool:
    return bool(BULLET_RE.match(line))


def _rejoin_wrapped(text: str) -> str:
    """Merge lines a PDF broke at the right margin back into one line.

    Only visible breaks are joined: the previous line reaches the page's margin
    (or ends inside an open parenthesis) and stops without sentence punctuation,
    while the next line continues it. A short line such as "Freelance Web
    Developer" followed by "Self-employed, Remote" is two lines of a resume, not
    one wrapped sentence, and stays apart.
    """
    lines = _clean_lines(text)
    if len(lines) < 3:
        return "\n".join(lines)
    widths = sorted(len(line) for line in lines)
    widest = widths[min(len(widths) - 1, int(len(widths) * 0.9))]
    if widest < 40:
        return "\n".join(lines)
    margin = widest * 0.85

    joined: list[str] = []
    for line in lines:
        previous = joined[-1] if joined else ""
        if previous and _is_wrapped_tail(previous, line, margin):
            joined[-1] = f"{previous} {line}"
        else:
            joined.append(line)
    return "\n".join(joined)


def _is_wrapped_tail(previous: str, line: str, margin: float) -> bool:
    if not previous or not line:
        return False
    if _heading_for(line) or _is_bullet(line):
        return False  # a new section or bullet always starts its own line
    if _heading_for(previous) or previous.endswith((".", "!", "?", ":")):
        return False
    if previous.count("(") > previous.count(")"):
        return True  # "Kolehiyo ... (Expected" + "2023 – 2027)"
    if len(previous) < margin:
        return False
    return (
        line[0].islower()
        or line[0] in ")]}%/"
        or previous.endswith((",", ";", "-", "–", "&"))
    )


def _without_cut_paren(text: str) -> str:
    """Drop a parenthesis the old layout cut in half, e.g. "... (Expected"."""
    if text.count("(") > text.count(")"):
        text = re.sub(r"\s*\([^()]*$", "", text)
    return text.strip(" -–—|,(（")


def _take_dates(text: str) -> tuple[str, str]:
    """Split a trailing/embedded date range off a heading line."""
    match = DATE_RANGE_RE.search(text)
    if match:
        dates = f"{match.group('start')} – {match.group('end')}"
        rest = (text[: match.start()] + " " + text[match.end():]).strip(" -–—|,()")
        return _without_cut_paren(" ".join(rest.split())), dates

    match = SINGLE_DATE_RE.search(text)
    if match:
        dates = match.group(0)
        rest = (text[: match.start()] + " " + text[match.end():]).strip(" -–—|,()")
        return _without_cut_paren(" ".join(rest.split())), dates
    return _without_cut_paren(text), ""


def _pick_contact(lines: Sequence[str], parsed: ParsedResume) -> None:
    """Name and contact details from the header block above the first section."""
    seen_name = False
    for line in lines:
        email = EMAIL_RE.search(line)
        if email and not parsed.email:
            parsed.email = email.group(0)
        phone = PHONE_RE.search(line)
        if phone and not parsed.phone:
            parsed.phone = phone.group(0).strip()
        # LinkedIn/GitHub are often written without a scheme, so match those
        # first; any other full URL becomes the portfolio link.
        profile_urls = PROFILE_URL_RE.findall(line)
        for url in profile_urls:
            lowered = url.lower()
            if "linkedin" in lowered and not parsed.linkedin:
                parsed.linkedin = url.rstrip(".,;)")
            elif "github" in lowered and not parsed.github:
                parsed.github = url.rstrip(".,;)")
        other_urls = [
            url
            for url in URL_RE.findall(line)
            if "linkedin.com" not in url.lower() and "github.com" not in url.lower()
        ]
        if other_urls and not parsed.portfolio:
            parsed.portfolio = other_urls[0].rstrip(".,;)")

        has_contact = bool(email or phone or profile_urls or other_urls)
        if has_contact:
            continue
        if not seen_name:
            if len(line) <= 60 and not any(ch.isdigit() for ch in line):
                parsed.name = line
                seen_name = True
            continue
        # A line like "Manila, Philippines" is a location; anything else short
        # and text-only reads as a headline.
        if (
            not parsed.location
            and "," in line
            and len(line) <= 60
            and not any(ch.isdigit() for ch in line)
        ):
            parsed.location = line
        elif not parsed.headline and len(line) <= 90:
            parsed.headline = line


def _entries_from(lines: Sequence[str], *, project: bool, warnings: list[str]) -> list[Entry]:
    entries: list[Entry] = []
    header: list[str] = []
    current: Entry | None = None

    def flush() -> None:
        nonlocal current, header
        if current is None:
            return
        current.title = current.title.strip(" -–—|,()")
        if current.title:
            entries.append(current)
        current = None
        header = []

    for line in lines:
        if _is_bullet(line):
            text = _strip_bullet(line)
            if not text:
                continue
            if current is None:
                warnings.append(f"skipped a bullet with no project or job above it: “{text[:60]}”")
                continue
            current.bullets.append(text)
            continue

        # Header lines stay together (title, then org/dates); a line after the
        # bullets is a new entry.
        if current is not None and (current.bullets or len(header) >= 2):
            flush()
        header.append(line)
        if current is None:
            current = Entry(title="")
        if len(header) > 2:
            header = header[-2:]
        current.title = ""
        current.org = ""
        current.dates = ""
        current.tech = ""
        _apply_header(current, header, project=project)

    flush()
    return entries


def _apply_header(entry: Entry, header: Sequence[str], *, project: bool) -> None:
    """Turn one or two header lines into title/org/dates/tech without guessing."""
    first, rest = header[0], header[1:]
    first, dates = _take_dates(first)
    other, other_dates = ("", "")
    if rest:
        other, other_dates = _take_dates(rest[0])
    dates = dates or other_dates

    parts = [part.strip() for part in re.split(r"\s+\|\s+|\s+[—–]\s+|\s+at\s+|\s+@\s+", first) if part.strip()]
    if project:
        entry.title = parts[0] if parts else first
        entry.tech = ", ".join(parts[1:]) or other
    else:
        entry.title = parts[0] if parts else first
        entry.org = ", ".join(parts[1:]) if len(parts) > 1 else other
    entry.dates = dates


def _skill_groups(lines: Sequence[str], default_label: str) -> list[SkillGroup]:
    groups: list[SkillGroup] = []
    loose: list[str] = []
    for line in lines:
        text = _strip_bullet(line)
        if not text:
            continue
        if ":" in text:
            label, items = text.split(":", 1)
            parsed_items = [item.strip() for item in re.split(r",|;|\||\u2022", items) if item.strip()]
            if parsed_items:
                groups.append(SkillGroup(label=label.strip() or default_label, items=parsed_items))
            continue
        loose.extend(item.strip() for item in re.split(r",|;|\||\u2022", text) if item.strip())
    if loose:
        groups.append(SkillGroup(label=default_label, items=loose))
    return groups


def _has_degree_word(text: str) -> bool:
    """True when `text` names a degree.

    Whole words only: "Bacoor, Cavite" is a place, and a plain substring test
    for "ba" turned it into a degree called "Bacoor".
    """
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text.lower())
        for word in DEGREE_WORDS
    )


def _education_from(lines: Sequence[str], warnings: list[str]) -> list[Education]:
    entries: list[Education] = []
    skipped: list[str] = []
    for line in lines:
        text = _strip_bullet(line)
        if not text:
            continue
        if _is_bullet(line):
            # Coursework bullets have no home in the education template block.
            continue
        rest, dates = _take_dates(text)
        # "Dasmariñas, Cavite" is the location printed beside the school, not a
        # school: an entry with no date and no degree word that is only a
        # comma-joined place name would otherwise render as its own education.
        if (
            not dates
            and "," in rest
            and len(rest.split()) <= 3
            and not _has_degree_word(rest)
        ):
            skipped.append(rest)
            continue
        pieces = [piece.strip() for piece in re.split(r"\s+\|\s+|\s+[—–]\s+|,\s+", rest) if piece.strip()]
        if not pieces:
            continue
        degree_index = next(
            (
                index
                for index, piece in enumerate(pieces)
                if _has_degree_word(piece)
            ),
            None,
        )
        if degree_index is None:
            entries.append(Education(school=pieces[0], dates=dates))
            continue
        degree = pieces[degree_index]
        school = ", ".join(piece for index, piece in enumerate(pieces) if index != degree_index)
        entries.append(Education(school=school or pieces[0], degree=degree, dates=dates))
    if skipped:
        # One line per dropped line turned a misplaced location into eight
        # warnings in a row, which reads as a wall of errors.
        if len(skipped) == 1:
            warnings.append(f"skipped “{skipped[0][:60]}” in Education: no school, degree or dates")
        else:
            warnings.append(
                f"skipped {len(skipped)} education lines with no school, degree or dates, "
                f"such as “{skipped[0][:60]}”"
            )
    return entries


def parse_resume(text: str) -> ParsedResume:
    """Split a resume into sections and entries. Never invents text."""
    parsed = ParsedResume()
    lines = _clean_lines(text)
    if not lines:
        raise ValueError("That file looks empty. Upload a resume with text in it.")

    headings: list[tuple[int, str, str]] = []
    for index, line in enumerate(lines):
        hit = _heading_for(line)
        if hit:
            headings.append((index, hit[0], hit[1]))

    first_heading = headings[0][0] if headings else len(lines)
    _pick_contact(lines[:first_heading], parsed)

    if not headings:
        # No recognised headings: keep the non-contact text as the summary so
        # nothing is silently lost, and say why the upload was thin.
        kept = [
            _strip_bullet(line)
            for line in lines
            if line != parsed.name
            and not EMAIL_RE.search(line)
            and not PHONE_RE.search(line)
            and not URL_RE.search(line)
        ]
        parsed.summary = " ".join(kept)
        parsed.warnings.append(
            "No section headings were recognised, so the text was saved as the summary only."
        )

    for position, (index, kind, label) in enumerate(headings):
        end = headings[position + 1][0] if position + 1 < len(headings) else len(lines)
        body = lines[index + 1:end]
        if kind == "summary":
            text = " ".join(_strip_bullet(line) for line in body)
            if text:
                parsed.summary = (parsed.summary + " " + text).strip() if parsed.summary else text
        elif kind == "skills":
            parsed.skill_groups.extend(_skill_groups(body, label))
        elif kind == "experience":
            parsed.experience.extend(_entries_from(body, project=False, warnings=parsed.warnings))
        elif kind == "projects":
            parsed.projects.extend(_entries_from(body, project=True, warnings=parsed.warnings))
        elif kind == "education":
            parsed.education.extend(_education_from(body, parsed.warnings))
        elif kind == "ignore":
            parsed.warnings.append(
                f"skipped the “{label}” section; a one-page resume has no place for it"
            )
        elif kind == "certs":
            items = [_strip_bullet(line) for line in body if _strip_bullet(line)]
            if items:
                parsed.cert_groups.append(CertGroup(label=label, items=items))

    if not parsed.has_content:
        raise ValueError(
            "We could not find any resume sections in that file. Use a resume with "
            "headings such as Experience, Projects, Education and Skills."
        )
    if headings and not parsed.experience and not parsed.projects:
        # Silence here is how a resume from an unfamiliar template ended up in
        # the summary only; say what was missing and what to do about it.
        parsed.warnings.append(
            "No jobs or projects were found. If your resume has them, save it as a .txt "
            "file with headings such as Experience, Projects, Education and Skills, then upload that."
        )
    if len(parsed.education) > 3 and not parsed.cert_groups:
        parsed.warnings.append(
            f"{len(parsed.education)} lines were read as education and no certificates were found. "
            "If a certificate or training was read as a school, upload a .txt version with a "
            "“Certifications” heading above those lines."
        )
    return parsed


# ---------- writing the bank ----------

def _slug(value: str, fallback: str = "resume") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or fallback


def _note_text(front: dict, bullets: Sequence[str] = ()) -> str:
    block = yaml.safe_dump(front, sort_keys=False, allow_unicode=True, width=1000).strip()
    body = "".join(f"- {bullet}\n" for bullet in bullets)
    return f"---\n{block}\n---\n\n{body}"


def _write(path: Path, front: dict, bullets: Sequence[str] = ()) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_note_text(front, bullets), encoding="utf-8")


def _unique_ids(items: Sequence[str]) -> list[str]:
    used: set[str] = set()
    ids: list[str] = []
    for item in items:
        base = _slug(item)
        candidate = base
        suffix = 2
        while candidate in used:
            candidate = f"{base}-{suffix}"
            suffix += 1
        used.add(candidate)
        ids.append(candidate)
    return ids


def _generated_only(bank_dir: Path) -> bool:
    """True when every note in the folder came from an import (safe to replace)."""
    for path in bank_dir.rglob("*.md"):
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            return False
        if IMPORT_MARKER not in content and ATTESTED_SOURCE not in content:
            return False
    return True


def write_bank(parsed: ParsedResume, bank_dir: Path) -> dict[str, int]:
    """Write the parsed resume as notes; returns how many of each were written.

    A re-import replaces only a folder this module generated. Pointing it at a
    hand-written bank raises instead of deleting notes someone wrote.
    """
    bank_dir = Path(bank_dir)
    kept_attested: str | None = None
    if bank_dir.exists() and any(bank_dir.rglob("*.md")):
        if not _generated_only(bank_dir):
            raise ValueError(
                f"{bank_dir} contains notes that were not created by an import; "
                "refusing to replace them."
            )
        attested = bank_dir / ATTESTED_NOTE
        if attested.is_file():
            kept_attested = attested.read_text(encoding="utf-8")
        for child in bank_dir.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    bank_dir.mkdir(parents=True, exist_ok=True)
    if kept_attested is not None:
        # The uploaded resume cannot contain a claim made in the app afterwards,
        # so a re-import would otherwise silently delete the skills Kate added.
        attested = bank_dir / ATTESTED_NOTE
        attested.parent.mkdir(parents=True, exist_ok=True)
        attested.write_text(kept_attested, encoding="utf-8")

    counts = {"experience": 0, "projects": 0, "education": 0, "skills": 0, "certs": 0, "summary": 0}

    if parsed.summary:
        _write(
            bank_dir / "summary" / "imported-summary.md",
            {
                "type": "summary",
                "id": "imported-summary",
                "label": "Summary",
                "text": parsed.summary,
                "order": 0,
                "weight": 3,
                "source": "imported from an uploaded resume",
            },
        )
        counts["summary"] = 1

    experience_ids = _unique_ids([entry.title for entry in parsed.experience])
    for index, (entry, note_id) in enumerate(zip(parsed.experience, experience_ids)):
        front = {
            "type": "experience",
            "id": note_id,
            "title": entry.title,
            "order": index,
            "weight": 3,
            "source": IMPORT_MARKER,
        }
        if entry.org:
            front["org"] = entry.org
        if entry.dates:
            front["dates"] = entry.dates
        _write(bank_dir / "experience" / f"{note_id}.md", front, entry.bullets)
        counts["experience"] += 1

    project_ids = _unique_ids([entry.title for entry in parsed.projects])
    for index, (entry, note_id) in enumerate(zip(parsed.projects, project_ids)):
        front = {
            "type": "project",
            "id": note_id,
            "title": entry.title,
            "order": index,
            "weight": 3,
            "source": "imported from an uploaded resume",
        }
        if entry.tech:
            front["tech"] = entry.tech
        _write(bank_dir / "projects" / f"{note_id}.md", front, entry.bullets)
        counts["projects"] += 1

    education_ids = _unique_ids([entry.school for entry in parsed.education])
    for index, (entry, note_id) in enumerate(zip(parsed.education, education_ids)):
        front = {
            "type": "education",
            "id": note_id,
            "school": entry.school,
            "order": index,
            "weight": 3,
            "source": "imported from an uploaded resume",
        }
        if entry.degree:
            front["degree"] = entry.degree
        if entry.dates:
            front["dates"] = entry.dates
        _write(bank_dir / "education" / f"{note_id}.md", front)
        counts["education"] += 1

    skill_ids = _unique_ids([group.label for group in parsed.skill_groups])
    for index, (group, note_id) in enumerate(zip(parsed.skill_groups, skill_ids)):
        _write(
            bank_dir / "skills" / f"{note_id}.md",
            {
                "type": "skills",
                "id": note_id,
                "label": group.label,
                "items": ", ".join(group.items),
                "order": index,
                "weight": 3,
                "source": "imported from an uploaded resume",
            },
        )
        counts["skills"] += 1

    # One note per certificate line, not one per section: a section that lists
    # six certificates under one tag set put "IT Customer Support Basics" in a
    # cloud summary. Each line gets the dictionary ids its own wording matches,
    # scanned without the bracketed issuer and date, because "(Cisco)" is where
    # the certificate came from, not what it teaches. A line the dictionary
    # cannot classify stays `always`, or it would never be printed at all.
    taxonomy = Taxonomy.load()
    cert_lines = [(group.label, line) for group in parsed.cert_groups for line in group.items]
    cert_ids = _unique_ids([line for _, line in cert_lines])
    for index, ((label, line), note_id) in enumerate(zip(cert_lines, cert_ids)):
        tags = sorted(
            {hit.skill.id for hit in taxonomy.find(re.sub(r"\([^)]*\)", " ", line))}
        )
        front = {
            "type": "certs",
            "id": note_id,
            "label": label,
            "items": line,
            "always": not tags,
            "order": index,
            "weight": 3,
            "source": "imported from an uploaded resume",
        }
        if tags:
            front["tags"] = tags
        _write(bank_dir / "certs" / f"{note_id}.md", front)
        counts["certs"] += 1

    return counts


def profile_from(parsed: ParsedResume) -> dict:
    """Contact fields for profile.json, taken from the resume header.

    The headline is intentionally left out: it is positioning prose rather than
    contact data, and copying it into profile.json would put a line in the
    document that the notes cannot trace.
    """
    return {
        "name": parsed.name,
        "location": parsed.location,
        "phone": parsed.phone,
        "email": parsed.email,
        "linkedin": parsed.linkedin,
        "github": parsed.github,
        "portfolio": parsed.portfolio,
    }


def write_profile_if_missing(parsed: ParsedResume, path: Path) -> bool:
    """Create profile.json from the resume header only when none exists.

    An existing file belongs to the person using the tool and is left alone;
    this module never reads it. The file is JSON because the renderer parses it
    with JSON.parse.
    """
    path = Path(path)
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(profile_from(parsed), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return True


def bank_folder_name(parsed: ParsedResume, filename: str) -> str:
    stem = Path(filename).stem
    return _slug(parsed.name or stem)


def import_resume(
    filename: str,
    data: bytes,
    *,
    bank_root: Path,
    profile_path: Path,
) -> tuple[ParsedResume, Path, dict[str, int], bool]:
    """Read, parse and write one upload. Returns (parsed, bank_dir, counts, profile_written)."""
    text = read_resume(filename, data)
    parsed = parse_resume(text)
    bank_dir = Path(bank_root) / bank_folder_name(parsed, filename)
    counts = write_bank(parsed, bank_dir)
    profile_written = write_profile_if_missing(parsed, profile_path)
    return parsed, bank_dir, counts, profile_written
