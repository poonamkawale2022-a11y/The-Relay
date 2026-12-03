
import asyncio
import json
import logging
import os
import re
import ssl
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, AsyncIterator

from dotenv import load_dotenv
from groq import AsyncGroq, Groq
import httpx

from fastapi import FastAPI, HTTPException, UploadFile, File, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.pipeline.retrieval import BM25Retriever, load_chunks
from app.tools.retrieval_tool import ToolRegistry
from app.services.document_service import (
    MAX_FILE_SIZE,
    process_uploaded_pdf,
    get_all_corpus_documents,
    DocumentValidationError,
)
from app.services.provider_resilience import (
    EvidenceItem,
    ProviderConfig,
    ProviderError,
    ProviderManager,
    ProviderRequest,
    ProviderResult,
    ProviderStreamEvent,
    classify_exception,
)
from app.services.runtime import (
    AdmissionController,
    MetricsStore,
    QueueFullError,
    QueueTimeoutError,
)
from app.services.structured_extraction import (
    StructuredExtractionError,
    StructuredResearch,
    build_extraction_messages,
    parse_structured_response,
    validate_extraction_grounding,
)


# --------------------------------------------------
# 1. PROJECT CONFIGURATION
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")

CHUNKS_PATH = PROJECT_ROOT / "data" / "chunks.json"

MODEL_NAME = "openai/gpt-oss-20b"

STRUCTURED_DEFAULT_TOP_K = 6
STRUCTURED_TPM_LIMIT = 8000
STRUCTURED_TOKEN_SAFETY_MARGIN = 800
STRUCTURED_REQUEST_TOKEN_BUDGET = (
    STRUCTURED_TPM_LIMIT - STRUCTURED_TOKEN_SAFETY_MARGIN
)
STRUCTURED_MIN_COMPLETION_TOKENS = 2500
STRUCTURED_MAX_COMPLETION_TOKENS = 4096
STRUCTURED_TOKEN_ESTIMATE_CHARS = 4

MAX_UPLOAD_BYTES = MAX_FILE_SIZE

APPROVED_PAPER_IDS = {
    "attention_is_all_you_need_v7",
    "moshi_v1",
    "dynamic_chunking_v2",
}
APPROVED_ARXIV_IDS = {
    "1706.03762",
    "2410.00037",
    "2507.07955",
}

logger = logging.getLogger("relay.requests")

index_lock = threading.RLock()

provider_config = ProviderConfig.from_env()

max_concurrent_requests = int(
    os.getenv("RELAY_MAX_CONCURRENT_REQUESTS", "4")
)
max_queue_size = int(os.getenv("RELAY_MAX_QUEUE_SIZE", "20"))
queue_timeout_seconds = float(
    os.getenv("RELAY_QUEUE_TIMEOUT_SECONDS", "5")
)
upload_timeout_seconds = float(
    os.getenv("RELAY_UPLOAD_TIMEOUT_SECONDS", "120")
)

request_admission = AdmissionController(
    max_concurrent=max(1, max_concurrent_requests),
    max_queue=max(0, max_queue_size),
    queue_timeout_seconds=max(0.1, queue_timeout_seconds),
)
upload_admission = AdmissionController(
    max_concurrent=1,
    max_queue=2,
    queue_timeout_seconds=10.0,
)
metrics_store = MetricsStore(max_records=500)


# --------------------------------------------------
# 2. LOAD RESEARCH DATA
# --------------------------------------------------

if not CHUNKS_PATH.exists():
    raise FileNotFoundError(
        f"Chunk database not found: {CHUNKS_PATH}"
    )

chunks = load_chunks(CHUNKS_PATH)

if not chunks:
    raise ValueError("No research paper chunks were loaded.")

retriever = BM25Retriever(chunks)

tool_registry = ToolRegistry()


# --------------------------------------------------
# 3. INITIALIZE FASTAPI
# --------------------------------------------------

app = FastAPI(
    title="The Relay API",
    description="Research assistant backend for three selected papers.",
    version="1.3.0",
)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "RELAY_ALLOWED_ORIGINS",
        (
            "http://localhost:5173,http://127.0.0.1:5173,"
            "http://localhost:4173,http://127.0.0.1:4173"
        ),
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Request-ID",
        "X-Relay-Provider",
        "X-Relay-Fallback",
        "X-Relay-Queue-Wait-Ms",
        "X-Relay-Retry-Count",
        "Retry-After",
    ],
)

# --------------------------------------------------
# 4. REQUEST MODEL
# --------------------------------------------------

class RetrieveRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)


class StructuredExtractRequest(BaseModel):
    paper_id: str = Field(min_length=1, max_length=200)
    top_k: int = Field(
        default=STRUCTURED_DEFAULT_TOP_K,
        ge=1,
        le=20,
    )


# --------------------------------------------------
# 5. HELPER: PREPARE EVIDENCE
# --------------------------------------------------

def prepare_evidence(results):
    """
    Assign a unique evidence ID to each retrieved chunk.
    """

    evidence_parts = []
    evidence_map = {}

    for index, result in enumerate(results, start=1):

        evidence_id = f"E{index}"

        item = result.to_dict()

        evidence_map[evidence_id] = item

        evidence_parts.append(
            f"""
[{evidence_id}]
Paper: {item['title']}
arXiv ID: {item['arxiv_id']}
Version: {item['version']}
Page: {item['page_number']}
Chunk ID: {item['chunk_id']}
Evidence:
{item['text']}
"""
        )

    return "\n".join(evidence_parts), evidence_map


# --------------------------------------------------
# 6. HELPER: EXTRACT CITED EVIDENCE
# --------------------------------------------------

