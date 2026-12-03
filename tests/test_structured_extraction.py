import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app import main
from app.services.provider_resilience import ProviderError
from app.services.structured_extraction import (
    StructuredExtractionError,
    parse_structured_response,
    validate_extraction_grounding,
)

ATTENTION_ID = "attention_is_all_you_need_v7"

VALID_EXTRACTION = {
    "paper_title": "Attention Is All You Need",
    "research_problem": (
        "Recurrent and convolutional sequence models limit parallelization."
    ),
    "methodology": (
        "The paper proposes the Transformer, based entirely on attention."
    ),
    "key_contributions": [
        "Introduces the Transformer architecture.",
        "Replaces recurrence with self-attention.",
    ],
    "limitations": [
        "The retrieved evidence does not provide a complete limitations section."
    ],
    "supporting_evidence": [
        {
            "claim": "The Transformer uses attention instead of recurrence.",
            "evidence_id": "E1",
            "source": "Attention Is All You Need",
        }
    ],
}


class MockCompletions:
    def __init__(self, content, finish_reason="stop"):
        self.content = content
        self.finish_reason = finish_reason
        self.calls = 0
        self.last_kwargs = None

    def create(self, **kwargs):
        self.calls += 1
        self.last_kwargs = kwargs
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=self.content),
                    finish_reason=self.finish_reason,
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=120,
                completion_tokens=80,
                total_tokens=200,
            ),
        )


def install_mock_provider(monkeypatch, content, finish_reason="stop"):
    completions = MockCompletions(content, finish_reason=finish_reason)
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=completions)
    )
    monkeypatch.setattr(
        main,
        "create_groq_client",
        lambda api_key: client,
    )
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    return completions


@pytest.fixture
def client():
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def reset_runtime(monkeypatch):
    main.provider_manager.reset()
    main.request_admission.reset()
    monkeypatch.setattr(main, "retriever", main.BM25Retriever(main.chunks))
    yield
    main.provider_manager.reset()
    main.request_admission.reset()


def post_extraction(client, paper_id=ATTENTION_ID, top_k=6):
    return client.post(
        "/extract/structured",
        json={"paper_id": paper_id, "top_k": top_k},
    )


def test_structured_extraction_success_with_valid_json(client, monkeypatch):
    completions = install_mock_provider(
        monkeypatch,
        json.dumps(VALID_EXTRACTION),
    )

    response = post_extraction(client)

    assert response.status_code == 200
    data = response.json()

    assert completions.calls == 1
    assert data["status"] == "success"
    assert data["paper_id"] == ATTENTION_ID
    assert data["extraction"]["paper_title"] == "Attention Is All You Need"
    assert data["extraction"]["supporting_evidence"][0]["evidence_id"] == "E1"
    assert data["extraction"]["supporting_evidence"][0]["source"] == (
        "Attention Is All You Need"
    )
    assert data["metadata"]["evidence_count"] >= 1
    assert "E1" in data["metadata"]["validated_evidence_ids"]
    assert data["metadata"]["provider"] == "groq"
    assert data["metadata"]["usage"]["total_tokens"] == 200
    assert data["evidence"][0]["evidence_id"] == "E1"
    assert data["evidence"][0]["excerpt"]
    assert response.headers["X-Relay-Provider"] == "groq"


def test_structured_extraction_parses_fenced_json(client, monkeypatch):
    install_mock_provider(
        monkeypatch,
        "```json\n" + json.dumps(VALID_EXTRACTION) + "\n```",
    )

    response = post_extraction(client)

    assert response.status_code == 200
    assert response.json()["status"] == "success"


def test_structured_extraction_parses_json_inside_prose(client, monkeypatch):
    install_mock_provider(
        monkeypatch,
        "Here is the structured analysis:\n"
        + json.dumps(VALID_EXTRACTION)
        + "\nEnd of analysis.",
    )

    response = post_extraction(client)

    assert response.status_code == 200
    assert response.json()["status"] == "success"


