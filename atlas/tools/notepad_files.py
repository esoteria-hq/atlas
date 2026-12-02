"""The file tools on the session's Notepad (`notepad/`): reading, searching, writing and patching
its pages on the server, never on the cloud computer
(docs/adr/2026-10-14-the-notepad-lives-on-the-server.md)."""

import difflib
import json

from atlas.config import execution_policy
from atlas.source_refs import merged_sources
from atlas.store import notepad, tasks
from atlas.store.notepad import path as page_path
from atlas.tools.folders import NOTEPAD
from atlas.tools.registry import ToolContext, tool_error
from atlas.tools.untrusted import FROM_THE_NOTEPAD
from atlas.tools.wording import counted

# The longest diff a patch answers, as on the cloud computer.
_DIFF_CHARS = 20_000
# Hermes's refusal (`tools/file_tools_write_guards.py`, `_stale_write_refusal`), for a page.
_STALE = (
    "Refusing to overwrite {path}: {why}. The page was NOT changed. Reload it with Read,"
    " merge the change, then call WriteFile again. For small edits, prefer EditFile so others'"
    " changes are kept."
)
_BAD_NAME = (
    "Name a Notepad page with lowercase letters, digits and dashes, such as"
    " notepad/acme-research.md."
)


def read_whole(context: ToolContext, page: notepad.Page) -> None:
    """Record that the task read all of `page` as it is now, so it may write over it."""
    if context.task is not None:
        notepad.record_read(context.database, context.task.id, page.name, page.revision)


def pages(context: ToolContext) -> dict[str, tuple[str, ...]]:
    """Every page of the task's Notepad: its lines, by the path it shows as."""
    owner = _owner(context)
    return {
        page_path(name): page.lines
        for name in notepad.names(context.database, owner)
        if (page := notepad.page(context.database, owner, name))
    }


def write(context: ToolContext, path: str, content: str) -> str:
    """Make a page or replace it whole; a page already there is replaced only once this task read
    all of it as it is now, or wrote it (Hermes's stale-write rule)."""
    name = _name(path)
    if name is None:
        return tool_error(_BAD_NAME)
    shown = page_path(name)
    current = notepad.page(context.database, _owner(context), name)
    read = _last_read(context, name)
    if current is not None and context.task is not None and read != current.revision:
        why = (
            "this task hasn't read it"
            if read is None
            else "it changed since this task last read it"
        )
        return tool_error(_STALE.format(path=shown, why=why))
    written = _written(context, name, content, current, knew=True)
    if isinstance(written, str):
        return tool_error(written)
    size = len(written.text.encode())
    made = "Made" if current is None else "Wrote over"
    return json.dumps(
        {
            "path": shown,
            "created": current is None,
            "bytes": size,
            "message": f"{made} {shown} ({counted(size, 'byte')}).",
        },
        ensure_ascii=False,
    )


def patch(context: ToolContext, path: str, old: str, new: str, *, every: bool) -> str:
    """Replace `old` with `new` in a page as the cloud computer's patch does: exactly as given,
    or else line for line with the spaces at each line's ends ignored; there once, unless
    `every`."""
    if not old.strip():
        return tool_error("old_string is empty: give the text to replace.")
    if old == new:
        return tool_error("old_string and new_string are the same: nothing would change.")
    found = opened(context, path)
    if isinstance(found, str):
        return tool_error(found)
    shown = page_path(found.name)
    replaced = _replaced(found.text, old, new, every=every, path=shown)
    if isinstance(replaced, str):
        return tool_error(replaced)
    after, places = replaced
    knew = _last_read(context, found.name) == found.revision
    written = _written(context, found.name, after, found, knew=knew)
    if isinstance(written, str):
        return tool_error(written)
    diff = "".join(
        difflib.unified_diff(
            found.text.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=shown,
            tofile=shown,
        )
    )
    if len(diff) > _DIFF_CHARS:
        diff = diff[:_DIFF_CHARS] + "\n[… the rest of the diff is left out …]"
    return json.dumps(
        {
            "path": shown,
            "replaced": places,
            "diff": diff,
            "message": f"Replaced {counted(places, 'place')} in {shown}.",
            "untrusted": FROM_THE_NOTEPAD,
        },
        ensure_ascii=False,
    )


