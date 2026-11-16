"""Load the skills dictionary and find skills in text.

Matching is word-boundary aware on normalized text, with aliases. A handful of
tokens are genuinely ambiguous in job postings (C, R, Go, .NET, CI/CD), so a
skill may supply an explicit regex plus deny phrases; nothing is guessed from
context beyond that.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_SKILLS_PATH = Path(__file__).resolve().parent.parent / "data" / "skills.yaml"

# Word characters around an alias. Digits and underscore count as word chars so
# "Java" does not fire inside "JavaScript" and "SQL" not inside "NoSQL".
_LEFT = r"(?<![A-Za-z0-9_])"
_RIGHT = r"(?![A-Za-z0-9_])"


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    category: str
    weight: float
    pattern: re.Pattern
    deny_patterns: tuple[re.Pattern, ...]


@dataclass(frozen=True)
class Hit:
    skill: Skill
    matched: str
    start: int
    end: int


def _alias_regex(alias: str) -> str:
    """Word-boundary regex for an alias; spaces/hyphens are interchangeable."""
    words = [re.escape(word) for word in alias.split()]
    body = r"[\s\-]+".join(words)
    return f"{_LEFT}{body}{_RIGHT}"


def _build_pattern(entry: dict) -> re.Pattern:
    flags = 0 if entry.get("case_sensitive") else re.IGNORECASE
    if entry.get("pattern"):
        return re.compile(entry["pattern"], flags)  # explicit pattern: trusted as written
    aliases = entry.get("aliases") or [entry["name"]]
    alternatives = "|".join(_alias_regex(str(alias)) for alias in aliases)
    return re.compile(f"(?:{alternatives})", flags)


class Taxonomy:
    """The dictionary, compiled once and reused for every sentence."""

    def __init__(self, skills: list[Skill]):
        self.skills = skills
        self._by_id = {skill.id: skill for skill in skills}

    @classmethod
    def load(cls, path: Path | str = DEFAULT_SKILLS_PATH) -> "Taxonomy":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        entries = data.get("skills") or []
        if not entries:
            raise ValueError(f"{path} has no skills")
        skills = [
            Skill(
                id=str(entry["id"]),
                name=str(entry.get("name", entry["id"])),
                category=str(entry.get("category", "other")),
                weight=float(entry.get("weight", 1.0)),
                pattern=_build_pattern(entry),
                deny_patterns=tuple(
                    re.compile(p, re.IGNORECASE) for p in entry.get("deny_phrases", [])
                ),
            )
            for entry in entries
        ]
        duplicates = len({skill.id for skill in skills}) != len(skills)
        if duplicates:
            raise ValueError("duplicate skill id in the dictionary")
        return cls(skills)

    def __len__(self) -> int:
        return len(self.skills)

    def get(self, skill_id: str) -> Skill | None:
        return self._by_id.get(skill_id)

    def ids(self) -> set[str]:
        return set(self._by_id)

    def resolve_tag(self, tag: str) -> set[str]:
        """Map a bank tag to skill ids: exact id first, then the alias matcher.

        The bank uses human tags ("security", "frontend", "analytics") that are
        not always ids, so ranking must resolve them the same way text is.
        """
        cleaned = str(tag or "").strip()
        if not cleaned:
            return set()
        if cleaned.lower() in self._by_id:
            return {cleaned.lower()}
        return {hit.skill.id for hit in self.find(cleaned)}

    def find(self, text: str) -> list[Hit]:
        """Every skill mentioned in a sentence, once per skill, in text order."""
        hits: list[Hit] = []
        for skill in self.skills:
            if any(deny.search(text) for deny in skill.deny_patterns):
                continue  # e.g. "go to market" is not the Go language
            match = skill.pattern.search(text)
            if match:
                hits.append(
                    Hit(skill=skill, matched=match.group(0), start=match.start(), end=match.end())
                )
        hits.sort(key=lambda hit: hit.start)
        return hits
