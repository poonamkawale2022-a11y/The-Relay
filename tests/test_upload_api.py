import sys
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app import main
from app.services.chunker import Chunk
from app.services.document_service import ProcessingResult


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def restore_corpus():
    original_chunks = list(main.chunks)
    original_retriever = main.retriever
    yield
    main.chunks[:] = original_chunks
    main.retriever = original_retriever


def make_pdf_bytes() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "Test Paper\n"
        "arXiv:2401.00001v2\n"
        "This is a test abstract and body text for the upload integration.",
        fontsize=12,
    )
    content = document.tobytes()
    document.close()
    return content


def make_processing_result(*, is_duplicate: bool = False) -> ProcessingResult:
    chunk = Chunk(
        chunk_id="uploaded_paper_chunk_0001",
        paper_id="uploaded_paper",
        title="Uploaded Paper",
        arxiv_id="2401.00001",
        version=2,
        filename="uploaded_paper.pdf",
        page_number=1,
        chunk_index=0,
        text="This is a real uploaded paper chunk.",
        token_count=8,
    )

    return ProcessingResult(
        paper_id="uploaded_paper",
        title="Uploaded Paper",
        filename="uploaded_paper.pdf",
        arxiv_id="2401.00001",
        version=2,
        page_count=1,
        non_empty_page_count=1,
        chunk_count=0 if is_duplicate else 1,
        chunks=[] if is_duplicate else [chunk],
        is_duplicate=is_duplicate,
        status="duplicate" if is_duplicate else "success",
        message=(
            "This paper is already processed and indexed in the corpus."
            if is_duplicate
            else "PDF processed and indexed into retrieval corpus successfully."
        ),
    )


def test_upload_rejects_non_pdf_extension(client):
    response = client.post(
        "/upload",
        files={"file": ("notes.txt", b"not a pdf", "text/plain")},
    )

    assert response.status_code == 400
    assert "Only PDF" in response.json()["detail"]


def test_upload_rejects_empty_pdf(client):
    response = client.post(
        "/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )

    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_upload_rejects_invalid_pdf_header(client):
    response = client.post(
        "/upload",
        files={"file": ("broken.pdf", b"not a real pdf", "application/pdf")},
    )

    assert response.status_code == 400
    assert "PDF header" in response.json()["detail"]


def test_upload_enforces_configured_size_limit(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10)

    response = client.post(
        "/upload",
        files={"file": ("large.pdf", b"x" * 11, "application/pdf")},
    )

    assert response.status_code == 413
    assert "maximum allowed size" in response.json()["detail"]


def test_upload_returns_real_metadata_and_extends_corpus(
    client, monkeypatch, restore_corpus
):
    result = make_processing_result()
    monkeypatch.setattr(main, "process_uploaded_pdf", lambda **kwargs: result)

    before_count = len(main.chunks)

    response = client.post(
        "/upload",
        files={
            "file": (
                "uploaded_paper.pdf",
                b"%PDF-1.4 fake upload content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "success"
    assert data["paper_id"] == "uploaded_paper"
    assert data["title"] == "Uploaded Paper"
    assert data["filename"] == "uploaded_paper.pdf"
    assert data["arxiv_id"] == "2401.00001"
    assert data["version"] == 2
    assert data["page_count"] == 1
    assert data["non_empty_page_count"] == 1
    assert data["chunk_count"] == 1
    assert data["is_duplicate"] is False
    assert data["indexed"] is True
    assert data["total_chunks"] == before_count + 1
    assert len(main.chunks) == before_count + 1
    assert main.chunks[-1].paper_id == "uploaded_paper"


def test_valid_pdf_upload_processes_in_temporary_project(
    client, monkeypatch, tmp_path, restore_corpus
):
    monkeypatch.setattr(main, "PROJECT_ROOT", tmp_path)

    before_count = len(main.chunks)

    response = client.post(
        "/upload",
        files={
            "file": (
                "attention_is_all_you_need_v7.pdf",
                make_pdf_bytes(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "success"
    assert data["paper_id"] == "attention_is_all_you_need_v7"
    assert data["arxiv_id"] == "2401.00001"
    assert data["version"] == 2
    assert data["page_count"] == 1
    assert data["non_empty_page_count"] == 1
    assert data["chunk_count"] >= 1
    assert data["indexed"] is True
    assert data["total_chunks"] == before_count + data["chunk_count"]
    assert len(main.chunks) == before_count + data["chunk_count"]

    assert (
        tmp_path / "papers" / "attention_is_all_you_need_v7.pdf"
    ).exists()
    assert (tmp_path / "data" / "chunks.json").exists()
    assert (tmp_path / "data" / "extracted_pages.json").exists()

    retrieve_response = client.post(
        "/retrieve",
        json={"question": "upload integration body text", "top_k": 5},
    )

    assert retrieve_response.status_code == 200
    assert any(
        result["paper_id"] == "attention_is_all_you_need_v7"
        for result in retrieve_response.json()["results"]
    )


def test_upload_rejects_unapproved_paper(
    client, monkeypatch, tmp_path, restore_corpus
):
    monkeypatch.setattr(main, "PROJECT_ROOT", tmp_path)

    response = client.post(
        "/upload",
        files={
            "file": (
                "real_test_paper.pdf",
                make_pdf_bytes(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 400
    assert "approved three-paper evidence corpus" in response.json()["detail"]


def test_duplicate_upload_does_not_extend_corpus(client, monkeypatch, restore_corpus):
    result = make_processing_result(is_duplicate=True)
    monkeypatch.setattr(main, "process_uploaded_pdf", lambda **kwargs: result)

    before_count = len(main.chunks)

    response = client.post(
        "/upload",
        files={
            "file": (
                "uploaded_paper.pdf",
                b"%PDF-1.4 duplicate upload",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["is_duplicate"] is True
    assert data["indexed"] is False
    assert data["total_chunks"] == before_count
    assert len(main.chunks) == before_count


def test_upload_returns_500_when_processing_fails(client, monkeypatch, restore_corpus):
    def fail_processing(**kwargs):
        raise RuntimeError("synthetic processing failure")

    monkeypatch.setattr(main, "process_uploaded_pdf", fail_processing)

    response = client.post(
        "/upload",
        files={
            "file": (
                "uploaded_paper.pdf",
                b"%PDF-1.4 fake upload content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 500
    assert "synthetic processing failure" in response.json()["detail"]


def test_papers_endpoint_returns_real_corpus_shape(client):
    response = client.get("/papers")

    assert response.status_code == 200

    data = response.json()

    assert data["total_papers"] == len(data["papers"])
    assert data["total_papers"] > 0
    assert data["total_chunks"] == len(main.chunks)

    required_fields = {
        "paper_id",
        "title",
        "arxiv_id",
        "version",
        "filename",
        "page_count",
        "non_empty_page_count",
        "chunk_count",
        "total_characters",
        "status",
    }

    for paper in data["papers"]:
        assert required_fields.issubset(paper)
        assert paper["chunk_count"] > 0
