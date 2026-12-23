"""Atlas Code file and search tools: `CodeRead`, `CodeEdit`, `CodeWrite`, `CodeGrep`, `CodeGlob`.

Routes calls over the device line (`mac_commands`, `code.*`) when the bound `CodeSession` targets a
remote desktop device, or locally through `atlas.tools.code_local_exec` when `device_id is None`.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from atlas import pictures
from atlas.code_hashline import HashlineEdit, HashlineMismatchError
from atlas.devices.devices import NotAnswered, Refused
from atlas.integrations import file_text
from atlas.store import code_sessions
from atlas.store.code_sessions import CodeSession
from atlas.tools import code_local_exec
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.arguments import count, exact_text, flag, text
from atlas.tools.code_diagnostics import format_diagnostics_for_model
from atlas.tools.code_grants import (
    code_call_has_session_grant as code_call_has_session_grant,
)
from atlas.tools.code_grants import (
    has_code_session_grant as has_code_session_grant,
)
from atlas.tools.code_grants import (
    shell_grant_key as shell_grant_key,
)
from atlas.tools.code_local_exec import EditRequest, GrepOptions, WorkspaceBoundaryError
from atlas.tools.declarations import (
    ONLY_READS,
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    Step,
    Words,
    register,
)
from atlas.tools.file_words import file_words
from atlas.tools.tool_context import LookFailed, ToolContext
from atlas.tools.tool_outcome import tool_error
from atlas.tools.typed_tools import schema_from_model
from atlas.tools.untrusted import FROM_OTHERS

_CONNECTOR = "mac_commands"
_FILE_WITHIN_S = 30.0
_DEFAULT_READ_LIMIT = 250
_MAX_READ_LIMIT = 2000
_DEFAULT_GREP_MAX = 100
_MAX_GREP_MAX = 500
_DEFAULT_GLOB_LIMIT = 200
_MAX_GLOB_LIMIT = 1000


@dataclass(frozen=True)
class DeviceCall:
    """One `code.*` RPC request over `mac_commands`."""

    method: str
    payload: JsonObject
    within_s: float = _FILE_WITHIN_S
    changes: bool = False


class HashlineEditParam(BaseModel):
    """One hashline-anchored edit operation referencing `<line>:<hash>` tags from `CodeRead`."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["replace", "insert_after", "delete"] = Field(
        description="Edit operation: replace a line or range, insert after a line, or delete lines."
    )
    start_ref: str = Field(
        description="Starting `<line>:<2-char-hash>` anchor tag copied from `CodeRead`."
    )
    end_ref: str | None = Field(
        default=None,
        description="Optional inclusive ending `<line>:<2-char-hash>` anchor for multi-line edits.",
    )
    content: str = Field(
        default="",
        description="Replacement or inserted text (ignored for delete).",
    )


class CodeReadToolParams(BaseModel):
    path: str = Field(
        description=(
            "Workspace-relative or workspace-bound file path to read (UTF-8 text, images "
            ".png/.jpg/.jpeg/.webp/.gif, or .pdf)."
        )
    )
    start_line: int | None = Field(
        default=None,
        ge=1,
        description="1-indexed line number to start reading from (default 1).",
    )
    limit: int | None = Field(
        default=None,
        ge=1,
        le=_MAX_READ_LIMIT,
        description=(
            f"Maximum lines to return (default {_DEFAULT_READ_LIMIT}, at most {_MAX_READ_LIMIT})."
        ),
    )
    pages: str | None = Field(
        default=None,
        description='For PDF files: page range to read, such as "7", "1-5", or "10-".',
    )
    question: str | None = Field(
        default=None,
        description="Optional focus question when inspecting an image file.",
    )


class CodeEditToolParams(BaseModel):
    path: str = Field(description="Workspace-relative file path to edit.")
    edits: list[HashlineEditParam] | None = Field(
        default=None,
        description="Hashline-anchored edits using `<line>:<hash>` tags from `CodeRead`.",
    )
    old_string: str | None = Field(
        default=None,
        description="Exact substring to replace when not supplying hashline `edits`.",
    )
    new_string: str | None = Field(
        default=None,
        description="Replacement text for `old_string`.",
    )
    replace_all: bool | None = Field(
        default=None,
        description="When true, replace every occurrence of `old_string`.",
    )


