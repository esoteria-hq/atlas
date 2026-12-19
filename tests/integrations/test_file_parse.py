"""Every file Atlas reads is parsed in a new Python process, so the parser starts light: loading
Atlas's config models (and YAML) took a quarter second on every file."""

import subprocess
import sys

import pytest

from atlas import paths
from atlas.integrations.file_text import DOCX, PDF, extract
from tests.fakes.documents import docx_with, encrypted_pdf_with, pdf_with

_HEAVY = ("atlas.config", "yaml")


def test_the_parser_process_starts_without_configs_models() -> None:
    loaded = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, atlas.integrations.file_parse\n"
            f"print(' '.join(m for m in {_HEAVY!r} if m in sys.modules))",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert loaded.split() == []


def test_a_file_is_read_with_the_configured_limits() -> None:
    assert extract(b"Priya Shah, VP Sales", "text/plain").text == "Priya Shah, VP Sales"


@pytest.mark.parametrize(
    ("kind", "content", "setting", "failure_kind"),
    [
        ("text/plain", b"Priya Shah", "input_mb: 0.000001", "retryable"),
        ("text/plain", b"Priya Shah", "output_mb: 0.000001", "retryable"),
        (DOCX, docx_with("Priya Shah"), "expanded_mb: 0.000001", "retryable"),
        (DOCX, b"malformed Office package", "", "unsupported"),
        (PDF, encrypted_pdf_with("Priya Shah"), "", "unsupported"),
        (PDF, pdf_with(""), "", "unsupported"),
    ],
    ids=["input-limit", "output-limit", "package-limit", "malformed", "encrypted", "scanned"],
)
def test_extraction_classifies_resource_failures_separately_from_unsupported_contents(
    kind: str,
    content: bytes,
    setting: str,
    failure_kind: str,
) -> None:
    if setting:
        paths.config_file().write_text("file_reading:\n  " + setting + "\n")
    result = extract(content, kind)
    assert result.status in {"failed", "incomplete"}
    assert result.failure_kind == failure_kind


def test_pdf_extract_preserves_financial_table_columns_and_bookmarks() -> None:
    import io
    from typing import Any

    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c: Any = canvas.Canvas(buf, pagesize=letter)
    c.bookmarkPage("p1")
    c.addOutlineEntry("ARTICLE 1. FINANCIAL SUMMARY", "p1", level=0)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, 740, "Line Item")
    c.drawRightString(280, 740, "Q1")
    c.drawRightString(380, 740, "Q2")
    c.drawRightString(480, 740, "Total")
    c.setFont("Helvetica", 10)
    c.drawString(50, 720, "Subscription Revenue")
    c.drawRightString(280, 720, "$1,200,000")
    c.drawRightString(380, 720, "$1,450,000")
    c.drawRightString(480, 720, "$2,650,000")
    c.drawString(50, 700, "Restructuring Charge")
    c.drawRightString(380, 700, "($640,000)")
    c.drawRightString(480, 700, "($640,000)")
    c.showPage()
    c.bookmarkPage("p2")
    c.addOutlineEntry("ARTICLE 2. TERMINATION", "p2", level=0)
    c.setFont("Helvetica", 10)
    c.drawString(50, 740, "Either party may terminate with 30 days written notice.")
    c.save()

    result = extract(buf.getvalue(), PDF)
    assert result.status == "complete"
    assert len(result.pages) == 2
    sub_line = next(line for line in result.pages[0].splitlines() if "Subscription Revenue" in line)
    assert "$1,200,000" in sub_line and "$1,450,000" in sub_line and "$2,650,000" in sub_line
    restruct_line = next(
        line for line in result.pages[0].splitlines() if "Restructuring Charge" in line
    )
    assert "($640,000)" in restruct_line
    assert "- ARTICLE 1. FINANCIAL SUMMARY (p. 1)" in result.outline
    assert "- ARTICLE 2. TERMINATION (p. 2)" in result.outline


def test_ocr_pdf_pages_returns_empty_when_tessdata_absent(tmp_path: object) -> None:
    from pathlib import Path

    from atlas.integrations.file_text import ocr_pdf_pages

    assert isinstance(tmp_path, Path)
    assert ocr_pdf_pages(pdf_with(""), [1], tessdata_dir=tmp_path) == {}
