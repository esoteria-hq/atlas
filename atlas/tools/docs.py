"""Docs: Markdown documents the user and Atlas both edit beside the chat
(docs/adr/2026-11-02-docs-are-edited-by-the-user-and-atlas-in-versions.md)."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass

from pydantic import BaseModel, Field

from atlas import paths
from atlas.store import docs, document_summaries, published_files, tasks
from atlas.store.db import transaction
from atlas.tools.arguments import text
from atlas.tools.document_summaries import SUMMARY
from atlas.tools.registry import (
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)

MOST_CHARACTERS = 200_000
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def _file_name(title: str) -> str:
    return (_UNSAFE.sub(" ", title).strip(" .") or "Doc")[:120] + published_files.DOC


async def write(args: JsonObject, context: ToolContext) -> str:
    body = args.get("body")
    if not isinstance(body, str) or not body.strip():
        return tool_error("Give the Doc's whole Markdown in body.")
    if len(body) > MOST_CHARACTERS:
        return tool_error("A Doc is at most 200,000 characters.")
    task = context.run_state.task
    if task is None:
        return tool_error("A Doc is written in a task.")
    now = context.clock().timestamp()
    doc_id = text(args, "doc_id")
    if doc_id:
        found = docs.newest(context.database, doc_id)
        if found is None:
            return tool_error("No Doc has this doc_id. List them with doc_list.")
        after = args.get("version")
        if not isinstance(after, int) or isinstance(after, bool):
            return tool_error(
                "Give the version ReadDoc answered, so an edit the user made since isn't lost."
            )
        if after != found.version:
            return _moved(doc_id)
        title = text(args, "title") or found.title
    else:
        title = text(args, "title") or "Doc"
        after = 0
    owner = tasks.root(context.database, task)
    draft = _DocWrite(
        doc_id=doc_id,
        title=title,
        body=body,
        summary=text(args, "summary"),
        after=after,
        now=now,
    )
    try:
        doc_id, version, file = _write_version(context, owner, draft)
    except docs.Moved:
        assert doc_id is not None
        return _moved(doc_id)
    return json.dumps(
        {
            "doc_id": doc_id,
            "version": version,
            "file": asdict(file),
            "message": f"Wrote {title}; it shows in the chat, where the user can edit it.",
            "card": "Its card shows in the chat by itself; put no MEDIA: line for a Doc.",
        },
        ensure_ascii=False,
    )


@dataclass(frozen=True)
class _DocWrite:
    doc_id: str | None
    title: str
    body: str
    summary: str | None
    after: int
    now: float


def _write_version(
    context: ToolContext,
    owner: tasks.Task,
    draft: _DocWrite,
) -> tuple[str, int, published_files.PublishedFile]:
    content = draft.body.encode()
    published_file: published_files.PublishedFile | None = None
    doc_id = draft.doc_id
    try:
        with transaction(context.database):
            if doc_id is None:
                doc_id = docs.new(context.database, draft.title, draft.now)
            else:
                current = docs.newest(context.database, doc_id)
                if current is None or current.version != draft.after:
                    raise docs.Moved
            published_file = published_files.publish(
                context.database,
                task_id=owner.id,
                session_id=owner.session_id,
                name=_file_name(draft.title),
                content=content,
                digest=hashlib.sha256(content).hexdigest(),
                now=draft.now,
                doc=True,
            )
            document_summaries.keep(context.database, published_file.id, draft.summary)
            version = docs.save(
                context.database,
                doc_id,
                body=draft.body,
                by="atlas",
                after=draft.after,
                now=draft.now,
                title=draft.title,
                file_id=published_file.id,
            )
            docs.carry_to_files(context.database, doc_id)
    except BaseException:
        if (
            published_file is not None
            and published_files.find(context.database, published_file.id) is None
        ):
            (paths.published_dir() / published_file.id).unlink(missing_ok=True)
        raise
    return doc_id, version, published_file


def _moved(doc_id: str) -> str:
    return tool_error(
        "Nothing was written: this Doc changed since the version you read (the user may have "
        "edited it). Read it again with ReadDoc and make your change to what it is now.",
        doc_id=doc_id,
    )


async def read(args: JsonObject, context: ToolContext) -> str:
    found = docs.newest(context.database, text(args, "doc_id") or "")
    if found is None:
        return tool_error("No Doc has this doc_id. List them with doc_list.")
    return json.dumps(
        {
            "doc_id": found.doc_id,
            "title": found.title,
            "version": found.version,
            "by": found.by,
            "body": found.body,
        },
        ensure_ascii=False,
    )


async def listing(args: JsonObject, context: ToolContext) -> str:
    query = (text(args, "query") or "").lower()
    return json.dumps(
        {
            "docs": [
                {
                    "doc_id": each.doc_id,
                    "title": each.title,
                    "version": each.version,
                    "by": each.by,
                    "updated_at": each.created_at,
                }
                for each in docs.listed(context.database)
                if query in each.title.lower()
            ]
        },
        ensure_ascii=False,
    )


_DOC_ID_DESC = "The Doc, from WriteDoc or ListDocs."


class WriteDocParams(BaseModel):
    doc_id: str | None = Field(default=None, description=_DOC_ID_DESC)
    title: str | None = Field(default=None, description="The Doc's name.")
    body: str = Field(description="The whole Doc, as Markdown.")
    summary: str | None = Field(default=None, description=str(SUMMARY["description"]))
    version: int | None = Field(
        default=None, description="For an update: the version ReadDoc answered."
    )


class ReadDocParams(BaseModel):
    doc_id: str = Field(description=_DOC_ID_DESC)


class ListDocsParams(BaseModel):
    query: str | None = Field(default=None, description="Words to match in the title.")


register(
    "WriteDoc",
    schema_from_model(
        "Create or update a Doc: a Markdown document the user opens beside the chat and edits "
        "with you. Use it when they ask for a document you will both work on (a plan, a brief, "
        "notes to keep), not for a report (a Canvas) or a file to send (WriteDocument). A "
        "new Doc takes title and body; an update takes doc_id, the whole new body and the "
        "version ReadDoc answered, and is refused if the user saved since. Its card shows in "
        "the chat. Returns the Doc id and version.",
        WriteDocParams,
    ),
    write,
    makes_file=True,
    namespace="atlas",
    step=("write", "a document"),
    effects=Effects(acts=True, made_or_sent=True),
)
register(
    "ReadDoc",
    schema_from_model(
        "Read a Doc as it is now, with the user's edits: its body, version and who saved it "
        "last (atlas or user). Returns the saved Markdown and metadata. To list titles, use "
        "ListDocs instead.",
        ReadDocParams,
    ),
    read,
    namespace="atlas",
    step=("read", "a document"),
)
register(
    "ListDocs",
    schema_from_model(
        "The user's Docs, most recently changed first, each with its doc_id, title, version "
        "and who saved it last. Returns metadata; to read a body, use ReadDoc instead.",
        ListDocsParams,
    ),
    listing,
    namespace="atlas",
    step=("list", "documents"),
)
