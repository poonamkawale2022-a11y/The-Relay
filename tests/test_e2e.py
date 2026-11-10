
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app import main


@pytest.fixture
def client():
    return TestClient(main.app)


def test_home_endpoint(client):
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["status"] == "running"
    assert response.json()["documentation"] == "/docs"


def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "healthy"
    assert data["total_chunks"] == 210
    assert data["papers_loaded"] > 0


def test_retrieve_endpoint(client):
    response = client.post(
        "/retrieve",
        json={
            "question": "What is the main contribution of Attention Is All You Need?",
            "top_k": 5,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["results_found"] > 0
    assert len(data["results"]) <= 5
    assert data["results"][0]["title"] == "Attention Is All You Need"


def test_retrieve_rejects_empty_question(client):
    response = client.post(
        "/retrieve",
        json={
            "question": "",
            "top_k": 5,
        },
    )

    assert response.status_code == 422


def test_retrieve_rejects_whitespace_question(client):
    response = client.post(
        "/retrieve",
        json={
            "question": "   ",
            "top_k": 5,
        },
    )

    assert response.status_code == 400


def test_retrieve_rejects_invalid_top_k(client):
    response = client.post(
        "/retrieve",
        json={
            "question": "Attention",
            "top_k": 0,
        },
    )

    assert response.status_code == 422


def test_ask_refuses_when_no_evidence(client, monkeypatch):
    class EmptyRetriever:
        def search(self, question, top_k):
            return []

    monkeypatch.setattr(main, "retriever", EmptyRetriever())

    response = client.post(
        "/ask",
        json={
            "question": "A question with no matching evidence",
            "top_k": 5,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "refused"
    assert data["citations"] == []
    assert data["citation_count"] == 0


def test_ask_returns_503_without_groq_key(client, monkeypatch):
    monkeypatch.setattr(
        main,
        "retriever",
        main.BM25Retriever(main.chunks),
    )

    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    response = client.post(
        "/ask",
        json={
            "question": "What is the main contribution of Attention Is All You Need?",
            "top_k": 5,
        },
    )

    assert response.status_code == 503
    assert "Groq API key is missing" in response.json()["detail"]


def test_ask_with_mocked_groq(client, monkeypatch):
    real_results = main.retriever.search(
        "What is the main contribution of Attention Is All You Need?",
        top_k=5,
    )

    class MockRetriever:
        def search(self, question, top_k):
            return real_results[:top_k]

    mock_usage = SimpleNamespace(
        prompt_tokens=100,
        completion_tokens=50,
        total_tokens=150,
    )

    mock_message = SimpleNamespace(
        content="The paper introduces the Transformer architecture [E1, E2]."
    )

    mock_choice = SimpleNamespace(message=mock_message)

    mock_response = SimpleNamespace(
        choices=[mock_choice],
        usage=mock_usage,
    )

    class MockCompletions:
        def create(self, **kwargs):
            return mock_response

    mock_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=MockCompletions()
        )
    )

    class MockGroq:
        def __init__(self, api_key):
            self.chat = mock_client.chat

    monkeypatch.setattr(main, "retriever", MockRetriever())
    monkeypatch.setattr(main, "Groq", MockGroq)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    response = client.post(
        "/ask",
        json={
            "question": "What is the main contribution of Attention Is All You Need?",
            "top_k": 5,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "success"
    assert data["citation_count"] == 2

    assert data["citation_validation"]["valid_evidence_ids"] == [
        "E1",
        "E2",
    ]

    assert data["citation_validation"]["invalid_evidence_ids"] == []
    assert data["citation_validation"]["all_references_valid"] is True

    assert data["usage"]["total_tokens"] == 150


def test_ask_rejects_invalid_request(client):
    response = client.post(
        "/ask",
        json={
            "question": "",
            "top_k": 5,
        },
    )

    assert response.status_code == 422

