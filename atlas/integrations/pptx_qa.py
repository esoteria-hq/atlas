"""Post-build `.pptx` QA linter, bounded auto-fixer, filename versioning, and PDF export."""

from __future__ import annotations

import importlib
import io
import math
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from atlas import process_families

type IssueKind = Literal[
    "text_overflow",
    "excessive_breaks",
    "shape_overlap",
    "margin_collision",
    "empty_placeholder",
]

_EMU_PER_PT = 12700
_EMU_PER_INCH = 914400
_DEFAULT_TITLE_PT = 32.0
_DEFAULT_BODY_PT = 18.0
_MIN_TITLE_PT = 16.0
_MIN_BODY_PT = 10.0
_CHAR_WIDTH_FACTOR = 0.55
_LINE_HEIGHT_FACTOR = 1.25
_OVERFLOW_TOLERANCE = 1.05
_FULL_BLEED_SHARE = 0.90
_OVERLAP_AREA_THRESHOLD = 0.01
_SAFE_MARGIN_EMU = int(0.15 * _EMU_PER_INCH)
_NUDGE_GAP_EMU = int(0.12 * _EMU_PER_INCH)

_CHROME_PLACEHOLDERS = frozenset({"DATE", "FOOTER", "SLIDE_NUMBER", "PICTURE"})
_FOOTER_PLACEHOLDERS = frozenset({"DATE", "FOOTER", "SLIDE_NUMBER"})
_TITLE_PLACEHOLDERS = frozenset({"TITLE", "CENTER_TITLE", "VERTICAL_TITLE"})
_DEFAULT_PROMPTS = frozenset(
    {
        "click to add title",
        "click to add subtitle",
        "click to add text",
        "click to add content",
    }
)
_UNREPLACED_TOKEN = re.compile(r"\{\{[^{}]+\}\}")
_VERSION_SUFFIX = re.compile(r"^(?P<base>.+)-v(?P<num>[1-9]\d*)$", re.IGNORECASE)
_MAC_SOFFICE = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
_MACRO_SECURITY_XCU = (
    '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
    '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
    '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>'
    "</item></oor:items>"
)


@dataclass(frozen=True)
class PptxQaIssue:
    """One structural or visual layout defect detected on a `.pptx` slide."""

    slide_index: int
    shape_name: str
    kind: IssueKind
    detail: str


@dataclass(frozen=True)
class PptxQaFix:
    """One automated repair applied during the `.pptx` QA loop."""

    slide_index: int
    shape_name: str
    kind: IssueKind
    detail: str


@dataclass(frozen=True)
class PptxQaReport:
    """Outcome of a `.pptx` QA inspection and optional auto-fix run."""

    issues_found: tuple[PptxQaIssue, ...]
    fixes_applied: tuple[PptxQaFix, ...]
    remaining_issues: tuple[PptxQaIssue, ...]
    passed: bool
    iterations: int = 1


@dataclass(frozen=True)
class _Box:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def area(self) -> int:
        return max(0, self.width) * max(0, self.height)


def versioned_filename(name: str, existing: Collection[str] = ()) -> str:
    """Return a clean non-colliding versioned filename (`Deck-v2.pptx`, `Deck-v3.pptx`)."""
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Filename must not be empty.")
    taken = {item.lower() for item in existing}
    if cleaned.lower() not in taken:
        return cleaned

    path = Path(cleaned)
    suffix = path.suffix
    stem = path.stem if suffix else cleaned
    match = _VERSION_SUFFIX.match(stem)
    if match:
        base = match.group("base")
        version = int(match.group("num")) + 1
    else:
        base = stem
        version = 2

    candidate = f"{base}-v{version}{suffix}"
    while candidate.lower() in taken:
        version += 1
        candidate = f"{base}-v{version}{suffix}"
    return candidate


def _find_soffice(office: str | None = None) -> str | None:
    if office:
        return office
    if found := shutil.which("soffice") or shutil.which("libreoffice"):
        return found
    if sys.platform == "darwin" and _MAC_SOFFICE.is_file():
        return str(_MAC_SOFFICE)
    return None


