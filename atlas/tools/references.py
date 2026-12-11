"""`ReadReferences` and `UpdateReference`: durable user-managed links, uploaded files, and
pasted notes under What Atlas knows (`atlas.store.references`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, Field

from atlas import paths
from atlas.store import references
from atlas.store.references import MAX_REFERENCE_FILE_BYTES, NewReference, ReferenceItem
from atlas.tools.registry import (
    ONLY_READS,
    Effects,
    InARun,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)

_MAX_ECHOED = 30
_WRITE_REFUSED = (
    "References change only when the user asks directly in conversation, never in an unattended "
    "routine or subagent."
)


class ReadReferencesParams(BaseModel):
    id: str | None = Field(
        default=None,
        description="Optional saved reference id to inspect in full instead of listing.",
    )
    query: str | None = Field(
        default=None,
        description="Optional search words matching title, note, topics, URL, or file name.",
    )


class UpdateReferenceParams(BaseModel):
    action: Literal["add", "remove"] = Field(
        description="Required. add saves a new reference; remove deletes one by id.",
    )
    id: str | None = Field(
        default=None,
        description="Required for remove. The id of the saved reference to delete.",
    )
    kind: Literal["link", "text", "file"] | None = Field(
        default=None,
        description="Required for add. Whether the reference is a link, text, or file.",
    )
    title: str | None = Field(
        default=None,
        description="Required for add. Short descriptive title for the reference.",
    )
    url: str | None = Field(
        default=None,
        description="Required when adding a link. Full http:// or https:// URL.",
    )
    text: str | None = Field(
        default=None,
        description="Required when adding text. Verbatim text content to save.",
    )
    file_path: str | None = Field(
        default=None,
        description=(
            "Required when adding a file. Path of a saved or profile file to copy verbatim."
        ),
    )
    note: str | None = Field(
        default=None,
        description="Optional short note explaining when or how to use the reference.",
    )
    topics: list[str] | None = Field(
        default=None,
        description="Optional list of short topic tags for finding this reference later.",
    )


READ_SCHEMA: JsonObject = schema_from_model(
    "List saved user references (links, uploaded files, and pasted text) or read one reference "
    "in full by id. Not for short personal facts (use RecallMemory) or procedural workflows "
    "(use Skill). Returns matching saved references or the full contents of one reference.",
    ReadReferencesParams,
)

UPDATE_SCHEMA: JsonObject = schema_from_model(
    "Add or remove a durable user-managed reference (link, pasted text, or copied profile file) "
    "under What Atlas knows. Only use when the user asks directly in conversation. Not for short "
    "personal facts (use UpdateMemory) or reusable procedures (use UpdateSkill). Returns the "
    "saved or removed reference together with the remaining reference list.",
    UpdateReferenceParams,
)


def read_references(args: JsonObject, context: ToolContext) -> str:
    """List saved references matching `query`, or inspect one reference by `id`."""
    ref_id = _str(args.get("id")).strip()
    if ref_id:
        item = references.find_reference(context.database, ref_id)
        if item is None:
            return tool_error(f"No saved reference with id '{ref_id}'.", success=False)
        try:
            loaded = references.read_reference_content(item)
        except (OSError, ValueError) as error:
            return tool_error(str(error), success=False)
        return _json(
            {
                "success": True,
                "reference": _summary(item),
                "content": loaded.content,
                "is_binary": loaded.is_binary,
                "path": str(loaded.path) if loaded.path is not None else None,
                "summary": loaded.summary,
            }
        )
    query = _str(args.get("query")).strip() or None
    items = references.list_references(context.database, query=query)
    return _json({"success": True, "references": [_summary(item) for item in items]})


def update_reference(args: JsonObject, context: ToolContext) -> str:
    """Add or remove a user reference when the user asks directly in conversation."""
    if context.memory_writes != "full":
        return tool_error(_WRITE_REFUSED, category="not_permitted", success=False)
    action = args.get("action")
    if action == "add":
        return _add(args, context)
    if action == "remove":
        return _remove(args, context)
    return tool_error("'action' must be 'add' or 'remove'.", success=False)


def _add(args: JsonObject, context: ToolContext) -> str:
    kind = args.get("kind")
    if kind not in ("link", "text", "file"):
        return tool_error("'kind' must be 'link', 'text', or 'file'.", success=False)
    title = _str(args.get("title"))
    note = _str(args.get("note"))
    raw_topics = args.get("topics")
    topics = (
        [entry for entry in cast(list[object], raw_topics) if isinstance(entry, str)]
        if isinstance(raw_topics, list)
        else []
    )
    file_name: str | None = None
    file_bytes: bytes | None = None
    if kind == "file":
        loaded_file = _read_profile_file(_str(args.get("file_path")).strip())
        if isinstance(loaded_file, str):
            return tool_error(loaded_file, success=False)
        file_name, file_bytes = loaded_file
    try:
        item = references.add_reference(
            context.database,
            NewReference(
                kind=kind,
                title=title,
                url=_str(args.get("url")) if kind == "link" else None,
                content=_str(args.get("text")) if kind == "text" else None,
                file_name=file_name,
                file_bytes=file_bytes,
                note=note,
                topics=topics,
            ),
            now=context.clock().timestamp(),
        )
    except ValueError as error:
        return tool_error(str(error), success=False)
    return _json(
        {
            "success": True,
            "action": "add",
            "reference": _summary(item),
            "references": _remaining(context),
        }
    )


def _remove(args: JsonObject, context: ToolContext) -> str:
    ref_id = _str(args.get("id")).strip()
    if not ref_id:
        return tool_error("'id' is required for 'remove'.", success=False)
    removed = references.remove_reference(context.database, ref_id)
    if not removed:
        return tool_error(f"No saved reference with id '{ref_id}'.", success=False)
    return _json(
        {
            "success": True,
            "action": "remove",
            "removed_id": ref_id,
            "references": _remaining(context),
        }
    )


def _read_profile_file(raw_path: str) -> tuple[str, bytes] | str:
    if not raw_path:
        return "'file_path' is required when adding a saved file."
    home = paths.atlas_home().resolve()
    given = Path(raw_path)
    candidate = (given if given.is_absolute() else home / given).resolve()
    if not candidate.is_relative_to(home):
        return "Only files inside Atlas's profile folder can be saved as file references."
    if not candidate.is_file():
        return f"No file found at '{raw_path}'."
    size = candidate.stat().st_size
    if size == 0:
        return "That file is empty."
    if size > MAX_REFERENCE_FILE_BYTES:
        return "File exceeds the 5 MB reference limit."
    return candidate.name, candidate.read_bytes()


def _remaining(context: ToolContext) -> list[JsonObject]:
    items = references.list_references(context.database)[:_MAX_ECHOED]
    return [
        {
            "id": item.id,
            "kind": item.kind,
            "title": item.title,
            "topics": list(item.topics),
        }
        for item in items
    ]


def _summary(item: ReferenceItem) -> JsonObject:
    return {
        "id": item.id,
        "kind": item.kind,
        "title": item.title,
        "url": item.url,
        "note": item.note,
        "topics": list(item.topics),
        "file_name": item.file_name,
        "bytes": item.bytes,
        "preview": references.preview_of(item),
    }


def _str(value: object) -> str:
    return value if isinstance(value, str) else ""


def _json(payload: JsonObject) -> str:
    return json.dumps(payload, ensure_ascii=False)


register(
    "ReadReferences",
    READ_SCHEMA,
    read_references,
    namespace="atlas",
    step=("read", "saved references"),
    effects=ONLY_READS,
    status="remembering",
)
register(
    "UpdateReference",
    UPDATE_SCHEMA,
    update_reference,
    namespace="atlas",
    step=("update", "saved references"),
    effects=Effects(acts=True),
    in_a_run=InARun(progress=True),
    status="remembering",
)