def test_structured_extraction_default_top_k_is_six():
    request = main.StructuredExtractRequest(paper_id=ATTENTION_ID)
    assert request.top_k == 6


def test_structured_extraction_sends_verified_completion_budget(
    client, monkeypatch
):
    completions = install_mock_provider(
        monkeypatch,
        json.dumps(VALID_EXTRACTION),
    )

    response = post_extraction(client, top_k=6)

    assert response.status_code == 200
    assert completions.last_kwargs["model"] == main.MODEL_NAME
    sent_budget = completions.last_kwargs["max_completion_tokens"]
    assert sent_budget > 2048
    assert (
        main.STRUCTURED_MIN_COMPLETION_TOKENS
        <= sent_budget
        <= main.STRUCTURED_MAX_COMPLETION_TOKENS
    )
    prompt_tokens = main._estimate_message_tokens(
        completions.last_kwargs["messages"]
    )
    assert (
        prompt_tokens + sent_budget
        <= main.STRUCTURED_REQUEST_TOKEN_BUDGET
    )
    assert (
        main.STRUCTURED_REQUEST_TOKEN_BUDGET
        <= main.STRUCTURED_TPM_LIMIT
        - main.STRUCTURED_TOKEN_SAFETY_MARGIN
    )


def test_structured_request_token_budget_trims_large_retrieval():
    title = main._paper_title_for(ATTENTION_ID, main.chunks)
    results = main._retrieve_paper_evidence(
        ATTENTION_ID,
        title,
        10,
        main.retriever,
    )

    request, evidence_map = main._build_structured_request(title, results)
    estimated_prompt_tokens = main._estimate_message_tokens(request.messages)

    assert len(evidence_map) >= 1
    assert len(evidence_map) <= len(results)
    assert request.max_completion_tokens > 2048
    assert (
        estimated_prompt_tokens + request.max_completion_tokens
        <= main.STRUCTURED_REQUEST_TOKEN_BUDGET
    )
    assert (
        estimated_prompt_tokens + request.max_completion_tokens
        <= main.STRUCTURED_TPM_LIMIT
        - main.STRUCTURED_TOKEN_SAFETY_MARGIN
    )


def test_structured_extraction_accepts_long_complete_response_above_old_limit(
    client, monkeypatch
):
    payload = json.loads(json.dumps(VALID_EXTRACTION))
    payload["research_problem"] = "Research problem detail. " * 30
    payload["methodology"] = "Methodology detail. " * 30
    payload["key_contributions"] = [
        f"Contribution {index}: " + "Detailed contribution text. " * 20
        for index in range(1, 7)
    ]
    payload["limitations"] = [
        f"Limitation {index}: " + "Detailed limitation text. " * 20
        for index in range(1, 4)
    ]
    payload["supporting_evidence"] = [
        {
            "claim": (
                f"Claim {index}: " + "Supporting evidence claim detail. " * 20
            ),
            "evidence_id": "E1",
            "source": "Attention Is All You Need",
        }
        for index in range(1, 7)
    ]
    content = json.dumps(payload)
    estimated_completion_tokens = len(content) // 4

    completions = install_mock_provider(
        monkeypatch,
        content,
        finish_reason="stop",
    )

    response = post_extraction(client, top_k=6)

    assert estimated_completion_tokens > 2048
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert len(data["extraction"]["key_contributions"]) == 6
    assert (
        completions.last_kwargs["max_completion_tokens"]
        >= estimated_completion_tokens
    )


def test_structured_extraction_rejects_truncated_model_response(
    client, monkeypatch
):
    completions = install_mock_provider(
        monkeypatch,
        '{"paper_title": "Attention Is All You Need", "research_problem": "',
        finish_reason="length",
    )

    response = post_extraction(client)

    assert response.status_code == 502
    data = response.json()
    assert data["error"]["category"] == "truncated_model_response"
    assert "completion token limit" in data["detail"]
    details = data["error"]["details"][0]
    assert details["finish_reason"] == "length"
    assert details["max_completion_tokens"] > 2048
    assert (
        details["max_completion_tokens"]
        == completions.last_kwargs["max_completion_tokens"]
    )