class CodeWriteToolParams(BaseModel):
    path: str = Field(description="Workspace-relative file path to create or overwrite.")
    content: str = Field(description="Complete UTF-8 file contents to write.")


class CodeGrepToolParams(BaseModel):
    pattern: str = Field(description="Regular expression or literal string to search for.")
    path: str | None = Field(
        default=None,
        description="Optional workspace-relative file or subdirectory to scope the search.",
    )
    glob: str | None = Field(
        default=None,
        description="Optional file glob filter such as '*.py' or 'src/**/*.ts'.",
    )
    fixed_strings: bool | None = Field(
        default=None,
        description="When true, treat `pattern` as a literal string rather than a regex.",
    )
    case_sensitive: bool | None = Field(
        default=None,
        description="When false, match case-insensitively (default true).",
    )
    max_matches: int | None = Field(
        default=None,
        ge=1,
        le=_MAX_GREP_MAX,
        description=(
            f"Maximum matches to return inline (default {_DEFAULT_GREP_MAX}, "
            f"at most {_MAX_GREP_MAX})."
        ),
    )


class CodeGlobToolParams(BaseModel):
    pattern: str | None = Field(
        default=None,
        description="Optional glob pattern such as '*.py' or '**/*.test.ts'.",
    )
    path: str | None = Field(
        default=None,
        description="Optional workspace-relative subdirectory to list files under.",
    )
    limit: int | None = Field(
        default=None,
        ge=1,
        le=_MAX_GLOB_LIMIT,
        description=(
            f"Maximum file paths to return (default {_DEFAULT_GLOB_LIMIT}, "
            f"at most {_MAX_GLOB_LIMIT})."
        ),
    )


def session_or_error(context: ToolContext) -> CodeSession | str:
    """Resolve the session's bound `CodeSession`, or return a structured `tool_error`."""
    session = code_sessions.get(context.database, context.session_id)
    if session is None:
        return tool_error(
            "No Atlas Code workspace is bound to this session.",
            code="no_workspace",
        )
    return session


def use_device(session: CodeSession, context: ToolContext) -> bool:
    """Whether this tool call should execute over the remote desktop device line."""
    return session.device_id is not None and context.services.devices is not None


async def ask_code_device(
    context: ToolContext,
    session: CodeSession,
    call: DeviceCall,
) -> JsonObject | str:
    """Invoke a `code.*` method over `mac_commands` on `session.device_id`."""
    devices = context.services.devices
    assert devices is not None and session.device_id is not None
    if context.decision.authority_guard is not None:
        context.decision.authority_guard()
    try:
        answer = await devices.ask(
            _CONNECTOR,
            call.method,
            call.payload,
            within_s=call.within_s,
            stopped=context.run_state.stopped,
            device_id=session.device_id,
            changes=call.changes,
        )
    except Refused as refused:
        return tool_error(refused.message, code=refused.code)
    except NotAnswered as error:
        if call.changes and error.asked:
            return tool_error(
                f"{error} It may or may not have happened: inspect the workspace before retrying.",
                uncertain=True,
            )
        return tool_error(str(error))
    return dict(answer.result)


def _needs_review(session: CodeSession, context: ToolContext, tool_name: str) -> bool:
    return (
        session.approval_mode == "ask"
        and context.action.reviewed_card_id is None
        and context.decision.prepare_review is not None
        and not has_code_session_grant(context, "tool", tool_name)
    )


_IMAGE_LOOK_PROMPT = "Describe what this picture shows in detail, quoting any words in it exactly."
_DATA_URI_BASE64_SEP = ";base64,"


def _decode_media_data_uri(content: object) -> tuple[str, bytes] | None:
    if not isinstance(content, str) or not content.startswith("data:"):
        return None
    header, sep, payload = content.partition(_DATA_URI_BASE64_SEP)
    if not sep or not payload:
        return None
    mime = header[5:].strip().lower()
    if not (mime.startswith("image/") or mime == file_text.PDF):
        return None
    try:
        return mime, base64.b64decode(payload, validate=True)
    except (ValueError, binascii.Error):
        return None


