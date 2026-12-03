from __future__ import annotations

import asyncio
from collections import deque
import json
import os
import random
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, AsyncIterator, Callable, Iterator, Sequence


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(maximum, value))


def _env_float(
    name: str, default: float, minimum: float, maximum: float
) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(maximum, value))


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class ProviderConfig:
    primary: str = "groq"
    max_attempts: int = 3
    backoff_base_seconds: float = 0.5
    backoff_max_seconds: float = 8.0
    backoff_jitter: float = 0.25
    circuit_failure_threshold: int = 3
    circuit_cooldown_seconds: float = 30.0
    request_timeout_seconds: float = 120.0
    standin_enabled: bool = False
    allow_standin_fallback: bool = False
    standin_mode: str = "normal"
    standin_delay_seconds: float = 0.0
    standin_slow_delay_seconds: float = 2.0
    standin_failure_count: int = 1
    standin_retry_after_seconds: float = 1.0
    standin_stream_chunks: int = 8
    standin_model: str = "stand-in-relay-v1"
    standin_rate_limit_budget: int = 0
    standin_rate_limit_window_seconds: float = 60.0

    @classmethod
    def from_env(cls) -> "ProviderConfig":
        primary = os.getenv("RELAY_PROVIDER", "groq").strip().lower()
        if primary not in {"groq", "standin"}:
            primary = "groq"
        mode = os.getenv("RELAY_STANDIN_MODE", "normal").strip().lower()
        if mode not in {
            "normal",
            "delayed",
            "temporary_failure",
            "rate_limit",
            "quota_exhausted",
            "refusal",
            "streaming",
            "slow",
            "unavailable",
        }:
            mode = "normal"
        return cls(
            primary=primary,
            max_attempts=_env_int("RELAY_PROVIDER_MAX_ATTEMPTS", 3, 1, 8),
            backoff_base_seconds=_env_float(
                "RELAY_PROVIDER_BACKOFF_BASE_SECONDS", 0.5, 0.0, 30.0
            ),
            backoff_max_seconds=_env_float(
                "RELAY_PROVIDER_BACKOFF_MAX_SECONDS", 8.0, 0.0, 60.0
            ),
            backoff_jitter=_env_float(
                "RELAY_PROVIDER_BACKOFF_JITTER", 0.25, 0.0, 1.0
            ),
            circuit_failure_threshold=_env_int(
                "RELAY_CIRCUIT_FAILURE_THRESHOLD", 3, 1, 20
            ),
            circuit_cooldown_seconds=_env_float(
                "RELAY_CIRCUIT_COOLDOWN_SECONDS", 30.0, 0.0, 600.0
            ),
            request_timeout_seconds=_env_float(
                "RELAY_REQUEST_TIMEOUT_SECONDS", 120.0, 1.0, 300.0
            ),
            standin_enabled=_env_bool("RELAY_STANDIN_ENABLED", False),
            allow_standin_fallback=_env_bool(
                "RELAY_ALLOW_STANDIN_FALLBACK", False
            ),
            standin_mode=mode,
            standin_delay_seconds=_env_float(
                "RELAY_STANDIN_DELAY_SECONDS", 0.0, 0.0, 30.0
            ),
            standin_slow_delay_seconds=_env_float(
                "RELAY_STANDIN_SLOW_DELAY_SECONDS", 2.0, 0.0, 60.0
            ),
            standin_failure_count=_env_int(
                "RELAY_STANDIN_FAILURE_COUNT", 1, 0, 10000
            ),
            standin_retry_after_seconds=_env_float(
                "RELAY_STANDIN_RETRY_AFTER_SECONDS", 1.0, 0.0, 120.0
            ),
            standin_stream_chunks=_env_int(
                "RELAY_STANDIN_STREAM_CHUNKS", 8, 1, 100
            ),
            standin_model=os.getenv(
                "RELAY_STANDIN_MODEL", "stand-in-relay-v1"
            ),
            standin_rate_limit_budget=_env_int(
                "RELAY_STANDIN_RATE_LIMIT_BUDGET", 0, 0, 100000
            ),
            standin_rate_limit_window_seconds=_env_float(
                "RELAY_STANDIN_RATE_LIMIT_WINDOW_SECONDS", 60.0, 0.1, 3600.0
            ),
        )


@dataclass(frozen=True)
class EvidenceItem:
    evidence_id: str
    text: str
    title: str = ""


@dataclass(frozen=True)
class ProviderRequest:
    messages: Sequence[dict[str, str]]
    evidence: Sequence[EvidenceItem]
    model: str
    max_completion_tokens: int


