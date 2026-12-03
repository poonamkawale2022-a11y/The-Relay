import asyncio
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services.provider_resilience import (
    CircuitBreaker,
    EvidenceItem,
    ProviderConfig,
    ProviderError,
    ProviderManager,
    ProviderRequest,
    StandInProvider,
    classify_exception,
    parse_retry_after,
    retry_delay_seconds,
)
from app.services.runtime import (
    AdmissionController,
    MetricsStore,
    QueueFullError,
    QueueTimeoutError,
)


class FakeHTTPError(Exception):
    def __init__(self, status_code, body="temporary provider failure", headers=None):
        super().__init__(body)
        self.status_code = status_code
        self.body = body
        self.response = SimpleNamespace(
            status_code=status_code,
            headers=headers or {},
        )


class FakeCompletions:
    def __init__(self, failures=0, status_code=503, body="temporary"):
        self.calls = 0
        self.failures = failures
        self.status_code = status_code
        self.body = body

    def create(self, **kwargs):
        self.calls += 1
        if self.calls <= self.failures:
            raise FakeHTTPError(self.status_code, self.body)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Supported answer [E1].")
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=11,
                completion_tokens=7,
                total_tokens=18,
            ),
        )


def make_manager(config, completions):
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=completions)
    )
    return ProviderManager(
        config,
        lambda api_key: client,
        lambda api_key: client,
    )


def make_request():
    return ProviderRequest(
        messages=[{"role": "user", "content": "question"}],
        evidence=[EvidenceItem("E1", "Evidence text.", "Paper")],
        model="test-model",
        max_completion_tokens=64,
    )


def test_retry_after_parses_seconds_and_http_date():
    assert parse_retry_after("2.5") == 2.5
    assert parse_retry_after("bad") is None


def test_retry_delay_uses_retry_after_before_backoff():
    error = ProviderError(
        "limited",
        category="rate_limit",
        retryable=True,
        status_code=429,
        retry_after=4.0,
    )
    config = ProviderConfig(backoff_base_seconds=10, backoff_jitter=0)
    assert retry_delay_seconds(1, error, config) == 4.0


def test_classify_rate_limit_vs_daily_quota():
    rate_limit = classify_exception(FakeHTTPError(429, "too many requests"))
    assert rate_limit.category == "rate_limit"
    assert rate_limit.retryable is True

    quota = classify_exception(
        FakeHTTPError(429, "daily quota exceeded, insufficient_quota")
    )
    assert quota.category == "quota_exhausted"
    assert quota.retryable is False
    assert quota.quota_exhausted is True


def test_classify_server_timeout_and_auth_errors():
    assert classify_exception(FakeHTTPError(503)).category == "server_error"
    assert classify_exception(TimeoutError("timed out")).category == "timeout"
    auth = classify_exception(FakeHTTPError(401, "unauthorized"))
    assert auth.category == "auth"
    assert auth.retryable is False


def test_classify_groq_tpm_rate_limit_with_upgrade_billing_text():
    error = classify_exception(
        FakeHTTPError(
            429,
            {
                "error": {
                    "message": (
                        "Rate limit reached for model `openai/gpt-oss-20b` "
                        "on tokens per minute (TPM): Limit 8000, Used 3335, "
                        "Requested 8543. Please try again in 19.41s. "
                        "Need more tokens? Upgrade to Dev Tier today at "
                        "console.groq.com/settings/billing"
                    ),
                    "type": "tokens",
                    "code": "rate_limit_exceeded",
                }
            },
        )
    )

    assert error.category == "rate_limit"
    assert error.retryable is True
    assert error.quota_exhausted is False
    assert error.limit_scope == "tpm"
    assert error.retry_after == 19.41
    assert error.provider_code == "rate_limit_exceeded"


