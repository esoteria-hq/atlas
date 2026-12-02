"""A file's words as the tools that read one give them (`ReadMessageFile`, `Read`,
`ReadConnectedFile`): the common reader's text, and for a PDF the pages asked for in page order,
each scanned page (no text of its own: a signed contract, a faxed order) rendered and read by a
look asking for its text, its words marked as read from a picture. At most 20 scanned pages a
read; the read stops before the next, and says how many remain and how to read on. A picture
`Read` opens is looked at (`picture_words`)."""

import asyncio
import base64
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from atlas.integrations import file_text
from atlas.pictures import Picture
from atlas.tools.registry import JsonObject, Look, LookFailed, ToolContext
from atlas.tools.wording import counted

MOST_SCANNED = 20
# Looks going on at once while a read's scanned pages are read.
_LOOKS_AT_ONCE = 4
PAGES: JsonObject = {
    "type": "string",
    "description": (
        "For a PDF: the pages to read, such as 7, 21-40 or 21- (21 to the end); default all."
        " Scanned pages, which hold no text of their own, are read by looking at them, at most"
        f" {MOST_SCANNED} a read."
    ),
}
_READ_PAGE = (
    "This is page {page} of a PDF: a scanned page, with no text of its own. Write out all of its"
    " text exactly as it is written, in reading order: keep headings and lists, and a table's"
    " rows and columns; give handwriting, stamps and dates as written, say where it is signed"
    " and by whom when the name can be read, and mark what you can't make out as [unclear]."
    " Answer with the page's text alone, or say that the page is blank."
)
_PAGES = re.compile(r"(\d+)(?:\s*[-–]\s*(\d*))?")
# The pictures `Read` looks at rather than reads (Grok Bot's jpeg, png, gif and webp, and an
# iPhone's HEIC); a tool result carries no picture, so a look's words come back instead.
_PICTURES = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif"})
_LOOK = "Describe what this picture shows in detail, quoting any words in it exactly."


def is_picture(path: str) -> bool:
    """Whether the file at `path` is a picture `Read` looks at, by its name."""
    return PurePosixPath(path).suffix.lower() in _PICTURES


async def picture_words(
    content: bytes, context: ToolContext, *, question: str | None = None
) -> str:
    """What a look at the picture `content` sees, every word in it quoted. Raises LookFailed,
    and LookFailed too when this run can't look."""
    if context.look_at is None:
        raise LookFailed("Atlas can't look at pictures here.")
    picture = Picture("application/octet-stream", base64.b64encode(content).decode())
    prompt = f"{_LOOK}\n\nQuestion about the picture: {question}" if question else _LOOK
    return await context.look_at(picture, prompt, rep_file=True)


@dataclass(frozen=True)
class FileWords:
    """The words a read gives, and `said`: what its message adds after "Read <file>." ("" when
    nothing), counts for the rep and how to read on for the model."""

    text: str
    said: str = ""


class BadPages(ValueError):
    """A `pages` argument that isn't one, or names none of the PDF's pages."""


async def file_words(
    content: bytes, kind: str, context: ToolContext, *, pages: str | None, tool: str
) -> FileWords:
    """The words of `content`, a file the reader reads as `kind`; `pages` (a PDF's: "7",
    "21-40", "21-") as the model gave it, `tool` the tool that reads on. Scanned pages are read
    through `context.look_at`; with no look, or no poppler, here, each is marked unread. Raises
    ValueError, saying why, when the file can't be read, and BadPages when `pages` names none of
    its pages."""
    read = await asyncio.to_thread(file_text.extract, content, kind)
    if kind != file_text.PDF or read.status == "failed" or (not read.scanned and pages is None):
        return FileWords(file_text.interactive_text(read))
    wanted = _wanted(pages, len(read.pages))
    scanned = [page for page in read.scanned if page in wanted]
    can_look = context.look_at is not None and bool(scanned) and file_text.renders_pages()
    looked_at = scanned[:MOST_SCANNED] if can_look else []
    left = scanned[MOST_SCANNED:] if can_look else []
    covered = range(wanted.start, left[0] if left else wanted.stop)
    words = await _read_by_looking(content, looked_at, context.look_at)
    parts: list[str] = []
    for page in covered:
        if page in words:
            parts.append(words[page][0])
        elif page in scanned:
            parts.append(f"[Page {page} is scanned, and Atlas can't read scanned pages here]")
        elif text := read.pages[page - 1].strip():
            parts.append(text)
    said = _said(covered, len(read.pages), [ok for _, ok in words.values()], scanned, left)
    if left:
        last = "" if wanted.stop > len(read.pages) else str(wanted.stop - 1)
        said += f' Read on with {tool} and pages "{left[0]}-{last}".'
    return FileWords("\n\n".join(parts), said)


def _wanted(pages: str | None, total: int) -> range:
    if pages is None:
        return range(1, total + 1)
    given = _PAGES.fullmatch(pages)
    if given is None:
        raise BadPages(
            f'pages is "{pages}": give one page (7), a run of pages (21-40) or a page to the end'
            " (21-)."
        )
    first = int(given[1])
    last = first if given[2] is None else int(given[2]) if given[2] else total
    if not 1 <= first <= total or last < first:
        raise BadPages(f'The PDF has {counted(total, "page")}, so pages "{pages}" names none.')
    return range(first, min(last, total) + 1)


async def _read_by_looking(
    content: bytes, pages: list[int], look: Look | None
) -> dict[int, tuple[str, bool]]:
    """Each page's words as a look reads them, and whether it could; at most _LOOKS_AT_ONCE
    rendered and looked at at once."""

    async def read(page: int, look: Look) -> tuple[str, bool]:
        async with at_once:
            try:
                jpeg = await asyncio.to_thread(file_text.page_picture, content, page)
                picture = Picture("image/jpeg", base64.b64encode(jpeg).decode())
                answer = await look(picture, _READ_PAGE.format(page=page), rep_file=True)
            except (ValueError, LookFailed) as error:
                return f"[Page {page} is scanned, and Atlas couldn't read it: {error}]", False
        return f"[Page {page}, read from a picture of the page]\n{answer.strip()}", True

    if look is None or not pages:
        return {}
    at_once = asyncio.Semaphore(_LOOKS_AT_ONCE)
    read_each = await asyncio.gather(*(read(page, look) for page in pages))
    return dict(zip(pages, read_each, strict=True))


def _said(
    covered: range, total: int, looked: list[bool], scanned: list[int], left: list[int]
) -> str:
    said: list[str] = []
    first, last = covered.start, covered.stop - 1
    if len(covered) < total:
        said.append(
            f"This is page {first} of {total}."
            if first == last
            else f"These are pages {first}–{last} of {total}."
        )
    if read := looked.count(True):
        said.append(f"{counted(read, 'scanned page')} read by looking at {_them(read)}.")
    if failed := looked.count(False):
        said.append(f"Atlas couldn't read {counted(failed, 'scanned page')}.")
    if unread := len(scanned) - len(looked) - len(left):
        were = "was" if unread == 1 else "were"
        said.append(
            f"Atlas can't read scanned pages here, so {counted(unread, 'scanned page')}"
            f" {were} not read."
        )
    if left:
        more = counted(len(left), "more scanned page")
        said.append(f"{more} {'remains' if len(left) == 1 else 'remain'}, from page {left[0]}.")
    return "".join(" " + each for each in said)


def _them(n: int) -> str:
    return "it" if n == 1 else "them"
