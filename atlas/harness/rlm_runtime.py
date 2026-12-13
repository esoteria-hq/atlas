"""RLM runtime controller: binds sandboxed REPL execution to Atlas's real async transport,
shared tool dispatch (`atlas.tools.registry.dispatch`), recursive sub-LM calls (`llm_query`,
`llm_batch`, `rlm_query`), budget guardrails, and per-run empirical telemetry."""

import asyncio
import concurrent.futures
import json
import logging
import time
from collections.abc import Sequence
from contextlib import aclosing, suppress
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

from atlas.config import Effort
from atlas.config_rlm import RlmPolicy, rlm_policy
from atlas.harness import rlm_context
from atlas.harness.events import MessageComplete, RunEvent, ToolComplete, ToolWaiting
from atlas.harness.openai_transport import ModelError, ModelReply, ModelRequest
from atlas.harness.rlm_context import format_offloaded_pointer
from atlas.harness.rlm_metrics import (
    RlmBudget as RlmBudget,
)
from atlas.harness.rlm_metrics import (
    RlmMetrics as RlmMetrics,
)
from atlas.harness.rlm_metrics import (
    RlmSubcallKind as RlmSubcallKind,
)
from atlas.harness.rlm_metrics import (
    RlmSubcallRecord as RlmSubcallRecord,
)
from atlas.harness.rlm_metrics import (
    clear_metrics as clear_metrics,
)
from atlas.harness.rlm_metrics import (
    last_metrics as last_metrics,
)
from atlas.harness.rlm_metrics import (
    save_metrics as _save_metrics,
)
from atlas.harness.rlm_repl import RlmWorkspace, workspace_for
from atlas.harness.rolodex_index import index_block
from atlas.harness.tool_call import run_call
from atlas.memory.store import prompt_blocks
from atlas.store import runs, tasks, traces
from atlas.store.sessions import Message
from atlas.store.usage import Usage, record_usage
from atlas.text_security import redact
from atlas.tools.registry import (
    RLM_EXECUTE,
    SEND_TO_USER,
    ToolContext,
    ToolOutcome,
    capability_names,
    concrete_call,
    declared_now,
    parse_arguments,
)

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

_SUBCALL_OUTPUT_TOKENS = 4_096
_CHILD_RLM_OUTPUT_TOKENS = 8_192

_FORBIDDEN_PTC_TOOLS: frozenset[str] = frozenset({RLM_EXECUTE, SEND_TO_USER})

_CHILD_RLM_SYSTEM = """\
You are a recursive child RLM worker solving one focused sub-task over an externalized context.
The context is stored in REPL variable `ctx`. Use `RLMExecute` to inspect, filter, chunk, or call
`llm_query` / `llm_batch` / `rlm_query` as needed. When done, call `set_answer(final_text)` inside
`RLMExecute` or return your concise final answer directly in plain text without tool calls.
Prefer `llm_batch` for parallel semantic chunks. Never brute-force semantic problems in Python."""


