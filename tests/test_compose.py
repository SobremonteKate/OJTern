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


def test_a_bank_without_facts_keeps_its_saved_summary(tmp_path, taxonomy):
    # An imported resume has no facts notes, so there is no proof sentence. A
    # role phrase plus a list of skill names is not a summary, and it reads
    # worse than the paragraph the person already wrote.
    bank = tmp_path / "bank"
    (bank / "summary").mkdir(parents=True)
    (bank / "summary" / "base.md").write_text(SUMMARY_NOTE, encoding="utf-8")
    (bank / "skills").mkdir()
    (bank / "skills" / "core.md").write_text(SKILLS_NOTE, encoding="utf-8")
    notes = load_bank(bank)

    result = compose_summary(ANALYSIS, notes, taxonomy)
    assert result.source == "base-summary:base"
    assert result.text == "Base summary text kept as the fallback."
    assert result.checks["mode"] == "summary-note"


def test_without_facts_or_a_summary_the_role_and_skills_still_ship(tmp_path, taxonomy):
    bank = tmp_path / "bank"
    (bank / "skills").mkdir(parents=True)
    (bank / "skills" / "core.md").write_text(SKILLS_NOTE, encoding="utf-8")

    result = compose_summary(ANALYSIS, load_bank(bank), taxonomy)
    assert result.source == "composed", result.checks["reasons"]
    skills_sentence = next(part["text"] for part in result.segments if part["source"]["kind"] == "skills")
    assert skills_sentence.startswith("Hands-on with ")
    assert "React" in skills_sentence and "Node.js" in skills_sentence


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
    assert result.checks["mode"] == "nothing"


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
    assert "Certified in AWS Cloud 101" in result.text  # certificate sentence is present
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


SKILLS_FOUR = """---
type: skills
id: four
label: Four
tags: [react, nodejs, typescript, php]
items: "React, Node.js, TypeScript, PHP"
---
"""

FOUR_ANALYSIS = {
    "role_type": {"label": "fullstack"},
    "tags": ["react", "nodejs", "typescript", "php"],
    "skills": [
        {"id": skill_id, "name": name, "importance": "must", "category": "languages"}
        for skill_id, name in (
            ("react", "React"),
            ("nodejs", "Node.js"),
            ("typescript", "TypeScript"),
            ("php", "PHP"),
        )
    ],
}

CLOUD_ANALYSIS = {**ANALYSIS, "tags": ["cloud"], "skills": []}

# A posting that names two must-have tools and three qualities. The qualities
# used to win the skills sentence, because it was sorted alphabetically by id.
SOFT_ANALYSIS = {
    "role_type": {"label": "fullstack"},
    "tags": ["react", "nodejs"],
    "skills": [
        {"id": "adaptability", "name": "Adaptability", "importance": "must", "category": "process"},
        {"id": "attention-to-detail", "name": "Attention to detail", "importance": "must", "category": "admin-va"},
        {"id": "backend", "name": "Back end", "importance": "must", "category": "backend"},
        {"id": "react", "name": "React", "importance": "must", "category": "frontend"},
        {"id": "nodejs", "name": "Node.js", "importance": "mention", "category": "backend"},
    ],
}

EXPERIENCE_NOTE = """---
type: experience
id: freelance
title: Freelance Web Developer
tags: [fullstack, deployment]
weight: 5
---

- Delivered 10+ client web projects end to end, from requirements and database design to deployment and support.
- Built 2 business systems still in daily use: a laundry operations system and a hotel booking system with a guest portal.
"""

ADMIN_EXPERIENCE = """---
type: experience
id: admissions
title: Admissions Office Intern
tags: [admin, records]
weight: 2
---

- Processed and verified 100+ student applications and admission requirements, keeping records confidential.
"""

DEPLOYMENT_ANALYSIS = {
    "role_type": {"label": "fullstack"},
    "tags": ["deployment", "react"],
    "skills": [
        {"id": "deployment", "name": "Deployment", "importance": "must", "category": "devops"},
        {"id": "react", "name": "React", "importance": "must", "category": "frontend"},
    ],
}


