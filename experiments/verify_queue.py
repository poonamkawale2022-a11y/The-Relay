"""Verify admission queue and concurrency behaviour with an in-process server.

Each invocation starts a fresh Relay server in a background thread, applies an
explicit stand-in configuration, sends one controlled burst, samples
`/ops/summary` while the burst is in flight, and saves the observed request
outcomes and peak queue state. No measurements are synthesized.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import statistics
import sys
import threading
import time

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SCENARIOS = {
    "five": {
        "requests": 5,
        "concurrency": 5,
        "delay": 0.25,
    },
    "ten": {
        "requests": 10,
        "concurrency": 10,
        "delay": 0.25,
    },
    "burst": {
        "requests": 30,
        "concurrency": 30,
        "delay": 0.5,
    },
    "saturation": {
        "requests": 40,
        "concurrency": 40,
        "delay": 1.5,
    },
}

QUESTION = "What is the main contribution of Attention Is All You Need?"


def percentile(values: list[float], ratio: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(ratio * len(ordered)) - 1))
    return round(ordered[index], 2)


def wait_for_server(server: uvicorn.Server, timeout: float = 30.0) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.started and server.servers:
            return int(server.servers[0].sockets[0].getsockname()[1])
        if server.should_exit:
            raise RuntimeError("Server stopped before it became ready.")
        time.sleep(0.02)
    raise TimeoutError("Server did not become ready.")


async def one_request(
    client: httpx.AsyncClient,
    base_url: str,
    index: int,
) -> dict:
    started = time.perf_counter()
    record = {
        "index": index,
        "http_status": None,
        "request_id": None,
        "business_status": None,
        "error_category": None,
        "queue_wait_ms": None,
        "retry_count": None,
        "provider": None,
        "answer_present": False,
        "latency_ms": None,
        "error": None,
    }
    try:
        response = await client.post(
            f"{base_url}/ask",
            json={"question": QUESTION, "top_k": 5},
            timeout=30.0,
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
            record["queue_wait_ms"] = data.get("queue_wait_ms")
            record["retry_count"] = data.get("retry_count")
            record["provider"] = data.get("provider")
            record["answer_present"] = bool(data.get("answer"))
            record["request_id"] = (
                record["request_id"] or data.get("request_id")
            )
            error = data.get("error")
            if isinstance(error, dict):
                record["error_category"] = error.get("category")
                record["provider"] = (
                    error.get("provider") or record["provider"]
                )
                record["error"] = error.get("message")
            elif (record["http_status"] or 0) >= 400:
                record["error"] = data.get("detail")
    except Exception as exc:  # noqa: BLE001 - recorded as a transport outcome
        record["latency_ms"] = round(
            (time.perf_counter() - started) * 1000, 2
        )
        record["error"] = f"{type(exc).__name__}: {exc}"
    return record


async def run_scenario(base_url: str, scenario: dict) -> dict:
    records: list[dict] = []
    samples: list[dict] = []
    stop_polling = asyncio.Event()

    async with httpx.AsyncClient(
        limits=httpx.Limits(max_connections=64, max_keepalive_connections=32)
    ) as client:
        baseline = (await client.get(f"{base_url}/ops/summary")).json()

        async def poll() -> None:
            while not stop_polling.is_set():
                try:
                    summary = (
                        await client.get(f"{base_url}/ops/summary")
                    ).json()
                    concurrency = summary["concurrency"]["requests"]
                    samples.append(
                        {
                            "active": concurrency["active"],
                            "waiting": concurrency["waiting"],
                        }
                    )
                except Exception:  # noqa: BLE001 - sampling is best effort
                    pass
                await asyncio.sleep(0.05)

        poller = asyncio.create_task(poll())

        async def worker(index: int) -> None:
            records.append(await one_request(client, base_url, index))

        await asyncio.gather(
            *(worker(index) for index in range(scenario["requests"]))
        )
        stop_polling.set()
        await poller

        final = (await client.get(f"{base_url}/ops/summary")).json()
        health = (await client.get(f"{base_url}/health")).json()

    records.sort(key=lambda item: item["index"])
    completed = [r for r in records if r["http_status"] is not None]
    queue_waits = [
        r["queue_wait_ms"]
        for r in completed
        if r["queue_wait_ms"] is not None
    ]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scenario": scenario,
        "baseline_metrics_total": baseline["metrics"]["total_requests"],
        "final_metrics_total": final["metrics"]["total_requests"],
        "final_outcomes": final["metrics"]["outcomes"],
        "final_concurrency": final["concurrency"]["requests"],
        "health_concurrency": health["concurrency"],
        "peak_active": max((s["active"] for s in samples), default=None),
        "peak_waiting": max((s["waiting"] for s in samples), default=None),
        "samples": len(samples),
        "requested": len(records),
        "transport_errors": len(records) - len(completed),
        "http_status_counts": {
            str(code): sum(
                1 for r in completed if r["http_status"] == code
            )
            for code in sorted(
                {r["http_status"] for r in completed if r["http_status"]}
            )
        },
        "outcome_counts": {
            key: sum(
                1
                for r in completed
                if (r["error_category"] or r["business_status"]) == key
            )
            for key in sorted(
                {
                    r["error_category"] or r["business_status"]
                    for r in completed
                    if r["error_category"] or r["business_status"]
                }
            )
        },
        "unique_request_ids": len(
            {r["request_id"] for r in records if r["request_id"]}
        ),
        "missing_request_ids": sum(
            1 for r in records if not r["request_id"]
        ),
        "queue_wait_ms": {
            "count": len(queue_waits),
            "p50": percentile(queue_waits, 0.50),
            "p95": percentile(queue_waits, 0.95),
            "max": round(max(queue_waits), 2) if queue_waits else None,
            "mean": round(statistics.fmean(queue_waits), 2)
            if queue_waits
            else None,
        },
        "records": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario", choices=sorted(SCENARIOS), required=True
    )
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    scenario = SCENARIOS[args.scenario]

    os.environ.update(
        {
            "RELAY_PROVIDER": "standin",
            "RELAY_STANDIN_ENABLED": "true",
            "RELAY_ALLOW_STANDIN_FALLBACK": "false",
            "RELAY_STANDIN_MODE": "delayed",
            "RELAY_STANDIN_DELAY_SECONDS": str(scenario["delay"]),
            "RELAY_PROVIDER_MAX_ATTEMPTS": "1",
            "RELAY_CIRCUIT_FAILURE_THRESHOLD": "100",
            "RELAY_REQUEST_TIMEOUT_SECONDS": "30",
            "RELAY_MAX_CONCURRENT_REQUESTS": "4",
            "RELAY_MAX_QUEUE_SIZE": "20",
            "RELAY_QUEUE_TIMEOUT_SECONDS": "5",
        }
    )

    from app.main import app  # noqa: PLC0415

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        log_level="warning",
        lifespan="on",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    try:
        port = wait_for_server(server)
        result = asyncio.run(
            run_scenario(f"http://127.0.0.1:{port}", scenario)
        )
        result["label"] = f"queue_verify_{args.scenario}"
    finally:
        server.should_exit = True
        thread.join(timeout=15)

    output = (
        Path(args.output)
        if args.output
        else ROOT
        / "results"
        / "raw"
        / f"queue_verify_{args.scenario}.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    printable = {
        key: value
        for key, value in result.items()
        if key not in {"records", "samples"}
    }
    print(json.dumps(printable, indent=2))
    print(f"Saved: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