def test_classify_groq_daily_token_and_request_quotas():
    tokens = classify_exception(
        FakeHTTPError(
            429,
            {
                "error": {
                    "message": (
                        "Rate limit reached on tokens per day (TPD): "
                        "Limit 200000, Used 200000, Requested 6000."
                    ),
                    "type": "tokens",
                    "code": "rate_limit_exceeded",
                }
            },
        )
    )
    requests = classify_exception(
        FakeHTTPError(
            429,
            {
                "error": {
                    "message": (
                        "Rate limit reached on requests per day (RPD): "
                        "Limit 1000, Used 1000."
                    ),
                    "type": "requests",
                    "code": "rate_limit_exceeded",
                }
            },
        )
    )

    assert tokens.category == "quota_exhausted"
    assert tokens.retryable is False
    assert tokens.limit_scope == "tpd"
    assert requests.category == "quota_exhausted"
    assert requests.retryable is False
    assert requests.limit_scope == "rpd"


def test_classify_groq_request_too_large_is_not_a_quota():
    error = classify_exception(
        FakeHTTPError(
            413,
            {
                "error": {
                    "message": (
                        "Request too large for model on tokens per minute "
                        "(TPM): Limit 8000, Requested 8543, please reduce "
                        "your message size and try again. Need more tokens? "
                        "Upgrade to Dev Tier today at "
                        "console.groq.com/settings/billing"
                    ),
                    "type": "tokens",
                    "code": "rate_limit_exceeded",
                }
            },
        )
    )

    assert error.category == "request_too_large"
    assert error.retryable is False
    assert error.quota_exhausted is False
    assert error.limit_scope == "tpm"


def test_rate_limit_errors_do_not_open_circuit_breaker():
    completions = FakeCompletions(
        failures=1,
        status_code=429,
        body=(
            "Rate limit reached on tokens per minute (TPM): "
            "Limit 8000, Used 3335, Requested 6000."
        ),
    )
    manager = make_manager(
        ProviderConfig(
            max_attempts=1,
            circuit_failure_threshold=1,
            backoff_base_seconds=0,
        ),
        completions,
    )

    with pytest.raises(ProviderError) as excinfo:
        manager.generate(make_request(), "test-key")

    assert excinfo.value.category == "rate_limit"
    assert manager.breaker.snapshot()["state"] == "closed"
    assert manager.breaker.snapshot()["failures"] == 0


def test_provider_error_reports_actual_retry_count():
    completions = FakeCompletions(failures=3, status_code=503)
    manager = make_manager(
        ProviderConfig(
            max_attempts=2,
            backoff_base_seconds=0,
            backoff_jitter=0,
        ),
        completions,
    )

    with pytest.raises(ProviderError) as excinfo:
        manager.generate(make_request(), "test-key")

    assert excinfo.value.category == "server_error"
    assert excinfo.value.retry_count == 1
    assert completions.calls == 2


def test_circuit_breaker_opens_and_allows_one_half_open_probe():
    breaker = CircuitBreaker(failure_threshold=2, cooldown_seconds=0.01)
    assert breaker.allow_request() == (True, "closed")
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.allow_request() == (False, "open")

    time.sleep(0.02)
    assert breaker.allow_request() == (True, "half_open")
    assert breaker.allow_request() == (False, "half_open_busy")
    breaker.record_success()
    assert breaker.allow_request() == (True, "closed")


def test_manager_retries_temporary_failures_and_reports_count():
    completions = FakeCompletions(failures=2)
    manager = make_manager(
        ProviderConfig(
            max_attempts=3,
            backoff_base_seconds=0,
            backoff_jitter=0,
        ),
        completions,
    )

    result = manager.generate(make_request(), "test-key")

    assert completions.calls == 3
    assert result.retry_count == 2
    assert result.fallback_used is False
    assert result.usage["total_tokens"] == 18