def extract_citations(answer, evidence_map):
    """
    Extract citations in these formats:

    [E1]
    [E1, E2]
    [E1, E2, E3]
    [E1-E3]
    [E1]–[E3]

    Only IDs present in evidence_map are valid.
    Duplicate IDs are removed while preserving order.
    """

    answer = unicodedata.normalize("NFKC", answer)
    answer = (
        answer.replace("\u3010", "[")
        .replace("\u3011", "]")
        .replace("\u3014", "[")
        .replace("\u3015", "]")
        .replace("\u3016", "[")
        .replace("\u3017", "]")
        .replace("\u2010", "-")
        .replace("\u2011", "-")
    )

    # Expand ranges written as [E1]–[E3].
    cross_bracket_range = re.compile(
        r"\[\s*E(\d+)\s*\]\s*[-–—]\s*\[\s*E?(\d+)\s*\]",
        flags=re.IGNORECASE,
    )

    def expand_cross_bracket_range(match):

        start = int(match.group(1))
        end = int(match.group(2))

        if abs(end - start) > 100:
            return f"[E{start}, E{end}]"

        step = 1 if end >= start else -1

        ids = [
            f"E{i}"
            for i in range(start, end + step, step)
        ]

        return "[" + ", ".join(ids) + "]"

    answer = cross_bracket_range.sub(
        expand_cross_bracket_range,
        answer,
    )

    # Extract all bracketed citation groups.
    citation_groups = re.findall(
        r"\[([^\]]+)\]",
        answer,
    )

    cited_ids = []

    for group in citation_groups:

        # Extract ranges such as E1-E3 or E1–E3.
        ranges = list(
            re.finditer(
                r"\bE(\d+)\s*[-–—]\s*E?(\d+)\b",
                group,
                flags=re.IGNORECASE,
            )
        )

        range_spans = []

        for match in ranges:

            start = int(match.group(1))
            end = int(match.group(2))

            range_spans.append(match.span())

            if abs(end - start) <= 100:

                step = 1 if end >= start else -1

                for number in range(
                    start,
                    end + step,
                    step,
                ):
                    cited_ids.append(f"E{number}")

            else:

                cited_ids.extend([
                    f"E{start}",
                    f"E{end}",
                ])

        # Remove ranges before extracting individual IDs.
        remaining_group = list(group)

        for start, end in reversed(range_spans):

            remaining_group[start:end] = (
                " " * (end - start)
            )

        remaining_group = "".join(remaining_group)

        # Extract individual IDs such as E1 and E2.
        individual_ids = re.findall(
            r"\bE\d+\b",
            remaining_group,
            flags=re.IGNORECASE,
        )

        cited_ids.extend(individual_ids)

    # Validate IDs and remove duplicates.
    valid_ids = []
    invalid_ids = []

    for evidence_id in cited_ids:

        normalized_id = evidence_id.upper()

        if normalized_id in evidence_map:

            if normalized_id not in valid_ids:
                valid_ids.append(normalized_id)

        else:

            if normalized_id not in invalid_ids:
                invalid_ids.append(normalized_id)

    # Build citation metadata.
    citations = []

    for evidence_id in valid_ids:

        item = evidence_map[evidence_id]

        citations.append({
            "evidence_id": evidence_id,
            "chunk_id": item["chunk_id"],
            "paper": item["title"],
            "arxiv_id": item["arxiv_id"],
            "version": item["version"],
            "page": item["page_number"],
            "filename": item["filename"],
            "text": item.get("text"),
            "score": item.get("score"),
        })

    return citations, invalid_ids


_CITATION_GROUP_PATTERN = re.compile(
    r"\[[^\]]*\bE\d+\b[^\]]*\]",
    flags=re.IGNORECASE,
)

_REFUSAL_PHRASES = (
    "cannot answer",
    "can't answer",
    "does not contain information",
    "insufficient evidence",
    "not enough information",
    "unable to answer",
)

_SENTENCE_SPLIT_PATTERN = re.compile(r"(?<=[.!?])\s+|\n+")


def _split_answer_sentences(answer: str) -> list[str]:
    """Split an answer into sentence-like units for citation coverage checks."""
    return [
        sentence.strip()
        for sentence in _SENTENCE_SPLIT_PATTERN.split(answer)
        if sentence.strip()
    ]


def _is_claim_sentence(sentence: str) -> bool:
    """Conservatively identify factual claim sentences that should be cited."""
    without_citations = _CITATION_GROUP_PATTERN.sub("", sentence).strip()
    lower = without_citations.lower()

    if len(without_citations) < 40 or lower.endswith(("?", ":")):
        return False

    if any(phrase in lower for phrase in _REFUSAL_PHRASES):
        return False

    transition_prefixes = (
        "summary",
        "overall",
        "in summary",
        "in conclusion",
        "for example",
        "for instance",
        "however",
        "therefore",
        "additionally",
        "note that",
    )
    if len(without_citations) < 90 and lower.startswith(transition_prefixes):
        return False

    return True


def _assess_claim_citations(answer: str) -> dict[str, object]:
    """Report uncited claim sentences without claiming entailment verification."""
    claims = [
        sentence
        for sentence in _split_answer_sentences(answer)
        if _is_claim_sentence(sentence)
    ]
    uncited = [
        sentence
        for sentence in claims
        if not _CITATION_GROUP_PATTERN.search(sentence)
    ]

    return {
        "claim_count": len(claims),
        "cited_claim_count": len(claims) - len(uncited),
        "uncited_claim_count": len(uncited),
        "uncited_sentences": uncited[:5],
        "all_claims_cited": not uncited,
    }


def _looks_like_refusal(answer: str, citations: list[dict]) -> bool:
    """Treat refusal language as refusal only when no evidence is cited."""
    if citations:
        return False

    lower = answer.lower()
    return any(phrase in lower for phrase in _REFUSAL_PHRASES)


SYSTEM_PROMPT = (
    "You are The Relay, a research assistant "
    "that answers questions using only the "
    "supplied research evidence.\n\n"
    "STRICT RULES:\n"
    "1. Use only the supplied evidence.\n"
    "2. Do not use outside knowledge.\n"
    "3. Cite every factual claim using the "
    "exact evidence ID provided, such as [E1].\n"
    "4. Place citations immediately after "
    "the claims they support.\n"
    "5. Use only evidence IDs that actually "
    "appear in the supplied context.\n"
    "6. Never invent evidence IDs, page numbers, "
    "paper titles or research findings.\n"
    "7. Do not cite evidence that does not "
    "support the associated claim.\n"
    "8. If evidence is insufficient, clearly "
    "state that you cannot answer the question.\n"
    "9. Do not create a separate bibliography. "
    "Use evidence IDs inline.\n"
    "10. When citing multiple passages, use "
    "separate IDs such as [E1, E2].\n"
)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or uuid.uuid4().hex


def _approved_results(results):
    """Filter retrieval results to the three approved papers."""
    return [
        result
        for result in results
        if result.paper_id in APPROVED_PAPER_IDS
    ]


def _retrieve_evidence(question, top_k, current_retriever):
    tool_result = tool_registry.invoke(
        "search_approved_papers",
        {
            "query": question,
            "top_k": top_k,
            "retriever": current_retriever,
            "approved_paper_ids": APPROVED_PAPER_IDS,
        },
    )
    return _approved_results(tool_result.results)