def make_bank(tmp_path, entries):
    bank = tmp_path / "bank"
    for relative, text in entries.items():
        path = bank / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return load_bank(bank)


def cert_bank(tmp_path, cert_text, filename="certs/data.md"):
    """A bank with one facts note and one certificate note."""
    return make_bank(tmp_path, {"facts/facts.md": FACT_PROJECTS, filename: cert_text})


def test_skills_sentence_names_tools_not_qualities(tmp_path, taxonomy):
    # "Hands-on with Adaptability, Attention to detail, Back end" was the reason
    # the paragraph read like a machine rather than a person.
    notes = make_bank(tmp_path, {"skills/core.md": SKILLS_NOTE})
    result = compose_summary(SOFT_ANALYSIS, notes, taxonomy)
    assert result.source == "composed", result.checks["reasons"]
    assert "Hands-on with React and Node.js." in result.text
    assert "Adaptability" not in result.text
    assert "Attention to detail" not in result.text
    assert "Back end" not in result.text


def test_four_tools_fit_when_the_posting_asks_for_them(tmp_path, taxonomy):
    notes = make_bank(tmp_path, {"skills/four.md": SKILLS_FOUR})
    result = compose_summary(FOUR_ANALYSIS, notes, taxonomy)
    skills_sentence = next(part["text"] for part in result.segments if part["source"]["kind"] == "skills")
    for name in ("React", "Node.js", "TypeScript", "PHP"):
        assert name in skills_sentence
    assert skills_sentence.startswith("Hands-on with ")
    assert " and " in skills_sentence
    assert len(result.text) <= 420


def test_an_imported_bank_quotes_its_own_experience_bullet(tmp_path, taxonomy):
    # An imported resume has no facts notes, so the old composer could only list
    # skills. The person's own bullet is already bank text and can be quoted.
    notes = make_bank(
        tmp_path,
        {
            "summary/base.md": SUMMARY_NOTE,
            "skills/core.md": SKILLS_NOTE,
            "experience/freelance.md": EXPERIENCE_NOTE,
        },
    )
    result = compose_summary(DEPLOYMENT_ANALYSIS, notes, taxonomy)
    assert result.source == "composed", result.checks["reasons"]
    assert (
        "Delivered 10+ client web projects end to end, from requirements and database design to deployment and support."
        in result.text
    )
    assert result.checks["used"]["evidence"][0]["note"] == "freelance"


IMPORTED_SUMMARY = """---
type: summary
id: imported-summary
tags: [communication]
text: "Fourth-year Information Systems student looking for a tech internship (OJT) where I can build, ship, and learn."
---
"""

# Communication and teamwork are qualities, deployment is a practice: none of
# them belongs in a list of things the person has their hands on.
EASTWEST_ANALYSIS = {
    "role_type": {"label": "admin-va"},
    "tags": ["communication", "deployment"],
    "skills": [
        {"id": "communication", "name": "Communication", "importance": "must", "category": "admin-va"},
        {"id": "deployment", "name": "Deployment", "importance": "mentioned", "category": "devops"},
        {"id": "teamwork", "name": "Teamwork", "importance": "mentioned", "category": "process"},
    ],
}

QUALITY_SKILLS = """---
type: skills
id: core
label: Core
tags: [communication, deployment, teamwork]
items: "Communication, Deployment, Teamwork"
---
"""


def test_a_quality_is_never_listed_under_hands_on(tmp_path, taxonomy):
    notes = make_bank(tmp_path, {"skills/core.md": QUALITY_SKILLS})
    result = compose_summary(EASTWEST_ANALYSIS, notes, taxonomy)
    assert "Communication" not in result.text
    assert "Teamwork" not in result.text
    assert "Hands-on with Deployment." in result.text


