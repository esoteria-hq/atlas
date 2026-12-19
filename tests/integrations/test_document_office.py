"""LibreOffice conversions start from a profile already through its first start, never one that
anyone else could have changed, and always with macros at the highest security."""

import importlib
import io
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from atlas.integrations import document_office, file_text

_NEEDS_LIBREOFFICE = pytest.mark.skipif(
    file_text.office_program() is None, reason="needs LibreOffice"
)


@pytest.fixture
def temporary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "tmp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(folder))
    return folder


def _converted(tmp_path: Path, name: str) -> Path:
    source = tmp_path / f"{name}.txt"
    source.write_text("Acme renews 40 seats.\n")
    root = tmp_path / name
    root.mkdir()
    return document_office.convert(source, "pdf", root, office=file_text.office_program())


@_NEEDS_LIBREOFFICE
def test_each_conversion_copies_one_started_profile_with_macros_at_the_highest_security(
    tmp_path: Path, temporary: Path
) -> None:
    first = _converted(tmp_path, "first")
    second = _converted(tmp_path, "second")

    assert first.read_bytes().startswith(b"%PDF") and second.read_bytes().startswith(b"%PDF")
    (kept,) = temporary.glob("atlas-office-profile-*")
    # Windows keeps no mode bits; its temporary folder is closed to other users instead.
    assert sys.platform == "win32" or kept.stat().st_mode & 0o077 == 0
    for converted in (first, second):
        settings = (converted.parent / "profile/user/registrymodifications.xcu").read_text()
        assert 'oor:name="MacroSecurityLevel"' in settings and "<value>3</value>" in settings


@_NEEDS_LIBREOFFICE
@pytest.mark.skipif(
    sys.platform == "win32", reason="each Windows user's temporary folder is closed to the others"
)
def test_a_kept_profile_anyone_else_can_change_is_never_copied(
    tmp_path: Path, temporary: Path
) -> None:
    _converted(tmp_path, "first")
    (kept,) = temporary.glob("atlas-office-profile-*")
    (kept / "planted").write_text("set by someone else")
    kept.chmod(0o777)

    converted = _converted(tmp_path, "second")

    assert converted.read_bytes().startswith(b"%PDF")
    assert not (converted.parent / "profile/planted").exists()


def _closed_to_us(folder: Path) -> None:
    if sys.platform == "win32":
        subprocess.run(
            ["icacls", str(folder), "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F"],
            check=True,
            capture_output=True,
        )
    else:
        folder.chmod(0)


def _open_to_us(folder: Path) -> None:
    if sys.platform == "win32":
        subprocess.run(["icacls", str(folder), "/reset"], check=True, capture_output=True)
    else:
        folder.chmod(0o700)


@_NEEDS_LIBREOFFICE
def test_a_kept_profile_this_user_cant_read_is_passed_over_and_the_file_still_converts(
    tmp_path: Path, temporary: Path
) -> None:
    _converted(tmp_path, "first")
    (kept,) = temporary.glob("atlas-office-profile-*")
    _closed_to_us(kept)
    try:
        converted = _converted(tmp_path, "second")
    finally:
        _open_to_us(kept)

    assert converted.read_bytes().startswith(b"%PDF")


def _sample_pptx_with_empty_placeholder() -> bytes:
    pptx_mod: Any = importlib.import_module("pptx")
    prs = pptx_mod.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Board Update"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_write_pptx_deck_auto_fixes_and_versions_filenames(tmp_path: Path) -> None:
    raw = _sample_pptx_with_empty_placeholder()

    first = document_office.write_pptx_deck(raw, tmp_path, "BoardDeck.pptx")
    assert first.pptx_path == tmp_path / "BoardDeck.pptx"
    assert first.pdf_path is None
    assert first.qa_report.passed is True
    assert any(fix.kind == "empty_placeholder" for fix in first.qa_report.fixes_applied)

    second = document_office.write_pptx_deck(raw, tmp_path, "BoardDeck.pptx")
    assert second.pptx_path == tmp_path / "BoardDeck-v2.pptx"
    assert second.qa_report.passed is True

    third = document_office.write_pptx_deck(
        raw,
        tmp_path,
        "BoardDeck.pptx",
        options=document_office.PptxWriteOptions(auto_fix=False),
    )
    assert third.pptx_path == tmp_path / "BoardDeck-v3.pptx"
    assert third.qa_report.passed is False
    assert third.qa_report.fixes_applied == ()


@_NEEDS_LIBREOFFICE
def test_write_pptx_deck_exports_companion_pdf_when_requested(tmp_path: Path) -> None:
    raw = _sample_pptx_with_empty_placeholder()
    result = document_office.write_pptx_deck(
        raw,
        tmp_path,
        "Quarterly.pptx",
        options=document_office.PptxWriteOptions(
            auto_fix=True,
            companion_pdf=True,
            office=file_text.office_program(),
        ),
    )
    assert result.pptx_path == tmp_path / "Quarterly.pptx"
    assert result.pdf_path == tmp_path / "Quarterly.pdf"
    assert result.pdf_path is not None and result.pdf_path.read_bytes().startswith(b"%PDF")
