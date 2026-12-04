"""`ReadRolodexUpload`: a file the user handed in for the Rolodex (a CRM's CSV export or
LinkedIn's connections file), read a part at a time by a Rolodex reading
(.scratch/rolodex-wiki/spec.md, Reading)."""

import json

from atlas.store import rolodex_uploads
from atlas.tools.arguments import count, text, whole_number
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error
from atlas.tools.untrusted import FROM_OTHERS

_MOST_LINES = 500


def read_upload(args: JsonObject, context: ToolContext) -> str:
    upload_id = text(args, "upload")
    if upload_id is None:
        return tool_error("upload is required: the id the reading's message names (u_…).")
    start = max(1, whole_number(args, "from_line", 1))
    found = rolodex_uploads.lines(upload_id, start, count(args, "lines", 200, at_most=_MOST_LINES))
    if found is None:
        return tool_error(f"No file handed in is {upload_id}.")
    upload, lines = found
    end = start + len(lines) - 1
    more = end < upload.lines
    message = f"Lines {start}-{end} of {upload.lines} of {upload.name}" + (
        f": ask again from line {end + 1}." if more else ": that is the end."
    )
    if not lines:
        message = f"{upload.name} has {upload.lines} lines: line {start} is past its end."
    return json.dumps(
        {
            "upload": upload.id,
            "kind": upload.kind,
            "lines": lines,
            "more": more,
            "message": message,
        },
        ensure_ascii=False,
    )


register(
    "ReadRolodexUpload",
    {
        "description": (
            "Read a file the user handed in for the Rolodex, a part at a time, as its lines (the"
            " header is line 1; LinkedIn's file starts with its own notes): a CRM's CSV export, or"
            " LinkedIn's connections file. Not for a page or a source note: use ReadRolodexFile."
            " Returns the lines, with whether more follow. " + FROM_OTHERS
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "upload": {
                    "type": "string",
                    "description": "The file's id (u_…), as the reading's message names it.",
                },
                "from_line": {
                    "type": "integer",
                    "description": "The first line to read, from 1 (1 by default).",
                },
                "lines": {
                    "type": "integer",
                    "description": "How many lines (200 by default, 500 at most).",
                },
            },
            "required": ["upload"],
        },
    },
    read_upload,
    namespace="atlas",
    step=("read", "a file you handed in for your Rolodex"),
    status="people",
    from_others=True,
)
