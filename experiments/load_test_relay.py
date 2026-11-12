"""Bounded load test client for The Relay.

This script measures actual responses from a running Relay backend. It does
not start a provider or invent measurements. Use it with an explicitly
configured stand-in provider for repeatable resilience checks, or with a real
provider for a modest, rate-limit-respecting smoke test.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx


QUESTIONS = [
    "What is the main contribution of Attention Is All You Need?",
    "How does the transformer use multi-head attention?",
    "What does Moshi provide for full-duplex speech dialogue?",
    "How does dynamic chunking affect retrieval quality?",
    "What evidence do the approved papers provide about chunk boundaries?",
]


def percentile(values: list[float], ratio: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * ratio)))
    return round(ordered[index], 2)


def usage_tokens(usage: dict | None) -> tuple[int | None, int | None]:
    if not isinstance(usage, dict):
        return None, None
    tokens_in = usage.get("prompt_tokens")
    tokens_out = usage.get("completion_tokens")
    return (
        int(tokens_in) if isinstance(tokens_in, (int, float)) else None,
        int(tokens_out) if isinstance(tokens_out, (int, float)) else None,
    )


async def one_request(
    client: httpx.AsyncClient,
    base_url: str,
    index: int,
    timeout: float,
    *,
    scenario: str,
    source: str,
    stream: bool,
) -> dict:
    question = QUESTIONS[index % len(QUESTIONS)]
    started = time.perf_counter()
    record = {
        "index": index,
        "request_id": None,
        "scenario": scenario,
        "source": source,
        "start_time": datetime.now(timezone.utc).isoformat(),
        "question": question,
        "http_status": None,
        "business_status": None,
        "provider": None,
        "fallback_used": None,
        "retry_count": None,
        "queue_wait_ms": None,
        "first_token_ms": None,
        "tokens_in": None,
        "tokens_out": None,
        "error_category": None,
        "answer_present": False,
        "answer_length": 0,
        "latency_ms": None,
        "retry_after_seconds": None,
        "error": None,
    }

    try:
        if stream:
            async with client.stream(
                "POST",
                f"{base_url}/ask/stream",
                json={"question": question, "top_k": 5},
                timeout=timeout,
            ) as response:
                record["http_status"] = response.status_code
                record["request_id"] = response.headers.get(
                    "x-request-id"
                )
                content_type = response.headers.get("content-type", "")
                if "text/event-stream" not in content_type:
                    raw = await response.aread()
                    try:
                        data = json.loads(raw)
                    except ValueError:
                        data = {}
                else:
                    data = {}
                    event_name = None
                    answer_parts: list[str] = []
                    async for line in response.aiter_lines():
                        if line.startswith("event:"):
                            event_name = line[len("event:") :].strip()
                        elif line.startswith("data:"):
                            raw_data = line[len("data:") :].strip()
                            try:
                                payload = json.loads(raw_data)
                            except ValueError:
                                continue
                            if event_name == "status":
                                queue_wait = payload.get(
                                    "queue_wait_ms"
                                )
                                if queue_wait is not None:
                                    record["queue_wait_ms"] = queue_wait
                            elif event_name == "token":
                                if record["first_token_ms"] is None:
                                    record["first_token_ms"] = round(
                                        (
                                            time.perf_counter() - started
                                        )
                                        * 1000,
                                        2,
                                    )
                                answer_parts.append(
                                    payload.get("text", "")
                                )
                            elif event_name == "complete":
                                data = payload
                                if not data.get("answer"):
                                    data["answer"] = "".join(answer_parts)
                            elif event_name == "error":
                                data = {
                                    "status": "error",
                                    "error": payload,
                                }
                    record["answer_present"] = bool(
                        data.get("answer") if isinstance(data, dict) else None
                    )
                    record["answer_length"] = len(
                        data.get("answer") or ""
                    ) if isinstance(data, dict) else 0
        else:
            response = await client.post(
                f"{base_url}/ask",
                json={"question": question, "top_k": 5},
                timeout=timeout,
            )
            record["http_status"] = response.status_code
            record["request_id"] = response.headers.get("x-request-id")
            try:
                data = response.json()
            except ValueError:
                data = {}

        record["latency_ms"] = round(
            (time.perf_counter() - started) * 1000, 2
        )

        if isinstance(data, dict):
            record["business_status"] = data.get("status")
            record["provider"] = data.get("provider")
            record["fallback_used"] = data.get("fallback_used")
            record["retry_count"] = data.get("retry_count")
            if data.get("queue_wait_ms") is not None:
                record["queue_wait_ms"] = data.get("queue_wait_ms")
            if (
                record["first_token_ms"] is None
                and data.get("ttft_ms") is not None
            ):
                record["first_token_ms"] = data.get("ttft_ms")
            tokens_in, tokens_out = usage_tokens(data.get("usage"))
            record["tokens_in"] = tokens_in
            record["tokens_out"] = tokens_out
            record["error_category"] = data.get("error_category")
            record["answer_present"] = bool(data.get("answer"))
            record["answer_length"] = len(data.get("answer") or "")
            if record["request_id"] is None:
                record["request_id"] = data.get("request_id")
            error = data.get("error")
            if isinstance(error, dict):
                record["error_category"] = error.get("category")
                record["provider"] = (
                    error.get("provider") or record["provider"]
                )
                record["error"] = error.get("message")
                retry_after = error.get("retry_after")
                if retry_after is not None:
                    record["retry_after_seconds"] = retry_after
                if error.get("retry_count") is not None:
                    record["retry_count"] = error.get("retry_count")
            elif (record["http_status"] or 0) >= 400:
                record["error"] = data.get("detail")
    except Exception as exc:
        record["latency_ms"] = round(
            (time.perf_counter() - started) * 1000, 2
        )
        record["error"] = f"{type(exc).__name__}: {exc}"

    return record


async def run_load(
    base_url: str,
    request_count: int,
    concurrency: int,
    rate_per_second: float | None,
    timeout: float,
    warmup_requests: int = 2,
    *,
    scenario: str = "run",
    source: str = "stand-in",
    stream: bool = False,
) -> dict:
    limits = httpx.Limits(
        max_connections=max(10, concurrency * 2),
        max_keepalive_connections=max(10, concurrency),
    )
    next_index = 0
    records: list[dict] = []
    lock = asyncio.Lock()
    next_launch = 0.0

    async with httpx.AsyncClient(limits=limits) as client:
        for warmup in range(min(max(0, warmup_requests), request_count)):
            await one_request(
                client,
                base_url,
                warmup,
                timeout,
                scenario=f"{scenario}_warmup",
                source=source,
                stream=stream,
            )

        next_launch = time.perf_counter()

        async def worker() -> None:
            nonlocal next_index, next_launch
            while True:
                async with lock:
                    index = next_index
                    if index >= request_count:
                        return
                    next_index += 1
                    if rate_per_second:
                        launch_at = next_launch
                        next_launch += 1.0 / rate_per_second
                    else:
                        launch_at = 0.0
                if rate_per_second:
                    delay = launch_at - time.perf_counter()
                    if delay > 0:
                        await asyncio.sleep(delay)
                record = await one_request(
                    client,
                    base_url,
                    index,
                    timeout,
                    scenario=scenario,
                    source=source,
                    stream=stream,
                )
                async with lock:
                    records.append(record)

        started = time.perf_counter()
        await asyncio.gather(
            *(worker() for _ in range(max(1, concurrency)))
        )
        wall_seconds = time.perf_counter() - started

    records.sort(key=lambda item: item["index"])
    completed = [
        record
        for record in records
        if record["http_status"] is not None
    ]
    ok = [
        record
        for record in completed
        if 200 <= record["http_status"] < 300
    ]
    useful = [
        record
        for record in ok
        if record["business_status"] in {"success", "refused", "incomplete"}
    ]
    latencies = [
        record["latency_ms"]
        for record in completed
        if record["latency_ms"] is not None
    ]
    queue_waits = [
        record["queue_wait_ms"]
        for record in completed
        if record["queue_wait_ms"] is not None
    ]
    ttfts = [
        record["first_token_ms"]
        for record in completed
        if record["first_token_ms"] is not None
    ]

    def csv_status(record: dict) -> str:
        code = record["http_status"] or 0
        category = record["error_category"]
        status = record["business_status"]
        if code == 429 or category in {"rate_limit", "quota_exhausted"}:
            return "rate_limited"
        if code in {408, 504} or category in {"timeout", "queue_timeout"}:
            return "timeout"
        if code >= 400 or status in {"error", "queue_full"}:
            return "error"
        return "ok"

    summary = {
        "requested": request_count,
        "concurrency": concurrency,
        "rate_per_second": rate_per_second,
        "scenario": scenario,
        "source": source,
        "stream": stream,
        "wall_seconds": round(wall_seconds, 3),
        "throughput_rps": round(len(completed) / wall_seconds, 2)
        if wall_seconds
        else None,
        "http_200": len(ok),
        "useful_answers": len(useful),
        "errors": len(completed) - len(ok),
        "transport_errors": len(records) - len(completed),
        "http_status_counts": dict(
            Counter(
                str(record["http_status"]) for record in completed
            )
        ),
        "business_status_counts": dict(
            Counter(
                str(record["business_status"]) for record in completed
            )
        ),
        "csv_status_counts": dict(
            Counter(csv_status(record) for record in completed)
        ),
        "provider_counts": dict(
            Counter(
                str(record["provider"])
                for record in completed
                if record["provider"]
            )
        ),
        "error_category_counts": dict(
            Counter(
                str(record["error_category"])
                for record in completed
                if record["error_category"]
            )
        ),
        "fallback_count": sum(
            1 for record in completed if record["fallback_used"]
        ),
        "retry_total": sum(
            int(record["retry_count"] or 0) for record in completed
        ),
        "latency_ms": {
            "average": round(statistics.fmean(latencies), 2)
            if latencies
            else None,
            "p50": percentile(latencies, 0.50),
            "p95": percentile(latencies, 0.95),
            "p99": percentile(latencies, 0.99),
            "max": round(max(latencies), 2) if latencies else None,
        },
        "queue_wait_ms": {
            "average": round(statistics.fmean(queue_waits), 2)
            if queue_waits
            else None,
            "p95": percentile(queue_waits, 0.95),
            "max": round(max(queue_waits), 2) if queue_waits else None,
        },
        "first_token_ms": {
            "count": len(ttfts),
            "average": round(statistics.fmean(ttfts), 2)
            if ttfts
            else None,
            "p50": percentile(ttfts, 0.50),
            "p95": percentile(ttfts, 0.95),
            "max": round(max(ttfts), 2) if ttfts else None,
        },
        "tokens_in_total": sum(
            int(record["tokens_in"] or 0) for record in completed
        ),
        "tokens_out_total": sum(
            int(record["tokens_out"] or 0) for record in completed
        ),
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": base_url,
        "summary": summary,
        "records": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url", default="http://127.0.0.1:8000"
    )
    parser.add_argument("--requests", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument(
        "--rate",
        type=float,
        default=None,
        help="Optional sustained launch rate in requests per second.",
    )
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument(
        "--warmup",
        type=int,
        default=2,
        help="Unmeasured warmup requests. Use 0 for first-failure scenarios.",
    )
    parser.add_argument("--label", default="run")
    parser.add_argument(
        "--scenario",
        default=None,
        help="Scenario name recorded in each row. Defaults to --label.",
    )
    parser.add_argument(
        "--source",
        default="stand-in",
        help="Provider source label recorded in each row.",
    )
    parser.add_argument(
        "--stream",
        action="store_true",
        help="Use /ask/stream so first-token latency is measured.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output JSON path. Defaults to results/load_<label>.json.",
    )
    args = parser.parse_args()
    scenario = args.scenario or args.label

    result = asyncio.run(
        run_load(
            args.base_url,
            max(1, args.requests),
            max(1, args.concurrency),
            args.rate,
            args.timeout,
            args.warmup,
            scenario=scenario,
            source=args.source,
            stream=args.stream,
        )
    )
    result["label"] = args.label

    output = (
        Path(args.output)
        if args.output
        else Path("results") / f"load_{args.label}.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(json.dumps(result["summary"], indent=2))
    print(f"Saved: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
