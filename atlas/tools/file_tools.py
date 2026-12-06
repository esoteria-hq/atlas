"""Atlas's file tools, Hermes's four: `Read`, `SearchFiles`, `WriteFile` and `EditFile`, over
one set of folders. `saved/` is this session's saved results, on the server and read only
(`atlas.tools.saved`); `notepad/` is the session's Notepad, on the server and written without a
cloud computer (`atlas.tools.notepad_files`); `work/` and `downloads/` are the cloud computer's own
folders, where files are also written and edited (`atlas.integrations.cloud_computer_files`). A
chat also reaches the cloud computer's home folder by `~/…`, and its task folder by any other
relative path (docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md). Any other path,
`..` included, is refused before anything is asked
(docs/adr/2026-10-10-atlas-files-are-saved-results-and-the-cloud-computers-folders.md,
docs/adr/2026-10-14-the-notepad-lives-on-the-server.md).
"""

import asyncio
import fnmatch
import json
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import Any, Literal

from atlas.home_paths import OLD_TASK_FOLDER, task_digest
from atlas.integrations import cloud_computer_files as computer_files
from atlas.integrations.cloud_computer import (
    Asker,
    CloudComputer,
    CloudComputerError,
    cloud_computer_configured,
)
from atlas.integrations.cloud_computer_files import (
    FileDeleted,
    FileLines,
    FilePatched,
    FileSearch,
    FileWritten,
)
from atlas.store import saved_results, task_sources, tasks
from atlas.store.notepad import path as page_path
from atlas.store.published_files import normal_path
from atlas.store.saved_results import BadPattern, Hit, NotSaved
from atlas.tools import folders, notepad_files, step_words
from atlas.tools.arguments import count, exact_text, flag, text, whole_number
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.file_words import MOST_SCANNED, PAGES, is_picture, picture_words
from atlas.tools.folders import NOTEPAD
from atlas.tools.line_pages import (
    READ_CHARS,
    READ_LINES,
    first_line,
    numbered,
    offset_of,
)
from atlas.tools.mac_files import ON_THE_MAC, read_on_mac, worded
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    LookFailed,
    Step,
    ToolContext,
    register,
    tool_error,
)
from atlas.tools.saved import SAVED, saved_name, saved_path
from atlas.tools.untrusted import FROM_OTHERS, FROM_THE_NOTEPAD
from atlas.tools.wording import counted

_SOURCE_ID = re.compile(r"[a-f0-9]{64}")
# How much one search gives back at most.
SEARCH_CHARS = 40_000
_MATCHES, _MOST_MATCHES = 50, 200
_MOST_CONTEXT = 10
_FOLDERS = (
    "Atlas's files are in saved/ (this session's saved results) and notepad/ (this chat's"
    " Notepad), and on its cloud computer in the home folder: ~/…, or a path in this task's"
    " folder."
)
_NO_COMPUTER = "Atlas has no cloud computer here, so its only files are in saved/ and notepad/."
_ONLY_THE_NOTEPAD = (
    "Atlas has no cloud computer here, so the only folder it can write in is notepad/."
)
_READ_ONLY = (
    "saved/ is read only: it keeps long results as they came. To change one, write a copy on the"
    " cloud computer."
)
_CAPPED = " The search stopped counting at 1,000: narrow it to see all."
# A money check reads the rest of what it was given, never the Mac's, the cloud computer's or the
# Notepad's files (docs/adr/2026-10-17-financial-research-uses-a-dedicated-prompt-surface.md).
_SAVED_ONLY = "A money check opens only its saved results: give a path in saved/."

type Mode = Literal["content", "files_only", "count"]


@dataclass(frozen=True)
class _Where:
    """Which of Atlas's folders a path is in, and the path as the model names it."""

    folder: Literal["saved", "notepad", "computer"]
    path: str


@dataclass(frozen=True)
class _Search:
    """A search as the model asked for it."""

    pattern: str
    path: str
    by_name: bool
    glob: str | None
    mode: Mode
    context: int
    skip: int
    wanted: int


