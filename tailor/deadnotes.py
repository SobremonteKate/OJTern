"""Bank notes no application has ever selected (maintenance report).

The bank grows by hand, so some notes quietly stop earning their keep. This
reads the application history -- the selection that was actually built and the
top ten of each stored ranking -- and reports notes that never made it. Nothing
is deleted here: pruning stays a human decision.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .bank import Note, load_bank


@dataclass(frozen=True)
class DeadNote:
    id: str
    type: str
    title: str
    top_ten: int


def _load(raw: str | None) -> dict:
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}


def usage(connection: sqlite3.Connection) -> dict:
    """How often each note was selected, and how often it reached a top ten."""
    selected: dict[str, int] = {}
    ranked: dict[str, int] = {}
    applications = 0
    for row in connection.execute("SELECT selection_json, extracted_json FROM applications ORDER BY id"):
        applications += 1
        for project in _load(row["selection_json"]).get("projects") or []:
            note_id = project.get("id")
            if note_id:
                selected[note_id] = selected.get(note_id, 0) + 1
        for entry in (_load(row["extracted_json"]).get("ranking") or [])[:10]:
            note_id = entry.get("id")
            if note_id:
                ranked[note_id] = ranked.get(note_id, 0) + 1
    return {"applications": applications, "selected": selected, "ranked": ranked}


def dead_notes(
    bank_dir: Path | str,
    connection: sqlite3.Connection,
    limit: int = 25,
) -> dict:
    report = usage(connection)
    notes: Iterable[Note] = [
        note for note in load_bank(bank_dir) if note.type not in {"summary", "facts"}
    ]
    notes = list(notes)
    if report["applications"] == 0:
        return {
            "applications": 0,
            "total_notes": len(notes),
            "unused": 0,
            "rows": [],
            "message": "no applications logged yet; the report needs at least one built resume",
        }

    rows = [
        DeadNote(
            id=note.id,
            type=note.type,
            title=note.title,
            top_ten=report["ranked"].get(note.id, 0),
        )
        for note in notes
        if not report["selected"].get(note.id)
    ]
    rows.sort(key=lambda row: (row.top_ten, row.id))
    return {
        "applications": report["applications"],
        "total_notes": len(notes),
        "unused": len(rows),
        "rows": [
            {"id": row.id, "type": row.type, "title": row.title, "top_ten": row.top_ten}
            for row in rows[:limit]
        ],
    }
