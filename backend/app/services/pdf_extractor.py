"""PDF text extraction for The Relay.

This module provides a small, dependency-light API around PyMuPDF (``fitz``).
It extracts the text of each PDF page independently, keeps the original
1-based page number, and carries paper metadata through the extraction
process.

The extracted text is returned exactly as PyMuPDF produces it. No cleaning,
normalization, or text synthesis is performed here.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import warnings

with warnings.catch_warnings():
    # PyMuPDF 2.x still ships the legacy ``fitz`` import name but warns about
    # its future removal. Prefer it for compatibility, and fall back to the
    # modern package name on installations where ``fitz`` is unavailable.
    warnings.filterwarnings(
        "ignore",
        message="The `fitz` API is deprecated",
        category=FutureWarning,
    )
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError:  # pragma: no cover - depends on installed PyMuPDF build
        import pymupdf as fitz  # type: ignore[no-redef]


class PDFExtractionError(Exception):
    """Base error raised when a PDF cannot be extracted."""


class PDFFileNotFoundError(PDFExtractionError):
    """Raised when the requested PDF file does not exist."""


class InvalidPDFError(PDFExtractionError):
    """Raised when a file cannot be opened or is not a usable PDF."""


class PDFPageExtractionError(PDFExtractionError):
    """Raised when text extraction fails for a specific page."""


@dataclass(frozen=True)
class PaperMetadata:
    """Identifying information for a single paper.

    Attributes:
        paper_id: Stable identifier used inside The Relay.
        title: Human-readable paper title.
        arxiv_id: arXiv identifier without a version suffix (for example
            ``"1706.03762"``).
        version: arXiv version number as an integer.
        filename: PDF filename, including the ``.pdf`` extension.
    """

    paper_id: str
    title: str
    arxiv_id: str
    version: int
    filename: str

    def __post_init__(self) -> None:
        if not self.paper_id.strip():
            raise ValueError("paper_id must not be empty")
        if not self.title.strip():
            raise ValueError("title must not be empty")
        if not self.arxiv_id.strip():
            raise ValueError("arxiv_id must not be empty")
        if not isinstance(self.version, int) or self.version < 1:
            raise ValueError("version must be a positive integer")
        if not self.filename.lower().endswith(".pdf"):
            raise ValueError("filename must end with '.pdf'")

    def to_dict(self) -> dict[str, Any]:
        """Return the metadata as a JSON-serializable dictionary."""

        return {
            "paper_id": self.paper_id,
            "title": self.title,
            "arxiv_id": self.arxiv_id,
            "version": self.version,
            "filename": self.filename,
        }


@dataclass(frozen=True)
class ExtractedPage:
    """Text extracted from one PDF page.

    Attributes:
        page_number: Original 1-based page number in the PDF.
        text: Text exactly as returned by PyMuPDF.
    """

    page_number: int
    text: str

    @property
    def char_count(self) -> int:
        """Number of characters in the extracted page text."""

        return len(self.text)

    def to_dict(self) -> dict[str, Any]:
        """Return the page as a JSON-serializable dictionary."""

        return {
            "page_number": self.page_number,
            "char_count": self.char_count,
            "text": self.text,
        }


@dataclass(frozen=True)
class ExtractedPaper:
    """A paper together with its per-page extracted text."""

    metadata: PaperMetadata
    pages: tuple[ExtractedPage, ...]

    @property
    def page_count(self) -> int:
        """Total number of pages in the PDF."""

        return len(self.pages)

    @property
    def non_empty_page_count(self) -> int:
        """Number of pages whose extracted text is not only whitespace."""

        return sum(1 for page in self.pages if page.text.strip())

    @property
    def total_characters(self) -> int:
        """Total character count across all extracted page text."""

        return sum(page.char_count for page in self.pages)

    def to_dict(self) -> dict[str, Any]:
        """Return the paper and its pages as a JSON-serializable dictionary."""

        data = self.metadata.to_dict()
        data.update(
            {
                "page_count": self.page_count,
                "non_empty_page_count": self.non_empty_page_count,
                "total_characters": self.total_characters,
                "pages": [page.to_dict() for page in self.pages],
            }
        )
        return data


def extract_pdf(pdf_path: str | Path, metadata: PaperMetadata) -> ExtractedPaper:
    """Extract every page of a PDF without altering its text.

    Args:
        pdf_path: Path to the PDF file to read.
        metadata: Paper metadata to attach to the extraction result.

    Returns:
        An :class:`ExtractedPaper` containing one page per PDF page, numbered
        starting at 1.

    Raises:
        PDFFileNotFoundError: The path does not exist or is not a file.
        InvalidPDFError: The file cannot be opened, is encrypted, or has no
            pages.
        PDFPageExtractionError: Text extraction fails for a particular page.
    """

    path = Path(pdf_path)

    if not path.exists():
        raise PDFFileNotFoundError(
            f"PDF file not found: {path} (paper: {metadata.title!r})"
        )
    if not path.is_file():
        raise PDFFileNotFoundError(
            f"PDF path is not a file: {path} (paper: {metadata.title!r})"
        )

    try:
        document = fitz.open(path)
    except Exception as exc:  # PyMuPDF raises several exception types here.
        raise InvalidPDFError(
            f"Could not open PDF {path} for paper {metadata.title!r}: {exc}"
        ) from exc

    try:
        if document.needs_pass:
            raise InvalidPDFError(
                f"PDF is password-protected and cannot be extracted: {path} "
                f"(paper: {metadata.title!r})"
            )

        if document.page_count < 1:
            raise InvalidPDFError(
                f"PDF contains no pages: {path} (paper: {metadata.title!r})"
            )

        pages: list[ExtractedPage] = []
        for page_index in range(document.page_count):
            page_number = page_index + 1
            try:
                page = document.load_page(page_index)
                text = page.get_text("text")
            except Exception as exc:
                raise PDFPageExtractionError(
                    f"Failed to extract text from {path} page {page_number}: {exc}"
                ) from exc

            if not isinstance(text, str):
                raise PDFPageExtractionError(
                    f"Extraction returned non-text data from {path} page "
                    f"{page_number}: {type(text).__name__}"
                )

            pages.append(ExtractedPage(page_number=page_number, text=text))

        return ExtractedPaper(metadata=metadata, pages=tuple(pages))
    finally:
        document.close()
