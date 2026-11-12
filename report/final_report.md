# The Relay: Concurrency, Resilience, and Retrieval

## 1. What I built and why.
I built a FastAPI RAG service over three approved papers: *Attention Is All You Need* (`attention_is_all_you_need_v7`, 1706.03762v7), *Moshi* (`moshi_v1`, 2410.00037v1), and *Dynamic Chunking* (`dynamic_chunking_v2`, 2507.07955v2). `data/chunks.json` contains 210 approved chunks. BM25 returns five chunks by default, and answers must cite retrieved evidence or explicitly refuse. The service bounds work with an admission queue (4 active, 20 queued, 5 s queue timeout), retries provider failures with capped exponential backoff and jitter, opens a circuit breaker after repeated failures, and streams status/token/complete/error events over SSE. `/ops/summary` exposes bounded metrics without storing full questions or answers. The knowledge-graph UI/API was out of scope and has been removed. The `/ask` path invokes a registered `search_approved_papers` tool that filters results to the approved papers; this is deterministic function-tool invocation, not an LLM tool-selection loop.

## 2. The real service and my stand-in.
The real provider is Groq `openai/gpt-oss-20b`. Table 1 records each documented limit, how it was found, and confidence; these are not measurements. The saved real evaluations completed. I did not save a real quota-exhaustion run, so I do not claim a measured real daily limit; the stand-in exercises the daily-budget path. The stand-in is a deterministic, local provider that quotes retrieved evidence instead of reasoning. It exercises admission, retries, overload, rate limits, daily budgets, streaming, and UI states, but its answer quality is not evidence about Groq.

**Table 1. Real service limits: values, provenance, and confidence**

| Limit | Value | How found | Confidence |
|---|---:|---|---|
| Requests per minute | 30 | Groq rate-limit documentation supplied with the assignment | Documented; not independently measured |
| Requests per day | 1,000 | Groq rate-limit documentation supplied with the assignment | Documented; not independently measured |
| Tokens per minute | 8,000 | Groq rate-limit documentation supplied with the assignment | Documented; not independently measured |
| Tokens per day | 200,000 | Groq rate-limit documentation supplied with the assignment | Documented; not independently measured |

## 3. Results.
Load tests used in-process uvicorn on an ephemeral port against the stand-in. Real tests used Groq with a 26 s gap between calls. All figures below come from saved JSON under `results/raw/`. The CSV audit found 338 rows with 338 unique IDs and the exact 12 columns. Every CSV row maps to a selected raw record; there are no duplicate IDs, and a clean rebuild from the canonical raw inputs reproduces the same 338 rows exactly. `results/raw/` now holds 32 JSON files and 912 records in total (579 unique IDs; 333 older records have no IDs); the 12 canonical input files account for the 338 CSV rows, and the rest are preserved verification or exploratory runs.

**Table 2a. Latency by load scenario, real versus stand-in**

| Scenario | Source | Requests / OK | p50 total (ms) | p95 total (ms) | p95 TTFT (ms) | p95 queue (ms) |
|---|---|---:|---:|---:|---:|---:|
| Steady, 2/s | stand-in | 30 / 30 | 78.85 | 156.13 | 135.89 | 0.17 |
| Burst, concurrency 30 | stand-in | 60 / 40 | 2314.93 | 5157.35 | 5083.66 | 2913.77 |
| Sustained overload | stand-in | 80 / 16 | 5769.06 | 8451.31 | 8900.31 | 1998.19 |
| Per-minute limit halved | stand-in | 30 / 15 | 62.26 | 160.19 | 279.03 | 0.20 |
| Daily budget exhausted | stand-in | 6 / 0 | 175.19 | 379.11 | not measured | 0.29 |
| Real smoke (observed 2021.98 ms) | real | 1 / 1 | not measured | not measured | not measured | not measured |

*p50 and p95 are nearest-rank over saved per-request records; `not measured` means the sample cannot support the statistic or no successful first token exists. The real smoke sample is n=1, so only its observed total is reported, not a p50/p95.*

**Table 2b. Outcomes, retries, queueing, tokens, and cost**

| Scenario | OK | Rate-limited | Timeout | Gave up/other surfaced | Retries | p95 queue (ms) | Tokens / cost |
|---|---:|---:|---:|---|---:|---:|---|
| Steady, 2/s | 30 | 0 | 0 | 0 | 0 | 0.17 | not reported / not measured |
| Burst, concurrency 30 | 40 | 0 | 0 | 20 `queue_full` | 0 | 2913.77 | not reported / not measured |
| Sustained overload | 16 | 0 | 4 | 40 `queue_full`; 20 `queue_timeout` | 0 | 1998.19 | not reported / not measured |
| Per-minute limit halved | 15 | 15 | 0 | 0 | 0 | 0.20 | not reported / not measured |
| Daily budget exhausted | 0 | 0 | 0 | 6 `quota_exhausted` | 0 | 0.29 | not reported / not measured |
| Real smoke | 1 | 0 | 0 | 0 | 0 | 0.24 | not reported / not measured |

