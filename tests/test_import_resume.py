"""Import tests: an uploaded resume becomes notes the existing pipeline can use.

The importer copies text; it never rewrites or invents a claim. These tests pin
the section parsing, the Word-bullet handling, the "never overwrite a
hand-written bank" guard and the JSON profile it writes once.
"""

import io
import json
import zipfile
from pathlib import Path

import pytest

from tailor.bank import load_bank
from tailor.import_resume import (
    docx_text,
    import_resume,
    parse_resume,
    pdf_text,
    read_resume,
    write_bank,
    write_profile_if_missing,
)
from tests.pdf_fixture import blank_pdf, text_pdf

RESUME = """KATE SANTOS
Manila, Philippines
kate@example.com | +63 917 555 1234 | linkedin.com/in/katesantos | github.com/katesantos

SUMMARY
Information Systems student with hands-on web development experience.

EXPERIENCE
IT Support Intern
Northstar Cloud | Jun 2024 – Present
- Resolved 40+ support tickets per month.
- Documented fixes in the team wiki.

PROJECTS
Marle Hotel Booking | React, Node.js, SQLite
- Built a booking flow with role-based access control.
- Deployed on Cloudflare Workers.

EDUCATION
BS Information Systems — University of Santo Tomas — 2022 – 2026

SKILLS
Languages: JavaScript, TypeScript, PHP
Cloud: Cloudflare Workers, Docker

CERTIFICATIONS
- Certified in Cybersecurity (ISC2)
"""


def test_parse_reads_contact_and_sections():
    parsed = parse_resume(RESUME)

    assert parsed.name == "KATE SANTOS"
    assert parsed.email == "kate@example.com"
    assert parsed.phone == "+63 917 555 1234"
    assert parsed.location == "Manila, Philippines"
    assert parsed.linkedin == "linkedin.com/in/katesantos"
    assert parsed.github == "github.com/katesantos"
    assert "Information Systems student" in parsed.summary

    assert len(parsed.experience) == 1
    job = parsed.experience[0]
    assert job.title == "IT Support Intern"
    assert job.org == "Northstar Cloud"
    assert job.dates == "Jun 2024 – Present"
    assert len(job.bullets) == 2

    assert len(parsed.projects) == 1
    project = parsed.projects[0]
    assert project.title == "Marle Hotel Booking"
    assert project.tech == "React, Node.js, SQLite"
    assert len(project.bullets) == 2

    assert len(parsed.education) == 1
    assert parsed.education[0].school == "University of Santo Tomas"
    assert parsed.education[0].degree == "BS Information Systems"
    assert parsed.education[0].dates == "2022 – 2026"

    labels = [group.label for group in parsed.skill_groups]
    assert labels == ["Languages", "Cloud"]
    assert parsed.skill_groups[0].items == ["JavaScript", "TypeScript", "PHP"]
    assert parsed.cert_groups[0].label == "Certifications"
    assert parsed.cert_groups[0].items == ["Certified in Cybersecurity (ISC2)"]


def test_a_file_without_headings_keeps_its_text_as_summary():
    parsed = parse_resume("Kate Santos\nkate@example.com\nFive years of support work.")
    assert parsed.name == "Kate Santos"
    assert "Five years of support work" in parsed.summary
    assert "kate@example.com" not in parsed.summary
    assert parsed.warnings