def export_companion_pdf(pptx_path: Path, *, office: str | None = None) -> Path | None:
    """Export a matching `<stem>.pdf` beside `pptx_path` via LibreOffice when available.

    Returns the written PDF path on success, or `None` cleanly when LibreOffice is absent or
    headless conversion does not produce a PDF.
    """
    if not pptx_path.is_file():
        return None
    executable = _find_soffice(office)
    if not executable:
        return None
    target_pdf = pptx_path.with_suffix(".pdf")
    try:
        with tempfile.TemporaryDirectory(prefix="atlas-pptx-pdf-") as tmp_dir:
            tmp_root = Path(tmp_dir)
            profile = tmp_root / "profile"
            (profile / "user").mkdir(parents=True)
            (profile / "user" / "registrymodifications.xcu").write_text(
                _MACRO_SECURITY_XCU, encoding="utf-8"
            )
            result = process_families.run(
                [
                    executable,
                    "-env:UserInstallation=" + profile.as_uri(),
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(tmp_root),
                    str(pptx_path),
                ],
                timeout=40,
            )
            produced = tmp_root / f"{pptx_path.stem}.pdf"
            if result.returncode != 0 or not produced.is_file():
                return None
            shutil.copyfile(produced, target_pdf)
    except (OSError, subprocess.SubprocessError):
        return None
    return target_pdf if target_pdf.is_file() else None


def lint_pptx(source: bytes | Path) -> PptxQaReport:
    """Inspect a `.pptx` deck without modifying it and return a typed QA report."""
    presentation = _load_presentation(source)
    issues = tuple(_scan_presentation(presentation))
    return PptxQaReport(
        issues_found=issues,
        fixes_applied=(),
        remaining_issues=issues,
        passed=not issues,
        iterations=1,
    )


def lint_and_fix_pptx_bytes(content: bytes, *, max_passes: int = 6) -> tuple[bytes, PptxQaReport]:
    """Run the bounded QA lint-and-repair loop on `.pptx` bytes."""
    if max_passes < 1:
        raise ValueError("max_passes must be at least 1.")
    presentation = _load_presentation(content)
    initial_issues = tuple(_scan_presentation(presentation))
    all_fixes: list[PptxQaFix] = []
    iterations = 0
    remaining = initial_issues

    for step in range(1, max_passes + 1):
        iterations = step
        if not remaining:
            break
        fixes = _repair_presentation(presentation)
        if not fixes:
            break
        all_fixes.extend(fixes)
        remaining = tuple(_scan_presentation(presentation))

    out = io.BytesIO()
    presentation.save(out)
    report = PptxQaReport(
        issues_found=initial_issues,
        fixes_applied=tuple(all_fixes),
        remaining_issues=remaining,
        passed=not remaining,
        iterations=iterations,
    )
    return out.getvalue(), report


def lint_and_fix_pptx(
    pptx_path: Path,
    *,
    output_path: Path | None = None,
    max_passes: int = 6,
) -> PptxQaReport:
    """Run the bounded QA lint-and-repair loop on a `.pptx` file and save the repaired deck."""
    fixed_bytes, report = lint_and_fix_pptx_bytes(pptx_path.read_bytes(), max_passes=max_passes)
    destination = output_path or pptx_path
    destination.write_bytes(fixed_bytes)
    return report


def _load_presentation(source: bytes | Path) -> Any:
    pptx_mod: Any = importlib.import_module("pptx")
    if isinstance(source, Path):
        return pptx_mod.Presentation(str(source))
    return pptx_mod.Presentation(io.BytesIO(source))


def _shape_box(shape: Any) -> _Box | None:
    left = getattr(shape, "left", None)
    top = getattr(shape, "top", None)
    width = getattr(shape, "width", None)
    height = getattr(shape, "height", None)
    if left is None or top is None or width is None or height is None:
        return None
    return _Box(int(left), int(top), int(width), int(height))


def _placeholder_type_name(shape: Any) -> str:
    if not getattr(shape, "is_placeholder", False):
        return ""
    fmt = getattr(shape, "placeholder_format", None)
    ph_type = getattr(fmt, "type", None)
    return str(getattr(ph_type, "name", "") or "")


def _is_full_bleed(box: _Box, slide_w: int, slide_h: int) -> bool:
    return box.width >= slide_w * _FULL_BLEED_SHARE and box.height >= slide_h * _FULL_BLEED_SHARE