*Stand-in and smoke records do not report token usage, so cells say `not reported`, not zero. Dollar cost was not measured because no billing data or pricing was applied. The 15-question real baseline made 14 provider calls, with 12 answerable successes, 3 correct refusals, 0 provider errors, and mean usage 3377.21 tokens.*

Steady traffic is fast. Burst and sustained pressure are rejected explicitly rather than silently dropped. The half-limit run admitted exactly 15 requests in 58.1 s. The daily-budget run failed all six requests with zero retries in 0.675 s.

Fresh stand-in admission checks reproduce the contract: 5 and 10 simultaneous requests all succeeded (peak active 4; peak waiting 1 and 6, p95 queue 162.07 and 363.12 ms); a 30-request burst gave 28 successes and 2 `queue_full` (peak waiting 20); a 40-request saturation gave 16 successes, 16 `queue_full`, and 8 `queue_timeout` (peak active 4, waiting 20) (`results/raw/queue_verify_*.json`). Preserved earlier non-stream runs also check out: 50 concurrent produced 28×200 and 22×429 in 1.04 s; 50 sustained requests at concurrency 10 completed 50/50 in 26.20 s; the halved-rate run produced 5 successes, 1 `queue_timeout`, and 4 client `ReadTimeout`s in 30.11 s (`results/raw/standin_*.json`; the originals are JSON saved with a `.csv` extension and were left untouched).

The 15-question real baseline produced 12/12 correct answerable responses, 0 wrong, 3/3 correct refusals, and 0 provider errors. Mean usage was 3377.21 tokens. Mean TTFT was 8096.03 ms and p95 TTFT was 49581.39 ms (nearest-rank over 14 provider calls); mean total was 7973.48 ms. The saved run recognised citations in only 7/15 responses: Groq emitted Unicode brackets such as `【E1】`, while the old extractor accepted only ASCII brackets. I added Unicode/full-width bracket and dash normalisation plus a regression test. Re-parsing the saved answers with the fixed extractor raises recognition to 12/15, including five answerable responses previously marked uncited; this is an offline reparse of saved evidence, not a fresh provider run.

## 4. Where the time goes.
BM25 retrieval is cheap: 15.41 ms mean on the default stand-in configuration, rising to 29.85–33.23 ms for 250-token variants and reranking. Admission queueing becomes visible only under pressure: p95 queue wait was 2913.77 ms in the burst and 1998.19 ms in sustained overload. Provider time dominates real requests: 8096.03 ms mean TTFT and a 49581.39 ms p95 tail. The original provider call used a 60 s httpx timeout, leaving no room for the manager to return its own classified error. I raised the provider deadline to 120 s and added a 125 s outer SSE guard so the provider manager can finish or return its own classified error. The saved real-provider smoke request succeeded at 2021.98 ms (`results/raw/load_real_provider_smoke.json`); I did not save a fresh post-fix `/ask` run.

## 5. When a limit is hit.
Per-minute limiting is soft and explicit: 15 of 30 half-limit requests returned `rate_limited`, while admitted requests stayed fast (p95 160.19 ms). Queue overload is separated from provider timeout: the burst produced 20 `queue_full`; sustained load produced 40 `queue_full`, 20 `queue_timeout`, 4 provider `timeout`, and 16 successes. Stand-in daily exhaustion is terminal: all six requests returned `quota_exhausted` with zero retries and a p95 of 379.11 ms. I did not save a real quota-exhaustion run, so I do not report one; the real quota path is classified separately from per-minute rate limiting. None of these were silently converted to success.

## 6. Retrieval: quality versus cost.
Retrieval hit means at least one required fact appears in the retrieved text, so it measures retrieval, not answer quality. On the stand-in all 12 answerable questions were hit by the default, and 11/12 by each 250-token variant. The real configuration comparison used the common five-question subset (`A1`, `A2`, `M1`, `D2`, `U1`), of which four are answerable.

**Table 3. Retrieval configurations: quality, latency, tokens, and cost**

| Configuration | Stand-in hit/12 | Real correct/4 | Retrieval ms | Real tokens / cost |
|---|---:|---:|---:|---|
| `current_400_top5` | 12/12 | 4/4 | 15.41 | 2804.80 / not measured |
| `current_400_top5` + rerank | 12/12 | 4/4 | 19.47 | 2781.20 / not measured |
| `small_250_top5` | 11/12 | 2/4 | 29.85 | 2157.40 / not measured |
| `small_250_top5` + rerank | 11/12 | not measured | 32.55 | not measured / not measured |
| `small_250_top8` | 11/12 | 2/4 | 30.10 | 2758.00 / not measured |
| `small_250_top8` + rerank | 11/12 | not measured | 33.23 | not measured / not measured |

