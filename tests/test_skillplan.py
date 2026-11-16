"""Skills group order: posting-relevant items lead, nothing is added."""

from tailor.bank import Note
from tailor.skillplan import MAX_ITEMS, plan_skill_groups
from tailor.taxonomy import Taxonomy


def note(note_id="back-end", label="Back end", items="Node.js, PHP, MySQL, SQLite, REST APIs"):
    return Note(
        type="skills",
        id=note_id,
        data={"type": "skills", "id": note_id, "label": label, "items": items},
        bullets=(),
        path=None,
    )


def analysis(*skills, missing=()):
    return {
        "skills": [
            {"id": skill_id, "name": name, "importance": importance, "evidence": f"{name}."}
            for skill_id, name, importance in skills
        ],
        "missing_skills": list(missing),
    }


def test_must_haves_lead_and_items_are_kept_verbatim():
    plan = plan_skill_groups(
        analysis(("rest-api", "REST APIs", "must"), ("php", "PHP", "nice")),
        [note()],
        Taxonomy.load(),
    )
    entry = plan["back-end"]
    assert entry["items"] == ["REST APIs", "PHP", "Node.js", "MySQL", "SQLite"]
    assert entry["matched"] == ["REST APIs", "PHP"]
    assert entry["dropped"] == []
    # Only bank substrings moved; nothing new appeared.
    assert set(entry["items"]) <= set(entry["before"])


def test_tail_is_trimmed_to_the_cap():
    plan = plan_skill_groups(
        analysis(("python", "Python", "must")),
        [note(items="React, Vue, Docker, Python, SQL, Git, Bash, PHP")],
        Taxonomy.load(),
        max_items=4,
    )
    entry = plan["back-end"]
    assert entry["items"] == ["Python", "React", "Vue", "Docker"]
    assert entry["dropped"] == ["SQL", "Git", "Bash", "PHP"]
    assert set(entry["items"]) <= set(entry["before"])


def test_matched_items_are_never_dropped_even_over_the_cap():
    plan = plan_skill_groups(
        analysis(("python", "Python", "must"), ("docker", "Docker", "must"), ("github", "GitHub", "must")),
        [note(items="React, Python, Docker, GitHub")],
        Taxonomy.load(),
        max_items=2,
    )
    assert plan["back-end"]["items"] == ["Python", "Docker", "GitHub"]
    assert plan["back-end"]["dropped"] == ["React"]


def test_a_posting_skill_absent_from_the_group_is_not_added():
    plan = plan_skill_groups(
        analysis(("kubernetes", "Kubernetes", "must")),
        [note()],
        Taxonomy.load(),
    )
    entry = plan["back-end"]
    assert "Kubernetes" not in entry["items"]
    assert entry["items"] == entry["before"]
    assert entry["matched"] == []


def test_importance_wins_over_bank_order():
    plan = plan_skill_groups(
        analysis(("php", "PHP", "nice"), ("rest-api", "REST APIs", "must")),
        [note()],
        Taxonomy.load(),
    )
    assert plan["back-end"]["items"][:2] == ["REST APIs", "PHP"]


def test_non_skills_notes_are_ignored():
    project = Note(type="projects", id="p", data={"type": "projects", "id": "p"}, bullets=(), path=None)
    plan = plan_skill_groups(analysis(("react", "React", "must")), [project], Taxonomy.load())
    assert plan == {}


def test_default_cap_is_documented():
    assert MAX_ITEMS == 7
