"""Canvases: reports, memos and dashboards Atlas writes as one module of its kit and the user
reads beside the chat (.scratch/files-and-documents/issues/16). A write type-checks and compiles
the module on the server (`canvas_compiler`); one that compiles becomes the Canvas's newest
version, published to the chat as its card, and one that doesn't comes back with its errors by
line and column, kept as the draft the next edit patches while the last version that compiled
keeps showing. A write or edit made from a version another replaced meanwhile (a routine's
refresh beside a chat's edit) is refused, not stacked on it."""

import hashlib
import json
import re
from dataclasses import asdict
from typing import Any, cast

from atlas.integrations.canvas_compiler import Compiled, CompilerMissing, compile_canvas
from atlas.store import canvases, file_shares, published_files
from atlas.tools import canvas_sources
from atlas.tools.arguments import text
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error

_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def _file_name(title: str) -> str:
    named = _UNSAFE.sub(" ", title).strip(" .") or "Canvas"
    return named[:120] + published_files.CANVAS


def _with_lines(source: str, error: dict[str, Any]) -> dict[str, Any]:
    """`error` with the source around its line, that line marked `>`, as its `near`."""
    line = error.get("line")
    if not isinstance(line, int):
        return error
    lines = source.splitlines()
    shown = range(max(1, line - 2), min(len(lines), line + 2) + 1)
    near = "\n".join(f"{'>' if at == line else ' '} {at:>4} | {lines[at - 1]}" for at in shown)
    return {**error, "near": near}


async def _written(
    context: ToolContext, canvas_id: str, title: str, source: str, after: int
) -> str:
    """`source`, made from version `after` (0 for none), compiled as `canvas_id`'s newest version,
    or kept as its draft with the errors."""
    try:
        compiled = _sources_refused(source) or await compile_canvas(source)
    except CompilerMissing as error:
        return tool_error(str(error))
    except TimeoutError:
        return tool_error("This Canvas took too long to compile. Make it simpler and write it.")
    except ConnectionResetError:
        return tool_error("The Canvas compiler didn't answer. Try the write again.")
    if canvases.moved(context.database, canvas_id, after):
        return _moved(canvas_id)
    now = context.clock().timestamp()
    if compiled.module is None:
        errors = [_with_lines(source, error) for error in compiled.errors]
        canvases.keep_draft(context.database, canvas_id, source, errors, now)
        context.database.commit()
        showing = canvases.newest(context.database, canvas_id)
        return tool_error(
            "This Canvas didn't compile. Fix each error with EditCanvas on this canvas_id"
            + (
                f"; version {showing.version} keeps showing until one compiles."
                if showing
                else "; nothing shows until it compiles."
            ),
            canvas_id=canvas_id,
            errors=errors,
        )
    task = context.task
    if task is None:
        return tool_error("A Canvas is written in a task.")
    content = source.encode()
    file = published_files.publish(
        context.database,
        task_id=task.id,
        session_id=task.session_id,
        name=_file_name(title),
        content=content,
        digest=hashlib.sha256(content).hexdigest(),
        now=now,
    )
    version = canvases.add_version(
        context.database,
        canvas_id,
        source=source,
        module=compiled.module,
        file_id=file.id,
        title=title,
        now=now,
    )
    context.database.commit()
    return json.dumps(
        {
            "canvas_id": canvas_id,
            "version": version.version,
            "file": asdict(file),
            "message": f"Wrote {title}; it shows in the chat.",
            # The model's alone: the step shows only `message`.
            "card": "Its card shows in the chat by itself; put no MEDIA: line for a Canvas.",
        },
        ensure_ascii=False,
    )


def _sources_refused(source: str) -> Compiled | None:
    """The sources block's broken rule as a compile error on its first line; None when it keeps
    every rule (or there is none)."""
    try:
        canvas_sources.declared(source)
    except canvas_sources.Refused as refused:
        return Compiled(None, [{"line": 1, "column": 1, "message": str(refused)}])
    return None


def _moved(canvas_id: str) -> str:
    return tool_error(
        "Nothing was changed: this Canvas changed while you were changing it. Read it again "
        "with ReadCanvas and make the change to what it is now.",
        canvas_id=canvas_id,
    )


