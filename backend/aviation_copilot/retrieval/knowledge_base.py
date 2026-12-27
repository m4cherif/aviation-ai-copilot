"""Hybrid search over the knowledge base: FAISS cosine similarity fused with BM25."""

from __future__ import annotations

import logging
import math
import re
import threading
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

import faiss
import numpy as np

from aviation_copilot.retrieval.documents import (
    Chunk,
    Document,
    DocumentError,
    build_user_document,
    load_bundled,
)
from aviation_copilot.retrieval.embeddings import (
    Embedder,
    EmbeddingCache,
    EmbeddingUnavailableError,
)
from aviation_copilot.schemas import DataKind, Model, Passage, Provenance

logger = logging.getLogger(__name__)

SearchMode = Literal["hybrid", "semantic", "keyword"]
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "between",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "more",
        "my",
        "not",
        "of",
        "on",
        "or",
        "our",
        "should",
        "show",
        "so",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "explain",
        "tell",
        "describe",
        "please",
        "mean",
        "means",
        "difference",
        "about",
        "used",
        "use",
        "using",
    ]
)
RRF_K = 60


def tokenize(text: str) -> list[str]:
    """Lower-case terms without stop words; a plural "s" is removed."""
    words = (w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS)
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]


class BM25:
    def __init__(self, texts: Sequence[str], k1: float = 1.5, b: float = 0.75):
        self._docs = [Counter(tokenize(t)) for t in texts]
        self._lengths = [sum(d.values()) for d in self._docs]
        self._average = sum(self._lengths) / max(len(self._docs), 1) or 1
        frequency: Counter[str] = Counter()
        for doc in self._docs:
            frequency.update(doc.keys())
        n = len(self._docs)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in frequency.items()}
        self._k1, self._b = k1, b

    def scores(self, query: str) -> list[float]:
        terms = set(tokenize(query))
        result = []
        for doc, length in zip(self._docs, self._lengths, strict=True):
            norm = self._k1 * (1 - self._b + self._b * length / self._average)
            result.append(
                sum(
                    self._idf[t] * doc[t] * (self._k1 + 1) / (doc[t] + norm)
                    for t in terms
                    if t in doc
                )
            )
        return result


class SearchResult(Model):
    query: str
    mode: SearchMode
    passages: list[Passage]
    sufficient: bool
    notes: list[str] = []


