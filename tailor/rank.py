"""Hybrid ranking of bank items against one posting (roadmap Phase 3).

Score = 0.35 skill + 0.15 tfidf + 0.30 semantic + 0.20 prior, weights from
data/config.yaml. Each feature is normalized to 0-1 first:

- skill   importance-weighted overlap (must 1.0, nice 0.5, mentioned 0.25)
          between the posting's skills and the item's tags plus skills found in
          its own text, max-normalized across items so the best one scores 1.0
          (dividing by the posting's total weight buried the signal at ~0.04)
- tfidf   cosine between the posting's requirement text and the item text
- semantic mean of the item's top-3 bullets' best cosine against requirement
          sentences
- prior   the item's hand-set weight / 5

Every ranked item keeps its explanation -- matched skills and the posting
sentence it best answers -- so a selection can be reviewed, not trusted blindly.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import numpy as np
import yaml

from .bank import Note
from .clean import CleanedPosting
from .embed import Embedder
from .taxonomy import Taxonomy

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "data" / "config.yaml"

DEFAULT_WEIGHTS = {"skill": 0.35, "tfidf": 0.15, "semantic": 0.30, "prior": 0.20}
IMPORTANCE_WEIGHT = {"must": 1.0, "nice": 0.5, "mentioned": 0.25}
REQUIREMENT_SECTIONS = ("requirements", "preferred", "responsibilities")


def load_rank_config(path: Path | str = DEFAULT_CONFIG_PATH) -> dict:
    config = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    ranking = config.get("ranking") or {}
    weights = {**DEFAULT_WEIGHTS, **{k: float(v) for k, v in (ranking.get("weights") or {}).items()}}
    return {"weights": weights, "top_bullets": int(ranking.get("top_bullets", 3))}


def posting_hash(posting: CleanedPosting) -> str:
    """Stable id for the posting the selection was built from."""
    return hashlib.sha256(posting.text.encode("utf-8")).hexdigest()


def _requirement_sentences(posting: CleanedPosting) -> list[str]:
    """Sentences worth matching against, preferring the requirement sections."""
    preferred = [s.text for s in posting.sentences if s.section in REQUIREMENT_SECTIONS]
    return preferred or [s.text for s in posting.sentences]


def _item_skill_ids(note: Note, taxonomy: Taxonomy) -> set[str]:
    """Skills from the item's tags (resolved through aliases) and from its text."""
    from_tags: set[str] = set()
    for tag in note.data.get("tags") or []:
        from_tags |= taxonomy.resolve_tag(str(tag))
    return from_tags | {hit.skill.id for hit in taxonomy.find(note.text())}


def _tfidf_similarity(requirements_text: str, item_texts: Sequence[str]) -> np.ndarray:
    if not item_texts:
        return np.zeros(0, dtype=np.float32)
    from sklearn.feature_extraction.text import TfidfVectorizer

    try:
        matrix = TfidfVectorizer(stop_words="english", ngram_range=(1, 2)).fit_transform(
            [requirements_text, *item_texts]
        )
    except ValueError:  # empty vocabulary: nothing to compare
        return np.zeros(len(item_texts), dtype=np.float32)
    return np.asarray((matrix[0] @ matrix[1:].T).toarray()).ravel()