@dataclass
class ProviderResult:
    answer: str
    provider: str
    model: str
    retry_count: int = 0
    fallback_used: bool = False
    http_status: int | None = 200
    error_category: str | None = None
    finish_reason: str | None = None
    ttft_ms: float | None = None
    total_ms: float = 0.0
    usage: dict[str, int | None] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "provider": self.provider,
            "model": self.model,
            "retry_count": self.retry_count,
            "fallback_used": self.fallback_used,
            "http_status": self.http_status,
            "error_category": self.error_category,
            "finish_reason": self.finish_reason,
            "ttft_ms": self.ttft_ms,
            "total_ms": self.total_ms,
            "usage": self.usage,
        }


@dataclass
class ProviderStreamEvent:
    event: str
    data: dict[str, Any]


class ProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        category: str,
        retryable: bool,
        status_code: int | None = None,
        retry_after: float | None = None,
        quota_exhausted: bool = False,
        provider: str | None = None,
        limit_scope: str | None = None,
        provider_code: str | None = None,
        retry_count: int = 0,
    ):
        super().__init__(message)
        self.category = category
        self.retryable = retryable
        self.status_code = status_code
        self.retry_after = retry_after
        self.quota_exhausted = quota_exhausted
        self.provider = provider
        self.limit_scope = limit_scope
        self.provider_code = provider_code
        self.retry_count = retry_count

    def to_dict(self) -> dict[str, Any]:
        return {
            "message": str(self),
            "category": self.category,
            "retryable": self.retryable,
            "status_code": self.status_code,
            "retry_after": self.retry_after,
            "quota_exhausted": self.quota_exhausted,
            "provider": self.provider,
            "limit_scope": self.limit_scope,
            "provider_code": self.provider_code,
            "retry_count": self.retry_count,
        }


def _header_value(headers: Any, name: str) -> str | None:
    if headers is None:
        return None
    try:
        value = headers.get(name)
        if value is not None:
            return str(value)
    except Exception:
        pass
    try:
        for key, value in headers.items():
            if str(key).lower() == name.lower():
                return str(value)
    except Exception:
        pass
    return None


_DURATION_PART_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(h|m|s)",
    flags=re.IGNORECASE,
)
_RETRY_IN_RE = re.compile(
    r"try again in\s+(\d+(?:\.\d+)?\s*[hms](?:\s*\d+(?:\.\d+)?\s*[hms])*)",
    flags=re.IGNORECASE,
)


def parse_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        seconds = float(text)
        return max(0.0, min(300.0, seconds))
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        delta = (parsed - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, min(300.0, delta))
    except Exception:
        return None


def _parse_duration_seconds(value: str) -> float | None:
    total = 0.0
    matched = False
    multipliers = {"h": 3600.0, "m": 60.0, "s": 1.0}
    for amount, unit in _DURATION_PART_RE.findall(value):
        matched = True
        total += float(amount) * multipliers[unit.lower()]
    if not matched:
        return None
    return max(0.0, min(300.0, total))


def _body_retry_after(body_text: str) -> float | None:
    match = _RETRY_IN_RE.search(body_text)
    if not match:
        return None
    return _parse_duration_seconds(match.group(1))


def _error_body_text(error: Exception) -> str:
    body = getattr(error, "body", None)
    if body is None:
        body = getattr(error, "message", None)
    if body is None:
        body = str(error)
    if isinstance(body, (dict, list)):
        try:
            body = json.dumps(body, ensure_ascii=True)
        except Exception:
            body = str(body)
    return str(body)[:2000]


def _provider_error_code(error: Exception) -> str | None:
    body = getattr(error, "body", None)
    if isinstance(body, dict):
        error_body = body.get("error")
        if isinstance(error_body, dict):
            code = error_body.get("code")
            if code is not None:
                return str(code)[:80]
        code = body.get("code")
        if code is not None:
            return str(code)[:80]
    match = re.search(
        r'"code"\s*:\s*"([^"]{1,80})"',
        _error_body_text(error),
        flags=re.IGNORECASE,
    )
    return match.group(1) if match else None


def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