def test_role_plus_skill_names_gives_way_to_the_saved_summary(tmp_path, taxonomy):
    # This is the EastWest case: nothing in the bank proves fit, so the saved
    # paragraph must survive instead of being replaced by a skill list.
    notes = make_bank(
        tmp_path,
        {
            "summary/imported-summary.md": IMPORTED_SUMMARY,
            "skills/core.md": QUALITY_SKILLS,
        },
    )
    result = compose_summary(EASTWEST_ANALYSIS, notes, taxonomy)
    assert result.source == "base-summary:imported-summary"
    assert result.text.startswith("Fourth-year Information Systems student")


CERTS_NAMED = """---
type: certs
id: certs-data
label: Data and Cloud
tags: [cloud, aws]
items: "Data Analytics NC III (TESDA); Introduction to Cloud 101 (AWS Education, Sep 2026)"
---
"""

# The imported bank flattens its headings into `items` and keeps awards there.
CERTS_FLATTENED = """---
type: certs
id: certifications-and-awards
label: Certifications and Awards
tags: [cloud, aws]
items: "Data and Cloud: Data Analytics NC III (TESDA); Introduction to Cloud 101 (AWS Education, Sep 2026), Awards: With High Honors and Best in Work Immersion, Sample State University"
---
"""


def test_certificate_sentence_names_the_certificates_not_the_group(tmp_path, taxonomy):
    # "Certified in Data and Cloud" named a folder in the bank, not a
    # certificate. The real names are already written in the note's items.
    notes = cert_bank(tmp_path, CERTS_NAMED)
    analysis = CLOUD_ANALYSIS
    result = compose_summary(analysis, notes, taxonomy)
    assert result.source == "composed", result.checks["reasons"]
    assert (
        "Certified in Data Analytics NC III (TESDA) and Introduction to Cloud 101 (AWS Education)."
        in result.text
    )
    assert "Data and Cloud" not in result.text
    assert "2026" not in result.text  # the issuer's date is not part of a name


def test_certificate_headings_and_awards_are_never_named(tmp_path, taxonomy):
    notes = cert_bank(tmp_path, CERTS_FLATTENED, "certs/all.md")
    analysis = CLOUD_ANALYSIS
    result = compose_summary(analysis, notes, taxonomy)
    assert result.source == "composed", result.checks["reasons"]
    assert "Data Analytics NC III (TESDA)" in result.text
    assert "Data and Cloud:" not in result.text
    assert "Award" not in result.text
    assert "Sample State" not in result.text


def test_an_awards_note_is_not_named_as_a_certificate(tmp_path, taxonomy):
    # An imported resume files awards under the certs type, and a hand-built
    # bank can tag an awards note for every posting.
    awards = """---
type: certs
id: awards
label: Awards
tags: [cloud]
items: "Dean's List"
---
"""
    notes = cert_bank(tmp_path, awards, "certs/awards.md")
    analysis = CLOUD_ANALYSIS
    result = compose_summary(analysis, notes, taxonomy)
    assert "Dean's List" not in result.text
    assert "Certified in" not in result.text


def test_a_certificate_number_is_checked_against_its_bank_note(tmp_path, taxonomy):
    # "Introduction to Cloud 101" carries a number no facts note has; it is
    # still safe because it is quoted from the certificate note itself.
    notes = cert_bank(tmp_path, CERTS_NAMED)
    analysis = CLOUD_ANALYSIS
    result = compose_summary(analysis, notes, taxonomy)
    assert result.checks["passed"] is True
    assert "Introduction to Cloud 101" in result.text
    cert_part = next(part for part in result.segments if part["source"]["kind"] == "certs")
    assert cert_part["source"]["ids"] == ["certs-data"]


IMPORTED_CERT = """---
type: certs
id: certifications
label: Certifications
items: "Data Analytics NC III (TESDA), Introduction to Cloud 101 (AWS Education)"
always: true
---
"""


def test_an_uploaded_resumes_certificate_note_needs_no_tags(tmp_path, taxonomy):
    # An imported bank tags nothing, so before this its certificate note could
    # never reach the summary: every user who uploads a resume lost the sentence.
    notes = cert_bank(tmp_path, IMPORTED_CERT, "certs/imported.md")
    analysis = CLOUD_ANALYSIS
    result = compose_summary(analysis, notes, taxonomy)
    assert result.source == "composed", result.checks["reasons"]
    assert (
        "Certified in Data Analytics NC III (TESDA) and Introduction to Cloud 101 (AWS Education)."
        in result.text
    )