_STRUCTURED_EXTRACTION_FOCI = (
    "research problem motivation objective",
    "methodology approach architecture training",
    "key contributions main results",
    "limitations shortcomings future work",
)


def _paper_title_for(paper_id, current_chunks):
    for chunk in current_chunks:
        if chunk.paper_id == paper_id:
            return chunk.title
    return None


def _retrieve_paper_evidence(
    paper_id,
    paper_title,
    top_k,
    current_retriever,
):
    candidates = {}
    search_k = max(top_k, 8)

    for focus in _STRUCTURED_EXTRACTION_FOCI:
        query = f"{paper_title} {focus}"
        try:
            found = current_retriever.search(
                query,
                top_k=search_k,
                max_per_paper=None,
            )
        except TypeError:
            found = current_retriever.search(query, top_k=search_k)

        for result in found:
            if result.paper_id != paper_id:
                continue
            existing = candidates.get(result.chunk_id)
            if existing is None or result.score > existing.score:
                candidates[result.chunk_id] = result

    ranked = sorted(
        candidates.values(),
        key=lambda result: (-result.score, result.chunk_id),
    )
    return ranked[:top_k]


def _estimate_message_tokens(messages):
    chars = sum(len(message.get("content", "")) for message in messages)
    return max(
        1,
        (
            chars
            + STRUCTURED_TOKEN_ESTIMATE_CHARS
            - 1
        )
        // STRUCTURED_TOKEN_ESTIMATE_CHARS,
    )


def _figure_completion_token_budget(estimated_prompt_tokens):
    remaining = STRUCTURED_REQUEST_TOKEN_BUDGET - estimated_prompt_tokens
    return max(
        STRUCTURED_MIN_COMPLETION_TOKENS,
        min(STRUCTURED_MAX_COMPLETION_TOKENS, remaining),
    )


def _fit_structured_results(paper_title, results):
    selected = list(results)
    prompt_token_budget = (
        STRUCTURED_REQUEST_TOKEN_BUDGET - STRUCTURED_MIN_COMPLETION_TOKENS
    )
    while len(selected) > 1:
        context, _ = prepare_evidence(selected)
        messages = build_extraction_messages(paper_title, context)
        estimated_prompt_tokens = _estimate_message_tokens(messages)
        if estimated_prompt_tokens <= prompt_token_budget:
            break
        selected.pop()
    return selected


def _build_structured_request(paper_title, results):
    results = _fit_structured_results(paper_title, results)
    context, evidence_map = prepare_evidence(results)
    evidence_items = [
        EvidenceItem(
            evidence_id=evidence_id,
            text=item["text"],
            title=item["title"],
        )
        for evidence_id, item in evidence_map.items()
    ]
    messages = build_extraction_messages(paper_title, context)
    max_completion_tokens = _figure_completion_token_budget(
        _estimate_message_tokens(messages)
    )
    request = ProviderRequest(
        messages=messages,
        evidence=evidence_items,
        model=MODEL_NAME,
        max_completion_tokens=max_completion_tokens,
    )
    return request, evidence_map


def _evidence_payload(evidence_map):
    return [
        {
            "evidence_id": evidence_id,
            "chunk_id": item["chunk_id"],
            "paper_id": item.get("paper_id"),
            "source": item["title"],
            "page": item["page_number"],
            "score": item.get("score"),
            "excerpt": " ".join(item["text"].split())[:500],
        }
        for evidence_id, item in evidence_map.items()
    ]


def _structured_error_response(
    request_id,
    *,
    category,
    message,
    status_code,
    details=None,
    provider=None,
    queue_wait_ms=0.0,
    provider_result=None,
):
    _record_metrics(
        request_id=request_id,
        endpoint="/extract/structured",
        outcome=category,
        provider=provider,
        queue_wait_ms=queue_wait_ms,
        ttft_ms=getattr(provider_result, "ttft_ms", None),
        total_ms=getattr(provider_result, "total_ms", None),
        retry_count=getattr(provider_result, "retry_count", 0),
        http_status=status_code,
        error_category=category,
        usage=getattr(provider_result, "usage", None),
        fallback_used=getattr(provider_result, "fallback_used", False),
    )
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": message,
            "error": {
                "message": message,
                "category": category,
                "details": details or [],
                "request_id": request_id,
            },
            "request_id": request_id,
        },
        headers={"X-Request-ID": request_id},
    )


def _build_provider_request(question, results):
    context, evidence_map = prepare_evidence(results)
    evidence_items = [
        EvidenceItem(
            evidence_id=evidence_id,
            text=item["text"],
            title=item["title"],
        )
        for evidence_id, item in evidence_map.items()
    ]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Question:\n{question}\n\n"
                f"Research evidence:\n{context}\n\n"
                "Answer using the evidence and cite "
                "supporting passages with their exact IDs."
            ),
        },
    ]
    request = ProviderRequest(
        messages=messages,
        evidence=evidence_items,
        model=MODEL_NAME,
        max_completion_tokens=2048,
    )
    return request, evidence_map


def _refusal_payload(question, request_id, reason):
    return {
        "status": "refused",
        "question": question,
        "answer": reason,
        "citations": [],
        "citation_count": 0,
        "request_id": request_id,
        "provider": None,
        "fallback_used": False,
        "retry_count": 0,
        "queue_wait_ms": 0.0,
        "ttft_ms": None,
        "total_ms": 0.0,
        "error_category": None,
        "usage": {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
        },
    }


