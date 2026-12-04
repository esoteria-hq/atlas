"""Disposable local document parsing, invoked only by integrations.file_text's bytes reader."""

import base64
import contextlib
import errno
import io
import json
import sys
import zipfile
from datetime import date, datetime, time
from typing import Any, Literal

from atlas.file_limits import FileReadingSettings
from atlas.integrations import plain_formats
from atlas.integrations.file_text import (
    DOCX,
    EML,
    HTML,
    ICS,
    IWORK,
    MSG,
    NO_PREVIEW,
    NOTEBOOK,
    OPEN_DOCUMENTS,
    PDF,
    PPTX,
    RTF,
    VCF,
    XLS,
    XLSX,
    ZIP,
    Extraction,
    sheets_as_csv,
)

_MB = 1024 * 1024
# Fewer characters than this of a page's own, beside a picture, are a scanner's or fax's stamp:
# a page number ("Page 3 of 7"), a date and time ("10/06/2026 09:14").
_STAMPED_BELOW = 16


class ResourceLimitError(ValueError):
    """A parser limit may be raised without changing the source file."""


def validate_package(
    content: bytes, settings: FileReadingSettings, *, what: str = "The Office package"
) -> None:
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        members = package.infolist()
        if len(members) > settings.package_entries:
            raise ResourceLimitError(f"{what} exceeds Atlas's entry limit.")
        if any(member.flag_bits & 1 for member in members):
            raise ValueError(f"Atlas can't read encrypted files: {what.lower()} is.")
        if any(member.file_size > settings.member_mb * _MB for member in members):
            raise ResourceLimitError(f"{what} exceeds Atlas's expanded member limit.")
        if sum(member.file_size for member in members) > settings.expanded_mb * _MB:
            raise ResourceLimitError(f"{what} exceeds Atlas's expanded size limit.")


def _parse(content: bytes, kind: str, settings: FileReadingSettings) -> Extraction:
    if kind in (DOCX, PPTX, XLSX, *OPEN_DOCUMENTS, *IWORK):
        validate_package(content, settings)
    if kind == ZIP:
        validate_package(content, settings, what="The archive")
        return Extraction(text=plain_formats.zip_listing(content, "The zip"))
    if kind in OPEN_DOCUMENTS:
        return Extraction(text=plain_formats.odf_text(content))
    if kind in IWORK:
        return _iwork(content, settings)
    if kind == RTF:
        return Extraction(text=plain_formats.rtf_text(content))
    if kind == ICS:
        return Extraction(text=plain_formats.calendar_text(content))
    if kind == VCF:
        return Extraction(text=plain_formats.contacts_text(content))
    if kind in (DOCX, PPTX):
        return _office(content, kind)
    if kind == PDF:
        import pypdf

        reader = pypdf.PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise ValueError("Atlas can't read encrypted PDFs.")
        pages = tuple(page.extract_text() or "" for page in reader.pages)
        missing = [str(n) for n, text in enumerate(pages, 1) if not text.strip()]
        scanned = tuple(
            n
            for n, (page, text) in enumerate(zip(reader.pages, pages, strict=True), 1)
            if _scanned(page, text)
        )
        return Extraction(
            text="\n\n".join(pages).strip(),
            pages=pages,
            scanned=scanned,
            status="incomplete" if missing else "complete",
            problem=_unread(missing) if missing else None,
            failure_kind="unsupported" if missing else None,
        )
    if kind in (XLSX, XLS):
        return _spreadsheet(content, kind)
    if kind == NOTEBOOK:
        from atlas.integrations.notebook_text import notebook_text

        return Extraction(text=notebook_text(content))
    if kind in (EML, MSG):
        from atlas.integrations.email_file_text import eml_text, msg_text

        return Extraction(text=(eml_text if kind == EML else msg_text)(content))
    text = content.decode("utf-8", "replace")
    if kind == HTML:
        from atlas.integrations.mail_text import html_to_text

        text = html_to_text(text)
    return Extraction(text=text)


