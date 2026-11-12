
import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHUNKS_PATH = PROJECT_ROOT / "data" / "chunks.json"
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.main import chunks, extract_citations, prepare_evidence
from app.pipeline.retrieval import (
    BM25Retriever,
    RetrievalError,
    load_chunks,
    normalize_title_phrase,
    tokenize_for_retrieval,
)


@pytest.fixture
def retriever():
    return BM25Retriever(chunks)


@pytest.fixture
def evidence_map():
    item = {
        "chunk_id": "test:p0001:c0000",
        "title": "Test Research Paper",
        "arxiv_id": "1234.5678",
        "version": 1,
        "page_number": 1,
        "filename": "test.pdf",
        "text": "Sample research evidence.",
    }
    return {f"E{i}": item.copy() for i in range(1, 6)}


def test_chunks_are_loaded():
    payload = json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))

    assert len(chunks) == len(payload["chunks"])
    assert len({chunk.paper_id for chunk in chunks}) == 3


def test_tokenization_removes_stopwords():
    tokens = tokenize_for_retrieval(
        "The attention model is very powerful"
    )

    assert "attention" in tokens
    assert "model" in tokens
    assert "the" not in tokens
    assert "is" not in tokens


def test_title_normalization():
    result = normalize_title_phrase(
        "Attention Is All You Need!"
    )

    assert result == "attention is all you need"


def test_bm25_returns_relevant_paper(retriever):
    results = retriever.search(
        "What is the main contribution of the Attention Is All You Need paper?",
        top_k=5,
    )

    assert len(results) == 5
    assert results[0].title == "Attention Is All You Need"
    assert results[0].score > 0


def test_bm25_results_are_ranked(retriever):
    results = retriever.search(
        "Attention Is All You Need",
        top_k=5,
    )

    scores = [result.score for result in results]

    assert scores == sorted(scores, reverse=True)


def test_bm25_respects_top_k(retriever):
    results = retriever.search(
        "transformer attention",
        top_k=3,
    )

    assert len(results) <= 3


def test_bm25_empty_query_returns_empty_list(retriever):
    assert retriever.search("") == []
    assert retriever.search("the and is") == []


def test_bm25_min_score_filter(retriever):
    results = retriever.search(
        "attention",
        top_k=5,
        min_score=1_000_000,
    )

    assert results == []


def test_bm25_rejects_invalid_top_k(retriever):
    with pytest.raises(ValueError):
        retriever.search("attention", top_k=0)

    with pytest.raises(ValueError):
        retriever.search("attention", top_k=True)


def test_bm25_rejects_invalid_parameters():
    with pytest.raises(ValueError):
        BM25Retriever(chunks, k1=-1)

    with pytest.raises(ValueError):
        BM25Retriever(chunks, b=1.5)


def test_load_chunks_rejects_invalid_json(tmp_path):
    file_path = tmp_path / "invalid.json"
    file_path.write_text("{invalid json", encoding="utf-8")

    with pytest.raises(RetrievalError):
        load_chunks(file_path)


def test_load_chunks_rejects_missing_chunks_list(tmp_path):
    file_path = tmp_path / "missing_chunks.json"
    file_path.write_text('{"papers": []}', encoding="utf-8")

    with pytest.raises(RetrievalError):
        load_chunks(file_path)


def test_prepare_evidence_assigns_ids(retriever):
    results = retriever.search(
        "Attention Is All You Need",
        top_k=3,
    )

    context, evidence = prepare_evidence(results)

    assert len(evidence) == 3
    assert list(evidence.keys()) == ["E1", "E2", "E3"]
    assert "[E1]" in context
    assert "[E2]" in context
    assert "[E3]" in context


def test_single_citation(evidence_map):
    citations, invalid = extract_citations(
        "This is supported [E1].",
        evidence_map,
    )

    assert [item["evidence_id"] for item in citations] == ["E1"]
    assert invalid == []


def test_grouped_citations(evidence_map):
    citations, invalid = extract_citations(
        "This is supported [E1, E2, E3].",
        evidence_map,
    )

    assert [
        item["evidence_id"] for item in citations
    ] == ["E1", "E2", "E3"]

    assert invalid == []


def test_citation_range(evidence_map):
    citations, invalid = extract_citations(
        "Evidence supports this [E1-E3].",
        evidence_map,
    )

    assert [
        item["evidence_id"] for item in citations
    ] == ["E1", "E2", "E3"]

    assert invalid == []


def test_cross_bracket_citation_range(evidence_map):
    citations, invalid = extract_citations(
        "Evidence supports this [E1]–[E3].",
        evidence_map,
    )

    assert [
        item["evidence_id"] for item in citations
    ] == ["E1", "E2", "E3"]

    assert invalid == []


def test_unicode_citation_brackets(evidence_map):
    citations, invalid = extract_citations(
        "Evidence supports this 【E1】 and 【E2‑E3】.",
        evidence_map,
    )

    assert [
        item["evidence_id"] for item in citations
    ] == ["E1", "E2", "E3"]

    assert invalid == []


def test_duplicate_citations_are_removed(evidence_map):
    citations, invalid = extract_citations(
        "Evidence [E1, E1, E2, E2].",
        evidence_map,
    )

    assert [
        item["evidence_id"] for item in citations
    ] == ["E1", "E2"]

    assert invalid == []


def test_invalid_citation_is_reported(evidence_map):
    citations, invalid = extract_citations(
        "Evidence [E1, E9].",
        evidence_map,
    )

    assert [item["evidence_id"] for item in citations] == ["E1"]
    assert invalid == ["E9"]


def test_citation_metadata_is_returned(evidence_map):
    citations, invalid = extract_citations(
        "[E1]",
        evidence_map,
    )

    citation = citations[0]

    assert citation["paper"] == "Test Research Paper"
    assert citation["page"] == 1
    assert citation["filename"] == "test.pdf"
    assert citation["arxiv_id"] == "1234.5678"
    assert invalid == []
