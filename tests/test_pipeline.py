"""Pipeline-level rules: rephrase hints and page-limit warnings (no model needed)."""

from pathlib import Path

from tailor.bank import Note
from tailor.pipeline import layout_warnings, rephrase_candidates


def note(note_id: str, bullets: list[str]) -> Note:
    return Note(
        type="projects",
        id=note_id,
        data={},
        bullets=tuple(bullets),
        path=Path(f"vault/bank/projects/{note_id}.md"),
    )


def test_rephrase_flags_weak_or_keywordless_bullets():
    analysis = {
        "skills": [
            {"id": "aws", "name": "AWS", "importance": "must"},
            {"id": "git", "name": "Git", "importance": "must"},
        ],
        "bullet_choices": {"p1": [0, 1, 2]},
        "ranking": [
            {
                "id": "p1",
                "title": "Project One",
                "type": "project",
                "score": 0.5,
                "matched_skills": ["aws"],
                "bullet_similarity": [0.8, 0.2, 0.5],
            }
        ],
    }
    notes = [note("p1", ["Shipped an AWS migration.", "Wrote documentation.", "Built a workshop."])]

    candidates = rephrase_candidates(analysis, notes)
    flagged = {candidate["index"] for candidate in candidates}

    assert 0 not in flagged  # best match, names AWS
    assert 1 in flagged  # weakest match and never names AWS
    assert candidates[0]["index"] == 1
    assert "AWS" in candidates[0]["missing_terms"]
    assert candidates[0]["reason"]


def test_rephrase_needs_at_least_two_bullets_and_a_ranking():
    analysis = {
        "skills": [],
        "bullet_choices": {"p1": [0]},
        "ranking": [
            {
                "id": "p1",
                "title": "P",
                "type": "project",
                "score": 1,
                "matched_skills": [],
                "bullet_similarity": [0.4],
            }
        ],
    }
    assert rephrase_candidates(analysis, [note("p1", ["Only one bullet."])]) == []


def test_layout_warnings_explain_the_risk():
    unverified = layout_warnings({"pages": None})
    assert unverified and "unverified" in unverified[0]

    full_page = layout_warnings({"pages": 1, "maxPages": 1})
    assert full_page and "--leave-slack" in full_page[0]

    assert layout_warnings({"pages": 1, "maxPages": 1, "slackTrimmed": ["dropped a bullet"]}) == []
    assert "over the 1-page limit" in layout_warnings({"pages": 2, "maxPages": 1})[0]
