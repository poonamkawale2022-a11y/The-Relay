# The Relay — AI Research Assistant

The Relay is a grounded research assistant over a small, fixed corpus of three
AI papers. It combines deterministic BM25 retrieval with a Groq-hosted language
model so that answers and structured analyses are tied to retrieved evidence
rather than free-form model knowledge.

The project exists as an internship portfolio piece focused on practical AI
engineering: retrieval-augmented generation (RAG), structured JSON output,
schema validation, evidence-grounding checks, provider resilience, and a
dark-academic React interface.

## Corpus

The assignment corpus is intentionally limited to:

| Paper | Paper ID | Chunks |
| --- | --- | --- |
| Attention Is All You Need (v7) | `attention_is_all_you_need_v7` | 24 |
| Moshi: a speech-text foundation model for real-time dialogue (v1) | `moshi_v1` | 110 |
| Dynamic Chunking for End-to-End Hierarchical Sequence Modeling (v2) | `dynamic_chunking_v2` | 76 |
| **Total** | | **210** |

`data/chunks.json` is the retrieval corpus and `data/extracted_pages.json`
contains the page-level extraction metadata. `rag.pdf` is not part of the
corpus and must not be ingested.

## Key Features

- **Grounded question answering** at `POST /ask` and
  `POST /ask/stream`, with inline evidence IDs and citation validation.
- **Structured research extraction** at `POST /extract/structured`. One
  approved paper is selected, evidence is retrieved only from that paper, and
  the model must return strict JSON matching a Pydantic schema.
- **Evidence-ID validation.** Every `supporting_evidence[].evidence_id` must
  refer to a chunk that was actually retrieved for the selected paper. Unknown
  IDs reject the extraction instead of being displayed as real citations.
- **Malformed-output rejection.** Markdown fences are stripped, leading
  commentary is tolerated, and malformed JSON or schema violations return a
  clear `502` error. Invalid output is never replaced with fabricated content.
- **Insufficient-evidence handling.** If no paper-scoped chunks are retrieved,
  the API returns `status: "insufficient_evidence"` with `extraction: null`
  rather than inventing an analysis.
- **Provider resilience.** Existing retry/backoff, rate-limit handling,
  timeouts, circuit breaking, and optional stand-in-provider logic are reused.
- **Admission control and metrics.** Bounded concurrency, queue timeouts, and
  bounded request metrics continue to protect the service.
- **Dark academic UI** with charcoal/obsidian surfaces, gold/brass accents,
  serif headings, loading states, error states, evidence inspection, and
  clipboard export of the validated JSON.

## Architecture

```mermaid
flowchart LR
    U[User] --> F[React + Vite UI]
    F -->|POST /api/* or VITE_API_BASE_URL| A[FastAPI backend]
    A --> AC[Admission controller + metrics]
    A --> R[BM25 retriever]
    R --> C[(data/chunks.json<br/>210 chunks)]
    A --> E[Evidence preparation<br/>E1 ... En]
    E --> P[Prompt builder]
    P --> G[Groq provider manager<br/>retry, timeout, circuit breaker]
    G --> J[Raw model response]
    J --> V[Pydantic schema validation]
    V --> ID[Evidence-ID + source validation]
    ID --> A
    A --> F
```

### Structured extraction workflow

1. The frontend loads `/papers` and shows the approved papers.
2. The user selects one paper and chooses **Extract Research**.
3. The backend validates the paper ID against the approved corpus.
4. Four paper-scoped BM25 queries are issued for research problem,
   methodology, contributions, and limitations. Results are merged, deduplicated
   by chunk ID, ranked, and capped by `top_k`.
5. Retrieved chunks receive evidence IDs (`E1`, `E2`, ...) using the existing
   evidence preparation logic.
6. The prompt requires JSON only and forbids outside knowledge or invented
   citations.
7. The raw response is cleaned (optional code fences are removed), parsed, and
   validated with Pydantic.
8. Every evidence ID is checked against the retrieved chunk map. `source` and
   `paper_title` are normalized to the actual paper metadata.
9. The validated extraction, evidence metadata, and provider metadata are
   returned. Malformed output, invalid IDs, provider failure, timeout, and rate
   limiting return explicit errors.

