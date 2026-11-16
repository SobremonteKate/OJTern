"""Keyword coverage: must-haves literally present in the rendered docx."""

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from tailor.keywords import keyword_coverage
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


def analysis(*skills):
    return {
        "skills": [
            {"id": skill_id, "name": name, "importance": importance, "evidence": evidence}
            for skill_id, name, importance, evidence in skills
        ]
    }


def test_reports_named_renamed_and_missing(taxonomy, tmp_path):
    docx = write_docx(
        tmp_path / "resume.docx",
        ["Built RESTful APIs with React.", "Shipped dashboards for clients."],
    )
    report = keyword_coverage(
        docx,
        analysis(
            ("react", "React", "must", "Experience with React."),
            ("rest-api", "REST APIs", "must", "Strong REST APIs and JSON skills."),
            ("docker", "Docker", "must", "Working knowledge of Docker."),
        ),
        taxonomy,
    )

    by_id = {row["id"]: row for row in report["skills"]}
    assert by_id["react"]["status"] == "named"
    assert by_id["react"]["found"] == "React"

    # The posting says "REST APIs", the resume says "RESTful APIs": same skill,
    # different wording, still counted.
    assert by_id["rest-api"]["status"] == "renamed"
    assert by_id["rest-api"]["posting_term"].lower().startswith("rest api")
    assert "restful" in by_id["rest-api"]["found"].lower()

    assert by_id["docker"]["status"] == "missing"
    assert by_id["docker"]["found"] is None
    assert "Docker" in by_id["docker"]["evidence"]

    assert report["must_total"] == 3
    assert report["covered"] == 2
    assert report["coverage"] == pytest.approx(0.667, abs=0.001)
    assert report["missing"] == ["docker"]


def test_only_must_haves_are_measured(taxonomy, tmp_path):
    docx = write_docx(tmp_path / "resume.docx", ["React and Docker."])
    report = keyword_coverage(
        docx,
        analysis(
            ("react", "React", "must", "React."),
            ("docker", "Docker", "nice", "Docker is a plus."),
            ("kubernetes", "Kubernetes", "mentioned", "Kubernetes."),
        ),
        taxonomy,
    )
    assert report["must_total"] == 1
    assert [row["id"] for row in report["skills"]] == ["react"]


def test_no_must_haves_is_full_coverage(taxonomy, tmp_path):
    docx = write_docx(tmp_path / "resume.docx", ["Anything."])
    report = keyword_coverage(docx, analysis(("react", "React", "nice", "React.")), taxonomy)
    assert report["must_total"] == 0
    assert report["coverage"] == 1.0
    assert report["skills"] == []


def test_measurement_writes_nothing(taxonomy, tmp_path):
    docx = write_docx(tmp_path / "resume.docx", ["React."])
    before = sorted(path.name for path in tmp_path.iterdir())
    keyword_coverage(docx, analysis(("react", "React", "must", "React.")), taxonomy)
    assert sorted(path.name for path in tmp_path.iterdir()) == before
