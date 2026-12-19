"""Tests for `.pptx` post-build QA linting, auto-fixing, versioned filenames, and companion PDF."""

from __future__ import annotations

import importlib
import io
from pathlib import Path
from typing import Any

import pytest

from atlas.integrations import file_text, pptx_qa


def _pptx_mod() -> Any:
    return importlib.import_module("pptx")


def _util_mod() -> Any:
    return importlib.import_module("pptx.util")


def _open_prs(raw: bytes | None = None) -> Any:
    mod = _pptx_mod()
    return mod.Presentation(io.BytesIO(raw)) if raw is not None else mod.Presentation()


def _save_bytes(prs: Any) -> bytes:
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _clean_deck_bytes() -> bytes:
    prs = _open_prs()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    title = slide.shapes.title
    assert title is not None
    title.text = "Q4 Operating Plan"
    body = slide.placeholders[1]
    body.text = "Revenue grew 24% year over year.\nMargin expanded 3 points."
    return _save_bytes(prs)


def _overflowing_deck_bytes() -> bytes:
    util = _util_mod()
    prs = _open_prs()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(util.Inches(1), util.Inches(1), util.Inches(4), util.Inches(0.8))
    tf = box.text_frame
    tf.word_wrap = False
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = (
        "This is a deliberately very long paragraph of presentation copy that will "
        "definitely overflow a tiny four inch by zero point eight inch text box at "
        "thirty six point font size unless shrunk."
    )
    run.font.size = util.Pt(36)
    return _save_bytes(prs)


def _excessive_breaks_deck_bytes() -> bytes:
    util = _util_mod()
    prs = _open_prs()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(util.Inches(1), util.Inches(1), util.Inches(7), util.Inches(4))
    box.text_frame.text = "First point\n\n\n\nSecond point\n\n\n"
    return _save_bytes(prs)


def _overlapping_decorative_deck_bytes() -> bytes:
    util = _util_mod()
    shapes_enum: Any = importlib.import_module("pptx.enum.shapes")
    color_mod: Any = importlib.import_module("pptx.dml.color")
    prs = _open_prs()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    text_box = slide.shapes.add_textbox(
        util.Inches(1), util.Inches(1), util.Inches(5), util.Inches(1.5)
    )
    text_box.text_frame.text = "Key Executive Summary"
    accent = slide.shapes.add_shape(
        shapes_enum.MSO_SHAPE.RECTANGLE,
        util.Inches(1.5),
        util.Inches(1.2),
        util.Inches(2.0),
        util.Inches(0.5),
    )
    accent.fill.solid()
    accent.fill.fore_color.rgb = color_mod.RGBColor(0x0B, 0x57, 0xD0)
    return _save_bytes(prs)


def _margin_collision_deck_bytes() -> bytes:
    util = _util_mod()
    prs = _open_prs()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    off_slide = slide.shapes.add_textbox(
        util.Inches(8.5), util.Inches(6.8), util.Inches(3.0), util.Inches(1.2)
    )
    off_slide.text_frame.text = "Spilling past right and bottom edges"
    return _save_bytes(prs)


def _empty_placeholder_deck_bytes() -> bytes:
    prs = _open_prs()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    title = slide.shapes.title
    assert title is not None
    title.text = "Headline Only"
    return _save_bytes(prs)


def test_clean_deck_passes_qa_with_no_fixes() -> None:
    report = pptx_qa.lint_pptx(_clean_deck_bytes())
    assert report.passed is True
    assert report.issues_found == ()
    assert report.fixes_applied == ()
    assert report.remaining_issues == ()


def test_overflowing_text_is_detected_and_shrunk_to_fit() -> None:
    util = _util_mod()
    raw = _overflowing_deck_bytes()
    initial = pptx_qa.lint_pptx(raw)
    assert initial.passed is False
    assert any(issue.kind == "text_overflow" for issue in initial.issues_found)

    fixed_bytes, report = pptx_qa.lint_and_fix_pptx_bytes(raw)
    assert any(fix.kind == "text_overflow" for fix in report.fixes_applied)
    assert report.passed is True
    assert report.remaining_issues == ()

    prs = _open_prs(fixed_bytes)
    box = prs.slides[0].shapes[0]
    assert box.text_frame.word_wrap is True
    font_size = box.text_frame.paragraphs[0].runs[0].font.size
    assert font_size is not None
    assert font_size < util.Pt(36)
    assert font_size >= util.Pt(10)


def test_extreme_overflow_stops_at_readable_font_floor_and_reports_remaining() -> None:
    util = _util_mod()
    prs = _open_prs()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tiny = slide.shapes.add_textbox(
        util.Inches(1), util.Inches(1), util.Inches(1.2), util.Inches(0.25)
    )
    run = tiny.text_frame.paragraphs[0].add_run()
    run.text = " ".join(["UnfitText"] * 80)
    run.font.size = util.Pt(20)

    fixed_bytes, report = pptx_qa.lint_and_fix_pptx_bytes(_save_bytes(prs))
    assert any(fix.kind == "text_overflow" for fix in report.fixes_applied)
    assert report.passed is False
    assert any(issue.kind == "text_overflow" for issue in report.remaining_issues)

    reloaded = _open_prs(fixed_bytes)
    size = reloaded.slides[0].shapes[0].text_frame.paragraphs[0].runs[0].font.size
    assert size is not None
    assert size >= util.Pt(10)


def test_excessive_line_breaks_are_normalized() -> None:
    raw = _excessive_breaks_deck_bytes()
    fixed_bytes, report = pptx_qa.lint_and_fix_pptx_bytes(raw)
    assert any(issue.kind == "excessive_breaks" for issue in report.issues_found)
    assert any(fix.kind == "excessive_breaks" for fix in report.fixes_applied)
    assert report.passed is True

    reloaded = _open_prs(fixed_bytes)
    texts = [p.text for p in reloaded.slides[0].shapes[0].text_frame.paragraphs]
    assert texts == ["First point", "Second point"]


