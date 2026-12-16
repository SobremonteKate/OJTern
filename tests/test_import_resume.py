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
    _heading_for,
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


def test_a_pdf_line_wrap_keeps_one_bullet_and_one_entry():
    # A PDF breaks a sentence at the right margin; the tail used to look like a
    # new project, so the resume got a title made of "tokens, login lockout...".
    lines = [
        "KATE SANTOS",
        "kate@example.com",
        "",
        "PROJECTS",
        "Marle Hotel System | PHP 8, MySQL, Bootstrap",
        "- Built a 3-role permission model (owner, manager, front desk) that keeps each staff console separate, with CSRF",
        "tokens, login lockout, and safe file uploads.",
        "- Designed an append-only sync model with per-field timestamps and tombstones, so 2+ devices converge without",
        "overwriting each other.",
    ]
    parsed = parse_resume(read_resume("Kate-Santos-Resume.pdf", text_pdf(lines)))

    assert [project.title for project in parsed.projects] == ["Marle Hotel System"]
    assert parsed.projects[0].bullets == [
        "Built a 3-role permission model (owner, manager, front desk) that keeps each staff console separate, with CSRF tokens, login lockout, and safe file uploads.",
        "Designed an append-only sync model with per-field timestamps and tombstones, so 2+ devices converge without overwriting each other.",
    ]


def test_two_short_header_lines_are_still_two_lines():
    lines = [
        "EXPERIENCE",
        "Freelance Web Developer",
        "Self-employed, Remote",
        "- Delivered 10+ client web projects end to end, from requirements and database design to deployment and support, across two businesses.",
    ]
    parsed = parse_resume(read_resume("Kate-Santos-Resume.pdf", text_pdf(lines)))

    assert parsed.experience[0].title == "Freelance Web Developer"
    assert parsed.experience[0].org == "Self-employed, Remote"


def test_a_cut_off_parenthesis_is_rejoined():
    lines = ["EDUCATION", "Kolehiyo ng Lungsod ng Dasmariñas (Expected", "2023 - 2027)"]
    parsed = parse_resume(read_resume("Kate-Santos-Resume.pdf", text_pdf(lines)))

    assert len(parsed.education) == 1
    assert parsed.education[0].school == "Kolehiyo ng Lungsod ng Dasmariñas"
    assert parsed.education[0].dates == "2023 – 2027"


CERT_SECTION = """KATE SANTOS
kate@example.com

EDUCATION
BS Information Systems | University of Santo Tomas | 2022 - 2026

CERTIFICATIONS AND AWARDS
- Certified in Cybersecurity (ISC2)
- Data Analytics NC III (TESDA)
"""


def test_certifications_and_awards_is_its_own_section():
    # The heading was unknown, so the certificates were parsed as more schools.
    parsed = parse_resume(CERT_SECTION)

    assert [entry.school for entry in parsed.education] == ["University of Santo Tomas"]
    assert parsed.cert_groups[0].label == "Certifications and Awards"
    assert parsed.cert_groups[0].items == [
        "Certified in Cybersecurity (ISC2)",
        "Data Analytics NC III (TESDA)",
    ]


ATS_VARIANTS = """JANE DELA CRUZ
jane@example.com | +63 917 555 1234

CAREER OBJECTIVE
Information Systems student who likes small tools.

TECHNICAL PROFICIENCIES
Languages: JavaScript, TypeScript, PHP
Frameworks: React, Node.js

SELECTED PROJECTS
Booking App | React, Node.js
- Built a booking flow with role-based access control.

WORK HISTORY
IT Support Intern
Northstar Cloud | Jun 2024 - Present
- Resolved 40+ support tickets per month.

ACADEMIC BACKGROUND
BS Information Systems | University of Santo Tomas | 2022 - 2026

CERTIFICATIONS & TRAINING
- Certified in Cybersecurity (ISC2)

INTERESTS
Reading, running
"""


