"""Atlas's files on its cloud computer, through the service's `/files/*`
(`CloudComputer.files`): supported documents extracted before pagination, text lines, search,
whole-file writes and edits, and new files uploaded a piece at a time. Service and extraction
failures raise CloudComputerError."""

import asyncio
import base64
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, cast

from atlas.integrations import file_text
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.json_shapes import json_list

# The bytes of one `/files/upload` request, whose base64 stays within the service's 6 MB.
UPLOAD_PIECE = 4 * 1024 * 1024
# The most places or files one `/files/search` answers (`FileSearchRequest.limit`); more are
# asked for a page at a time.
SEARCH_PAGE = 200


@dataclass(frozen=True)
class FileLines:
    """Lines of a file from line `first`, and how many lines it has."""

    path: str
    first: int
    lines: list[str]
    total_lines: int


@dataclass(frozen=True)
class FileMatch:
    """One place a search matched: its file, first line, and lines (`N:` matched, `N-` around)."""

    path: str
    line: int
    lines: str


@dataclass(frozen=True)
class FileSearch:
    """How many places matched (or files, by name), the ones asked for, and per file how many;
    `capped` when more matched than a search counts."""

    total: int
    matches: list[FileMatch]
    files: list[str]
    counts: dict[str, int]
    capped: bool


@dataclass(frozen=True)
class FileDeleted:
    """A file or folder moved to the trash: the path it had."""

    path: str


@dataclass(frozen=True)
class FileWritten:
    path: str
    bytes: int
    created: bool


@dataclass(frozen=True)
class FilePatched:
    """How many places were replaced, and the change as a unified diff."""

    path: str
    replaced: int
    diff: str


async def file_lines(
    computer: CloudComputer, path: str, first: int, wanted: int, asker: Asker
) -> FileLines:
    """Lines from an authorized cloud file; documents (PDF, Office, notebooks, email files) use
    Atlas's common reader before pagination. Text files, a web page's markup among them, are the
    service's lines, as Atlas edits them; anything else retains the service's text-file refusal."""
    kind = file_text.readable("application/octet-stream", path)
    if kind is not None and file_text.is_document(kind):
        content = await computer.read_file(path, asker=asker)
        try:
            text = await asyncio.to_thread(file_text.text_of, content, kind)
        except ValueError as error:
            raise CloudComputerError(str(error)) from error
        lines = [
            part
            for line in text.splitlines()
            for part in (
                [line]
                if len(line) <= 4000
                else [line[n : n + 4000] for n in range(0, len(line), 4000)]
            )
        ]
        return FileLines(path, first, lines[first - 1 : first - 1 + wanted], len(lines))
    answer = await computer.files("lines", {"path": path, "offset": first, "limit": wanted}, asker)
    return FileLines(
        path=str(answer["path"]),
        first=int(answer["first"]),
        lines=[str(line) for line in json_list(answer["lines"])],
        total_lines=int(answer["total_lines"]),
    )


async def search_files(
    computer: CloudComputer,
    path: str,
    pattern: str,
    asker: Asker,
    *,
    by_name: bool = False,
    glob: str | None = None,
    context: int = 0,
    skip: int = 0,
    wanted: int = 50,
) -> FileSearch:
    """Where `pattern` (a regular expression) matches in the files under `path`, or with
    `by_name` the files whose name matches it as a glob: `wanted` of them from `skip`, a page of
    `SEARCH_PAGE` at a time."""
    body: dict[str, Any] = {
        "path": path,
        "pattern": pattern,
        "target": "files" if by_name else "content",
        "file_glob": glob,
        "context": context,
    }
    pages: list[FileSearch] = []
    got = 0
    while True:
        asked = min(wanted - got, SEARCH_PAGE)
        page = await _search_page(computer, {**body, "offset": skip + got, "limit": asked}, asker)
        pages.append(page)
        given = len(page.files if by_name else page.matches)
        got += given
        if given < asked or got >= wanted:
            break
    # A content search names every file it matched in, and counts each, on every page.
    first = pages[0]
    return FileSearch(
        total=first.total,
        matches=[match for page in pages for match in page.matches],
        files=[file for page in pages for file in page.files] if by_name else first.files,
        counts=first.counts,
        capped=any(page.capped for page in pages),
    )


async def _search_page(computer: CloudComputer, body: dict[str, Any], asker: Asker) -> FileSearch:
    answer = await computer.files("search", body, asker)
    matches = [cast(dict[str, Any], match) for match in json_list(answer["matches"])]
    counts = cast(dict[str, Any], answer.get("counts") or {})
    return FileSearch(
        total=int(answer["total"]),
        matches=[
            FileMatch(path=str(match["path"]), line=int(match["line"]), lines=str(match["lines"]))
            for match in matches
        ],
        files=[str(file) for file in json_list(answer["files"])],
        counts={str(file): int(found) for file, found in counts.items()},
        capped=answer.get("capped") is True,
    )


async def write_file(
    computer: CloudComputer,
    path: str,
    content: str,
    asker: Asker,
    *,
    expected_digest: str | None = None,
) -> FileWritten:
    """Write `content` as the whole file at `path`."""
    body: dict[str, object] = {"path": path, "content": content}
    if expected_digest is not None:
        body["expected_digest"] = expected_digest
    answer = await computer.files("write", body, asker)
    return FileWritten(
        path=str(answer["path"]), bytes=int(answer["bytes"]), created=answer["created"] is True
    )


async def patch_file(
    computer: CloudComputer, path: str, old: str, new: str, asker: Asker, *, every: bool = False
) -> FilePatched:
    """Replace `old` with `new` in the text file at `path` (every place, with `every`)."""
    body = {"path": path, "old_string": old, "new_string": new, "replace_all": every}
    answer = await computer.files("patch", body, asker)
    return FilePatched(
        path=str(answer["path"]), replaced=int(answer["replaced"]), diff=str(answer["diff"])
    )


async def delete_file(computer: CloudComputer, path: str, asker: Asker) -> FileDeleted:
    """Move the file or folder at `path` to the cloud computer's trash, kept 30 days."""
    answer = await computer.files("delete", {"path": path}, asker)
    return FileDeleted(path=str(answer["path"]))


async def upload_pieces(
    path: str, content: bytes, send: Callable[[dict[str, Any]], Awaitable[object]]
) -> None:
    """`content` as the new file `path`: each `/files/upload` body in order to `send` (which
    asks `computer.files("upload", body, asker)` its own way), the last marked `end`."""
    for offset in range(0, max(len(content), 1), UPLOAD_PIECE):
        piece = content[offset : offset + UPLOAD_PIECE]
        await send(
            {
                "path": path,
                "content_base64": base64.b64encode(piece).decode(),
                "offset": offset,
                "end": offset + len(piece) >= len(content),
            }
        )