def test_overlapping_decorative_shape_is_nudged_clear_of_text() -> None:
    raw = _overlapping_decorative_deck_bytes()
    initial = pptx_qa.lint_pptx(raw)
    assert any(issue.kind == "shape_overlap" for issue in initial.issues_found)

    fixed_bytes, report = pptx_qa.lint_and_fix_pptx_bytes(raw)
    assert any(fix.kind == "shape_overlap" for fix in report.fixes_applied)
    assert report.passed is True
    assert report.remaining_issues == ()

    reloaded = _open_prs(fixed_bytes)
    text_box, accent = reloaded.slides[0].shapes[0], reloaded.slides[0].shapes[1]
    assert accent.top >= text_box.top + text_box.height or (
        accent.top + accent.height <= text_box.top
    )


def test_margin_collision_is_clamped_inside_slide_bounds() -> None:
    raw = _margin_collision_deck_bytes()
    fixed_bytes, report = pptx_qa.lint_and_fix_pptx_bytes(raw)
    assert any(issue.kind == "margin_collision" for issue in report.issues_found)
    assert any(fix.kind == "margin_collision" for fix in report.fixes_applied)
    assert report.passed is True

    reloaded = _open_prs(fixed_bytes)
    box = reloaded.slides[0].shapes[0]
    assert reloaded.slide_width is not None and reloaded.slide_height is not None
    assert box.left >= 0
    assert box.top >= 0
    assert box.left + box.width <= reloaded.slide_width
    assert box.top + box.height <= reloaded.slide_height


def test_empty_placeholder_is_detected_and_removed() -> None:
    raw = _empty_placeholder_deck_bytes()
    initial = pptx_qa.lint_pptx(raw)
    assert any(issue.kind == "empty_placeholder" for issue in initial.issues_found)

    fixed_bytes, report = pptx_qa.lint_and_fix_pptx_bytes(raw)
    assert any(fix.kind == "empty_placeholder" for fix in report.fixes_applied)
    assert report.passed is True

    reloaded = _open_prs(fixed_bytes)
    assert len(reloaded.slides[0].shapes) == 1
    assert reloaded.slides[0].shapes[0].text_frame.text == "Headline Only"


def test_unreplaced_mustache_placeholder_is_flagged_without_deleting_text() -> None:
    prs = _open_prs()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "{{CLIENT_NAME}} Q4 Review"
    slide.placeholders[1].text = "Summary body"

    fixed_bytes, report = pptx_qa.lint_and_fix_pptx_bytes(_save_bytes(prs))
    assert report.passed is False
    assert any(issue.kind == "empty_placeholder" for issue in report.remaining_issues)
    reloaded = _open_prs(fixed_bytes)
    assert "{{CLIENT_NAME}}" in reloaded.slides[0].shapes.title.text


def test_lint_and_fix_pptx_file_roundtrip(tmp_path: Path) -> None:
    deck_path = tmp_path / "draft.pptx"
    deck_path.write_bytes(_empty_placeholder_deck_bytes())

    report = pptx_qa.lint_and_fix_pptx(deck_path)
    assert report.passed is True
    assert any(fix.kind == "empty_placeholder" for fix in report.fixes_applied)
    assert pptx_qa.lint_pptx(deck_path).passed is True


@pytest.mark.parametrize(
    ("name", "existing", "expected"),
    [
        ("Deck.pptx", (), "Deck.pptx"),
        ("Deck.pptx", ("Deck.pptx",), "Deck-v2.pptx"),
        ("Deck.pptx", ("Deck.pptx", "Deck-v2.pptx"), "Deck-v3.pptx"),
        ("Deck.pptx", ("deck.pptx", "DECK-V2.PPTX"), "Deck-v3.pptx"),
        ("Deck-v2.pptx", ("Deck-v2.pptx",), "Deck-v3.pptx"),
        ("Deck-v2.pptx", (), "Deck-v2.pptx"),
        ("Q4.Review.pptx", ("Q4.Review.pptx",), "Q4.Review-v2.pptx"),
        ("Summary", ("Summary", "Summary-v2"), "Summary-v3"),
    ],
)
def test_versioned_filename_avoids_collisions_cleanly(
    name: str, existing: tuple[str, ...], expected: str
) -> None:
    assert pptx_qa.versioned_filename(name, existing) == expected


def test_export_companion_pdf_returns_none_when_libreoffice_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck_path = tmp_path / "BoardDeck.pptx"
    deck_path.write_bytes(_clean_deck_bytes())

    def _no_which(_cmd: str) -> str | None:
        return None

    monkeypatch.setattr(pptx_qa.shutil, "which", _no_which)
    monkeypatch.setattr(pptx_qa, "_MAC_SOFFICE", tmp_path / "missing-soffice")

    result = pptx_qa.export_companion_pdf(deck_path)
    assert result is None
    assert not (tmp_path / "BoardDeck.pdf").exists()


@pytest.mark.skipif(file_text.office_program() is None, reason="needs LibreOffice")
def test_export_companion_pdf_produces_matching_pdf_when_libreoffice_present(
    tmp_path: Path,
) -> None:
    deck_path = tmp_path / "BoardDeck.pptx"
    deck_path.write_bytes(_clean_deck_bytes())

    pdf_path = pptx_qa.export_companion_pdf(deck_path)
    assert pdf_path is not None
    assert pdf_path == tmp_path / "BoardDeck.pdf"
    assert pdf_path.is_file()
    assert pdf_path.read_bytes().startswith(b"%PDF")
