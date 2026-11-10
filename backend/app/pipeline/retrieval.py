
"""Baseline keyword retrieval for The Relay.

Implements transparent BM25 ranking with additional paper-title relevance.
No embeddings, reranking, or external API calls are used.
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

# Additional relevance weight when query terms match a paper title.
TITLE_MATCH_WEIGHT = 3.5

# Additional weight when the complete normalized title appears in the query.
EXACT_TITLE_MATCH_WEIGHT = 2.0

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
    """Normalize text into lowercase alphanumeric retrieval terms."""

    return [
        term
        for term in _TERM_PATTERN.findall(text.lower())
        if len(term) >= 2 and term not in _STOPWORDS
    ]


def normalize_title_phrase(text: str) -> str:
    """Normalize text while preserving stopwords for title phrase matching."""

    return " ".join(_TERM_PATTERN.findall(text.lower()))


class BM25Retriever:
    """A deterministic BM25 index with paper-title relevance boosting."""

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

        # Index chunk text for normal BM25 scoring.
        self._doc_tokens = [
            tokenize_for_retrieval(chunk.text)
            for chunk in self.chunks
        ]

        self._doc_lengths = [
            len(tokens) for tokens in self._doc_tokens
        ]

        self._term_frequencies = [
            Counter(tokens) for tokens in self._doc_tokens
        ]

        # Keep paper titles separately for title relevance scoring.
        self._title_tokens = [
            set(tokenize_for_retrieval(chunk.title))
            for chunk in self.chunks
        ]

        self._normalized_titles = [
            normalize_title_phrase(chunk.title)
            for chunk in self.chunks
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
                1.0
                + (document_count - frequency + 0.5)
                / (frequency + 0.5)
            )
            for term, frequency in document_frequencies.items()
        }

    def _calculate_title_boost(
        self,
        query_terms: set[str],
        normalized_query: str,
        index: int,
    ) -> float:
        """Calculate additional relevance from matching a paper title."""

        title_terms = self._title_tokens[index]

        if not title_terms:
            return 0.0

        matching_terms = query_terms.intersection(title_terms)

        if not matching_terms:
            return 0.0

        # Reward queries that identify a particular paper by its title.
        title_coverage = len(matching_terms) / len(title_terms)

        boost = TITLE_MATCH_WEIGHT * title_coverage

        normalized_title = self._normalized_titles[index]

        # Give an additional boost when the complete title appears.
        if (
            normalized_title
            and normalized_title in normalized_query
        ):
            boost += EXACT_TITLE_MATCH_WEIGHT

        return boost

    def search(
        self,
        query: str,
        *,
        top_k: int = DEFAULT_TOP_K,
        min_score: float = 0.0,
    ) -> list[RetrievalResult]:
        """Return the highest-scoring chunks for a query."""

        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise ValueError("top_k must be a positive integer")

        query_terms = tokenize_for_retrieval(query)

        if not query_terms or not self.chunks:
            return []

        unique_query_terms = list(dict.fromkeys(query_terms))
        query_term_set = set(unique_query_terms)

        normalized_query = normalize_title_phrase(query)

        results: list[RetrievalResult] = []

        for index, chunk in enumerate(self.chunks):
            doc_length = self._doc_lengths[index]
            term_frequencies = self._term_frequencies[index]

            score = 0.0

            # Original BM25 text relevance calculation.
            for term in unique_query_terms:
                frequency = term_frequencies.get(term, 0)

                if frequency == 0:
                    continue

                idf = self._idf.get(term, 0.0)

                if idf <= 0.0:
                    continue

                length_norm = 1.0

                if self._avg_doc_length > 0.0:
                    length_norm = (
                        1.0 - self.b
                        + self.b * (doc_length / self._avg_doc_length)
                    )

                denominator = frequency + self.k1 * length_norm

                if denominator <= 0.0:
                    continue

                score += (
                    idf
                    * (frequency * (self.k1 + 1.0))
                    / denominator
                )

            # Additional relevance based on the paper's title.
            score += self._calculate_title_boost(
                query_term_set,
                normalized_query,
                index,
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

        results.sort(
            key=lambda result: (-result.score, result.chunk_id)
        )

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
    """Convenience function for one BM25 query."""

    retriever = BM25Retriever(chunks, k1=k1, b=b)

    return retriever.search(
        query,
        top_k=top_k,
        min_score=min_score,
    )


def load_chunks(path: str | Path) -> list[Chunk]:
    """Load chunks from data/chunks.json."""

    chunks_path = Path(path)

    try:
        raw = chunks_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RetrievalError(
            f"Could not read chunks from {chunks_path}: {exc}"
        ) from exc

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RetrievalError(
            f"Invalid JSON in {chunks_path}: line {exc.lineno}, "
            f"column {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(payload, Mapping):
        raise RetrievalError(
            f"Expected a JSON object at the root of {chunks_path}"
        )

    chunk_entries = payload.get("chunks")

    if not isinstance(chunk_entries, list):
        raise RetrievalError(
            f"Expected a 'chunks' list in {chunks_path}"
        )

    try:
        return [
            Chunk.from_dict(entry)
            for entry in chunk_entries
        ]
    except Exception as exc:
        raise RetrievalError(
            f"Invalid chunk entry in {chunks_path}: {exc}"
        ) from exc
