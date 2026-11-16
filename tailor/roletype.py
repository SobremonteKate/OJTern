"""Classify the kind of role a posting describes (roadmap Phase 2).

Two independent scores per role type:
- lexicon: weighted dictionary skills found in the posting, plus phrasings that
  are not skills ("site reliability", "tier 1"),
- zero-shot: cosine similarity between the posting's sentence embeddings and a
  hand-written description of the role.

The blend is configurable, and a small margin between the top two types reports
"mixed" instead of pretending certainty on a small labelled set.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

import numpy as np
import yaml

from .clean import CleanedPosting
from .embed import Embedder

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROLES_PATH = ROOT / "data" / "role_types.yaml"
DEFAULT_CONFIG_PATH = ROOT / "data" / "config.yaml"

# A must-have skill says more about the role than a passing mention.
IMPORTANCE_MULTIPLIER = {"must": 1.0, "nice": 0.6, "mentioned": 0.3}
LEXICON_TERM_BONUS = 1.5

_LEFT = r"(?<![a-z0-9])"
_RIGHT = r"(?![a-z0-9])"


@dataclass(frozen=True)
class RoleType:
    id: str
    name: str
    description: str
    skill_weights: Mapping[str, float] = field(default_factory=dict)
    term_patterns: tuple[re.Pattern, ...] = ()


def _term_regex(term: str) -> re.Pattern:
    words = [re.escape(word) for word in term.split()]
    return re.compile(f"{_LEFT}{r'[\\s\\-]+'.join(words)}{_RIGHT}", re.IGNORECASE)


def _scale(values: Mapping[str, float]) -> dict[str, float]:
    """Scale to 0..1. Lexicon uses max-normalization; embeddings use min-max."""
    if not values:
        return {}
    high = max(values.values())
    low = min(values.values())
    if high - low < 1e-9:
        return {key: 0.5 for key in values}
    return {key: (value - low) / (high - low) for key, value in values.items()}


def _max_scale(values: Mapping[str, float]) -> dict[str, float]:
    high = max(values.values()) if values else 0.0
    if high <= 0:
        return {key: 0.0 for key in values}
    return {key: value / high for key, value in values.items()}


class RoleTyper:
    def __init__(
        self,
        roles: list[RoleType],
        embedder: Embedder | None = None,
        blend: tuple[float, float] = (0.6, 0.4),
        mixed_margin: float = 0.08,
        max_sentences: int = 40,
    ):
        self.roles = roles
        self.blend = blend
        self.mixed_margin = mixed_margin
        self.max_sentences = max_sentences
        self._embedder = embedder

    @classmethod
    def load(
        cls,
        roles_path: Path | str = DEFAULT_ROLES_PATH,
        config_path: Path | str = DEFAULT_CONFIG_PATH,
        embedder: Embedder | None = None,
    ) -> "RoleTyper":
        raw = yaml.safe_load(Path(roles_path).read_text(encoding="utf-8")) or {}
        roles = [
            RoleType(
                id=str(entry["id"]),
                name=str(entry.get("name", entry["id"])),
                description=str(entry.get("description", "")).strip(),
                skill_weights={str(k): float(v) for k, v in (entry.get("skills") or {}).items()},
                term_patterns=tuple(_term_regex(str(term)) for term in entry.get("terms") or []),
            )
            for entry in raw.get("role_types") or []
        ]
        if not roles:
            raise ValueError(f"{roles_path} has no role_types")

        config = yaml.safe_load(Path(config_path).read_text(encoding="utf-8")) or {}
        role_config = config.get("role_type") or {}
        blend_config = role_config.get("blend") or {}
        blend = (
            float(blend_config.get("lexicon", 0.6)),
            float(blend_config.get("embedding", 0.4)),
        )
        return cls(
            roles,
            embedder=embedder,
            blend=blend,
            mixed_margin=float(role_config.get("mixed_margin", 0.08)),
            max_sentences=int(role_config.get("max_sentences", 40)),
        )

    def classify(self, posting: CleanedPosting, skills: list[dict], method: str = "blend") -> dict:
        """Return {label, scores, margin, method}; label is "mixed" below the margin."""
        if method not in {"lexicon", "embedding", "blend"}:
            raise ValueError(f"unknown method: {method}")

        lexicon = {role.id: self._lexicon_score(role, posting.text, skills) for role in self.roles}
        scores = _max_scale(lexicon)

        if method in {"embedding", "blend"}:
            similarity = self._embedding_scores(posting)
            embedding = _scale(similarity)
            if method == "embedding":
                scores = embedding
            else:
                lexicon_weight, embedding_weight = self.blend
                scores = {
                    role.id: lexicon_weight * scores[role.id] + embedding_weight * embedding[role.id]
                    for role in self.roles
                }

        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        margin = ranked[0][1] - ranked[1][1] if len(ranked) > 1 else 1.0
        label = ranked[0][0] if margin >= self.mixed_margin else "mixed"
        return {
            "label": label,
            "method": method,
            "margin": round(margin, 4),
            "scores": {role_id: round(value, 4) for role_id, value in ranked},
        }

    # ---------- internals ----------

    def _lexicon_score(self, role: RoleType, text: str, skills: list[dict]) -> float:
        score = 0.0
        for skill in skills:
            weight = role.skill_weights.get(skill["id"])
            if weight:
                score += weight * IMPORTANCE_MULTIPLIER.get(skill["importance"], 0.3)
        lowered = text.lower()
        for pattern in role.term_patterns:
            if pattern.search(lowered):
                score += LEXICON_TERM_BONUS
        return score

    def _embedding_scores(self, posting: CleanedPosting) -> dict[str, float]:
        embedder = self._get_embedder()
        sentences = [sentence.text for sentence in posting.sentences][: self.max_sentences]
        if not sentences:
            sentences = [posting.text or ""]
        posting_vector = embedder.encode(sentences).mean(axis=0)
        norm = float(np.linalg.norm(posting_vector))
        posting_vector = posting_vector / max(norm, 1e-12)

        descriptions = embedder.encode([role.description for role in self.roles])
        return {
            role.id: float(np.dot(posting_vector, descriptions[index]))
            for index, role in enumerate(self.roles)
        }

    def embedder_ready(self) -> bool:
        """True when embedding-based scoring can run without downloading anything."""
        return self._get_embedder().ensure_ready()

    def _get_embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = Embedder()
        return self._embedder
