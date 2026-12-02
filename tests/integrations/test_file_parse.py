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
