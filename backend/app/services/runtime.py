from __future__ import annotations

import asyncio
import statistics
import threading
import time
from collections import Counter, deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


class QueueFullError(Exception):
    def __init__(self, message: str, retry_after: float = 1.0):
        super().__init__(message)
        self.retry_after = retry_after


class QueueTimeoutError(Exception):
    def __init__(self, message: str, retry_after: float = 1.0):
        super().__init__(message)
        self.retry_after = retry_after


@dataclass
class AdmissionTicket:
    request_id: str
    queued_at: float
    admitted_at: float
    queue_wait_ms: float


@dataclass
class _LoopAdmissionState:
    semaphore: asyncio.Semaphore
    lock: asyncio.Lock
    waiting: int = 0
    active: int = 0


class AdmissionController:
    def __init__(
        self,
        max_concurrent: int,
        max_queue: int,
        queue_timeout_seconds: float,
    ):
        self.max_concurrent = max_concurrent
        self.max_queue = max_queue
        self.queue_timeout_seconds = queue_timeout_seconds
        self._lock = threading.Lock()
        self._states: dict[asyncio.AbstractEventLoop, _LoopAdmissionState] = {}

    def _get_state(self) -> _LoopAdmissionState:
        loop = asyncio.get_running_loop()
        with self._lock:
            state = self._states.get(loop)
            if state is None:
                state = _LoopAdmissionState(
                    semaphore=asyncio.Semaphore(self.max_concurrent),
                    lock=asyncio.Lock(),
                )
                self._states[loop] = state
            return state

    async def acquire(self, request_id: str) -> AdmissionTicket:
        state = self._get_state()
        async with state.lock:
            if (
                state.active + state.waiting
                >= self.max_concurrent + self.max_queue
            ):
                raise QueueFullError(
                    "Request queue is full. Retry after the current burst."
                )
            state.waiting += 1

        queued_at = time.perf_counter()
        try:
            await asyncio.wait_for(
                state.semaphore.acquire(),
                timeout=self.queue_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            async with state.lock:
                state.waiting = max(0, state.waiting - 1)
            raise QueueTimeoutError(
                "Request waited too long in the queue.",
                retry_after=max(1.0, self.queue_timeout_seconds),
            ) from exc
        except BaseException:
            async with state.lock:
                state.waiting = max(0, state.waiting - 1)
            raise

        async with state.lock:
            state.waiting = max(0, state.waiting - 1)
            state.active += 1

        admitted_at = time.perf_counter()
        return AdmissionTicket(
            request_id=request_id,
            queued_at=queued_at,
            admitted_at=admitted_at,
            queue_wait_ms=round((admitted_at - queued_at) * 1000, 2),
        )

    async def release(self) -> None:
        state = self._get_state()
        async with state.lock:
            state.active = max(0, state.active - 1)
        state.semaphore.release()

    def waiting_snapshot(self) -> dict[str, int]:
        with self._lock:
            states = list(self._states.values())
        return {
            "active": sum(state.active for state in states),
            "waiting": sum(state.waiting for state in states),
            "max_concurrent": self.max_concurrent,
            "max_queue": self.max_queue,
            "queue_timeout_seconds": self.queue_timeout_seconds,
        }

    def snapshot(self) -> dict[str, Any]:
        return self.waiting_snapshot()

    def reset(self) -> None:
        with self._lock:
            self._states.clear()


@dataclass
class RequestRecord:
    request_id: str
    endpoint: str
    outcome: str
    provider: str | None
    queue_wait_ms: float | None
    ttft_ms: float | None
    total_ms: float | None
    retry_count: int
    http_status: int
    error_category: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    fallback_used: bool
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


def _percentiles(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"p50": None, "p95": None, "p99": None}
    ordered = sorted(values)
    if len(ordered) == 1:
        return {"p50": ordered[0], "p95": ordered[0], "p99": ordered[0]}
    quantiles = statistics.quantiles(ordered, n=100, method="inclusive")
    return {
        "p50": round(quantiles[49], 2),
        "p95": round(quantiles[94], 2),
        "p99": round(quantiles[98], 2),
    }


class MetricsStore:
    def __init__(self, max_records: int = 500):
        self.max_records = max_records
        self._records: deque[RequestRecord] = deque(maxlen=max_records)
        self._lock = threading.Lock()

    def record(
        self,
        *,
        request_id: str,
        endpoint: str,
        outcome: str,
        provider: str | None,
        queue_wait_ms: float | None,
        ttft_ms: float | None,
        total_ms: float | None,
        retry_count: int,
        http_status: int,
        error_category: str | None,
        usage: dict[str, int | None] | None,
        fallback_used: bool,
    ) -> RequestRecord:
        usage = usage or {}
        record = RequestRecord(
            request_id=request_id,
            endpoint=endpoint,
            outcome=outcome,
            provider=provider,
            queue_wait_ms=queue_wait_ms,
            ttft_ms=ttft_ms,
            total_ms=total_ms,
            retry_count=retry_count,
            http_status=http_status,
            error_category=error_category,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens"),
            fallback_used=fallback_used,
        )
        with self._lock:
            self._records.append(record)
        return record

    def summary(self) -> dict[str, Any]:
        with self._lock:
            records = list(self._records)
        outcomes = Counter(record.outcome for record in records)
        providers = Counter(
            record.provider for record in records if record.provider
        )
        fallback_count = sum(1 for record in records if record.fallback_used)
        retry_total = sum(record.retry_count for record in records)
        queue_values = [
            record.queue_wait_ms
            for record in records
            if record.queue_wait_ms is not None
        ]
        ttft_values = [
            record.ttft_ms for record in records if record.ttft_ms is not None
        ]
        total_values = [
            record.total_ms for record in records if record.total_ms is not None
        ]
        recent_errors = [
            asdict(record)
            for record in records
            if record.outcome
            not in {"success", "refused", "incomplete"}
        ][-10:]
        return {
            "total_requests": len(records),
            "outcomes": dict(outcomes),
            "providers": dict(providers),
            "fallback_count": fallback_count,
            "retry_total": retry_total,
            "queue_wait_ms": {
                "average": round(statistics.fmean(queue_values), 2)
                if queue_values
                else None,
                **_percentiles(queue_values),
            },
            "ttft_ms": {
                "average": round(statistics.fmean(ttft_values), 2)
                if ttft_values
                else None,
                **_percentiles(ttft_values),
            },
            "total_ms": {
                "average": round(statistics.fmean(total_values), 2)
                if total_values
                else None,
                **_percentiles(total_values),
            },
            "recent_errors": recent_errors,
            "recent": [asdict(record) for record in records[-20:]],
        }

    def reset(self) -> None:
        with self._lock:
            self._records.clear()