async def _read_image_bytes(
    rel: str,
    raw: bytes,
    context: ToolContext,
    *,
    question: str | None,
) -> JsonObject | str:
    try:
        prepared = await pictures.prepared(raw)
    except pictures.Unreadable as err:
        return tool_error(f"Could not read image {rel}: {err}.")
    look_at = context.services.look_at
    if look_at is None:
        return tool_error("Atlas can't look at pictures here.")
    prompt = (
        f"{_IMAGE_LOOK_PROMPT}\n\nQuestion about the picture: {question}"
        if question
        else _IMAGE_LOOK_PROMPT
    )
    try:
        seen = await look_at(prepared, prompt, rep_file=True)
    except LookFailed as err:
        return tool_error(str(err))
    line_count = len(seen.splitlines())
    return {
        "path": rel,
        "kind": "image",
        "media_type": prepared.media_type,
        "content": seen,
        "picture": seen,
        "total_lines": line_count,
        "start_line": 1,
        "end_line": line_count,
        "truncated": False,
        "binary": False,
        "spilled_path": None,
    }


async def _read_pdf_bytes(
    root: Path | None,
    rel: str,
    raw: bytes,
    context: ToolContext,
    *,
    start_line: int,
    limit: int,
    pages: str | None,
) -> JsonObject | str:
    try:
        extracted = await file_words(raw, file_text.PDF, context, pages=pages, tool="CodeRead")
    except ValueError as err:
        return tool_error(f"Could not read PDF {rel}: {err}")
    sliced = await asyncio.to_thread(
        code_local_exec.format_text_slice,
        root,
        rel,
        extracted.text,
        start_line=start_line,
        limit=limit,
    )
    result: JsonObject = {**sliced, "kind": "pdf"}
    if extracted.outline:
        result["outline"] = extracted.outline
    if extracted.said:
        result["message"] = f"Read {rel}.{extracted.said}"
    return result


async def _read_local_file(
    session: CodeSession,
    path: str,
    *,
    start_line: int,
    limit: int,
    pages: str | None,
    question: str | None,
    context: ToolContext,
) -> JsonObject | str:
    kind = code_local_exec.classify_read_kind(path)
    try:
        if kind in ("image", "pdf"):
            root, rel, raw = await asyncio.to_thread(
                code_local_exec.read_workspace_bytes,
                session.workspace_root,
                path,
            )
            if kind == "image":
                return await _read_image_bytes(rel, raw, context, question=question)
            return await _read_pdf_bytes(
                root, rel, raw, context, start_line=start_line, limit=limit, pages=pages
            )
        return await asyncio.to_thread(
            code_local_exec.read_file,
            session.workspace_root,
            path,
            start_line=start_line,
            limit=limit,
        )
    except (
        WorkspaceBoundaryError,
        FileNotFoundError,
        IsADirectoryError,
        ValueError,
        OSError,
    ) as err:
        return tool_error(str(err))


async def code_read(args: JsonObject, context: ToolContext) -> str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session
    path = text(args, "path")
    if path is None:
        return tool_error("path is required.")
    start_line = count(args, "start_line", 1)
    limit = count(args, "limit", _DEFAULT_READ_LIMIT, at_most=_MAX_READ_LIMIT)
    pages = text(args, "pages")
    question = text(args, "question")

    if use_device(session, context):
        payload: JsonObject = {
            "workspace": session.workspace_root,
            "path": path,
            "start_line": start_line,
            "limit": limit,
        }
        result = await ask_code_device(context, session, DeviceCall("code.read", payload))
        if isinstance(result, str):
            return result
        if result.get("binary") is True and (
            decoded := _decode_media_data_uri(result.get("content"))
        ):
            mime, raw = decoded
            rel = str(result.get("path") or path)
            max_bytes = code_local_exec.effective_media_limit()
            if len(raw) > max_bytes:
                return tool_error(
                    f"File exceeds the safe read limit ({len(raw):,} bytes > "
                    f"{max_bytes:,} bytes): {rel}"
                )
            if mime.startswith("image/"):
                result = await _read_image_bytes(rel, raw, context, question=question)
            else:
                result = await _read_pdf_bytes(
                    None, rel, raw, context, start_line=start_line, limit=limit, pages=pages
                )
            if isinstance(result, str):
                return result
    else:
        result = await _read_local_file(
            session,
            path,
            start_line=start_line,
            limit=limit,
            pages=pages,
            question=question,
            context=context,
        )
        if isinstance(result, str):
            return result

    return json.dumps({**result, "untrusted": FROM_OTHERS}, ensure_ascii=False)


