"""Gap analysis tests: missing must-haves carry evidence, coverage is honest."""

import pytest

from tailor.bank import load_bank
from tailor.gaps import find_gaps
from tailor.taxonomy import Taxonomy

SKILLS_NOTE = """---
type: skills
id: core
label: Core
tags: [react, nodejs]
items: "React, Node.js"
---
"""


@pytest.fixture()
def notes(tmp_path):
    skills_dir = tmp_path / "bank" / "skills"
    skills_dir.mkdir(parents=True)
    (skills_dir / "core.md").write_text(SKILLS_NOTE, encoding="utf-8")
    return load_bank(tmp_path / "bank")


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


def test_missing_must_haves_are_reported_with_evidence(notes, taxonomy):
    report = find_gaps(
        analysis(
            ("react", "React", "must", "Experience with React."),
            ("docker", "Docker", "must", "Working knowledge of Docker."),
            ("kubernetes", "Kubernetes", "nice", "Kubernetes is a plus."),
        ),
        notes,
        taxonomy,
    )
    assert [skill["id"] for skill in report["missing_skills"]] == ["docker"]
    assert report["missing_skills"][0]["evidence"] == "Working knowledge of Docker."
    assert report["coverage"] == 0.5
    assert report["must_total"] == 2
    assert report["must_covered"] == 1


def test_nice_to_haves_do_not_count_against_coverage(notes, taxonomy):
    report = find_gaps(
        analysis(("react", "React", "must", "React."), ("graphql", "GraphQL", "nice", "GraphQL a plus.")),
        notes,
        taxonomy,
    )
    assert report["missing_skills"] == []
    assert report["coverage"] == 1.0


def test_posting_without_must_haves_is_full_coverage(notes, taxonomy):
    report = find_gaps(analysis(("graphql", "GraphQL", "nice", "GraphQL a plus.")), notes, taxonomy)
    assert report["must_total"] == 0
    assert report["coverage"] == 1.0


def test_bank_tags_count_as_coverage_through_aliases(notes, taxonomy):
    # The bank tags "react"; the posting asks for React. Covered.
    report = find_gaps(analysis(("react", "React", "must", "React.")), notes, taxonomy)
    assert report["missing_skills"] == []
