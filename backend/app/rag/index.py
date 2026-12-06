"""RAG index and retrieval."""
from __future__ import annotations

import json
import numpy as np
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.config import settings


@dataclass
class RetrievalResult:
    """A single retrieval result."""
    doc_id: str
    title: str
    section_lang: str
    text: str
    score: float
    label: str  # S1, S2, S3, ...


class Embedder(Protocol):
    """Protocol for embedder."""
    @property
    def name(self) -> str:
        """Embedder name."""
        ...

    @property
    def dim(self) -> int:
        """Embedding dimension."""
        ...

    async def embed(self, text: str) -> np.ndarray:
        """Embed text to vector."""
        ...


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Compute cosine similarity between two vectors.

    Args:
        a: First vector
        b: Second vector

    Returns:
        Cosine similarity score (0-1)
    """
    dot_product = np.dot(a, b)
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return float(dot_product / (norm_a * norm_b))


class KnowledgeIndex:
    """Knowledge base index with cosine similarity search."""

    def __init__(
        self,
        embedder: Embedder,
        index_dir: Path | str | None = None,
        top_k: int | None = None,
        score_threshold: float | None = None,
    ):
        """Initialize knowledge index.

        Args:
            embedder: Embedder instance
            index_dir: Directory containing kb.npy and kb_meta.json
            top_k: Number of results to return (default from settings.rag_top_k)
            score_threshold: Minimum score threshold (default from settings.rag_score_threshold)
        """
        self.embedder = embedder
        self.top_k = top_k if top_k is not None else getattr(settings, 'rag_top_k', 4)
        self.score_threshold = score_threshold if score_threshold is not None else getattr(settings, 'rag_score_threshold', 0.35)

        if index_dir is None:
            backend_dir = Path(__file__).parent.parent.parent
            index_dir = backend_dir / "data" / "index"

        self.index_dir = Path(index_dir)
        self.vectors: np.ndarray | None = None
        self.metadata: dict | None = None
        self.chunks: list[dict] | None = None

    def load(self) -> None:
        """Load index from disk and validate embedder compatibility.

        Raises:
            FileNotFoundError: If index files don't exist
            ValueError: If embedder doesn't match index
        """
        npy_path = self.index_dir / "kb.npy"
        meta_path = self.index_dir / "kb_meta.json"

        if not npy_path.exists() or not meta_path.exists():
            raise FileNotFoundError(
                f"Index files not found in {self.index_dir}. "
                "Please run: python -m app.rag.ingest"
            )

        # Load metadata
        with open(meta_path, "r", encoding="utf-8") as f:
            self.metadata = json.load(f)

        # Validate embedder
        expected_name = self.metadata.get("embedder_name")
        expected_dim = self.metadata.get("embedder_dim")

        if expected_name != self.embedder.name:
            raise ValueError(
                f"Embedder mismatch: index was built with '{expected_name}', "
                f"but current embedder is '{self.embedder.name}'. "
                "Please re-run: python -m app.rag.ingest"
            )

        if expected_dim != self.embedder.dim:
            raise ValueError(
                f"Embedding dimension mismatch: index has dim={expected_dim}, "
                f"but current embedder has dim={self.embedder.dim}. "
                "Please re-run: python -m app.rag.ingest"
            )

        # Load vectors
        self.vectors = np.load(npy_path)
        self.chunks = self.metadata.get("chunks", [])

        if len(self.vectors) != len(self.chunks):
            raise ValueError(
                f"Vector count ({len(self.vectors)}) doesn't match chunk count ({len(self.chunks)})"
            )

    async def search(self, query: str) -> list[RetrievalResult]:
        """Search knowledge base for relevant chunks.

        Args:
            query: Search query

        Returns:
            List of RetrievalResult objects, sorted by score (highest first),
            filtered by score_threshold, limited to top_k
        """
        if self.vectors is None or self.chunks is None:
            raise RuntimeError("Index not loaded. Call load() first.")

        # Embed query - embedder expects a list
        query_vecs = await self.embedder.embed([query])
        query_vec = query_vecs[0]

        # Compute cosine similarity with all chunks
        scores = []
        for i, chunk_vec in enumerate(self.vectors):
            score = cosine_similarity(query_vec, chunk_vec)
            scores.append((i, score))

        # Lexical boost: verbatim CJK bigram containment is a high-precision
        # signal. Hash-embedding collision noise can otherwise outrank the
        # exact namesake chunk (e.g. "黃美玲醫生嘅經驗" losing 黃美玲醫生).
        cjk_bigrams = {
            query[i:i + 2]
            for i in range(len(query) - 1)
            if all("一" <= c <= "鿿" for c in query[i:i + 2])
        }
        if cjk_bigrams:
            scores = [
                (
                    idx,
                    score + min(
                        0.03 * sum(1 for b in cjk_bigrams if b in self.chunks[idx]["text"]),
                        0.15,
                    ),
                )
                for idx, score in scores
            ]

        # Sort by score descending
        scores.sort(key=lambda x: x[1], reverse=True)

        # Guaranteed inclusion: with a noisy (hash) embedder, a chunk whose
        # text verbatim contains the query's name (≥3 CJK bigrams, e.g. a
        # doctor's full name) can still land below top_k. Swap up to 2 such
        # high-precision chunks in; they beat weak cosine tail hits.
        if cjk_bigrams:
            strong_tail = [
                (idx, score)
                for idx, score in scores[self.top_k:]
                if sum(1 for b in cjk_bigrams if b in self.chunks[idx]["text"]) >= 3
            ][: max(1, min(2, self.top_k - 1))]
            if strong_tail:
                head = scores[: self.top_k - len(strong_tail)]
                scores = sorted(head + strong_tail, key=lambda x: x[1], reverse=True)

        # Filter and limit
        results = []
        for rank, (idx, score) in enumerate(scores[:self.top_k], start=1):
            if score >= self.score_threshold:
                chunk = self.chunks[idx]
                results.append(RetrievalResult(
                    doc_id=chunk["doc_id"],
                    title=chunk["title"],
                    section_lang=chunk["section_lang"],
                    text=chunk["text"],
                    score=score,
                    label=f"S{rank}"
                ))

        return results
