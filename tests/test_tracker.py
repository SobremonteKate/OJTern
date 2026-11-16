"""Tracker tests: temporary databases only, so no real application data is touched."""

import csv
from datetime import date

import pytest

from tailor.tracker import (
    COLUMNS,
    add_application,
    connect,
    due_followups,
    export_csv,
    get_application,
    list_applications,
    set_status,
)


@pytest.fixture()
def db(tmp_path):
    connection = connect(tmp_path / "tracker.db")
    yield connection
    connection.close()


def test_schema_matches_the_vault_spec(db):
    columns = [row["name"] for row in db.execute("PRAGMA table_info(applications)")]
    assert tuple(columns) == COLUMNS


def test_add_and_list(db):
    app_id = add_application(db, company="Acme", role="Cloud Intern", match_score=67)
    assert app_id == 1
    rows = list_applications(db)
    assert len(rows) == 1
    assert rows[0]["status"] == "saved"
    assert rows[0]["match_score"] == 67
    assert rows[0]["applied_at"] is None


def test_status_moves_stamp_dates(db):
    app_id = add_application(db, company="Acme", role="Intern")
    row = set_status(db, app_id, "applied", today=date(2026, 1, 1))
    assert row["status"] == "applied"
    assert row["applied_at"] == "2026-01-01"
    assert row["follow_up_at"] == "2026-01-08"


def test_closed_statuses_clear_the_follow_up(db):
    app_id = add_application(db, company="Acme", role="Intern")
    set_status(db, app_id, "applied", today=date(2026, 1, 1))
    row = set_status(db, app_id, "offer", today=date(2026, 1, 3))
    assert row["follow_up_at"] is None


def test_unknown_status_is_rejected(db):
    app_id = add_application(db, company="Acme", role="Intern")
    with pytest.raises(ValueError):
        set_status(db, app_id, "ghosted")
    with pytest.raises(ValueError):
        list_applications(db, "ghosted")


def test_missing_application_returns_none(db):
    assert get_application(db, 999) is None
    assert set_status(db, 999, "applied") is None


def test_due_followups_respect_dates_and_closed_statuses(db):
    first = add_application(db, company="Acme", role="One")
    second = add_application(db, company="Beta", role="Two")
    third = add_application(db, company="Gamma", role="Three")
    set_status(db, first, "applied", today=date(2026, 1, 1))    # due 2026-01-08
    set_status(db, second, "applied", today=date(2026, 1, 20))  # due 2026-01-27
    set_status(db, third, "applied", today=date(2026, 1, 1))
    set_status(db, third, "rejected", today=date(2026, 1, 5))

    due = due_followups(db, date(2026, 1, 10))
    assert [row["company"] for row in due] == ["Acme"]


def test_export_csv_round_trip(db, tmp_path):
    add_application(db, company="Acme", role="Intern", notes="referred")
    target = export_csv(db, tmp_path / "apps.csv")
    with target.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert tuple(rows[0]) == COLUMNS
    assert rows[1][1:3] == ["Acme", "Intern"]
    assert rows[1][COLUMNS.index("notes")] == "referred"