def test_a_tagged_certificate_note_comes_before_an_always_one(tmp_path, taxonomy):
    notes = make_bank(
        tmp_path,
        {
            "facts/facts.md": FACT_PROJECTS,
            "certs/data.md": CERTS_NAMED,
            "certs/imported.md": IMPORTED_CERT,
        },
    )
    analysis = CLOUD_ANALYSIS
    result = compose_summary(analysis, notes, taxonomy)
    assert result.text.index("Data Analytics NC III") < result.text.index("Cloud 101")


def test_a_certificate_reaches_a_posting_that_words_its_tag_differently(tmp_path, taxonomy):
    # The posting says "Amazon Web Services"; the note is tagged `aws`. Skills
    # already resolve through the dictionary, and certificates should too.
    notes = make_bank(
        tmp_path, {"facts/facts.md": FACT_PROJECTS, "certs/data.md": CERTS_NAMED}
    )
    analysis = {**ANALYSIS, "tags": ["amazon web services"], "skills": []}
    result = compose_summary(analysis, notes, taxonomy)
    assert "Data Analytics NC III (TESDA)" in result.text


def test_a_long_certificate_list_keeps_one_instead_of_losing_all(tmp_path, taxonomy):
    long_names = "; ".join(
        f"Advanced Professional Certificate in Cloud Systems Engineering number {index} (Some Polytechnic Institute)"
        for index in (1, 2, 3)
    )
    cert = f"""---
type: certs
id: certs-long
label: Cloud
tags: [cloud]
items: "{long_names}"
---
"""
    notes = cert_bank(tmp_path, cert, "certs/long.md")
    analysis = CLOUD_ANALYSIS
    result = compose_summary(analysis, notes, taxonomy)
    assert result.source == "composed", result.checks["reasons"]
    assert len(result.text) <= 420
    assert "Certified in Advanced Professional Certificate" in result.text
    # At least one name was left out to fit, and the result says which.
    assert result.checks["dropped"]
    assert all("Advanced Professional" in name for name in result.checks["dropped"])


def test_skills_are_trimmed_one_at_a_time_to_fit(tmp_path, taxonomy):
    notes = make_bank(tmp_path, {"skills/four.md": SKILLS_FOUR})
    templates = load_templates()
    templates["limits"]["max_chars"] = 120
    result = compose_summary(FOUR_ANALYSIS, notes, taxonomy, templates=templates)
    assert result.source == "composed", result.checks["reasons"]
    assert len(result.text) <= 120
    assert "Hands-on with" in result.text  # a shortened sentence, not a deleted one
    # The lowest-ranked skill goes first, and only as many as have to.
    assert result.checks["dropped"][0] == "TypeScript"
    assert "TypeScript" not in result.text


def test_used_names_the_certificates_not_groups(tmp_path, taxonomy):
    notes = make_bank(
        tmp_path, {"facts/facts.md": FACT_PROJECTS, "certs/data.md": CERTS_NAMED}
    )
    analysis = CLOUD_ANALYSIS
    result = compose_summary(analysis, notes, taxonomy)
    assert result.checks["used"]["certificates"] == [
        "Data Analytics NC III (TESDA)",
        "Introduction to Cloud 101 (AWS Education)",
    ]


def test_a_credential_initialism_is_not_named_as_an_issuer(tmp_path, taxonomy):
    # "Certified Public Accountant (CPA)" is one credential; CPA is not the
    # organization that issued it, and printing it as one reads as an error.
    cert = """---
type: certs
id: certs-cpa
label: Accounting
tags: [accounting]
items: "Certified Public Accountant (CPA)"
---
"""
    notes = cert_bank(tmp_path, cert, "certs/cpa.md")
    analysis = {**ANALYSIS, "tags": ["accounting"], "skills": []}
    result = compose_summary(analysis, notes, taxonomy)
    assert "Certified Public Accountant." in result.text
    assert "(CPA)" not in result.text