_DAILY_TOKEN_MARKERS = (
    "tokens per day",
    "(tpd)",
    "tokens/day",
    "token quota per day",
)
_DAILY_REQUEST_MARKERS = (
    "requests per day",
    "(rpd)",
    "requests/day",
    "request quota per day",
)
_DAILY_QUOTA_MARKERS = (
    "daily",
    "per day",
    "insufficient_quota",
    "quota exceeded",
    "quota has been exceeded",
)
_MINUTE_TOKEN_MARKERS = (
    "tokens per minute",
    "(tpm)",
    "tokens/minute",
    "token quota per minute",
)
_MINUTE_REQUEST_MARKERS = (
    "requests per minute",
    "(rpm)",
    "requests/minute",
    "request quota per minute",
)
_REQUEST_TOO_LARGE_MARKERS = (
    "request too large",
    "payload too large",
    "content too large",
    "reduce your message size",
)


def classify_exception(error: Exception, provider: str | None = None) -> ProviderError:
    if isinstance(error, ProviderError):
        return error

    response = getattr(error, "response", None)
    status_code = getattr(error, "status_code", None)
    if status_code is None and response is not None:
        status_code = getattr(response, "status_code", None)
    headers = getattr(response, "headers", None)
    header_retry_after = parse_retry_after(_header_value(headers, "retry-after"))
    body_text = _error_body_text(error)
    body_retry_after = _body_retry_after(body_text)
    retry_after = (
        header_retry_after
        if header_retry_after is not None
        else body_retry_after
    )
    lower = body_text.lower()
    name = type(error).__name__.lower()
    provider_code = _provider_error_code(error)

    if status_code == 413 or (
        status_code == 429
        and _contains_any(lower, _REQUEST_TOO_LARGE_MARKERS)
    ):
        return ProviderError(
            (
                "Provider rejected the request because it exceeds the "
                "token-per-minute budget."
            ),
            category="request_too_large",
            retryable=False,
            status_code=status_code,
            retry_after=retry_after,
            provider=provider,
            limit_scope="tpm",
            provider_code=provider_code,
        )

    if status_code == 429:
        if _contains_any(lower, _DAILY_TOKEN_MARKERS):
            return ProviderError(
                "Provider daily token quota is exhausted.",
                category="quota_exhausted",
                retryable=False,
                status_code=status_code,
                retry_after=retry_after,
                quota_exhausted=True,
                provider=provider,
                limit_scope="tpd",
                provider_code=provider_code,
            )
        if _contains_any(lower, _DAILY_REQUEST_MARKERS):
            return ProviderError(
                "Provider daily request quota is exhausted.",
                category="quota_exhausted",
                retryable=False,
                status_code=status_code,
                retry_after=retry_after,
                quota_exhausted=True,
                provider=provider,
                limit_scope="rpd",
                provider_code=provider_code,
            )
        if _contains_any(lower, _DAILY_QUOTA_MARKERS):
            return ProviderError(
                "Provider daily quota is exhausted.",
                category="quota_exhausted",
                retryable=False,
                status_code=status_code,
                retry_after=retry_after,
                quota_exhausted=True,
                provider=provider,
                limit_scope="daily",
                provider_code=provider_code,
            )
        if _contains_any(lower, _MINUTE_TOKEN_MARKERS):
            return ProviderError(
                "Provider tokens-per-minute rate limit reached.",
                category="rate_limit",
                retryable=True,
                status_code=status_code,
                retry_after=retry_after,
                provider=provider,
                limit_scope="tpm",
                provider_code=provider_code,
            )
        if _contains_any(lower, _MINUTE_REQUEST_MARKERS):
            return ProviderError(
                "Provider requests-per-minute rate limit reached.",
                category="rate_limit",
                retryable=True,
                status_code=status_code,
                retry_after=retry_after,
                provider=provider,
                limit_scope="rpm",
                provider_code=provider_code,
            )
        return ProviderError(
            "Provider rate limit reached.",
            category="rate_limit",
            retryable=True,
            status_code=status_code,
            retry_after=retry_after,
            provider=provider,
            provider_code=provider_code,
        )

    if status_code in {401, 403}:
        return ProviderError(
            "Provider authentication or permission error.",
            category="auth",
            retryable=False,
            status_code=status_code,
            retry_after=retry_after,
            provider=provider,
            provider_code=provider_code,
        )

    if status_code in {400, 404, 409, 422}:
        return ProviderError(
            "Provider rejected the request.",
            category="invalid_request",
            retryable=False,
            status_code=status_code,
            retry_after=retry_after,
            provider=provider,
            provider_code=provider_code,
        )

    if status_code in {498, 499}:
        return ProviderError(
            "Provider capacity is temporarily unavailable.",
            category="server_error",
            retryable=True,
            status_code=status_code,
            retry_after=retry_after,
            provider=provider,
            provider_code=provider_code,
        )

    if status_code is not None and 500 <= status_code <= 599:
        return ProviderError(
            "Provider returned a temporary server error.",
            category="server_error",
            retryable=True,
            status_code=status_code,
            retry_after=retry_after,
            provider=provider,
            provider_code=provider_code,
        )

    if status_code == 408 or "timeout" in name or "timed out" in lower:
        return ProviderError(
            "Provider request timed out.",
            category="timeout",
            retryable=True,
            status_code=status_code or 504,
            retry_after=retry_after,
            provider=provider,
            provider_code=provider_code,
        )

    if (
        "connection" in name
        or "connect" in lower
        or "network" in lower
        or "temporarily unavailable" in lower
    ):
        return ProviderError(
            "Provider connection failed.",
            category="connection",
            retryable=True,
            status_code=status_code or 503,
            retry_after=retry_after,
            provider=provider,
            provider_code=provider_code,
        )

    return ProviderError(
        "Provider request failed.",
        category="unknown",
        retryable=False,
        status_code=status_code,
        retry_after=retry_after,
        provider=provider,
        provider_code=provider_code,
    )


