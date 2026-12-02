"""`SearchPublishedFiles`: the files Atlas published for the user in any chat or routine run, found
by name. A published file lasts for good and is reached by its published id, which every file tool
and `CopyToCloudComputer` take; any file in the cloud computer's home folder, `~`, is opened by
its path without it."""

import json
from datetime import UTC, datetime

from atlas.config import rep_timezone
from atlas.store import published_files
from atlas.tools.registry import JsonObject, ToolContext, register

_DEFAULT_LIMIT, _MAX_LIMIT = 20, 50


async def made_files(args: JsonObject, context: ToolContext) -> str:
    query = str(args.get("query") or "").strip().lower()
    limit = min(max(int(args.get("limit") or _DEFAULT_LIMIT), 1), _MAX_LIMIT)
    made = sorted(
        [
            *published_files.made_in_chats(context.database),
            *published_files.made_by_routines(context.database),
        ],
        key=lambda each: (each.file.created_at, each.publication_order),
        reverse=True,
    )
    zone = rep_timezone() or UTC
    found = [
        {
            "published_id": each.file.id,
            "expected_digest": each.file.digest,
            "source_task_id": each.file.task_id,
            "source_path": each.file.source_path,
            "name": each.file.name,
            "kind": each.file.kind,
            "size": each.file.size,
            "made_in": each.made_in,
            "made_at": datetime.fromtimestamp(each.file.created_at, zone).isoformat(
                timespec="minutes"
            ),
        }
        for each in made
        if not query or query in each.file.name.lower()
    ][:limit]
    message = (
        f"{len(found)} file{'' if len(found) == 1 else 's'} Atlas made"
        + (f" matching {query!r}" if query else "")
        + ". Give a file tool its published_id, or CopyToCloudComputer to put it on the "
        "cloud computer for Shell."
    )
    return json.dumps({"files": found, "message": message}, ensure_ascii=False)


register(
    "SearchPublishedFiles",
    {
        "description": (
            "Find the files Atlas published for the user in any chat or routine run, by words "
            "in their name. Returns them newest first: each file's name, kind, size, the chat or "
            "routine it was made in, when, and its published_id. Use it when the user means a "
            "published file, or asks what files they have. Not for a file in the cloud "
            "computer's home folder, ~: it opens by its path directly, whichever chat, routine or "
            "Subagent made it (SearchFiles finds one)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Words in the file's name; leave it out to list the newest.",
                },
                "limit": {"type": "integer", "description": f"At most {_MAX_LIMIT}."},
            },
        },
    },
    made_files,
    namespace="atlas",
    step=("search", "the files Atlas made"),
    status="reading",
)
