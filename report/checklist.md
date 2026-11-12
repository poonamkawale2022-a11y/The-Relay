# Delivery Checklist

## Completed
- [x] Restricted uploads and retrieval/evidence to the three approved papers.
- [x] Verified 3 papers and 210 chunks in `data/chunks.json`.
- [x] Implemented grounded answers, citation validation, and refusal handling.
- [x] Normalised Unicode/full-width citation brackets and dashes; added a regression test.
- [x] Implemented bounded admission with explicit `queue_full` and `queue_timeout`.
- [x] Implemented bounded retries, backoff, `Retry-After`, and circuit breaker.
- [x] Classified daily quota separately from per-minute rate limiting.
- [x] Raised provider timeout to 120 s and the SSE outer guard to 125 s.
- [x] Added explicit stand-in modes and opt-in fallback gating.
- [x] Added SSE streaming status/token/complete/error UX.
- [x] Added bounded metrics and `/ops/summary`.
- [x] Removed the out-of-scope knowledge-graph UI/API, Neo4j dependency, and stale graph bytecode caches.
- [x] Ran 215 backend tests fresh after isolating local `.env`: all passed.
- [x] Ran frontend production build after the current UI/config fixes: passed (1,590 modules, 16.33 s).
- [x] Ran 15-question real Groq baseline: 12/12 answerable correct, 3/3 refusals correct.
- [x] Ran three retrieval configurations and real reranking on the common subset.
- [x] Ran seven stand-in load/retry scenarios.
- [x] Recorded the retry-cost regression: attempts=3 is ~11.4x slower with no extra success.
- [x] Generated `results/results.csv` with 338 rows and the required 12 columns.
- [x] Audited every CSV row against raw records: exact columns, unique IDs, allowed status vocabulary, no queue/quota mapping violations, and a deterministic rebuild identical to the saved file.
- [x] Raw audit: 32 JSON files, 912 records total; 579 unique request IDs and 333 older ID-less records. The 12 canonical input files account for the 338 CSV rows; verification/exploratory files are preserved separately.
- [x] Validated all five required load scenarios individually against saved raw summaries.
- [x] Validated retrieval configurations, hit counts, reranking latency, and common-subset grades from raw records.
- [x] Corrected `retrieval_eval.py`: quota exhaustion and queue failures map to `error`, numeric matching is token-bounded, provider-error grades stay blank, and the default timeout is 120 s.
- [x] Re-parsed saved real answers with the Unicode fix: citation recognition rises from 7/15 to 12/15.
- [x] Added a callable `search_approved_papers` retrieval tool, wired it into `/retrieve`, `/ask`, and `/ask/stream`, and added a focused test proving `/ask` invokes it.
- [x] Restored `main._approved_results`; `retrieval_eval.py` runs and reproduces the canonical stand-in summaries exactly (45 records, 3 configs, no semantic diffs).
- [x] Verified admission queue with fresh in-process scenarios: 5/5 and 10/10 success (peak active 4; peak waiting 1/6), 30-burst 28 OK + 2 `queue_full`, 40-saturation 16 OK + 16 `queue_full` + 8 `queue_timeout` (peak waiting 20).
- [x] Preserved and validated earlier measurements: 50 concurrent 28×200/22×429 in 1.04 s; sustained 50 at concurrency 10 50×200 in 26.20 s; halved-rate 10 -> 5 OK, 1 `queue_timeout`, 4 client `ReadTimeout`s in 30.11 s. Originals are JSON saved as `.csv`; left untouched and copied to `results/raw/standin_*.json`. The halved run stays out of the 338-row CSV because its 4 client `ReadTimeout` records have no server request ID.
- [x] Fixed `.env` stand-in/rate-limit mismatch and added `tests/conftest.py` isolation so tests do not depend on local provider settings.
- [x] Fixed frontend proxy/health/version/model/provider hardcoding and added a 10 s `quickSignal` timeout for unresponsive health/home/papers/ops probes.
- [x] Added quota-specific error copy with Retry disabled, plus outcome counts and stand-in mode in Settings.
- [x] Confirmed no listeners on ports 8000, 8001, or 5173 at audit time; the earlier stale-PID claim no longer applies.
- [x] Wrote the exact 12-heading report in `report/final_report.md`.
- [x] Updated the report tables for limits/provenance/confidence, real-versus-stand-in latency, outcomes/retries/queue/tokens/cost, and retrieval quality/latency/tokens/cost.
- [x] Rendered the 2-page `report/final_report.pdf` and verified all 12 headings and four tables are present.
- [x] Added the final Vaani feedback and assistant-reflection text; no placeholders remain.

## Incomplete / Known Gaps
- [ ] 250-token variants can let continuation chunks crowd out the abstract (for `M1`, two continuations displaced `moshi_v1:p0006:c0000`); consider deduplicating or boosting abstract chunks.
- [ ] Show the exact daily-quota reset time; provider errors do not include it. Retry is now disabled and the copy is quota-specific.
- [ ] Run a fresh real-provider citation measurement after the Unicode fix; no saved raw real-quota run and no fresh real call are available.
- [ ] LLM-native tool selection is not implemented; the callable retrieval tool is deterministic function-tool invocation, not model-chosen tool calling.
- [ ] Dollar cost is not measured because no billing data or pricing was applied.
- [ ] Reranking did not improve retrieval hit rate or answer grades; it is evaluation-only.
- [ ] Browser demo not executed in this environment; start the backend and frontend for a live walkthrough.

## Commands
```powershell
python -m compileall -q backend\app backend\tests tests experiments
python -m pytest -q
npm run build --prefix frontend
git diff --check
powershell -ExecutionPolicy Bypass -File experiments/run_load_scenarios.ps1
python experiments/verify_queue.py --scenario five
python experiments/verify_queue.py --scenario ten
python experiments/verify_queue.py --scenario burst
python experiments/verify_queue.py --scenario saturation
python experiments/retrieval_eval.py --provider standin --output results/raw/retrieval_eval_standin_verify.json
python experiments/retrieval_eval.py --provider groq --configs current_400_top5 --delay 26 --timeout 120 --output results/raw/retrieval_eval_groq.json
python experiments/retrieval_eval.py --provider groq --configs current_400_top5 --rerank --question-ids A1 A2 M1 D2 U1 --delay 26 --timeout 120 --output results/raw/retrieval_eval_groq_rerank.json
python experiments/build_results.py
python experiments/render_report.py
& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless --disable-gpu --no-pdf-header-footer --print-to-pdf="C:\Users\poona\OneDrive\Documents\The-Relay\report\final_report.pdf" "file:///C:/Users/poona/OneDrive/Documents/The-Relay/report/final_report.html"
```