def test_manager_falls_back_to_standin_when_explicitly_allowed():
    completions = FakeCompletions(failures=1)
    manager = make_manager(
        ProviderConfig(
            max_attempts=1,
            backoff_base_seconds=0,
            standin_enabled=True,
            allow_standin_fallback=True,
        ),
        completions,
    )

    result = manager.generate(make_request(), "test-key")

    assert result.provider == "stand-in"
    assert result.fallback_used is True
    assert result.error_category == "server_error"
    assert "[E1]" in result.answer


def test_manager_does_not_fall_back_without_permission():
    completions = FakeCompletions(failures=1)
    manager = make_manager(
        ProviderConfig(
            max_attempts=1,
            backoff_base_seconds=0,
            standin_enabled=True,
            allow_standin_fallback=False,
        ),
        completions,
    )

    with pytest.raises(ProviderError) as excinfo:
        manager.generate(make_request(), "test-key")

    assert excinfo.value.category == "server_error"
    assert completions.calls == 1


def test_open_circuit_rejects_without_calling_provider():
    completions = FakeCompletions(failures=10)
    manager = make_manager(
        ProviderConfig(
            max_attempts=1,
            backoff_base_seconds=0,
            circuit_failure_threshold=1,
            circuit_cooldown_seconds=60,
        ),
        completions,
    )

    with pytest.raises(ProviderError):
        manager.generate(make_request(), "test-key")
    with pytest.raises(ProviderError) as excinfo:
        manager.generate(make_request(), "test-key")

    assert excinfo.value.category == "circuit_open"
    assert completions.calls == 1


def test_admission_controller_bounds_queue_and_times_out():
    async def scenario():
        controller = AdmissionController(
            max_concurrent=1,
            max_queue=0,
            queue_timeout_seconds=0.05,
        )
        first = await controller.acquire("one")
        assert first.request_id == "one"

        with pytest.raises(QueueFullError):
            await controller.acquire("two")

        await controller.release()

        queued = AdmissionController(
            max_concurrent=1,
            max_queue=1,
            queue_timeout_seconds=0.02,
        )
        ticket = await queued.acquire("three")
        with pytest.raises(QueueTimeoutError):
            await queued.acquire("four")
        await queued.release()
        assert ticket.queue_wait_ms >= 0

    asyncio.run(scenario())


def test_metrics_store_is_bounded_and_summarizes_percentiles():
    store = MetricsStore(max_records=3)
    for index in range(5):
        store.record(
            request_id=str(index),
            endpoint="/ask",
            outcome="success" if index < 4 else "rate_limit",
            provider="groq",
            queue_wait_ms=float(index),
            ttft_ms=float(index * 10),
            total_ms=float(index * 100),
            retry_count=index,
            http_status=200 if index < 4 else 429,
            error_category=None if index < 4 else "rate_limit",
            usage={"total_tokens": 10},
            fallback_used=False,
        )

    summary = store.summary()

    assert summary["total_requests"] == 3
    assert summary["outcomes"]["rate_limit"] == 1
    assert summary["queue_wait_ms"]["p50"] is not None
    assert len(summary["recent"]) <= 3

from fastapi.testclient import TestClient

from app import main


def make_standin_manager():
    return ProviderManager(
        ProviderConfig(primary="standin", standin_mode="normal"),
        lambda api_key: None,
        lambda api_key: None,
    )


