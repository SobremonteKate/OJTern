"""Summary composition tests: traceability, limits, fallback, determinism."""

import pytest

from tailor.bank import load_bank
from tailor.compose import compose_summary, load_templates, verify
from tailor.facts import load_facts
from tailor.taxonomy import Taxonomy

SUMMARY_NOTE = """---
type: summary
id: base
tags: []
text: "Base summary text kept as the fallback."
---
"""

FACT_PROJECTS = """---
type: facts
id: fact-projects
claim: "Delivered 10+ client web projects since 2020"
tags: [web, fullstack]
---
"""

FACT_ADMIN = """---
type: facts
id: fact-admin
claim: "Processed 100+ applications"
tags: [admin]
---
"""

SKILLS_NOTE = """---
type: skills
id: core
label: Core
tags: [react, nodejs]
items: "React, Node.js"
---
"""

FACT_CERTS = """---
type: facts
id: fact-certs
claim: "Certified in cloud fundamentals"
tags: [cloud, aws]
---
"""

SKILLS_ELSEWHERE = """---
type: skills
id: elsewhere
label: Elsewhere
tags: [docker]
items: "Docker"
---
"""

CERTS_NOTE = """---
type: certs
id: certs-cloud
label: Cloud
tags: [aws, cloud]
items: "AWS Cloud 101"
---
"""

ANALYSIS = {
    "role_type": {"label": "fullstack"},
    "tags": ["react", "nodejs"],
    "skills": [
        {"id": "react", "name": "React", "importance": "must", "category": "frontend"},
        {"id": "nodejs", "name": "Node.js", "importance": "must", "category": "backend"},
    ],
}


@pytest.fixture()
def notes(tmp_path):
    bank = tmp_path / "bank"
    entries = {
        "summary/base.md": SUMMARY_NOTE,
        "facts/fact-projects.md": FACT_PROJECTS,
        "facts/fact-admin.md": FACT_ADMIN,
        "facts/fact-certs.md": FACT_CERTS,
        "skills/core.md": SKILLS_NOTE,
        "certs/certs-cloud.md": CERTS_NOTE,
    }
    for relative, text in entries.items():
        path = bank / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return load_bank(bank)


@pytest.fixture(scope="module")
def taxonomy():
    return Taxonomy.load()


def test_composed_summary_is_traceable(notes, taxonomy):
    result = compose_summary(ANALYSIS, notes, taxonomy)
    assert result.source == "composed"
    assert result.checks["passed"] is True, result.checks["reasons"]
    assert "10+ client web projects" in result.text
    assert "React" in result.text
    assert len(result.text) <= 420


def test_a_bank_without_facts_still_composes_from_the_posting(tmp_path, taxonomy):
    # An imported resume has no facts notes, so there is no proof sentence; the
    # role and the posting's covered must-haves are still real, and the summary
    # has to change with the posting instead of quoting the old one.
    bank = tmp_path / "bank"
    (bank / "summary").mkdir(parents=True)
    (bank / "summary" / "base.md").write_text(SUMMARY_NOTE, encoding="utf-8")
    (bank / "skills").mkdir()
    (bank / "skills" / "core.md").write_text(SKILLS_NOTE, encoding="utf-8")
    notes = load_bank(bank)

    result = compose_summary(ANALYSIS, notes, taxonomy)
    assert result.source == "composed"
    assert result.checks["passed"] is True, result.checks["reasons"]
    assert "React" in result.text
    assert "Base summary text" not in result.text


def test_a_bank_with_nothing_to_say_uses_its_own_summary(tmp_path, taxonomy):
    bank = tmp_path / "bank"
    (bank / "summary").mkdir(parents=True)
    (bank / "summary" / "base.md").write_text(SUMMARY_NOTE, encoding="utf-8")
    (bank / "skills").mkdir()
    (bank / "skills" / "elsewhere.md").write_text(SKILLS_ELSEWHERE, encoding="utf-8")

    result = compose_summary(ANALYSIS, load_bank(bank), taxonomy)
    assert result.source == "base-summary:base"
    assert result.text == "Base summary text kept as the fallback."
    assert result.checks["passed"] is True
    assert result.checks["mode"] == "summary-note"