def test_word_list_paragraphs_keep_their_bullets():
    xml = (
        "<w:document><w:body>"
        "<w:p><w:r><w:t>Projects</w:t></w:r></w:p>"
        "<w:p><w:pPr><w:numPr><w:ilvl w:val=\"0\"/><w:numId w:val=\"1\"/></w:numPr></w:pPr>"
        "<w:r><w:t>Did a thing</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)

    text = docx_text(buffer.getvalue())
    assert text.splitlines() == ["Projects", "- Did a thing"]


PDF_LINES = [
    "KATE SANTOS",
    "Manila, Philippines",
    "kate@example.com | +63 917 555 1234 | linkedin.com/in/katesantos | github.com/katesantos",
    "",
    "SUMMARY",
    "Information Systems student with hands-on web development experience.",
    "",
    "EXPERIENCE",
    "IT Support Intern",
    "Northstar Cloud | Jun 2024 - Present",
    "- Resolved 40+ support tickets per month.",
    "- Documented fixes in the team wiki.",
    "",
    "PROJECTS",
    "Marle Hotel Booking | React, Node.js, SQLite",
    "- Built a booking flow with role-based access control.",
    "",
    "EDUCATION",
    "BS Information Systems | University of Santo Tomas | 2022 - 2026",
    "",
    "SKILLS",
    "Languages: JavaScript, TypeScript, PHP",
]


def test_a_pdf_resume_is_read_like_a_docx():
    text = read_resume("Kate-Santos-Resume.pdf", text_pdf(PDF_LINES))
    parsed = parse_resume(text)

    assert parsed.name == "KATE SANTOS"
    assert parsed.email == "kate@example.com"
    assert "Information Systems student" in parsed.summary
    assert [job.title for job in parsed.experience] == ["IT Support Intern"]
    assert parsed.experience[0].bullets == [
        "Resolved 40+ support tickets per month.",
        "Documented fixes in the team wiki.",
    ]
    assert [project.title for project in parsed.projects] == ["Marle Hotel Booking"]
    assert parsed.education[0].school == "University of Santo Tomas"
    assert parsed.education[0].degree == "BS Information Systems"
    assert parsed.skill_groups[0].items == ["JavaScript", "TypeScript", "PHP"]


def test_a_scanned_pdf_says_it_has_no_text():
    with pytest.raises(ValueError) as error:
        pdf_text(blank_pdf())
    message = str(error.value)
    assert "picture" in message
    assert "scanned" in message
    assert ".docx" in message  # tells the person what to do next


def test_a_damaged_pdf_is_reported_not_crashed():
    with pytest.raises(ValueError, match="could not be read as a PDF"):
        read_resume("resume.pdf", b"not a pdf at all")


def test_an_unsupported_type_names_the_formats_that_work():
    with pytest.raises(ValueError, match="PDF"):
        read_resume("resume.pages", b"whatever")


def test_a_pdf_import_writes_the_same_notes(tmp_path):
    parsed, bank, counts, profile_written = import_resume(
        "Kate-Santos-Resume.pdf",
        text_pdf(PDF_LINES),
        bank_root=tmp_path / "imports",
        profile_path=tmp_path / "profile.json",
    )
    assert counts == {
        "experience": 1,
        "projects": 1,
        "education": 1,
        "skills": 1,
        "certs": 0,
        "summary": 1,
    }
    assert profile_written is True
    notes = load_bank(bank)
    assert {note.type for note in notes} == {
        "summary",
        "experience",
        "project",
        "education",
        "skills",
    }


def test_write_bank_round_trips_through_the_loader(tmp_path):
    parsed = parse_resume(RESUME)
    counts = write_bank(parsed, tmp_path / "bank")

    assert counts == {"experience": 1, "projects": 1, "education": 1, "skills": 2, "certs": 1, "summary": 1}
    notes = load_bank(tmp_path / "bank")
    types = {note.type for note in notes}
    assert types == {"experience", "project", "education", "skills", "certs", "summary"}

    project = next(note for note in notes if note.type == "project")
    assert project.bullets == (
        "Built a booking flow with role-based access control.",
        "Deployed on Cloudflare Workers.",
    )
    assert project.data["source"] == "imported from an uploaded resume"
    assert project.data["tech"] == "React, Node.js, SQLite"


def test_reimport_replaces_only_generated_notes(tmp_path):
    parsed = parse_resume(RESUME)
    bank = tmp_path / "bank"
    write_bank(parsed, bank)
    write_bank(parsed, bank)  # a second upload of the same resume is fine
    assert len(load_bank(bank)) == 7


def test_import_refuses_to_delete_hand_written_notes(tmp_path):
    bank = tmp_path / "bank"
    (bank / "projects").mkdir(parents=True)
    (bank / "projects" / "mine.md").write_text(
        "---\ntype: project\nid: mine\ntitle: Mine\n---\n\n- my own bullet\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="refusing"):
        write_bank(parse_resume(RESUME), bank)


def test_profile_is_json_and_written_only_once(tmp_path):
    parsed = parse_resume(RESUME)
    profile = tmp_path / "profile.json"

    assert write_profile_if_missing(parsed, profile) is True
    data = json.loads(profile.read_text(encoding="utf-8"))
    assert data["name"] == "KATE SANTOS"
    assert data["email"] == "kate@example.com"

    profile.write_text('{"name": "Someone else"}\n', encoding="utf-8")
    assert write_profile_if_missing(parsed, profile) is False
    assert json.loads(profile.read_text(encoding="utf-8"))["name"] == "Someone else"


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(
    not (ROOT / "profile.json").is_file(),
    reason="the renderer needs profile.json, which is not committed",
)
def test_the_imported_bank_is_what_gets_rendered(tmp_path):
    from tailor.audit import extract_paragraphs
    from tailor.pipeline import Options, build_analysis, build_documents

    parsed = parse_resume(RESUME)
    bank = tmp_path / "bank"
    write_bank(parsed, bank)

    posting = (
        "React and Node.js support role. Requirements: SQL, Docker, "
        "troubleshooting and documentation. " * 2
    )
    analysis = build_analysis(posting, Options(method="lexicon", bank=bank))
    built = build_documents(
        analysis,
        out_dir=tmp_path / "out",
        stem="imported",
        project_ids=["marle-hotel-booking"],
        company="Northstar",
        role="IT Support Intern",
        bank_dir=bank,
        allow_overwrite=True,
    )

    text = " ".join(extract_paragraphs(built["docx"]))
    assert "Marle Hotel Booking" in text
    assert "Built a booking flow with role-based access control." in text
    assert "Yomi" not in text  # a project that only exists in the vault bank


def test_import_resume_writes_both_outputs(tmp_path):
    parsed, bank, counts, profile_written = import_resume(
        "Kate-Santos-Resume.txt",
        RESUME.encode("utf-8"),
        bank_root=tmp_path / "imports",
        profile_path=tmp_path / "profile.json",
    )
    assert bank == tmp_path / "imports" / "kate-santos"
    assert counts["projects"] == 1
    assert profile_written is True
    assert parsed.projects[0].title == "Marle Hotel Booking"
