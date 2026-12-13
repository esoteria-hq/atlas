"""RLM context offloading and prompt guidance: keeps the root model Locally In-Distribution (LID)
by storing large user prompts and large tool outputs inside the session's persistent RLM workspace
and projecting only constant-size metadata into the root request."""

import hashlib
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import replace
from typing import cast

from atlas.config import token_trials
from atlas.config_rlm import RLM_TRIAL, RlmPolicy
from atlas.harness.rlm_repl import RlmWorkspace
from atlas.store.sessions import Message, find_session

_HEAD_PREVIEW_CHARS = 350
_TAIL_PREVIEW_CHARS = 180
_ADDRESSED_PREFIX = re.compile(r"^(\[t\d+u\]\s+)")

RLM_SYSTEM_INSTRUCTIONS = """\
## Recursive Language Model (RLM) Execution Mode

This session runs with an externalized symbolic context (`RLMExecute`). Large user inputs,
large tool outputs, past messages, memory, and Rolodex pages live in a persistent Python REPL
namespace instead of being stuffed raw into your prompt.

### Available REPL Variables and Functions
- `ctx` (alias `context`): latest offloaded prompt/corpus; `contexts`: dict of all offloaded inputs.
- `tool_outputs` and `_out_1`, `_out_2`, ...: parsed JSON or raw text of offloaded tool results.
- `_last_stdout`: full untruncated stdout from your previous `RLMExecute` cell.
- `variables()`: compact inventory of current REPL variables, types, and sizes.
- `session_messages(start=0, limit=50, role=None)` / `session_count()`: query full active and
  pre-compaction session transcript programmatically.
- `memory_read()`: read user memory (`USER.md`, `MEMORY.md`) on demand.
- `rolodex_index()` / `rolodex_search(query)`: inspect or search Rolodex pages on demand.
- `atlas_tool(name, **kwargs)`: call any offered Atlas tool programmatically through Atlas's normal
  permission and approval gates (returns parsed JSON dict/list or string; keeps bulk outputs in
  variables instead of bloating chat context). Never call `SendToUser` or `RLMExecute` via
  `atlas_tool`.
- `llm_query(prompt, *, context=None, system=None, effort=None) -> str`: run a clean, isolated
  sub-LM call for semantic extraction, classification, or synthesis over a slice.
- `llm_batch(prompts, *, system=None, max_concurrency=None, effort=None) -> list[str]`: run a list
  of sub-LM prompts in parallel (always prefer `llm_batch` over a sequential `llm_query` loop).
- `rlm_query(query, context, *, max_iterations=10) -> str`: spawn a recursive child RLM with its
  own isolated REPL for genuinely hierarchical multi-step sub-tasks (falls back to `llm_query` at
  max recursion depth).
- `set_answer(value)`: store a long or structured final answer in `_answer`, then deliver it via
  `SendToUser(type="text", content="{{rlm_var:_answer}}", end_turn=True)` without regenerating
  every token autoregressively.

### Operating Rules (Read Carefully)
1. **Simple/short requests**: if the request is short and no context was offloaded, answer directly
   or call normal tools—do NOT invoke `RLMExecute` needlessly.
2. **Peek before committing**: on offloaded `ctx` or `_out_N`, first inspect `len(ctx)`, headers,
   schema, or slices (`ctx[:1500]`) before choosing a regex/grep vs. batched semantic strategy.
3. **Batch semantic work; never per-line `llm_query`**: group ~10-25 items (or ~10K-30K chars) per
   prompt and call `llm_batch(prompts)` in parallel instead of calling `llm_query` inside a `for`
   loop.
4. **Orchestrate in Python; reason in sub-LMs**: use Python for exact counting, filtering, regex,
   deduplication, joins, sorting, and stitching. Do NOT write slow brute-force solvers in Python;
   delegate semantic judgment and complex reasoning to `llm_batch` / `llm_query` / `rlm_query`.
5. **Memoize and verify**: store verified intermediate results in named dicts (e.g. `results = {}`),
   sanity-check counts/edge cases in Python, and stop as soon as verified—never re-run the same
   pipeline repeatedly.
6. **Long or structured outputs**: stitch the final text in Python (`set_answer(report)`) and send
   it using `{{rlm_var:_answer}}` inside `SendToUser`.

### Compact Decomposition Patterns
```python
# Pattern 1: Peek + regex filter + targeted llm_query (needle / multi-hop over huge corpus)
import re
hits = [m.start() for m in re.finditer(r"renewal|pricing", ctx, re.I)]
snippets = [ctx[max(0, i-400):i+600] for i in hits[:15]]
summary = llm_query("Extract exact renewal dates and amounts.", context="\n---\n".join(snippets))
print(summary)
```
```python
# Pattern 2: Chunk + parallel llm_batch MapReduce (dense semantic aggregation)
chunks = [items[i:i+15] for i in range(0, len(items), 15)]
prompts = [f"Classify each item as URGENT or NORMAL as JSON list:\n{c}" for c in chunks]
batch_out = llm_batch(prompts)
```
```python
# Pattern 3: Programmatic tool calls + variable stitching (long-horizon multi-tool work)
threads = atlas_tool("SearchEmailThreads", query="invoice")
bodies = [atlas_tool("ReadEmailThread", thread_id=t["id"]) for t in threads.get("threads", [])[:20]]
prompts = [f"Extract vendor, amount, due_date as JSON:\n{b}" for b in bodies]
extracted = llm_batch(prompts)
set_answer("\n".join(extracted))
```"""