def _has_text(shape: Any) -> bool:
    return bool(getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip())


def _is_decorative(shape: Any) -> bool:
    if getattr(shape, "is_placeholder", False):
        return False
    if getattr(shape, "has_table", False) or getattr(shape, "has_chart", False):
        return False
    return not _has_text(shape)


def _is_title_shape(shape: Any) -> bool:
    if _placeholder_type_name(shape) in _TITLE_PLACEHOLDERS:
        return True
    return "title" in str(getattr(shape, "name", "")).lower()


def _effective_font_pt(shape: Any) -> float:
    sizes = [
        float(paragraph.font.size) / _EMU_PER_PT
        for paragraph in shape.text_frame.paragraphs
        if paragraph.font.size is not None
    ]
    sizes.extend(
        float(run.font.size) / _EMU_PER_PT
        for paragraph in shape.text_frame.paragraphs
        for run in paragraph.runs
        if run.font.size is not None
    )
    if sizes:
        return max(sizes)
    return _DEFAULT_TITLE_PT if _is_title_shape(shape) else _DEFAULT_BODY_PT


def _estimate_text_metrics(shape: Any) -> tuple[float, float, float]:
    """Return `(estimated_height_pt, available_height_pt, font_pt)` for a text shape."""
    box = _shape_box(shape)
    if box is None or box.width <= 0 or box.height <= 0:
        return 0.0, 0.0, _DEFAULT_BODY_PT
    tf = shape.text_frame
    margin_l = int(tf.margin_left or int(0.1 * _EMU_PER_INCH))
    margin_r = int(tf.margin_right or int(0.1 * _EMU_PER_INCH))
    margin_t = int(tf.margin_top or int(0.05 * _EMU_PER_INCH))
    margin_b = int(tf.margin_bottom or int(0.05 * _EMU_PER_INCH))
    avail_w_pt = max(12.0, (box.width - margin_l - margin_r) / _EMU_PER_PT)
    avail_h_pt = max(8.0, (box.height - margin_t - margin_b) / _EMU_PER_PT)
    font_pt = _effective_font_pt(shape)
    chars_per_line = max(1, int(avail_w_pt / max(1.0, font_pt * _CHAR_WIDTH_FACTOR)))

    total_lines = 0
    for paragraph in tf.paragraphs:
        raw_text = paragraph.text
        if not raw_text:
            total_lines += 1
            continue
        for segment in re.split(r"[\n\x0b]+", raw_text):
            total_lines += max(1, math.ceil(len(segment) / chars_per_line))
    est_h_pt = total_lines * font_pt * _LINE_HEIGHT_FACTOR
    return est_h_pt, avail_h_pt, font_pt


def _has_excessive_breaks(shape: Any) -> bool:
    if not getattr(shape, "has_text_frame", False):
        return False
    paragraphs = list(shape.text_frame.paragraphs)
    if not paragraphs:
        return False
    if any("\x0b" in run.text or "\n\n" in run.text for p in paragraphs for run in p.runs):
        return True
    empties = [not p.text.strip() for p in paragraphs]
    if len(paragraphs) <= 1 or all(empties):
        return False
    return (
        empties[0]
        or empties[-1]
        or any(empties[idx] and empties[idx + 1] for idx in range(len(empties) - 1))
    )


def _check_placeholder(slide_idx: int, shape: Any) -> PptxQaIssue | None:
    if not getattr(shape, "is_placeholder", False):
        return None
    if _placeholder_type_name(shape) in _CHROME_PLACEHOLDERS:
        return None
    name = str(getattr(shape, "name", "Placeholder"))
    box = _shape_box(shape)
    detail: str | None = None
    if box is None or box.width <= 0 or box.height <= 0:
        detail = "Zero-sized placeholder shape."
    elif (
        not getattr(shape, "has_table", False)
        and not getattr(shape, "has_chart", False)
        and getattr(shape, "has_text_frame", False)
    ):
        text = shape.text_frame.text.strip()
        if not text or text.lower() in _DEFAULT_PROMPTS:
            detail = "Empty or default placeholder."
        elif _UNREPLACED_TOKEN.search(text):
            detail = "Unreplaced template token."
    return PptxQaIssue(slide_idx, name, "empty_placeholder", detail) if detail else None