def _parse_single_edit(item: object) -> HashlineEdit | str:
    if not isinstance(item, dict):
        return tool_error("Each item in edits must be an object.")
    entry = cast(JsonObject, item)
    op_map: dict[object, Literal["replace", "insert_after", "delete"]] = {
        "replace": "replace",
        "insert_after": "insert_after",
        "delete": "delete",
    }
    edit_op = op_map.get(entry.get("op"))
    if edit_op is None:
        return tool_error(f"Unsupported edit op: {entry.get('op')!r}.")
    start_ref = entry.get("start_ref")
    end_ref = entry.get("end_ref")
    content = entry.get("content", "")
    if not isinstance(start_ref, str) or not start_ref.strip():
        return tool_error("Each hashline edit requires start_ref.")
    if (end_ref is not None and not isinstance(end_ref, str)) or not isinstance(content, str):
        return tool_error("end_ref (when set) and content must be strings.")
    return HashlineEdit(op=edit_op, start_ref=start_ref, end_ref=end_ref, content=content)


def _parse_hashline_edits(raw_edits: object) -> list[HashlineEdit] | str:
    if raw_edits is None:
        return []
    if not isinstance(raw_edits, list):
        return tool_error("edits must be a list of hashline edit objects.")
    parsed: list[HashlineEdit] = []
    for item in cast(list[object], raw_edits):
        one = _parse_single_edit(item)
        if isinstance(one, str):
            return one
        parsed.append(one)
    return parsed


def _parse_edit_request(args: JsonObject) -> tuple[str, EditRequest] | str:
    path = text(args, "path")
    if path is None:
        return tool_error("path is required.")
    edits = _parse_hashline_edits(args.get("edits"))
    if isinstance(edits, str):
        return edits
    old_string, new_string = exact_text(args, "old_string"), exact_text(args, "new_string")
    if not edits and (old_string is None or new_string is None):
        return tool_error("Provide either hashline edits or both old_string and new_string.")
    return path, EditRequest(edits, old_string, new_string, flag(args, "replace_all"))


async def _execute_code_edit(
    session: CodeSession,
    context: ToolContext,
    path: str,
    request: EditRequest,
) -> JsonObject | str:
    if use_device(session, context):
        payload: JsonObject = {
            "workspace": session.workspace_root,
            "path": path,
            "edits": [
                {"op": e.op, "start_ref": e.start_ref, "end_ref": e.end_ref, "content": e.content}
                for e in request.edits
            ],
            "old_string": request.old_string,
            "new_string": request.new_string,
            "replace_all": request.replace_all,
        }
        return await ask_code_device(
            context, session, DeviceCall("code.edit", payload, changes=True)
        )
    try:
        return await asyncio.to_thread(
            code_local_exec.edit_file, session.workspace_root, path, request
        )
    except HashlineMismatchError as err:
        detail = "; ".join(err.mismatches)
        return tool_error(
            f"Hashline mismatch ({detail}). Retry using the fresh lines in `snippets`.",
            code="hashline_mismatch",
            snippets=err.snippets,
        )
    except (
        WorkspaceBoundaryError,
        FileNotFoundError,
        IsADirectoryError,
        ValueError,
        OSError,
    ) as err:
        return tool_error(str(err))


def _with_diagnostics_summary(result: JsonObject) -> JsonObject:
    raw_diagnostics = result.get("diagnostics")
    if not isinstance(raw_diagnostics, list) or not raw_diagnostics:
        return result
    items = [
        cast(JsonObject, item)
        for item in cast(list[object], raw_diagnostics)
        if isinstance(item, dict)
    ]
    summary = format_diagnostics_for_model(items)
    if not summary:
        return result
    return {**result, "diagnostics_summary": summary}