async def read(args: JsonObject, context: ToolContext) -> str:
    if text(args, "machineId") and not _money_check(context):
        return await read_on_mac(args, context)
    where = _within_reach(_where(text(args, "path"), context.task), context)
    if isinstance(where, str):
        return tool_error(where)
    offset = offset_of(args)
    wanted = count(args, "limit", READ_LINES, at_most=READ_LINES)
    if where.folder == "notepad":
        page = notepad_files.opened(context, where.path)
        if isinstance(page, str):
            return tool_error(page)
        lines = page.lines
        first = first_line(offset, len(lines))
        read = numbered(
            page_path(page.name), first, lines[first - 1 : first - 1 + wanted], len(lines)
        )
        if first == 1 and "next_offset" not in read and "error" not in read:
            notepad_files.read_whole(context, page)
        return _answer(read, label=FROM_THE_NOTEPAD)
    if where.folder == "computer":
        if is_picture(where.path):
            return await _looked_at(where.path, context)
        return await _computer_lines(where.path, offset, wanted, context)
    name = saved_name(where.path)
    if not name:
        return tool_error(f"Give a saved result's path, such as {saved_path('acme-pricing')}.")
    lines = _retained(context, name)
    if lines is None:
        try:
            lines = saved_results.lines(_holder(context, name), name)
        except NotSaved as missing:
            return tool_error(str(missing))
    first = first_line(offset, len(lines))
    return _answer(numbered(where.path, first, lines[first - 1 : first - 1 + wanted], len(lines)))


async def _computer_lines(path: str, offset: int, wanted: int, context: ToolContext) -> str:
    """Lines of a file on the cloud computer; an offset back from the end asks its length
    first."""
    if offset < 0:

        def length(computer: CloudComputer, asker: Asker) -> Awaitable[FileLines]:
            return computer_files.file_lines(computer, path, 1, 1, asker)

        probed = await _on_computer(context, length)
        if isinstance(probed, str):
            return tool_error(probed)
        offset = first_line(offset, probed.total_lines)

    def asked(computer: CloudComputer, asker: Asker) -> Awaitable[FileLines]:
        return computer_files.file_lines(computer, path, offset, wanted, asker)

    read = await _on_computer(context, asked)
    if isinstance(read, str):
        return tool_error(read)
    return _answer(numbered(read.path, read.first, read.lines, read.total_lines))


async def _looked_at(path: str, context: ToolContext) -> str:
    """What a look at a picture on the cloud computer sees."""

    def asked(computer: CloudComputer, asker: Asker) -> Awaitable[bytes]:
        return computer.read_file(path, asker=asker)

    content = await _on_computer(context, asked)
    if isinstance(content, str):
        return tool_error(content)
    try:
        seen = await picture_words(content, context)
    except LookFailed as failed:
        return tool_error(str(failed))
    return _answer({"path": path, "picture": seen, "message": f"Looked at {path}."})


def _holder(context: ToolContext, name: str) -> str:
    """The session whose saved results hold `name`: this one, else another session of its task's
    tree, so a parent reads what its Subagent's report points to and the other way round."""
    if context.task is None or name in saved_results.names(context.session_id):
        return context.session_id
    for session_id in tasks.family_sessions(context.database, context.task):
        if name in saved_results.names(session_id):
            return session_id
    return context.session_id


def _retained(context: ToolContext, name: str) -> tuple[str, ...] | None:
    """A retained source from before saved results, by its id, when the task may read it."""
    if context.task is None or not _SOURCE_ID.fullmatch(name):
        return None
    return task_sources.source_lines(context.database, context.task, name)


async def search_files(args: JsonObject, context: ToolContext) -> str:
    pattern = text(args, "pattern")
    if pattern is None:
        return tool_error("pattern is required: a regular expression, or a file name for files.")
    where = _within_reach(_where(text(args, "path") or SAVED, context.task), context)
    if isinstance(where, str):
        return tool_error(where)
    search = _Search(
        pattern=pattern,
        path=where.path,
        by_name=args.get("target") == "files",
        glob=text(args, "file_glob"),
        mode=_mode(args),
        context=min(whole_number(args, "context", 0), _MOST_CONTEXT),
        skip=whole_number(args, "offset", 0),
        wanted=count(args, "limit", _MATCHES, at_most=_MOST_MATCHES),
    )
    if where.folder == "computer":
        return await _search_computer(context, search)
    if where.folder == "notepad":
        return await _search_notepad(context, search)
    return await _search_saved(context, search)


