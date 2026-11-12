# The Relay — Concurrency and Provider Resilience Report

## Scope

This report documents the implemented concurrency, provider-resilience, stand-in,
circuit-breaker, streaming, observability, and load-test work for The Relay.

The evidence corpus remains restricted to the three approved papers:

- `attention_is_all_you_need_v7` — arXiv:1706.03762v7
- `moshi_v1` — arXiv:2410.00037v1
- `dynamic_chunking_v2` — arXiv:2507.07955v2

Uploads outside this allowlist are rejected before indexing. Retrieval and answer
evidence are filtered to approved paper IDs.

## Implementation Summary

### Bounded concurrency

- Added per-event-loop `AdmissionController` with a bounded waiting queue.
- Default request limits: 4 active requests, 20 queued requests, 5 second queue
  timeout. All values are configurable through `RELAY_*` environment variables.
- Upload processing has its own admission controller: 1 active upload, 2 queued,
  10 second queue timeout.
- Queue overload returns explicit `429 queue_full` or `503 queue_timeout` responses
  with `Retry-After`; requests are not silently dropped.

### Provider resilience

- Added retry handling for configurable retryable provider failures, including
  rate limits, server errors, timeouts, and connection failures.
- Exponential backoff with jitter is capped and honors `Retry-After`.
- Daily-quota exhaustion is classified separately from per-minute rate limiting
  and is not retried when marked non-retryable.
- Added a circuit breaker with closed, open, and half-open states. Only one
  half-open probe is admitted at a time.
- Added an explicitly configured stand-in provider with normal, delayed,
  temporary-failure, rate-limit, quota-exhausted, refusal, streaming, slow, and
  unavailable modes.
- Stand-in fallback is never automatic. It requires both
  `RELAY_STANDIN_ENABLED=true` and `RELAY_ALLOW_STANDIN_FALLBACK=true`.

### API and UI behavior

- `/ask` now uses admission control and the resilient provider manager.
- `/ask/stream` provides server-sent events for `status`, `token`, `complete`, and
  `error`.
- Responses include provider, fallback, retry, queue-wait, timing, and request-ID
  fields.
- `/ops/summary` exposes bounded metrics, admission state, provider health, and
  circuit-breaker state.
- The frontend now streams answers and displays queued, processing, retrying,
  rate-limited, fallback, timeout, overload, and unavailable states.
- The frontend no longer performs a second `/retrieve` call to enrich citations;
  citation text and score are included in the answer response.

### Observability

- Bounded in-memory metrics store: 500 recent records.
- Tracks outcomes, providers, fallbacks, retries, queue wait, TTFT, total latency,
  and recent errors.
- Metrics never include full user questions or answers.
- Request IDs are attached to response headers and error payloads.

## Automated Verification