def test_a_context_bracket_is_not_named_as_an_issuer(tmp_path, taxonomy):
    cert = """---
type: certs
id: certs-remote
label: Cloud
tags: [cloud]
items: "AWS Certified Cloud Practitioner (Remote)"
---
"""
    notes = cert_bank(tmp_path, cert, "certs/remote.md")
    analysis = CLOUD_ANALYSIS
    result = compose_summary(analysis, notes, taxonomy)
    assert "AWS Certified Cloud Practitioner." in result.text
    assert "Remote" not in result.text


def test_a_saved_summary_is_checked_against_the_bank(tmp_path, taxonomy):
    # The saved paragraph used to be returned with passed=True and no checks at
    # all, so a claim the bank cannot back shipped as "verified".
    overstated = """---
type: summary
id: base
tags: []
text: "Expert in Kubernetes with 12 years of production experience."
---
"""
    notes = make_bank(tmp_path, {"summary/base.md": overstated, "skills/core.md": SKILLS_NOTE})
    result = compose_summary(ANALYSIS, notes, taxonomy)
    assert result.source == "base-summary:base"
    # The number is the objective failure; the unsupported skill is reported as
    # a note, because the paragraph is the person's own sentence.
    assert result.checks["passed"] is False
    reasons = " ".join(result.checks["reasons"])
    assert "12" in reasons
    assert "Kubernetes" in " ".join(result.checks["notes"])
    assert result.checks["checked"] == ["numbers"]


def test_a_saved_summary_that_agrees_with_the_bank_passes(tmp_path, taxonomy):
    notes = make_bank(
        tmp_path, {"summary/imported-summary.md": IMPORTED_SUMMARY, "skills/core.md": QUALITY_SKILLS}
    )
    result = compose_summary(EASTWEST_ANALYSIS, notes, taxonomy)
    assert result.source == "base-summary:imported-summary"
    assert result.checks["passed"] is True, result.checks["reasons"]
    assert result.checks["mode"] == "summary-note"
    # A skill word the notes never use is mentioned, not treated as a failure.
    assert all("never use the word" in note for note in result.checks.get("notes", []))


POSTING_FOR_CONTENT = {
    "role_type": {"label": "default"},
    "tags": ["content marketing"],
    "skills": [],
}

CONTENT_BULLET = """---
type: experience
id: content
title: Content Writer
tags: []
weight: 2
---

- Wrote 40+ weekly content marketing briefs for three regional brands and tracked their performance.
"""


def test_a_posting_the_dictionary_cannot_name_still_gets_a_proof_sentence(tmp_path, taxonomy):
    # A marketing resume has no dictionary skills to match, so the old gate left
    # every one of these users with the saved summary and no composed paragraph.
    notes = make_bank(tmp_path, {"experience/content.md": CONTENT_BULLET})
    result = compose_summary(POSTING_FOR_CONTENT, notes, taxonomy)
    assert result.source == "composed", result.checks["reasons"]
    assert "40+ weekly content marketing briefs" in result.text


def test_one_shared_word_is_not_enough_outside_the_dictionary(tmp_path, taxonomy):
    notes = make_bank(tmp_path, {"experience/content.md": CONTENT_BULLET})
    analysis = {**POSTING_FOR_CONTENT, "tags": ["packaging design"]}
    result = compose_summary(analysis, notes, taxonomy)
    assert "40+ weekly content marketing briefs" not in result.text


def test_a_bullet_about_something_else_never_proves_fit(tmp_path, taxonomy):
    notes = make_bank(
        tmp_path,
        {
            "skills/core.md": SKILLS_NOTE,
            "experience/admissions.md": ADMIN_EXPERIENCE,
        },
    )
    result = compose_summary(ANALYSIS, notes, taxonomy)
    assert "100+ student applications" not in result.text
    assert result.checks["used"]["evidence"] == []