def test_a_bank_without_facts_or_summary_composes_nothing(tmp_path, taxonomy):
    bank = tmp_path / "bank"
    (bank / "skills").mkdir(parents=True)
    (bank / "skills" / "elsewhere.md").write_text(SKILLS_ELSEWHERE, encoding="utf-8")

    result = compose_summary(ANALYSIS, load_bank(bank), taxonomy)
    assert result.source == "none"
    assert result.text == ""
    assert result.checks["mode"] == "no-facts"


def test_limits_are_respected(notes, taxonomy):
    result = compose_summary(ANALYSIS, notes, taxonomy)
    sentences = [part for part in result.text.split(". ") if part.strip()]
    assert len(sentences) <= 4


def test_number_outside_facts_triggers_the_base_summary(notes, taxonomy):
    templates = load_templates()
    templates["sentences"]["skills"] = "Built 7 projects with {skills}."
    result = compose_summary(ANALYSIS, notes, taxonomy, templates=templates)
    assert result.source.startswith("base-summary:")
    assert result.text == "Base summary text kept as the fallback."
    assert any("7" in reason for reason in result.checks["reasons"])


def test_skill_outside_the_bank_triggers_the_base_summary(notes, taxonomy):
    templates = load_templates()
    templates["sentences"]["skills"] = "Expert in Kubernetes and {skills}."
    result = compose_summary(ANALYSIS, notes, taxonomy, templates=templates)
    assert result.checks["passed"] is False
    assert any("kubernetes" in reason for reason in result.checks["reasons"])


def test_verify_reports_each_kind_of_problem(notes, taxonomy):
    facts = load_facts(notes)
    bank_skills = {"react"}
    reasons = verify(
        "Expert in Kubernetes with 99 deployments. Built 3 apps.",
        facts=facts,
        bank_skills=bank_skills,
        taxonomy=taxonomy,
        max_sentences=1,
        max_chars=40,
    )
    text = " ".join(reasons)
    assert "kubernetes" in text
    assert "99" in text
    assert "3" in text
    assert "characters" in text
    assert "sentences" in text


def test_fact_is_chosen_by_posting_tags(notes, taxonomy):
    admin_analysis = {**ANALYSIS, "tags": ["admin"]}
    result = compose_summary(admin_analysis, notes, taxonomy)
    assert "100+ applications" in result.text


def test_role_phrase_is_not_treated_as_a_bank_skill_claim(notes, taxonomy):
    # "IT support" is a role in the template, and the dictionary also calls it a
    # skill that this synthetic bank lacks; that alone must not force a fallback.
    analysis = {**ANALYSIS, "role_type": {"label": "it-support"}, "tags": [], "skills": []}
    result = compose_summary(analysis, notes, taxonomy)
    assert result.source == "composed", result.checks["reasons"]


def test_cert_fact_is_not_reused_as_the_proof_sentence(notes, taxonomy):
    cloud_analysis = {**ANALYSIS, "tags": ["cloud"]}
    result = compose_summary(cloud_analysis, notes, taxonomy)
    assert "Certified in Cloud" in result.text  # certificate sentence is present
    assert "Certified in cloud fundamentals" not in result.text  # proof is something else
    assert result.checks["passed"] is True, result.checks["reasons"]


def test_certificate_labels_with_dates_or_awards_are_skipped(notes, taxonomy):
    extra = notes[0].path.parent.parent  # bank root, reused to add two cert notes
    (extra / "certs" / "certs-dated.md").write_text(
        "---\ntype: certs\nid: certs-dated\nlabel: \"Cisco Academy (Sep - Nov 2026)\"\ntags: [cisco]\n---\n",
        encoding="utf-8",
    )
    (extra / "certs" / "certs-awards.md").write_text(
        "---\ntype: certs\nid: certs-awards\nlabel: \"Awards\"\ntags: [cisco]\n---\n",
        encoding="utf-8",
    )
    reloaded = load_bank(extra)
    result = compose_summary(ANALYSIS, reloaded, taxonomy)
    assert "2026" not in result.text
    assert "Awards" not in result.text


def test_composition_is_deterministic(notes, taxonomy):
    assert compose_summary(ANALYSIS, notes, taxonomy) == compose_summary(ANALYSIS, notes, taxonomy)
