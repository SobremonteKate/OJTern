"""Record skills the user confirms having, so they stop being gaps (Phase 8 add-on).

The roadmap forbids inventing claims, and the bank is the only evidence source.
When a posting asks for something the bank cannot back, the honest fix is not to
sprinkle it into a document: it is to add it to the bank once, with a date and a
source, and let every later resume cite it. This module writes that note.

`vault/bank/skills/attested.md` is an ordinary skills note, so the renderer shows
its items in the Skills section, ranking tags it, the summary composer may cite
it, and gap coverage counts it — no special cases anywhere else.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import yaml
from rapidfuzz import fuzz

from .bank import load_note
from .taxonomy import Taxonomy

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ATTESTED_PATH = ROOT / "vault" / "bank" / "skills" / "attested.md"
LABEL = "Additional"
ORDER = 9  # after the curated groups


def load_entries(path: Path | str = DEFAULT_ATTESTED_PATH) -> list[dict]:
    """Attested skills, newest note format or the tags/items fallback."""
    target = Path(path)
    if not target.is_file():
        return []
    data = load_note(target).data

    entries: list[dict] = []
    for entry in data.get("entries") or []:
        if isinstance(entry, dict) and entry.get("id"):
            entries.append(
                {
                    "id": str(entry["id"]),
                    "name": str(entry.get("name") or entry["id"]),
                    "on": str(entry.get("on") or ""),
                    "claim": str(entry.get("claim") or ""),
                }
            )
    if entries:
        return entries

    names = [part.strip() for part in str(data.get("items") or "").split(",") if part.strip()]
    ids = [str(tag) for tag in (data.get("tags") or [])]
    return [
        {"id": skill_id, "name": names[position] if position < len(names) else skill_id, "on": ""}
        for position, skill_id in enumerate(ids)
    ]


def resolve(raw: str, taxonomy: Taxonomy) -> str | None:
    """Exact id or dictionary name, or a single-word tag; None means free text.

    Free text is deliberately not resolved here even when it contains a skill
    word: "Linux server administration" must go through suggest_skills() and an
    explicit choice, never a silent guess.
    """
    text = str(raw).strip().lower()
    if not text:
        return None
    skill = taxonomy.get(text)
    if skill:
        return skill.id
    for candidate in taxonomy.skills:
        if text in {candidate.name.lower(), candidate.id.lower()}:
            return candidate.id
    if " " not in text:
        resolved = taxonomy.resolve_tag(text)
        if len(resolved) == 1:
            return next(iter(resolved))
    return None


def suggest_skills(text: str, taxonomy: Taxonomy, limit: int = 3, threshold: float = 0.6) -> list[dict]:
    """Closest dictionary entries for a phrase in the user's own words.

    A real mention in the phrase wins outright (score 1.0); otherwise fuzzy
    matching against skill names and ids ranks the candidates. Nothing is
    written here — the caller shows these and waits for a choice.
    """
    cleaned = " ".join(str(text).split())
    if len(cleaned) < 2:
        return []

    proposals: dict[str, dict] = {}
    for hit in taxonomy.find(cleaned):
        proposals[hit.skill.id] = {
            "id": hit.skill.id,
            "name": hit.skill.name,
            "score": 1.0,
            "reason": f'matches "{hit.matched}"',
        }

    lowered = cleaned.lower()
    for skill in taxonomy.skills:
        best_ratio = max(
            fuzz.token_set_ratio(lowered, label) / 100.0
            for label in (skill.name.lower(), skill.id.replace("-", " ").lower())
        )
        current = proposals.get(skill.id)
        if current and current["score"] >= best_ratio:
            continue
        if best_ratio >= threshold:
            proposals[skill.id] = {
                "id": skill.id,
                "name": skill.name,
                "score": round(best_ratio, 2),
                "reason": f'closest to "{skill.name}"',
            }

    return sorted(proposals.values(), key=lambda item: (-item["score"], item["id"]))[:limit]


def _write(path: Path, entries: Sequence[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = ["Skills you confirmed yourself. Nothing here is inferred or scraped.", ""]
    for entry in entries:
        line = f"- {entry['on'] or 'undated'} — {entry['name']}"
        claim = str(entry.get("claim") or "").strip()
        if claim:
            line += f' (as "{claim}")'
        body.append(line)

    data = {
        "type": "skills",
        "id": "attested",
        "label": LABEL,
        "items": ", ".join(entry["name"] for entry in entries),
        "tags": [entry["id"] for entry in entries],
        "order": ORDER,
        "weight": 3,
        "source": "attested by you",
        "entries": [
            {key: entry[key] for key in ("id", "name", "on", "claim") if entry.get(key)}
            for entry in entries
        ],
    }
    frontmatter = yaml.safe_dump(data, sort_keys=False, allow_unicode=True).strip()
    path.write_text(f"---\n{frontmatter}\n---\n" + "\n".join(body) + "\n", encoding="utf-8")


def attest(
    skill_ids: Iterable[str],
    taxonomy: Taxonomy,
    path: Path | str = DEFAULT_ATTESTED_PATH,
    today: date | None = None,
    claims: Mapping[str, str] | None = None,
) -> dict:
    """Add skills to the attested note; idempotent, and never silent about what it did.

    `claims` maps a skill id to the phrase the user actually typed, which is stored
    beside the skill so the wording the user used is never lost.
    """
    target = Path(path)
    entries = load_entries(target)
    known = {entry["id"]: entry for entry in entries}
    added: list[dict] = []
    already: list[dict] = []
    changed = False
    stamp = (today or date.today()).isoformat()

    for raw in skill_ids:
        skill_id = resolve(str(raw), taxonomy)
        if skill_id is None:
            raise ValueError(f"{raw!r} is not in the skills dictionary (data/skills.yaml)")
        skill = taxonomy.get(skill_id)
        name = skill.name if skill else skill_id
        claim = str((claims or {}).get(skill_id, "")).strip()
        if skill_id in known:
            already.append({"id": skill_id, "name": name})
            if claim and not known[skill_id].get("claim"):
                known[skill_id]["claim"] = claim
                changed = True
            continue
        entry = {"id": skill_id, "name": name, "on": stamp, "claim": claim}
        entries.append(entry)
        known[skill_id] = entry
        added.append({"id": skill_id, "name": name, "claim": claim})

    if added or changed:
        _write(target, entries)

    return {
        "added": added,
        "already": already,
        "total": len(entries),
        "path": str(target),
    }


def sorted_entries(path: Path | str = DEFAULT_ATTESTED_PATH) -> list[dict]:
    """Newest claim first; within one day, the one added last comes first."""
    entries = load_entries(path)
    ordered = sorted(
        enumerate(entries),
        key=lambda pair: (pair[1].get("on") or "", pair[0]),
        reverse=True,
    )
    return [entry for _, entry in ordered]


def remove_skill(skill_id: str, path: Path | str = DEFAULT_ATTESTED_PATH) -> dict:
    """Drop one claim. Removing the last one deletes the note, so no empty group renders."""
    target = Path(path)
    entries = load_entries(target)
    matches = [entry for entry in entries if entry["id"] == skill_id]
    if not matches:
        raise ValueError(f"{skill_id!r} is not attested")

    remaining = [entry for entry in entries if entry["id"] != skill_id]
    if remaining:
        _write(target, remaining)
    elif target.is_file():
        target.unlink()
    return {"removed": matches[0], "remaining": len(remaining), "path": str(target)}


def update_entry(
    skill_id: str,
    taxonomy: Taxonomy,
    path: Path | str = DEFAULT_ATTESTED_PATH,
    *,
    new_skill_id: str | None = None,
    claim: str | None = None,
) -> dict:
    """Correct an entry: point it at the right skill, and/or fix the stored wording."""
    target = Path(path)
    entries = load_entries(target)
    entry = next((item for item in entries if item["id"] == skill_id), None)
    if entry is None:
        raise ValueError(f"{skill_id!r} is not attested")

    if new_skill_id:
        resolved = resolve(new_skill_id, taxonomy)
        if resolved is None:
            raise ValueError(f"{new_skill_id!r} is not in the skills dictionary (data/skills.yaml)")
        if resolved != skill_id and any(item["id"] == resolved for item in entries):
            raise ValueError(f"{resolved!r} is already attested")
        skill = taxonomy.get(resolved)
        entry["id"] = resolved
        entry["name"] = skill.name if skill else resolved

    if claim is not None:
        entry["claim"] = str(claim).strip()

    _write(target, entries)
    return {"entry": entry, "path": str(target)}
