"""Build the assignment results.csv and a compact summary from raw run files."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "results"
RAW_DIR = RESULTS_DIR / "raw"

CSV_COLUMNS = [
    "request_id",
    "scenario",
    "source",
    "start_time",
    "first_token_ms",
    "total_ms",
    "status",
    "retries",
    "tokens_in",
    "tokens_out",
    "retrieval_setting",
    "answer_grade",
]

LOAD_FILES = [
    "load_load_steady.json",
    "load_load_burst.json",
    "load_load_sustained_overload.json",
    "load_load_per_minute_limit_halved.json",
    "load_load_daily_budget_exhausted.json",
    "load_load_retry_attempts_1.json",
    "load_load_retry_attempts_3.json",
]

EVAL_FILES = [
    "retrieval_eval_groq.json",
    "retrieval_eval_groq_configs.json",
    "retrieval_eval_groq_rerank.json",
    "retrieval_eval_standin.json",
    "retrieval_eval_standin_rerank.json",
]

COMMON_QUESTION_IDS = {"A1", "A2", "M1", "D2", "U1"}


def read_json(name: str) -> dict[str, Any]:
    return json.loads((RAW_DIR / name).read_text(encoding="utf-8"))


def source_for(record: dict[str, Any], payload: dict[str, Any]) -> str:
    source = str(record.get("source") or payload.get("provider") or "unknown")
    if source in {"groq", "real"}:
        return "real"
    if source in {"standin", "stand-in"}:
        return "stand-in"
    return "real" if source == "unknown" and payload.get("provider") == "groq" else "stand-in"


def status_for(record: dict[str, Any]) -> str:
    if record.get("business_status") == "success":
        return "ok"
    category = record.get("error_category")
    if category == "rate_limit":
        return "rate_limited"
    if category == "timeout":
        return "timeout"
    return "error"


def grade_for(record: dict[str, Any]) -> str:
    grade = record.get("answer_grade") or ""
    return "wrong" if grade == "incorrect" else grade


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return round(ordered[index], 2)


def number(value: float | None) -> float | None:
    return None if value is None else round(float(value), 2)


def load_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for record in payload["records"]:
        rows.append(
            {
                "request_id": record["request_id"],
                "scenario": record["scenario"],
                "source": source_for(record, payload),
                "start_time": record["start_time"],
                "first_token_ms": number(record.get("first_token_ms")),
                "total_ms": number(record.get("latency_ms")),
                "status": status_for(record),
                "retries": record.get("retry_count") or 0,
                "tokens_in": record.get("tokens_in"),
                "tokens_out": record.get("tokens_out"),
                "retrieval_setting": "bm25_top5_current_chunks",
                "answer_grade": "",
            }
        )
    return rows


def eval_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for record in payload["records"]:
        status = (
            "ok"
            if record.get("csv_status") == "ok"
            else status_for(record)
        )
        rows.append(
            {
                "request_id": record["request_id"],
                "scenario": record["scenario"],
                "source": source_for(record, payload),
                "start_time": record["start_time"],
                "first_token_ms": number(record.get("first_token_ms")),
                "total_ms": number(record.get("total_ms")),
                "status": status,
                "retries": record.get("retry_count") or 0,
                "tokens_in": record.get("tokens_in"),
                "tokens_out": record.get("tokens_out"),
                "retrieval_setting": record["retrieval_setting"],
                "answer_grade": grade_for(record),
            }
        )
    return rows


def summarize_load(payload: dict[str, Any]) -> dict[str, Any]:
    records = payload["records"]
    latencies = [r["latency_ms"] for r in records if r.get("latency_ms") is not None]
    ttfts = [r["first_token_ms"] for r in records if r.get("first_token_ms") is not None]
    queue_waits = [
        r["queue_wait_ms"] for r in records if r.get("queue_wait_ms") is not None
    ]
    statuses: dict[str, int] = {}
    for record in records:
        status = status_for(record)
        statuses[status] = statuses.get(status, 0) + 1
    summary = payload.get("summary", {})
    return {
        "scenario": payload.get("label") or summary.get("scenario"),
        "requested": len(records),
        "wall_seconds": summary.get("wall_seconds"),
        "throughput_rps": summary.get("throughput_rps"),
        "http_200": summary.get("http_200"),
        "status_counts": statuses,
        "error_category_counts": summary.get("error_category_counts", {}),
        "retry_total": summary.get("retry_total", 0),
        "latency_p50_ms": percentile(latencies, 0.5),
        "latency_p95_ms": percentile(latencies, 0.95),
        "latency_max_ms": round(max(latencies), 2) if latencies else None,
        "ttft_count": len(ttfts),
        "ttft_p50_ms": percentile(ttfts, 0.5),
        "ttft_p95_ms": percentile(ttfts, 0.95),
        "queue_wait_p95_ms": percentile(queue_waits, 0.95),
    }


def summarize_records(
    records: list[dict[str, Any]],
    provider: str,
    setting: str,
    scenario: str,
) -> dict[str, Any]:
    answerable = [r for r in records if r["answerable"]]
    unanswerable = [r for r in records if not r["answerable"]]
    tokens = [r["total_tokens"] for r in records if r.get("total_tokens") is not None]
    ttfts = [r["first_token_ms"] for r in records if r.get("first_token_ms") is not None]
    totals = [r["total_ms"] for r in records if r.get("total_ms") is not None]
    provider_totals = [
        r["total_ms"]
        for r in records
        if r.get("provider_called") and r.get("total_ms") is not None
    ]
    retrieval_known = [r for r in answerable if "retrieval_hit" in r]
    retrieval_hits = sum(r.get("retrieval_hit") is True for r in retrieval_known)
    return {
        "provider": provider,
        "scenario": scenario,
        "retrieval_setting": setting,
        "questions": len(records),
        "question_ids": [r["question_id"] for r in records],
        "correct": sum(r["answer_grade"] == "correct" for r in answerable),
        "incorrect": sum(r["answer_grade"] == "incorrect" for r in answerable),
        "answerable": len(answerable),
        "refused_correctly": sum(
            r["answer_grade"] == "refused_correctly" for r in unanswerable
        ),
        "refused_wrongly": sum(
            r["answer_grade"] == "refused_wrongly" for r in unanswerable
        ),
        "unanswerable": len(unanswerable),
        "retrieval_hits": retrieval_hits if retrieval_known else None,
        "retrieval_hit_rate": (
            round(retrieval_hits / len(retrieval_known), 3)
            if retrieval_known
            else None
        ),
        "answers_with_citations": sum(
            (r.get("citation_count") or 0) > 0 for r in records
        ),
        "citation_rate": round(
            sum((r.get("citation_count") or 0) > 0 for r in records) / len(records),
            3,
        ),
        "invalid_citation_records": sum(
            r.get("citation_valid") is False for r in records
        ),
        "provider_calls": sum(bool(r.get("provider_called")) for r in records),
        "provider_errors": sum(
            r.get("business_status") == "error" for r in records
        ),
        "mean_tokens": round(statistics.fmean(tokens), 2) if tokens else None,
        "mean_ttft_ms": round(statistics.fmean(ttfts), 2) if ttfts else None,
        "ttft_p95_ms": percentile(ttfts, 0.95),
        "mean_total_ms": round(statistics.fmean(totals), 2) if totals else None,
        "mean_total_provider_ms": (
            round(statistics.fmean(provider_totals), 2) if provider_totals else None
        ),
        "p95_total_ms": percentile(totals, 0.95),
    }


def provider_name(record: dict[str, Any], payload: dict[str, Any]) -> str:
    provider = record.get("provider") or payload.get("provider") or "unknown"
    return "stand-in" if provider in {"standin", "stand-in"} else provider


def summarize_eval(payload: dict[str, Any]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for record in payload["records"]:
        key = (
            provider_name(record, payload),
            record["retrieval_setting"],
            record["scenario"],
        )
        grouped.setdefault(key, []).append(record)

    return [
        summarize_records(records, provider, setting, scenario)
        for (provider, setting, scenario), records in grouped.items()
    ]


def summarize_common_subset(
    payload: dict[str, Any],
    question_ids: set[str],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for record in payload["records"]:
        if record["question_id"] not in question_ids:
            continue
        key = (
            provider_name(record, payload),
            record["retrieval_setting"],
            record["scenario"],
        )
        grouped.setdefault(key, []).append(record)

    return [
        summarize_records(records, provider, setting, scenario)
        for (provider, setting, scenario), records in grouped.items()
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default=str(RESULTS_DIR / "results.csv"))
    parser.add_argument("--summary", default=str(RESULTS_DIR / "summary.json"))
    args = parser.parse_args()

    rows: list[dict[str, Any]] = []
    load_summaries = []
    eval_summaries = []
    common_summaries = []

    for filename in LOAD_FILES:
        payload = read_json(filename)
        rows.extend(load_rows(payload))
        load_summaries.append(summarize_load(payload))

    for filename in EVAL_FILES:
        payload = read_json(filename)
        rows.extend(eval_rows(payload))
        eval_summaries.extend(summarize_eval(payload))
        common_summaries.extend(
            summarize_common_subset(payload, COMMON_QUESTION_IDS)
        )

    rows.sort(key=lambda row: (row["scenario"], row["start_time"], row["request_id"]))
    with Path(args.csv).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "row_count": len(rows),
        "load": load_summaries,
        "retrieval": eval_summaries,
        "retrieval_common_subset": common_summaries,
    }
    Path(args.summary).write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
