"""Document and PDF Ingestion Service for The Relay.

Handles PDF validation, secure storage, PyMuPDF page extraction,
page-bounded chunking, and atomic persistence into data/extracted_pages.json
and data/chunks.json.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence
import warnings

with warnings.catch_warnings():
    warnings.filterwarnings("ignore", category=FutureWarning)
    try:
        import fitz
    except ImportError:  # pragma: no cover
        import pymupdf as fitz

from app.services.pdf_extractor import (
    ExtractedPaper,
    InvalidPDFError,
    PaperMetadata,
    extract_pdf,
)
from app.services.chunker import Chunk, ChunkingConfig, chunk_paper

MAX_FILE_SIZE = 50 * 1024 * 1024  # 50 MB


class DocumentProcessingError(Exception):
    """Base error for document processing failures."""


class DocumentValidationError(DocumentProcessingError):
    """Raised when an uploaded document fails validation."""


class DuplicateDocumentError(DocumentProcessingError):
    """Raised when an uploaded document has already been processed."""

    def __init__(self, message: str, paper_id: str, existing_paper: dict[str, Any]):
        super().__init__(message)
        self.paper_id = paper_id
        self.existing_paper = existing_paper


@dataclass(frozen=True)
class ProcessingResult:
    """Outcome of processing an uploaded PDF."""

    paper_id: str
    title: str
    filename: str
    arxiv_id: str
    version: int
    page_count: int
    non_empty_page_count: int
    chunk_count: int
    chunks: list[Chunk]
    is_duplicate: bool
    status: str
    message: str


def sanitize_identifier(text: str) -> str:
    """Convert an arbitrary string into a safe, normalized identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", text.strip().lower())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "document"


def extract_title_and_arxiv(
    doc: fitz.Document,
    filename: str,
) -> tuple[str, str, int]:
    """Extract or infer title, arXiv ID, and version from PDF metadata and page text."""
    title = ""
    arxiv_id = "custom"
    version = 1

    # Check embedded metadata
    meta = doc.metadata or {}
    meta_title = (meta.get("title") or "").strip()

    # Filter out generic or empty metadata titles
    generic_titles = {"untitled", "document", "microsoft word", "latex", "pdf", "default"}
    if meta_title and meta_title.lower() not in generic_titles and len(meta_title) > 3:
        title = meta_title

    # Inspect first page text for title and arXiv pattern
    if doc.page_count > 0:
        first_page_text = doc[0].get_text("text")

        # Check for arXiv ID pattern: e.g. arXiv:1706.03762v7 or 2410.00037
        arxiv_match = re.search(
            r"arxiv\s*:\s*(\d{4}\.\d{4,5})(?:v(\d+))?",
            first_page_text,
            re.IGNORECASE,
        )
        if arxiv_match:
            arxiv_id = arxiv_match.group(1)
            if arxiv_match.group(2):
                version = int(arxiv_match.group(2))

        # If title wasn't in metadata, derive from first prominent lines of page 1
        if not title:
            lines = [
                line.strip()
                for line in first_page_text.splitlines()
                if line.strip() and not line.strip().lower().startswith("arxiv:")
            ]
            if lines:
                # Take first 1 or 2 lines as title
                candidate = lines[0]
                if len(candidate) < 25 and len(lines) > 1 and len(lines[1]) < 80:
                    candidate = f"{candidate} {lines[1]}"
                if len(candidate) > 4:
                    title = candidate

    # Fallback title from filename
    if not title:
        stem = Path(filename).stem
        title = stem.replace("_", " ").replace("-", " ").title()

    return title, arxiv_id, version


def validate_pdf_bytes(file_bytes: bytes, filename: str) -> fitz.Document:
    """Perform thorough validation on raw PDF bytes."""
    if not filename.lower().endswith(".pdf"):
        raise DocumentValidationError(
            f"Invalid file extension for {filename!r}. Only .pdf documents are supported."
        )

    if len(file_bytes) == 0:
        raise DocumentValidationError("Uploaded file is empty (0 bytes).")

    if len(file_bytes) > MAX_FILE_SIZE:
        raise DocumentValidationError(
            f"File size ({len(file_bytes)} bytes) exceeds the 50MB limit."
        )

    # Check PDF magic bytes (%PDF-)
    if not file_bytes.startswith(b"%PDF-"):
        raise DocumentValidationError(
            "File does not have a valid PDF header (%PDF-). It may be corrupted or not a real PDF."
        )

    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise DocumentValidationError(
            f"Could not parse PDF document: {exc}"
        ) from exc

    if doc.is_encrypted or doc.needs_pass:
        doc.close()
        raise DocumentValidationError(
            "Encrypted or password-protected PDF files cannot be processed."
        )

    if doc.page_count < 1:
        doc.close()
        raise DocumentValidationError("The PDF file contains no pages.")

    return doc


def load_json_data(path: Path) -> dict[str, Any]:
    """Safely load JSON from file, or return empty structure."""
    if not path.exists():
        return {}
    try:
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw)
    except Exception as exc:
        raise DocumentProcessingError(f"Failed to read JSON database from {path}: {exc}") from exc