## Technology Stack

- **Backend:** Python, FastAPI, Pydantic v2, Groq Python client, httpx,
  python-dotenv, pytest.
- **Retrieval:** deterministic BM25 implementation in
  `backend/app/pipeline/retrieval.py`, no embeddings required.
- **Document processing:** PyMuPDF / pymupdf4llm and the existing chunking
  pipeline.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, lucide-react,
  react-markdown.
- **Resilience:** existing admission controller, retry/backoff, circuit breaker,
  request metrics, and optional stand-in provider.

## Project Layout

```text
The-Relay/
├── backend/
│   ├── app/
│   │   ├── main.py                       # FastAPI routes and orchestration
│   │   ├── pipeline/retrieval.py         # BM25 retriever + chunk loading
│   │   ├── services/document_service.py  # PDF upload and corpus persistence
│   │   ├── services/provider_resilience.py
│   │   ├── services/runtime.py           # admission control + metrics
│   │   └── services/structured_extraction.py
│   └── tests/                            # backend unit tests
├── data/
│   ├── chunks.json                       # 210-chunk corpus
│   └── extracted_pages.json
├── frontend/
│   ├── src/components/views/ExtractorView.tsx
│   ├── src/services/api.ts
│   └── src/types/api.ts
├── papers/                               # the three source PDFs
├── tests/                                # API/pipeline test suite
├── .env.example
├── requirements.txt
├── render.yaml
└── README.md
```

## Local Setup

### Prerequisites

- Python 3.11+ (the project is commonly run with a local `.venv`)
- Node.js 18+ and npm
- A Groq API key for live model calls

### Backend

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GROQ_API_KEY` in `.env`. Do not commit `.env`.

Start the API:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend --port 8000
```

Health check: <http://127.0.0.1:8000/health>

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

The Vite dev server proxies `/api`, `/health`, `/retrieve`, and `/ask` to
`http://127.0.0.1:8000`. Override with `VITE_API_TARGET` if needed.

## Environment Variables

Copy `.env.example` to `.env` and fill in values. Never commit real secrets.

| Variable | Purpose |
| --- | --- |
| `GROQ_API_KEY` | Required for live Groq model calls. |
| `RELAY_ALLOWED_ORIGINS` | Comma-separated origins allowed by CORS for split deployments. |
| `RELAY_MAX_CONCURRENT_REQUESTS` | Maximum concurrent LLM requests. |
| `RELAY_MAX_QUEUE_SIZE` | Maximum queued requests. |
| `RELAY_QUEUE_TIMEOUT_SECONDS` | Maximum queue wait before rejection. |
| `RELAY_UPLOAD_TIMEOUT_SECONDS` | Upload processing timeout. |
| `RELAY_PROVIDER_MAX_ATTEMPTS` | Provider retry attempts. |
| `RELAY_PROVIDER_BACKOFF_BASE_SECONDS` | Retry backoff base. |
| `RELAY_PROVIDER_BACKOFF_MAX_SECONDS` | Retry backoff ceiling. |
| `RELAY_PROVIDER_BACKOFF_JITTER` | Retry backoff jitter. |
| `RELAY_CIRCUIT_FAILURE_THRESHOLD` | Failures before circuit opens. |
| `RELAY_CIRCUIT_COOLDOWN_SECONDS` | Circuit cooldown. |
| `RELAY_REQUEST_TIMEOUT_SECONDS` | Provider request timeout. |
| `RELAY_PROVIDER` | `groq` (default) or optional `standin`. |
| `RELAY_STANDIN_ENABLED` | Enables the synthetic stand-in provider. |
| `RELAY_ALLOW_STANDIN_FALLBACK` | Allows fallback to the stand-in provider. |
| `RELAY_STANDIN_MODE` | Stand-in behavior used for resilience/load tests. |
| `RELAY_STANDIN_MODEL` | Display name for the stand-in provider. |
| `VITE_API_BASE_URL` | Frontend API base. Leave unset for `/api` proxy; set to backend URL for split deployment. |
| `VITE_API_TARGET` | Vite dev proxy target. |