class RlmRuntime:
    """Active RLM runtime attached to one `RunContext` during a run."""

    def __init__(self, run: "RunContext", *, policy: RlmPolicy | None = None) -> None:
        self._run = run
        self.policy = policy or rlm_policy()
        self.workspace = workspace_for(run.session_id)
        self.budget = RlmBudget(
            max_subcalls=self.policy.max_subcalls,
            max_cost_usd=self.policy.max_subcall_cost_usd,
            max_depth=self.policy.max_depth,
            max_concurrency=self.policy.max_concurrency,
        )
        self.metrics = RlmMetrics(session_id=run.session_id)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._run_record: runs.Running | None = None
        self._outer_call_id: str = ""
        self._ptc_seq = 0
        self.pending_ends_run: bool = False
        self.pending_parks: bool = False
        self.pending_card_summary: str = ""

    def attach(self) -> None:
        """Bind RLM callbacks onto the session workspace and record initial metrics."""
        self._loop = asyncio.get_running_loop()
        self._run_record = runs.current.get()
        self._bind_workspace(self.workspace, depth=0)
        _save_metrics(self._run.session_id, self.metrics)

    def snapshot_metrics(self) -> RlmMetrics:
        """Sync budget counters under lock into metrics and publish the latest snapshot."""
        subcalls, recursive, max_depth, usage, records = self.budget.snapshot()
        self.metrics.subcalls = subcalls
        self.metrics.recursive_calls = recursive
        self.metrics.max_depth_reached = max_depth
        self.metrics.subcall_usage = usage
        self.metrics.subcall_records = records
        self.metrics.subcall_elapsed_ms = sum(r.elapsed_ms for r in records)
        _save_metrics(self._run.session_id, self.metrics)
        return self.metrics

    def read_var(self, name: str) -> str | None:
        return self.workspace.read_var(name)

    async def execute_cell(self, code: str, description: str, context: ToolContext) -> str:
        """Execute one `RLMExecute` tool call from the root model and return compact JSON."""
        self._loop = asyncio.get_running_loop()
        self._run_record = runs.current.get() or self._run_record
        self._outer_call_id = context.run_state.tool_call_id or f"cell_{self.metrics.repl_cells}"
        self._bind_workspace(self.workspace, depth=0)
        self.pending_ends_run = False
        self.pending_parks = False
        self.pending_card_summary = ""
        before_subcalls = self.budget.snapshot()[0]
        result = await asyncio.to_thread(
            self.workspace.execute,
            code,
            stdout_max_chars=self.policy.stdout_max_chars,
            timeout_seconds=self.policy.cell_timeout_seconds,
        )
        self.metrics.repl_cells += 1
        self.metrics.repl_elapsed_ms += result.elapsed_ms
        if not result.ok:
            self.metrics.repl_errors += 1
        self.snapshot_metrics()

        payload: dict[str, Any] = {
            "ok": result.ok,
            "stdout": redact(result.stdout),
            "full_stdout_chars": result.full_stdout_chars,
            "truncated": result.truncated,
            "variables": result.variables,
            "answer_set": result.answer_set,
            "subcalls_this_cell": self.metrics.subcalls - before_subcalls,
            "subcalls_remaining": max(0, self.budget.max_subcalls - self.metrics.subcalls),
            "elapsed_ms": round(result.elapsed_ms, 1),
        }
        if description:
            payload["description"] = description
        if result.error is not None:
            payload["error"] = redact(result.error)
        if self.pending_ends_run or self.pending_parks:
            payload["action_waiting"] = True
            if self.pending_card_summary:
                payload["action_summary"] = self.pending_card_summary
        return json.dumps(payload, ensure_ascii=False)

    def _llm_callbacks(self, workspace: RlmWorkspace, depth: int) -> dict[str, Any]:
        def _llm_query(
            prompt: Any,
            *,
            context: Any = None,
            system: str | None = None,
            effort: Effort | None = None,
        ) -> Any:
            return self._sync_bridge(
                workspace,
                self._async_llm_query(
                    str(prompt),
                    context=context,
                    system=system,
                    effort=effort,
                    depth=depth + 1,
                ),
            )

        def _llm_batch(
            prompts: Sequence[Any],
            *,
            system: str | None = None,
            max_concurrency: int | None = None,
            effort: Effort | None = None,
        ) -> Any:
            return self._sync_bridge(
                workspace,
                self._async_llm_batch(
                    prompts,
                    system=system,
                    max_concurrency=max_concurrency,
                    effort=effort,
                    depth=depth + 1,
                ),
            )

        def _rlm_query(query: Any, context: Any, *, max_iterations: int = 10) -> Any:
            return self._sync_bridge(
                workspace,
                self._async_rlm_query(
                    str(query),
                    context,
                    depth=depth + 1,
                    max_iterations=int(max_iterations),
                ),
            )

        return {"llm_query": _llm_query, "llm_batch": _llm_batch, "rlm_query": _rlm_query}

    def _data_callbacks(self, workspace: RlmWorkspace, depth: int) -> dict[str, Any]:
        def _session_messages(start: int = 0, limit: int = 50, role: str | None = None) -> Any:
            return self._sync_bridge(
                workspace, self._async_session_messages(int(start), int(limit), role)
            )

        def _session_count() -> Any:
            return self._sync_bridge(workspace, self._async_session_count())

        def _memory_read() -> Any:
            return self._sync_bridge(workspace, self._async_memory_read())

        def _rolodex_index() -> Any:
            return self._sync_bridge(workspace, self._async_rolodex_index())

        def _rolodex_search(query: Any) -> Any:
            return self._sync_bridge(workspace, self._async_rolodex_search(str(query)))

        callbacks: dict[str, Any] = {
            "session_messages": _session_messages,
            "session_count": _session_count,
            "memory_read": _memory_read,
            "rolodex_index": _rolodex_index,
            "rolodex_search": _rolodex_search,
        }
        if depth == 0:

            def _atlas_tool(name: Any, **kwargs: Any) -> Any:
                return self._sync_bridge(workspace, self._async_atlas_tool(str(name), kwargs))

            callbacks["atlas_tool"] = _atlas_tool
        return callbacks

    def _bind_workspace(self, workspace: RlmWorkspace, *, depth: int) -> None:
        workspace.bind_callbacks(
            {
                **self._llm_callbacks(workspace, depth),
                **self._data_callbacks(workspace, depth),
            }
        )

    def _sync_bridge(self, workspace: RlmWorkspace, coro: Any) -> Any:
        loop = self._loop
        if loop is None:
            raise RuntimeError("RLM runtime has no active event loop.")
        if self._run.control.stop_requested or workspace.is_cancelled():
            raise RuntimeError("Run was stopped by the user.")
        with workspace.host_io_wait():
            future = asyncio.run_coroutine_threadsafe(coro, loop)
            workspace.register_future(future)
            deadline = time.monotonic() + 240.0  # real clock: a timeout
            try:
                while True:
                    if self._run.control.stop_requested or workspace.is_cancelled():
                        future.cancel()
                        raise TimeoutError("RLM host call cancelled.")
                    remaining = deadline - time.monotonic()  # real clock: a timeout
                    if remaining <= 0:
                        future.cancel()
                        raise TimeoutError("RLM host call timed out.")
                    try:
                        return future.result(timeout=min(0.25, remaining))
                    except concurrent.futures.TimeoutError:
                        continue
            except BaseException:
                future.cancel()
                raise
            finally:
                workspace.unregister_future(future)

    async def _async_llm_query(
        self,
        prompt: str,
        *,
        context: Any = None,
        system: str | None = None,
        effort: Effort | None = None,
        depth: int = 1,
    ) -> str:
        if self._run.control.stop_requested:
            return "[RLM stopped: user requested stop]"
        if refusal := self.budget.reserve_call(depth=depth, recursive=False):
            return f"[RLM budget notice: {refusal}]"
        user_text = prompt
        if context is not None:
            ctx_str = (
                context if isinstance(context, str) else json.dumps(context, ensure_ascii=False)
            )
            user_text = f"{prompt}\n\n<context>\n{ctx_str}\n</context>"
        instructions = system or (
            "You are a focused sub-LM answering a single programmatic sub-query cleanly and "
            "concisely. Follow the exact output format requested. Never invent facts not supported "
            "by the provided text."
        )
        chosen_effort: Effort = effort or self.policy.subcall_effort
        request = ModelRequest(
            instructions=instructions,
            history=[Message("user", user_text)],
            effort=chosen_effort,
            answer_tokens=_SUBCALL_OUTPUT_TOKENS,
            tools=[],
            cache_scope=f"{self._run.session_id}:rlm:d{depth}",
            runs_own=False,
            calls_allowed=False,
            reasoning_summary="none",
        )
        started = time.monotonic()  # real clock: a measured duration
        try:
            reply = await self._stream_once(request)
        except ModelError as error:
            elapsed = (time.monotonic() - started) * 1000.0  # real clock: a measured duration
            self.budget.record(
                RlmSubcallRecord(
                    kind="llm_query",
                    depth=depth,
                    model=self._run.transport.model,
                    prompt_chars=len(user_text),
                    response_chars=0,
                    usage=Usage(),
                    elapsed_ms=elapsed,
                    error=str(error),
                )
            )
            return f"[Sub-LM call failed: {error}]"
        elapsed = (time.monotonic() - started) * 1000.0  # real clock: a measured duration
        answer = redact(reply.text)
        self._record_subcall_usage(reply)
        self.budget.record(
            RlmSubcallRecord(
                kind="llm_query",
                depth=depth,
                model=reply.model,
                prompt_chars=len(user_text),
                response_chars=len(answer),
                usage=reply.usage,
                elapsed_ms=elapsed,
            )
        )
        return answer

    async def _async_llm_batch(
        self,
        prompts: Sequence[Any],
        *,
        system: str | None = None,
        max_concurrency: int | None = None,
        effort: Effort | None = None,
        depth: int = 1,
    ) -> list[str]:
        items = list(prompts)
        if not items:
            return []
        limit = max(
            1, min(int(max_concurrency or self.policy.max_concurrency), self.budget.max_concurrency)
        )
        semaphore = asyncio.Semaphore(limit)

        async def _one(item: Any) -> str:
            async with semaphore:
                if isinstance(item, dict):
                    spec = cast(dict[str, Any], item)
                    spec_sys = spec.get("system", system)
                    spec_effort = spec.get("effort", effort)
                    return await self._async_llm_query(
                        str(spec.get("prompt", "")),
                        context=spec.get("context"),
                        system=str(spec_sys) if spec_sys is not None else None,
                        effort=spec_effort,
                        depth=depth,
                    )
                return await self._async_llm_query(
                    str(item),
                    system=system,
                    effort=effort,
                    depth=depth,
                )

        return list(await asyncio.gather(*(_one(item) for item in items)))

    async def _run_child_step(
        self,
        child_ws: RlmWorkspace,
        history: list[Message],
        tool_schema: dict[str, Any],
        *,
        depth: int,
    ) -> tuple[ModelReply | None, str | None]:
        request = ModelRequest(
            instructions=_CHILD_RLM_SYSTEM,
            history=history,
            effort=self.policy.subcall_effort,
            answer_tokens=_CHILD_RLM_OUTPUT_TOKENS,
            tools=[tool_schema],
            cache_scope=f"{self._run.session_id}:rlm:child:d{depth}",
            runs_own=False,
            calls_allowed=True,
            reasoning_summary="none",
        )
        started = time.monotonic()  # real clock: a measured duration
        try:
            reply = await self._stream_once(request)
        except ModelError as error:
            elapsed = (time.monotonic() - started) * 1000.0  # real clock: a measured duration
            self.budget.record(
                RlmSubcallRecord(
                    kind="rlm_query",
                    depth=depth,
                    model=self._run.transport.model,
                    prompt_chars=sum(len(m.content) for m in history),
                    response_chars=0,
                    usage=Usage(),
                    elapsed_ms=elapsed,
                    error=str(error),
                )
            )
            return None, child_ws.get_answer() or f"[Recursive child RLM failed: {error}]"
        elapsed = (time.monotonic() - started) * 1000.0  # real clock: a measured duration
        self._record_subcall_usage(reply)
        self.budget.record(
            RlmSubcallRecord(
                kind="rlm_query",
                depth=depth,
                model=reply.model,
                prompt_chars=sum(len(m.content) for m in history),
                response_chars=len(reply.text),
                usage=reply.usage,
                elapsed_ms=elapsed,
            )
        )
        return reply, None

    async def _run_child_calls(
        self, child_ws: RlmWorkspace, history: list[Message], reply: ModelReply
    ) -> None:
        for call in reply.tool_calls:
            parsed = parse_arguments(call.arguments) or {}
            cell_res = await asyncio.to_thread(
                child_ws.execute,
                str(parsed.get("code", "")),
                stdout_max_chars=self.policy.stdout_max_chars,
                timeout_seconds=self.policy.cell_timeout_seconds,
            )
            out_json = json.dumps(
                {
                    "ok": cell_res.ok,
                    "stdout": redact(cell_res.stdout),
                    "error": redact(cell_res.error) if cell_res.error else None,
                    "variables": cell_res.variables,
                    "answer_set": cell_res.answer_set,
                },
                ensure_ascii=False,
            )
            history.append(
                Message("tool", out_json, tool_call_id=call.call_id, tool_name=call.name)
            )

    async def _async_rlm_query(
        self,
        query: str,
        context: Any,
        *,
        depth: int,
        max_iterations: int = 10,
    ) -> str:
        """True recursive RLM child loop; falls back to `llm_query` when `depth > max_depth`."""
        if depth > self.budget.max_depth:
            return await self._async_llm_query(query, context=context, depth=depth)
        if self._run.control.stop_requested:
            return "[RLM stopped: user requested stop]"

        child_ws = RlmWorkspace(
            session_id=f"{self._run.session_id}:d{depth}:{self.budget.subcalls_used}"
        )
        ctx_str = context if isinstance(context, str) else json.dumps(context, ensure_ascii=False)
        child_ws.put_context("root", ctx_str)
        self._bind_workspace(child_ws, depth=depth)

        child_tool_schema: dict[str, Any] = {
            "type": "function",
            "name": "RLMExecute",
            "description": (
                "Execute Python code inside this child RLM's persistent sandboxed REPL. "
                "`ctx` holds the context; `llm_query`, `llm_batch`, `rlm_query`, and "
                "`set_answer` are available."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Python code to execute."},
                },
                "required": ["code"],
                "additionalProperties": False,
            },
        }
        initial_prompt = f"Task: {query}\n\n" + format_offloaded_pointer(
            var_name="ctx",
            secondary="child RLM context",
            kind_label="Child Context",
            raw_text=ctx_str,
        )
        history: list[Message] = [Message("user", initial_prompt)]
        last_text = ""

        for _ in range(max(1, min(max_iterations, 15))):
            if self._run.control.stop_requested:
                last_text = "[RLM stopped: user requested stop]"
                break
            if refusal := self.budget.reserve_call(depth=depth, recursive=True):
                last_text = f"[RLM budget notice: {refusal}]"
                break
            reply, error_answer = await self._run_child_step(
                child_ws, history, child_tool_schema, depth=depth
            )
            if reply is None:
                last_text = error_answer or "[Recursive child RLM failed]"
                break
            history.append(reply.message())
            if reply.text.strip():
                last_text = redact(reply.text)
            if not reply.tool_calls:
                break
            await self._run_child_calls(child_ws, history, reply)
            if child_ws.get_answer() is not None:
                break

        return redact(child_ws.get_answer() or last_text or "[Child RLM produced no answer]")

    def _record_ptc_outcome(self, call_id: str, concrete_name: str, outcome: ToolOutcome) -> Any:
        task = self._run.tool_context.run_state.task
        if task:
            tasks.complete_step(self._run.connection, task, call_id, outcome.output)
        self.metrics.ptc_tool_calls += 1
        if not outcome.ok:
            self.metrics.ptc_errors += 1
        if outcome.ends_run:
            self.pending_ends_run = True
            self.pending_card_summary = outcome.summary
        if outcome.parks:
            self.pending_parks = True
            self.pending_card_summary = outcome.summary
        self.workspace.put_tool_output(call_id, concrete_name, outcome.output)
        try:
            return json.loads(outcome.output)
        except (ValueError, TypeError):
            return outcome.output

    def _ptc_refusal(self, name: str, offered: frozenset[str]) -> dict[str, Any] | None:
        if name in _FORBIDDEN_PTC_TOOLS:
            return {"error": f"Tool '{name}' cannot be called via atlas_tool; call it directly."}
        if name not in offered:
            return {
                "error": f"Tool '{name}' is not offered in this run.",
                "offered": sorted(offered),
            }
        decl = declared_now(name)
        if decl is not None and (
            decl.governance.effects.makes_card
            or decl.governance.effects.review is not None
            or decl.lifecycle.ends_run is not False
        ):
            return {
                "error": (
                    f"Tool '{name}' creates a user card, asks the user, or ends the turn and must "
                    "be invoked directly as a top-level tool call rather than via atlas_tool."
                )
            }
        return None

    async def _async_atlas_tool(self, name: str, kwargs: dict[str, Any]) -> Any:
        """Programmatic Tool Calling (PTC) through Atlas's shared action decision path."""
        offered = capability_names(self._run.tools, self._run.tool_context.catalog.tool_catalog)
        if blocked := self._ptc_refusal(name, offered):
            return blocked
        self._ptc_seq += 1
        prefix = self._outer_call_id or "rlm"
        call_id = f"{prefix}:ptc:{self._ptc_seq}"
        arguments = json.dumps(kwargs, ensure_ascii=False)
        concrete_name, concrete_args = concrete_call(name, arguments)
        if refusal := self._run.guard.before(concrete_name, concrete_args):
            self.metrics.ptc_tool_calls += 1
            self.metrics.ptc_errors += 1
            return {"error": refusal.output}
        task = self._run.tool_context.run_state.task
        if task and not tasks.start_step(
            self._run.connection, task, call_id, concrete_name, concrete_args
        ):
            return {"error": "Step already ran or task ownership changed."}
        if self._run.tool_answers is not None:
            outcome = self._run.tool_answers(concrete_name, concrete_args)
        else:
            context = replace(
                self._run.tool_context,
                run_state=replace(self._run.tool_context.run_state, tool_call_id=call_id),
                catalog=replace(self._run.tool_context.catalog, offered=offered),
            )
            started = time.time()  # noqa: TID251 - measures PTC tool duration
            outcome = await self._dispatch_once(name, arguments, context, offered=offered)
            ended = time.time()  # noqa: TID251 - measures PTC tool duration
            traces.tool_called(
                self._run.connection,
                call_id=call_id,
                name=concrete_name,
                arguments=concrete_args,
                output=outcome.output,
                ok=outcome.ok,
                summary=outcome.summary,
                ends_run=outcome.ends_run,
                started_at=started,
                now=ended,
            )
            self._run.guard.after(
                concrete_name, concrete_args, outcome.output, ok=outcome.ok, waited=False
            )
        return self._record_ptc_outcome(call_id, concrete_name, outcome)

    async def _dispatch_once(
        self,
        name: str,
        arguments: str,
        context: ToolContext,
        *,
        offered: frozenset[str],
    ) -> ToolOutcome:
        final: ToolOutcome | None = None
        async for event in run_call(name, arguments, context, offered=offered):
            if isinstance(event, ToolWaiting):
                continue
            final = event
        return final or ToolOutcome(
            '{"error":"Tool returned no outcome."}', ok=False, summary="No outcome."
        )

    async def _stream_once(self, request: ModelRequest) -> ModelReply:
        token = runs.current.set(self._run_record) if self._run_record is not None else None

        async def _collect() -> ModelReply:
            reply: ModelReply | None = None
            async with aclosing(self._run.transport.stream(request, heard=None)) as parts:
                async for part in parts:
                    if self._run.control.stop_requested:
                        raise ModelError("Sub-LM stopped by user.")
                    if isinstance(part, ModelReply):
                        reply = part
            if reply is None:
                raise ModelError("Sub-LM stream ended without a reply.")
            return reply

        try:
            stream_task: asyncio.Task[ModelReply] = asyncio.create_task(_collect())
            stop_task: asyncio.Task[bool] = asyncio.create_task(self._run.control.stopped.wait())
            done, pending = await asyncio.wait(
                {stream_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
            )
            for leftover in pending:
                leftover.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await leftover
            if stop_task in done and not stream_task.done():
                raise ModelError("Sub-LM stopped by user.")
            return stream_task.result()
        finally:
            if token is not None:
                runs.current.reset(token)

    def _record_subcall_usage(self, reply: ModelReply) -> None:
        record_usage(
            self._run.connection,
            self._run.session_id,
            task="run",
            model=reply.model,
            usage=reply.usage,
            call_id=reply.call_id,
            now=self._run.now(),
            message_id=None,
        )

    async def _async_session_messages(
        self, start: int, limit: int, role: str | None
    ) -> list[dict[str, Any]]:
        """Query full active-branch transcript including pre-compaction turns."""
        rows = self._run.connection.execute(
            "SELECT id, role, content, tool_name, compacted, summary, created_at "
            "FROM messages WHERE session_id=? AND (active=1 OR compacted=1) ORDER BY id",
            (self._run.session_id,),
        ).fetchall()
        filtered = [
            {
                "id": row[0],
                "role": row[1],
                "content": redact(row[2] or ""),
                "tool_name": row[3],
                "compacted": bool(row[4]),
                "summary": bool(row[5]),
                "created_at": row[6],
            }
            for row in rows
            if role is None or row[1] == role
        ]
        safe_limit = max(1, min(limit, 200))
        return filtered[start : start + safe_limit]

    async def _async_session_count(self) -> int:
        row = self._run.connection.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id=? AND (active=1 OR compacted=1)",
            (self._run.session_id,),
        ).fetchone()
        return int(row[0]) if row else 0

    async def _async_memory_read(self) -> dict[str, str]:
        blocks = prompt_blocks()
        return {f"block_{i}": redact(block) for i, block in enumerate(blocks)}

    async def _async_rolodex_index(self) -> str:
        offered = capability_names(self._run.tools, self._run.tool_context.catalog.tool_catalog)
        return redact(index_block(offered))

    async def _async_rolodex_search(self, query: str) -> Any:
        return await self._async_atlas_tool("SearchRolodex", {"query": query})