def _footer_top_limit(slide: Any, slide_h: int) -> int:
    tops = [
        box.top
        for shape in slide.shapes
        if _placeholder_type_name(shape) in _FOOTER_PLACEHOLDERS
        and (box := _shape_box(shape)) is not None
        and box.top > slide_h // 2
    ]
    return min(tops) if tops else slide_h


def _check_margin_collision(
    slide_idx: int, shape: Any, slide_w: int, bottom_limit: int
) -> PptxQaIssue | None:
    box = _shape_box(shape)
    if box is None or box.area == 0 or _is_full_bleed(box, slide_w, bottom_limit):
        return None
    if _placeholder_type_name(shape) in _FOOTER_PLACEHOLDERS:
        return None
    if box.left < 0 or box.top < 0 or box.right > slide_w or box.bottom > bottom_limit:
        return PptxQaIssue(
            slide_idx,
            str(getattr(shape, "name", "Shape")),
            "margin_collision",
            "Shape extends past slide or footer bounds.",
        )
    return None


def _overlap_area(first: _Box, second: _Box) -> int:
    x_overlap = max(0, min(first.right, second.right) - max(first.left, second.left))
    y_overlap = max(0, min(first.bottom, second.bottom) - max(first.top, second.top))
    return x_overlap * y_overlap


def _find_overlaps(slide_idx: int, slide: Any, slide_w: int, slide_h: int) -> list[PptxQaIssue]:
    candidates: list[tuple[Any, _Box]] = []
    for shape in slide.shapes:
        box = _shape_box(shape)
        if box is None or box.area == 0 or _is_full_bleed(box, slide_w, slide_h):
            continue
        candidates.append((shape, box))

    issues: list[PptxQaIssue] = []
    for i, (shape_a, box_a) in enumerate(candidates):
        for shape_b, box_b in candidates[i + 1 :]:
            inter = _overlap_area(box_a, box_b)
            smallest = min(box_a.area, box_b.area)
            if smallest == 0 or inter / smallest <= _OVERLAP_AREA_THRESHOLD:
                continue
            target = shape_a if _is_decorative(shape_a) and not _is_decorative(shape_b) else shape_b
            other = shape_b if target is shape_a else shape_a
            issues.append(
                PptxQaIssue(
                    slide_idx,
                    str(getattr(target, "name", "Shape")),
                    "shape_overlap",
                    f"Overlaps with {getattr(other, 'name', 'Shape')}.",
                )
            )
    return issues


def _scan_slide(slide_idx: int, slide: Any, slide_w: int, slide_h: int) -> list[PptxQaIssue]:
    issues: list[PptxQaIssue] = []
    bottom_limit = _footer_top_limit(slide, slide_h)
    for shape in slide.shapes:
        if placeholder_issue := _check_placeholder(slide_idx, shape):
            issues.append(placeholder_issue)
            continue
        if _has_excessive_breaks(shape):
            issues.append(
                PptxQaIssue(
                    slide_idx,
                    str(getattr(shape, "name", "Shape")),
                    "excessive_breaks",
                    "Excessive blank lines or stray line breaks in text frame.",
                )
            )
        if _has_text(shape):
            est_h, avail_h, font_pt = _estimate_text_metrics(shape)
            if avail_h > 0 and est_h > avail_h * _OVERFLOW_TOLERANCE:
                issues.append(
                    PptxQaIssue(
                        slide_idx,
                        str(getattr(shape, "name", "Shape")),
                        "text_overflow",
                        f"Text height {est_h:.1f}pt exceeds {avail_h:.1f}pt at {font_pt:.1f}pt.",
                    )
                )
        if margin_issue := _check_margin_collision(slide_idx, shape, slide_w, bottom_limit):
            issues.append(margin_issue)
    issues.extend(_find_overlaps(slide_idx, slide, slide_w, slide_h))
    return issues