def test_structured_extraction_rejects_malformed_json(client, monkeypatch):
    install_mock_provider(monkeypatch, "{this is not valid json")

    response = post_extraction(client)

    assert response.status_code == 502
    data = response.json()
    assert data["error"]["category"] == "invalid_model_response"
    assert "malformed JSON" in data["detail"]


def test_structured_extraction_rejects_missing_required_fields(
    client, monkeypatch
):
    payload = dict(VALID_EXTRACTION)
    payload.pop("methodology")
    install_mock_provider(monkeypatch, json.dumps(payload))

    response = post_extraction(client)

    assert response.status_code == 502
    data = response.json()
    assert data["error"]["category"] == "invalid_model_response"
    assert data["error"]["details"]


def test_structured_extraction_rejects_invalid_evidence_ids(
    client, monkeypatch
):
    payload = json.loads(json.dumps(VALID_EXTRACTION))
    payload["supporting_evidence"][0]["evidence_id"] = "E99"
    install_mock_provider(monkeypatch, json.dumps(payload))

    response = post_extraction(client)

    assert response.status_code == 502
    data = response.json()
    assert data["error"]["category"] == "invalid_evidence"
    assert "E99" in data["detail"]
    assert "extraction" not in data


def test_structured_extraction_explicitly_reports_insufficient_evidence(
    client, monkeypatch
):
    class EmptyRetriever:
        def search(self, query, *, top_k=5, **kwargs):
            return []

    monkeypatch.setattr(main, "retriever", EmptyRetriever())
    completions = install_mock_provider(
        monkeypatch,
        json.dumps(VALID_EXTRACTION),
    )

    response = post_extraction(client)

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "insufficient_evidence"
    assert data["extraction"] is None
    assert data["metadata"]["evidence_count"] == 0
    assert completions.calls == 0


def test_structured_extraction_rejects_unsupported_paper(client):
    response = post_extraction(client, paper_id="rag")

    assert response.status_code == 404
    assert "Unknown paper identifier" in response.json()["detail"]


def raise_provider_error(error):
    def _raise(*args, **kwargs):
        raise error

    return _raise


def test_structured_extraction_handles_timeout(client, monkeypatch):
    install_mock_provider(monkeypatch, json.dumps(VALID_EXTRACTION))
    monkeypatch.setattr(
        main.provider_manager,
        "generate",
        raise_provider_error(
            ProviderError(
                "Provider request timed out.",
                category="timeout",
                retryable=False,
                status_code=504,
                provider="groq",
            )
        ),
    )

    response = post_extraction(client)

    assert response.status_code == 504
    assert response.json()["error"]["category"] == "timeout"


def test_structured_extraction_handles_provider_unavailable(
    client, monkeypatch
):
    install_mock_provider(monkeypatch, json.dumps(VALID_EXTRACTION))
    monkeypatch.setattr(
        main.provider_manager,
        "generate",
        raise_provider_error(
            ProviderError(
                "Provider returned a temporary server error.",
                category="server_error",
                retryable=True,
                status_code=503,
                provider="groq",
            )
        ),
    )

    response = post_extraction(client)

    assert response.status_code == 503
    assert response.json()["error"]["category"] == "server_error"


def test_structured_extraction_handles_rate_limit(client, monkeypatch):
    install_mock_provider(monkeypatch, json.dumps(VALID_EXTRACTION))
    monkeypatch.setattr(
        main.provider_manager,
        "generate",
        raise_provider_error(
            ProviderError(
                "Provider rate limit reached.",
                category="rate_limit",
                retryable=True,
                status_code=429,
                retry_after=2.0,
                provider="groq",
            )
        ),
    )

    response = post_extraction(client)

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "2"
    assert response.json()["error"]["category"] == "rate_limit"


