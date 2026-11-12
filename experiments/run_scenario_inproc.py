"""Run one load scenario against an in-process Relay server.

The server runs in a background thread so the experiment process owns its full
lifecycle. This avoids orphaned development servers and makes each scenario's
environment configuration explicit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import threading
import time

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "experiments"))

from load_test_relay import run_load  # noqa: E402


def wait_for_server(server: uvicorn.Server, timeout: float = 30.0) -> float:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.started and server.servers:
            socket = server.servers[0].sockets[0]
            return int(socket.getsockname()[1])
        if server.should_exit:
            raise RuntimeError("Server stopped before it became ready.")
        time.sleep(0.02)
    raise TimeoutError("Server did not become ready.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, required=True)
    parser.add_argument("--concurrency", type=int, required=True)
    parser.add_argument("--rate", type=float, default=None)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--warmup", type=int, default=0)
    parser.add_argument("--label", required=True)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--source", default="stand-in")
    parser.add_argument("--no-stream", action="store_true")
    parser.add_argument(
        "--env",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Environment override applied before importing the Relay app.",
    )
    args = parser.parse_args()

    for item in args.env:
        key, separator, value = item.partition("=")
        if not separator or not key:
            raise ValueError(f"Invalid --env value: {item!r}")
        os.environ[key] = value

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
        base_url = f"http://127.0.0.1:{port}"
        result = asyncio.run(
            run_load(
                base_url,
                max(1, args.requests),
                max(1, args.concurrency),
                args.rate,
                args.timeout,
                args.warmup,
                scenario=args.scenario,
                source=args.source,
                stream=not args.no_stream,
            )
        )
        result["label"] = args.label
        result["environment"] = {
            item.split("=", 1)[0]: item.split("=", 1)[1]
            for item in args.env
            if "=" in item
        }
    finally:
        server.should_exit = True
        thread.join(timeout=15)

    output = ROOT / "results" / f"load_{args.label}.json"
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
