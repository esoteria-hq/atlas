"""Atlas's common supported-file reader: authorized bytes in, bounded text, pages and rows out.
Documents (PDF, Office, notebooks, email files) are converted, text files read as written, each
kind known by its media type or its ending; a PDF's scanned pages, which hold no text of their
own, are named and rendered as pictures for a look to read. Parsing and rendering run in a
disposable process; callers on an async loop must use asyncio.to_thread.
"""

import base64
import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from atlas import file_kinds, paths, process_families

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
XLS = "application/vnd.ms-excel"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
NOTEBOOK = "application/x-ipynb+json"
EML = "message/rfc822"
MSG = "application/vnd.ms-outlook"
HTML = "text/html"
TEXT = "text/plain"
DOC = file_kinds.OLD_OFFICE[".doc"]
PPT = file_kinds.OLD_OFFICE[".ppt"]
RTF = file_kinds.DOCUMENTS[".rtf"]
ODT = file_kinds.DOCUMENTS[".odt"]
ODS = file_kinds.SPREADSHEETS[".ods"]
ODP = file_kinds.PRESENTATIONS[".odp"]
PAGES = file_kinds.DOCUMENTS[".pages"]
NUMBERS = file_kinds.SPREADSHEETS[".numbers"]
KEYNOTE = file_kinds.PRESENTATIONS[".key"]
ZIP = file_kinds.ARCHIVES[".zip"]
ZIP_MAX_ENTRIES = 200
_ZIP_MIME_TYPES = frozenset({ZIP, "application/x-zip-compressed"})
_MB = 1024 * 1024
ICS = file_kinds.CALENDARS[".ics"]
VCF = file_kinds.CONTACTS[".vcf"]
OPEN_DOCUMENTS = (ODT, ODS, ODP)
IWORK = (PAGES, NUMBERS, KEYNOTE)
# Old Office files LibreOffice converts to the modern format the reader reads.
_CONVERTED = {DOC: ("docx", DOCX), PPT: ("pptx", PPTX)}
# What the parser answers for an iWork file with no preview of its own, which only LibreOffice
# opens.
NO_PREVIEW = "This file carries no preview Atlas can read."
# The kinds the reader converts; every other kind is a text file, read as written (HTML as its
# words).
_DOCUMENTS = (
    *(PDF, DOCX, XLSX, XLS, PPTX, NOTEBOOK, EML, MSG),
    *(DOC, PPT, RTF, *OPEN_DOCUMENTS, *IWORK, ZIP, ICS, VCF),
)
# Text files by ending: tables, logs, data and code.
_TEXT_ENDINGS = (".txt", ".md", ".log", ".csv", ".tsv", *file_kinds.DATA, *file_kinds.CODE)
_BY_EXTENSION = {
    ".pdf": PDF,
    ".docx": DOCX,
    ".xlsx": XLSX,
    ".xls": XLS,
    ".pptx": PPTX,
    ".ipynb": NOTEBOOK,
    ".eml": EML,
    ".msg": MSG,
    **{
        ending: kind
        for table in (
            file_kinds.OLD_OFFICE,
            file_kinds.DOCUMENTS,
            file_kinds.SPREADSHEETS,
            file_kinds.PRESENTATIONS,
            file_kinds.ARCHIVES,
            file_kinds.CALENDARS,
            file_kinds.CONTACTS,
        )
        for ending, kind in table.items()
    },
    **dict.fromkeys(file_kinds.WEB_PAGES, HTML),
    **dict.fromkeys(_TEXT_ENDINGS, TEXT),
}
# Text files a provider names by an application type.
_TEXT_TYPES = (
    "application/json",
    "application/xml",
    "application/csv",
    "application/yaml",
    "application/x-yaml",
)