async def write_file(args: JsonObject, context: ToolContext) -> str:
    where = _writable(text(args, "path"), context.task)
    if isinstance(where, str):
        return tool_error(where)
    content = exact_text(args, "content")
    if content is None:
        return tool_error("content is required: the whole file, as text.")
    if where.folder == "notepad":
        return notepad_files.write(context, where.path, content)

    def asked(computer: CloudComputer, asker: Asker) -> Awaitable[FileWritten]:
        return computer_files.write_file(computer, where.path, content, asker)

    written = await _on_computer(context, asked)
    if isinstance(written, str):
        return tool_error(written)
    made = "Made" if written.created else "Wrote over"
    message = f"{made} {written.path} ({counted(written.bytes, 'byte')})."
    return _answer({**asdict(written), "message": message}, label=None)


async def patch(args: JsonObject, context: ToolContext) -> str:
    where = _writable(text(args, "path"), context.task)
    if isinstance(where, str):
        return tool_error(where)
    old, new = exact_text(args, "old_string"), exact_text(args, "new_string")
    if old is None or new is None:
        return tool_error("old_string and new_string are required: the text to replace, and what.")
    every = flag(args, "replace_all")
    if where.folder == "notepad":
        return notepad_files.patch(context, where.path, old, new, every=every)

    def asked(computer: CloudComputer, asker: Asker) -> Awaitable[FilePatched]:
        return computer_files.patch_file(computer, where.path, old, new, asker, every=every)

    patched = await _on_computer(context, asked)
    if isinstance(patched, str):
        return tool_error(patched)
    message = f"Replaced {counted(patched.replaced, 'place')} in {patched.path}."
    return _answer({**asdict(patched), "message": message})


async def delete_file(args: JsonObject, context: ToolContext) -> str:
    where = _writable(text(args, "path"), context.task)
    if isinstance(where, str):
        return tool_error(where)
    if where.folder == "notepad":
        return tool_error("DeleteFile deletes files on the cloud computer, not Notepad pages.")

    def asked(computer: CloudComputer, asker: Asker) -> Awaitable[FileDeleted]:
        return computer_files.delete_file(computer, where.path, asker)

    deleted = await _on_computer(context, asked)
    if isinstance(deleted, str):
        return tool_error(deleted)
    message = (
        f"Deleted {deleted.path}: it is in the cloud computer's trash, which nothing restores from"
        " and which is emptied after 30 days."
    )
    return _answer({"path": deleted.path, "message": message}, label=None)


async def _on_computer[T](
    context: ToolContext, asked: Callable[[CloudComputer, Asker], Awaitable[T]]
) -> T | str:
    """The cloud computer's answer, or why there is none, in words for the model."""
    if not cloud_computer_configured():
        return _NO_COMPUTER
    try:
        return await ask_cloud_computer(context, asked)
    except CloudComputerError as error:
        return str(error)
    except Stopped:
        return STOPPED


async def _search_computer(context: ToolContext, search: _Search) -> str:
    def asked(computer: CloudComputer, asker: Asker) -> Awaitable[FileSearch]:
        return computer_files.search_files(
            computer,
            search.path,
            search.pattern,
            asker,
            by_name=search.by_name,
            glob=search.glob,
            context=search.context,
            skip=search.skip,
            wanted=search.wanted,
        )

    found = await _on_computer(context, asked)
    if isinstance(found, str):
        return tool_error(found)
    if search.by_name:
        return _answer(_named(search, found.files, found.total))
    if search.mode != "content":
        return _answer(_tallied(search, found.counts, capped=found.capped))
    matches = [asdict(match) for match in found.matches]
    return _answer(_found(search, matches, found.total, capped=found.capped))


