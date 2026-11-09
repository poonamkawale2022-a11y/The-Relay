"""Text chunking for The Relay.

This module turns the page-level output of ``data/extracted_pages.json`` into
retrieval-ready chunks. Chunking is performed per page, so a chunk can never
combine text from different pages or different papers.

Token-counting approximation
----------------------------
The project does not currently depend on a model-specific tokenizer. For this
baseline, one token is approximated as one whitespace-delimited word or
punctuation cluster (matched by ``\\S+``). Real LLM tokens can differ from this
count, so ``chunk_size`` and ``overlap`` are approximate token budgets rather
than exact tokenizer counts. This is documented deliberately so later
experiments can swap in an exact tokenizer without changing the chunk schema.

Text handling
-------------
A chunk is always an exact substring of the original page text. Text is never
paraphrased, normalized, or synthesized. Only the whitespace before the first
token and after the last token of a chunk window is excluded.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

DEFAULT_CHUNK_SIZE = 400
DEFAULT_CHUNK_OVERLAP = 60

_TOKEN_PATTERN = re.compile(r"\S+")


class ChunkingError(Exception):
    """Base error raised during chunk generation."""


class ExtractedPagesFormatError(ChunkingError):
    """Raised when extracted-pages JSON does not match the expected schema."""


@dataclass(frozen=True)
class ChunkingConfig:
    """Approximate token window settings for chunking.

    Args:
        chunk_size: Maximum number of approximate tokens per chunk.
        overlap: Number of approximate tokens repeated between adjacent
            chunks on the same page.
    """

    chunk_size: int = DEFAULT_CHUNK_SIZE
    overlap: int = DEFAULT_CHUNK_OVERLAP

    def __post_init__(self) -> None:
        if not isinstance(self.chunk_size, int) or self.chunk_size < 1:
            raise ValueError("chunk_size must be a positive integer")
        if not isinstance(self.overlap, int) or self.overlap < 0:
            raise ValueError("overlap must be a non-negative integer")
        if self.overlap >= self.chunk_size:
            raise ValueError("overlap must be smaller than chunk_size")


@dataclass(frozen=True)
class Chunk:
    """A single retrieval unit with its original citation metadata."""

    chunk_id: str
    paper_id: str
    title: str
    arxiv_id: str
    version: int
    filename: str
    page_number: int
    chunk_index: int
    text: str
    token_count: int

    def to_dict(self) -> dict[str, Any]:
        """Return the chunk as a JSON-serializable dictionary."""

        return {
            "chunk_id": self.chunk_id,
            "paper_id": self.paper_id,
            "title": self.title,
            "arxiv_id": self.arxiv_id,
            "version": self.version,
            "filename": self.filename,
            "page_number": self.page_number,
            "chunk_index": self.chunk_index,
            "token_count": self.token_count,
            "char_count": len(self.text),
            "text": self.text,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Chunk":
        """Build a chunk from JSON data, validating required fields."""

        if not isinstance(data, Mapping):
            raise ExtractedPagesFormatError("Chunk entry must be an object")

        text = _require_str(data, "text", "chunk")
        return cls(
            chunk_id=_require_str(data, "chunk_id", "chunk"),
            paper_id=_require_str(data, "paper_id", "chunk"),
            title=_require_str(data, "title", "chunk"),
            arxiv_id=_require_str(data, "arxiv_id", "chunk"),
            version=_require_positive_int(data, "version", "chunk"),
            filename=_require_str(data, "filename", "chunk"),
            page_number=_require_positive_int(data, "page_number", "chunk"),
            chunk_index=_require_non_negative_int(data, "chunk_index", "chunk"),
            text=text,
            token_count=_require_non_negative_int(data, "token_count", "chunk"),
        )


def count_approximate_tokens(text: str) -> int:
    """Count approximate tokens as whitespace-delimited units."""

    return len(_TOKEN_PATTERN.findall(text))


def split_text_into_chunks(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """Split one page's text into overlapping, unmodified substrings.

    Args:
        text: Original page text.
        chunk_size: Maximum approximate tokens per chunk.
        overlap: Approximate tokens repeated between adjacent chunks.

    Returns:
        Chunks in reading order. A whitespace-only or empty page returns an
        empty list. Each returned chunk is an exact substring of ``text``.

    Raises:
        ValueError: ``chunk_size`` or ``overlap`` is invalid.
    """

    config = ChunkingConfig(chunk_size=chunk_size, overlap=overlap)
    spans = [(match.start(), match.end()) for match in _TOKEN_PATTERN.finditer(text)]

    if not spans:
        return []

    step = config.chunk_size - config.overlap
    chunks: list[str] = []
    start_token = 0

    while start_token < len(spans):
        end_token = min(start_token + config.chunk_size, len(spans))
        char_start = spans[start_token][0]
        char_end = spans[end_token - 1][1]
        chunks.append(text[char_start:char_end])

        if end_token == len(spans):
            break
        start_token += step

    return chunks


def chunk_paper(
    paper: Mapping[str, Any],
    config: ChunkingConfig | None = None,
) -> list[Chunk]:
    """Chunk all pages of one paper without crossing page boundaries.

    Args:
        paper: One paper object from ``extracted_pages.json``.
        config: Chunk window settings. Defaults to 400 tokens with 60 overlap.

    Returns:
        Chunks for this paper only.

    Raises:
        ExtractedPagesFormatError: The paper or page schema is invalid.
    """

    if not isinstance(paper, Mapping):
        raise ExtractedPagesFormatError("Paper entry must be an object")

    settings = config or ChunkingConfig()
    paper_id = _require_str(paper, "paper_id", "paper")
    title = _require_str(paper, "title", "paper")
    arxiv_id = _require_str(paper, "arxiv_id", "paper")
    version = _require_positive_int(paper, "version", "paper")
    filename = _require_str(paper, "filename", "paper")

    pages = paper.get("pages")
    if not isinstance(pages, list):
        raise ExtractedPagesFormatError(
            f"Paper {paper_id!r} must contain a 'pages' list"
        )

    chunks: list[Chunk] = []
    seen_page_numbers: set[int] = set()

    for page in pages:
        if not isinstance(page, Mapping):
            raise ExtractedPagesFormatError(
                f"Paper {paper_id!r} contains a page that is not an object"
            )

        page_number = _require_positive_int(page, "page_number", "page")
        if page_number in seen_page_numbers:
            raise ExtractedPagesFormatError(
                f"Paper {paper_id!r} contains duplicate page_number {page_number}"
            )
        seen_page_numbers.add(page_number)

        text = _require_text(page, "text", f"paper {paper_id!r} page {page_number}")
        page_chunks = split_text_into_chunks(
            text,
            chunk_size=settings.chunk_size,
            overlap=settings.overlap,
        )

        for chunk_index, chunk_text in enumerate(page_chunks):
            chunks.append(
                Chunk(
                    chunk_id=f"{paper_id}:p{page_number:04d}:c{chunk_index:04d}",
                    paper_id=paper_id,
                    title=title,
                    arxiv_id=arxiv_id,
                    version=version,
                    filename=filename,
                    page_number=page_number,
                    chunk_index=chunk_index,
                    text=chunk_text,
                    token_count=count_approximate_tokens(chunk_text),
                )
            )

    return chunks


def chunk_papers(
    papers: Sequence[Mapping[str, Any]],
    config: ChunkingConfig | None = None,
) -> list[Chunk]:
    """Chunk multiple papers while keeping every paper's text separate.

    Raises:
        ExtractedPagesFormatError: Paper data is invalid or paper IDs collide.
    """

    if not isinstance(papers, Sequence) or isinstance(papers, (str, bytes)):
        raise ExtractedPagesFormatError("'papers' must be a list of paper objects")

    seen_paper_ids: set[str] = set()
    seen_chunk_ids: set[str] = set()
    chunks: list[Chunk] = []

    for paper in papers:
        paper_id = _require_str(paper, "paper_id", "paper")
        if paper_id in seen_paper_ids:
            raise ExtractedPagesFormatError(
                f"Duplicate paper_id {paper_id!r}; papers must be uniquely identified"
            )
        seen_paper_ids.add(paper_id)

        paper_chunks = chunk_paper(paper, config=config)
        for chunk in paper_chunks:
            if chunk.chunk_id in seen_chunk_ids:
                raise ChunkingError(f"Duplicate chunk_id generated: {chunk.chunk_id}")
            seen_chunk_ids.add(chunk.chunk_id)
            chunks.append(chunk)

    return chunks


def load_extracted_pages(path: str | Path) -> list[Mapping[str, Any]]:
    """Load and validate the paper list from ``extracted_pages.json``.

    Raises:
        ChunkingError: The file cannot be read.
        ExtractedPagesFormatError: The JSON root or paper list is invalid.
    """

    input_path = Path(path)

    try:
        raw = input_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ChunkingError(f"Could not read extracted pages from {input_path}: {exc}") from exc

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ExtractedPagesFormatError(
            f"Invalid JSON in {input_path}: line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(payload, Mapping):
        raise ExtractedPagesFormatError(
            f"Expected a JSON object at the root of {input_path}"
        )

    papers = payload.get("papers")
    if not isinstance(papers, list):
        raise ExtractedPagesFormatError(
            f"Expected a 'papers' list in {input_path}"
        )

    return papers


def save_chunks(chunks: Sequence[Chunk], path: str | Path) -> None:
    """Write chunks to a UTF-8 JSON file.

    Raises:
        ChunkingError: The output directory or file cannot be written.
    """

    output_path = Path(path)
    payload = {"chunks": [chunk.to_dict() for chunk in chunks]}

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        raise ChunkingError(f"Could not write chunks to {output_path}: {exc}") from exc


def build_chunks(
    input_path: str | Path,
    output_path: str | Path,
    config: ChunkingConfig | None = None,
) -> list[Chunk]:
    """Load extracted pages, chunk them, save the result, and return chunks."""

    papers = load_extracted_pages(input_path)
    chunks = chunk_papers(papers, config=config)
    save_chunks(chunks, output_path)
    return chunks


def _require_str(data: Mapping[str, Any], field: str, context: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ExtractedPagesFormatError(
            f"Expected non-empty string field {field!r} in {context}"
        )
    return value


def _require_text(data: Mapping[str, Any], field: str, context: str) -> str:
    value = data.get(field)
    if not isinstance(value, str):
        raise ExtractedPagesFormatError(
            f"Expected string field {field!r} in {context}"
        )
    return value


def _require_positive_int(data: Mapping[str, Any], field: str, context: str) -> int:
    value = data.get(field)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ExtractedPagesFormatError(
            f"Expected positive integer field {field!r} in {context}"
        )
    return value


def _require_non_negative_int(
    data: Mapping[str, Any], field: str, context: str
) -> int:
    value = data.get(field)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ExtractedPagesFormatError(
            f"Expected non-negative integer field {field!r} in {context}"
        )
    return value