class Extraction(BaseModel):
    """Complete, incomplete or failed extraction; only complete text may replace wiki findings.
    `scanned`: a PDF's scanned pages, from 1, whose words only a look at them reads
    (`page_picture`); a page with no text at all is among them and makes the reading
    incomplete."""

    status: Literal["complete", "incomplete", "failed"] = "complete"
    text: str = ""
    pages: tuple[str, ...] = ()
    scanned: tuple[int, ...] = ()
    outline: str = ""
    sheets: tuple[tuple[str, tuple[tuple[str, ...], ...]], ...] = ()
    problem: str | None = None
    failure_kind: Literal["retryable", "unsupported"] | None = None
    # A file taken out of a saved email file (`attachment`): its name, media type and bytes.
    inside_name: str = ""
    inside_type: str = ""
    inside: str = ""


class Rendered(BaseModel):
    """What the page renderer (`page_render`) answers: the page as a JPEG in base64, or why
    there is none."""

    picture: str | None = None
    problem: str | None = None


class OcrPages(BaseModel):
    """Per-page offline CPU OCR results (`page_num -> (text, mean_confidence)`)."""

    pages: dict[int, tuple[str, float]] = {}


@dataclass(frozen=True)
class ZipEntry:
    """One entry read from a zip archive's central directory."""

    path: str
    size: int
    is_dir: bool


@dataclass(frozen=True)
class ZipArchiveListing:
    """Bounded in-memory summary of a zip archive's entries."""

    entries: tuple[ZipEntry, ...]
    total_entries: int
    file_count: int
    folder_count: int
    total_bytes: int
    truncated: int


# Seconds the page renderer may take beyond pdftoppm's own limit.
_RENDER_MARGIN_S = 10

OFFICE_VERSION = "office-markdown-1"
READING_VERSION = "office-markdown-and-xls-1"


def extraction_version(name: str) -> str:
    """Compatibility of extracted words and page cuts, independently of source bytes."""
    kind = readable("application/octet-stream", name)
    return OFFICE_VERSION if kind in (DOCX, PPTX) else "1"


def readable(mime_type: str, name: str) -> str | None:
    """The kind the reader reads a file as, or None: a document's own media type, else the kind
    its ending says (a provider or a computer may name the type generically or wrongly, such as
    TypeScript as video), else any text type."""
    if mime_type in _ZIP_MIME_TYPES:
        return ZIP
    if mime_type in _DOCUMENTS:
        return mime_type
    extension = name[name.rfind(".") :].lower() if "." in name else ""
    if extension in _BY_EXTENSION:
        return _BY_EXTENSION[extension]
    if mime_type.startswith("text/"):
        return mime_type
    if mime_type in _TEXT_TYPES:
        return TEXT
    return None


def plain_text(content: bytes) -> bool:
    """Whether `content` reads as plain text the way the cloud computer's Read takes any file
    (`cloud_computer/files.py` `_decoded`): UTF-8, with no NUL byte in its first 8 KiB. A file
    whose ending names no kind, such as a coding job's `transcript.jsonl`, is read when it is."""
    if b"\x00" in content[:8_192]:
        return False
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def is_document(kind: str) -> bool:
    """Whether the reader converts the kind (PDF, Office, notebooks, email files) rather than
    reading a text file as written."""
    return kind in _DOCUMENTS


def office_program() -> str | None:
    """LibreOffice, where it is on the PATH the programs the engine starts get
    (`paths.program_environment`), or None."""
    return shutil.which("libreoffice", path=paths.PROGRAMS) or shutil.which(
        "soffice", path=paths.PROGRAMS
    )


def converts_office() -> bool:
    """Whether LibreOffice is here to convert old Office and iWork files."""
    return office_program() is not None


def extract(content: bytes, kind: str, *, inside: str | None = None) -> Extraction:
    """Read already-authorized bytes with configured limits; with `inside`, take that file out of
    a saved email file or a zip instead. An old Office file is converted by LibreOffice first,
    and an iWork file read by its own preview, else converted too; with no LibreOffice here it
    needs the cloud computer. Failures carry a reason, never usable text. No paths, URLs,
    plugins, network conversion or model calls are accepted."""
    if inside is None and kind == ZIP:
        return _extract_zip(content)
    if inside is None and kind in _CONVERTED:
        suffix, modern = _CONVERTED[kind]
        converted = _converted(content, kind, suffix)
        if isinstance(converted, Extraction):
            return converted
        return _extracted(converted, modern, inside=None)
    result = _extracted(content, kind, inside=inside)
    if inside is None and kind in IWORK and result.problem and NO_PREVIEW in result.problem:
        converted = _converted(content, kind, "pdf")
        if isinstance(converted, Extraction):
            return converted
        return _extracted(converted, PDF, inside=None)
    return result


