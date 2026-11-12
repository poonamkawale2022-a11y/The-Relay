import sys
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app import main
from app.pipeline.retrieval import RetrievalResult
from app.tools.retrieval_tool import ApprovedCorpusSearchTool


def _result(paper_id: str, chunk_id: str) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        score=1.0,
        paper_id=paper_id,
        title="Test paper",
        arxiv_id="0000.00000",
        version=1,
        filename="test.pdf",
        page_number=1,
        chunk_index=0,
        text="Evidence text.",
    )


class _FakeRetriever:
    def __init__(self, results):
        self.results = results
        self.calls = []

    def search(self, query, *, top_k=5):
        self.calls.append((query, top_k))
        return self.results


class _EmptyRetriever:
    def search(self, query, *, top_k=5):
        return []


def test_retrieval_tool_filters_to_approved_papers():
    retriever = _FakeRetriever(
        [
            _result("attention_is_all_you_need_v7", "approved"),
            _result("unapproved_paper", "rejected"),
        ]
    )
    tool = ApprovedCorpusSearchTool()

    result = tool.invoke(
        query="transformers",
        top_k=2,
        retriever=retriever,
        approved_paper_ids={"attention_is_all_you_need_v7"},
    )

    assert result.tool_name == "search_approved_papers"
    assert result.arguments == {"query": "transformers", "top_k": 2}
    assert [item.chunk_id for item in result.results] == ["approved"]
    assert retriever.calls == [("transformers", 2)]


def test_ask_pipeline_invokes_registered_retrieval_tool(monkeypatch):
    monkeypatch.setattr(main, "retriever", _EmptyRetriever())
    calls = []
    original_invoke = main.tool_registry.invoke

    def recording_invoke(name, arguments):
        calls.append((name, arguments))
        return original_invoke(name, arguments)

    monkeypatch.setattr(main.tool_registry, "invoke", recording_invoke)

    response = TestClient(main.app).post(
        "/ask",
        json={"question": "What is the main contribution?", "top_k": 3},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "refused"
    assert calls
    assert calls[0][0] == "search_approved_papers"
    assert calls[0][1]["query"] == "What is the main contribution?"
    assert calls[0][1]["top_k"] == 3
