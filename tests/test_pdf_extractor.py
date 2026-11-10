
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services import pdf_extractor
from app.services.pdf_extractor import (
    ExtractedPage,
    ExtractedPaper,
    InvalidPDFError,
    PaperMetadata,
    PDFFileNotFoundError,
    PDFPageExtractionError,
    extract_pdf,
)


@pytest.fixture
def metadata():
    return PaperMetadata(
        paper_id="relay-paper",
        title="The Relay Research Paper",
        arxiv_id="1234.56789",
        version=1,
        filename="research.pdf",
    )


# --------------------------------------------------
# 1. PAPER METADATA
# --------------------------------------------------

def test_paper_metadata_creation(metadata):
    assert metadata.paper_id == "relay-paper"
    assert metadata.title == "The Relay Research Paper"
    assert metadata.arxiv_id == "1234.56789"
    assert metadata.version == 1
    assert metadata.filename == "research.pdf"


def test_paper_metadata_to_dict(metadata):
    assert metadata.to_dict() == {
        "paper_id": "relay-paper",
        "title": "The Relay Research Paper",
        "arxiv_id": "1234.56789",
        "version": 1,
        "filename": "research.pdf",
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("paper_id", ""),
        ("paper_id", "   "),
        ("title", ""),
        ("title", "   "),
        ("arxiv_id", ""),
        ("arxiv_id", "   "),
    ],
)
def test_metadata_rejects_empty_required_strings(field, value, metadata):
    values = metadata.to_dict()
    values[field] = value

    with pytest.raises(ValueError):
        PaperMetadata(**values)


@pytest.mark.parametrize("version", [0, -1, 1.5, "1", None])
def test_metadata_rejects_invalid_version(version, metadata):
    values = metadata.to_dict()
    values["version"] = version

    with pytest.raises(ValueError):
        PaperMetadata(**values)


@pytest.mark.parametrize(
    "filename",
    ["research.txt", "research", "paper.docx", ""],
)
def test_metadata_rejects_non_pdf_filename(filename, metadata):
    values = metadata.to_dict()
    values["filename"] = filename

    with pytest.raises(ValueError):
        PaperMetadata(**values)


def test_metadata_accepts_uppercase_pdf_extension(metadata):
    values = metadata.to_dict()
    values["filename"] = "RESEARCH.PDF"

    result = PaperMetadata(**values)

    assert result.filename == "RESEARCH.PDF"


# --------------------------------------------------
# 2. EXTRACTED PAGE
# --------------------------------------------------

def test_extracted_page_creation():
    page = ExtractedPage(
        page_number=1,
        text="The Relay extracts research papers.",
    )

    assert page.page_number == 1
    assert page.text == "The Relay extracts research papers."


def test_extracted_page_char_count():
    page = ExtractedPage(
        page_number=1,
        text="Hello Relay",
    )

    assert page.char_count == 11


def test_extracted_page_to_dict():
    page = ExtractedPage(
        page_number=2,
        text="Research paper content",
    )

    assert page.to_dict() == {
        "page_number": 2,
        "char_count": 22,
        "text": "Research paper content",
    }


# --------------------------------------------------
# 3. EXTRACTED PAPER
# --------------------------------------------------

def test_extracted_paper_properties(metadata):
    pages = (
        ExtractedPage(1, "First page"),
        ExtractedPage(2, "Second page"),
        ExtractedPage(3, "   "),
    )

    paper = ExtractedPaper(
        metadata=metadata,
        pages=pages,
    )

    assert paper.page_count == 3
    assert paper.non_empty_page_count == 2
    assert paper.total_characters == (
        len("First page")
        + len("Second page")
        + len("   ")
    )


def test_extracted_paper_to_dict(metadata):
    paper = ExtractedPaper(
        metadata=metadata,
        pages=(
            ExtractedPage(1, "First page"),
            ExtractedPage(2, ""),
        ),
    )

    result = paper.to_dict()

    assert result["paper_id"] == "relay-paper"
    assert result["page_count"] == 2
    assert result["non_empty_page_count"] == 1
    assert result["total_characters"] == 10
    assert len(result["pages"]) == 2
    assert result["pages"][0]["page_number"] == 1
    assert result["pages"][1]["text"] == ""