Executed from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm run build --prefix frontend
```

Results:

- Backend: **228 passed**, 1 deprecation warning.
- Frontend: **build passed** (`tsc -b && vite build`).
- Warning: Starlette deprecation notice about the current `httpx` test client.

New coverage includes:

- Retry-after parsing and retry-delay selection.
- Rate-limit vs daily-quota classification.
- Retryable server, timeout, auth, and connection failures.
- Circuit opening, half-open single-probe behavior, and recovery.
- Provider retries and retry counts.
- Explicit stand-in fallback and no-fallback behavior.
- Stand-in temporary-failure recovery.
- Primary and stand-in both unavailable.
- Bounded admission queue, queue-full, and queue-timeout behavior.
- Bounded metrics store and percentile summaries.
- `/ask` stand-in execution and metrics recording.
- Fallback response headers.
- API queue overload response.
- `/ask/stream` status, token, and completion events.
- Upload rejection outside the approved corpus.

## Load-Test Method

Client:

```text
experiments/load_test_relay.py
```

The client sends real HTTP requests to a running Relay backend, records per-request
HTTP status, business status, provider, fallback, queue wait, latency, and error
category, and writes raw results to `results/`.

Environment:

- Windows development host.
- Local uvicorn server on `127.0.0.1`.
- Stand-in provider used for deterministic load scenarios.
- One separate real-provider smoke request used the configured Groq key.
- Neo4j was not connected; graph ingestion/query load was not exercised.

## Measured Results

All figures below are from the saved JSON files in `results/`.

### Baseline, concurrency 1

Config: 4 active, 20 queued, stand-in normal.

| Metric | Result |
|---|---:|
| Requests | 20 |
| HTTP 200 | 20 |
| Useful answers | 20 |
| Transport errors | 0 |
| Wall time | 1.219 s |
| Throughput | 16.41 req/s |
| Latency p50 / p95 / p99 | 59.00 / 101.79 / 102.38 ms |
| Queue wait p95 | 0.20 ms |

Saved as `results/load_baseline_c1.json`.

### Concurrency 20

Config: 8 active, 32 queued, stand-in normal.

| Metric | Result |
|---|---:|
| Requests | 60 |
| HTTP 200 | 60 |
| Useful answers | 60 |
| Transport errors | 0 |
| Wall time | 3.847 s |
| Throughput | 15.59 req/s |
| Latency p50 / p95 / p99 | 1301.63 / 1575.97 / 1731.49 ms |
| Queue wait p95 | 0.30 ms |

Saved as `results/load_concurrency_20.json`.

All requests completed successfully. Latency increased at higher concurrency on this
local host, while measured admission queue wait remained low.

### Burst 100, fast stand-in

Config: 4 active, 20 queued, 1 second queue timeout, stand-in normal.

| Metric | Result |
|---|---:|
| Requests | 100 |
| HTTP 200 | 100 |
| Useful answers | 100 |
| Transport errors | 0 |
| Wall time | 5.135 s |
| Throughput | 19.47 req/s |
| Latency p50 / p95 / p99 | 2700.20 / 5011.73 / 5063.09 ms |
| Queue wait p95 | 137.22 ms |

Saved as `results/load_burst_100.json`.

Because the stand-in completed quickly, this scenario did not create sustained queue
pressure. The explicit overload scenario below does.

### Bounded queue overload

Config: 4 active, 20 queued, 1 second queue timeout, stand-in delayed by 250 ms.

| Metric | Result |
|---|---:|
| Requests | 100 |
| HTTP 200 | 59 |
| HTTP 429 | 17 |
| HTTP 503 | 24 |
| Transport errors | 0 |
| Wall time | 5.347 s |
| Throughput | 18.70 req/s |
| Latency p50 / p95 / p99 | 2795.05 / 5041.92 / 5144.61 ms |
| Queue wait p95 | 1044.82 ms |
| Error categories | `queue_full` 17, `queue_timeout` 24 |

Saved as `results/load_bounded_queue_overload.json`.

This confirms the queue is bounded and overload is surfaced explicitly as HTTP
responses rather than unbounded waiting or silent loss.

### Sustained 5 requests/second

Config: 8 active, 32 queued, stand-in normal, client launch rate 5 req/s.

| Metric | Result |
|---|---:|
| Requests | 30 |
| HTTP 200 | 30 |
| Useful answers | 30 |
| Transport errors | 0 |
| Wall time | 5.829 s |
| Throughput | 5.15 req/s |
| Latency p50 / p95 / p99 | 32.27 / 69.63 / 72.45 ms |
| Queue wait p95 | 0.14 ms |

Saved as `results/load_sustained_5rps.json`.

### Provider rate limit

Config: stand-in mode `rate_limit`, 3 attempts, 50 ms backoff base, 50 ms retry-after.

| Metric | Result |
|---|---:|
| Requests | 5 |
| HTTP 429 | 5 |
| Useful answers | 0 |
| Transport errors | 0 |
| Latency p95 | 264.16 ms |
| Error category | `rate_limit` 5 |

Saved as `results/load_rate_limit.json`.

The API returned controlled rate-limit errors. The client summary does not report
provider attempt counts for error responses, so no retry-attempt total is claimed
for this scenario; retry counting is covered by automated tests.

### Temporary provider failure and recovery

Config: stand-in mode `temporary_failure`, 1 injected failure, 3 attempts, 50 ms
backoff base, no warmup requests.

| Metric | Result |
|---|---:|
| Requests | 5 |
| HTTP 200 | 5 |
| Useful answers | 5 |
| Transport errors | 0 |
| Latency p95 | 224.68 ms |
| Client-reported retries | 1 |

Saved as `results/load_temporary_failure_recovery.json`.

The first request recovered after one retry; subsequent requests succeeded normally.

### Provider unavailable

Config: stand-in mode `unavailable`, 3 attempts, 50 ms backoff base, no fallback.

| Metric | Result |
|---|---:|
| Requests | 3 |
| HTTP 503 | 3 |
| Useful answers | 0 |
| Transport errors | 0 |
| Latency p95 | 318.90 ms |
| Error category | `server_error` 3 |

Saved as `results/load_provider_unavailable.json`.

Failures were controlled HTTP 503 responses, not hangs or transport failures.

### Live streaming smoke test

A live `/ask/stream` request was sent to a stand-in-backed uvicorn server.

| Check | Result |
|---|---|
| HTTP status | 200 |
| Content type | `text/event-stream; charset=utf-8` |
| `status`/`token`/`complete` events | present |
| Completion provider | `stand-in` |
| Completion `request_id` | present |
| Completion usage fields | present with null token counts for stand-in |

This validates the live SSE endpoint in addition to the automated streaming test.

### Real-provider smoke test

One request was sent to the configured Groq provider with no stand-in fallback.

| Metric | Result |
|---|---:|
| Requests | 1 |
| HTTP 200 | 1 |
| Useful answers | 1 |
| Provider | `groq` |
| Fallback used | false |
| Retries | 0 |
| Latency | 2021.98 ms |

Saved as `results/load_real_provider_smoke.json`.

This is a single connectivity/smoke observation, not a provider benchmark or a
sustained real-provider load test. No token-usage claim is made here.

## Limitations

- The stand-in is deterministic test infrastructure, not a language model. Its
  outputs do not measure semantic answer quality.
- Load tests ran against a local Windows development server. They do not model
  production network latency, proxy behavior, or multi-instance deployment.
- The real-provider check was a single request. No sustained real-provider load was
  run because it would consume quota and could trigger real rate limits.
- Daily-quota exhaustion and “both providers unavailable” are covered by automated
  tests with synthetic failures, not by deliberately exhausting a live provider.
- Neo4j was not connected, so graph ingestion and graph-query load were not measured.
- The metrics store is intentionally in-memory and process-local. It is not a
  replacement for persistent production monitoring.
- No secrets, API keys, or private user questions/answers are included in results or
  this report.

## Reproduction

Start a stand-in server with bounded concurrency:

```powershell
$env:RELAY_PROVIDER='standin'
$env:RELAY_STANDIN_MODE='normal'
$env:RELAY_MAX_CONCURRENT_REQUESTS='4'
$env:RELAY_MAX_QUEUE_SIZE='20'
$env:RELAY_QUEUE_TIMEOUT_SECONDS='5'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run a load scenario in another terminal:

```powershell
.\.venv\Scripts\python.exe experiments\load_test_relay.py `
  --base-url http://127.0.0.1:8000 `
  --requests 20 `
  --concurrency 1 `
  --label local_run
```

For first-failure scenarios, use `--warmup 0` so the injected failure is not consumed
by warmup traffic.