def retry_delay_seconds(
    attempt: int,
    error: ProviderError,
    config: ProviderConfig,
) -> float:
    if error.retry_after is not None:
        return error.retry_after
    base = config.backoff_base_seconds * (2 ** max(0, attempt - 1))
    capped = min(config.backoff_max_seconds, base)
    jitter = random.uniform(0.0, config.backoff_jitter * capped)
    return min(config.backoff_max_seconds, capped + jitter)


class CircuitBreaker:
    def __init__(self, failure_threshold: int, cooldown_seconds: float):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._lock = threading.Lock()
        self._state = "closed"
        self._failures = 0
        self._opened_at = 0.0
        self._half_open_in_flight = False

    def allow_request(self) -> tuple[bool, str]:
        with self._lock:
            now = time.monotonic()
            if self._state == "open":
                if now - self._opened_at >= self.cooldown_seconds:
                    self._state = "half_open"
                    self._half_open_in_flight = True
                    return True, "half_open"
                return False, "open"
            if self._state == "half_open":
                if not self._half_open_in_flight:
                    self._half_open_in_flight = True
                    return True, "half_open"
                return False, "half_open_busy"
            return True, "closed"

    def record_success(self) -> None:
        with self._lock:
            self._state = "closed"
            self._failures = 0
            self._half_open_in_flight = False

    def record_failure(self) -> None:
        with self._lock:
            now = time.monotonic()
            if self._state == "half_open":
                self._state = "open"
                self._opened_at = now
                self._half_open_in_flight = False
                return
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._state = "open"
                self._opened_at = now

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            remaining = 0.0
            if self._state == "open":
                remaining = max(
                    0.0,
                    self.cooldown_seconds
                    - (time.monotonic() - self._opened_at),
                )
            return {
                "state": self._state,
                "failures": self._failures,
                "failure_threshold": self.failure_threshold,
                "cooldown_seconds": self.cooldown_seconds,
                "cooldown_remaining_seconds": round(remaining, 3),
                "half_open_in_flight": self._half_open_in_flight,
            }

    def reset(self) -> None:
        with self._lock:
            self._state = "closed"
            self._failures = 0
            self._opened_at = 0.0
            self._half_open_in_flight = False