def _list_zip_entries(content: bytes, *, max_entries: int = ZIP_MAX_ENTRIES) -> ZipArchiveListing:
    """Read a zip archive's central directory strictly in-memory without touching disk."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        members = archive.infolist()
    entries = tuple(
        ZipEntry(path=member.filename, size=member.file_size, is_dir=member.is_dir())
        for member in members[:max_entries]
    )
    folder_count = sum(1 for member in members if member.is_dir())
    file_count = len(members) - folder_count
    total_bytes = sum(member.file_size for member in members if not member.is_dir())
    return ZipArchiveListing(
        entries=entries,
        total_entries=len(members),
        file_count=file_count,
        folder_count=folder_count,
        total_bytes=total_bytes,
        truncated=max(0, len(members) - max_entries),
    )


def _format_zip_listing(listing: ZipArchiveListing) -> str:
    """Format a bounded zip archive listing with entry sizes, folders, and totals."""
    if listing.total_entries == 0:
        return "The zip is empty (0 entries, 0 bytes uncompressed)."
    entry_word = "entry" if listing.total_entries == 1 else "entries"
    counts: list[str] = []
    if listing.file_count:
        counts.append(f"{listing.file_count} {'file' if listing.file_count == 1 else 'files'}")
    if listing.folder_count:
        counts.append(
            f"{listing.folder_count} {'folder' if listing.folder_count == 1 else 'folders'}"
        )
    detail = ", ".join(counts)
    lines = [
        f"The zip holds {listing.total_entries} {entry_word} ({detail}; "
        f"{listing.total_bytes} bytes uncompressed):"
    ]
    for entry in listing.entries:
        if entry.is_dir:
            lines.append(f"- {entry.path} [folder]")
        else:
            lines.append(f"- {entry.path} ({entry.size} bytes)")
    if listing.truncated:
        more_word = "entry" if listing.truncated == 1 else "entries"
        lines.append(f"... and {listing.truncated} more {more_word}")
    if listing.file_count:
        lines.append("Read one with inside, by its name as listed.")
    return "\n".join(lines)


def _zip_limit_failure(
    members: Sequence[zipfile.ZipInfo],
    *,
    package_entries: int,
    member_bytes: float,
    expanded_bytes: float,
) -> Extraction | None:
    checks: tuple[tuple[bool, str, Literal["retryable", "unsupported"]], ...] = (
        (len(members) > package_entries, "The archive exceeds Atlas's entry limit.", "retryable"),
        (
            any(member.flag_bits & 1 for member in members),
            "Atlas can't read encrypted files: the archive is.",
            "unsupported",
        ),
        (
            any(member.file_size > member_bytes for member in members),
            "The archive exceeds Atlas's expanded member limit.",
            "retryable",
        ),
        (
            sum(member.file_size for member in members) > expanded_bytes,
            "The archive exceeds Atlas's expanded size limit.",
            "retryable",
        ),
    )
    for exceeded, problem, failure_kind in checks:
        if exceeded:
            return Extraction(status="failed", problem=problem, failure_kind=failure_kind)
    return None


def _extract_zip(content: bytes) -> Extraction:
    from atlas import config

    settings = config.file_reading_settings()
    if len(content) > settings.input_mb * _MB:
        return Extraction(
            status="failed",
            problem="The file exceeds Atlas's parser input limit.",
            failure_kind="retryable",
        )
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = archive.infolist()
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, OSError):
        return Extraction(
            status="failed",
            problem=(
                "Atlas couldn't read this zip archive: the file is corrupt or not a valid zip"
                " archive."
            ),
            failure_kind="unsupported",
        )
    if failure := _zip_limit_failure(
        members,
        package_entries=settings.package_entries,
        member_bytes=settings.member_mb * _MB,
        expanded_bytes=settings.expanded_mb * _MB,
    ):
        return failure
    return Extraction(text=_format_zip_listing(_list_zip_entries(content)))


def _converted(content: bytes, kind: str, suffix: str) -> bytes | Extraction:
    if not converts_office():
        return Extraction(
            status="failed",
            problem=(
                "This file needs the cloud computer to open: CopyToCloudComputer puts it there,"
                " where LibreOffice converts it. With no cloud computer, ask the user for a PDF"
                " copy."
            ),
            failure_kind="unsupported",
        )
    from atlas.integrations import document_office

    ending = next(
        e
        for table in (
            file_kinds.OLD_OFFICE,
            file_kinds.DOCUMENTS,
            file_kinds.SPREADSHEETS,
            file_kinds.PRESENTATIONS,
        )
        for e, k in table.items()
        if k == kind
    )
    with tempfile.TemporaryDirectory(prefix="atlas-convert-") as folder:
        source = Path(folder) / ("file" + ending)
        source.write_bytes(content)
        try:
            converted = document_office.convert(
                source, suffix, Path(folder), office=office_program()
            )
            return converted.read_bytes()
        except (ValueError, OSError, subprocess.TimeoutExpired):
            return Extraction(
                status="failed",
                problem="LibreOffice couldn't convert this file.",
                failure_kind="unsupported",
            )


def _extracted(content: bytes, kind: str, *, inside: str | None) -> Extraction:
    from atlas import config
    from atlas.integrations.notebook_privacy import reading_copy

    settings = config.file_reading_settings()
    if len(content) > settings.input_mb * 1024 * 1024:
        return Extraction(
            status="failed",
            problem="The file exceeds Atlas's parser input limit.",
            failure_kind="retryable",
        )
    if kind == NOTEBOOK:
        content = reading_copy(content)
    asked = {
        "content": base64.b64encode(content).decode(),
        "kind": kind,
        "settings": vars(settings),
    }
    request = json.dumps({**asked, "inside": inside} if inside is not None else asked)
    try:
        result = process_families.run(
            [sys.executable, "-m", "atlas.integrations.file_parse"],
            given=request.encode(),
            timeout=settings.timeout_seconds,
            memory_mb=settings.memory_mb,
        )
        if result.returncode != 0:
            return Extraction(
                status="failed",
                problem="The file parser stopped before finishing.",
                failure_kind="retryable",
            )
        return Extraction.model_validate_json(result.stdout)
    except subprocess.TimeoutExpired:
        return Extraction(
            status="failed",
            problem="The file exceeded Atlas's parsing time limit.",
            failure_kind="retryable",
        )
    except (OSError, ValidationError):
        return Extraction(
            status="failed", problem="Atlas couldn't run the file parser.", failure_kind="retryable"
        )


def attachment(content: bytes, kind: str, name: str) -> tuple[str, str, bytes]:
    """The file named `name` attached inside a saved email file of `kind` (EML or MSG), taken out
    in the disposable parser process: its name, media type and bytes. Raises ValueError for a
    kind that holds no attachments, no file named so (naming the ones it holds), or one the
    parser couldn't take out."""
    if kind not in (EML, MSG, ZIP):
        raise ValueError("Only a saved email file (.eml or .msg) or a zip holds files inside it.")
    result = extract(content, kind, inside=name)
    if result.status == "failed":
        raise ValueError(result.problem)
    return result.inside_name, result.inside_type, base64.b64decode(result.inside)


