"""Load the vault bank: one Markdown note per item, YAML frontmatter plus '-' bullets.

The bank is the only source of truth for the resume (roadmap rule 4), so this
module does no interpretation beyond splitting frontmatter from body and
collecting bullet lines. Missing or odd fields are left to the caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

BULLET_RE = re.compile(r"^\s*-\s+(.*\S)\s*$")
# Frontmatter fields that describe the item in prose rather than in bullets.
TEXT_FIELDS = ("title", "label", "tech", "org", "degree", "school", "items", "text")


@dataclass(frozen=True)
class Note:
    type: str
    id: str
    data: Mapping[str, Any]
    bullets: tuple[str, ...]
    path: Path

    @property
    def title(self) -> str:
        return str(self.data.get("title") or self.data.get("label") or self.id)

    def text(self) -> str:
        """Everything about the item that a matcher should see."""
        parts = [str(self.data[field]) for field in TEXT_FIELDS if self.data.get(field)]
        parts.extend(self.bullets)
        return " \n".join(parts)


def _split_frontmatter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---"):
        return {}, raw
    pieces = raw.split("---", 2)
    if len(pieces) < 3:
        return {}, raw
    return (yaml.safe_load(pieces[1]) or {}), pieces[2]


def load_note(path: Path) -> Note:
    data, body = _split_frontmatter(path.read_text(encoding="utf-8"))
    bullets = tuple(
        match.group(1).strip()
        for line in body.splitlines()
        if (match := BULLET_RE.match(line))
    )
    return Note(
        type=str(data.get("type", "")),
        id=str(data.get("id", path.stem)),
        data=data,
        bullets=bullets,
        path=path,
    )


def load_bank(bank_dir: Path | str) -> list[Note]:
    """All notes under <bank>/<type>/<id>.md, sorted for deterministic ranking."""
    root = Path(bank_dir)
    if not root.is_dir():
        return []
    return [load_note(path) for path in sorted(root.rglob("*.md")) if path.is_file()]
