"""Role typing tests: lexicon scoring, blending, and the "mixed" fallback."""

from pathlib import Path

import numpy as np

from tailor.clean import clean
from tailor.embed import l2_normalize
from tailor.extract import analyze
from tailor.roletype import RoleType, RoleTyper
from tailor.taxonomy import Taxonomy

SAMPLES = Path(__file__).resolve().parent / "samples" / "postings"


class FakeEmbedder:
    """Maps exact texts to fixed vectors, so blending is deterministic."""

    def __init__(self, table):
        self.table = table

    def encode(self, texts):
        return l2_normalize(np.array([self.table[text] for text in texts], dtype=np.float32))


def test_every_role_skill_exists_in_the_dictionary():
    taxonomy = Taxonomy.load()
    for role in RoleTyper.load().roles:
        unknown = set(role.skill_weights) - taxonomy.ids()
        assert not unknown, f"{role.id} references unknown skills: {sorted(unknown)}"


def test_lexicon_only_picks_cloud_for_the_cloud_sample():
    raw = (SAMPLES / "01-cloud-devops.txt").read_text(encoding="utf-8")
    taxonomy = Taxonomy.load()
    result = RoleTyper.load().classify(clean(raw), analyze(raw, taxonomy)["skills"], method="lexicon")
    assert result["label"] == "cloud-devops"
    assert result["method"] == "lexicon"


def test_lexicon_only_picks_admin_for_the_admin_sample():
    raw = (SAMPLES / "06-admin-va.txt").read_text(encoding="utf-8")
    taxonomy = Taxonomy.load()
    result = RoleTyper.load().classify(clean(raw), analyze(raw, taxonomy)["skills"], method="lexicon")
    assert result["label"] == "admin-va"


def test_blend_uses_embeddings_when_the_lexicon_is_empty():
    roles = [
        RoleType(id="a", name="A", description="desc a"),
        RoleType(id="b", name="B", description="desc b"),
    ]
    embedder = FakeEmbedder({"Alpha sentences here.": [1, 0], "desc a": [1, 0], "desc b": [0, 1]})
    typer = RoleTyper(roles, embedder=embedder, blend=(0.6, 0.4), mixed_margin=0.05)
    result = typer.classify(clean("Alpha sentences here."), [], method="blend")
    assert result["label"] == "a"
    assert result["margin"] > 0


def test_close_call_is_reported_as_mixed():
    roles = [
        RoleType(id="a", name="A", description="desc a"),
        RoleType(id="b", name="B", description="desc b"),
    ]
    embedder = FakeEmbedder({"Both sentences here.": [1, 1], "desc a": [1, 0], "desc b": [0, 1]})
    typer = RoleTyper(roles, embedder=embedder, blend=(0.6, 0.4), mixed_margin=0.05)
    assert typer.classify(clean("Both sentences here."), [], method="blend")["label"] == "mixed"


def test_unknown_method_fails_loudly():
    typer = RoleTyper([RoleType(id="a", name="A", description="desc a")])
    try:
        typer.classify(clean("Anything."), [], method="vibes")
    except ValueError as exc:
        assert "vibes" in str(exc)
    else:
        raise AssertionError("expected ValueError")
