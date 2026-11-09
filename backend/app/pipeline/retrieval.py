"""Baseline keyword retrieval for The Relay.

This module implements a transparent BM25 ranking baseline over the chunks
produced by ``app.services.chunker``. It uses no embeddings, no reranking, and
no external API calls.

Retrieval tokenization normalizes text to lowercase alphanumeric terms and
removes a small English stopword list. Chunk token counts are separate: they
use the whitespace approximation documented in ``chunker.py``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from typing import Any

from app.services.chunker import Chunk

DEFAULT_TOP_K = 5
DEFAULT_K1 = 1.5
DEFAULT_B = 0.75

_TERM_PATTERN = re.compile(r"[a-z0-9]+")

_STOPWORDS = frozenset(
    """
    a about above after again against all am an and any are as at be because
    been before being below between both but by can could did do does doing
    down during each few for from further had has have having he her here hers
    herself him himself his how i if in into is it its itself just me more most
    my myself no nor not now of off on once only or other our ours ourselves out
    over own same she should so some such than that the their theirs them
    themselves then there these they this those through to too under until up
    very was we were what when where which while who whom why will with would
    you your yours yourself yourselves et al
    """.split()
)


class RetrievalError(Exception):
    """Base error raised during chunk loading or retrieval."""


@dataclass(frozen=True)
class RetrievalResult:
    """A ranked chunk with its score and original citation metadata."""

    chunk_id: str
    score: float
    paper_id: str
    title: str
    arxiv_id: str
    version: int
    filename: str
    page_number: int
    chunk_index: int
    text: str

    def to_dict(self) -> dict[str, Any]:
        """Return the result as a JSON-serializable dictionary."""

        return {
            "chunk_id": self.chunk_id,
            "score": self.score,
            "paper_id": self.paper_id,
            "title": self.title,
            "arxiv_id": self.arxiv_id,
            "version": self.version,
            "filename": self.filename,
            "page_number": self.page_number,
            "chunk_index": self.chunk_index,
            "text": self.text,
        }


def tokenize_for_retrieval(text: str) -> list[str]:
    """Normalize text into lowercase terms for BM25 scoring.

    Terms shorter than two characters and common English stopwords are
    removed. This affects retrieval matching only, never the stored chunk text.
    """

    return [
        term
        for term in _TERM_PATTERN.findall(text.lower())
        if len(term) >= 2 and term not in _STOPWORDS
    ]


class BM25Retriever:
    """A deterministic BM25 index over chunk text.

    Args:
        chunks: Chunk objects or chunk dictionaries loaded from
            ``data/chunks.json``.
        k1: BM25 term-frequency saturation parameter.
        b: BM25 document-length normalization parameter.
    """

    def __init__(
        self,
        chunks: Sequence[Chunk | Mapping[str, Any]],
        *,
        k1: float = DEFAULT_K1,
        b: float = DEFAULT_B,
    ) -> None:
        if k1 < 0:
            raise ValueError("k1 must be non-negative")
        if not 0.0 <= b <= 1.0:
            raise ValueError("b must be between 0 and 1")

        self.k1 = k1
        self.b = b
        self.chunks: tuple[Chunk, ...] = tuple(
            chunk if isinstance(chunk, Chunk) else Chunk.from_dict(chunk)
            for chunk in chunks
        )

        self._doc_tokens = [
            tokenize_for_retrieval(chunk.text) for chunk in self.chunks
        ]
        self._doc_lengths = [len(tokens) for tokens in self._doc_tokens]
        self._term_frequencies = [
            Counter(tokens) for tokens in self._doc_tokens
        ]

        self._avg_doc_length = (
            sum(self._doc_lengths) / len(self._doc_lengths)
            if self._doc_lengths
            else 0.0
        )

        document_frequencies: Counter[str] = Counter()
        for tokens in self._doc_tokens:
            document_frequencies.update(set(tokens))

        document_count = len(self.chunks)
        self._idf = {
            term: math.log(
                1.0 + (document_count - frequency + 0.5) / (frequency + 0.5)
            )
            for term, frequency in document_frequencies.items()
        }

    def search(
        self,
        query: str,
        *,
        top_k: int = DEFAULT_TOP_K,
        min_score: float = 0.0,
    ) -> list[RetrievalResult]:
        """Return the highest-scoring chunks for a query.

        Args:
            query: Natural-language question or keywords.
            top_k: Maximum number of results to return.
            min_score: Results must have a score strictly greater than this
                value. The default returns only chunks with positive evidence.

        Returns:
            Ranked results. An empty query, an empty index, or a query with no
            matching terms returns an empty list.
        """

        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise ValueError("top_k must be a positive integer")

        query_terms = tokenize_for_retrieval(query)
        if not query_terms or not self.chunks:
            return []

        unique_query_terms = list(dict.fromkeys(query_terms))
        results: list[RetrievalResult] = []

        for index, chunk in enumerate(self.chunks):
            doc_length = self._doc_lengths[index]
            term_frequencies = self._term_frequencies[index]
            score = 0.0

            for term in unique_query_terms:
                frequency = term_frequencies.get(term, 0)
                if frequency == 0:
                    continue

                idf = self._idf.get(term, 0.0)
                if idf <= 0.0:
                    continue

                length_norm = 1.0 - self.b + self.b * (
                    doc_length / self._avg_doc_length
                )
                denominator = frequency + self.k1 * length_norm
                score += (
                    idf
                    * (frequency * (self.k1 + 1.0))
                    / denominator
                )

            if score > min_score:
                results.append(
                    RetrievalResult(
                        chunk_id=chunk.chunk_id,
                        score=score,
                        paper_id=chunk.paper_id,
                        title=chunk.title,
                        arxiv_id=chunk.arxiv_id,
                        version=chunk.version,
                        filename=chunk.filename,
                        page_number=chunk.page_number,
                        chunk_index=chunk.chunk_index,
                        text=chunk.text,
                    )
                )

        results.sort(key=lambda result: (-result.score, result.chunk_id))
        return results[:top_k]


def retrieve(
    query: str,
    chunks: Sequence[Chunk | Mapping[str, Any]],
    *,
    top_k: int = DEFAULT_TOP_K,
    min_score: float = 0.0,
    k1: float = DEFAULT_K1,
    b: float = DEFAULT_B,
) -> list[RetrievalResult]:
    """Convenience function for one BM25 query over a chunk collection."""

    retriever = BM25Retriever(chunks, k1=k1, b=b)
    return retriever.search(query, top_k=top_k, min_score=min_score)


def load_chunks(path: str | Path) -> list[Chunk]:
    """Load chunks from ``data/chunks.json``.

    Raises:
        RetrievalError: The file cannot be read or has an invalid structure.
    """

    chunks_path = Path(path)

    try:
        raw = chunks_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RetrievalError(f"Could not read chunks from {chunks_path}: {exc}") from exc

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RetrievalError(
            f"Invalid JSON in {chunks_path}: line {exc.lineno}, "
            f"column {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(payload, Mapping):
        raise RetrievalError(f"Expected a JSON object at the root of {chunks_path}")

    chunk_entries = payload.get("chunks")
    if not isinstance(chunk_entries, list):
        raise RetrievalError(f"Expected a 'chunks' list in {chunks_path}")

    try:
        return [Chunk.from_dict(entry) for entry in chunk_entries]
    except Exception as exc:
        raise RetrievalError(
            f"Invalid chunk entry in {chunks_path}: {exc}"
        ) from exc
