"""Atlas Code `CodeScript` tool (Code Mode): run a sandboxed JavaScript script batching
workspace reads, searches, edits, writes, git context, and shell commands in one step."""

from __future__ import annotations

import inspect
import json
from collections.abc import Awaitable, Callable
from typing import cast

from pydantic import BaseModel, Field

from atlas.store.code_sessions import CodeSession
from atlas.tools import code_script_exec
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.arguments import count, exact_text, flag
from atlas.tools.code_local_exec import WorkspaceBoundaryError
from atlas.tools.code_script_exec import ScriptWebHandlers
from atlas.tools.code_tools import (
    DeviceCall,
    ask_code_device,
    has_code_session_grant,
    session_or_error,
    use_device,
)
from atlas.tools.declarations import (
    AsItRuns,
    Effects,
    Handler,
    InARun,
    JsonObject,
    declared_now,
    register,
)
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_outcome import tool_error
from atlas.tools.typed_tools import schema_from_model
from atlas.tools.untrusted import FROM_OTHERS

_DEFAULT_SCRIPT_SECONDS = 60
_MAX_SCRIPT_SECONDS = 240
_DEVICE_ANSWER_BUFFER_S = 15.0

CODE_SCRIPT_TS_SURFACE = (
    "declare const tools: {\n"
    "  read(path: string, opts?: {start_line?: number; limit?: number}): "
    "Promise<{path: string; content: string; total_lines: number; truncated: boolean}>;\n"
    "  grep(pattern: string, opts?: {path?: string; glob?: string; fixed_strings?: boolean; "
    "case_sensitive?: boolean; max_matches?: number}): "
    "Promise<{matches: Array<{path: string; line: number; hash: string; text: string}>; "
    "total_matches: number}>;\n"
    "  glob(pattern?: string | null, opts?: {path?: string; limit?: number}): "
    "Promise<{files: string[]; total_files: number}>;\n"
    "  edit(path: string, opts: {edits?: Array<{op: 'replace'|'insert_after'|'delete'; "
    "start_ref: string; end_ref?: string|null; content?: string}>; "
    "old_string?: string; new_string?: string; replace_all?: boolean}): "
    "Promise<{path: string; diff: string; added: number; removed: number}>;\n"
    "  write(path: string, content: string): "
    "Promise<{path: string; diff: string; added: number; removed: number}>;\n"
    "  shell(command: string, opts?: {cwd?: string; seconds?: number}): "
    "Promise<{exit_code: number|null; output: string; timed_out: boolean}>;\n"
    "  gitContext(): Promise<{root: string; branch: string|null; head: string|null; "
    "dirty: boolean; status_summary: string; instruction_files: Record<string, string>}>;\n"
    "  webSearch(query: string, opts?: {max_results?: number}): Promise<Record<string, unknown>>;\n"
    "  webFetch(url: string): Promise<Record<string, unknown>>;\n"
    "};"
)


class CodeScriptToolParams(BaseModel):
    code: str = Field(
        description="Async JS body (top-level or `tools.<name>` bindings + `console.log`). "
        "Use `return <value>` to return distilled output."
    )
    allow_mutations: bool = Field(
        default=False,
        description="False (default) is read-only; true allows edit/write/mutating shell.",
    )
    seconds: int = Field(
        default=_DEFAULT_SCRIPT_SECONDS,
        ge=1,
        le=_MAX_SCRIPT_SECONDS,
        description=(
            f"Timeout in seconds (default {_DEFAULT_SCRIPT_SECONDS}, max {_MAX_SCRIPT_SECONDS})."
        ),
    )


def _script_only_reads(args: JsonObject) -> bool:
    return not flag(args, "allow_mutations")


def _script_mutates(args: JsonObject) -> bool:
    return flag(args, "allow_mutations")


def _parse_tool_json(raw: str) -> JsonObject:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {"output": raw}
    if isinstance(parsed, dict):
        return cast(JsonObject, parsed)
    return {"output": parsed}


def _make_web_search_hook(
    handler: Handler, context: ToolContext
) -> Callable[[str, int], Awaitable[JsonObject]]:
    async def _search(query: str, max_results: int) -> JsonObject:
        res = handler({"search_term": query, "max_results": max_results}, context)
        raw = await res if inspect.isawaitable(res) else res
        return _parse_tool_json(raw)

    return _search


def _make_web_fetch_hook(
    handler: Handler, context: ToolContext
) -> Callable[[str], Awaitable[JsonObject]]:
    async def _fetch(url: str) -> JsonObject:
        res = handler({"url": url}, context)
        raw = await res if inspect.isawaitable(res) else res
        return _parse_tool_json(raw)

    return _fetch


