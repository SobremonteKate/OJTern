"""Extractor tests: importance rules, evidence and determinism."""

from tailor.extract import analyze, decide_importance
from tailor.taxonomy import Taxonomy

POSTING = """
Acme Cloud is hiring a platform intern.

About us
We run infrastructure for 30 stores.

Responsibilities
- Help maintain Terraform modules and container images.
- Support our CI/CD pipelines.

Requirements
- Working knowledge of Linux and Git.
- Basic Python scripting.

Preferred qualifications
- Exposure to Kubernetes.

Benefits
- HMO and a shuttle.
Acme is an equal opportunity employer.
"""


def test_importance_cues_override_the_section():
    assert decide_importance("responsibilities", "Docker is required.") == "must"
    assert decide_importance("requirements", "Kubernetes is a plus.") == "nice"
    assert decide_importance("requirements", "You have Docker.") == "must"
    assert decide_importance("preferred", "You have Docker.") == "nice"
    assert decide_importance("responsibilities", "You have Docker.") == "mentioned"


def test_analyze_is_deterministic_and_evidence_backed():
    taxonomy = Taxonomy.load()
    first = analyze(POSTING, taxonomy)
    second = analyze(POSTING, taxonomy)
    assert first == second
    assert first["skills"], "expected at least one skill"
    for skill in first["skills"]:
        assert skill["evidence"].strip(), f"{skill['id']} has no evidence sentence"
    assert first["tags"] == [skill["id"] for skill in first["skills"]]


def test_analyze_uses_sections_for_importance():
    taxonomy = Taxonomy.load()
    by_id = {skill["id"]: skill["importance"] for skill in analyze(POSTING, taxonomy)["skills"]}
    assert by_id["linux-admin"] == "must"
    assert by_id["python"] == "must"
    assert by_id["kubernetes"] == "nice"
    assert by_id["terraform"] == "mentioned"
