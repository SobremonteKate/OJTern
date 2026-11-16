"""Attestation tests: a confirmed skill becomes ordinary bank evidence."""

from datetime import date

import pytest

from tailor.attest import (
    attest,
    load_entries,
    remove_skill,
    resolve,
    sorted_entries,
    suggest_skills,
    update_entry,
)
from tailor.bank import load_bank, load_note
from tailor.compose import bank_skill_ids
from tailor.gaps import find_gaps
from tailor.taxonomy import Taxonomy


@pytest.fixture(scope="module")
def taxonomy():
    return Taxonomy.load()


@pytest.fixture()
def bank(tmp_path):
    skills = tmp_path / "bank" / "skills"
    skills.mkdir(parents=True)
    (skills / "core.md").write_text(
        '---\ntype: skills\nid: core\nlabel: Core\ntags: [react]\nitems: "React"\n---\n',
        encoding="utf-8",
    )
    return tmp_path / "bank"


def test_attest_writes_a_normal_bank_note(tmp_path, taxonomy):
    path = tmp_path / "attested.md"
    result = attest(["docker", "bash"], taxonomy, path=path, today=date(2026, 11, 16))

    assert [item["id"] for item in result["added"]] == ["docker", "bash"]
    note = load_note(path)
    assert note.type == "skills" and note.id == "attested"
    assert note.data["tags"] == ["docker", "bash"]
    assert note.data["items"] == "Docker, Bash"
    assert note.data["source"] == "attested by Kate"
    assert any("2026-11-16" in bullet and "Docker" in bullet for bullet in note.bullets)
    assert "Skills Kate confirmed herself" in path.read_text(encoding="utf-8")


def test_attest_is_idempotent(tmp_path, taxonomy):
    path = tmp_path / "attested.md"
    attest(["docker"], taxonomy, path=path, today=date(2026, 11, 16))
    before = path.read_text(encoding="utf-8")

    again = attest(["docker"], taxonomy, path=path, today=date(2026, 11, 17))
    assert again["added"] == []
    assert again["already"][0]["id"] == "docker"
    assert path.read_text(encoding="utf-8") == before


def test_attest_accepts_names_and_rejects_junk(tmp_path, taxonomy):
    path = tmp_path / "attested.md"
    assert attest(["Docker"], taxonomy, path=path)["added"][0]["id"] == "docker"
    with pytest.raises(ValueError):
        attest(["quantum basket weaving"], taxonomy, path=path)


def test_own_words_suggest_a_choice_instead_of_guessing(taxonomy):
    assert resolve("Linux server administration", taxonomy) is None
    suggestions = suggest_skills("Linux server administration", taxonomy)
    assert suggestions and suggestions[0]["id"] == "linux-admin"
    assert suggestions[0]["score"] == 1.0
    assert suggestions[0]["reason"].startswith("matches")


def test_suggestions_are_ranked_and_bounded(taxonomy):
    suggestions = suggest_skills("react web development", taxonomy)
    assert 0 < len(suggestions) <= 3
    assert suggestions[0]["id"] == "react"
    scores = [item["score"] for item in suggestions]
    assert scores == sorted(scores, reverse=True)


def test_claim_wording_is_kept_with_the_skill(tmp_path, taxonomy):
    path = tmp_path / "attested.md"
    result = attest(
        ["linux-admin"],
        taxonomy,
        path=path,
        today=date(2026, 11, 16),
        claims={"linux-admin": "Linux server administration"},
    )
    assert result["added"][0]["claim"] == "Linux server administration"

    raw = path.read_text(encoding="utf-8")
    assert "Linux server administration" in raw
    assert load_entries(path)[0]["claim"] == "Linux server administration"


def test_adding_wording_to_an_existing_skill_rewrites_the_note(tmp_path, taxonomy):
    path = tmp_path / "attested.md"
    attest(["docker"], taxonomy, path=path, today=date(2026, 11, 16))
    result = attest(["docker"], taxonomy, path=path, claims={"docker": "container tooling"})
    assert result["added"] == []
    assert "container tooling" in path.read_text(encoding="utf-8")


def test_entries_review_newest_first(tmp_path, taxonomy):
    path = tmp_path / "attested.md"
    attest(["docker"], taxonomy, path=path, today=date(2026, 1, 1))
    attest(["bash"], taxonomy, path=path, today=date(2026, 2, 1))
    assert [entry["id"] for entry in sorted_entries(path)] == ["bash", "docker"]


def test_remove_drops_one_and_keeps_the_rest(tmp_path, taxonomy):
    path = tmp_path / "attested.md"
    attest(["docker", "bash"], taxonomy, path=path, today=date(2026, 1, 1))

    result = remove_skill("docker", path=path)
    assert result["removed"]["id"] == "docker"
    assert result["remaining"] == 1
    assert [entry["id"] for entry in load_entries(path)] == ["bash"]

    with pytest.raises(ValueError):
        remove_skill("docker", path=path)


def test_removing_the_last_entry_deletes_the_note(tmp_path, taxonomy):
    path = tmp_path / "attested.md"
    attest(["docker"], taxonomy, path=path)
    result = remove_skill("docker", path=path)
    assert result["remaining"] == 0
    assert not path.exists()


def test_correct_the_wording_and_the_mapping(tmp_path, taxonomy):
    path = tmp_path / "attested.md"
    attest(["docker"], taxonomy, path=path, today=date(2026, 1, 1))

    updated = update_entry("docker", taxonomy, path=path, claim="container tooling")["entry"]
    assert updated["claim"] == "container tooling"

    retargeted = update_entry("docker", taxonomy, path=path, new_skill_id="kubernetes")["entry"]
    assert retargeted["id"] == "kubernetes"
    assert retargeted["name"] == "Kubernetes"
    assert retargeted["on"] == "2026-01-01"  # the date is when the claim was made

    cleared = update_entry("kubernetes", taxonomy, path=path, claim="")["entry"]
    assert cleared["claim"] == ""
    assert "claim:" not in path.read_text(encoding="utf-8")

    attest(["bash"], taxonomy, path=path)
    with pytest.raises(ValueError):
        update_entry("kubernetes", taxonomy, path=path, new_skill_id="bash")
    with pytest.raises(ValueError):
        update_entry("nope", taxonomy, path=path, claim="x")


def test_attested_skill_closes_a_gap(bank, taxonomy):
    analysis = {
        "skills": [
            {"id": "react", "name": "React", "importance": "must", "evidence": "React."},
            {"id": "docker", "name": "Docker", "importance": "must", "evidence": "Docker."},
        ]
    }
    before = find_gaps(analysis, load_bank(bank), taxonomy)
    assert before["coverage"] == 0.5
    assert [skill["id"] for skill in before["missing_skills"]] == ["docker"]

    attest(["docker"], taxonomy, path=bank / "skills" / "attested.md")
    notes = load_bank(bank)

    after = find_gaps(analysis, notes, taxonomy)
    assert after["coverage"] == 1.0
    assert after["missing_skills"] == []
    assert "docker" in bank_skill_ids(notes, taxonomy)