def _build_web_handlers(context: ToolContext) -> ScriptWebHandlers:
    search_decl = declared_now("WebSearch")
    fetch_decl = declared_now("WebFetch")
    has_search = search_decl is not None and (
        context.services.web is not None
        or context.services.subscription_web is not None
        or search_decl.check_fn is None
        or search_decl.check_fn()
    )
    has_fetch = fetch_decl is not None and (
        context.services.web is not None or fetch_decl.check_fn is None or fetch_decl.check_fn()
    )
    return ScriptWebHandlers(
        search=_make_web_search_hook(search_decl.handler, context)
        if has_search and search_decl is not None
        else None,
        fetch=_make_web_fetch_hook(fetch_decl.handler, context)
        if has_fetch and fetch_decl is not None
        else None,
        on_output=context.run_state.emit_output,
    )


async def _execute_code_script(
    session: CodeSession,
    context: ToolContext,
    *,
    code: str,
    allow_mutations: bool,
    seconds: int,
) -> str:
    emit = context.run_state.emit_output
    if use_device(session, context):
        payload: JsonObject = {
            "workspace": session.workspace_root,
            "code": code,
            "allow_mutations": allow_mutations,
            "seconds": seconds,
        }
        call = DeviceCall(
            "code.script",
            payload,
            within_s=seconds + _DEVICE_ANSWER_BUFFER_S,
            changes=allow_mutations,
        )
        if emit is not None:
            emit("[script] running on connected device...\n")
        result = await ask_code_device(context, session, call)
        if isinstance(result, str):
            return result
        if emit is not None:
            tool_calls = int(result.get("tool_calls") or 0)
            status = "done" if result.get("ok") else f"error: {result.get('error') or 'failed'}"
            emit(f"[script] finished ({tool_calls} tool calls, {status})\n")
    else:
        try:
            result = await code_script_exec.run_script(
                session.workspace_root,
                code,
                allow_mutations=allow_mutations,
                seconds=seconds,
                web_handlers=_build_web_handlers(context),
            )
        except (WorkspaceBoundaryError, ValueError, RuntimeError, OSError) as err:
            return tool_error(str(err))
    return json.dumps({**result, "untrusted": FROM_OTHERS}, ensure_ascii=False)


async def code_script(args: JsonObject, context: ToolContext) -> str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session

    code = exact_text(args, "code")
    if not code or not code.strip():
        return tool_error("code is required.")
    allow_mutations = flag(args, "allow_mutations")
    seconds = count(args, "seconds", _DEFAULT_SCRIPT_SECONDS, at_most=_MAX_SCRIPT_SECONDS)

    if allow_mutations and session.approval_mode == "plan":
        return tool_error(
            "Session is in plan mode: CodeScript with allow_mutations=true is not allowed. "
            "Switch approval_mode to ask or auto before mutating the workspace, or run a "
            "read-only script with allow_mutations=false.",
            code="plan_mode",
        )

    if (
        allow_mutations
        and session.approval_mode == "ask"
        and context.action.reviewed_card_id is None
        and context.decision.prepare_review is not None
        and not has_code_session_grant(context, "tool", "CodeScript")
    ):
        return await context.decision.prepare_review("CodeScript", args, context)

    return await _execute_code_script(
        session,
        context,
        code=code,
        allow_mutations=allow_mutations,
        seconds=seconds,
    )


register(
    "CodeScript",
    schema_from_model(
        "Run a sandboxed async JS script batching multi-file reads, searches, edits, or shell "
        "checks in one step so full untruncated data stays in script memory and only distilled "
        "results enter context. Returns the script's return value, logs, and tool call count. "
        "Prefer CodeRead/CodeEdit/CodeGrep/CodeGlob for 1-2 simple calls.\n"
        f"```ts\n{CODE_SCRIPT_TS_SURFACE}\n```",
        CodeScriptToolParams,
    ),
    code_script,
    card=ActionCard(
        "Atlas Code",
        "Run a workspace script",
        "Run",
        (Line("Allow mutations", "allow_mutations"),),
        quiet=("code", "seconds"),
        no="Deny",
    ),
    namespace="atlas",
    step=("run", "a workspace script"),
    status="coding",
    effects=Effects(
        review="mixed",
        only_reads=_script_only_reads,
        acts=_script_mutates,
        auto_review=AsItRuns(
            "runs a mutating JavaScript script inside the Atlas Code workspace",
            only_looks=_script_only_reads,
        ),
    ),
    in_a_run=InARun(progress=_script_mutates, failure_tolerant=True),
    from_others=True,
)