def _written(
    context: ToolContext, name: str, text: str, before: notepad.Page | None, *, knew: bool
) -> notepad.Page | str:
    """The page as saved over `before` (None: no page yet), or why it wasn't, in words for the
    model. A task that `knew` all of `before` has read what it wrote, as on the cloud computer;
    one that patched a page it never read whole still hasn't."""
    task = context.task
    try:
        written = notepad.write(
            context.database,
            _owner(context),
            name,
            text,
            now=context.clock().timestamp(),
            most_bytes=execution_policy().notepad_bytes,
            expected=before.revision if before else None,
            source_refs=merged_sources(
                [
                    before.source_refs if before else (),
                    context.evidence_sources,
                ]
            ),
        )
    except notepad.Changed:
        shown = page_path(name)
        return _STALE.format(path=shown, why="it changed since this task last read it")
    except notepad.TooLarge as refused:
        return str(refused)
    if task is not None and knew:
        notepad.record_read(context.database, task.id, name, written.revision)
    return written


def _last_read(context: ToolContext, name: str) -> int | None:
    task = context.task
    return notepad.last_read(context.database, task.id, name) if task else None


def opened(context: ToolContext, path: str) -> notepad.Page | str:
    """The page `path` names in the task's Notepad; else why not, for the model."""
    name = _name(path)
    if name is None:
        return _BAD_NAME
    owner = _owner(context)
    found = notepad.page(context.database, owner, name)
    if found is not None:
        return found
    pages = notepad.names(context.database, owner)
    if not pages:
        return "The Notepad has no pages yet: write one with WriteFile."
    return f"There's no page {page_path(name)}. Pages: {', '.join(map(page_path, pages))}."


def _owner(context: ToolContext) -> str:
    """The session whose Notepad the call reaches: its root task's, so a subagent shares the
    Notepad of the chat that assigned it."""
    if context.task is None:
        return context.session_id
    return tasks.root(context.database, context.task).session_id


def _name(path: str) -> str | None:
    name = path.removeprefix(NOTEPAD).removesuffix(".md")
    return name if notepad.NAME.fullmatch(name) else None


def _replaced(text: str, old: str, new: str, *, every: bool, path: str) -> tuple[str, int] | str:
    """The text with `old` replaced and how many places, or why not; the cloud computer's own rule
    (`cloud_computer.files._replaced`), so EditFile reads the same on every folder."""
    found = text.count(old)
    if found == 1 or (found > 1 and every):
        return text.replace(old, new), found
    if found > 1:
        return _ambiguous(path, text, old, found)
    wanted = [line.strip() for line in old.strip("\n").split("\n")]
    starts = _trimmed_matches(text, wanted)
    if len(starts) > 1 and not every:
        return (
            f"old_string is in {path} {len(starts)} times: give more of the text around it, or"
            " set replace_all."
        )
    if not starts:
        return f"old_string isn't in {path}: read it with Read and copy the text exactly."
    lines = text.split("\n")
    instead = new.strip("\n").split("\n") if new.strip("\n") else []
    for start in reversed(starts):
        lines[start : start + len(wanted)] = instead
    return "\n".join(lines), len(starts)


def _trimmed_matches(text: str, wanted: list[str]) -> list[int]:
    """Where `wanted`'s lines are, line for line with the spaces at each line's ends ignored,
    none overlapping the one before."""
    lines = [line.strip() for line in text.split("\n")]
    starts: list[int] = []
    for start in range(len(lines) - len(wanted) + 1):
        overlaps = bool(starts) and start < starts[-1] + len(wanted)
        if not overlaps and lines[start : start + len(wanted)] == wanted:
            starts.append(start)
    return starts


def _ambiguous(path: str, text: str, old: str, found: int) -> str:
    at, lines = 0, list[str]()
    for _ in range(min(found, 5)):
        at = text.index(old, at)
        lines.append(str(text.count("\n", 0, at) + 1))
        at += len(old)
    return (
        f"old_string is in {path} {found} times (lines {', '.join(lines)}): give more of the text"
        " around it, or set replace_all."
    )
