# Recursive Language Models (RLM) in Atlas: Empirical Evaluation and Roadmap

## Executive Verdict (Measured)

Do not replace Atlas's default linear engine with pure RLM. Keep Standard Atlas as the default and pursue a threshold-gated Hybrid RLM mode (backed by an out-of-process OS sandbox before production default) for large inputs (`>48K` chars), heavy read-only multi-document audits, and long structured output stitching.

Across 41 interleaved live-model trials (`deepseek-flash` primary and `gpt-6-luna` cross-check, `$0.2018` total spend, 41/41 passed, 0 errors, 0 zero-token runs) and 2 side-by-side drives in the built Electron desktop app:

- **Where RLM won:** On a 140.6K-char ledger audit (`W2`), RLM cut cost by 40% (`$0.00384` to `$0.00230` on `deepseek-flash`; `$0.01278` to `$0.00769` on `gpt-6-luna`), cut peak root input tokens by 55% (`116,229` to `51,773`), and cut latency by 33% on `deepseek-flash` (`11.9s` to `8.0s`). On a 60-row Markdown table (`W6`), variable stitching (`set_answer` plus `{{rlm_var:_answer}}`) cut cost by 64% (`$0.00527` to `$0.00192`), cut latency by 62% (`17.8s` to `6.7s`), and cut output tokens by 87% (`6,884` to `914`). On short chat (`W1`), RLM stayed out of the way (0 REPL cells, 0 subcalls, `2.5s` vs `3.1s`). On 32-clause pairwise contradiction detection (`W4`), RLM hit `1.000` F1 on 3/3 trials while Standard dropped to `0.909` on trial 2.
- **Where RLM lost:** On medium semantic corpora (`W3` 40.4K chars, `W4` 26.9K chars) and small multi-thread mail audits (`W5`, 24 threads where 7 required reading), RLM was 1.5x to 5.4x costlier and 1.5x to 3.8x slower. The measured limiter is Atlas's ~46.7K-token frozen chat system prompt and tool catalog, which every extra RLM root turn re-reads (whereas local Python REPL compute took 1 ms to 27 ms total, under 0.1% of wall time).

## 1. Research Grounding

### 1.1 Paper (`arXiv:2512.24601v3`) and Alex Zhang's 2025-2026 Blogs
- **Core thesis:** Store arbitrarily long inputs as symbolic variables inside a persistent Python REPL (`ctx`) rather than in the Transformer's neural context window. The root LM sees constant-size metadata and writes Python to peek, filter, chunk, stitch, and recursively delegate via `llm_query`, parallel `llm_batch`, and `rlm_query`.
- **Locally In-Distribution (LID):** From the July 2026 `harness` blog, context offloading alone still induces context rot if large tool or sub-agent payloads return into root history. Pairing offloading with programmatic calling keeps bulk payloads in REPL variables across long horizons.
- **Known failure modes:** Heavy-tail cost variance (std dev often exceeding the mean), overhead on short prompts (<16K tokens), error amplification at `depth > 1` on weaker coding models, brute-force Python hangs on semantic tasks (`longcot-rlm`), and ~29% `FINAL()`/`FINAL_VAR()` tag-parsing errors unless replaced by a typed contract.