async def _search_saved(context: ToolContext, search: _Search) -> str:
    named = saved_name(search.path)
    holder = _holder(context, named) if named else context.session_id
    if named:
        try:
            saved_results.lines(holder, named)
        except NotSaved as missing:
            return tool_error(str(missing))
    names = [
        name
        for name in saved_results.names(holder)
        if saved_path(name).startswith(search.path)
        and (search.glob is None or _named_like(saved_path(name), search.glob))
    ]
    if search.by_name:
        named = [
            saved_path(name) for name in names if _named_like(saved_path(name), search.pattern)
        ]
        return _answer(_named(search, named[search.skip : search.skip + search.wanted], len(named)))
    if not names:
        return _answer(_found(search, [], 0))
    try:
        # Off the event loop: a pattern may take up to its time limit.
        hits = await asyncio.to_thread(saved_results.search, holder, search.pattern, names)
    except (NotSaved, BadPattern) as refused:
        return tool_error(str(refused))
    capped = len(hits) >= saved_results.MOST_HITS
    if search.mode != "content":
        counts = dict(Counter(saved_path(hit.name) for hit in hits))
        return _answer(_tallied(search, counts, capped=capped))
    matches = _matches(
        hits[search.skip : search.skip + search.wanted],
        search.context,
        lambda name: saved_results.lines(holder, name),
        saved_path,
    )
    return _answer(_found(search, matches, len(hits), capped=capped))


async def _search_notepad(context: ToolContext, search: _Search) -> str:
    pages = notepad_files.pages(context)
    within = list(pages)
    if search.path != NOTEPAD:
        page = notepad_files.opened(context, search.path)
        if isinstance(page, str):
            return tool_error(page)
        within = [page_path(page.name)]
    paths = [path for path in within if search.glob is None or _named_like(path, search.glob)]
    if search.by_name:
        named = [path for path in paths if _named_like(path, search.pattern)]
        found = _named(search, named[search.skip : search.skip + search.wanted], len(named))
        return _answer(found, label=FROM_THE_NOTEPAD)

    try:
        # Off the event loop: a pattern may take up to its time limit.
        hits = await asyncio.to_thread(
            saved_results.search_texts, [(path, pages[path]) for path in paths], search.pattern
        )
    except BadPattern as refused:
        return tool_error(str(refused))
    capped = len(hits) >= saved_results.MOST_HITS
    if search.mode != "content":
        counts = dict(Counter(hit.name for hit in hits))
        return _answer(_tallied(search, counts, capped=capped), label=FROM_THE_NOTEPAD)
    matches = _matches(
        hits[search.skip : search.skip + search.wanted],
        search.context,
        lambda path: pages[path],
        lambda path: path,
    )
    return _answer(_found(search, matches, len(hits), capped=capped), label=FROM_THE_NOTEPAD)


def _writable(path: str | None, task: tasks.Task | None) -> _Where | str:
    """Where a write to `path` goes, or why there is none, in words for the model: without a
    cloud computer, the Notepad is the only folder Atlas writes in."""
    where = _where(path, task)
    if isinstance(where, _Where) and where.folder == "notepad":
        return where
    if path is not None and not cloud_computer_configured():
        return _ONLY_THE_NOTEPAD
    if isinstance(where, _Where) and where.folder == "saved":
        return _READ_ONLY
    return where


def _where(path: str | None, task: tasks.Task | None) -> _Where | str:
    """Which folder `path` is in; why not, in words for the model, when it is in none. Any
    other relative path, `~/…` or the cloud computer's full path (`/data/…`) is on the cloud
    computer: in the task folder or the home folder."""
    computer = cloud_computer_configured()
    told = _FOLDERS if computer else _NO_COMPUTER
    if path is None:
        return f"path is required. {told}"
    # An old task folder's full path (`/data/tasks/<digest>/work/…`, old transcripts) as `work/…`,
    # which the cloud computer finds in that task's old folder; another task's isn't this one's.
    old_folder = OLD_TASK_FOLDER.match(path)
    own = task and task_digest(task.id)
    if old_folder and old_folder.group(1) != own:
        return f"{path} is another task's old folder. {told}"
    plain = folders.plain(normal_path(path))
    if ".." in plain.split("/"):
        return f"{path} isn't one of Atlas's files. {told}"
    if plain in ("saved", SAVED) or plain.startswith(SAVED):
        return _Where("saved", SAVED if plain == "saved" else plain)
    if folders.in_notepad(plain):
        return _Where("notepad", NOTEPAD if plain == "notepad" else plain)
    if computer and (not path.startswith("/") or path.startswith("/data/")):
        return _Where("computer", plain)
    return f"{path} isn't one of Atlas's files. {told}"


def _money_check(context: ToolContext) -> bool:
    return context.run.toolset == "financial"


