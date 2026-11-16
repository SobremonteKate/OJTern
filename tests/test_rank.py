"""Ranking tests: feature shapes, explanations, determinism and weights.

A hash-based fake embedder keeps the tests free of the 67 MB model, so they run
on a fresh clone before `python -m tailor models --download`.
"""

import hashlib

import numpy as np
import pytest

from tailor.bank import load_bank
from tailor.clean import clean
from tailor.embed import l2_normalize
from tailor.extract import analyze
from tailor.rank import load_rank_config, rank_items
from tailor.taxonomy import Taxonomy

CLOUD_NOTE = """---
type: project
id: cloud-one
title: Offline sync app
tech: TypeScript, Cloudflare Workers
tags: [cloudflare, typescript]
weight: 4
order: 1
---
- Built an offline-first sync app on Cloudflare Workers.
- Wrote the conflict-free sync protocol.
"""

PHP_NOTE = """---
type: project
id: php-one
title: Hotel system
tech: PHP, MySQL
tags: [php, mysql]
weight: 5
order: 2
---
- Built a guest booking portal in PHP.
- Added CSRF protection and role-based access.
"""

POSTING = """Requirements
- Experience with Cloudflare Workers and TypeScript.
- Familiarity with PHP is a plus.
"""


class HashEmbedder:
    """Deterministic pseudo-embeddings: same text, same vector, no model."""

    def encode(self, texts):
        rows = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            vector = np.random.default_rng(int.from_bytes(digest[:8], "big")).random(64).astype(np.float32)
            rows.append(vector)
        return l2_normalize(np.vstack(rows))


@pytest.fixture()
def ranking(tmp_path):
    projects = tmp_path / "bank" / "projects"
    projects.mkdir(parents=True)
    (projects / "cloud-one.md").write_text(CLOUD_NOTE, encoding="utf-8")
    (projects / "php-one.md").write_text(PHP_NOTE, encoding="utf-8")

    taxonomy = Taxonomy.load()
    posting = clean(POSTING)
    analysis = analyze(POSTING, taxonomy)
    return rank_items(load_bank(tmp_path / "bank"), posting, analysis, taxonomy, HashEmbedder())


def _by_id(ranking):
    return {entry["id"]: entry for entry in ranking}


def test_every_note_is_ranked(ranking):
    assert set(_by_id(ranking)) == {"cloud-one", "php-one"}
    scores = [entry["score"] for entry in ranking]
    assert scores == sorted(scores, reverse=True)


def test_features_are_normalized(ranking):
    for entry in ranking:
        for name, value in entry["features"].items():
            assert 0.0 <= value <= 1.0, f"{entry['id']} {name}={value}"


def test_skill_feature_favours_the_item_that_matches(ranking):
    entries = _by_id(ranking)
    assert entries["cloud-one"]["features"]["skill"] > entries["php-one"]["features"]["skill"]
    assert set(entries["cloud-one"]["matched_skills"]) >= {"cloudflare", "typescript"}


def test_prior_comes_from_the_note_weight(ranking):
    entries = _by_id(ranking)
    assert entries["cloud-one"]["features"]["prior"] == pytest.approx(0.8)  # 4 / 5
    assert entries["php-one"]["features"]["prior"] == pytest.approx(1.0)  # 5 / 5


def test_score_is_the_weighted_sum_of_features(ranking):
    weights = load_rank_config()["weights"]
    for entry in ranking:
        expected = sum(weights[name] * entry["features"][name] for name in weights)
        assert entry["score"] == pytest.approx(expected, abs=1e-3)


def test_explanations_quote_a_real_posting_sentence(ranking):
    sentences = set(clean(POSTING).sentences and [s.text for s in clean(POSTING).sentences])
    for entry in ranking:
        assert entry["top_sentence"] in sentences


def test_bullet_choices_are_a_permutation_of_the_item_bullets(ranking):
    entries = _by_id(ranking)
    assert sorted(entries["cloud-one"]["bullet_order"]) == [0, 1]
    assert sorted(entries["php-one"]["bullet_order"]) == [0, 1]


def test_ranking_is_deterministic(tmp_path):
    def build():
        projects = tmp_path / "bank" / "projects"
        projects.mkdir(parents=True, exist_ok=True)
        (projects / "cloud-one.md").write_text(CLOUD_NOTE, encoding="utf-8")
        (projects / "php-one.md").write_text(PHP_NOTE, encoding="utf-8")
        taxonomy = Taxonomy.load()
        return rank_items(
            load_bank(tmp_path / "bank"), clean(POSTING), analyze(POSTING, taxonomy), taxonomy, HashEmbedder()
        )

    assert build() == build()


VARIANT_NOTE = """---
type: project
id: variant-one
title: Offline tracker
tags: [cloudflare]
weight: 3
variants:
  - index: 0
    emphasis: [cloudflare]
    text: "Built an offline-first tracker that syncs to a Cloudflare Worker."
  - index: 1
    emphasis: [unrelated]
    text: "Should not be chosen."
---
- Built a tracker.
- Shipped it.
"""


class FlatEmbedder:
    """Same vector for every text: cosine cannot decide, so only emphasis can."""

    def encode(self, texts):
        return l2_normalize(np.ones((len(texts), 4), dtype=np.float32))


def test_variant_with_emphasis_wins_and_unmatched_variant_is_ignored(tmp_path):
    projects = tmp_path / "bank" / "projects"
    projects.mkdir(parents=True)
    (projects / "variant-one.md").write_text(VARIANT_NOTE, encoding="utf-8")

    taxonomy = Taxonomy.load()
    posting_text = "Requirements\n- Experience with Cloudflare Workers.\n"
    entries = rank_items(
        load_bank(tmp_path / "bank"), clean(posting_text), analyze(posting_text, taxonomy), taxonomy, FlatEmbedder()
    )
    variants = entries[0]["bullet_variants"]
    assert variants.get("0") == "Built an offline-first tracker that syncs to a Cloudflare Worker."
    assert "1" not in variants, "a variant with no emphasis overlap must lose to its base bullet"


def test_items_without_variants_report_none(ranking):
    assert _by_id(ranking)["cloud-one"]["bullet_variants"] == {}


def test_bank_tags_resolve_through_aliases():
    taxonomy = Taxonomy.load()
    # The bank writes "security"; the dictionary calls it cybersecurity.
    assert "cybersecurity" in taxonomy.resolve_tag("security")
    assert taxonomy.resolve_tag("frontend") == {"frontend"}
    assert taxonomy.resolve_tag("not-a-skill") == set()


def test_configured_weights_sum_to_one():
    assert sum(load_rank_config()["weights"].values()) == pytest.approx(1.0)