def text_of(content: bytes, kind: str) -> str:
    """Interactive reading: incomplete text is prominently marked; failure raises ValueError."""
    return interactive_text(extract(content, kind))


def interactive_text(result: Extraction) -> str:
    """An extraction's text as interactive reading gives it, incomplete text prominently marked;
    failure raises ValueError."""
    if result.status == "failed":
        raise ValueError(result.problem)
    if result.status == "incomplete":
        return f"[Incomplete file reading: {result.problem}]\n\n{result.text}"
    return result.text


def renders_pages() -> bool:
    """Whether scanned pages can be rendered here: poppler's pdftoppm is installed, as the
    server's provisioning and CI install it, on the PATH the programs the engine starts get."""
    return shutil.which("pdftoppm", path=paths.PROGRAMS) is not None


def page_picture(content: bytes, page: int) -> bytes:
    """Page `page` (from 1) of a PDF as a JPEG whose long side is the 2048 pixels the model
    takes, rendered by poppler in a disposable process with the reader's limits. Raises
    ValueError, saying why, when it can't be."""
    from atlas import config

    settings = config.file_reading_settings()
    if len(content) > settings.input_mb * 1024 * 1024:
        raise ValueError("The file exceeds Atlas's parser input limit.")
    request = json.dumps(
        {"content": base64.b64encode(content).decode(), "page": page, "settings": vars(settings)}
    )
    try:
        result = process_families.run(
            [sys.executable, "-m", "atlas.integrations.page_render"],
            given=request.encode(),
            # pdftoppm keeps the limit itself; the renderer's own work beside it is quick.
            timeout=settings.timeout_seconds + _RENDER_MARGIN_S,
            memory_mb=settings.memory_mb,
        )
        if result.returncode != 0:
            raise ValueError("The page renderer stopped before finishing.")
        rendered = Rendered.model_validate_json(result.stdout)
    except subprocess.TimeoutExpired as error:
        raise ValueError("Rendering the page exceeded Atlas's time limit.") from error
    except (OSError, ValidationError) as error:
        raise ValueError("Atlas couldn't run the page renderer.") from error
    if rendered.picture is None:
        raise ValueError(rendered.problem or "The page renderer stopped before finishing.")
    return base64.b64decode(rendered.picture)


