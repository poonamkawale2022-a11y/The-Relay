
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
    warnings.filterwarnings(
        "ignore",
        message="The `fitz` API is deprecated",
        category=FutureWarning,
    )

    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError:  # pragma: no cover
        import pymupdf as fitz  # type: ignore[no-redef]


# --------------------------------------------------
# 1. CUSTOM EXCEPTIONS
# --------------------------------------------------

class PDFExtractionError(Exception):
    """Base error raised when a PDF cannot be extracted."""


class PDFFileNotFoundError(PDFExtractionError):
    """Raised when the requested PDF file does not exist."""


class InvalidPDFError(PDFExtractionError):
    """Raised when a file cannot be opened or is not a usable PDF."""


class PDFPageExtractionError(PDFExtractionError):
    """Raised when text extraction fails for a specific page."""


# --------------------------------------------------
# 2. PAPER METADATA
# --------------------------------------------------

@dataclass(frozen=True)
class PaperMetadata:
    """Identifying information for a single research paper."""

    paper_id: str
    title: str
    arxiv_id: str
    version: int
    filename: str

    def __post_init__(self) -> None:
        string_fields = {
            "paper_id": self.paper_id,
            "title": self.title,
            "arxiv_id": self.arxiv_id,
            "filename": self.filename,
        }

        for field_name, value in string_fields.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"{field_name} must be a non-empty string"
                )

        if (
            not isinstance(self.version, int)
            or isinstance(self.version, bool)
            or self.version < 1
        ):
            raise ValueError("version must be a positive integer")

        if not self.filename.lower().endswith(".pdf"):
            raise ValueError("filename must end with '.pdf'")

    def to_dict(self) -> dict[str, Any]:
        """Return metadata as a JSON-serializable dictionary."""

        return {
            "paper_id": self.paper_id,
            "title": self.title,
            "arxiv_id": self.arxiv_id,
            "version": self.version,
            "filename": self.filename,
        }


# --------------------------------------------------
# 3. EXTRACTED PAGE
# --------------------------------------------------

@dataclass(frozen=True)
class ExtractedPage:
    """Text extracted from one PDF page."""

    page_number: int
    text: str

    @property
    def char_count(self) -> int:
        """Return the number of characters in the extracted text."""

        return len(self.text)

    def to_dict(self) -> dict[str, Any]:
        """Return the page as a JSON-serializable dictionary."""

        return {
            "page_number": self.page_number,
            "char_count": self.char_count,
            "text": self.text,
        }


# --------------------------------------------------
# 4. EXTRACTED PAPER
# --------------------------------------------------

@dataclass(frozen=True)
class ExtractedPaper:
    """A research paper together with its extracted page text."""

    metadata: PaperMetadata
    pages: tuple[ExtractedPage, ...]

    @property
    def page_count(self) -> int:
        """Return the total number of extracted pages."""

        return len(self.pages)

    @property
    def non_empty_page_count(self) -> int:
        """Count pages containing non-whitespace text."""

        return sum(
            1 for page in self.pages
            if page.text.strip()
        )

    @property
    def total_characters(self) -> int:
        """Return total characters across all extracted pages."""

        return sum(
            page.char_count for page in self.pages
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the paper and its pages as a dictionary."""

        data = self.metadata.to_dict()

        data.update(
            {
                "page_count": self.page_count,
                "non_empty_page_count": self.non_empty_page_count,
                "total_characters": self.total_characters,
                "pages": [
                    page.to_dict()
                    for page in self.pages
                ],
            }
        )

        return data


# --------------------------------------------------
# 5. PDF EXTRACTION
# --------------------------------------------------

def extract_pdf(
    pdf_path: str | Path,
    metadata: PaperMetadata,
) -> ExtractedPaper:
    """Extract every page of a PDF without altering its text.

    Args:
        pdf_path: Path to the PDF file.
        metadata: Metadata associated with the research paper.

    Returns:
        An ExtractedPaper containing the extracted text.

    Raises:
        PDFFileNotFoundError:
            If the path does not exist or is not a file.

        InvalidPDFError:
            If the PDF cannot be opened, is password-protected,
            or contains no pages.

        PDFPageExtractionError:
            If extraction fails for an individual page.
    """

    path = Path(pdf_path)

    # Validate the input path.
    if not path.exists():
        raise PDFFileNotFoundError(
            f"PDF file not found: {path} "
            f"(paper: {metadata.title!r})"
        )

    if not path.is_file():
        raise PDFFileNotFoundError(
            f"PDF path is not a file: {path} "
            f"(paper: {metadata.title!r})"
        )

    # Open the PDF document.
    try:
        document = fitz.open(path)

    except Exception as exc:
        raise InvalidPDFError(
            f"Could not open PDF {path} "
            f"for paper {metadata.title!r}: {exc}"
        ) from exc

    try:
        # Reject password-protected documents.
        if document.needs_pass:
            raise InvalidPDFError(
                f"PDF is password-protected and cannot be extracted: "
                f"{path} (paper: {metadata.title!r})"
            )

        # Reject empty documents.
        if document.page_count < 1:
            raise InvalidPDFError(
                f"PDF contains no pages: {path} "
                f"(paper: {metadata.title!r})"
            )

        extracted_pages: list[ExtractedPage] = []

        # Extract every page independently.
        for page_index in range(document.page_count):
            page_number = page_index + 1

            try:
                page = document.load_page(page_index)
                text = page.get_text("text")

            except Exception as exc:
                raise PDFPageExtractionError(
                    f"Failed to extract text from {path} "
                    f"page {page_number}: {exc}"
                ) from exc

            # Ensure PyMuPDF returned text.
            if not isinstance(text, str):
                raise PDFPageExtractionError(
                    f"Extraction returned non-text data from "
                    f"{path} page {page_number}: "
                    f"{type(text).__name__}"
                )

            extracted_pages.append(
                ExtractedPage(
                    page_number=page_number,
                    text=text,
                )
            )

        return ExtractedPaper(
            metadata=metadata,
            pages=tuple(extracted_pages),
        )

    finally:
        # Always close the PDF, including when extraction fails.
        document.close()