def test_extracted_paper_with_no_pages(metadata):
    paper = ExtractedPaper(
        metadata=metadata,
        pages=(),
    )

    assert paper.page_count == 0
    assert paper.non_empty_page_count == 0
    assert paper.total_characters == 0


# --------------------------------------------------
# 4. REAL PDF EXTRACTION
# --------------------------------------------------

def create_test_pdf(path, page_texts):
    document = pdf_extractor.fitz.open()

    for text in page_texts:
        page = document.new_page()
        page.insert_text((72, 72), text)

    document.save(path)
    document.close()


def test_extract_pdf_successfully(tmp_path, metadata):
    pdf_path = tmp_path / "research.pdf"

    create_test_pdf(
        pdf_path,
        ["The Relay research paper"],
    )

    result = extract_pdf(pdf_path, metadata)

    assert isinstance(result, ExtractedPaper)
    assert result.metadata == metadata
    assert result.page_count == 1
    assert result.pages[0].page_number == 1
    assert "The Relay research paper" in result.pages[0].text


def test_extract_pdf_multiple_pages(tmp_path, metadata):
    pdf_path = tmp_path / "multiple_pages.pdf"

    create_test_pdf(
        pdf_path,
        [
            "First research page",
            "Second research page",
            "Third research page",
        ],
    )

    result = extract_pdf(pdf_path, metadata)

    assert result.page_count == 3

    assert [
        page.page_number for page in result.pages
    ] == [1, 2, 3]

    assert "First research page" in result.pages[0].text
    assert "Second research page" in result.pages[1].text
    assert "Third research page" in result.pages[2].text


def test_extract_pdf_preserves_original_extracted_text(
    tmp_path,
    metadata,
):
    pdf_path = tmp_path / "preserve_text.pdf"

    create_test_pdf(
        pdf_path,
        ["Original PDF text"],
    )

    document = pdf_extractor.fitz.open(pdf_path)

    try:
        expected_text = document.load_page(0).get_text("text")
    finally:
        document.close()

    result = extract_pdf(pdf_path, metadata)

    assert result.pages[0].text == expected_text


# --------------------------------------------------
# 5. FILE VALIDATION
# --------------------------------------------------

def test_extract_pdf_rejects_missing_file(tmp_path, metadata):
    pdf_path = tmp_path / "missing.pdf"

    with pytest.raises(PDFFileNotFoundError):
        extract_pdf(pdf_path, metadata)


def test_extract_pdf_rejects_directory(tmp_path, metadata):
    directory = tmp_path / "pdf_directory"
    directory.mkdir()

    with pytest.raises(PDFFileNotFoundError):
        extract_pdf(directory, metadata)


def test_extract_pdf_rejects_invalid_pdf(tmp_path, metadata):
    pdf_path = tmp_path / "invalid.pdf"
    pdf_path.write_text(
        "This is not a PDF file",
        encoding="utf-8",
    )

    with pytest.raises(InvalidPDFError):
        extract_pdf(pdf_path, metadata)


# --------------------------------------------------
# 6. MOCK DOCUMENT FOR ERROR HANDLING
# --------------------------------------------------

class FakeDocument:
    def __init__(
        self,
        *,
        needs_pass=False,
        page_count=1,
        pages=None,
    ):
        self.needs_pass = needs_pass
        self.page_count = page_count
        self.pages = pages or {}
        self.closed = False

    def load_page(self, index):
        value = self.pages.get(index)

        if isinstance(value, Exception):
            raise value

        if value is None:
            return FakePage("Mock page text")

        return value

    def close(self):
        self.closed = True


class FakePage:
    def __init__(self, text="Mock page text"):
        self.text = text

    def get_text(self, mode):
        assert mode == "text"
        return self.text


# --------------------------------------------------
# 7. PDF OPENING ERRORS
# --------------------------------------------------