def _iwork(content: bytes, settings: FileReadingSettings) -> Extraction:
    """An iWork file read by the PDF preview it carries; one with none only LibreOffice opens."""
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        names = package.namelist()
        preview = next((n for n in names if n.lower() == "quicklook/preview.pdf"), None)
        if preview is None:
            raise ValueError(NO_PREVIEW)
        return _parse(package.read(preview), PDF, settings)


def _taken_out(content: bytes, kind: str, name: str, settings: FileReadingSettings) -> Extraction:
    """The file named `name` inside a saved email file or a zip, whole, as base64."""
    if kind == ZIP:
        validate_package(content, settings, what="The archive")
        with zipfile.ZipFile(io.BytesIO(content)) as package:
            files = [m.filename for m in package.infolist() if not m.is_dir()]
            if name not in files:
                raise ValueError(f"The zip holds no {name}; it holds {', '.join(files[:20])}.")
            data = package.read(name)
        import mimetypes

        media_type = mimetypes.guess_type(name, strict=False)[0] or "application/octet-stream"
        return Extraction(
            inside_name=name, inside_type=media_type, inside=base64.b64encode(data).decode()
        )
    from atlas.integrations.email_file_text import eml_attachment, msg_attachment

    found, media_type, data = (eml_attachment if kind == EML else msg_attachment)(content, name)
    if len(data) > settings.input_mb * _MB:
        raise ResourceLimitError(f"{found} is bigger than Atlas reads.")
    return Extraction(
        inside_name=found, inside_type=media_type, inside=base64.b64encode(data).decode()
    )


def _unread(missing: list[str]) -> str:
    """Why a PDF's reading is incomplete: its pages with no text are scanned, and only the tools
    that read a file look at them (`tools.file_words`)."""
    named = f"page {missing[0]} is" if len(missing) == 1 else f"pages {', '.join(missing)} are"
    them = "it" if len(missing) == 1 else "them"
    return (
        f"PDF {named} scanned: ReadMessageFile, Read or ReadConnectedFile reads {them} by looking."
    )


def _scanned(page: Any, text: str) -> bool:
    """Whether a PDF page is scanned: no text of its own, or so little beside a picture that
    the scanner or fax only stamped a page number or a date on it. A short page with no picture
    (a title page, "Agenda") keeps its own text."""
    characters = len("".join(text.split()))
    if characters == 0:
        return True
    if characters >= _STAMPED_BELOW:
        return False
    try:
        return len(page.images) > 0
    except Exception:  # noqa: BLE001 - a malformed picture leaves the page its own text
        return False


def _office(content: bytes, kind: str) -> Extraction:
    try:
        from markitdown import StreamInfo
        from markitdown.converters import DocxConverter, PptxConverter

        converter = DocxConverter() if kind == DOCX else PptxConverter()
        result = converter.convert(
            io.BytesIO(content), StreamInfo(extension=".docx" if kind == DOCX else ".pptx")
        )
        text = result.text_content.strip()
        if "[unsupported chart]" in text:
            return Extraction(
                text=text,
                status="incomplete",
                problem="A slide chart couldn't be read.",
                failure_kind="unsupported",
            )
        return Extraction(text=text)
    except Exception:  # noqa: BLE001 - a converter's failure may still leave useful fallback words
        text = _fallback(content, kind)
        return Extraction(
            text=text,
            status="incomplete",
            problem="Office conversion failed; fallback text may omit tables and other content.",
            failure_kind="retryable",
        )


def _fallback(content: bytes, kind: str) -> str:
    if kind == DOCX:
        import docx

        return "\n".join(p.text for p in docx.Document(io.BytesIO(content)).paragraphs)
    import pptx
    from pptx.shapes.autoshape import Shape

    return "\n\n".join(
        "\n".join(
            shape.text
            for shape in slide.shapes
            if isinstance(shape, Shape) and shape.has_text_frame
        )
        for slide in pptx.Presentation(io.BytesIO(content)).slides
    )