def pdf_pages(content: bytes) -> list[str]:
    """A PDF's text layer page by page, including empty pages; failure yields no pages."""
    return list(extract(content, PDF).pages)


def ocr_pdf_pages(
    content: bytes, pages: Sequence[int], *, tessdata_dir: Path
) -> dict[int, tuple[str, float]]:
    """Run offline local CPU OCR on the named 1-based PDF pages inside the disposable parser
    subprocess. Returns `{page: (text, mean_confidence)}`, or `{}` on error/timeout so callers
    can fall back to vision reading."""
    if not pages or not (tessdata_dir / "eng.traineddata").is_file():
        return {}
    from atlas import config

    settings = config.file_reading_settings()
    if len(content) > settings.input_mb * 1024 * 1024:
        return {}
    unique_pages = sorted({p for p in pages if p >= 1})
    if not unique_pages:
        return {}
    request = json.dumps(
        {
            "content": base64.b64encode(content).decode(),
            "ocr_pages": unique_pages,
            "tessdata_dir": str(tessdata_dir),
            "settings": vars(settings),
        }
    )
    timeout = max(settings.timeout_seconds, len(unique_pages) * 2.0)
    try:
        result = process_families.run(
            [sys.executable, "-m", "atlas.integrations.file_parse"],
            given=request.encode(),
            timeout=timeout,
            memory_mb=settings.memory_mb,
        )
        if result.returncode != 0:
            return {}
        return OcrPages.model_validate_json(result.stdout).pages
    except (subprocess.TimeoutExpired, OSError, ValidationError):
        return {}


def workbook_sheets(content: bytes) -> list[tuple[str, list[tuple[object, ...]]]]:
    """A modern workbook's cached cell values, as text; no evaluation, failure yields no rows."""
    return [(title, list(rows)) for title, rows in extract(content, XLSX).sheets]


def sheets_as_csv(sheets: Iterable[tuple[str, Iterable[Iterable[object]]]]) -> str:
    """Each sheet as Sheet: <title> and its rows as CSV, separated by a blank line."""
    parts: list[str] = []
    for title, rows in sheets:
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        for row in rows:
            writer.writerow(["" if cell is None else cell for cell in row])
        parts.append(f"Sheet: {title}\n{out.getvalue().rstrip()}")
    return "\n\n".join(parts)