def _finalize_answer(
    question,
    answer,
    evidence_map,
    provider_result,
    request_id,
    queue_wait_ms,
):
    citations, invalid_ids = extract_citations(answer, evidence_map)

    if not answer or not answer.strip():
        return {
            "status": "incomplete",
            "question": question,
            "answer": "The model returned no visible answer.",
            "citations": [],
            "citation_count": 0,
            "citation_validation": {
                "valid_evidence_ids": [],
                "invalid_evidence_ids": [],
                "all_references_valid": True,
                "verification_level": "evidence_ids_only",
                "claim_count": 0,
                "cited_claim_count": 0,
                "uncited_claim_count": 0,
                "uncited_sentences": [],
                "all_claims_cited": True,
            },
            "request_id": request_id,
            "provider": provider_result.provider,
            "fallback_used": provider_result.fallback_used,
            "retry_count": provider_result.retry_count,
            "queue_wait_ms": queue_wait_ms,
            "ttft_ms": provider_result.ttft_ms,
            "total_ms": provider_result.total_ms,
            "error_category": provider_result.error_category,
            "usage": provider_result.usage
            or {
                "prompt_tokens": None,
                "completion_tokens": None,
                "total_tokens": None,
            },
        }

    if _looks_like_refusal(answer, citations):
        return {
            "status": "refused",
            "question": question,
            "answer": answer,
            "citations": [],
            "citation_count": 0,
            "citation_validation": {
                "valid_evidence_ids": [],
                "invalid_evidence_ids": invalid_ids,
                "all_references_valid": not invalid_ids,
                "verification_level": "evidence_ids_only",
                "claim_count": 0,
                "cited_claim_count": 0,
                "uncited_claim_count": 0,
                "uncited_sentences": [],
                "all_claims_cited": True,
            },
            "request_id": request_id,
            "provider": provider_result.provider,
            "fallback_used": provider_result.fallback_used,
            "retry_count": provider_result.retry_count,
            "queue_wait_ms": queue_wait_ms,
            "ttft_ms": provider_result.ttft_ms,
            "total_ms": provider_result.total_ms,
            "error_category": provider_result.error_category,
            "usage": provider_result.usage
            or {
                "prompt_tokens": None,
                "completion_tokens": None,
                "total_tokens": None,
            },
        }

    status = "success" if citations and not invalid_ids else "incomplete"
    claim_validation = _assess_claim_citations(answer)
    return {
        "status": status,
        "question": question,
        "answer": answer,
        "citations": citations,
        "citation_count": len(citations),
        "citation_validation": {
            "valid_evidence_ids": [
                citation["evidence_id"] for citation in citations
            ],
            "invalid_evidence_ids": invalid_ids,
            "all_references_valid": not invalid_ids,
            "verification_level": "evidence_ids_only",
            **claim_validation,
        },
        "request_id": request_id,
        "provider": provider_result.provider,
        "fallback_used": provider_result.fallback_used,
        "retry_count": provider_result.retry_count,
        "queue_wait_ms": queue_wait_ms,
        "ttft_ms": provider_result.ttft_ms,
        "total_ms": provider_result.total_ms,
        "error_category": provider_result.error_category,
        "usage": provider_result.usage
        or {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
        },
    }


def _record_metrics(
    *,
    request_id,
    endpoint,
    outcome,
    provider,
    queue_wait_ms,
    ttft_ms,
    total_ms,
    retry_count,
    http_status,
    error_category,
    usage,
    fallback_used,
):
    metrics_store.record(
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
        usage=usage,
        fallback_used=fallback_used,
    )
    logger.info(
        "request_id=%s endpoint=%s outcome=%s provider=%s "
        "queue_wait_ms=%s ttft_ms=%s total_ms=%s retry_count=%s "
        "http_status=%s error_category=%s fallback=%s",
        request_id,
        endpoint,
        outcome,
        provider,
        queue_wait_ms,
        ttft_ms,
        total_ms,
        retry_count,
        http_status,
        error_category,
        fallback_used,
    )


def _provider_error_status(error: ProviderError) -> int:
    if error.category == "request_too_large":
        return 413
    if error.category in {"rate_limit", "quota_exhausted", "queue_full"}:
        return 429
    if error.category == "timeout":
        return 504
    if error.category in {
        "all_providers_unavailable",
        "circuit_open",
        "auth",
        "connection",
        "server_error",
        "queue_timeout",
        "unavailable",
    }:
        return 503
    return 502


def _provider_error_payload(error: ProviderError, request_id: str) -> dict:
    return {
        "message": str(error),
        "category": error.category,
        "request_id": request_id,
        "retry_after": error.retry_after,
        "quota_exhausted": error.quota_exhausted,
        "provider": error.provider,
        "status_code": error.status_code,
        "limit_scope": error.limit_scope,
        "provider_code": error.provider_code,
        "retry_count": error.retry_count,
    }


def _provider_error_response(
    error: ProviderError,
    request_id: str,
    *,
    endpoint: str,
    queue_wait_ms: float = 0.0,
) -> JSONResponse:
    status_code = _provider_error_status(error)
    _record_metrics(
        request_id=request_id,
        endpoint=endpoint,
        outcome=error.category,
        provider=error.provider,
        queue_wait_ms=queue_wait_ms,
        ttft_ms=None,
        total_ms=None,
        retry_count=error.retry_count,
        http_status=status_code,
        error_category=error.category,
        usage=None,
        fallback_used=False,
    )
    headers = {"X-Request-ID": request_id}
    if error.retry_after is not None:
        headers["Retry-After"] = str(max(1, int(error.retry_after)))
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": str(error),
            "error": _provider_error_payload(error, request_id),
            "request_id": request_id,
        },
        headers=headers,
    )


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=True)}\n\n"


def create_groq_client(api_key: str):
    """
    Initialize Groq client with system SSL context to support environments
    with enterprise certificates or antivirus SSL scanning.
    """

    try:
        ssl_context = ssl.create_default_context()
        http_client = httpx.Client(
            verify=ssl_context,
            timeout=httpx.Timeout(
                provider_config.request_timeout_seconds,
                connect=10.0,
            ),
        )
        return Groq(
            api_key=api_key,
            http_client=http_client,
            max_retries=0,
        )
    except TypeError:
        try:
            return Groq(api_key=api_key, max_retries=0)
        except TypeError:
            return Groq(api_key=api_key)


def create_async_groq_client(api_key: str):
    try:
        ssl_context = ssl.create_default_context()
        http_client = httpx.AsyncClient(
            verify=ssl_context,
            timeout=httpx.Timeout(
                provider_config.request_timeout_seconds,
                connect=10.0,
            ),
        )
        return AsyncGroq(
            api_key=api_key,
            http_client=http_client,
            max_retries=0,
        )
    except TypeError:
        try:
            return AsyncGroq(api_key=api_key, max_retries=0)
        except TypeError:
            return AsyncGroq(api_key=api_key)