def _spreadsheet(content: bytes, kind: str) -> Extraction:
    sheets: list[tuple[str, tuple[tuple[str, ...], ...]]] = []
    missing_cache = False
    if kind == XLS:
        import xlrd

        book = xlrd.open_workbook(file_contents=content, on_demand=True)
        try:
            for n in range(book.nsheets):
                sheet = book.sheet_by_index(n)
                read = tuple(
                    tuple(_old_cell(cell, book.datemode) for cell in sheet.row(r))
                    for r in range(sheet.nrows)
                )
                sheets.append((sheet.name, read))
                book.unload_sheet(n)
        finally:
            book.release_resources()
    else:
        import openpyxl

        values = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        formulas = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        try:
            for sheet, source in zip(values.worksheets, formulas.worksheets, strict=True):
                rows: list[tuple[str, ...]] = []
                for row, original in zip(sheet.iter_rows(), source.iter_rows(), strict=True):
                    cells: list[str] = []
                    for cell, formula in zip(row, original, strict=True):
                        if formula.data_type == "f" and cell.value is None:
                            cells.append("[formula value unavailable]")
                            missing_cache = True
                        else:
                            cells.append(
                                _shown(cell.value, percent="%" in (cell.number_format or ""))
                            )
                    rows.append(tuple(cells))
                sheets.append((sheet.title, tuple(rows)))
        finally:
            values.close()
            formulas.close()
    problem = (
        "Some formulas have no cached value; Atlas hasn't evaluated them."
        if missing_cache
        else None
    )
    return Extraction(
        text=sheets_as_csv(sheets),
        sheets=tuple(sheets),
        status="incomplete" if missing_cache else "complete",
        problem=problem,
        failure_kind="unsupported" if missing_cache else None,
    )


def _shown(value: object, *, percent: bool = False) -> str:
    """A cell's value as the sheet shows it: a date without a midnight time, a whole number
    without `.0`, a percentage-formatted number as a percentage."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time() else f"{value:%Y-%m-%d %H:%M}"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, int | float) and percent:
        return f"{value * 100:g}%"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _old_cell(cell: Any, datemode: Literal[0, 1]) -> str:
    """An old Excel (.xls) cell as the sheet shows it; xlrd keeps dates as day numbers."""
    import xlrd

    if cell.ctype == xlrd.XL_CELL_DATE:
        return _shown(xlrd.xldate_as_datetime(cell.value, datemode))
    if cell.ctype == xlrd.XL_CELL_BOOLEAN:
        return _shown(bool(cell.value))
    return _shown(cell.value)


def _out_of_memory(error: Exception) -> bool:
    """Whether the cap stopped the reading: Python raises MemoryError, or ENOMEM where the cap
    stops a call into the system (an import listing a package's folder)."""
    return isinstance(error, (ResourceLimitError, MemoryError, ImportError)) or (
        isinstance(error, OSError) and error.errno == errno.ENOMEM
    )


def _main() -> None:
    request = json.loads(sys.stdin.buffer.read())
    settings = FileReadingSettings(**request["settings"])
    if sys.platform == "linux":
        import resource

        memory = int(settings.memory_mb * _MB)
        resource.setrlimit(resource.RLIMIT_DATA, (memory, memory))
    try:
        with contextlib.redirect_stdout(sys.stderr):
            content = base64.b64decode(request["content"], validate=True)
            inside = request.get("inside")
            result = (
                _parse(content, request["kind"], settings)
                if inside is None
                else _taken_out(content, request["kind"], inside, settings)
            )
        # Fields left empty are left out, so a field a kind never fills costs nothing.
        encoded = result.model_dump_json(exclude_defaults=True).encode()
        # A file taken out comes back whole as base64, up to what Atlas reads at all.
        most = settings.input_mb * 4 / 3 if inside is not None else settings.output_mb
        if len(encoded) > most * _MB:
            result = Extraction(
                status="failed",
                problem="The extracted content exceeds Atlas's output limit.",
                failure_kind="retryable",
            )
    except Exception as error:  # noqa: BLE001 - parsing an untrusted file fails only this file
        detail = str(error)[:240] if isinstance(error, ValueError) else type(error).__name__
        result = Extraction(
            status="failed",
            problem=f"Atlas couldn't read this file: {detail}",
            failure_kind="retryable" if _out_of_memory(error) else "unsupported",
        )
    sys.stdout.write(result.model_dump_json(exclude_defaults=True))


if __name__ == "__main__":
    _main()