def test_headings_from_other_resume_sites_are_understood():
    # Workday, LinkedIn and Canva all name the same sections differently; the
    # importer reads the words a heading is made of, not one fixed table.
    parsed = parse_resume(ATS_VARIANTS)

    assert "small tools" in parsed.summary
    assert [group.label for group in parsed.skill_groups] == ["Languages", "Frameworks"]
    assert [project.title for project in parsed.projects] == ["Booking App"]
    assert [job.title for job in parsed.experience] == ["IT Support Intern"]
    assert [entry.degree for entry in parsed.education] == ["BS Information Systems"]
    assert parsed.cert_groups[0].label == "Certifications"
    assert parsed.cert_groups[0].items == ["Certified in Cybersecurity (ISC2)"]
    assert any("Interests" in warning for warning in parsed.warnings)


# Every word of these lines is a heading word, yet each is content: a field of
# study, a duty, a skill group, a work-rights statement. Reading one as a
# heading deletes the line and sends the lines under it to the wrong section.
CONTENT_LINES = (
    "Project Management",
    "Work Authorization",
    "Information Technology",
    "Information Systems",
    "Management Information Systems",
    "Technical Support",
    "Software Development",
    "Web Development",
    "Cloud Technologies",
    "Technical Writing",
    "Academic Writing",
    "Team Work",
    "Software Tools",
    "Personal Details",
)


def test_lines_that_are_content_are_not_read_as_headings():
    for line in CONTENT_LINES:
        assert _heading_for(line) is None, line


def test_heading_words_still_name_real_sections():
    # The malformed heading is rejected only when its section word is missing
    # from the start; headings that lead with a qualifier or end with a section
    # noun keep working.
    expected = {
        "Professional Experience": "experience",
        "Work Experience": "experience",
        "Project Details": "projects",
        "Core Competencies": "skills",
        "Technical Skills": "skills",
        "Key Technologies": "skills",
        "Education and Training": "education",
        "Training and Experience": "experience",
        "Certifications and Awards": "certs",
        "Information Technology Skills": "skills",
        "Relevant Coursework": "education",
        "Additional Skills": "skills",
        "Achievements": "certs",
        "Languages": "skills",
        "Interests": "ignore",
    }
    for line, kind in expected.items():
        hit = _heading_for(line)
        assert hit is not None and hit[0] == kind, line


def test_a_field_of_study_is_not_its_own_section():
    # An education block that prints the school, the major and the dates on
    # separate lines: the major must stay where it is, not become a section.
    text = (
        "KATE SANTOS\nkate@example.com\n\n"
        "EDUCATION\n"
        "University of Santo Tomas\n"
        "Information Technology\n"
        "2022 - 2026\n"
    )
    parsed = parse_resume(text)

    assert [entry.school for entry in parsed.education] == [
        "University of Santo Tomas",
        "Information Technology",
    ]
    assert parsed.skill_groups == []


def test_skill_lines_that_look_like_headings_stay_in_the_skills_section():
    text = (
        "KATE SANTOS\nkate@example.com\n\n"
        "SKILLS\n"
        "Languages: Python, JavaScript\n"
        "Project Management\n"
        "Work Authorization\n"
    )
    parsed = parse_resume(text)

    assert [(group.label, group.items) for group in parsed.skill_groups] == [
        ("Languages", ["Python", "JavaScript"]),
        ("Skills", ["Project Management", "Work Authorization"]),
    ]


def test_a_location_beside_a_school_is_not_its_own_school():
    text = (
        "KATE SANTOS\nkate@example.com\n\nEDUCATION\n"
        "Dasmariñas, Cavite\n"
        "BS Information Systems | Kolehiyo ng Lungsod ng Dasmariñas | 2022 - 2026\n"
    )
    parsed = parse_resume(text)

    assert [entry.degree for entry in parsed.education] == ["BS Information Systems"]
    assert any("Dasmariñas, Cavite" in warning for warning in parsed.warnings)


def test_many_skipped_education_lines_give_one_warning():
    text = (
        "KATE\nkate@example.com\n\n"
        "EDUCATION\n"
        "BS Information Systems | University A | 2022 - 2026\n"
        "Dasmariñas, Cavite\n"
        # "Bacoor" starts with "ba", which a substring test read as a degree.
        "Bacoor, Cavite\n"
        "Manila, Philippines\n"
    )
    parsed = parse_resume(text)

    skipped = [warning for warning in parsed.warnings if "no school, degree or dates" in warning]
    assert len(skipped) == 1
    assert "3 education lines" in skipped[0]
    assert "Dasmariñas, Cavite" in skipped[0]