## API Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Service banner. |
| `GET` | `/health` | Health, model, corpus, concurrency, provider state. |
| `GET` | `/ops/summary` | Runtime metrics and corpus summary. |
| `POST` | `/retrieve` | BM25 retrieval only. |
| `POST` | `/ask` | Grounded RAG answer with citations. |
| `POST` | `/ask/stream` | SSE streaming answer. |
| `POST` | `/extract/structured` | Validated structured research extraction. |
| `GET` | `/papers` | Indexed paper list with real counts. |
| `POST` | `/upload` | Upload and index a PDF. |

### `POST /extract/structured`

Request:

```json
{
  "paper_id": "attention_is_all_you_need_v7",
  "top_k": 6
}
```

`top_k` defaults to `6`. If the estimated prompt plus reserved completion tokens
would exceed the configured Groq token-per-minute budget, the backend drops the
lowest-ranked evidence chunks before sending the request. This keeps the request
within the provider limit instead of retrying an oversized payload.

Success response shape:

```json
{
  "status": "success",
  "paper_id": "attention_is_all_you_need_v7",
  "paper_title": "Attention Is All You Need",
  "extraction": {
    "paper_title": "Attention Is All You Need",
    "research_problem": "...",
    "methodology": "...",
    "key_contributions": ["..."],
    "limitations": ["..."],
    "supporting_evidence": [
      {
        "claim": "...",
        "evidence_id": "E1",
        "source": "Attention Is All You Need"
      }
    ]
  },
  "metadata": {
    "model": "openai/gpt-oss-20b",
    "provider": "groq",
    "finish_reason": "stop",
    "evidence_count": 6,
    "evidence_ids": ["E1", "E2"],
    "validated_evidence_ids": ["E1", "E2"],
    "request_id": "...",
    "retry_count": 0,
    "total_ms": 1234.5,
    "usage": {
      "prompt_tokens": 1000,
      "completion_tokens": 300,
      "total_tokens": 1300
    }
  },
  "evidence": [
    {
      "evidence_id": "E1",
      "chunk_id": "...",
      "source": "Attention Is All You Need",
      "page": 2,
      "score": 12.3,
      "excerpt": "..."
    }
  ]
}
```

The values above are **illustrative only**. They are not a saved real
extraction. Actual responses come from the live backend and Groq call.

Common errors:

| Condition | HTTP status | Error category |
| --- | --- | --- |
| Unknown paper ID | `404` | — |
| No retrieved evidence | `200` with `status: "insufficient_evidence"` | — |
| Model JSON malformed or schema-invalid | `502` | `invalid_model_response` |
| Model response truncated by completion limit | `502` | `truncated_model_response` |
| Model cites unretrieved evidence IDs | `502` | `invalid_evidence` |
| Provider per-minute rate limit | `429` | `rate_limit` |
| Provider daily quota exhausted | `429` | `quota_exhausted` |
| Request exceeds provider token budget | `413` | `request_too_large` |
| Provider timeout | `504` | `timeout` |
| Provider unavailable | `503` | `server_error` / `unavailable` |
| Missing Groq API key | `503` | `auth` |

Provider errors include `limit_scope` when the provider reports one (`tpm`,
`rpm`, `tpd`, `rpd`, or `daily`) and a `retry_count` showing how many provider
attempts were made.

## Testing