provider_manager = ProviderManager(
    provider_config,
    lambda api_key: create_groq_client(api_key),
    lambda api_key: create_async_groq_client(api_key),
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


# --------------------------------------------------
# 7. HOME ENDPOINT
# --------------------------------------------------

@app.get("/")
def home():

    return {
        "message": "Welcome to The Relay API",
        "status": "running",
        "documentation": "/docs",
    }


# --------------------------------------------------
# 8. HEALTH ENDPOINT
# --------------------------------------------------

@app.get("/health")
def health():

    with index_lock:
        current_chunks = list(chunks)

    return {
        "status": "healthy",
        "app_version": app.version,
        "model": MODEL_NAME,
        "total_chunks": len(current_chunks),
        "papers_loaded": len(
            {chunk.paper_id for chunk in current_chunks}
        ),
        "approved_papers": sorted(APPROVED_PAPER_IDS),
        "concurrency": request_admission.snapshot(),
        "provider": provider_manager.health_snapshot(),
    }


@app.get("/ops/summary")
def ops_summary():
    with index_lock:
        total_chunks = len(chunks)

    return {
        "status": "ok",
        "corpus": {
            "approved_paper_ids": sorted(APPROVED_PAPER_IDS),
            "approved_arxiv_ids": sorted(APPROVED_ARXIV_IDS),
            "total_chunks": total_chunks,
        },
        "concurrency": {
            "requests": request_admission.snapshot(),
            "uploads": upload_admission.snapshot(),
        },
        "provider": provider_manager.health_snapshot(),
        "metrics": metrics_store.summary(),
    }


# --------------------------------------------------
# 9. RETRIEVAL ENDPOINT
# --------------------------------------------------

@app.post("/retrieve")
def retrieve_evidence(request: RetrieveRequest):

    question = request.question.strip()

    if not question:

        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty.",
        )

    with index_lock:
        current_retriever = retriever

    results = _retrieve_evidence(question, request.top_k, current_retriever)

    return {
        "question": question,
        "results_found": len(results),
        "results": [
            result.to_dict()
            for result in results
        ],
        "message": (
            "Evidence retrieved."
            if results
            else "No matching evidence found in the papers."
        ),
    }


# --------------------------------------------------
# 10. ASK ENDPOINT (RAG + GROQ)
# --------------------------------------------------

@app.post("/ask")
async def ask_question(
    request: RetrieveRequest,
    http_request: Request,
    response: Response,
):
    request_id = _request_id(http_request)
    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty.",
        )

    started = time.perf_counter()

    with index_lock:
        current_retriever = retriever

    results = _retrieve_evidence(question, request.top_k, current_retriever)

    if not results:
        payload = _refusal_payload(
            question,
            request_id,
            (
                "I cannot answer this question because "
                "the approved research papers do not contain "
                "matching evidence."
            ),
        )
        _record_metrics(
            request_id=request_id,
            endpoint="/ask",
            outcome="refused",
            provider=None,
            queue_wait_ms=0.0,
            ttft_ms=None,
            total_ms=round((time.perf_counter() - started) * 1000, 2),
            retry_count=0,
            http_status=200,
            error_category=None,
            usage=None,
            fallback_used=False,
        )
        response.headers["X-Relay-Provider"] = "none"
        response.headers["X-Relay-Fallback"] = "false"
        response.headers["X-Relay-Queue-Wait-Ms"] = "0"
        response.headers["X-Relay-Retry-Count"] = "0"
        return payload

    api_key = os.getenv("GROQ_API_KEY")

    if provider_manager.primary_provider == "groq" and not api_key:
        error = ProviderError(
            "Groq API key is missing.",
            category="auth",
            retryable=False,
            status_code=503,
            provider="groq",
        )
        return _provider_error_response(
            error, request_id, endpoint="/ask"
        )

    provider_request, evidence_map = _build_provider_request(
        question, results
    )

    queue_wait_ms = 0.0
    ticket = None

    try:
        ticket = await request_admission.acquire(request_id)
        queue_wait_ms = ticket.queue_wait_ms
    except QueueFullError as exc:
        error = ProviderError(
            str(exc),
            category="queue_full",
            retryable=True,
            status_code=429,
            retry_after=exc.retry_after,
            provider=provider_manager.primary_provider,
        )
        return _provider_error_response(
            error, request_id, endpoint="/ask"
        )
    except QueueTimeoutError as exc:
        error = ProviderError(
            str(exc),
            category="queue_timeout",
            retryable=True,
            status_code=503,
            retry_after=exc.retry_after,
            provider=provider_manager.primary_provider,
        )
        return _provider_error_response(
            error, request_id, endpoint="/ask"
        )

    deadline = time.monotonic() + provider_config.request_timeout_seconds

    try:
        provider_result = await asyncio.to_thread(
            provider_manager.generate,
            provider_request,
            api_key,
            deadline,
        )
    except ProviderError as error:
        return _provider_error_response(
            error,
            request_id,
            endpoint="/ask",
            queue_wait_ms=queue_wait_ms,
        )
    except Exception as error:
        provider_error = classify_exception(
            error, provider=provider_manager.primary_provider
        )
        return _provider_error_response(
            provider_error,
            request_id,
            endpoint="/ask",
            queue_wait_ms=queue_wait_ms,
        )
    finally:
        if ticket is not None:
            await request_admission.release()

    final_payload = _finalize_answer(
        question,
        provider_result.answer,
        evidence_map,
        provider_result,
        request_id,
        queue_wait_ms,
    )

    _record_metrics(
        request_id=request_id,
        endpoint="/ask",
        outcome=final_payload["status"],
        provider=provider_result.provider,
        queue_wait_ms=queue_wait_ms,
        ttft_ms=provider_result.ttft_ms,
        total_ms=provider_result.total_ms,
        retry_count=provider_result.retry_count,
        http_status=200,
        error_category=provider_result.error_category,
        usage=provider_result.usage,
        fallback_used=provider_result.fallback_used,
    )

    response.headers["X-Relay-Provider"] = provider_result.provider
    response.headers["X-Relay-Fallback"] = str(
        provider_result.fallback_used
    ).lower()
    response.headers["X-Relay-Queue-Wait-Ms"] = str(queue_wait_ms)
    response.headers["X-Relay-Retry-Count"] = str(
        provider_result.retry_count
    )
    return final_payload


