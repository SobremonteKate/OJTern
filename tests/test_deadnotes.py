"""Dead-note report: unused bank notes, read from the application history."""

import json

from tailor.deadnotes import dead_notes
from tailor.tracker import add_application, connect


def make_bank(tmp_path):
    projects = tmp_path / "bank" / "projects"
    projects.mkdir(parents=True)
    (projects / "used.md").write_text(
        "---\ntype: projects\nid: used\ntitle: Used project\n---\n- Did work.\n", encoding="utf-8"
    )
    (projects / "unused.md").write_text(
        "---\ntype: projects\nid: unused\ntitle: Unused project\n---\n- Did other work.\n",
        encoding="utf-8",
    )
    return tmp_path / "bank"


def test_no_applications_means_no_report(tmp_path):
    connection = connect(tmp_path / "tracker.db")
    report = dead_notes(make_bank(tmp_path), connection)
    assert report["applications"] == 0
    assert report["rows"] == []
    assert "at least one" in report["message"]


def test_reports_notes_never_selected(tmp_path):
    connection = connect(tmp_path / "tracker.db")
    add_application(
        connection,
        company="Acme",
        role="Intern",
        selection_json=json.dumps({"projects": [{"id": "used"}]}),
        extracted_json=json.dumps({"ranking": [{"id": "used"}, {"id": "unused"}]}),
    )

    report = dead_notes(make_bank(tmp_path), connection)
    assert report["applications"] == 1
    assert report["unused"] == 1
    assert report["rows"][0]["id"] == "unused"
    assert report["rows"][0]["top_ten"] == 1  # ranked, never chosen