def _scan_presentation(presentation: Any) -> list[PptxQaIssue]:
    slide_w = int(presentation.slide_width or 10 * _EMU_PER_INCH)
    slide_h = int(presentation.slide_height or int(7.5 * _EMU_PER_INCH))
    issues: list[PptxQaIssue] = []
    for slide_idx, slide in enumerate(presentation.slides, start=1):
        issues.extend(_scan_slide(slide_idx, slide, slide_w, slide_h))
    return issues


def _remove_shape(shape: Any) -> bool:
    element = getattr(shape, "_element", None)
    parent = element.getparent() if element is not None else None
    if parent is None:
        return False
    parent.remove(element)
    return True


def _normalize_breaks(shape: Any) -> bool:
    if not _has_excessive_breaks(shape):
        return False
    tf = shape.text_frame
    for paragraph in tf.paragraphs:
        for run in paragraph.runs:
            cleaned = re.sub(r"[\x0b\n]{2,}", "\n", run.text.replace("\x0b", "\n"))
            if cleaned != run.text:
                run.text = cleaned
    paragraphs = list(tf.paragraphs)
    keep_flags = _paragraphs_to_keep(paragraphs)
    for paragraph, keep in zip(paragraphs, keep_flags, strict=True):
        if not keep:
            p_elem = paragraph._p
            parent = p_elem.getparent()
            if parent is not None and len(tf.paragraphs) > 1:
                parent.remove(p_elem)
    return True


def _paragraphs_to_keep(paragraphs: list[Any]) -> list[bool]:
    non_empty = [bool(p.text.strip()) for p in paragraphs]
    if not any(non_empty):
        return [idx == 0 for idx in range(len(paragraphs))]
    first = non_empty.index(True)
    last = len(non_empty) - 1 - non_empty[::-1].index(True)
    keep = [False] * len(paragraphs)
    for idx in range(first, last + 1):
        if non_empty[idx]:
            keep[idx] = True
    return keep


def _shrink_overflowing_text(shape: Any) -> PptxQaFix | None:
    est_h, avail_h, current_pt = _estimate_text_metrics(shape)
    if avail_h <= 0 or est_h <= avail_h * _OVERFLOW_TOLERANCE:
        return None
    floor_pt = _MIN_TITLE_PT if _is_title_shape(shape) else _MIN_BODY_PT
    if current_pt <= floor_pt + 0.05:
        if not shape.text_frame.word_wrap:
            shape.text_frame.word_wrap = True
            return PptxQaFix(
                0, str(getattr(shape, "name", "Shape")), "text_overflow", "Enabled word_wrap."
            )
        return None
    util_mod: Any = importlib.import_module("pptx.util")
    scale = min(0.9, math.sqrt(avail_h / est_h))
    target_pt = max(floor_pt, round(current_pt * scale * 2) / 2)
    if target_pt >= current_pt:
        target_pt = max(floor_pt, current_pt - 1.0)
    shape.text_frame.word_wrap = True
    for paragraph in shape.text_frame.paragraphs:
        if paragraph.runs:
            for run in paragraph.runs:
                run.font.size = util_mod.Pt(target_pt)
        else:
            paragraph.font.size = util_mod.Pt(target_pt)
    return PptxQaFix(
        0,
        str(getattr(shape, "name", "Shape")),
        "text_overflow",
        f"Shrunk font from {current_pt:.1f}pt to {target_pt:.1f}pt.",
    )


def _clamp_to_bounds(shape: Any, slide_w: int, bottom_limit: int) -> bool:
    box = _shape_box(shape)
    if box is None:
        return False
    max_w = max(1, slide_w - 2 * _SAFE_MARGIN_EMU)
    max_h = max(1, bottom_limit - 2 * _SAFE_MARGIN_EMU)
    new_w = min(box.width, max_w)
    new_h = min(box.height, max_h)
    new_left = min(max(box.left, _SAFE_MARGIN_EMU), slide_w - _SAFE_MARGIN_EMU - new_w)
    new_top = min(max(box.top, _SAFE_MARGIN_EMU), bottom_limit - _SAFE_MARGIN_EMU - new_h)
    if (new_left, new_top, new_w, new_h) == (box.left, box.top, box.width, box.height):
        return False
    shape.left = new_left
    shape.top = new_top
    shape.width = new_w
    shape.height = new_h
    return True