@app.post("/ask/stream")
async def ask_question_stream(
    request: RetrieveRequest,
    http_request: Request,
):
    request_id = _request_id(http_request)
    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty.",
        )

    with index_lock:
        current_retriever = retriever

    results = _retrieve_evidence(question, request.top_k, current_retriever)

    if not results:
        payload = _refusal_payload(
            question,
            request_id,
            (
                "I cannot answer this question because "
                "the approved research papers do not contain "
                "matching evidence."
            ),
        )
        _record_metrics(
            request_id=request_id,
            endpoint="/ask/stream",
            outcome="refused",
            provider=None,
            queue_wait_ms=0.0,
            ttft_ms=None,
            total_ms=0.0,
            retry_count=0,
            http_status=200,
            error_category=None,
            usage=None,
            fallback_used=False,
        )

        async def refusal_stream() -> AsyncIterator[str]:
            yield _sse("complete", payload)

        return StreamingResponse(
            refusal_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "X-Request-ID": request_id,
            },
        )

    api_key = os.getenv("GROQ_API_KEY")

    if provider_manager.primary_provider == "groq" and not api_key:
        error = ProviderError(
            "Groq API key is missing.",
            category="auth",
            retryable=False,
            status_code=503,
            provider="groq",
        )
        return _provider_error_response(
            error, request_id, endpoint="/ask/stream"
        )

    provider_request, evidence_map = _build_provider_request(
        question, results
    )

    async def event_generator() -> AsyncIterator[str]:
        ticket = None
        queue_wait_ms = 0.0
        started = time.perf_counter()

        try:
            yield _sse(
                "status",
                {
                    "state": "queued",
                    **request_admission.waiting_snapshot(),
                },
            )

            try:
                ticket = await request_admission.acquire(request_id)
            except QueueFullError as exc:
                error = ProviderError(
                    str(exc),
                    category="queue_full",
                    retryable=True,
                    status_code=429,
                    retry_after=exc.retry_after,
                    provider=provider_manager.primary_provider,
                )
                _record_metrics(
                    request_id=request_id,
                    endpoint="/ask/stream",
                    outcome=error.category,
                    provider=error.provider,
                    queue_wait_ms=None,
                    ttft_ms=None,
                    total_ms=round(
                        (time.perf_counter() - started) * 1000, 2
                    ),
                    retry_count=0,
                    http_status=429,
                    error_category=error.category,
                    usage=None,
                    fallback_used=False,
                )
                yield _sse(
                    "error", _provider_error_payload(error, request_id)
                )
                return
            except QueueTimeoutError as exc:
                error = ProviderError(
                    str(exc),
                    category="queue_timeout",
                    retryable=True,
                    status_code=503,
                    retry_after=exc.retry_after,
                    provider=provider_manager.primary_provider,
                )
                _record_metrics(
                    request_id=request_id,
                    endpoint="/ask/stream",
                    outcome=error.category,
                    provider=error.provider,
                    queue_wait_ms=None,
                    ttft_ms=None,
                    total_ms=round(
                        (time.perf_counter() - started) * 1000, 2
                    ),
                    retry_count=0,
                    http_status=503,
                    error_category=error.category,
                    usage=None,
                    fallback_used=False,
                )
                yield _sse(
                    "error", _provider_error_payload(error, request_id)
                )
                return

            queue_wait_ms = ticket.queue_wait_ms
            yield _sse(
                "status",
                {
                    "state": "processing",
                    "queue_wait_ms": queue_wait_ms,
                    "provider": provider_manager.primary_provider,
                },
            )

            deadline = (
                time.monotonic() + provider_config.request_timeout_seconds
            )
            answer_parts: list[str] = []

            async with asyncio.timeout(
                provider_config.request_timeout_seconds + 5.0
            ):
                async for event in provider_manager.stream(
                    provider_request, api_key, deadline
                ):
                    if event.event == "status":
                        yield _sse("status", event.data)
                    elif event.event == "token":
                        answer_parts.append(event.data.get("text", ""))
                        yield _sse("token", event.data)
                    elif event.event == "complete":
                        data = event.data
                        answer = data.get("answer") or "".join(answer_parts)
                        provider_result = ProviderResult(
                            answer=answer,
                            provider=data.get("provider") or "unknown",
                            model=data.get("model") or MODEL_NAME,
                            retry_count=int(data.get("retry_count") or 0),
                            fallback_used=bool(data.get("fallback_used")),
                            http_status=data.get("http_status"),
                            error_category=data.get("error_category"),
                            finish_reason=data.get("finish_reason"),
                            ttft_ms=data.get("ttft_ms"),
                            total_ms=float(data.get("total_ms") or 0.0),
                            usage=data.get("usage"),
                        )
                        final_payload = _finalize_answer(
                            question,
                            answer,
                            evidence_map,
                            provider_result,
                            request_id,
                            queue_wait_ms,
                        )
                        _record_metrics(
                            request_id=request_id,
                            endpoint="/ask/stream",
                            outcome=final_payload["status"],
                            provider=provider_result.provider,
                            queue_wait_ms=queue_wait_ms,
                            ttft_ms=provider_result.ttft_ms,
                            total_ms=provider_result.total_ms,
                            retry_count=provider_result.retry_count,
                            http_status=200,
                            error_category=provider_result.error_category,
                            usage=provider_result.usage,
                            fallback_used=provider_result.fallback_used,
                        )
                        yield _sse("complete", final_payload)
                        return
                    elif event.event == "error":
                        error = ProviderError(
                            str(event.data.get("message") or "Provider failed."),
                            category=str(
                                event.data.get("category") or "unknown"
                            ),
                            retryable=bool(event.data.get("retryable")),
                            status_code=event.data.get("status_code"),
                            retry_after=event.data.get("retry_after"),
                            quota_exhausted=bool(
                                event.data.get("quota_exhausted")
                            ),
                            provider=event.data.get("provider"),
                        )
                        _record_metrics(
                            request_id=request_id,
                            endpoint="/ask/stream",
                            outcome=error.category,
                            provider=error.provider,
                            queue_wait_ms=queue_wait_ms,
                            ttft_ms=None,
                            total_ms=round(
                                (time.perf_counter() - started) * 1000,
                                2,
                            ),
                            retry_count=0,
                            http_status=_provider_error_status(error),
                            error_category=error.category,
                            usage=None,
                            fallback_used=False,
                        )
                        error_payload = _provider_error_payload(
                            error, request_id
                        )
                        error_payload["retry_count"] = int(
                            event.data.get("retry_count") or 0
                        )
                        yield _sse("error", error_payload)
                        return
        except asyncio.TimeoutError:
            error = ProviderError(
                "Request timed out while waiting for the provider.",
                category="timeout",
                retryable=False,
                status_code=504,
                provider=provider_manager.primary_provider,
            )
            _record_metrics(
                request_id=request_id,
                endpoint="/ask/stream",
                outcome=error.category,
                provider=error.provider,
                queue_wait_ms=queue_wait_ms,
                ttft_ms=None,
                total_ms=round((time.perf_counter() - started) * 1000, 2),
                retry_count=0,
                http_status=504,
                error_category=error.category,
                usage=None,
                fallback_used=False,
            )
            yield _sse("error", _provider_error_payload(error, request_id))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            error = classify_exception(
                exc, provider=provider_manager.primary_provider
            )
            _record_metrics(
                request_id=request_id,
                endpoint="/ask/stream",
                outcome=error.category,
                provider=error.provider,
                queue_wait_ms=queue_wait_ms,
                ttft_ms=None,
                total_ms=round((time.perf_counter() - started) * 1000, 2),
                retry_count=0,
                http_status=_provider_error_status(error),
                error_category=error.category,
                usage=None,
                fallback_used=False,
            )
            yield _sse("error", _provider_error_payload(error, request_id))
        finally:
            if ticket is not None:
                await request_admission.release()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Request-ID": request_id,
        },
    )


