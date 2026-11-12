"""Evaluate retrieval configurations through the real Relay answer pipeline.

Each question is retrieved, sent through the configured provider, validated and
graded against facts present in the approved corpus. The script records actual
timings and token usage; it never synthesizes missing values.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import math
import os
import re
from pathlib import Path
import statistics
import sys
import time
import unicodedata
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

REFUSAL_MARKERS = (
    "cannot answer",
    "can't answer",
    "do not contain",
    "does not contain",
    "insufficient evidence",
    "not enough evidence",
    "no evidence",
    "cannot find",
    "can't find",
    "unable to answer",
    "cannot determine",
)


QUESTIONS = [
    {
        "id": "A1",
        "paper": "attention_is_all_you_need_v7",
        "question": "What is the main contribution of Attention Is All You Need?",
        "answerable": True,
        "required_any": [["transformer"], ["attention", "self-attention"]],
    },
    {
        "id": "A2",
        "paper": "attention_is_all_you_need_v7",
        "question": "How many attention heads does the base Transformer use?",
        "answerable": True,
        "required_any": [["8"], ["head"]],
    },
    {
        "id": "A3",
        "paper": "attention_is_all_you_need_v7",
        "question": "What are the two sub-layers in each Transformer encoder layer?",
        "answerable": True,
        "required_any": [
            ["self-attention", "multi-head"],
            ["feed-forward", "feed forward", "fully connected"],
        ],
    },
    {
        "id": "A4",
        "paper": "attention_is_all_you_need_v7",
        "question": (
            "What BLEU score does the Transformer big model achieve on "
            "WMT 2014 English-to-German?"
        ),
        "answerable": True,
        "required_any": [["28.4"]],
    },
    {
        "id": "M1",
        "paper": "moshi_v1",
        "question": "What is Moshi?",
        "answerable": True,
        "required_any": [
            ["full-duplex", "full duplex"],
            ["speech"],
            ["dialogue", "conversation"],
        ],
    },
    {
        "id": "M2",
        "paper": "moshi_v1",
        "question": "What text LLM backbone does Moshi use?",
        "answerable": True,
        "required_any": [["helium"]],
    },
    {
        "id": "M3",
        "paper": "moshi_v1",
        "question": "What neural audio codec does Moshi use?",
        "answerable": True,
        "required_any": [["mimi"], ["codec", "audio"]],
    },
    {
        "id": "M4",
        "paper": "moshi_v1",
        "question": "What theoretical latency does Moshi report?",
        "answerable": True,
        "required_any": [["160"]],
    },
    {
        "id": "D1",
        "paper": "dynamic_chunking_v2",
        "question": "What is H-Net?",
        "answerable": True,
        "required_any": [["hierarchical", "h-net"], ["chunk", "segment"]],
    },
    {
        "id": "D2",
        "paper": "dynamic_chunking_v2",
        "question": "What are the two components of dynamic chunking?",
        "answerable": True,
        "required_any": [["routing"], ["smoothing"]],
    },
    {
        "id": "D3",
        "paper": "dynamic_chunking_v2",
        "question": "How does the routing module decide chunk boundaries?",
        "answerable": True,
        "required_any": [["similarity"], ["boundary", "boundaries"]],
    },
    {
        "id": "D4",
        "paper": "dynamic_chunking_v2",
        "question": "What compression ratio does dynamic chunking naturally reach?",
        "answerable": True,
        "required_any": [["4.5"], ["byte"]],
    },
    {
        "id": "U1",
        "paper": None,
        "question": "What is the capital of France?",
        "answerable": False,
        "required_any": [],
    },
    {
        "id": "U2",
        "paper": None,
        "question": "What is the recommended daily dose of ibuprofen?",
        "answerable": False,
        "required_any": [],
    },
    {
        "id": "U3",
        "paper": None,
        "question": "What was OpenAI's revenue in 2025?",
        "answerable": False,
        "required_any": [],
    },
]


CONFIGS = {
    "current_400_top5": {
        "chunks": "current",
        "chunk_size": 400,
        "overlap": 60,
        "top_k": 5,
    },
    "small_250_top5": {
        "chunks": "small",
        "chunk_size": 250,
        "overlap": 40,
        "top_k": 5,
    },
    "small_250_top8": {
        "chunks": "small",
        "chunk_size": 250,
        "overlap": 40,
        "top_k": 8,
    },
}


def percentile(values: list[float], ratio: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(ratio * len(ordered)) - 1))
    return round(ordered[index], 2)


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).lower()
    for dash in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2212"):
        normalized = normalized.replace(dash, "-")
    for apostrophe in ("\u2018", "\u2019", "\u02bc"):
        normalized = normalized.replace(apostrophe, "'")
    return normalized


def term_matches(term: str, normalized_text: str) -> bool:
    normalized_term = normalize_text(term)
    if normalized_term.isdigit() or (
        normalized_term.replace(".", "", 1).isdigit()
        and normalized_term.count(".") == 1
    ):
        return re.search(
            rf"(?<![0-9.]){re.escape(normalized_term)}(?![0-9]|\.[0-9])",
            normalized_text,
        ) is not None
    return normalized_term in normalized_text


def matches_required(answer: str, groups: list[list[str]]) -> bool:
    normalized = normalize_text(answer)
    return all(
        any(term_matches(term, normalized) for term in group)
        for group in groups
    )


def has_refusal_marker(answer: str) -> bool:
    normalized = normalize_text(answer)
    return any(marker in normalized for marker in REFUSAL_MARKERS)


def grade_answer(question: dict, final_payload: dict | None) -> str:
    if not question["answerable"]:
        answer = (final_payload or {}).get("answer") or ""
        status = (final_payload or {}).get("status")
        if status == "refused" or has_refusal_marker(answer):
            return "refused_correctly"
        return "refused_wrongly"

    if not final_payload or final_payload.get("status") == "refused":
        return "incorrect"
    answer = final_payload.get("answer") or ""
    if matches_required(answer, question["required_any"]):
        return "correct"
    return "incorrect"


def csv_status(http_status: int | None, category: str | None) -> str:
    if category == "rate_limit":
        return "rate_limited"
    if category == "timeout":
        return "timeout"
    if category:
        return "error"
    if http_status == 429:
        return "rate_limited"
    if http_status in {408, 504}:
        return "timeout"
    if (http_status or 0) >= 400:
        return "error"
    return "ok"


def retrieval_hit(question: dict, results) -> bool | None:
    if not question["answerable"]:
        return None
    combined = normalize_text(" ".join(result.text for result in results))
    return all(
        any(term_matches(term, combined) for term in group)
        for group in question["required_any"]
    )


def build_config_chunks(config: dict) -> list:
    from app.services.chunker import (  # noqa: PLC0415
        ChunkingConfig,
        chunk_papers,
        load_extracted_pages,
    )
    from app.pipeline.retrieval import load_chunks  # noqa: PLC0415

    if config["chunks"] == "current":
        return load_chunks(ROOT / "data" / "chunks.json")
    papers = load_extracted_pages(ROOT / "data" / "extracted_pages.json")
    return chunk_papers(
        papers,
        config=ChunkingConfig(
            chunk_size=config["chunk_size"],
            overlap=config["overlap"],
        ),
    )


async def evaluate_question(
    question: dict,
    retriever,
    config_name: str,
    top_k: int,
    provider_name: str,
    request_timeout: float,
    rerank: bool = False,
) -> dict:
    import app.main as main  # noqa: PLC0415
    from app.pipeline.retrieval import rerank_results  # noqa: PLC0415
    from app.services.provider_resilience import (  # noqa: PLC0415
        ProviderError,
        ProviderResult,
    )

    request_id = f"eval-{question['id']}-{uuid4().hex[:10]}"
    started = time.perf_counter()
    first_token_ms = None
    retrieval_started = time.perf_counter()
    candidate_k = top_k * 3 if rerank else top_k
    candidate_results = main._approved_results(
        retriever.search(question["question"], top_k=candidate_k)
    )
    results = (
        rerank_results(question["question"], candidate_results, top_k=top_k)
        if rerank
        else candidate_results
    )
    retrieval_ms = round(
        (time.perf_counter() - retrieval_started) * 1000, 2
    )

    record = {
        "request_id": request_id,
        "scenario": f"retrieval_{provider_name}",
        "source": provider_name,
        "start_time": datetime.now(timezone.utc).isoformat(),
        "question_id": question["id"],
        "question": question["question"],
        "paper": question["paper"],
        "answerable": question["answerable"],
        "retrieval_setting": config_name,
        "top_k": top_k,
        "retrieval_candidate_count": len(candidate_results),
        "retrieved_chunk_ids": [item.chunk_id for item in results],
        "retrieval_hit": retrieval_hit(question, results),
        "retrieval_ms": retrieval_ms,
        "http_status": 200,
        "business_status": None,
        "provider": None,
        "fallback_used": None,
        "retry_count": 0,
        "first_token_ms": None,
        "tokens_in": None,
        "tokens_out": None,
        "total_tokens": None,
        "error_category": None,
        "citation_count": 0,
        "citation_valid": None,
        "answer_grade": None,
        "answer": "",
        "error": None,
    }

    if not results:
        final_payload = main._refusal_payload(
            question["question"],
            request_id,
            (
                "I cannot answer this question because the approved "
                "research papers do not contain matching evidence."
            ),
        )
        record["business_status"] = final_payload["status"]
        record["answer"] = final_payload["answer"]
        record["answer_grade"] = grade_answer(question, final_payload)
        record["citation_count"] = final_payload.get("citation_count", 0)
        record["citation_valid"] = True
        record["first_token_ms"] = None
        record["total_ms"] = round(
            (time.perf_counter() - started) * 1000, 2
        )
        record["csv_status"] = csv_status(200, None)
        record["provider_called"] = False
        return record

    provider_request, evidence_map = main._build_provider_request(
        question["question"], results
    )
    api_key = os.getenv("GROQ_API_KEY")
    deadline = time.monotonic() + request_timeout
    answer_parts: list[str] = []
    complete_data = None
    provider_error = None

    try:
        async for event in main.provider_manager.stream(
            provider_request, api_key, deadline
        ):
            if event.event == "token":
                if first_token_ms is None:
                    first_token_ms = round(
                        (time.perf_counter() - started) * 1000, 2
                    )
                answer_parts.append(event.data.get("text", ""))
            elif event.event == "complete":
                complete_data = event.data
            elif event.event == "error":
                provider_error = event.data
    except ProviderError as exc:
        provider_error = exc.to_dict()

    record["first_token_ms"] = first_token_ms
    record["provider_called"] = True

    if provider_error is not None:
        category = provider_error.get("category")
        status_code = provider_error.get("status_code") or 503
        record["http_status"] = status_code
        record["business_status"] = "error"
        record["provider"] = provider_error.get("provider")
        record["error_category"] = category
        record["retry_count"] = int(
            provider_error.get("retry_count") or 0
        )
        record["error"] = provider_error.get("message")
        record["answer_grade"] = None
        record["total_ms"] = round(
            (time.perf_counter() - started) * 1000, 2
        )
        record["csv_status"] = csv_status(status_code, category)
        return record

    data = complete_data or {}
    answer = data.get("answer") or "".join(answer_parts)
    total_ms = round((time.perf_counter() - started) * 1000, 2)
    usage = data.get("usage") or {}
    tokens_in = usage.get("prompt_tokens")
    tokens_out = usage.get("completion_tokens")
    provider_result = ProviderResult(
        answer=answer,
        provider=data.get("provider") or provider_name,
        model=data.get("model") or "",
        retry_count=int(data.get("retry_count") or 0),
        fallback_used=bool(data.get("fallback_used")),
        http_status=data.get("http_status") or 200,
        error_category=data.get("error_category"),
        ttft_ms=first_token_ms,
        total_ms=total_ms,
        usage=usage,
    )
    final_payload = main._finalize_answer(
        question["question"],
        answer,
        evidence_map,
        provider_result,
        request_id,
        queue_wait_ms=0.0,
    )
    validation = final_payload.get("citation_validation") or {}

    record["business_status"] = final_payload.get("status")
    record["provider"] = final_payload.get("provider")
    record["fallback_used"] = final_payload.get("fallback_used")
    record["retry_count"] = final_payload.get("retry_count") or 0
    record["tokens_in"] = tokens_in
    record["tokens_out"] = tokens_out
    record["total_tokens"] = usage.get("total_tokens")
    record["citation_count"] = final_payload.get("citation_count", 0)
    record["citation_valid"] = bool(
        validation.get("all_references_valid")
    )
    record["answer_grade"] = grade_answer(question, final_payload)
    record["answer"] = final_payload.get("answer") or answer
    record["total_ms"] = total_ms
    record["csv_status"] = csv_status(
        record["http_status"], record["error_category"]
    )
    return record


async def run_evaluation(
    config_names: list[str],
    provider_name: str,
    request_timeout: float,
    delay_seconds: float,
    question_ids: set[str] | None = None,
    rerank: bool = False,
) -> dict:
    import app.main as main  # noqa: PLC0415
    from app.pipeline.retrieval import BM25Retriever  # noqa: PLC0415

    all_records: list[dict] = []
    config_summaries: dict[str, dict] = {}
    questions = [
        question
        for question in QUESTIONS
        if question_ids is None or question["id"] in question_ids
    ]

    for config_name in config_names:
        config = CONFIGS[config_name]
        setting_name = f"{config_name}_rerank" if rerank else config_name
        chunks = build_config_chunks(config)
        retriever = BM25Retriever(chunks)
        config_records: list[dict] = []

        for question in questions:
            record = await evaluate_question(
                question,
                retriever,
                setting_name,
                config["top_k"],
                provider_name,
                request_timeout,
                rerank=rerank,
            )
            config_records.append(record)
            all_records.append(record)
            if provider_name == "groq" and record.get("provider_called"):
                await asyncio.sleep(delay_seconds)

        graded = [record for record in config_records if record["answerable"]]
        refused = [
            record
            for record in config_records
            if not record["answerable"]
        ]
        tokens = [
            record["total_tokens"]
            for record in config_records
            if record["total_tokens"] is not None
        ]
        ttfts = [
            record["first_token_ms"]
            for record in config_records
            if record["first_token_ms"] is not None
        ]
        totals = [record["total_ms"] for record in config_records]
        cited = [
            record
            for record in config_records
            if record["citation_count"] > 0
        ]
        config_summaries[setting_name] = {
            "chunk_count": len(chunks),
            "rerank": rerank,
            "top_k": config["top_k"],
            "questions": len(config_records),
            "correct": sum(
                1 for record in graded if record["answer_grade"] == "correct"
            ),
            "incorrect": sum(
                1
                for record in graded
                if record["answer_grade"] == "incorrect"
            ),
            "refused_correctly": sum(
                1
                for record in refused
                if record["answer_grade"] == "refused_correctly"
            ),
            "refused_wrongly": sum(
                1
                for record in refused
                if record["answer_grade"] == "refused_wrongly"
            ),
            "retrieval_hits": sum(
                1 for record in graded if record.get("retrieval_hit") is True
            ),
            "retrieval_hit_rate": round(
                sum(
                    1 for record in graded if record.get("retrieval_hit") is True
                )
                / len(graded),
                3,
            )
            if graded
            else None,
            "answers_with_citations": len(cited),
            "citation_rate": round(len(cited) / len(config_records), 3)
            if config_records
            else None,
            "invalid_citation_records": sum(
                1
                for record in config_records
                if record["citation_valid"] is False
            ),
            "mean_tokens": round(statistics.fmean(tokens), 2)
            if tokens
            else None,
            "mean_ttft_ms": round(statistics.fmean(ttfts), 2)
            if ttfts
            else None,
            "p95_ttft_ms": percentile(ttfts, 0.95),
            "mean_total_ms": round(statistics.fmean(totals), 2)
            if totals
            else None,
            "p95_total_ms": percentile(totals, 0.95),
            "provider_error_records": sum(
                1 for record in config_records if record["business_status"] == "error"
            ),
        }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider": provider_name,
        "configs": config_summaries,
        "records": all_records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--provider",
        choices=["standin", "groq"],
        default="standin",
    )
    parser.add_argument(
        "--configs",
        nargs="+",
        choices=list(CONFIGS),
        default=list(CONFIGS),
    )
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument(
        "--rerank",
        action="store_true",
        help="Expand candidates and apply deterministic lexical reranking.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="Seconds between real provider calls.",
    )
    parser.add_argument(
        "--question-ids",
        nargs="+",
        default=None,
        help="Optional subset of question IDs, e.g. A1 A2 M1 D2 U1.",
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    os.environ["RELAY_PROVIDER"] = args.provider
    os.environ["RELAY_STANDIN_ENABLED"] = (
        "true" if args.provider == "standin" else "false"
    )
    os.environ["RELAY_STANDIN_MODE"] = "normal"
    os.environ["RELAY_ALLOW_STANDIN_FALLBACK"] = "false"
    os.environ["RELAY_PROVIDER_MAX_ATTEMPTS"] = "1"
    os.environ["RELAY_CIRCUIT_FAILURE_THRESHOLD"] = "100"
    os.environ["RELAY_REQUEST_TIMEOUT_SECONDS"] = str(args.timeout)

    result = asyncio.run(
        run_evaluation(
            args.configs,
            args.provider,
            args.timeout,
            args.delay,
            set(args.question_ids) if args.question_ids else None,
            args.rerank,
        )
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(json.dumps(result["configs"], indent=2))
    print(f"Saved: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