def enabled(connection: sqlite3.Connection, session_id: str) -> bool:
    """Whether this session's frozen prompt was built with the `rlm_engine` token trial."""
    session = find_session(connection, session_id)
    return session is not None and RLM_TRIAL in (session.prompt_version or "").split("+")


def enabled_now() -> bool:
    """Whether profile `config.yaml` currently switches on the `rlm_engine` token trial."""
    return RLM_TRIAL in token_trials()


def format_offloaded_pointer(
    *,
    var_name: str,
    secondary: str,
    kind_label: str,
    raw_text: str,
    extra_hint: str = "",
) -> str:
    """Constant-size metadata envelope shown to the root LM instead of bulk text."""
    total = len(raw_text)
    lines = raw_text.count("\n") + (1 if raw_text else 0)
    head = raw_text[:_HEAD_PREVIEW_CHARS].strip()
    tail = raw_text[-_TAIL_PREVIEW_CHARS:].strip() if total > _HEAD_PREVIEW_CHARS else ""
    parts = [
        f"[RLM Offloaded {kind_label} — stored in REPL variable `{var_name}` ({secondary})]",
        f"Length: {total:,} chars | Lines: {lines:,}",
        f"Head preview:\n{head}",
    ]
    if tail:
        parts.append(f"Tail preview:\n{tail}")
    if extra_hint:
        parts.append(extra_hint)
    parts.append(
        f"Use RLMExecute to inspect, search, chunk, or delegate slices of `{var_name}` "
        "with llm_query / llm_batch / rlm_query."
    )
    return "\n".join(parts)


def offload_history(
    history: Sequence[Message],
    workspace: RlmWorkspace,
    policy: RlmPolicy,
) -> tuple[list[Message], int]:
    """Project oversized user messages into `workspace.ctx` / `contexts` without mutating DB rows.

    Strips Atlas's `[t<id>u] ` reaction address prefix from `ctx` (preserving it on the pointer)
    and keys each offloaded message by content hash so compaction never shifts REPL keys and
    repeated turns never clobber model edits to `ctx`.
    """
    projected: list[Message] = []
    offloaded_chars = 0
    for message in history:
        if message.role != "user" or message.summary:
            projected.append(message)
            continue
        raw = message.content if message.api_content is None else message.api_content
        if len(raw) < policy.offload_user_chars:
            projected.append(message)
            continue
        address = ""
        if match := _ADDRESSED_PREFIX.match(raw):
            address = match.group(1)
        clean = message.content if message.content else raw[len(address) :]
        digest = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:10]
        key = f"u_{digest}"
        if not workspace.has_context(key):
            workspace.put_context(key, clean)
        offloaded_chars += len(clean)
        pointer = address + format_offloaded_pointer(
            var_name="ctx",
            secondary=f"also `contexts[{key!r}]`",
            kind_label="User Context",
            raw_text=clean,
        )
        projected.append(replace(message, api_content=pointer))
    return projected, offloaded_chars


def offload_tool_output(
    call_id: str,
    tool_name: str,
    raw_output: str,
    workspace: RlmWorkspace,
    policy: RlmPolicy,
) -> tuple[str, int] | None:
    """Offload a large non-RLM tool result into `workspace` and return `(pointer, raw_chars)`.

    Returns None when the output is below `policy.offload_tool_chars`.
    """
    if len(raw_output) < policy.offload_tool_chars:
        return None
    var_name, parsed = workspace.put_tool_output(call_id, tool_name, raw_output)
    shape_hint = ""
    if isinstance(parsed, dict):
        mapping = cast(dict[object, object], parsed)
        keys = list(mapping.keys())[:8]
        shape_hint = f"Parsed JSON dict keys: {keys}"
    elif isinstance(parsed, list):
        items = cast(list[object], parsed)
        shape_hint = f"Parsed JSON list length: {len(items):,}"
    pointer = format_offloaded_pointer(
        var_name=var_name,
        secondary=f"also `tool_outputs[{call_id!r}]['data']` from `{tool_name}`",
        kind_label=f"Tool Output ({tool_name})",
        raw_text=raw_output,
        extra_hint=shape_hint,
    )
    return pointer, len(raw_output)