class StandInProvider:
    def __init__(self, config: ProviderConfig):
        self.config = config
        self._lock = threading.Lock()
        self._failure_remaining = config.standin_failure_count
        self._rate_limit_events: deque[float] = deque()

    def reset(self) -> None:
        with self._lock:
            self._failure_remaining = self.config.standin_failure_count
            self._rate_limit_events.clear()

    def _check_rate_limit_budget(self) -> None:
        budget = self.config.standin_rate_limit_budget
        if budget <= 0:
            raise ProviderError(
                "Stand-in provider rate limit reached.",
                category="rate_limit",
                retryable=True,
                status_code=429,
                retry_after=self.config.standin_retry_after_seconds,
                provider="stand-in",
            )

        window = self.config.standin_rate_limit_window_seconds
        now = time.monotonic()
        with self._lock:
            while (
                self._rate_limit_events
                and now - self._rate_limit_events[0] >= window
            ):
                self._rate_limit_events.popleft()
            if len(self._rate_limit_events) >= budget:
                retry_after = max(
                    0.0,
                    window - (now - self._rate_limit_events[0]),
                )
                raise ProviderError(
                    "Stand-in provider rate limit reached.",
                    category="rate_limit",
                    retryable=True,
                    status_code=429,
                    retry_after=round(retry_after, 3),
                    provider="stand-in",
                )
            self._rate_limit_events.append(now)

    def _check_failure_mode(self) -> None:
        mode = self.config.standin_mode
        if mode == "rate_limit":
            self._check_rate_limit_budget()
        if mode == "quota_exhausted":
            raise ProviderError(
                "Stand-in provider daily quota is exhausted.",
                category="quota_exhausted",
                retryable=False,
                status_code=429,
                retry_after=self.config.standin_retry_after_seconds,
                quota_exhausted=True,
                provider="stand-in",
            )
        if mode == "unavailable":
            raise ProviderError(
                "Stand-in provider is unavailable.",
                category="server_error",
                retryable=True,
                status_code=503,
                provider="stand-in",
            )
        if mode == "temporary_failure":
            with self._lock:
                if self._failure_remaining > 0:
                    self._failure_remaining -= 1
                    should_fail = True
                else:
                    should_fail = False
            if should_fail:
                raise ProviderError(
                    "Stand-in provider temporary failure.",
                    category="server_error",
                    retryable=True,
                    status_code=503,
                    provider="stand-in",
                )

    def _delay_seconds(self) -> float:
        if self.config.standin_mode == "delayed":
            return self.config.standin_delay_seconds
        if self.config.standin_mode == "slow":
            return self.config.standin_slow_delay_seconds
        return 0.0

    def _answer(self, request: ProviderRequest) -> str:
        if self.config.standin_mode == "refusal" or not request.evidence:
            return (
                "I cannot answer this question because the supplied "
                "research evidence is insufficient."
            )
        first = request.evidence[0]
        snippet = " ".join(first.text.split())
        if len(snippet) > 260:
            snippet = snippet[:257].rstrip() + "..."
        return (
            f'The supplied evidence states: "{snippet}" '
            f"[{first.evidence_id}]."
        )

    def generate(self, request: ProviderRequest) -> ProviderResult:
        started = time.perf_counter()
        self._check_failure_mode()
        delay = self._delay_seconds()
        if delay > 0:
            time.sleep(delay)
        answer = self._answer(request)
        return ProviderResult(
            answer=answer,
            provider="stand-in",
            model=self.config.standin_model,
            retry_count=0,
            fallback_used=False,
            http_status=200,
            error_category=None,
            ttft_ms=None,
            total_ms=round((time.perf_counter() - started) * 1000, 2),
            usage=None,
        )

    async def stream(
        self, request: ProviderRequest
    ) -> AsyncIterator[ProviderStreamEvent]:
        started = time.perf_counter()
        self._check_failure_mode()
        delay = self._delay_seconds()
        if delay > 0:
            await asyncio.sleep(delay)
        answer = self._answer(request)
        chunks = max(1, self.config.standin_stream_chunks)
        size = max(1, (len(answer) + chunks - 1) // chunks)
        first_token_at: float | None = None
        for index in range(0, len(answer), size):
            text = answer[index : index + size]
            if first_token_at is None:
                first_token_at = time.perf_counter()
            yield ProviderStreamEvent("token", {"text": text})
            if self.config.standin_mode in {"delayed", "slow", "streaming"}:
                await asyncio.sleep(0.01)
        total_ms = round((time.perf_counter() - started) * 1000, 2)
        ttft_ms = (
            round((first_token_at - started) * 1000, 2)
            if first_token_at is not None
            else None
        )
        result = ProviderResult(
            answer=answer,
            provider="stand-in",
            model=self.config.standin_model,
            retry_count=0,
            fallback_used=False,
            http_status=200,
            error_category=None,
            ttft_ms=ttft_ms,
            total_ms=total_ms,
            usage=None,
        )
        yield ProviderStreamEvent("complete", result.to_dict())


class ProviderManager:
    def __init__(
        self,
        config: ProviderConfig,
        sync_client_factory: Callable[[str], Any],
        async_client_factory: Callable[[str], Any],
    ):
        self.config = config
        self.sync_client_factory = sync_client_factory
        self.async_client_factory = async_client_factory
        self.breaker = CircuitBreaker(
            config.circuit_failure_threshold,
            config.circuit_cooldown_seconds,
        )
        self.standin = StandInProvider(config)

    @property
    def primary_provider(self) -> str:
        if self.config.primary == "standin":
            return "stand-in"
        return self.config.primary

    @property
    def can_fallback(self) -> bool:
        return (
            self.config.primary == "groq"
            and self.config.standin_enabled
            and self.config.allow_standin_fallback
        )

    def _fallback_allowed(self, error: ProviderError) -> bool:
        if not self.can_fallback:
            return False
        return error.category not in {"auth", "invalid_request"}

    def _fallback_result(
        self,
        request: ProviderRequest,
        error: ProviderError,
    ) -> ProviderResult:
        try:
            result = self.standin.generate(request)
        except ProviderError as fallback_error:
            raise ProviderError(
                "Primary and stand-in providers are unavailable.",
                category="all_providers_unavailable",
                retryable=False,
                status_code=503,
                provider="stand-in",
            ) from fallback_error
        result.fallback_used = True
        result.error_category = error.category
        return result

    def _call_groq_once(
        self,
        request: ProviderRequest,
        api_key: str,
        attempt: int,
    ) -> ProviderResult:
        started = time.perf_counter()
        client = self.sync_client_factory(api_key)
        response = client.chat.completions.create(
            model=request.model,
            messages=list(request.messages),
            max_completion_tokens=request.max_completion_tokens,
            stream=False,
        )
        choice = response.choices[0]
        answer = choice.message.content or ""
        finish_reason = getattr(choice, "finish_reason", None)
        if not answer.strip():
            raise ProviderError(
                "Provider returned an empty answer.",
                category="empty_response",
                retryable=False,
                status_code=200,
                provider="groq",
            )
        usage = getattr(response, "usage", None)
        usage_dict = None
        if usage is not None:
            usage_dict = {
                "prompt_tokens": getattr(usage, "prompt_tokens", None),
                "completion_tokens": getattr(usage, "completion_tokens", None),
                "total_tokens": getattr(usage, "total_tokens", None),
            }
        return ProviderResult(
            answer=answer.strip(),
            provider="groq",
            model=request.model,
            retry_count=max(0, attempt - 1),
            fallback_used=False,
            http_status=200,
            error_category=None,
            finish_reason=finish_reason,
            ttft_ms=None,
            total_ms=round((time.perf_counter() - started) * 1000, 2),
            usage=usage_dict,
        )

    def generate(
        self,
        request: ProviderRequest,
        api_key: str | None,
        deadline: float | None = None,
    ) -> ProviderResult:
        if self.config.primary == "standin":
            last_error: ProviderError | None = None
            for attempt in range(1, self.config.max_attempts + 1):
                if deadline is not None and time.monotonic() >= deadline:
                    last_error = ProviderError(
                        "Provider request deadline exceeded.",
                        category="timeout",
                        retryable=False,
                        status_code=504,
                        provider="stand-in",
                    )
                    break
                try:
                    result = self.standin.generate(request)
                    result.retry_count = max(0, attempt - 1)
                    return result
                except ProviderError as error:
                    error.retry_count = max(0, attempt - 1)
                    last_error = error
                    if (
                        not error.retryable
                        or attempt >= self.config.max_attempts
                    ):
                        break
                    delay = retry_delay_seconds(
                        attempt, error, self.config
                    )
                    if (
                        deadline is not None
                        and time.monotonic() + delay >= deadline
                    ):
                        break
                    time.sleep(delay)
            if last_error is not None:
                raise last_error
            raise ProviderError(
                "Provider request failed.",
                category="unknown",
                retryable=False,
                status_code=502,
                provider="stand-in",
            )

        allowed, breaker_state = self.breaker.allow_request()
        if not allowed:
            error = ProviderError(
                "Provider circuit breaker is open.",
                category="circuit_open",
                retryable=False,
                status_code=503,
                provider="groq",
            )
            if self._fallback_allowed(error):
                return self._fallback_result(request, error)
            raise error

        last_error: ProviderError | None = None
        for attempt in range(1, self.config.max_attempts + 1):
            if deadline is not None and time.monotonic() >= deadline:
                last_error = ProviderError(
                    "Provider request deadline exceeded.",
                    category="timeout",
                    retryable=False,
                    status_code=504,
                    provider="groq",
                )
                break
            try:
                if not api_key:
                    raise ProviderError(
                        "Groq API key is missing.",
                        category="auth",
                        retryable=False,
                        status_code=503,
                        provider="groq",
                    )
                result = self._call_groq_once(request, api_key, attempt)
                self.breaker.record_success()
                return result
            except Exception as exc:
                error = classify_exception(exc, provider="groq")
                error.retry_count = max(0, attempt - 1)
                last_error = error
                if not error.retryable or attempt >= self.config.max_attempts:
                    break
                delay = retry_delay_seconds(attempt, error, self.config)
                if deadline is not None and time.monotonic() + delay >= deadline:
                    break
                time.sleep(delay)

        if last_error is None:
            last_error = ProviderError(
                "Provider request failed.",
                category="unknown",
                retryable=False,
                status_code=502,
                provider="groq",
            )
        if last_error.category in {"server_error", "timeout", "connection"}:
            self.breaker.record_failure()
        if self._fallback_allowed(last_error):
            return self._fallback_result(request, last_error)
        raise last_error

    async def _stream_groq_once(
        self,
        request: ProviderRequest,
        api_key: str,
        attempt: int,
        started: float,
    ) -> AsyncIterator[ProviderStreamEvent]:
        if not api_key:
            raise ProviderError(
                "Groq API key is missing.",
                category="auth",
                retryable=False,
                status_code=503,
                provider="groq",
            )
        client = self.async_client_factory(api_key)
        stream = await client.chat.completions.create(
            model=request.model,
            messages=list(request.messages),
            max_completion_tokens=request.max_completion_tokens,
            stream=True,
        )
        first_token_at: float | None = None
        parts: list[str] = []
        usage_dict: dict[str, int | None] | None = None
        async for chunk in stream:
            choices = getattr(chunk, "choices", None) or []
            if choices:
                delta = getattr(choices[0], "delta", None)
                text = getattr(delta, "content", None) if delta else None
                if text:
                    if first_token_at is None:
                        first_token_at = time.perf_counter()
                    parts.append(text)
                    yield ProviderStreamEvent("token", {"text": text})
            chunk_usage = getattr(chunk, "usage", None)
            if chunk_usage is not None:
                usage_dict = {
                    "prompt_tokens": getattr(chunk_usage, "prompt_tokens", None),
                    "completion_tokens": getattr(
                        chunk_usage, "completion_tokens", None
                    ),
                    "total_tokens": getattr(chunk_usage, "total_tokens", None),
                }
        answer = "".join(parts).strip()
        if not answer:
            raise ProviderError(
                "Provider returned an empty answer.",
                category="empty_response",
                retryable=False,
                status_code=200,
                provider="groq",
            )
        total_ms = round((time.perf_counter() - started) * 1000, 2)
        ttft_ms = (
            round((first_token_at - started) * 1000, 2)
            if first_token_at is not None
            else None
        )
        result = ProviderResult(
            answer=answer,
            provider="groq",
            model=request.model,
            retry_count=max(0, attempt - 1),
            fallback_used=False,
            http_status=200,
            error_category=None,
            ttft_ms=ttft_ms,
            total_ms=total_ms,
            usage=usage_dict,
        )
        yield ProviderStreamEvent("complete", result.to_dict())

    async def _stream_standin(
        self,
        request: ProviderRequest,
        fallback_used: bool,
        error_category: str | None,
    ) -> AsyncIterator[ProviderStreamEvent]:
        try:
            async for event in self.standin.stream(request):
                if event.event == "complete":
                    event.data["fallback_used"] = fallback_used
                    event.data["error_category"] = error_category
                yield event
        except ProviderError as fallback_error:
            unavailable = ProviderError(
                "Primary and stand-in providers are unavailable.",
                category="all_providers_unavailable",
                retryable=False,
                status_code=503,
                provider="stand-in",
            )
            yield ProviderStreamEvent("error", unavailable.to_dict())

    async def stream(
        self,
        request: ProviderRequest,
        api_key: str | None,
        deadline: float | None = None,
    ) -> AsyncIterator[ProviderStreamEvent]:
        if self.config.primary == "standin":
            last_error: ProviderError | None = None
            for attempt in range(1, self.config.max_attempts + 1):
                if deadline is not None and time.monotonic() >= deadline:
                    last_error = ProviderError(
                        "Provider request deadline exceeded.",
                        category="timeout",
                        retryable=False,
                        status_code=504,
                        provider="stand-in",
                    )
                    break
                token_seen = False
                try:
                    async for event in self.standin.stream(request):
                        if event.event == "token":
                            token_seen = True
                        if event.event == "complete":
                            event.data["retry_count"] = max(0, attempt - 1)
                        yield event
                    return
                except ProviderError as error:
                    last_error = error
                    if (
                        token_seen
                        or not error.retryable
                        or attempt >= self.config.max_attempts
                    ):
                        break
                    delay = retry_delay_seconds(
                        attempt, error, self.config
                    )
                    if (
                        deadline is not None
                        and time.monotonic() + delay >= deadline
                    ):
                        break
                    yield ProviderStreamEvent(
                        "status",
                        {
                            "state": "provider_rate_limited"
                            if error.category == "rate_limit"
                            else "provider_retry",
                            "category": error.category,
                            "retry_in": round(delay, 2),
                            "attempt": attempt,
                            "provider": "stand-in",
                        },
                    )
                    await asyncio.sleep(delay)
            if last_error is not None:
                error_data = last_error.to_dict()
                error_data["retry_count"] = max(0, attempt - 1)
                yield ProviderStreamEvent("error", error_data)
                return
            yield ProviderStreamEvent(
                "error",
                ProviderError(
                    "Provider request failed.",
                    category="unknown",
                    retryable=False,
                    status_code=502,
                    provider="stand-in",
                ).to_dict(),
            )
            return

        allowed, breaker_state = self.breaker.allow_request()
        if not allowed:
            error = ProviderError(
                "Provider circuit breaker is open.",
                category="circuit_open",
                retryable=False,
                status_code=503,
                provider="groq",
            )
            if self._fallback_allowed(error):
                yield ProviderStreamEvent(
                    "status",
                    {
                        "state": "switching_to_standin",
                        "reason": error.category,
                        "provider": "stand-in",
                    },
                )
                async for event in self._stream_standin(
                    request, True, error.category
                ):
                    yield event
                return
            yield ProviderStreamEvent("error", error.to_dict())
            return

        last_error: ProviderError | None = None
        for attempt in range(1, self.config.max_attempts + 1):
            if deadline is not None and time.monotonic() >= deadline:
                last_error = ProviderError(
                    "Provider request deadline exceeded.",
                    category="timeout",
                    retryable=False,
                    status_code=504,
                    provider="groq",
                )
                break
            started = time.perf_counter()
            token_seen = False
            try:
                yield ProviderStreamEvent(
                    "status",
                    {
                        "state": "processing",
                        "provider": "groq",
                        "attempt": attempt,
                    },
                )
                async for event in self._stream_groq_once(
                    request, api_key or "", attempt, started
                ):
                    if event.event == "token":
                        token_seen = True
                    if event.event == "complete":
                        self.breaker.record_success()
                    yield event
                return
            except Exception as exc:
                error = classify_exception(exc, provider="groq")
                error.retry_count = max(0, attempt - 1)
                last_error = error
                if token_seen:
                    if error.category in {
                        "server_error",
                        "timeout",
                        "connection",
                    }:
                        self.breaker.record_failure()
                    yield ProviderStreamEvent("error", error.to_dict())
                    return
                if not error.retryable or attempt >= self.config.max_attempts:
                    break
                delay = retry_delay_seconds(attempt, error, self.config)
                if deadline is not None and time.monotonic() + delay >= deadline:
                    break
                yield ProviderStreamEvent(
                    "status",
                    {
                        "state": "provider_rate_limited"
                        if error.category == "rate_limit"
                        else "provider_retry",
                        "category": error.category,
                        "retry_in": round(delay, 2),
                        "attempt": attempt,
                        "provider": "groq",
                    },
                )
                await asyncio.sleep(delay)

        if last_error is None:
            last_error = ProviderError(
                "Provider request failed.",
                category="unknown",
                retryable=False,
                status_code=502,
                provider="groq",
            )
        if last_error.category in {"server_error", "timeout", "connection"}:
            self.breaker.record_failure()
        if self._fallback_allowed(last_error):
            yield ProviderStreamEvent(
                "status",
                {
                    "state": "switching_to_standin",
                    "reason": last_error.category,
                    "provider": "stand-in",
                },
            )
            async for event in self._stream_standin(
                request, True, last_error.category
            ):
                yield event
            return
        yield ProviderStreamEvent("error", last_error.to_dict())

    def health_snapshot(self) -> dict[str, Any]:
        return {
            "primary_provider": self.primary_provider,
            "standin_enabled": self.config.standin_enabled,
            "allow_standin_fallback": self.config.allow_standin_fallback,
            "standin_mode": self.config.standin_mode,
            "standin_model": self.config.standin_model,
            "circuit_breaker": self.breaker.snapshot(),
            "retry_policy": {
                "max_attempts": self.config.max_attempts,
                "backoff_base_seconds": self.config.backoff_base_seconds,
                "backoff_max_seconds": self.config.backoff_max_seconds,
                "backoff_jitter": self.config.backoff_jitter,
            },
        }

    def reset(self) -> None:
        self.breaker.reset()
        self.standin.reset()
