"""Sentence embeddings through fastembed (ONNX Runtime, CPU only).

Design points from the roadmap:
- one lazily created model per process, batched,
- L2-normalized vectors so dot products are cosine similarity,
- an on-disk cache keyed by sha256(model name + text), so repeated analysis is
  near instant and survives restarts,
- never a silent download: the model is loaded with `local_files_only=True`
  unless `download=True`, which only `python -m tailor models --download` uses.

Model files live in `<project>/.models/fastembed` (git-ignored) rather than the
user profile, so the whole tool stays inside the project folder.
"""

from __future__ import annotations

import hashlib
import warnings
from pathlib import Path

import numpy as np

MODEL_NAME = "BAAI/bge-small-en-v1.5"
FALLBACK_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_DIR = ROOT / ".models" / "fastembed"
DEFAULT_CACHE_DIR = ROOT / ".cache" / "embeddings"


class ModelNotReady(RuntimeError):
    """The model files are absent and downloading was not allowed."""


def cache_key(model_name: str, text: str) -> str:
    """Stable key for one text under one model (the model name is part of the key)."""
    return hashlib.sha256(f"{model_name}\x00{text}".encode("utf-8")).hexdigest()


def l2_normalize(matrix: np.ndarray) -> np.ndarray:
    """Scale each row to unit length; zero rows stay zero instead of exploding."""
    matrix = np.asarray(matrix, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.clip(norms, 1e-12, None)


class Embedder:
    """Batched text embeddings with a disk cache; the model loads on first use."""

    def __init__(
        self,
        model_name: str | None = None,
        model_dir: Path | str | None = None,
        cache_dir: Path | str | None = None,
        batch_size: int = 32,
    ):
        self.model_dir = Path(model_dir or DEFAULT_MODEL_DIR)
        self.cache_dir = Path(cache_dir or DEFAULT_CACHE_DIR)
        self.batch_size = batch_size
        self._model_name = model_name
        self._model = None
        # One npz index per model: loading a single file beats opening one .npy
        # per sentence (21 ms for 11 files, versus a near-instant dict lookup).
        self._index: dict[str, np.ndarray] | None = None
        self._dirty = False

    @property
    def model_name(self) -> str:
        if self._model_name:
            return self._model_name
        marker = self.model_dir / "selected_model.txt"
        if marker.is_file():
            return marker.read_text(encoding="utf-8").strip() or MODEL_NAME
        return MODEL_NAME

    @property
    def _model_slug(self) -> str:
        return self.model_name.replace("/", "__").replace(":", "_")

    def ensure_ready(self) -> bool:
        """True when the model can be loaded without network access."""
        try:
            self._ensure_model(download=False)
            return True
        except ModelNotReady:
            return False

    def encode(self, texts) -> np.ndarray:
        """Embed texts in order; cached vectors are reused, the rest are batched."""
        items = list(texts)
        if not items:
            return np.zeros((0, 0), dtype=np.float32)

        vectors: list[np.ndarray | None] = [self._lookup(text) for text in items]
        missing = [index for index, vector in enumerate(vectors) if vector is None]
        if missing:
            unique = list(dict.fromkeys(items[index] for index in missing))
            fresh = self._embed_uncached(unique)
            by_text = dict(zip(unique, fresh))
            for text, vector in by_text.items():
                self._index[cache_key(self.model_name, text)] = vector  # type: ignore[index]
                self._dirty = True
            for index in missing:
                vectors[index] = by_text[items[index]]
            self._persist()

        return l2_normalize(np.vstack(vectors))  # type: ignore[arg-type]

    def download(self) -> int:
        """Fetch the model once (network allowed here and nowhere else); return its dimension."""
        try:
            self._model = self._ensure_model(download=True)
        except Exception as primary_error:  # noqa: BLE001 - any failure means "try the fallback"
            if self.model_name == FALLBACK_MODEL:
                raise
            warnings.warn(
                f"could not use {self.model_name} ({primary_error}); falling back to {FALLBACK_MODEL}",
                stacklevel=2,
            )
            self._model_name = FALLBACK_MODEL
            self._model = None
            self._model = self._ensure_model(download=True)

        self.model_dir.mkdir(parents=True, exist_ok=True)
        (self.model_dir / "selected_model.txt").write_text(self.model_name + "\n", encoding="utf-8")
        return int(self.encode(["warm up"]).shape[1])

    # ---------- internals ----------

    def _ensure_model(self, download: bool = False):
        if self._model is not None:
            return self._model
        from fastembed import TextEmbedding  # local import: keeps `tailor analyze --no-role` light

        try:
            self._model = TextEmbedding(
                model_name=self.model_name,
                cache_dir=str(self.model_dir),
                local_files_only=not download,
            )
        except Exception as exc:  # noqa: BLE001 - fastembed raises several types here
            raise ModelNotReady(
                f"embedding model {self.model_name} is not available offline. "
                "Run once: python -m tailor models --download"
            ) from exc
        return self._model

    def _embed_uncached(self, texts: list[str]) -> np.ndarray:
        model = self._ensure_model()
        rows = [np.asarray(vector, dtype=np.float32) for vector in model.embed(texts, batch_size=self.batch_size)]
        return l2_normalize(np.vstack(rows))

    @property
    def _index_path(self) -> Path:
        return self.cache_dir / self._model_slug / "vectors.npz"

    def _load_index(self) -> dict[str, np.ndarray]:
        if self._index is not None:
            return self._index
        self._index = {}
        path = self._index_path
        if path.is_file():
            try:
                with np.load(path) as data:
                    self._index = {key: data[key].astype(np.float32) for key in data.files}
            except (OSError, ValueError):
                self._index = {}  # corrupt cache: recompute instead of crashing
        return self._index

    def _persist(self) -> None:
        if not self._dirty:
            return
        path = self._index_path
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, **(self._index or {}))
        self._dirty = False

    def _lookup(self, text: str) -> np.ndarray | None:
        return self._load_index().get(cache_key(self.model_name, text))
