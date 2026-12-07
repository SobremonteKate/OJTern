"""Document audit: fabricated numbers and unattested skills must be reported."""

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from tailor.audit import AuditError, audit_document, extract_paragraphs
from tailor.bank import load_bank
from tailor.taxonomy import Taxonomy


def write_docx(path: Path, paragraphs: list[str]) -> Path:
    body = "".join(
        f"<w:p><w:r><w:t>{escape(paragraph)}</w:t></w:r></w:p>" for paragraph in paragraphs
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f"<?xml version='1.0' encoding='UTF-8'?><w:document><w:body>{body}</w:body></w:document>",
        )
    return path


@pytest.fixture(scope="module")
def taxonomy():
    return Taxonomy.load()


@pytest.fixture()
def bank(tmp_path):
    projects = tmp_path / "bank" / "projects"
    projects.mkdir(parents=True)
    (projects / "work.md").write_text(
        "---\ntype: projects\nid: work\ntitle: Client work\ntags: [react]\n---\n"
        "- Delivered 10+ client projects since 2020 with React and Node.js.\n",
        encoding="utf-8",
    )
    (projects / "study.md").write_text(
        "---\ntype: education\nid: study\nschool: Sample University\n"
        "dates: 2019 - 2023\n---\n",
        encoding="utf-8",
    )
    skills = tmp_path / "bank" / "skills"
    skills.mkdir(parents=True)
    (skills / "front.md").write_text(
        '---\ntype: skills\nid: front\nlabel: Front end\nitems: "React, Node.js"\n'
        "tags: [react, nodejs]\n---\n",
        encoding="utf-8",
    )
    return load_bank(tmp_path / "bank"), tmp_path


def test_clean_document_passes(bank, taxonomy, tmp_path):
    notes, _ = bank
    docx = write_docx(
        tmp_path / "clean.docx",
        ["React and Node.js", "Delivered 10+ client projects since 2020 with React."],
    )
    report = audit_document(docx, notes, taxonomy)
    assert report["ok"] is True
    assert report["violations"] == []
    assert report["checked"]["numbers"] >= 2
    assert report["checked"]["skills"] >= 2


def test_fabricated_number_is_reported(bank, taxonomy, tmp_path):
    notes, _ = bank
    docx = write_docx(
        tmp_path / "number.docx",
        ["Delivered 10+ client projects since 2020.", "Scaled the team to 99 engineers."],
    )
    report = audit_document(docx, notes, taxonomy)
    assert report["ok"] is False
    violation = next(item for item in report["violations"] if item["kind"] == "number")
    assert violation["value"] == "99"
    assert "99 engineers" in violation["context"]


def test_unattested_skill_is_reported(bank, taxonomy, tmp_path):
    notes, _ = bank
    docx = write_docx(
        tmp_path / "skill.docx",
        ["Built dashboards with Kubernetes and React."],
    )
    report = audit_document(docx, notes, taxonomy)
    assert report["ok"] is False
    skills = [item for item in report["violations"] if item["kind"] == "skill"]
    assert [item["value"] for item in skills] == ["kubernetes"]
    assert skills[0]["name"] == "Kubernetes"
    # React is in the bank, so it is not reported.
    assert all(item["value"] != "react" for item in skills)


def test_contact_lines_are_skipped(bank, taxonomy, tmp_path):
    notes, _ = bank
    docx = write_docx(
        tmp_path / "contact.docx",
        [
            "Kate Santos",
            "you@example.com · +63 917 123 4567",
            "github.com/kate",
            "61188603619500Kate Sobremonte",  # phone and name concatenated by the template
        ],
    )
    report = audit_document(docx, notes, taxonomy)
    assert report["ok"] is True


def test_profile_lines_are_exempt(bank, taxonomy, tmp_path):
    notes, _ = bank
    headline = "Full Stack Developer — 4th year student"
    docx = write_docx(tmp_path / "profile.docx", [headline, "React and Node.js"])

    report = audit_document(docx, notes, taxonomy)
    assert report["ok"] is False  # nothing in the bank says "Full Stack Developer"

    report = audit_document(docx, notes, taxonomy, exempt_lines=[headline])
    assert report["ok"] is True, report["violations"]


def test_dates_from_frontmatter_are_allowed(bank, taxonomy, tmp_path):
    notes, _ = bank
    docx = write_docx(tmp_path / "dates.docx", ["Sample University 2019 - 2023"])
    report = audit_document(docx, notes, taxonomy)
    assert report["ok"] is True


def test_verified_summary_is_not_audited_twice(bank, taxonomy, tmp_path):
    notes, _ = bank
    summary = "Delivered 42 client projects."
    docx = write_docx(tmp_path / "summary.docx", [summary, "React and Node.js"])
    report = audit_document(docx, notes, taxonomy, verified_summary=summary)
    assert report["ok"] is True


def test_unreadable_docx_raises(tmp_path):
    with pytest.raises(AuditError):
        extract_paragraphs(tmp_path / "missing.docx")