async def code_edit(args: JsonObject, context: ToolContext) -> str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session
    if session.approval_mode == "plan":
        return tool_error(
            "Session is in plan mode: CodeEdit is not allowed. Switch approval_mode to ask or "
            "auto before modifying files.",
            code="plan_mode",
        )
    parsed = _parse_edit_request(args)
    if isinstance(parsed, str):
        return parsed
    if _needs_review(session, context, "CodeEdit"):
        assert context.decision.prepare_review is not None
        return await context.decision.prepare_review("CodeEdit", args, context)

    path, request = parsed
    result = await _execute_code_edit(session, context, path, request)
    if isinstance(result, str):
        return result
    return json.dumps(_with_diagnostics_summary(result), ensure_ascii=False)


async def _execute_code_write(
    session: CodeSession,
    context: ToolContext,
    path: str,
    content: str,
) -> JsonObject | str:
    if use_device(session, context):
        payload: JsonObject = {
            "workspace": session.workspace_root,
            "path": path,
            "content": content,
        }
        return await ask_code_device(
            context, session, DeviceCall("code.write", payload, changes=True)
        )
    try:
        return await asyncio.to_thread(
            code_local_exec.write_file,
            session.workspace_root,
            path,
            content=content,
        )
    except (WorkspaceBoundaryError, IsADirectoryError, ValueError, OSError) as err:
        return tool_error(str(err))


async def code_write(args: JsonObject, context: ToolContext) -> str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session
    if session.approval_mode == "plan":
        return tool_error(
            "Session is in plan mode: CodeWrite is not allowed. Switch approval_mode to ask or "
            "auto before creating or overwriting files.",
            code="plan_mode",
        )
    path = text(args, "path")
    content = exact_text(args, "content")
    if path is None or content is None:
        return tool_error("path and content are required.")
    if _needs_review(session, context, "CodeWrite"):
        assert context.decision.prepare_review is not None
        return await context.decision.prepare_review("CodeWrite", args, context)

    result = await _execute_code_write(session, context, path, content)
    if isinstance(result, str):
        return result
    return json.dumps(_with_diagnostics_summary(result), ensure_ascii=False)


async def code_grep(args: JsonObject, context: ToolContext) -> str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session
    pattern = exact_text(args, "pattern")
    if not pattern:
        return tool_error("pattern is required.")
    opts = GrepOptions(
        path=text(args, "path"),
        glob=text(args, "glob"),
        fixed_strings=flag(args, "fixed_strings"),
        case_sensitive=args.get("case_sensitive") is not False,
        max_matches=count(args, "max_matches", _DEFAULT_GREP_MAX, at_most=_MAX_GREP_MAX),
    )

    if use_device(session, context):
        payload: JsonObject = {
            "workspace": session.workspace_root,
            "pattern": pattern,
            "path": opts.path,
            "glob": opts.glob,
            "fixed_strings": opts.fixed_strings,
            "case_sensitive": opts.case_sensitive,
            "max_matches": opts.max_matches,
        }
        result = await ask_code_device(context, session, DeviceCall("code.grep", payload))
        if isinstance(result, str):
            return result
    else:
        try:
            result = await code_local_exec.grep_files(session.workspace_root, pattern, opts)
        except (WorkspaceBoundaryError, FileNotFoundError, ValueError, OSError) as err:
            return tool_error(str(err))

    return json.dumps({**result, "untrusted": FROM_OTHERS}, ensure_ascii=False)


async def code_glob(args: JsonObject, context: ToolContext) -> str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session
    pattern = text(args, "pattern")
    subpath = text(args, "path")
    limit = count(args, "limit", _DEFAULT_GLOB_LIMIT, at_most=_MAX_GLOB_LIMIT)

    if use_device(session, context):
        payload: JsonObject = {
            "workspace": session.workspace_root,
            "pattern": pattern,
            "path": subpath,
            "limit": limit,
        }
        result = await ask_code_device(context, session, DeviceCall("code.glob", payload))
        if isinstance(result, str):
            return result
    else:
        try:
            result = await code_local_exec.glob_files(
                session.workspace_root,
                pattern=pattern,
                path=subpath,
                limit=limit,
            )
        except (WorkspaceBoundaryError, FileNotFoundError, ValueError, OSError) as err:
            return tool_error(str(err))

    return json.dumps({**result, "untrusted": FROM_OTHERS}, ensure_ascii=False)