def rank_items(
    notes: Sequence[Note],
    posting: CleanedPosting,
    analysis: Mapping,
    taxonomy: Taxonomy,
    embedder: Embedder,
    weights: Mapping[str, float] | None = None,
    top_bullets: int = 3,
) -> list[dict]:
    """Rank every note, best first, each entry carrying its own explanation."""
    weights = dict(weights or DEFAULT_WEIGHTS)
    # The summary is composed and the facts notes are evidence, not selectable
    # items, so they never appear in the ranking or bullet_choices.
    notes = [note for note in notes if note.type not in {"summary", "facts"}]
    skills = list(analysis.get("skills") or [])
    skill_importance = {s["id"]: IMPORTANCE_WEIGHT.get(s["importance"], 0.25) for s in skills}

    sentences = _requirement_sentences(posting)
    requirements_text = " ".join(sentences) or posting.text

    # Tags a variant's emphasis can be compared against: posting skills plus
    # their names and categories, since bank emphasis uses words like "cloud".
    posting_tags = {str(tag).lower() for tag in analysis.get("tags") or []}
    for skill in skills:
        posting_tags.add(str(skill.get("category") or "").lower())
        posting_tags.add(str(skill.get("name") or "").lower())

    item_texts = [note.text() for note in notes]
    item_bullets = [list(note.bullets) or [note.text()] for note in notes]
    flat_bullets = [text for bullets in item_bullets for text in bullets]

    sentence_vectors = embedder.encode(sentences) if sentences else np.zeros((0, 0), dtype=np.float32)
    bullet_vectors = embedder.encode(flat_bullets) if flat_bullets else np.zeros((0, 0), dtype=np.float32)
    similarity = (
        bullet_vectors @ sentence_vectors.T
        if len(flat_bullets) and len(sentences)
        else None
    )

    tfidf_scores = _tfidf_similarity(requirements_text, item_texts)
    offsets = np.cumsum([0] + [len(bullets) for bullets in item_bullets])

    matched_per_item = [
        sorted(
            _item_skill_ids(note, taxonomy) & set(skill_importance),
            key=lambda skill_id: (-skill_importance[skill_id], skill_id),
        )
        for note in notes
    ]
    raw_skill = [
        sum(skill_importance[skill_id] for skill_id in matched_ids)
        for matched_ids in matched_per_item
    ]
    best_skill = max(raw_skill) if raw_skill else 0.0

    ranked: list[dict] = []
    for index, note in enumerate(notes):
        matched_ids = matched_per_item[index]
        skill_feature = (raw_skill[index] / best_skill) if best_skill > 0 else 0.0

        block = (
            similarity[offsets[index]: offsets[index + 1]]
            if similarity is not None
            else np.zeros((0, 0), dtype=np.float32)
        )
        per_bullet = block.max(axis=1) if block.size else np.zeros(0, dtype=np.float32)
        top = np.sort(per_bullet)[-top_bullets:] if per_bullet.size else np.zeros(0, dtype=np.float32)
        semantic_feature = float(np.clip(top.mean(), 0.0, 1.0)) if top.size else 0.0

        prior = float(np.clip(float(note.data.get("weight", 3)) / 5.0, 0.0, 1.0))
        tfidf_feature = float(np.clip(tfidf_scores[index], 0.0, 1.0)) if tfidf_scores.size else 0.0

        features = {
            "skill": round(skill_feature, 4),
            "tfidf": round(tfidf_feature, 4),
            "semantic": round(semantic_feature, 4),
            "prior": round(prior, 4),
        }
        total = round(sum(weights[name] * features[name] for name in weights), 4)

        # the user's variants: pick one only when it beats its base bullet.
        variants = note.data.get("variants") or []
        chosen_variants: dict[str, str] = {}
        if variants and block.size:
            variant_texts = [str(v.get("text") or "").strip() for v in variants]
            usable = [position for position, text in enumerate(variant_texts) if text]
            if usable:
                variant_vectors = embedder.encode([variant_texts[position] for position in usable])
                variant_similarity = variant_vectors @ sentence_vectors.T
                for slot, position in enumerate(usable):
                    variant = variants[position]
                    bullet_index = variant.get("index")
                    if not isinstance(bullet_index, int) or not (0 <= bullet_index < len(note.bullets)):
                        continue
                    emphasis = {str(tag).lower() for tag in (variant.get("emphasis") or [])}
                    emphasis_score = len(emphasis & posting_tags) / len(emphasis) if emphasis else 0.0
                    variant_score = 0.5 * emphasis_score + 0.5 * float(max(variant_similarity[slot].max(), 0.0))
                    base_score = 0.5 * float(per_bullet[bullet_index])
                    if variant_score > base_score:
                        chosen_variants[str(bullet_index)] = variant_texts[position]

        # Bullet order and the best-matching posting sentence come from the same matrix.
        if block.size:
            best_sentence = int(np.unravel_index(int(np.argmax(block)), block.shape)[1])
            bullet_order = [
                int(position)
                for position in np.argsort(-per_bullet, kind="stable")
            ]
            top_sentence = sentences[best_sentence]
        else:
            bullet_order = list(range(len(note.bullets)))
            top_sentence = sentences[0] if sentences else ""

        ranked.append(
            {
                "id": note.id,
                "type": note.type,
                "title": note.title,
                "score": total,
                "features": features,
                "matched_skills": matched_ids,
                "top_sentence": top_sentence,
                "bullet_order": bullet_order,
                "bullet_similarity": [round(float(value), 4) for value in per_bullet],
                "bullet_variants": chosen_variants,
            }
        )

    ranked.sort(key=lambda entry: (-entry["score"], entry["id"]))
    return ranked


def bullet_choices(ranking: Iterable[Mapping]) -> dict[str, list[int]]:
    """analysis.json contract: item id -> bullets in best-matching order."""
    return {entry["id"]: entry["bullet_order"] for entry in ranking if entry.get("bullet_order")}