def test_extract_pdf_handles_open_error(
    tmp_path,
    metadata,
    monkeypatch,
):
    pdf_path = tmp_path / "open_error.pdf"
    pdf_path.write_bytes(b"fake PDF")

    def failing_open(path):
        raise RuntimeError("Unable to open document")

    monkeypatch.setattr(
        pdf_extractor.fitz,
        "open",
        failing_open,
    )

    with pytest.raises(InvalidPDFError):
        extract_pdf(pdf_path, metadata)


# --------------------------------------------------
# 8. PASSWORD PROTECTION
# --------------------------------------------------

def test_extract_pdf_rejects_password_protected_pdf(
    tmp_path,
    metadata,
    monkeypatch,
):
    pdf_path = tmp_path / "protected.pdf"
    pdf_path.write_bytes(b"fake PDF")

    document = FakeDocument(needs_pass=True)

    monkeypatch.setattr(
        pdf_extractor.fitz,
        "open",
        lambda path: document,
    )

    with pytest.raises(InvalidPDFError):
        extract_pdf(pdf_path, metadata)

    assert document.closed is True


# --------------------------------------------------
# 9. EMPTY PDF
# --------------------------------------------------

def test_extract_pdf_rejects_document_without_pages(
    tmp_path,
    metadata,
    monkeypatch,
):
    pdf_path = tmp_path / "empty.pdf"
    pdf_path.write_bytes(b"fake PDF")

    document = FakeDocument(page_count=0)

    monkeypatch.setattr(
        pdf_extractor.fitz,
        "open",
        lambda path: document,
    )

    with pytest.raises(InvalidPDFError):
        extract_pdf(pdf_path, metadata)

    assert document.closed is True


# --------------------------------------------------
# 10. PAGE EXTRACTION ERRORS
# --------------------------------------------------

def test_extract_pdf_handles_page_extraction_error(
    tmp_path,
    metadata,
    monkeypatch,
):
    pdf_path = tmp_path / "page_error.pdf"
    pdf_path.write_bytes(b"fake PDF")

    document = FakeDocument(
        pages={
            0: RuntimeError("Page extraction failed"),
        }
    )

    monkeypatch.setattr(
        pdf_extractor.fitz,
        "open",
        lambda path: document,
    )

    with pytest.raises(PDFPageExtractionError):
        extract_pdf(pdf_path, metadata)

    assert document.closed is True


def test_extract_pdf_rejects_non_string_page_text(
    tmp_path,
    metadata,
    monkeypatch,
):
    pdf_path = tmp_path / "non_text.pdf"
    pdf_path.write_bytes(b"fake PDF")

    document = FakeDocument(
        pages={
            0: FakePage(text=123),
        }
    )

    monkeypatch.setattr(
        pdf_extractor.fitz,
        "open",
        lambda path: document,
    )

    with pytest.raises(PDFPageExtractionError):
        extract_pdf(pdf_path, metadata)

    assert document.closed is True


# --------------------------------------------------
# 11. DOCUMENT CLEANUP
# --------------------------------------------------

def test_extract_pdf_closes_document_after_success(
    tmp_path,
    metadata,
    monkeypatch,
):
    pdf_path = tmp_path / "success.pdf"
    pdf_path.write_bytes(b"fake PDF")

    document = FakeDocument()

    monkeypatch.setattr(
        pdf_extractor.fitz,
        "open",
        lambda path: document,
    )

    result = extract_pdf(pdf_path, metadata)

    assert result.page_count == 1
    assert document.closed is True


def test_extract_pdf_closes_document_after_page_error(
    tmp_path,
    metadata,
    monkeypatch,
):
    pdf_path = tmp_path / "failure.pdf"
    pdf_path.write_bytes(b"fake PDF")

    document = FakeDocument(
        pages={
            0: RuntimeError("Unexpected page failure"),
        }
    )

    monkeypatch.setattr(
        pdf_extractor.fitz,
        "open",
        lambda path: document,
    )

    with pytest.raises(PDFPageExtractionError):
        extract_pdf(pdf_path, metadata)

    assert document.closed is True