async def write(args: JsonObject, context: ToolContext) -> str:
    source = args.get("contents")
    if not isinstance(source, str) or not source.strip():
        return tool_error("Give the whole Canvas module in contents.")
    canvas_id = text(args, "canvas_id")
    after = 0
    if canvas_id:
        found = canvases.find(context.database, canvas_id)
        if found is None:
            return tool_error("No Canvas has this canvas_id. List them with ListCanvases.")
        title = text(args, "title") or found.title
        after = found.current.version if found.current else 0
    else:
        title = text(args, "title") or _title_in(source) or "Canvas"
        canvas_id = canvases.new(context.database, title, context.clock().timestamp())
        context.database.commit()
    return await _written(context, canvas_id, title, source, after)


def _edited(source: str, edits: list[JsonObject]) -> tuple[str, list[str]]:
    """`source` with each exact edit applied in order, and what failed; all or none."""
    failed: list[str] = []
    for index, edit in enumerate(edits, 1):
        old, new = edit.get("old_string"), edit.get("new_string")
        if not isinstance(old, str) or not old or not isinstance(new, str):
            failed.append(f"Edit {index} needs old_string and new_string.")
            continue
        found = source.count(old)
        if found == 0:
            failed.append(f"Edit {index}: old_string isn't in the source (no_match).")
        elif found > 1 and edit.get("replace_all") is not True:
            failed.append(
                f"Edit {index}: old_string is there {found} times (ambiguous); give more of the "
                "text around it, or replace_all."
            )
        else:
            source = source.replace(old, new)
    return source, failed


async def edit(args: JsonObject, context: ToolContext) -> str:
    found = canvases.find(context.database, text(args, "canvas_id") or "")
    if found is None:
        return tool_error("No Canvas has this canvas_id. List them with ListCanvases.")
    given = args.get("edits")
    edits: list[JsonObject] = (
        [
            cast(JsonObject, each) if isinstance(each, dict) else {}
            for each in cast(list[Any], given)
        ]
        if isinstance(given, list)
        else [
            {
                "old_string": args.get("old_string"),
                "new_string": args.get("new_string"),
                "replace_all": args.get("replace_all"),
            }
        ]
    )
    # A draft that didn't compile is what the edit patches; else the version showing.
    if found.draft is not None:
        source = found.draft
    elif found.current is not None:
        source = found.current.source
    else:
        return tool_error("This Canvas has no source yet; write it with WriteCanvas.")
    changed, failed = _edited(source, edits)
    if failed:
        return tool_error("Nothing was changed. " + " ".join(failed), canvas_id=found.id)
    after = found.current.version if found.current else 0
    return await _written(context, found.id, text(args, "title") or found.title, changed, after)


async def read(args: JsonObject, context: ToolContext) -> str:
    found = canvases.find(context.database, text(args, "canvas_id") or "")
    if found is None:
        return tool_error("No Canvas has this canvas_id. List them with ListCanvases.")
    return json.dumps(
        {
            "canvas_id": found.id,
            "title": found.title,
            "version": found.current.version if found.current else None,
            "source": found.current.source if found.current else None,
            **(
                {"draft": found.draft, "draft_errors": found.draft_errors}
                if found.draft is not None
                else {}
            ),
        },
        ensure_ascii=False,
    )


async def listing(args: JsonObject, context: ToolContext) -> str:
    query = (text(args, "query") or "").lower()
    now = context.clock().timestamp()
    return json.dumps(
        {
            "canvases": [
                {
                    "canvas_id": each.id,
                    "title": each.title,
                    "version": each.current.version if each.current else None,
                    "updated_at": each.updated_at,
                    "sharing": file_shares.sharing_of(
                        context.database, file_shares.Target(None, each.id), now
                    ),
                }
                for each in canvases.listed(context.database)
                if query in each.title.lower()
            ]
        },
        ensure_ascii=False,
    )


_PAGE_TITLE = re.compile(r"<Page\b[^>]*\btitle=(?:\"([^\"]+)\"|\{\s*\"([^\"]+)\"\s*\})")