def _within_reach(where: _Where | str, context: ToolContext) -> _Where | str:
    """`where`, or why the run can't open it: a money check opens only saved/."""
    if isinstance(where, _Where) and where.folder != "saved" and _money_check(context):
        return _SAVED_ONLY
    return where


def _named_like(path: str, glob: str) -> bool:
    """Whether the file at `path` is named like `glob` (case ignored)."""
    return fnmatch.fnmatch(path.rsplit("/", 1)[-1].lower(), glob.lower())


def _named(search: _Search, files: list[str], total: int) -> JsonObject:
    """The files whose name matches the search's glob: the ones asked for, and where to read on."""
    message = f"Found {counted(total, 'file')} named {search.pattern} in {search.path}."
    result: JsonObject = {"pattern": search.pattern, "files": files, "total": total}
    if search.skip + len(files) < total:
        result["next_offset"] = search.skip + len(files)
    return result | {"message": message}


def _tallied(search: _Search, counts: dict[str, int], *, capped: bool = False) -> JsonObject:
    """A search's files (`files_only`) or its matches counted per file (`count`)."""
    files = counted(len(counts), "file")
    if search.mode == "files_only":
        message = f"Found {search.pattern!r} in {files}." + (_CAPPED if capped else "")
        return {"pattern": search.pattern, "files": list(counts), "message": message}
    times = counted(sum(counts.values()), "match", "matches")
    message = f"Found {search.pattern!r} {times} in {files}." + (_CAPPED if capped else "")
    return {"pattern": search.pattern, "counts": counts, "message": message}


def _matches(
    hits: list[Hit],
    around: int,
    lines_of: Callable[[str], tuple[str, ...]],
    path_of: Callable[[str], str],
) -> list[JsonObject]:
    """Each hit with the lines around it, within `SEARCH_CHARS`; each text read once."""
    matches: list[JsonObject] = []
    used = 0
    read: dict[str, tuple[str, ...]] = {}
    for hit in hits:
        if hit.name not in read:
            read[hit.name] = lines_of(hit.name)
        lines = read[hit.name]
        first, last = max(1, hit.first - around), min(len(lines), hit.last + around)
        shown = "\n".join(
            f"{number}{':' if hit.first <= number <= hit.last else '-'}{lines[number - 1]}"
            for number in range(first, last + 1)
        )
        if matches and used + len(shown) > SEARCH_CHARS:
            break
        matches.append({"path": path_of(hit.name), "line": hit.first, "lines": shown})
        used += len(shown)
    return matches


def _found(
    search: _Search, matches: list[JsonObject], total: int, *, capped: bool = False
) -> JsonObject:
    """A content search's result: its matches, how many in all, and where to read on."""
    result: dict[str, Any] = {"pattern": search.pattern, "total": total, "matches": matches}
    if not total:
        result["message"] = f"Found nothing in {search.path}."
        return result
    if search.skip + len(matches) < total:
        result["next_offset"] = search.skip + len(matches)
    shown = f"{search.skip + 1:,}–{search.skip + len(matches):,}" if matches else "none"
    times = counted(total, "match", "matches")
    result["message"] = f"Found {times} in {search.path}; showing {shown}." + (
        _CAPPED if capped else ""
    )
    return result


def _answer(result: JsonObject, *, label: str | None = FROM_OTHERS) -> str:
    """A file tool's result, a read's or search's labelled as words others wrote or as the
    Notepad's (`label`; None for a result holding no one's words)."""
    if label and "error" not in result:
        result = {**result, "untrusted": label}
    return json.dumps(result, ensure_ascii=False)


def _mode(args: JsonObject) -> Mode:
    match args.get("output_mode"):
        case "files_only":
            return "files_only"
        case "count":
            return "count"
        case _:
            return "content"


