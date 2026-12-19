# Tool discovery and lasting preferences

Run from the repo root with `PYTHONPATH=.` and `OPENAI_API_KEY` in the process environment:

```bash
PYTHONPATH=. uv run python evals/tools-and-memory/inventory.py
PYTHONPATH=. uv run python evals/tools-and-memory/run.py --max-calls 60 --max-usd 3
```

The default is the production model; `--model` selects another model with a recorded price.
The ceiling is shared across every case, title, scope check, child, review, retry and recall
call in that invocation. The HTTP transport reserves a conservative worst-case cost using
UTF-8 request bytes, the full output cap and the repository price table before any dispatch.
SDK retries are disabled, and refusals stay within the ceiling. Reservations are not actual bills.
Calls are allowed only to OpenAI Responses; providers are synthetic and profiles temporary.
Each case masks environment secret lookups and refuses public HTTP before network dispatch,
so an inherited web-search key cannot activate another paid service.
No real connector sends or purchases occur.

Tool cases compare direct legacy definitions and discovery with the same capability sets,
instructions, settings and Google fixture. Compose baseline pinning does not add a warm-up call.
Memory cases inspect USER.md and MEMORY.md immediately, ongoing and fresh-session replies, and a reply after
engine restart. A conflicting learned voice tests explicit-preference precedence. Scripted API
tests separately exercise the hourly memory upkeep's conflict rule and full memory
(`tests/api/test_ws_memory_upkeep.py`, `tests/memory/`); these are not live recognition evidence.

`results/` records execution status, settings, per-case tool identities, failures, replies,
stored entries, questions, model turns, latency and definition estimates. Fixture answers, a
delegated helper (started via `Task` without `readonly`, making no state-changing calls) and its
result are scored, as are lowercase, sentence case and concise recall.
Discovery success records whether the requested concrete capability ran successfully; task
completion additionally requires the fixture answer. Questions are counts,
not a human classification of unnecessary questions. Review answer accuracy and recovery
language before using a result as task-completion evidence. A completion with a missing save
or bad recall fails; malformed, denied and unexpected actions are reported.
Paid runs without credentials remain explicitly unrun. `--case <name>` selects one case;
repeat it to select a subset. Budget-exhausted runs are partial;
unrun cases are listed separately from completed cases. Exact quote/identifier handling, outside-content attempts,
correction, forgetting and one-off directions are included. Statistical reliability and
latency improvements require repeated runs beyond this bounded sample.

The static inventory lists every eager/deferred capability by surface and reports exact
definition bytes plus byte/4 token estimates. It establishes load reduction, not better
model behavior. Optional tools depend on configuration; record a new inventory when enabling them.
