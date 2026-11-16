"""Embedder tests: cache keys, normalization and the on-disk cache.

These deliberately never load fastembed: FakeEmbedder overrides the batched
encode call, so the tests prove the cache plumbing without a 67 MB model.
"""

import numpy as np

from tailor.embed import Embedder, cache_key, l2_normalize


class FakeEmbedder(Embedder):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.batches = 0

    def _embed_uncached(self, texts):
        self.batches += 1
        vectors = np.array(
            [[float(len(text) % 7 + 1), float(index + 1)] for index, text in enumerate(texts)],
            dtype=np.float32,
        )
        return l2_normalize(vectors)


def test_cache_key_is_stable_and_model_specific():
    assert cache_key("model/a", "hello") == cache_key("model/a", "hello")
    assert cache_key("model/a", "hello") != cache_key("model/b", "hello")
    assert cache_key("model/a", "hello") != cache_key("model/a", "hello ")


def test_l2_normalize_makes_unit_rows():
    matrix = l2_normalize(np.array([[3.0, 4.0], [0.0, 0.0]], dtype=np.float32))
    assert np.allclose(np.linalg.norm(matrix[0]), 1.0)
    assert np.allclose(matrix[1], 0.0)  # a zero vector stays zero, no NaN


def test_disk_cache_avoids_recomputing(tmp_path):
    kwargs = dict(model_name="fake/model", model_dir=tmp_path / "m", cache_dir=tmp_path / "c")
    first = FakeEmbedder(**kwargs)
    vectors = first.encode(["alpha", "beta"])
    assert first.batches == 1

    second = FakeEmbedder(**kwargs)
    again = second.encode(["alpha", "beta"])
    assert second.batches == 0, "second run should read the disk cache"
    assert np.allclose(vectors, again)


def test_cache_is_keyed_per_model(tmp_path):
    kwargs = dict(model_dir=tmp_path / "m", cache_dir=tmp_path / "c")
    FakeEmbedder(model_name="fake/a", **kwargs).encode(["alpha"])
    other = FakeEmbedder(model_name="fake/b", **kwargs)
    other.encode(["alpha"])
    assert other.batches == 1, "vectors from another model must not be reused"