def _title_in(source: str) -> str | None:
    found = _PAGE_TITLE.search(source)
    return (found.group(1) or found.group(2)) if found else None


_CONTENTS: dict[str, Any] = {
    "type": "string",
    "description": (
        'The whole `.canvas.tsx` module: imports only from "atlas/canvas", default-exports a '
        "component returning a Page, data written inline, no network calls."
    ),
}

register(
    "WriteCanvas",
    {
        "description": (
            "Write a Canvas (a report, memo or dashboard the user reads beside the chat) as one "
            "whole module of Atlas's kit, or replace a Canvas's whole module by its canvas_id. "
            "Load the canvas skill first. The module is type-checked in strict mode and "
            "compiled; errors come back with line and column and the canvas_id to fix them "
            "with EditCanvas. A Canvas that compiles shows in the chat. To change part of one, "
            "use EditCanvas instead. Returns the canvas_id, its new version and its file."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "contents": _CONTENTS,
                "canvas_id": {
                    "type": "string",
                    "description": "The Canvas to replace; leave out for a new one.",
                },
                "title": {"type": "string", "description": "Defaults to the Page's title."},
            },
            "required": ["contents"],
        },
    },
    write,
    makes_file=True,
    namespace="atlas",
    step=("write", "a Canvas"),
    effects=Effects(acts=True, made_or_sent=True),
)
_ID = {"type": "string", "description": "The Canvas, from WriteCanvas or ListCanvases."}
_EDIT = {
    "type": "object",
    "properties": {
        "old_string": {"type": "string", "description": "Exact text of the source, once."},
        "new_string": {
            "type": "string",
            "description": "One edit: the text to put in its place.",
        },
        "replace_all": {"type": "boolean", "description": "Every place old_string is."},
    },
    "required": ["old_string", "new_string"],
}
register(
    "EditCanvas",
    {
        "description": (
            "Change a Canvas by exact text edits to its source, applied in order and compiled "
            "once: the draft a failed write left, else the version showing. If any edit doesn't "
            "match, nothing changes. Errors come back as WriteCanvas's do. Not for a new Canvas "
            "or a whole rewrite (WriteCanvas). Returns the canvas_id, its new version and its "
            "file."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "canvas_id": _ID,
                "edits": {
                    "type": "array",
                    "items": _EDIT,
                    "description": (
                        "Several edits, applied in order; or one edit with "
                        "old_string and new_string."
                    ),
                },
                "old_string": {
                    "type": "string",
                    "description": (
                        "One edit: the exact text of the source to change, found once."
                    ),
                },
                "new_string": {
                    "type": "string",
                    "description": "One edit: the text to put in its place.",
                },
                "replace_all": {
                    "type": "boolean",
                    "description": "One edit: change every place old_string is.",
                },
                "title": {
                    "type": "string",
                    "description": "A new title for the Canvas.",
                },
            },
            "required": ["canvas_id"],
        },
    },
    edit,
    makes_file=True,
    namespace="atlas",
    step=("edit", "a Canvas"),
    effects=Effects(acts=True, made_or_sent=True),
)
register(
    "ReadCanvas",
    {
        "description": (
            "Read a Canvas's source as it shows now, and the draft and its errors when a write "
            "or edit didn't compile. Not for finding a Canvas by title (ListCanvases). Returns "
            "its canvas_id, title, version and source, and any draft with its errors."
        ),
        "parameters": {
            "type": "object",
            "properties": {"canvas_id": _ID},
            "required": ["canvas_id"],
        },
    },
    read,
    namespace="atlas",
    step=("read", "a Canvas"),
    status="reading",
)
register(
    "ListCanvases",
    {
        "description": (
            "The user's Canvases, most recently changed first, each with its canvas_id, title "
            "and who can open it; query narrows them by title. Not for a Canvas's source "
            "(ReadCanvas). Returns each Canvas's canvas_id, title, version, when it changed and "
            "its sharing."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Words in the title; leave out for every Canvas.",
                }
            },
        },
    },
    listing,
    namespace="atlas",
    step=("list", "your Canvases"),
    status="reading",
)
