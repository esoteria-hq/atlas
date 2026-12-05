"""Disposable document worker: validated bytes in, independently checked bytes out."""

import base64
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from atlas.document_models import DocumentSpec, Generated, Slide, Verification
from atlas.file_limits import FileReadingSettings
from atlas.integrations import document_modern, document_office, document_pdf, document_workbook
from atlas.integrations.file_parse import validate_package

TEXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".html", ".xml"}


def build(
    spec: DocumentSpec, source: bytes, root: Path, pictures: Mapping[int, bytes] | None = None
) -> bytes:
    """The file `spec` asks for, started from `source`; `pictures` holds each slide's picture's
    bytes by the slide's place."""
    suffix = Path(spec.name).suffix.lower()
    legacy = {".doc": ".docx", ".xls": ".xlsx", ".ppt": ".pptx"}
    source_suffix = Path((spec.source or {}).get("name", "")).suffix.lower()
    if source and (spec.mode == "convert" or source_suffix in legacy):
        original = root / ("original" + source_suffix)
        original.write_bytes(source)
        target = legacy.get(suffix, suffix) if spec.mode != "convert" else suffix
        converted = document_office.convert(original, target.lstrip("."), root).read_bytes()
        if spec.mode == "convert":
            return converted
        source = converted
    if suffix in legacy:
        modern = legacy[suffix]
        content = build(spec.model_copy(update={"name": "modern" + modern}), source, root, pictures)
        original = root / ("modern" + modern)
        original.write_bytes(content)
        return document_office.convert(original, suffix.lstrip("."), root).read_bytes()
    if suffix == ".pdf":
        if source:
            from pypdf import PdfReader, PdfWriter

            if spec.replacements:
                raise ValueError(
                    "A PDF's text can't be replaced in place. Create it again with the changed "
                    "text under the same name: it becomes that file's newest version."
                )
            writer = PdfWriter()
            writer.append(PdfReader(io.BytesIO(source)))
            if spec.blocks or spec.content or spec.title:
                writer.append(PdfReader(io.BytesIO(document_pdf.pdf(spec))))
            out = io.BytesIO()
            writer.write(out)
            return out.getvalue()
        return document_pdf.pdf(spec)
    if suffix == ".docx":
        return document_modern.word(spec, source)
    if suffix == ".pptx":
        return document_modern.powerpoint(spec, source, pictures)
    if suffix == ".xlsx":
        return document_workbook.workbook(spec, source)
    if suffix in TEXT:
        text = source.decode() if source else spec.content
        for old, new in spec.replacements.items():
            text = text.replace(old, new)
        if source:
            return (text + spec.content).encode()
        return document_pdf.text(spec, suffix)
    raise ValueError("This format needs a prepared creation tool or custom helper.")


def check(spec: DocumentSpec, content: bytes, root: Path, original: bytes = b"") -> Generated:
    suffix = Path(spec.name).suffix.lower()
    if suffix in {".doc", ".xls", ".ppt"}:
        legacy_file = root / ("legacy" + suffix)
        legacy_file.write_bytes(content)
        modern = {".doc": ".docx", ".xls": ".xlsx", ".ppt": ".pptx"}[suffix]
        converted = document_office.convert(legacy_file, modern.lstrip("."), root).read_bytes()
        checked = check(
            spec.model_copy(update={"name": "checked" + modern}), converted, root, original
        )
        checked.content = base64.b64encode(content).decode()
        return checked
    if suffix not in TEXT | {".pdf", ".docx", ".pptx", ".xlsx"}:
        raise ValueError("This document format cannot be verified by the native reader.")
    verification = Verification()
    if spec.mode == "convert":
        verification.content = "unavailable"
        verification.warnings.append(
            "Content was parsed but not compared against expected source content."
        )
    elif spec.mode == "inspect":
        # Nothing was asked of it to compare with: its text still reads back below and its pages
        # are drawn for a look, but no content check is claimed or counted against it.
        verification.content = "not_applicable"
    images: list[str] = []
    preview = b""
    source = root / ("result" + suffix)
    source.write_bytes(content)
    if suffix == ".xlsx":
        calculated = document_workbook.recalculate(source, root, verification)
        if spec.mode == "inspect":
            document_workbook.check_saved(content, calculated, verification)
        else:
            content = calculated
        source.write_bytes(content)
        document_workbook.check(spec, content, verification, original)
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        verification.pages = len(reader.pages)
        words = "\n".join(page.extract_text() for page in reader.pages)
        expected = [
            spec.page_title,
            spec.content,
            *(b.text for b in spec.blocks if b.kind in {"paragraph", "heading"}),
            *(cell for b in spec.blocks for row in b.rows for cell in row),
        ]
        if not _all_written(expected, words):
            raise ValueError("PDF readback did not contain the requested text.")
    elif suffix in {".docx", ".pptx"}:
        words = document_modern.words(content, suffix)
        if suffix == ".pptx":
            # A deck's title is its own property, not slide text.
            words += "\n" + document_modern.deck_title(content)
        expected = [
            spec.page_title,
            spec.content,
            *(b.text for b in spec.blocks),
            *(cell for b in spec.blocks for row in b.rows for cell in row),
            *spec.replacements.values(),
            *(text for s in spec.slides for text in _slide_words(s)),
        ]
        if not _all_written(expected, words):
            raise ValueError("Office readback did not contain the requested text.")
        left = [old for old, new in spec.replacements.items() if _left(old, new, words)]
        if left:
            raise ValueError(
                "Office readback still holds text it was asked to replace, so not every place"
                f" changed: {', '.join(map(repr, left))}. Nothing was published."
            )
    if suffix in {".pdf", ".docx", ".pptx", ".xlsx"}:
        try:
            preview, images = document_office.render(source, root)
            verification.pages = len(images)
            verification.layout = "unavailable"
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            verification.layout = "unavailable"
            verification.warnings.append(str(error))
    elif suffix in TEXT:
        content.decode("utf-8")
        if suffix == ".json":
            json.loads(content)
        elif suffix in {".yaml", ".yml"}:
            import yaml

            yaml.safe_load(content)
        elif suffix == ".xml":
            from defusedxml.ElementTree import fromstring

            fromstring(content)
    return Generated(
        content=base64.b64encode(content).decode(),
        verification=verification,
        images=images,
        preview=base64.b64encode(preview).decode(),
        layouts=document_modern.deck_layouts(content) if suffix == ".pptx" else [],
        slide_text=document_modern.slide_text(content) if suffix == ".pptx" else [],
    )