def _about_path(verb: Literal["read", "edit", "write"], fallback: str) -> Step:
    def about(args: JsonObject) -> Words | None:
        path = text(args, "path")
        return (verb, path) if path else None

    return Step((verb, fallback), about=about)


register(
    "CodeRead",
    schema_from_model(
        "Read a bounded slice of a workspace file with `<line>:<hash>|<text>` hashline anchors "
        "used by `CodeEdit`, or inspect workspace images (`.png`, `.jpg`, `.jpeg`, `.webp`, "
        "`.gif`) and PDF documents (`.pdf`, with optional `pages`). Prefer this over running "
        "`cat`, `head`, or `tail` in `CodeShell`; not for searching across files (use `CodeGrep` "
        "instead). Returns the formatted content, line range, total line count, truncation "
        "status, and any spilled output path.",
        CodeReadToolParams,
    ),
    code_read,
    namespace="atlas",
    step=_about_path("read", "a workspace file"),
    status="coding",
    effects=ONLY_READS,
    needs=None,
    from_others=True,
)

register(
    "CodeEdit",
    schema_from_model(
        "Apply atomic hashline-anchored edits (`edits` referencing `<line>:<hash>` tags from "
        "`CodeRead`) or an exact-string replacement (`old_string`/`new_string`) inside the bound "
        "workspace. Not for creating new files or replacing an entire file from scratch (use "
        "`CodeWrite` instead). Returns the edited path, unified diff, added and removed line "
        "counts, and the edit strategy used.",
        CodeEditToolParams,
    ),
    code_edit,
    card=ActionCard(
        "Atlas Code",
        "Edit {path|a workspace file}",
        "Edit",
        (Line("File", "path"),),
        quiet=("edits", "old_string", "new_string", "replace_all"),
        no="Deny",
    ),
    namespace="atlas",
    step=_about_path("edit", "a workspace file"),
    status="coding",
    effects=Effects(
        acts=True,
        review="mixed",
        auto_review=AsItRuns("edits a file inside the Atlas Code workspace"),
    ),
    needs=None,
    in_a_run=InARun(progress=True),
    from_others=True,
)

register(
    "CodeWrite",
    schema_from_model(
        "Create a new file or overwrite an entire file atomically inside the bound workspace, "
        "creating missing parent directories. Not for targeted edits to an existing file (prefer "
        "`CodeEdit` instead). Returns the written path, unified diff, added and removed line "
        "counts, and whether the file was newly created.",
        CodeWriteToolParams,
    ),
    code_write,
    card=ActionCard(
        "Atlas Code",
        "Write {path|a workspace file}",
        "Write",
        (Line("File", "path"),),
        quiet=("content",),
        no="Deny",
    ),
    namespace="atlas",
    step=_about_path("write", "a workspace file"),
    status="coding",
    effects=Effects(
        acts=True,
        review="mixed",
        auto_review=AsItRuns("creates or overwrites a file inside the Atlas Code workspace"),
    ),
    needs=None,
    in_a_run=InARun(progress=True),
)

register(
    "CodeGrep",
    schema_from_model(
        "Search workspace file contents with ripgrep (falling back to Python search when `rg` is "
        "absent), returning each match with its `<line>` and 2-char hashline tag. Prefer this "
        "over `grep` or `rg` in `CodeShell`; not for listing files by path (use `CodeGlob` "
        "instead). Returns matching lines, total match count, truncation flag, and any spilled "
        "output path.",
        CodeGrepToolParams,
    ),
    code_grep,
    namespace="atlas",
    step=("search", "workspace files"),
    status="coding",
    effects=ONLY_READS,
    needs=None,
    from_others=True,
)

register(
    "CodeGlob",
    schema_from_model(
        "List files in the bound workspace matching an optional glob pattern, ordered newest "
        "modified first and respecting ignore rules. Prefer this over `find` or `ls` in "
        "`CodeShell`; not for searching file contents (use `CodeGrep` instead). Returns "
        "workspace-relative file paths, total count, and truncation flag.",
        CodeGlobToolParams,
    ),
    code_glob,
    namespace="atlas",
    step=("find", "workspace files"),
    status="coding",
    effects=ONLY_READS,
    needs=None,
    from_others=True,
)