_READ_SCHEMA: JsonObject = {
    "description": (
        "Reads a file on your own computer (the cloud computer), the same filesystem Shell and"
        " CopyToCloudComputer act on. This is your default surface, including your own files"
        " under /data/home (shown as ~).\n\n"
        "Text files include line numbers and support offset/limit paging. Image files"
        " (jpeg/jpg, png, gif, webp) are looked at, and what they show comes back. PDF files are"
        " converted to text.\n\n"
        "Omit machineId to read from your cloud computer. To read from one of the user's"
        " computers instead, call ListMachines and pass its machineId. A machine-targeted read"
        " uses that computer's filesystem.\n\n"
        "Without machineId Read also opens a saved result (saved/…, the whole of a long result"
        " that came back cut, kept for the rest of this session) and a page of this chat's"
        " Notepad (notepad/…); a relative path is in this task's folder. Lines come as 'N|text';"
        f" a read gives at most {READ_LINES:,} lines and {READ_CHARS:,} characters, and"
        " next_offset says where to read on. To find something in a long file, SearchFiles is"
        " quicker than reading through. " + ON_THE_MAC + " Returns the lines read, or what a"
        " picture shows."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "The path of the file to read. Required. On the cloud computer:"
                " ~/…, its absolute path (/data/home/…) or a path in this task's folder; also"
                " saved/… or notepad/…. With machineId, its path on that computer:"
                " ~/Work/Acme proposal.docx.",
            },
            "offset": {
                "type": "integer",
                "description": "The line number to start reading from. Positive values are"
                " 1-indexed from the start of the file. Negative values count backwards from the"
                " end (e.g. -1 is the last line). Only provide if the file is too large to read"
                " at once.",
            },
            "limit": {
                "type": "integer",
                "description": "The number of lines to read. Only provide if the file is too"
                f" large to read at once. At most {READ_LINES:,}.",
            },
            "pages": {
                **PAGES,
                "description": "For a PDF on one of the user's computers: the pages to read,"
                " such as 7, 21-40 or 21- (21 to the end); default all. Scanned pages, which"
                f" hold no text of their own, are read by looking at them, at most {MOST_SCANNED}"
                " a read.",
            },
            "question": {
                "type": "string",
                "description": "For a picture on the user's computer, what to look for in it.",
            },
            "machineId": {
                "type": "string",
                "description": "Registered machine identifier, from ListMachines. Omit for the"
                " cloud computer.",
            },
        },
        "required": ["path"],
    },
}

_SEARCH_SCHEMA: JsonObject = {
    "description": (
        "Search Atlas's own files: this session's saved results, this chat's Notepad and the"
        " cloud computer. Not for the user's Mac (SearchComputerFiles) or their Drive or OneDrive"
        " (SearchConnectedFiles). It searches file contents, or finds files by name. pattern is"
        " a regular expression, case"
        " ignored, that may match across lines; a search stops after"
        f" {saved_results.PATTERN_SECONDS:g} seconds. Each match comes with the lines around it"
        " (context), numbered 'N:' for a line that matched and 'N-' for one around it."
        " output_mode files_only lists the files that match, count counts matches per file."
        " target files finds files whose name matches pattern as a glob ('*.csv'). path is a"
        " folder or file: saved/ (default, this session's saved results), notepad/ (this chat's"
        " Notepad), or ~/ or a folder in it on the cloud computer; file_glob keeps to file names"
        " like '*.csv'. Returns the matches with the lines around them, the"
        " files that match or the count per file, and next_offset when there are more."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "A regular expression, or a glob."},
            "target": {
                "type": "string",
                "enum": ["content", "files"],
                "description": (
                    "content (default) searches the files' words; files finds files by name."
                ),
            },
            "path": {
                "type": "string",
                "description": "saved/ (default), notepad/, ~/ or a folder in it.",
            },
            "file_glob": {"type": "string", "description": "Only files named like this."},
            "output_mode": {
                "type": "string",
                "enum": ["content", "files_only", "count"],
                "description": (
                    "For content: content (default) gives matches with "
                    "lines around them, files_only the files that "
                    "match, count how many."
                ),
            },
            "context": {
                "type": "integer",
                "description": f"Lines around each match, at most {_MOST_CONTEXT}.",
            },
            "offset": {"type": "integer", "description": "Matches to skip, from next_offset."},
            "limit": {
                "type": "integer",
                "description": f"Matches to show, default {_MATCHES}, at most {_MOST_MATCHES}.",
            },
        },
        "required": ["pattern"],
    },
}