def _slide_words(slide: Slide) -> list[str]:
    """The words a slide was given that its deck reads back: its title, its placeholders' lines, its
    table's cells and its notes (a chart's words live in the chart, not the slide's text)."""
    return [
        slide.title,
        *slide.body,
        *(text for lines in slide.placeholders for text in lines),
        *(cell for row in slide.table for cell in row),
        slide.notes,
    ]


def _all_written(expected: list[str], words: str) -> bool:
    """Each requested text is in what the file reads back as, wherever lines were broken: a
    page wraps a long link or a table cell mid-word, and a reader puts a space there."""
    read = "".join(words.split())
    return all("".join(text.split()) in read for text in expected if text)


def _left(old: str, new: str, words: str) -> bool:
    """Whether `old` still reads back after it was replaced by `new` everywhere, wherever lines
    were broken; never when `new` itself holds it."""
    squeezed = "".join(old.split())
    return (
        bool(squeezed)
        and squeezed not in "".join(new.split())
        and (squeezed in "".join(words.split()))
    )


def main() -> None:
    try:
        request: dict[str, Any] = json.loads(sys.stdin.buffer.read(150 * 1024 * 1024))
        limits = request["limits"]
        # On Windows the worker's job holds its memory (`process_families`).
        if sys.platform != "win32":
            import resource

            if sys.platform == "linux":
                memory = int(limits["memory_mb"] * 1024 * 1024)
                resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
            resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024 * 1024, 64 * 1024 * 1024))
        spec = DocumentSpec.model_validate(request["spec"])
        source = base64.b64decode(request["source"], validate=True)
        if len(source) > limits["input_mb"] * 1024 * 1024:
            raise ValueError("The source exceeds the document input limit.")
        pictures = {
            int(number): base64.b64decode(each, validate=True)
            for number, each in request.get("pictures", {}).items()
        }
        xlsx_source = False
        if source and zipfile.is_zipfile(io.BytesIO(source)):
            validate_package(source, FileReadingSettings(**limits))
            with zipfile.ZipFile(io.BytesIO(source)) as archive:
                if any(
                    "vbaproject" in n.lower() or "/externallinks/" in n.lower()
                    for n in archive.namelist()
                ):
                    raise ValueError(
                        "Macro or external-link templates need an authorized custom workflow."
                    )
                xlsx_source = "xl/workbook.xml" in archive.namelist()
            if xlsx_source:
                document_workbook.validate_source(source)
        source_kind = Path(
            (spec.source or {}).get("name", spec.name if spec.mode == "inspect" else "")
        ).suffix.lower()
        if (
            source
            and not xlsx_source
            and (
                source_kind in {".xls", ".xlsx", ".xlsb", ".xlsm", ".ods"}
                or (spec.mode == "convert" and Path(spec.name).suffix.lower() in {".xls", ".xlsx"})
            )
        ):
            raise ValueError(
                "Legacy or unsupported spreadsheet sources need an authorized custom workflow "
                "before conversion or inspection; native source formula validation requires XLSX."
            )
        with tempfile.TemporaryDirectory(prefix="atlas-document-") as temporary:
            root = Path(temporary)
            content = source if spec.mode == "inspect" else build(spec, source, root, pictures)
            if len(content) > limits["input_mb"] * 1024 * 1024:
                raise ValueError("The generated file exceeds the size limit.")
            print(check(spec, content, root, source).model_dump_json())
    except Exception as error:  # noqa: BLE001 - the disposable worker reports parser/library failures
        print(json.dumps({"error": str(error) or "Document generation failed."}))


if __name__ == "__main__":
    main()