def test_a_resume_without_headings_says_so_once():
    parsed = parse_resume("KATE SANTOS\nkate@example.com\n\nNo headings in this file at all.\n")

    # The summary-only message already explains the empty sections; a second
    # "no jobs or projects" warning next to it is noise.
    assert len(parsed.warnings) == 1
    assert "summary only" in parsed.warnings[0]


def test_many_education_lines_without_certificates_is_flagged():
    text = (
        "KATE\nkate@example.com\n\nEDUCATION\n"
        "BS Information Systems | University A | 2022 - 2026\n"
        "Analysts, Python Essentials 2, Subnetting Mastery, Hardware and Upgrade Support\n"
        "Data and Cloud: Data Analytics NC III (TESDA); Introduction to Cloud 101 (AWS Education)\n"
        "Cybersecurity: Ethical Hacker (Cisco Networking Academy)\n"
    )
    parsed = parse_resume(text)

    assert len(parsed.education) > 3
    assert any("no certificates were found" in warning for warning in parsed.warnings)


def test_an_unreadable_section_says_what_to_do():
    text = "JANE\njane@example.com\n\nMY JOURNEY\n- Did a thing\n\nSKILLS\nLanguages: JavaScript\n"
    parsed = parse_resume(text)

    assert not parsed.experience and not parsed.projects
    assert any("save it as a .txt" in warning for warning in parsed.warnings)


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


def test_one_certificate_note_per_line_with_its_own_tags(tmp_path):
    resume = RESUME.replace(
        "- Certified in Cybersecurity (ISC2)\n",
        "- Certified in Cybersecurity (ISC2)\n"
        "- Data Analytics NC III (TESDA)\n"
        "- IT Customer Support Basics (Cisco)\n"
        "- With High Honors and Best in Work Immersion\n",
    )
    counts = write_bank(parse_resume(resume), tmp_path / "bank")

    assert counts["certs"] == 4
    notes = [note for note in load_bank(tmp_path / "bank") if note.type == "certs"]
    by_item = {note.data["items"]: note.data for note in notes}
    assert list(by_item) == [
        "Certified in Cybersecurity (ISC2)",
        "Data Analytics NC III (TESDA)",
        "IT Customer Support Basics (Cisco)",
        "With High Honors and Best in Work Immersion",
    ]
    assert by_item["Certified in Cybersecurity (ISC2)"]["tags"] == ["cybersecurity"]
    assert by_item["Data Analytics NC III (TESDA)"]["tags"] == ["data-analysis"]
    # "Cisco" is the issuer, so it must not become a tag that pulls the support
    # certificate into every posting that mentions Cisco.
    assert by_item["IT Customer Support Basics (Cisco)"]["tags"] == ["customer-support"]
    # Nothing to match on, so this one has to print everywhere.
    assert by_item["With High Honors and Best in Work Immersion"]["always"] is True
    assert by_item["Certified in Cybersecurity (ISC2)"]["always"] is False


def test_reimport_replaces_only_generated_notes(tmp_path):
    parsed = parse_resume(RESUME)
    bank = tmp_path / "bank"
    write_bank(parsed, bank)
    write_bank(parsed, bank)  # a second upload of the same resume is fine
    assert len(load_bank(bank)) == 7


def test_reimport_keeps_the_skills_attested_in_that_bank(tmp_path):
    bank = tmp_path / "bank"
    write_bank(parse_resume(RESUME), bank)
    attested = bank / "skills" / "attested.md"
    attested.write_text(
        "---\ntype: skills\nid: attested\nlabel: Additional\nitems: Docker\nsource: attested by Kate\n---\n",
        encoding="utf-8",
    )

    write_bank(parse_resume(RESUME), bank)  # uploading the resume again

    assert attested.is_file()
    assert "attested by Kate" in attested.read_text(encoding="utf-8")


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