def save_json_atomic(path: Path, data: Any) -> None:
    """Write data to a JSON file atomically using a temporary file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(".tmp")
    try:
        temp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        # On Windows, replace may fail if destination exists and is open, so remove first if needed
        if os.name == "nt" and path.exists():
            try:
                path.unlink()
            except OSError:
                pass
        temp_path.replace(path)
    except Exception as exc:
        if temp_path.exists():
            temp_path.unlink()
        raise DocumentProcessingError(f"Failed to save JSON to {path}: {exc}") from exc


def process_uploaded_pdf(
    file_bytes: bytes,
    original_filename: str,
    project_root: Path,
    chunk_config: ChunkingConfig | None = None,
    allowed_paper_ids: set[str] | None = None,
    allowed_arxiv_ids: set[str] | None = None,
) -> ProcessingResult:
    """Validate, persist, extract, and chunk an uploaded PDF file."""
    original_filename = Path(original_filename.replace("\\", "/")).name
    if not original_filename:
        original_filename = "uploaded_paper.pdf"

    papers_dir = project_root / "papers"
    data_dir = project_root / "data"
    extracted_pages_path = data_dir / "extracted_pages.json"
    chunks_path = data_dir / "chunks.json"

    papers_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    # 1. Validate PDF
    doc = validate_pdf_bytes(file_bytes, original_filename)
    try:
        title, arxiv_id, version = extract_title_and_arxiv(doc, original_filename)
    finally:
        doc.close()

    # 2. Generate paper_id
    stem = Path(original_filename).stem
    paper_id = sanitize_identifier(stem)
    if not paper_id:
        paper_id = f"doc_{arxiv_id.replace('.', '_')}"

    allowed_ids = {
        value.lower()
        for value in (allowed_paper_ids or set()) | (allowed_arxiv_ids or set())
        if value
    }
    if allowed_ids:
        candidates = {
            paper_id.lower(),
            arxiv_id.lower(),
            f"{arxiv_id}v{version}".lower(),
        }
        if not candidates & allowed_ids:
            raise DocumentValidationError(
                "This paper is not part of the approved three-paper evidence "
                "corpus. Only attention_is_all_you_need_v7, moshi_v1, and "
                "dynamic_chunking_v2 may be used as answer evidence."
            )

    # 3. Check for duplicates in extracted_pages.json
    extracted_db = load_json_data(extracted_pages_path)
    existing_papers: list[dict[str, Any]] = extracted_db.get("papers", [])

    for p in existing_papers:
        if p.get("paper_id") == paper_id or p.get("filename") == original_filename:
            # Paper already indexed
            chunks_db = load_json_data(chunks_path)
            existing_chunks = [
                c for c in chunks_db.get("chunks", [])
                if c.get("paper_id") == p.get("paper_id")
            ]
            return ProcessingResult(
                paper_id=p["paper_id"],
                title=p.get("title", title),
                filename=p.get("filename", original_filename),
                arxiv_id=p.get("arxiv_id", arxiv_id),
                version=p.get("version", version),
                page_count=p.get("page_count", len(p.get("pages", []))),
                non_empty_page_count=p.get("non_empty_page_count", len(p.get("pages", []))),
                chunk_count=len(existing_chunks),
                chunks=[Chunk.from_dict(c) for c in existing_chunks],
                is_duplicate=True,
                status="duplicate",
                message="This paper is already processed and indexed in the corpus.",
            )

    # 4. Save PDF to papers/ directory
    pdf_destination = papers_dir / original_filename
    if not pdf_destination.exists():
        pdf_destination.write_bytes(file_bytes)

    # 5. Extract pages using existing pdf_extractor
    meta = PaperMetadata(
        paper_id=paper_id,
        title=title,
        arxiv_id=arxiv_id,
        version=version,
        filename=original_filename,
    )

    extracted_paper = extract_pdf(pdf_destination, meta)
    paper_dict = extracted_paper.to_dict()

    # 6. Chunk paper using existing chunker
    new_chunks = chunk_paper(paper_dict, config=chunk_config or ChunkingConfig())

    # 7. Atomic persistence to data/extracted_pages.json
    existing_papers.append(paper_dict)
    save_json_atomic(extracted_pages_path, {"papers": existing_papers})

    # 8. Atomic persistence to data/chunks.json
    chunks_db = load_json_data(chunks_path)
    existing_chunks_list: list[dict[str, Any]] = chunks_db.get("chunks", [])
    for chunk in new_chunks:
        existing_chunks_list.append(chunk.to_dict())
    save_json_atomic(chunks_path, {"chunks": existing_chunks_list})

    return ProcessingResult(
        paper_id=paper_id,
        title=title,
        filename=original_filename,
        arxiv_id=arxiv_id,
        version=version,
        page_count=extracted_paper.page_count,
        non_empty_page_count=extracted_paper.non_empty_page_count,
        chunk_count=len(new_chunks),
        chunks=new_chunks,
        is_duplicate=False,
        status="success",
        message="PDF processed and indexed into retrieval corpus successfully.",
    )


def get_all_corpus_documents(project_root: Path) -> list[dict[str, Any]]:
    """Return all indexed papers with real page and chunk counts from data files."""
    data_dir = project_root / "data"
    extracted_pages_path = data_dir / "extracted_pages.json"
    chunks_path = data_dir / "chunks.json"

    extracted_db = load_json_data(extracted_pages_path)
    chunks_db = load_json_data(chunks_path)

    papers: list[dict[str, Any]] = extracted_db.get("papers", [])
    chunks: list[dict[str, Any]] = chunks_db.get("chunks", [])

    # Count chunks per paper
    chunk_counts: dict[str, int] = {}
    for c in chunks:
        pid = c.get("paper_id")
        if pid:
            chunk_counts[pid] = chunk_counts.get(pid, 0) + 1

    results = []
    for p in papers:
        pid = p.get("paper_id", "")
        results.append({
            "paper_id": pid,
            "title": p.get("title", ""),
            "arxiv_id": p.get("arxiv_id", ""),
            "version": p.get("version", 1),
            "filename": p.get("filename", ""),
            "page_count": p.get("page_count", len(p.get("pages", []))),
            "non_empty_page_count": p.get("non_empty_page_count", 0),
            "chunk_count": chunk_counts.get(pid, 0),
            "total_characters": p.get("total_characters", 0),
            "status": "indexed",
        })

    return results