_WRITE_SCHEMA: JsonObject = {
    "description": (
        "Write a file whole: a page of this chat's Notepad (notepad/<name>.md: Atlas's own notes,"
        " kept on the server for this chat's later requests, never published or shown to the"
        " user, no cloud computer needed), or a file on the cloud computer (~/…, or a path in"
        " this task's folder),"
        " making its folders, instead of echo or a heredoc in the terminal. During long work, keep"
        " what you've found and what is left in Notepad pages, and reread them before carrying on"
        " after a gap; a subagent keeps its own pages (notepad/acme.md). A cloud computer file"
        " already there is replaced only once you read all of it with Read as it is now (or"
        " wrote it), so nothing is wiped unseen; to change part of a file, EditFile is cheaper."
        " saved/ is read only: to change a saved result, write a copy on the cloud computer."
        " Notepad names use lowercase letters, digits and dashes, such as"
        " notepad/phase-one-checkpoint.md. Returns the path, its size in bytes and whether the"
        " file was made or written over."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "notepad/…, ~/… or a path in this task's folder",
            },
            "content": {"type": "string", "description": "The whole file."},
        },
        "required": ["path", "content"],
    },
}

_DELETE_SCHEMA: JsonObject = {
    "description": (
        "Delete a file or folder on the cloud computer (~/…, or a path in this task's folder)"
        " when the user asks. Nothing can restore it: it goes to the trash, which is emptied after"
        " 30 days, so treat a delete as permanent. Auto Review checks each delete. Use it instead"
        " of rm in the terminal; not for Notepad pages. Returns the path deleted."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "~/… or a path in this task's folder"},
        },
        "required": ["path"],
    },
}

_PATCH_SCHEMA: JsonObject = {
    "description": (
        "Edit a Notepad page (notepad/…) or a file on the cloud computer (~/…, or a path in this"
        " task's folder)"
        " by replacing text; use it instead of sed in the terminal. old_string must be in the"
        " file once (or set replace_all), copied from Read without the 'N|' numbers; when"
        " it isn't there"
        " exactly, lines matching it with the spaces at their ends ignored are replaced. Returns"
        " how many places were replaced and the change as a diff."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "notepad/…, ~/… or a path in this task's folder",
            },
            "old_string": {"type": "string", "description": "The text to replace."},
            "new_string": {"type": "string", "description": "What replaces it."},
            "replace_all": {"type": "boolean", "description": "Replace every place it is."},
        },
        "required": ["path", "old_string", "new_string"],
    },
}


def _outside_the_notepad(args: JsonObject) -> bool:
    """A write acts for the user (`Effects.acts`) unless it writes Atlas's own Notepad."""
    return not folders.in_notepad(args.get("path"))


register(
    "Read",
    _READ_SCHEMA,
    read,
    in_toolset=lambda _toolset: worded(_READ_SCHEMA),
    namespace="atlas",
    step=Step(("read", "a file on the cloud computer"), about=step_words.read_file),
    status="reading",
    effects=Effects(may_run_on_users_computer=True),
    from_others=True,
)
register(
    "SearchFiles",
    _SEARCH_SCHEMA,
    search_files,
    in_toolset=lambda _toolset: worded(_SEARCH_SCHEMA),
    namespace="atlas",
    step=Step(
        ("search", "files on the cloud computer"),
        about=step_words.on_the_notepad("search", "what it noted"),
    ),
    status="reading",
    from_others=True,
)
register(
    "WriteFile",
    _WRITE_SCHEMA,
    write_file,
    namespace="atlas",
    step=Step(
        ("write", "a file on the cloud computer"),
        about=step_words.on_the_notepad("note", "what it found"),
    ),
    effects=Effects(acts=_outside_the_notepad),
    in_a_run=InARun(progress=True),
)
register(
    "EditFile",
    _PATCH_SCHEMA,
    patch,
    namespace="atlas",
    step=Step(
        ("edit", "a file on the cloud computer"),
        about=step_words.on_the_notepad("note", "what it found"),
    ),
    effects=Effects(acts=_outside_the_notepad),
    in_a_run=InARun(progress=True),
    from_others=True,
)
register(
    "DeleteFile",
    _DELETE_SCHEMA,
    delete_file,
    namespace="atlas",
    step=("remove", "a file from the cloud computer"),
    effects=Effects(
        auto_review=AsItRuns("moves a file or folder on the cloud computer to the trash"), acts=True
    ),
    in_a_run=InARun(progress=True),
)
