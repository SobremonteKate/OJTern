"""SQLite application tracker (roadmap Phase 5).

The schema mirrors vault/project/schema.md. Dates are ISO `YYYY-MM-DD` strings
so they sort and compare as text, which keeps the SQL simple.

Statuses: saved -> applied -> oa_interview -> offer | rejected. Moving off
"saved" stamps applied_at and a follow-up date (7 days later by default);
offer and rejected clear the follow-up.
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "tracker.db"

STATUSES = ("saved", "applied", "oa_interview", "offer", "rejected")
CLOSED_STATUSES = ("offer", "rejected")
FOLLOW_UP_DAYS = 7

COLUMNS = (
    "id", "company", "role", "url", "posting_text", "extracted_json", "status",
    "applied_at", "follow_up_at", "match_score", "resume_docx_path",
    "selection_json", "notes",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
  id INTEGER PRIMARY KEY,
  company TEXT NOT NULL,
  role TEXT NOT NULL,
  url TEXT,
  posting_text TEXT,
  extracted_json TEXT,        -- full analysis.json for this posting
  status TEXT DEFAULT 'saved', -- saved | applied | oa_interview | offer | rejected
  applied_at TEXT,
  follow_up_at TEXT,
  match_score INTEGER,        -- must-have coverage * 100
  resume_docx_path TEXT,      -- exact file that was sent
  selection_json TEXT,        -- copy of the build's selection.json
  notes TEXT
);
"""


def connect(path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(target)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    return connection


def _iso(value: date | None = None) -> str:
    return (value or date.today()).isoformat()


def add_application(
    connection: sqlite3.Connection,
    *,
    company: str,
    role: str,
    url: str | None = None,
    posting_text: str | None = None,
    extracted_json: str | None = None,
    match_score: int | None = None,
    resume_docx_path: str | None = None,
    selection_json: str | None = None,
    notes: str | None = None,
    status: str = "saved",
) -> int:
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}; expected one of {', '.join(STATUSES)}")
    cursor = connection.execute(
        """
        INSERT INTO applications
          (company, role, url, posting_text, extracted_json, status, match_score,
           resume_docx_path, selection_json, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (company, role, url, posting_text, extracted_json, status, match_score,
         resume_docx_path, selection_json, notes),
    )
    connection.commit()
    return int(cursor.lastrowid)


def get_application(connection: sqlite3.Connection, application_id: int) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM applications WHERE id = ?", (application_id,)).fetchone()


def set_status(
    connection: sqlite3.Connection,
    application_id: int,
    status: str,
    today: date | None = None,
) -> sqlite3.Row | None:
    """Update status, stamping applied_at/follow_up_at on the first real move."""
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}; expected one of {', '.join(STATUSES)}")
    row = get_application(connection, application_id)
    if row is None:
        return None

    applied_at = row["applied_at"]
    follow_up = row["follow_up_at"]
    if status != "saved" and not applied_at:
        applied_at = _iso(today)
        follow_up = (today or date.today()) + timedelta(days=FOLLOW_UP_DAYS)
        follow_up = follow_up.isoformat()
    if status in CLOSED_STATUSES:
        follow_up = None

    connection.execute(
        "UPDATE applications SET status = ?, applied_at = ?, follow_up_at = ? WHERE id = ?",
        (status, applied_at, follow_up, application_id),
    )
    connection.commit()
    return get_application(connection, application_id)


def list_applications(connection: sqlite3.Connection, status: str | None = None) -> list[sqlite3.Row]:
    if status:
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}; expected one of {', '.join(STATUSES)}")
        return list(
            connection.execute(
                "SELECT * FROM applications WHERE status = ? ORDER BY id", (status,)
            )
        )
    return list(connection.execute("SELECT * FROM applications ORDER BY id"))


def due_followups(connection: sqlite3.Connection, today: date | None = None) -> list[sqlite3.Row]:
    """Open applications whose follow-up date has arrived."""
    return list(
        connection.execute(
            """
            SELECT * FROM applications
            WHERE follow_up_at IS NOT NULL AND follow_up_at <= ?
              AND status NOT IN (?, ?)
            ORDER BY follow_up_at, id
            """,
            (_iso(today), *CLOSED_STATUSES),
        )
    )


def export_csv(connection: sqlite3.Connection, path: Path | str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for row in connection.execute("SELECT * FROM applications ORDER BY id"):
            writer.writerow([row[column] for column in COLUMNS])
    return target