*Retrieval ms is the stand-in retrieval mean. Real tokens is the Groq mean per request; dollar cost is not measured because no billing data or pricing was applied. Real reranking was measured only on the default configuration.*

The default was best. Reranking raised stand-in retrieval latency by roughly 9–26% and changed neither hit count nor grades. The 250-token split created empty chunks and cross-paper distractors; `small_250_top5` missed one retrieval target, and both variants answered only 2/4 real common-subset questions correctly. Stand-in answer grades are not quality evidence.

## 7. How this library will mislead a naive retriever.
1. **Boilerplate wins.** For `A1`, the permissions/attribution chunk `attention_is_all_you_need_v7:p0001:c0000` ranked first, consuming about 2.8k characters before the contribution. A stronger boilerplate penalty or front-matter filter would demote it.
2. **Continuation chunks crowd out the abstract.** For `M1`, the 250-token top-5 returned two base chunks from pages 64–65, their two continuation chunks (`moshi_v1:p0064:c0001`, `moshi_v1:p0065:c0001`), and one chunk from page 17, while the abstract chunk `moshi_v1:p0006:c0000` was missed; the answer omitted “full-duplex”. Prefer abstract/summary chunks or deduplicate continuations before ranking.
3. **Cross-paper distractors look relevant.** `A2` retrieved `dynamic_chunking_v2:p0035:c0000` because it mentions Transformer attention; the 250-token `D2` top-8 also added attention and Moshi chunks around the relevant dynamic-chunking evidence. Paper/scope metadata should be applied before ranking. Reranking did not fix these cases and moved the `A2` distractor earlier.

## 8. Retries.
Against a persistently unavailable provider, one attempt cost 59.78 ms mean and 0.359 s wall over six requests with zero successes. Three attempts cost 679.85 ms mean and 4.08 s wall, made 12 retries, and still produced zero successes: about 11.4× slower with no extra success. Retries should be capped, persistent 5xx should fail fast, and the circuit breaker should stop the storm.

## 9. What the person sees.
The UI exposes queued, processing, retrying, rate-limited, fallback, overload, timeout, and unavailable states. Errors appear in a red card with a Retry button; streaming errors arrive as HTTP 200 SSE events, so business status is displayed separately from transport success. Daily-quota errors are terminal; the error card now replaces the raw provider text with a quota-specific message and disables Retry until the quota resets. The exact reset time is still not shown because the provider error does not include it. Settings now also shows request outcomes and stand-in mode. The saved real smoke request succeeded at 2021.98 ms; I did not save a fresh post-fix UI run. Citation extraction now accepts Unicode brackets, and re-parsing the saved answers raises recognition from 7/15 to 12/15; no fresh provider measurement is saved.

## 10. What I'm unsure about, what I left out, what I learned.
I did not save a real quota-exhaustion run, so I do not claim a measured real daily limit. An ad-hoc post-fix probe returned a `quota_exhausted` event outside `results/raw/`; I exclude it from evidence. The saved real baseline still shows 7/15 parsed citations because it predates the Unicode fix; re-parsing those saved answers with the fix yields 12/15. Reranking was evaluated but is not enabled in production `/ask`; it showed no quality gain for its extra cost. I removed the knowledge-graph surface because it was outside the assignment. I implemented a callable approved-corpus retrieval tool, `search_approved_papers`, with an explicit argument schema, registry invocation, and a test proving `/ask` invokes it. This is deterministic function-tool invocation, not an LLM-native tool-call loop: the model receives retrieved evidence but does not choose tools. What I learned: the biggest reliability risk was not BM25 but the interaction between provider tail latency, a short provider timeout, and error classification; the biggest answer-quality gap was citation formatting, not refusal behaviour.

## 11. Your feedback on Vaani.
Vaani: https://www.vaani.dev/

I found the assignment very useful and had a good learning experience. Working with the research papers helped me understand important concepts related to research papers, Retrieval-Augmented Generation (RAG), and Large Language Models (LLMs). The assignment gave me an opportunity to explore these concepts practically and connect theoretical knowledge with implementation. I did not find the instructions confusing; they were clear and useful throughout the process.

## 12. How I worked with the assistant.
I used ChatGPT and OpenCode mainly to understand the working and architecture of the system, clarify concepts, and resolve doubts whenever I faced difficulties in my work. I independently worked on the implementation and other assigned tasks, using OpenCode when I needed help understanding or investigating a particular issue. This process helped me improve my understanding of RAG, LLMs, research-paper retrieval, testing, and debugging. I also learned the importance of verifying implementation results rather than relying only on generated responses.