def attach_if_enabled(run: "RunContext") -> None:
    """Bind an RlmRuntime onto `run` when the session's frozen prompt enables `rlm_engine`."""
    if not rlm_context.enabled(run.connection, run.session_id):
        return
    runtime = RlmRuntime(run)
    runtime.attach()
    run.rlm = runtime
    run.tool_context = replace(
        run.tool_context,
        decision=replace(
            run.tool_context.decision,
            rlm_execute=runtime.execute_cell,
            rlm_read_var=runtime.read_var,
        ),
    )


def finish_complete(run: "RunContext", event: RunEvent) -> RunEvent:
    """Fold accumulated RLM subcall usage into the terminal MessageComplete event."""
    if not isinstance(event, MessageComplete) or run.rlm is None:
        return event
    run.rlm.snapshot_metrics()
    sub_usage = run.rlm.budget.total_usage
    if sub_usage.input_tokens or sub_usage.output_tokens or sub_usage.cost_usd:
        return replace(event, usage=event.usage + sub_usage)
    return event


def propagate_ptc_ending(runtime: RlmRuntime, event: ToolComplete) -> ToolComplete:
    """Propagate `ends_run` / `parks` triggered by an approval card inside `atlas_tool(...)`."""
    if not (runtime.pending_ends_run or runtime.pending_parks):
        return event
    return replace(
        event,
        ends_run=event.ends_run or runtime.pending_ends_run,
        parks=event.parks or runtime.pending_parks,
    )
