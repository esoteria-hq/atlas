"""Docs: Markdown documents the user and Atlas both edit beside the chat, as Grok Bot's
WriteDocument, ReadDocument and ListDocuments make and read them (.scratch/live-pages/issues/04;
docs/adr/2026-11-02-docs-are-edited-by-the-user-and-atlas-in-versions.md). A write publishes the
Doc's new version as its card in the chat; the user edits it in the side pane. An update names the
version Atlas read, and is refused when the user (or a routine) saved since, so Atlas never writes
over an edit it hasn't read."""

import hashlib
import json
import re
from dataclasses import asdict

from atlas.store import docs, document_summaries, published_files
from atlas.tools.arguments import text
from atlas.tools.document_summaries import SUMMARY
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error

# The longest Doc body taken: a document, not a data dump.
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
    task = context.task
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
        doc_id = docs.new(context.database, title, now)
        after = 0
    content = body.encode()
    file = published_files.publish(
        context.database,
        task_id=task.id,
        session_id=task.session_id,
        name=_file_name(title),
        content=content,
        digest=hashlib.sha256(content).hexdigest(),
        now=now,
        doc=True,
    )
    document_summaries.keep(context.database, file.id, text(args, "summary"))
    try:
        version = docs.save(
            context.database,
            doc_id,
            body=body,
            by="atlas",
            after=after,
            now=now,
            title=title,
            file_id=file.id,
        )
    except docs.Moved:
        return _moved(doc_id)
    docs.carry_to_files(context.database, doc_id)
    context.database.commit()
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


_DOC_ID = {"type": "string", "description": "The Doc, from WriteDoc or ListDocs."}

register(
    "WriteDoc",
    {
        "description": (
            "Create or update a Doc: a Markdown document the user opens beside the chat and edits "
            "with you. Use it when they ask for a document you will both work on (a plan, a brief, "
            "notes to keep), not for a report (a Canvas) or a file to send (WriteDocument). A "
            "new Doc takes title and body; an update takes doc_id, the whole new body and the "
            "version ReadDoc answered, and is refused if the user saved since. Its card shows in "
            "the chat. Returns the Doc id and version."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "doc_id": _DOC_ID,
                "title": {"type": "string", "description": "The Doc's name."},
                "body": {"type": "string", "description": "The whole Doc, as Markdown."},
                "summary": SUMMARY,
                "version": {
                    "type": "integer",
                    "description": "For an update: the version ReadDoc answered.",
                },
            },
            "required": ["body"],
        },
    },
    write,
    makes_file=True,
    namespace="atlas",
    step=("write", "a document"),
    effects=Effects(acts=True, made_or_sent=True),
)
register(
    "ReadDoc",
    {
        "description": (
            "Read a Doc as it is now, with the user's edits: its body, version and who saved it "
            "last (atlas or user). Returns the saved Markdown and metadata. To list titles, use "
            "ListDocs instead."
        ),
        "parameters": {
            "type": "object",
            "properties": {"doc_id": _DOC_ID},
            "required": ["doc_id"],
        },
    },
    read,
    namespace="atlas",
    step=("read", "a document"),
)
register(
    "ListDocs",
    {
        "description": (
            "The user's Docs, most recently changed first, each with its doc_id, title, version "
            "and who saved it last. Returns metadata; to read a body, use ReadDoc instead."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Words to match in the title."}
            },
        },
    },
    listing,
    namespace="atlas",
    step=("list", "documents"),
)