def test_structured_extraction_handles_request_too_large(
    client, monkeypatch
):
    install_mock_provider(monkeypatch, json.dumps(VALID_EXTRACTION))
    monkeypatch.setattr(
        main.provider_manager,
        "generate",
        raise_provider_error(
            ProviderError(
                "Provider rejected the request because it exceeds the token-per-minute budget.",
                category="request_too_large",
                retryable=False,
                status_code=413,
                provider="groq",
                limit_scope="tpm",
            )
        ),
    )

    response = post_extraction(client)

    assert response.status_code == 413
    data = response.json()
    assert data["error"]["category"] == "request_too_large"
    assert data["error"]["limit_scope"] == "tpm"


def test_structured_extraction_missing_api_key_returns_503(client, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    response = post_extraction(client)

    assert response.status_code == 503
    assert "Groq API key is missing" in response.json()["detail"]


def test_existing_ask_endpoint_still_works(client, monkeypatch):
    install_mock_provider(
        monkeypatch,
        "The paper proposes the Transformer architecture [E1].",
    )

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
    assert data["citation_count"] >= 1


def test_parse_rejects_non_object_json():
    with pytest.raises(StructuredExtractionError) as exc_info:
        parse_structured_response("[1, 2, 3]")

    assert exc_info.value.category == "invalid_model_response"


def test_validate_grounding_normalizes_source_and_title():
    from app.services.structured_extraction import StructuredResearch

    extraction = StructuredResearch.model_validate(
        {
            **VALID_EXTRACTION,
            "paper_title": "Wrong Title",
            "supporting_evidence": [
                {
                    "claim": "A grounded claim.",
                    "evidence_id": "e1",
                    "source": "Wrong Source",
                }
            ],
        }
    )
    evidence_map = {
        "E1": {
            "chunk_id": "attention:1",
            "title": "Attention Is All You Need",
            "text": "Evidence text.",
        }
    }

    grounded, metadata = validate_extraction_grounding(
        extraction,
        evidence_map,
        "Attention Is All You Need",
    )

    assert grounded.paper_title == "Attention Is All You Need"
    assert grounded.supporting_evidence[0].source == "Attention Is All You Need"
    assert grounded.supporting_evidence[0].evidence_id == "E1"
    assert metadata["source_corrections"] == 1
    assert metadata["title_normalized"] is True


def test_structured_extraction_parses_wrapped_json(client, monkeypatch):
    install_mock_provider(
        monkeypatch,
        json.dumps({"extraction": VALID_EXTRACTION}),
    )

    response = post_extraction(client)

    assert response.status_code == 200
    assert response.json()["status"] == "success"


class FakeRetrievalResult:
    def __init__(self, index, text):
        self.chunk_id = f"chunk-{index}"
        self.paper_id = ATTENTION_ID
        self.title = "Attention Is All You Need"
        self.text = text
        self.page_number = index
        self.score = 1.0
        self.arxiv_id = "1706.03762"
        self.version = "v7"

    def to_dict(self):
        return {
            "chunk_id": self.chunk_id,
            "paper_id": self.paper_id,
            "title": self.title,
            "text": self.text,
            "page_number": self.page_number,
            "score": self.score,
            "arxiv_id": self.arxiv_id,
            "version": self.version,
        }


def test_structured_token_budget_actually_trims_oversized_evidence():
    results = [
        FakeRetrievalResult(index, "evidence " * 1500)
        for index in range(1, 6)
    ]

    fitted = main._fit_structured_results(results[0].title, results)
    request, evidence_map = main._build_structured_request(
        results[0].title, results
    )
    estimated_prompt_tokens = main._estimate_message_tokens(request.messages)

    assert len(fitted) < len(results)
    assert len(evidence_map) < len(results)
    assert (
        estimated_prompt_tokens + request.max_completion_tokens
        <= main.STRUCTURED_REQUEST_TOKEN_BUDGET
    )
