"""How a tool saves a result too long to send whole, as a file in `saved/` that `Read` and
`SearchFiles` open (`atlas.tools.file_tools`): `kept` for a text too long to send (the model gets
its start and end, and the whole of it is saved), `answered` for an API's JSON answer (laid out a
field a line when it is cut), `saved_whole` for a result whose parts were each cut to fit (email,
Slack), `saved_file` for a result the model asked to have as a file. Saved results live on the
server, in `atlas.store.saved_results`."""

import json
import logging
from dataclasses import dataclass

from atlas.store import saved_results
from atlas.text_security import redact
from atlas.tools.registry import JsonObject, ToolContext

logger = logging.getLogger(__name__)

# Where the session's saved results show in Atlas's files.
SAVED = "saved/"
# A session begun before saved results could be read is told it can't, never pointed elsewhere.
_CANT_READ = (
    "This chat began before Atlas kept long results whole, so it can't open the rest: ask for"
    " less, or ask again in a new chat."
)
# Of a long text's window, the share its start gets; its end gets the rest.
_START_SHARE = 0.75


@dataclass(frozen=True)
class Kept:
    """What a tool sends of a text: the text itself, or its start and end; `saved` is what the
    result says of the saved whole (`saved_as` and a `note`), empty when nothing was cut."""

    text: str
    saved: JsonObject


def saved_path(name: str) -> str:
    """The path a saved result shows as: `saved/<name>.txt`."""
    return f"{SAVED}{name}.txt"


def saved_name(path: str) -> str | None:
    """The saved result a path names (`saved/<name>.txt` or `saved/<name>`); None for another."""
    if not path.startswith(SAVED):
        return None
    return path.removeprefix(SAVED).removesuffix(".txt")


def kept(context: ToolContext, title: str, text: str, chars: int) -> Kept:
    """`text` whole when it fits in `chars`; otherwise its start and end, the whole of it saved
    in the session under `title` (the same title and text name the same saved result). In a
    session that can't open saved results, or when the disk refuses, only its start."""
    text = redact(text)
    if len(text) <= chars:
        return Kept(text, {})
    if not _can_read_saved(context):
        return _start_only(text, chars, _CANT_READ)
    try:
        saved = saved_results.save(
            context.session_id,
            title,
            text,
            now=context.clock().timestamp(),
        )
    except OSError:
        logger.exception("couldn't save %s", title)
        return _start_only(text, chars, "The rest couldn't be saved; ask for less to see more.")
    path = saved_path(saved.name)
    start, end = _ends(saved.lines, chars)
    total = len(saved.lines)
    if end <= start + 1:
        return Kept("\n".join(saved.lines), {"saved_as": path})
    shown = (
        "\n".join(saved.lines[:start])
        + f"\n\n[… lines {start + 1:,}–{end - 1:,} are left out here …]\n\n"
        + "\n".join(saved.lines[end - 1 :])
    )
    note = (
        f"This is the start and end of a long text: lines 1–{start:,} and {end:,}–{total:,} of"
        f" {total:,} ({saved.chars:,} characters). The whole of it is saved as {path} for the"
        f" rest of this session: Read with path {path} and offset {start + 1} reads on from"
        f" where the start stops{_searched(context)}."
    )
    return Kept(shown, {"saved_as": path, "note": note})


def answered(context: ToolContext, title: str, answer: JsonObject, chars: int) -> JsonObject:
    """An API's answer as a result's fields: whole as `response` when it fits in `chars`;
    otherwise laid out a field a line, so a part of it reads and searches as JSON, as its start
    and end (`response_cut`), saved whole under `title`."""
    if len(json.dumps(answer, ensure_ascii=False)) <= chars:
        return {"response": answer}
    shown = kept(context, title, json.dumps(answer, ensure_ascii=False, indent=1), chars)
    return {"response_cut": shown.text, **shown.saved}


def saved_whole(context: ToolContext, title: str, text: str) -> JsonObject:
    """Save `text`, the whole of a result whose parts were cut to fit, under `title`; what the
    result says of it (`saved_as` and a `note`). Nothing is saved in a session that can't open
    saved results, and nothing said when the disk refuses."""
    if not _can_read_saved(context):
        return {"note": f"Some of this was cut to fit. {_CANT_READ}"}
    try:
        saved = saved_results.save(
            context.session_id,
            title,
            text,
            now=context.clock().timestamp(),
        )
    except OSError:
        logger.exception("couldn't save %s", title)
        return {}
    path = saved_path(saved.name)
    note = (
        f"Some of this was cut to fit. The whole of it is saved as {path}"
        f" ({len(saved.lines):,} lines) for the rest of this session: Read reads any part"
        f"{_searched(context)}."
    )
    return {"saved_as": path, "note": note}


def saved_file(context: ToolContext, title: str, text: str) -> JsonObject:
    """Save `text`, a result asked for as a file (CallDynamicTool's `write_to_file`), whole under
    `title`: its path, size and line count, for read_file and SearchFiles. In a session that
    can't open saved results, or when the disk refuses, the result itself and why it wasn't
    saved."""
    if not _can_read_saved(context):
        return {"result": text, "note": f"Not written to a file. {_CANT_READ}"}
    try:
        saved = saved_results.save(context.session_id, title, text, now=context.clock().timestamp())
    except OSError:
        logger.exception("couldn't save %s", title)
        return {"result": text, "note": "Not written to a file: the disk refused it."}
    return {"path": saved_path(saved.name), "size": saved.chars, "lines": len(saved.lines)}


def _start_only(text: str, chars: int, why: str) -> Kept:
    start = text[:chars]
    line_break = start.rfind("\n")
    start = start[:line_break] if line_break > chars // 2 else start
    note = (
        f"This is the start of a long text: {len(start):,} of its {len(text):,} characters. {why}"
    )
    return Kept(start, {"note": note})


def _can_read_saved(context: ToolContext) -> bool:
    """Whether the session has the tools that open saved results: one begun before they existed
    keeps the tools it began with."""
    return "Read" in context.offered


def _searched(context: ToolContext) -> str:
    """What a note adds of finding words in a saved result: only for a run that has SearchFiles
    (a Rolodex reading has Read alone)."""
    return ", and SearchFiles finds words in it" if "SearchFiles" in context.offered else ""


def _ends(lines: tuple[str, ...], chars: int) -> tuple[int, int]:
    """How many lines the start shows, and the line the end starts at (from 1)."""
    start, used = 0, 0
    for line in lines:
        if used + len(line) + 1 > chars * _START_SHARE:
            break
        start, used = start + 1, used + len(line) + 1
    end = len(lines) + 1
    while end - 1 > start and used + len(lines[end - 2]) + 1 <= chars:
        end, used = end - 1, used + len(lines[end - 2]) + 1
    return start, end