def _nudge_clear(mover: Any, obstacle: _Box, slide_w: int, bottom_limit: int) -> bool:
    box = _shape_box(mover)
    if box is None:
        return False
    below_top = obstacle.bottom + _NUDGE_GAP_EMU
    if below_top + box.height <= bottom_limit - _SAFE_MARGIN_EMU:
        mover.top = below_top
        return True
    above_top = obstacle.top - box.height - _NUDGE_GAP_EMU
    if above_top >= _SAFE_MARGIN_EMU:
        mover.top = above_top
        return True
    right_left = obstacle.right + _NUDGE_GAP_EMU
    if right_left + box.width <= slide_w - _SAFE_MARGIN_EMU:
        mover.left = right_left
        return True
    left_left = obstacle.left - box.width - _NUDGE_GAP_EMU
    if left_left >= _SAFE_MARGIN_EMU:
        mover.left = left_left
        return True
    return False


def _repair_overlaps(
    slide_idx: int, slide: Any, slide_w: int, bottom_limit: int
) -> list[PptxQaFix]:
    shapes = [
        (shape, box)
        for shape in slide.shapes
        if (box := _shape_box(shape)) is not None
        and box.area > 0
        and not _is_full_bleed(box, slide_w, bottom_limit)
    ]
    fixes: list[PptxQaFix] = []
    for i, (shape_a, box_a) in enumerate(shapes):
        for shape_b, box_b in shapes[i + 1 :]:
            inter = _overlap_area(box_a, box_b)
            smallest = min(box_a.area, box_b.area)
            if smallest == 0 or inter / smallest <= _OVERLAP_AREA_THRESHOLD:
                continue
            mover, obstacle_box = (
                (shape_a, box_b)
                if _is_decorative(shape_a) and not _is_decorative(shape_b)
                else (shape_b, box_a)
            )
            if _nudge_clear(mover, obstacle_box, slide_w, bottom_limit):
                fixes.append(
                    PptxQaFix(
                        slide_idx,
                        str(getattr(mover, "name", "Shape")),
                        "shape_overlap",
                        "Nudged shape clear of overlapping element.",
                    )
                )
                return fixes
    return fixes


def _repair_slide(slide_idx: int, slide: Any, slide_w: int, slide_h: int) -> list[PptxQaFix]:
    fixes: list[PptxQaFix] = []
    bottom_limit = _footer_top_limit(slide, slide_h)
    for shape in list(slide.shapes):
        ph_issue = _check_placeholder(slide_idx, shape)
        if ph_issue is not None and ph_issue.detail != "Unreplaced template token.":
            if _remove_shape(shape):
                fixes.append(
                    PptxQaFix(
                        slide_idx,
                        ph_issue.shape_name,
                        "empty_placeholder",
                        "Removed empty placeholder.",
                    )
                )
            continue
        if _normalize_breaks(shape):
            fixes.append(
                PptxQaFix(
                    slide_idx,
                    str(getattr(shape, "name", "Shape")),
                    "excessive_breaks",
                    "Normalized redundant line breaks.",
                )
            )
        if _has_text(shape) and (fix := _shrink_overflowing_text(shape)) is not None:
            fixes.append(PptxQaFix(slide_idx, fix.shape_name, fix.kind, fix.detail))
        if _check_margin_collision(
            slide_idx, shape, slide_w, bottom_limit
        ) is not None and _clamp_to_bounds(shape, slide_w, bottom_limit):
            fixes.append(
                PptxQaFix(
                    slide_idx,
                    str(getattr(shape, "name", "Shape")),
                    "margin_collision",
                    "Clamped shape inside slide bounds.",
                )
            )
    fixes.extend(_repair_overlaps(slide_idx, slide, slide_w, bottom_limit))
    return fixes


def _repair_presentation(presentation: Any) -> list[PptxQaFix]:
    slide_w = int(presentation.slide_width or 10 * _EMU_PER_INCH)
    slide_h = int(presentation.slide_height or int(7.5 * _EMU_PER_INCH))
    fixes: list[PptxQaFix] = []
    for slide_idx, slide in enumerate(presentation.slides, start=1):
        fixes.extend(_repair_slide(slide_idx, slide, slide_w, slide_h))
    return fixes