Run the backend suite (LLM calls are mocked in tests; real credits are not
consumed):

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Run Python compilation checks:

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend tests experiments
```

Build the frontend for production:

```powershell
cd frontend
npm run build
```

There is currently no separate lint script configured in `package.json`; the
production build runs TypeScript compilation (`tsc -b`) before Vite.

Local verification during this upgrade:

- Backend test suite: **211 passed** (includes the new structured-extraction
  and provider-classification tests).
- Frontend production build: **succeeded**.
- Python compilation checks: **succeeded**.
- Live Groq smoke test: **succeeded** against
  `openai/gpt-oss-20b` for `attention_is_all_you_need_v7` with `top_k=6`.
  The response was schema-valid, contained 7 supporting-evidence items, and
  used 6,116 total tokens. This was a single manual verification call, not a
  repeated benchmark.

These results are from a local Windows environment and are not a claim of
continuous integration or production deployment.

## Structured Extraction Test Coverage

`tests/test_structured_extraction.py` covers:

- valid structured extraction and response schema
- fenced JSON and prose-wrapped JSON parsing
- malformed and truncated JSON
- missing required fields
- invalid/unretrieved evidence IDs
- insufficient retrieval results
- unsupported paper identifier
- provider timeout
- provider unavailable
- rate-limit response with `Retry-After`
- daily quota versus per-minute rate-limit classification
- request-too-large handling and token-budget trimming
- missing API key
- existing `/ask` regression
- source/title grounding normalization

## Deployment

No live deployment is verified in this repository. The configuration below is
prepared for deployment but has not been applied.

### Backend (Render example)

`render.yaml` is provided at the repository root. It uses:

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --app-dir backend`
- Health check: `/health`

Manual steps:

1. Create a Render Web Service from the GitHub repository.
2. Set the build and start commands above if Render does not apply
   `render.yaml`.
3. Add `GROQ_API_KEY` as a secret environment variable.
4. Set `RELAY_ALLOWED_ORIGINS` to the exact frontend origin, for example
   `https://your-frontend.vercel.app`.
5. Deploy and confirm `GET /health` returns `status: "healthy"`.

### Frontend (Vercel example)

`frontend/vercel.json` is provided. Manual steps:

1. Import the repository into Vercel.
2. Set the project root to `frontend`.
3. Build command: `npm run build`; output directory: `dist`.
4. Set `VITE_API_BASE_URL` to the deployed backend URL, for example
   `https://the-relay-api.onrender.com`.
5. Add the frontend origin to the backend's `RELAY_ALLOWED_ORIGINS`.
6. Redeploy after changing `VITE_API_BASE_URL`, because Vite embeds it at build
   time.

Do not commit `GROQ_API_KEY` or paste it into source files. Use the hosting
provider's secret manager.

## Current Limitations

- Retrieval is BM25 keyword matching, not dense embedding retrieval or reranking.
- Evidence validation confirms that cited IDs exist in retrieved chunks. It does
  **not** prove full semantic entailment of every claim; the UI states this.
- The structured extractor is optimized for the three approved papers and the
  fixed 210-chunk assignment corpus.
- Extraction results are returned to the client but are not persisted.
- The optional stand-in provider returns plain text for QA/load testing. If it is
  configured as the primary provider, structured extraction will reject its
  non-JSON output as `invalid_model_response`.
- There is no authentication or per-user quota layer; protection is limited to
  in-process concurrency, queueing, retries, and rate-limit propagation.
- No live deployment is claimed or verified.

## Internship Application Summary

**Project:** The Relay — AI Research Assistant

**Resume-ready description:** Built a full-stack grounded research assistant that
combines deterministic BM25 retrieval, a Groq-hosted LLM, Pydantic schema
validation, evidence-ID verification, provider retry/rate-limit handling, and a
React/TypeScript dark-academic interface. Added a structured research extractor
that produces validated JSON for research problem, methodology, contributions,
limitations, and supporting evidence, while rejecting malformed output and
unsupported citations.

**Actual stack:** Python, FastAPI, Pydantic v2, Groq, BM25, PyMuPDF, pytest,
React 18, TypeScript, Vite, Tailwind CSS.

**Key AI engineering features:** RAG over a paper-scoped corpus, prompt
engineering for strict JSON, schema validation, evidence grounding checks,
timeout/retry/rate-limit handling, graceful failure modes, mocked automated
tests, and backend/frontend integration.

**GitHub:** <https://github.com/poonamkawale2022-a11y/The-Relay>

**Live demo:** Not verified / not claimed. Add a URL only after an actual
deployment passes the `/health` check and a real extraction test.

**Honest contribution note:**

- I used AI assistance to inspect the existing repository, draft the structured
  extraction service, UI, tests, and documentation.
- I reviewed the changes, ran the test suite and production build, and verified
  that the existing corpus and question-answering behavior remain intact.
- I am responsible for the final project decisions and for any further fixes;
  this work was not written entirely without AI assistance.
