"""A file's words as the tools that read one give them (`ReadMessageFile`, `Read`,
`ReadConnectedFile`)."""

import asyncio
import base64
import contextlib
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from atlas import ocr_models
from atlas.integrations import file_text
from atlas.pictures import Picture
from atlas.store import parsed_sidecars
from atlas.tools.registry import JsonObject, Look, LookFailed, ToolContext
from atlas.tools.wording import counted

MOST_SCANNED = 20
_LOOKS_AT_ONCE = 4
_OUTLINE_MIN_PAGES = 5
_OUTLINE_MIN_CHARS = 15_000
_OCR_MIN_CHARS = 16
_OCR_MIN_CONFIDENCE = 0.65

PAGES: JsonObject = {
    "type": "string",
    "description": (
        "For a PDF: the pages to read, such as 7, 21-40 or 21- (21 to the end); default all."
        " Printed scanned pages are read locally with OCR when available; handwriting, charts,"
        f" and pages without local OCR are read by looking at them, at most {MOST_SCANNED} a read."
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
_PICTURES = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif"})
_LOOK = "Describe what this picture shows in detail, quoting any words in it exactly."


def is_picture(path: str) -> bool:
    """Whether the file at `path` is a picture `Read` looks at, by its name."""
    return PurePosixPath(path).suffix.lower() in _PICTURES


async def picture_words(
    content: bytes, context: ToolContext, *, question: str | None = None
) -> str:
    """What a look at the picture `content` sees, every word in it quoted. Raises LookFailed, and
    LookFailed too when this run can't look."""
    if context.services.look_at is None:
        raise LookFailed("Atlas can't look at pictures here.")
    picture = Picture("application/octet-stream", base64.b64encode(content).decode())
    prompt = f"{_LOOK}\n\nQuestion about the picture: {question}" if question else _LOOK
    return await context.services.look_at(picture, prompt, rep_file=True)


@dataclass(frozen=True)
class FileWords:
    """The words a read gives, `said` (appended after "Read <file>."), and an optional compact
    PDF `outline` for long multi-page documents."""

    text: str
    said: str = ""
    outline: str = ""


@dataclass(frozen=True)
class _ReadSummary:
    covered: range
    total: int
    ocr_count: int
    looked: list[bool]
    remaining_scanned: list[int]
    left: list[int]


class BadPages(ValueError):
    """A `pages` argument that isn't one, or names none of the PDF's pages."""


def _outline_for(read: file_text.Extraction, pages: str | None, tool: str) -> tuple[str, str]:
    if pages is not None or not read.outline:
        return "", ""
    if len(read.pages) < _OUTLINE_MIN_PAGES and len(read.text) <= _OUTLINE_MIN_CHARS:
        return "", ""
    hint = (
        f" An outline of this {counted(len(read.pages), 'page')} PDF is in outline;"
        f' use {tool} with pages (such as "1-5") to read a section.'
    )
    return read.outline, hint


async def _read_with_local_ocr(content: bytes, scanned: list[int]) -> dict[int, str]:
    if not scanned:
        return {}
    tessdata_dir = await asyncio.to_thread(ocr_models.ensure_tessdata)
    if tessdata_dir is None:
        return {}
    raw = await asyncio.to_thread(
        file_text.ocr_pdf_pages, content, scanned, tessdata_dir=tessdata_dir
    )
    accepted: dict[int, str] = {}
    for page, (text, confidence) in raw.items():
        if len("".join(text.split())) >= _OCR_MIN_CHARS and confidence >= _OCR_MIN_CONFIDENCE:
            accepted[page] = f"[Page {page}, read with local OCR]\n{text}"
    return accepted


def extract_document(content: bytes, kind: str, *, name: str = "") -> file_text.Extraction:
    """Extract `content` using hash-keyed parsed-text sidecars for binary documents so repeated
    reads skip subprocess parsing and leave greppable `[Page N]` sidecars on disk."""
    if not file_text.is_document(kind):
        return file_text.extract(content, kind)
    version = file_text.OFFICE_VERSION if kind in (file_text.DOCX, file_text.PPTX) else "1"
    if (cached := parsed_sidecars.load(content, kind, version)) is not None:
        with contextlib.suppress(ValueError):
            return file_text.Extraction.model_validate_json(cached.payload_json)
    result = file_text.extract(content, kind)
    if result.status != "failed":
        with contextlib.suppress(OSError):
            parsed_sidecars.save(
                parsed_sidecars.SidecarWrite(
                    content=content,
                    media_type=kind,
                    version=version,
                    rendered_text=parsed_sidecars.render_page_marked_text(
                        result.pages, result.text
                    ),
                    payload_json=result.model_dump_json(),
                    page_count=len(result.pages),
                    scanned_pages=result.scanned,
                    status=result.status,
                    outline_preview=result.outline,
                    name=name,
                )
            )
    return result


async def file_words(
    content: bytes, kind: str, context: ToolContext, *, pages: str | None, tool: str
) -> FileWords:
    """The words of `content`, a file the reader reads as `kind`; `pages` (a PDF's: "7", "21-40",
    "21-") as the model gave it, `tool` the tool that reads on. Raises ValueError, saying why, when
    the file can't be read, and BadPages when `pages` names none of its pages. Printed scanned
    pages try local CPU OCR first when available; handwriting, low-confidence scans, and runs
    without local OCR fall back to `context.look_at`."""
    read = await asyncio.to_thread(extract_document, content, kind)
    if kind != file_text.PDF or read.status == "failed":
        return FileWords(file_text.interactive_text(read))
    outline, outline_hint = _outline_for(read, pages, tool)
    if not read.scanned and pages is None:
        return FileWords(file_text.interactive_text(read), outline_hint, outline=outline)

    wanted = _wanted(pages, len(read.pages))
    scanned = [page for page in read.scanned if page in wanted]
    ocr_words = await _read_with_local_ocr(content, scanned)
    need_vision = [page for page in scanned if page not in ocr_words]
    can_look = (
        context.services.look_at is not None and bool(need_vision) and file_text.renders_pages()
    )
    looked_at = need_vision[:MOST_SCANNED] if can_look else []
    left = need_vision[MOST_SCANNED:] if can_look else []
    covered = range(wanted.start, left[0] if left else wanted.stop)
    vision_words = await _read_by_looking(content, looked_at, context.services.look_at)

    parts: list[str] = []
    for page in covered:
        if page in ocr_words:
            parts.append(ocr_words[page])
        elif page in vision_words:
            parts.append(vision_words[page][0])
        elif page in need_vision:
            parts.append(f"[Page {page} is scanned, and Atlas can't read scanned pages here]")
        elif text := read.pages[page - 1].strip():
            parts.append(text)

    summary = _ReadSummary(
        covered=covered,
        total=len(read.pages),
        ocr_count=sum(1 for p in covered if p in ocr_words),
        looked=[ok for _, ok in vision_words.values()],
        remaining_scanned=need_vision,
        left=left,
    )
    said = _said(summary) + outline_hint
    if left:
        last = "" if wanted.stop > len(read.pages) else str(wanted.stop - 1)
        said += f' Read on with {tool} and pages "{left[0]}-{last}".'
    return FileWords("\n\n".join(parts), said, outline=outline)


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


def _said(summary: _ReadSummary) -> str:
    said: list[str] = []
    first, last = summary.covered.start, summary.covered.stop - 1
    if len(summary.covered) < summary.total:
        said.append(
            f"This is page {first} of {summary.total}."
            if first == last
            else f"These are pages {first}–{last} of {summary.total}."
        )
    if summary.ocr_count:
        said.append(f"{counted(summary.ocr_count, 'scanned page')} read locally with OCR.")
    if read := summary.looked.count(True):
        said.append(f"{counted(read, 'scanned page')} read by looking at {_them(read)}.")
    if failed := summary.looked.count(False):
        said.append(f"Atlas couldn't read {counted(failed, 'scanned page')}.")
    if unread := len(summary.remaining_scanned) - len(summary.looked) - len(summary.left):
        were = "was" if unread == 1 else "were"
        said.append(
            f"Atlas can't read scanned pages here, so {counted(unread, 'scanned page')}"
            f" {were} not read."
        )
    if summary.left:
        more = counted(len(summary.left), "more scanned page")
        said.append(
            f"{more} {'remains' if len(summary.left) == 1 else 'remain'},"
            f" from page {summary.left[0]}."
        )
    return "".join(" " + each for each in said)


def _them(n: int) -> str:
    return "it" if n == 1 else "them"