# --------------------------------------------------
# 11. STRUCTURED RESEARCH EXTRACTION ENDPOINT
# --------------------------------------------------

@app.post("/extract/structured")
async def extract_structured(
    request: StructuredExtractRequest,
    http_request: Request,
    response: Response,
):
    request_id = _request_id(http_request)
    paper_id = request.paper_id.strip()

    if paper_id not in APPROVED_PAPER_IDS:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Unknown paper identifier: {paper_id}. "
                "Select one of the approved research papers."
            ),
        )

    started = time.perf_counter()

    with index_lock:
        current_retriever = retriever
        current_chunks = list(chunks)

    paper_title = _paper_title_for(paper_id, current_chunks)

    if not paper_title:
        raise HTTPException(
            status_code=503,
            detail="The requested paper is not available in the retrieval index.",
        )

    results = _retrieve_paper_evidence(
        paper_id,
        paper_title,
        request.top_k,
        current_retriever,
    )

    retrieval_metadata = {
        "paper_id": paper_id,
        "paper_title": paper_title,
        "retrieved_chunks": len(results),
        "top_k": request.top_k,
        "queries": [
            f"{paper_title} {focus}"
            for focus in _STRUCTURED_EXTRACTION_FOCI
        ],
    }

    if not results:
        _record_metrics(
            request_id=request_id,
            endpoint="/extract/structured",
            outcome="insufficient_evidence",
            provider=None,
            queue_wait_ms=0.0,
            ttft_ms=None,
            total_ms=round((time.perf_counter() - started) * 1000, 2),
            retry_count=0,
            http_status=200,
            error_category=None,
            usage=None,
            fallback_used=False,
        )
        response.headers["X-Relay-Provider"] = "none"
        response.headers["X-Relay-Fallback"] = "false"
        response.headers["X-Relay-Queue-Wait-Ms"] = "0"
        response.headers["X-Relay-Retry-Count"] = "0"
        return {
            "status": "insufficient_evidence",
            "paper_id": paper_id,
            "paper_title": paper_title,
            "extraction": None,
            "message": (
                "No evidence for the selected paper was retrieved. "
                "No structured extraction was generated."
            ),
            "metadata": {
                **retrieval_metadata,
                "model": MODEL_NAME,
                "provider": None,
                "evidence_count": 0,
                "evidence_ids": [],
                "request_id": request_id,
                "total_ms": round(
                    (time.perf_counter() - started) * 1000, 2
                ),
            },
            "evidence": [],
        }

    api_key = os.getenv("GROQ_API_KEY")

    if provider_manager.primary_provider == "groq" and not api_key:
        error = ProviderError(
            "Groq API key is missing.",
            category="auth",
            retryable=False,
            status_code=503,
            provider="groq",
        )
        return _provider_error_response(
            error, request_id, endpoint="/extract/structured"
        )

    provider_request, evidence_map = _build_structured_request(
        paper_title, results
    )

    queue_wait_ms = 0.0
    ticket = None

    try:
        ticket = await request_admission.acquire(request_id)
        queue_wait_ms = ticket.queue_wait_ms
    except QueueFullError as exc:
        error = ProviderError(
            str(exc),
            category="queue_full",
            retryable=True,
            status_code=429,
            retry_after=exc.retry_after,
            provider=provider_manager.primary_provider,
        )
        return _provider_error_response(
            error, request_id, endpoint="/extract/structured"
        )
    except QueueTimeoutError as exc:
        error = ProviderError(
            str(exc),
            category="queue_timeout",
            retryable=True,
            status_code=503,
            retry_after=exc.retry_after,
            provider=provider_manager.primary_provider,
        )
        return _provider_error_response(
            error, request_id, endpoint="/extract/structured"
        )

    deadline = time.monotonic() + provider_config.request_timeout_seconds
    provider_result = None

    try:
        try:
            provider_result = await asyncio.wait_for(
                asyncio.to_thread(
                    provider_manager.generate,
                    provider_request,
                    api_key,
                    deadline,
                ),
                timeout=provider_config.request_timeout_seconds + 5.0,
            )
        except asyncio.TimeoutError:
            error = ProviderError(
                "Structured extraction timed out while waiting for the provider.",
                category="timeout",
                retryable=False,
                status_code=504,
                provider=provider_manager.primary_provider,
            )
            return _provider_error_response(
                error,
                request_id,
                endpoint="/extract/structured",
                queue_wait_ms=queue_wait_ms,
            )
        except ProviderError as error:
            return _provider_error_response(
                error,
                request_id,
                endpoint="/extract/structured",
                queue_wait_ms=queue_wait_ms,
            )
        except Exception as error:
            provider_error = classify_exception(
                error, provider=provider_manager.primary_provider
            )
            return _provider_error_response(
                provider_error,
                request_id,
                endpoint="/extract/structured",
                queue_wait_ms=queue_wait_ms,
            )
    finally:
        if ticket is not None:
            await request_admission.release()

    if provider_result.finish_reason == "length":
        return _structured_error_response(
            request_id,
            category="truncated_model_response",
            message=(
                "The model response hit the completion token limit before "
                "the structured JSON was complete. The partial output was "
                "rejected."
            ),
            status_code=502,
            details=[
                {
                    "finish_reason": provider_result.finish_reason,
                    "completion_tokens": (
                        (provider_result.usage or {}).get("completion_tokens")
                    ),
                    "max_completion_tokens": (
                        provider_request.max_completion_tokens
                    ),
                }
            ],
            provider=provider_result.provider,
            queue_wait_ms=queue_wait_ms,
            provider_result=provider_result,
        )

    try:
        extraction = parse_structured_response(provider_result.answer)
        extraction, grounding = validate_extraction_grounding(
            extraction,
            evidence_map,
            paper_title,
        )
    except StructuredExtractionError as exc:
        return _structured_error_response(
            request_id,
            category=exc.category,
            message=str(exc),
            status_code=502,
            details=exc.details,
            provider=provider_result.provider,
            queue_wait_ms=queue_wait_ms,
            provider_result=provider_result,
        )

    metadata = {
        **retrieval_metadata,
        "model": provider_result.model,
        "provider": provider_result.provider,
        "finish_reason": provider_result.finish_reason,
        "evidence_count": len(evidence_map),
        "evidence_ids": list(evidence_map.keys()),
        "validated_evidence_ids": grounding["evidence_ids"],
        "source_corrections": grounding["source_corrections"],
        "title_normalized": grounding["title_normalized"],
        "request_id": request_id,
        "fallback_used": provider_result.fallback_used,
        "retry_count": provider_result.retry_count,
        "queue_wait_ms": queue_wait_ms,
        "ttft_ms": provider_result.ttft_ms,
        "total_ms": provider_result.total_ms,
        "usage": provider_result.usage,
    }

    _record_metrics(
        request_id=request_id,
        endpoint="/extract/structured",
        outcome="success",
        provider=provider_result.provider,
        queue_wait_ms=queue_wait_ms,
        ttft_ms=provider_result.ttft_ms,
        total_ms=provider_result.total_ms,
        retry_count=provider_result.retry_count,
        http_status=200,
        error_category=None,
        usage=provider_result.usage,
        fallback_used=provider_result.fallback_used,
    )

    response.headers["X-Relay-Provider"] = provider_result.provider
    response.headers["X-Relay-Fallback"] = str(
        provider_result.fallback_used
    ).lower()
    response.headers["X-Relay-Queue-Wait-Ms"] = str(queue_wait_ms)
    response.headers["X-Relay-Retry-Count"] = str(
        provider_result.retry_count
    )

    return {
        "status": "success",
        "paper_id": paper_id,
        "paper_title": paper_title,
        "extraction": extraction.model_dump(),
        "metadata": metadata,
        "evidence": _evidence_payload(evidence_map),
    }