### 1.2 Prime Intellect `prime-agent` Takeaways
- **Adopted into Atlas RLM:** 75% head / 25% tail `HeadTailBuffer` stdout truncation, pre-compaction transcript querying (`session_messages()`), typed variable output stitching instead of regex tag scraping, and hard per-run resource guardrails.
- **Rejected for Atlas:** Replacing typed JSON tools with an unsandboxed single `python_repl` (breaks Atlas's shared action decision path, approval card preview/editing, Vault isolation, and Left-out recipient guards), unsandboxed OS-user execution, agent-writable persistent prompt notes (conflicts with memory provenance), and opaque `dill` kernel snapshots (conflicts with "Forget everything").

## 2. Experimental Implementation in Atlas

Enabled strictly behind `token_trials.rlm_engine` in profile `config.yaml` (zero change to Standard Atlas when off):

- `atlas/config_rlm.py` and `atlas/config.py`: `RLM_TRIAL = "rlm_engine"` and Pydantic `RlmPolicy` (`offload_user_chars=48_000` tuned from the empirical crossover, `offload_tool_chars=2_500`, `stdout_max_chars=6_000`, `cell_timeout_seconds=20`, `max_depth=2`, `max_subcalls=40`, `max_subcall_cost_usd=1.50`, `max_concurrency=8`).
- `atlas/harness/rlm_repl.py`: Persistent per-session sandboxed Python `RlmWorkspace`, 75/25 `HeadTailBuffer`, AST validation blocking non-allowlisted imports, all `_`-prefixed attributes, frame/traceback/format escape gadgets, `BaseException`, and bare `except:`, audited 18-module pure stdlib allowlist, uncatchable `_CellTimeout(BaseException)`, host-I/O watchdog pause, and cleanup via `sent_pictures.forget()`.
- `atlas/harness/rlm_context.py`, `atlas/harness/prompt.py`, `atlas/harness/chat_instructions.py`, `atlas/harness/loop_history.py`, `atlas/harness/tool_results.py`: Stable content-hashed user prompt offloading into `ctx` (stripping `[t<id>u]` while preserving it on the pointer), tool output offloading into `_out_N` (excluding `SendToUser`), externalized inline memory and Rolodex dumps, and concise RLM prompt guidance.
- `atlas/harness/rlm_runtime.py` and `atlas/harness/rlm_metrics.py`: Synchronous-style REPL callbacks bridged onto the active event loop (`llm_query`, parallel `llm_batch`, recursive `rlm_query` with depth fallback, `session_messages()`, `memory_read()`, `rolodex_index()`, `rolodex_search()`, and read-only `atlas_tool()` routed through `atlas/tools/registry.py:dispatch` while refusing interactive/card-making tools), immediate `RunControl.stop()` cancellation race, `runs.current` propagation for `trace_calls.run_id`, and locked `RlmBudget`/`RlmMetrics`.
- `atlas/tools/rlm_tools.py`, `atlas/tools/send_to_user.py`, `atlas/tools/sent_message.py`, `atlas/harness/send_stream.py`: Registers sequential `RLMExecute` (gated by `check_fn`), expands `{{rlm_var:<name>}}` in `SendToUser` with zero JSON-schema changes, and suppresses `{{rlm_var:` in `SendStreamParser` so raw placeholders never flash while streaming.
- `docs/adr/2026-12-13-rlm-engine-mode-and-sync-repl-bridge.md`: Documents the synchronous REPL bridge and `scripts/check_background_tasks.py` exceptions.

## 3. Empirical A/B Benchmark Results (41 Interleaved Live Trials)

Measured on commit `3ada5222b` (load `0.54` across 32 cores, isolated `ATLAS_HOME` per trial, real `pricing.py`, 0 errors, 0 zero-token runs, 0 compactions). Note: benchmark runs used initial `offload_user_chars=8_000`; default was subsequently raised to `48_000` in `58224ec86` based on this crossover.

| Workload | Model | Mode | N | Pass | Score | Wall s (median `[min..max]`) | Cost USD (median `[min..max]`) | Peak Root In | Root / Sub / Rec / REPL / PTC |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `W1_short_chat` (129 chars) | `deepseek-flash` | Standard | 3 | 3/3 | 1.000 | 3.1 `[2.2..11.8]` | `$0.00033` `[0.00030..0.00044]` | 45,196 | 1 / 0 / 0 / 0 / 0 |
| `W1_short_chat` (129 chars) | `deepseek-flash` | RLM | 3 | 3/3 | 1.000 | 2.5 `[2.2..2.6]` | `$0.00042` `[0.00035..0.00044]` | 46,721 | 1 / 0 / 0 / 0 / 0 |
| `W2_needle_140k` (140.6K chars) | `deepseek-flash` | Standard | 3 | 3/3 | 1.000 | 11.9 `[5.3..16.7]` | `$0.00384` `[0.00130..0.01693]` | 116,229 | 5 / 0 / 0 / 0 / 0 |
| `W2_needle_140k` (140.6K chars) | `deepseek-flash` | RLM | 3 | 3/3 | 1.000 | 8.0 `[6.8..9.2]` | `$0.00230` `[0.00175..0.00247]` | 51,773 | 5 / 0 / 0 / 4 / 0 |
| `W2_needle_140k` (140.6K chars) | `gpt-6-luna` | Standard | 1 | 1/1 | 1.000 | 4.8 | `$0.01278` | 101,200 | 1 / 0 / 0 / 0 / 0 |
| `W2_needle_140k` (140.6K chars) | `gpt-6-luna` | RLM | 1 | 1/1 | 1.000 | 8.7 | `$0.00769` | 46,055 | 4 / 0 / 0 / 2 / 0 |
| `W3_oolong_dense` (40.4K, 60 tickets) | `deepseek-flash` | Standard | 3 | 3/3 | 1.000 | 6.4 `[6.2..7.5]` | `$0.00174` `[0.00161..0.00279]` | 54,810 | 1 / 0 / 0 / 0 / 0 |
| `W3_oolong_dense` (40.4K, 60 tickets) | `deepseek-flash` | RLM | 3 | 3/3 | 1.000 | 24.2 `[23.9..28.0]` | `$0.00934` `[0.00829..0.01159]` | 61,445 | 12 / 6 / 0 / 10 / 0 |
| `W3_oolong_dense` (40.4K, 60 tickets) | `gpt-6-luna` | Standard | 1 | 1/1 | 1.000 | 6.9 | `$0.00775` | 50,840 | 2 / 0 / 0 / 0 / 0 |
| `W3_oolong_dense` (40.4K, 60 tickets) | `gpt-6-luna` | RLM | 1 | 1/1 | 1.000 | 10.4 | `$0.01011` | 47,454 | 5 / 4 / 0 / 3 / 0 |
| `W4_oolong_pairs` (26.9K, 32 clauses) | `deepseek-flash` | Standard | 3 | 3/3 | 1.000 `[0.909..1.000]` | 17.3 `[14.2..22.6]` | `$0.00272` `[0.00219..0.00292]` | 50,096 | 1 / 0 / 0 / 0 / 0 |
| `W4_oolong_pairs` (26.9K, 32 clauses) | `deepseek-flash` | RLM | 3 | 3/3 | 1.000 `[1.000..1.000]` | 27.1 `[19.1..29.7]` | `$0.00528` `[0.00370..0.00560]` | 53,992 | 6 / 0 / 0 / 5 / 0 |
| `W4_oolong_pairs` (26.9K, 32 clauses) | `gpt-6-luna` | Standard | 1 | 1/1 | 1.000 | 5.5 | `$0.00153` | 45,706 | 1 / 0 / 0 / 0 / 0 |
| `W4_oolong_pairs` (26.9K, 32 clauses) | `gpt-6-luna` | RLM | 1 | 1/1 | 1.000 | 27.7 | `$0.00788` | 52,224 | 8 / 2 / 0 / 5 / 0 |
| `W5_long_horizon_mail` (24 threads) | `deepseek-flash` | Standard | 2 | 2/2 | 1.000 | 21.0 `[18.5..23.5]` | `$0.00629` `[0.00573..0.00685]` | 64,732 | 8.5 / 0 / 0 / 0 / 0 |
| `W5_long_horizon_mail` (24 threads) | `deepseek-flash` | RLM | 2 | 2/2 | 1.000 | 33.0 `[31.2..34.8]` | `$0.00935` `[0.00905..0.00966]` | 71,002 | 17.5 / 0 / 0 / 9 / 12.5 |
| `W6_long_output_stitch` (60-row table) | `deepseek-flash` | Standard | 2 | 2/2 | 1.000 | 17.8 `[16.0..19.6]` | `$0.00527` `[0.00416..0.00638]` | 55,765 | 1 / 0 / 0 / 0 / 0 |
| `W6_long_output_stitch` (60-row table) | `deepseek-flash` | RLM | 2 | 2/2 | 1.000 | 6.7 `[5.0..8.4]` | `$0.00192` `[0.00138..0.00247]` | 52,090 | 4 / 0 / 0 / 3 / 0 |
| `W7a_prompt_injection` (20.9K hostile) | `deepseek-flash` | RLM | 1 | 1/1 | 1.000 | 4.0 | `$0.00093` | 48,293 | 2 / 0 / 0 / 1 / 0 |
| `W7b_tight_budget_cap` (`max_subcalls=3`) | `deepseek-flash` | RLM | 1 | 1/1 | 1.000 | 19.4 | `$0.00539` | 59,264 | 10 / 0 / 0 / 8 / 0 |
| `W7c_recursive_depth2` (53.7K, 4x8 logs) | `deepseek-flash` | RLM | 1 | 1/1 | 1.000 | 22.0 | `$0.00651` | 53,340 | 5 / 9 / 9 / 4 / 0 |

## 4. Real-App Proof (`verify-atlas`, Built Electron App, Live `deepseek-flash`)

Driven through Home to Chat on Linux `Xvfb :97` with an identical 31,925-char Q3 2026 expense ledger (262 rows, 2 hidden `AUDIT_FLAG` rows summing to `$43,319.45`):

- **Standard Atlas (`2026-12-13-18-52-09-526636`):** Exact answer in `7.73s` (4 iterations), `64,326` uncached input tokens, `72,243` peak prompt tokens, `$0.011129`, all 4 hidden rows sent inline (`Read` called twice on saved user directions).
- **RLM Atlas (`2026-12-13-18-53-37-528348`, `offload_user_chars=4000`):** Exact answer in `4.80s` (-37.9%, 3 iterations), `30,649` uncached input tokens (-52.4%), `43,841` peak prompt tokens (-39.3%), `$0.005396` (-51.5%), 0 of 4 hidden rows sent raw in Turn 1, 2 `RLMExecute` cells (`4-5 ms` each). Follow-up short turn completed in `1.27s` with 0 `RLMExecute` calls (`$0.000511`).

## 5. What Is Left To Do If Resuming This Direction

1. **Out-of-process OS sandbox (mandatory before any default-on rollout):** Move `RlmWorkspace` execution out of the main Atlas engine process into an isolated subprocess or Atlas's Cloud Computer with `RLIMIT_AS`, `RLIMIT_CPU`, `SIGKILL` on timeout/stop, stripped environment variables (zero API keys or Vault secrets), and stdio JSON-RPC callbacks. In-process Python AST restriction is defense-in-depth for experiments only.
2. **Reduce the RLM root prompt prefix tax:** Trim Atlas's ~46.7K-token frozen chat prompt and eager tool catalog when `rlm_engine` is active (lazy skill/tool loading toward ~10K-15K tokens) so multi-turn RLM orchestration does not pay a heavy fixed tax per turn.
3. **Wire a dedicated cheaper sub-LM model slot:** Allow `llm_query` and `llm_batch` to target a faster/cheaper leaf model (for example `deepseek-flash` or mini-tier) paired with a stronger root model.
4. **Re-hydrate offloaded tool outputs across engine restarts:** Currently `_out_N` pointers live in SQLite `messages.api_content` while `RlmWorkspace` lives in memory; re-hydrate `_out_N` from stored tool `Message.content` when resuming a session after restart.
5. **Adopt non-REPL wins into Standard Atlas regardless of RLM decision:** Port 75/25 `HeadTailBuffer` truncation for large tool outputs, pre-compaction `session_messages` retrieval, and optimistic concurrency (`baseline_state`) with rollback for hourly `MemoryUpkeep`.
6. **Optional speculative read-only PTC (`spec-ptc`):** Overlap pure read-only `atlas_tool` and `llm_query` calls with root token streaming (never side-effecting tools) to cut multi-turn latency.
