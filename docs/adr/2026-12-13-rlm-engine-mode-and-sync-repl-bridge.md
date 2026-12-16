# Experimental RLM engine mode and synchronous REPL host bridge

## Context

We are evaluating Recursive Language Model (RLM) execution inside Atlas behind the opt-in
`token_trials.rlm_engine` flag (`atlas/config_rlm.py`, `atlas/harness/rlm_repl.py`,
`atlas/harness/rlm_runtime.py`).

In RLM mode, large user prompts and large tool outputs are stored in a persistent, sandboxed Python
REPL namespace (`RlmWorkspace`) instead of being appended verbatim into the root model's context
window. Model-generated Python cells invoke `llm_query`, `llm_batch`, `rlm_query`, and
`atlas_tool` using plain synchronous call syntax while Atlas's LLM transport and tool registry
(`atlas/tools/registry.py:dispatch`) are async coroutines sharing the run's SQLite connection and
event loop.

## Decision

1. Keep every external tool call (`atlas_tool`) on Atlas's shared action decision path
   (`atlas/tools/registry.py:dispatch`) and enforce AST and runtime sandbox restrictions in
   `atlas/harness/rlm_repl.py` so model-generated Python has zero raw filesystem, network,
   subprocess, or credential access.
2. Execute each REPL cell on a bounded worker thread via `asyncio.to_thread` and bridge host
   callbacks (`llm_query`, `llm_batch`, `rlm_query`, `atlas_tool`, session/memory/Rolodex readers)
   back onto the enclosing run's active event loop with `asyncio.run_coroutine_threadsafe` inside
   `RlmRuntime._sync_bridge`, blocking synchronously on `future.result(...)` until completion.

## Consequences

- `RlmRuntime._sync_bridge` (count 1) and `RlmRuntime._stream_once` (count 2) are listed in
  `scripts/check_background_tasks.py:EXCEPTIONS` because every bridged coroutine and stop-race task
  is immediately awaited/cancelled by the calling cell and bounded by the active run's lifecycle
  and `RunControl.stop_requested`.
- All SQLite reads/writes, `traces`, `usage`, and `OpenAITransport.stream()` calls stay strictly on
  the event-loop thread.
- When `token_trials.rlm_engine` is off, none of these paths run.