# --------------------------------------------------
# 12. PDF UPLOAD ENDPOINT
# --------------------------------------------------

def _format_size_limit(limit: int) -> str:
    if limit >= 1024 * 1024:
        return f"{limit / (1024 * 1024):.1f} MB"
    if limit >= 1024:
        return f"{limit / 1024:.1f} KB"
    return f"{limit} bytes"


async def _read_upload_with_limit(file: UploadFile, limit: int) -> bytes:
    """Read an upload without buffering more than the configured limit."""
    contents = bytearray()
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        contents.extend(chunk)
        if len(contents) > limit:
            raise HTTPException(
                status_code=413,
                detail=(
                    "Uploaded file exceeds the maximum allowed size of "
                    f"{_format_size_limit(limit)}."
                ),
            )
    return bytes(contents)


@app.post("/upload")
async def upload_pdf(
    http_request: Request,
    file: UploadFile = File(...),
):
    """Upload and process a research paper PDF."""
    global chunks, retriever

    request_id = _request_id(http_request)
    raw_filename = file.filename or "uploaded_paper.pdf"
    filename = (
        Path(raw_filename.replace("\\", "/")).name or "uploaded_paper.pdf"
    )

    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Invalid file type. Only PDF documents are supported.",
        )

    ticket = None
    try:
        try:
            ticket = await upload_admission.acquire(request_id)
        except QueueFullError as exc:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": str(exc),
                    "code": "queue_full",
                    "request_id": request_id,
                },
                headers={"Retry-After": str(exc.retry_after)},
            )
        except QueueTimeoutError as exc:
            return JSONResponse(
                status_code=503,
                content={
                    "detail": str(exc),
                    "code": "queue_timeout",
                    "request_id": request_id,
                },
                headers={"Retry-After": str(exc.retry_after)},
            )

        try:
            file_bytes = await _read_upload_with_limit(
                file, MAX_UPLOAD_BYTES
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Failed to read uploaded file: {exc}",
            )

        if not file_bytes:
            raise HTTPException(
                status_code=400,
                detail="Uploaded file is empty (0 bytes).",
            )

        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(
                    process_uploaded_pdf,
                    file_bytes=file_bytes,
                    original_filename=filename,
                    project_root=PROJECT_ROOT,
                    allowed_paper_ids=APPROVED_PAPER_IDS,
                    allowed_arxiv_ids=APPROVED_ARXIV_IDS,
                ),
                timeout=120,
            )
        except DocumentValidationError as exc:
            message = str(exc)
            status_code = (
                413
                if "exceeds the" in message.lower()
                and "limit" in message.lower()
                else 400
            )
            raise HTTPException(
                status_code=status_code,
                detail=message,
            )
        except asyncio.TimeoutError:
            raise HTTPException(
                status_code=504,
                detail="Upload processing timed out.",
            )
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Error processing document: {exc}",
            )

        if not result.is_duplicate:
            with index_lock:
                chunks.extend(result.chunks)
                retriever = BM25Retriever(chunks)
                total_chunks = len(chunks)
        else:
            with index_lock:
                total_chunks = len(chunks)

        return {
            "status": result.status,
            "paper_id": result.paper_id,
            "title": result.title,
            "filename": result.filename,
            "arxiv_id": result.arxiv_id,
            "version": result.version,
            "page_count": result.page_count,
            "non_empty_page_count": result.non_empty_page_count,
            "chunk_count": result.chunk_count,
            "is_duplicate": result.is_duplicate,
            "message": result.message,
            "total_chunks": total_chunks,
            "indexed": not result.is_duplicate,
            "request_id": request_id,
        }
    finally:
        if ticket is not None:
            await upload_admission.release()


# --------------------------------------------------
# 12. CORPUS LIBRARY ENDPOINT
# --------------------------------------------------

@app.get("/papers")
def list_papers():
    """Return all indexed papers in the research corpus with real document statistics."""
    corpus_papers = get_all_corpus_documents(PROJECT_ROOT)
    with index_lock:
        total_chunks = len(chunks)
    return {
        "papers": corpus_papers,
        "total_papers": len(corpus_papers),
        "total_chunks": total_chunks,
    }