def test_ask_endpoint_uses_selected_standin_and_records_metrics(monkeypatch):
    monkeypatch.setattr(main, "provider_manager", make_standin_manager())
    monkeypatch.setattr(main, "provider_config", ProviderConfig(primary="standin"))
    client = TestClient(main.app)

    response = client.post(
        "/ask",
        json={
            "question": "What is the main contribution of Attention Is All You Need?",
            "top_k": 5,
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["provider"] == "stand-in"
    assert data["fallback_used"] is False
    assert data["request_id"]
    assert data["citations"]

    summary = client.get("/ops/summary")
    assert summary.status_code == 200
    assert summary.json()["metrics"]["total_requests"] >= 1


def test_ask_endpoint_falls_back_and_sets_headers(monkeypatch):
    completions = FakeCompletions(failures=1)
    manager = make_manager(
        ProviderConfig(
            max_attempts=1,
            backoff_base_seconds=0,
            standin_enabled=True,
            allow_standin_fallback=True,
        ),
        completions,
    )
    monkeypatch.setattr(main, "provider_manager", manager)
    monkeypatch.setattr(main, "provider_config", manager.config)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    client = TestClient(main.app)

    response = client.post(
        "/ask",
        json={
            "question": "What is the main contribution of Attention Is All You Need?",
            "top_k": 5,
        },
    )

    assert response.status_code == 200
    assert response.headers["X-Relay-Provider"] == "stand-in"
    assert response.headers["X-Relay-Fallback"] == "true"
    assert response.json()["fallback_used"] is True


def test_ask_endpoint_returns_bounded_queue_error(monkeypatch):
    monkeypatch.setattr(main, "provider_manager", make_standin_manager())
    monkeypatch.setattr(main, "provider_config", ProviderConfig(primary="standin"))
    monkeypatch.setattr(
        main,
        "request_admission",
        AdmissionController(
            max_concurrent=0,
            max_queue=0,
            queue_timeout_seconds=0.1,
        ),
    )
    client = TestClient(main.app)

    response = client.post(
        "/ask",
        json={
            "question": "What is the main contribution of Attention Is All You Need?",
            "top_k": 5,
        },
    )

    assert response.status_code == 429
    assert response.json()["error"]["category"] == "queue_full"
    assert "Retry-After" in response.headers


def test_ask_stream_emits_status_tokens_and_completion(monkeypatch):
    monkeypatch.setattr(main, "provider_manager", make_standin_manager())
    monkeypatch.setattr(main, "provider_config", ProviderConfig(primary="standin"))
    client = TestClient(main.app)

    response = client.post(
        "/ask/stream",
        json={
            "question": "What is the main contribution of Attention Is All You Need?",
            "top_k": 5,
        },
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    body = response.text
    assert "event: status" in body
    assert "event: token" in body
    assert "event: complete" in body

    complete_line = [
        line for line in body.splitlines() if line.startswith("data:")
    ][-1]
    payload = json.loads(complete_line.removeprefix("data: "))
    assert payload["provider"] == "stand-in"
    assert payload["answer"]

def test_standin_temporary_failure_recovers_with_retry():
    manager = ProviderManager(
        ProviderConfig(
            primary="standin",
            standin_mode="temporary_failure",
            standin_failure_count=1,
            max_attempts=2,
            backoff_base_seconds=0,
            backoff_jitter=0,
        ),
        lambda api_key: None,
        lambda api_key: None,
    )

    result = manager.generate(make_request(), None)

    assert result.provider == "stand-in"
    assert result.retry_count == 1
    assert "[E1]" in result.answer


def test_standin_rate_limit_budget_allows_then_rejects():
    provider = StandInProvider(
        ProviderConfig(
            standin_mode="rate_limit",
            standin_rate_limit_budget=2,
            standin_rate_limit_window_seconds=60,
        )
    )

    provider._check_failure_mode()
    provider._check_failure_mode()

    with pytest.raises(ProviderError) as excinfo:
        provider._check_failure_mode()

    assert excinfo.value.category == "rate_limit"
    assert excinfo.value.status_code == 429


def test_primary_and_standin_unavailable_returns_single_error():
    completions = FakeCompletions(failures=10)
    manager = make_manager(
        ProviderConfig(
            max_attempts=1,
            backoff_base_seconds=0,
            standin_enabled=True,
            allow_standin_fallback=True,
            standin_mode="unavailable",
        ),
        completions,
    )

    with pytest.raises(ProviderError) as excinfo:
        manager.generate(make_request(), "test-key")

    assert excinfo.value.category == "all_providers_unavailable"
    assert excinfo.value.status_code == 503


def test_retry_after_parses_http_date():
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime

    future = datetime.now(timezone.utc) + timedelta(seconds=120)
    parsed = parse_retry_after(format_datetime(future, usegmt=True))

    assert parsed is not None
    assert 110 <= parsed <= 121


def test_classify_groq_rpm_rate_limit_with_upgrade_billing_text():
    error = classify_exception(
        FakeHTTPError(
            429,
            {
                "error": {
                    "message": (
                        "Rate limit reached for model `openai/gpt-oss-20b` "
                        "on requests per minute (RPM): Limit 30, Used 30. "
                        "Please try again in 2.5s. Need more requests? "
                        "Upgrade to Dev Tier today at "
                        "console.groq.com/settings/billing"
                    ),
                    "type": "requests",
                    "code": "rate_limit_exceeded",
                }
            },
        )
    )

    assert error.category == "rate_limit"
    assert error.retryable is True
    assert error.quota_exhausted is False
    assert error.limit_scope == "rpm"
    assert error.retry_after == 2.5
    assert error.provider_code == "rate_limit_exceeded"


def test_classify_rate_limit_uses_header_retry_after_when_present():
    error = classify_exception(
        FakeHTTPError(
            429,
            "Rate limit reached on tokens per minute (TPM): Limit 8000.",
            headers={"retry-after": "12"},
        )
    )

    assert error.category == "rate_limit"
    assert error.limit_scope == "tpm"
    assert error.retry_after == 12.0


def test_classify_groq_request_too_large_from_429_is_separate():
    error = classify_exception(
        FakeHTTPError(
            429,
            {
                "error": {
                    "message": (
                        "Request too large for model on tokens per minute "
                        "(TPM): Limit 8000, Requested 8543, please reduce "
                        "your message size and try again."
                    ),
                    "type": "tokens",
                    "code": "rate_limit_exceeded",
                }
            },
        )
    )

    assert error.category == "request_too_large"
    assert error.retryable is False
    assert error.quota_exhausted is False
    assert error.limit_scope == "tpm"
    assert error.status_code == 429


def test_transient_tpm_rate_limit_is_retried_and_recovers():
    completions = FakeCompletions(
        failures=1,
        status_code=429,
        body=(
            "Rate limit reached on tokens per minute (TPM): Limit 8000. "
            "Please try again in 0.01s."
        ),
    )
    manager = make_manager(
        ProviderConfig(
            max_attempts=2,
            backoff_base_seconds=0,
            backoff_jitter=0,
        ),
        completions,
    )

    result = manager.generate(make_request(), "test-key")

    assert completions.calls == 2
    assert result.retry_count == 1
    assert result.provider == "groq"


def test_daily_quota_is_not_retried():
    completions = FakeCompletions(
        failures=1,
        status_code=429,
        body=(
            "Rate limit reached on tokens per day (TPD): Limit 200000, "
            "Used 200000."
        ),
    )
    manager = make_manager(
        ProviderConfig(
            max_attempts=3,
            backoff_base_seconds=0,
            backoff_jitter=0,
        ),
        completions,
    )

    with pytest.raises(ProviderError) as excinfo:
        manager.generate(make_request(), "test-key")

    assert excinfo.value.category == "quota_exhausted"
    assert completions.calls == 1


def test_rate_limit_retry_is_bounded_by_max_attempts():
    completions = FakeCompletions(
        failures=10,
        status_code=429,
        body=(
            "Rate limit reached on tokens per minute (TPM): Limit 8000. "
            "Please try again in 0.01s."
        ),
    )
    manager = make_manager(
        ProviderConfig(
            max_attempts=2,
            backoff_base_seconds=0,
            backoff_jitter=0,
        ),
        completions,
    )

    with pytest.raises(ProviderError) as excinfo:
        manager.generate(make_request(), "test-key")

    assert excinfo.value.category == "rate_limit"
    assert excinfo.value.retry_count == 1
    assert completions.calls == 2
