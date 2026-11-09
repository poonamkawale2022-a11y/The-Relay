"""Extract text from the three required papers in The Relay.

This script reads the PDF files in ``papers/``, extracts every page with
PyMuPDF, and writes a structured JSON file to ``data/extracted_pages.json``.

Each paper entry keeps its metadata (``paper_id``, ``title``, ``arxiv_id``,
``version``, ``filename``) and each page keeps its original 1-based PDF page
number. The extracted text is stored exactly as PyMuPDF returns it.

Run from the project root with:

    .\\venv\\Scripts\\python.exe backend\\app\\extract_papers.py

The script exits with a non-zero status and a readable error message if a
required paper is missing or extraction fails.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.pdf_extractor import (  # noqa: E402
    ExtractedPaper,
    PDFExtractionError,
    PDFFileNotFoundError,
    PaperMetadata,
    extract_pdf,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PAPERS_DIR = PROJECT_ROOT / "papers"
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_PATH = DATA_DIR / "extracted_pages.json"

PAPER_SPECS: tuple[PaperMetadata, ...] = (
    PaperMetadata(
        paper_id="attention_is_all_you_need_v7",
        title="Attention Is All You Need",
        arxiv_id="1706.03762",
        version=7,
        filename="attention_is_all_you_need_v7.pdf",
    ),
    PaperMetadata(
        paper_id="moshi_v1",
        title="Moshi: a speech-text foundation model for real-time dialogue",
        arxiv_id="2410.00037",
        version=1,
        filename="moshi_v1.pdf",
    ),
    PaperMetadata(
        paper_id="dynamic_chunking_v2",
        title="Dynamic Chunking for End-to-End Hierarchical Sequence Modeling",
        arxiv_id="2507.07955",
        version=2,
        filename="dynamic_chunking_v2.pdf",
    ),
)


def validate_required_papers() -> None:
    """Stop with a clear error if any required PDF is missing.

    Raises:
        PDFFileNotFoundError: One or more required PDF files are absent from
            the ``papers/`` directory.
    """

    missing = [
        spec.filename
        for spec in PAPER_SPECS
        if not (PAPERS_DIR / spec.filename).is_file()
    ]

    if missing:
        formatted = "\n".join(f"  - {name}" for name in missing)
        raise PDFFileNotFoundError(
            f"Missing required paper(s) in {PAPERS_DIR}:\n{formatted}"
        )


def extract_all_papers() -> list[ExtractedPaper]:
    """Extract every page from every required paper.

    Returns:
        Extracted paper objects in the same order as :data:`PAPER_SPECS`.

    Raises:
        PDFExtractionError: A required paper is missing or cannot be read.
    """

    validate_required_papers()

    extracted: list[ExtractedPaper] = []
    for spec in PAPER_SPECS:
        pdf_path = PAPERS_DIR / spec.filename
        print(f"Extracting: {spec.title} ({spec.filename})")
        extracted.append(extract_pdf(pdf_path, spec))

    return extracted


def build_output(papers: list[ExtractedPaper]) -> dict[str, Any]:
    """Build the JSON-serializable output payload."""

    return {"papers": [paper.to_dict() for paper in papers]}


def save_output(papers: list[ExtractedPaper], output_path: Path) -> None:
    """Write extracted papers to a UTF-8 JSON file.

    Raises:
        PDFExtractionError: The output directory or file cannot be written.
    """

    payload = build_output(papers)

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        raise PDFExtractionError(
            f"Could not write extraction output to {output_path}: {exc}"
        ) from exc


def print_summary(papers: list[ExtractedPaper], output_path: Path) -> None:
    """Print per-paper extraction statistics and the output location."""

    print("\nExtraction summary")
    print("=" * 72)

    for paper in papers:
        print(f"Title: {paper.metadata.title}")
        print(f"  Pages: {paper.page_count}")
        print(f"  Non-empty pages: {paper.non_empty_page_count}")
        print(f"  Total extracted characters: {paper.total_characters}")
        print()

    print(f"Output written to: {output_path}")


def main() -> int:
    """Run extraction and return a process exit code."""

    try:
        papers = extract_all_papers()
        save_output(papers, OUTPUT_PATH)
        print_summary(papers, OUTPUT_PATH)
    except PDFExtractionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
