"""Embedding generation with an on-disk cache."""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

logger = logging.getLogger(__name__)
Matrix = NDArray[np.float32]


class EmbeddingUnavailableError(RuntimeError):
    """The embedding model cannot be loaded."""


class Embedder(Protocol):
    @property
    def name(self) -> str: ...

    def embed(self, texts: Sequence[str]) -> Matrix:
        """Return one L2-normalised row per text."""
        ...


class SentenceTransformerEmbedder:
    """CPU sentence-transformers model, loaded on first use.

    The local Hugging Face cache is tried first, so no network request is made once the model
    has been downloaded.
    """

    def __init__(self, model: str, threads: int = 2):
        self._model_name = model
        self._threads = threads
        self._model: Any = None
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        return self._model_name

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                try:
                    import torch
                    from sentence_transformers import SentenceTransformer

                    torch.set_num_threads(self._threads)
                    try:
                        self._model = SentenceTransformer(
                            self._model_name, device="cpu", local_files_only=True
                        )
                    except (OSError, ValueError):
                        logger.info("Downloading embedding model %s", self._model_name)
                        self._model = SentenceTransformer(self._model_name, device="cpu")
                except Exception as error:
                    raise EmbeddingUnavailableError(
                        f"Embedding model {self._model_name} could not be loaded"
                    ) from error
            return self._model

    def embed(self, texts: Sequence[str]) -> Matrix:
        vectors = self._load().encode(
            list(texts), batch_size=32, normalize_embeddings=True, show_progress_bar=False
        )
        return np.asarray(vectors, dtype=np.float32)


class HashingEmbedder:
    """Deterministic bag-of-words vectors for tests. Not a semantic model."""

    name = "test-hashing-embedder"

    def __init__(self, dimension: int = 512):
        self._dimension = dimension

    def embed(self, texts: Sequence[str]) -> Matrix:
        matrix = np.zeros((len(texts), self._dimension), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in re.findall(r"[a-z0-9]{3,}", text.lower()):
                digest = hashlib.md5(token[:6].encode(), usedforsecurity=False).digest()
                matrix[row, int.from_bytes(digest[:4], "little") % self._dimension] += 1
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        return np.divide(matrix, norms, out=np.zeros_like(matrix), where=norms > 0)


class EmbeddingCache:
    """Stores vectors per text, so only new or changed chunks are embedded."""

    def __init__(self, embedder: Embedder, directory: Path):
        self.embedder = embedder
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", embedder.name)
        self._path = directory / f"embeddings-{slug}.npz"
        self._vectors: dict[str, Matrix] = {}
        if self._path.exists():
            try:
                with np.load(self._path, allow_pickle=False) as data:
                    self._vectors = dict(zip(data["keys"].tolist(), data["vectors"], strict=True))
            except (OSError, ValueError, KeyError):
                logger.warning("Ignoring unreadable embedding cache")

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    def embed(self, texts: Sequence[str]) -> Matrix:
        keys = [self._key(t) for t in texts]
        missing = {k: t for k, t in zip(keys, texts, strict=True) if k not in self._vectors}
        if missing:
            vectors = self.embedder.embed(list(missing.values()))
            self._vectors.update(zip(missing, vectors, strict=True))
            self._path.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(
                self._path,
                keys=np.array(list(self._vectors)),
                vectors=np.stack(list(self._vectors.values())),
            )
        return np.stack([self._vectors[k] for k in keys])