class KnowledgeBase:
    """Thread-safe index over bundled and user documents."""

    def __init__(
        self,
        embedder: Embedder,
        bundled_dir: Path,
        cache_dir: Path,
        user_dir: Path | None = None,
        *,
        min_similarity: float = 0.35,
        max_user_documents: int = 50,
    ):
        self._cache = EmbeddingCache(embedder, cache_dir)
        self._user_dir = user_dir
        self._max_user_documents = max_user_documents
        self.min_similarity = min_similarity
        self.embedding_model = embedder.name
        self.semantic_available = True
        self._lock = threading.RLock()
        self._documents: dict[str, Document] = {}
        for path in sorted(bundled_dir.rglob("*.md")):
            document = load_bundled(path)
            if document.info.document_id in self._documents:
                raise DocumentError(f"Duplicate document id: {document.info.document_id}")
            self._documents[document.info.document_id] = document
        if user_dir and user_dir.is_dir():
            for path in sorted(user_dir.glob("user-*.json")):
                try:
                    document = Document.model_validate_json(path.read_text("utf-8"))
                    self._documents[document.info.document_id] = document
                except (OSError, ValueError):
                    logger.warning("Skipping unreadable user document %s", path.name)
        self._index()

    @property
    def documents(self) -> list[Document]:
        return list(self._documents.values())

    def document(self, document_id: str) -> Document | None:
        return self._documents.get(document_id)

    @property
    def categories(self) -> list[str]:
        return sorted({d.info.category for d in self.documents})

    def _index(self) -> None:
        self._chunks: list[Chunk] = [
            c for d in self._documents.values() for c in d.chunks if not c.flagged
        ]
        texts = [
            f"{self._documents[c.document_id].info.title}. {c.section}. {c.text}"
            for c in self._chunks
        ]
        self._bm25 = BM25(texts)
        self._faiss: faiss.Index | None = None
        try:
            vectors = self._cache.embed(texts)
        except EmbeddingUnavailableError as error:
            logger.warning("%s; falling back to keyword retrieval", error)
            self.semantic_available = False
            return
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        self._faiss = index
        self.semantic_available = True

    def add_user_document(self, filename: str, content: bytes, title: str | None) -> Document:
        if self._user_dir is None:
            raise DocumentError("Ingestion is disabled")
        document = build_user_document(filename, content, title)
        with self._lock:
            key = document.info.document_id
            count = sum(d.info.origin == "user" for d in self.documents)
            if key not in self._documents and count >= self._max_user_documents:
                raise DocumentError("The limit of user documents is reached")
            self._user_dir.mkdir(parents=True, exist_ok=True)
            (self._user_dir / f"{key}.json").write_text(document.model_dump_json(), "utf-8")
            self._documents[key] = document
            self._index()
        return document

    def remove_user_document(self, document_id: str) -> bool:
        with self._lock:
            document = self._documents.get(document_id)
            if document is None or document.info.origin != "user" or self._user_dir is None:
                return False
            (self._user_dir / f"{document_id}.json").unlink(missing_ok=True)
            del self._documents[document_id]
            self._index()
            return True

    def search(
        self,
        query: str,
        top_k: int = 5,
        category: str | None = None,
        mode: SearchMode = "hybrid",
    ) -> SearchResult:
        with self._lock:
            return self._search(query, top_k, category, mode)

    def _search(
        self, query: str, top_k: int, category: str | None, mode: SearchMode
    ) -> SearchResult:
        notes = []
        if self._faiss is None and mode != "keyword":
            mode = "keyword"
            notes.append("The embedding model is unavailable; results use keyword search only.")
        allowed = [
            i
            for i, c in enumerate(self._chunks)
            if category is None or self._documents[c.document_id].info.category == category
        ]
        keyword = self._bm25.scores(query)
        similarity: dict[int, float] = {}
        if self._faiss is not None and mode != "keyword":
            vector = self._cache.embedder.embed([query])
            scores, ids = self._faiss.search(np.asarray(vector), len(self._chunks))
            similarity = {int(i): float(s) for i, s in zip(ids[0], scores[0], strict=True)}
        by_keyword = sorted((i for i in allowed if keyword[i] > 0), key=lambda i: -keyword[i])
        by_similarity = sorted(allowed, key=lambda i: -similarity.get(i, 0.0))
        if mode == "keyword":
            order = by_keyword
        elif mode == "semantic":
            order = by_similarity
        else:  # reciprocal rank fusion
            fused: Counter[int] = Counter()
            for ranking in (by_similarity[:30], by_keyword[:30]):
                for rank, i in enumerate(ranking):
                    fused[i] += 1 / (RRF_K + rank)  # type: ignore[assignment]
            order = [i for i, _ in fused.most_common()]
        passages = []
        for i in order[:top_k]:
            chunk = self._chunks[i]
            info = self._documents[chunk.document_id].info
            passages.append(
                Passage(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    title=info.title,
                    section=chunk.section,
                    text=chunk.text,
                    category=info.category,
                    source=info.source,
                    license=info.license,
                    version=info.version,
                    similarity=round(similarity[i], 4) if i in similarity else None,
                    keyword_score=round(keyword[i], 3),
                    origin=info.origin,
                )
            )
        if similarity:
            sufficient = any((p.similarity or 0) >= self.min_similarity for p in passages)
        else:
            # Without embeddings, require at least two distinct query terms in one passage.
            terms = set(tokenize(query))
            sufficient = any(
                len(terms & set(tokenize(f"{p.title} {p.section} {p.text}"))) >= min(2, len(terms))
                for p in passages
                if terms
            )
        return SearchResult(
            query=query, mode=mode, passages=passages, sufficient=sufficient, notes=notes
        )

    def provenance(self) -> Provenance:
        return Provenance(
            dataset_id="knowledge_base",
            name="Aviation knowledge base",
            kind=DataKind.KNOWLEDGE,
            source="Educational documents written for this project and MIT-licensed project docs",
            license="MIT, except documents added by the user",
            coverage=f"{len(self._documents)} documents, {len(self._chunks)} searchable passages",
        )
