from collections import Counter
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.pipeline.retrieval import BM25Retriever, load_chunks
from app.services.chunker import Chunk


@pytest.fixture(scope="module")
def retriever():
    return BM25Retriever(load_chunks(PROJECT_ROOT / "data" / "chunks.json"))


@pytest.mark.parametrize(
    ("question", "expected_paper_id"),
    [
        (
            "What is the main contribution of Attention Is All You Need?",
            "attention_is_all_you_need_v7",
        ),
        (
            "How does Moshi perform real-time speech dialogue?",
            "moshi_v1",
        ),
        (
            "What is dynamic chunking in hierarchical sequence modeling?",
            "dynamic_chunking_v2",
        ),
    ],
)
def test_question_retrieves_expected_paper(
    retriever, question, expected_paper_id
):
    results = retriever.search(question, top_k=5)

    assert results
    assert results[0].paper_id == expected_paper_id
    assert results[0].score > 0


@pytest.mark.parametrize(
    "question",
    [
        "quantum chromodynamics lattice gauge theory",
        "banana bread recipe",
    ],
)
def test_unrelated_queries_are_suppressed(retriever, question):
    assert retriever.search(question, top_k=5) == []


def test_large_top_k_is_capped_per_paper(retriever):
    results = retriever.search("model", top_k=12, max_per_paper=2)
    counts = Counter(result.paper_id for result in results)

    assert results
    assert all(count <= 2 for count in counts.values())
    assert len(counts) >= 2


def test_near_duplicate_chunks_are_suppressed():
    duplicate_text = (
        "The Transformer uses self-attention to model sequence dependencies "
        "without recurrence."
    )
    chunks = [
        Chunk(
            chunk_id=f"paper-1:p0001:c000{index}",
            paper_id="paper-1",
            title="Attention Is All You Need",
            arxiv_id="1706.03762",
            version=1,
            filename="attention.pdf",
            page_number=1,
            chunk_index=index,
            text=duplicate_text,
            token_count=12,
        )
        for index in range(3)
    ]

    results = BM25Retriever(chunks).search("transformer self-attention", top_k=3)

    assert len(results) == 1
