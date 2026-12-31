"""Native PDF section outline extraction (bookmarks first, heading fallback).

Builds a compact hierarchical section outline with exact 1-based page spans so Atlas can jump
directly to relevant pages (`pages="41-43"`) on long PDFs instead of reading only start and end.
"""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

_DIGITS = re.compile(r"\d+")
_PAGE_NUM = re.compile(r"^(?:[-–—]\s*)?(?:page\s*)?\d+(?:\s*(?:of|/)\s*\d+)?(?:\s*[-–—])?$", re.I)
_L1_HEADING = re.compile(
    r"^(?:(?:ARTICLE|CHAPTER|PART|ITEM|APPENDIX|ANNEX|SCHEDULE|EXHIBIT)\s+[A-Z0-9IVXLC]+"
    r"|SECTION\s+\d+)(?:[\.\-:—–\s].*)?$",
    re.I,
)
_NOTE_HEADING = re.compile(r"^Note\s+\d+(?:\.\d+)?\s*[—–\-:\.]\s*\S.*$", re.I)
_NUM_HEADING = re.compile(r"^\d+[A-Z]?\.\d+(?:\.\d+)?\s+[A-Z][^\n]{2,95}$")
_MD_HEADING = re.compile(r"^(#{1,3})\s+(.+)$")
_MULTI_COL = re.compile(r"\s{3,}")

type OutlineOrigin = Literal["bookmarks", "headings", "none"]


@dataclass(frozen=True)
class OutlineEntry:
    """One section in a PDF's outline with its 1-based inclusive page range."""

    level: int
    title: str
    start_page: int
    end_page: int


@dataclass(frozen=True)
class PdfOutline:
    """Compact hierarchical outline for a multi-page PDF."""

    origin: OutlineOrigin
    total_pages: int
    entries: tuple[OutlineEntry, ...] = ()
    raw_count: int = 0
    truncated: bool = False

    def format(self) -> str:
        """Render as a compact indented list with page ranges, or empty string when absent."""
        if not self.entries:
            return ""
        lines = [f"PDF Outline ({self.origin}, {self.total_pages} pages):"]
        for entry in self.entries:
            indent = "  " * max(0, entry.level - 1)
            span = (
                f"p. {entry.start_page}"
                if entry.start_page == entry.end_page
                else f"pp. {entry.start_page}-{entry.end_page}"
            )
            lines.append(f"{indent}- {entry.title} ({span})")
        if self.truncated:
            lines.append(f"  [Outline capped to {len(self.entries)} of {self.raw_count} entries]")
        return "\n".join(lines)


def _clean_title(raw: str, max_chars: int = 100) -> str:
    text = " ".join(raw.split())
    return text[: max_chars - 1].rstrip() + "..." if len(text) > max_chars else text


def _normalize_bookmarks(
    bookmarks: Sequence[tuple[int, str, int]], total_pages: int
) -> list[tuple[int, str, int]]:
    found: list[tuple[int, str, int]] = []
    for raw_level, raw_title, page_num in bookmarks:
        if not (1 <= page_num <= total_pages):
            continue
        title = _clean_title(raw_title)
        if not title:
            continue
        level = max(1, min(raw_level, 6))
        found.append((level, title, page_num))
    return found


def _repeating_lines(pages: Sequence[str], threshold: float = 0.35) -> set[str]:
    counts: Counter[str] = Counter()
    non_empty = 0
    for text in pages:
        if not text.strip():
            continue
        non_empty += 1
        seen_on_page: set[str] = set()
        for raw in text.splitlines():
            line = " ".join(raw.split())
            if line and len(line) <= 120:
                seen_on_page.add(_DIGITS.sub("#", line))
        counts.update(seen_on_page)
    if non_empty < 3:
        return set()
    cutoff = max(3, int(non_empty * threshold))
    return {norm for norm, count in counts.items() if count >= cutoff}


def _is_caps_heading(line: str) -> bool:
    letters = [ch for ch in line if ch.isalpha()]
    return (
        len(letters) >= 4
        and len(line) <= 75
        and all(ch.isupper() for ch in letters)
        and "$" not in line
        and not _MULTI_COL.search(line)
        and sum(ch.isdigit() for ch in line) / len(line) < 0.25
    )


def _heading_level(line: str) -> int | None:
    if not (4 <= len(line) <= 105) or _PAGE_NUM.match(line):
        return None
    if md := _MD_HEADING.match(line):
        return len(md.group(1))
    if _L1_HEADING.match(line) or _is_caps_heading(line):
        return 1
    if _NOTE_HEADING.match(line) or (
        _NUM_HEADING.match(line) and not (line.endswith(".") and len(line) > 55) and "$" not in line
    ):
        return 2
    return None


def _heading_entries(pages: Sequence[str]) -> list[tuple[int, str, int]]:
    repeating = _repeating_lines(pages)
    found: list[tuple[int, str, int]] = []
    last_title = ""
    for page_num, text in enumerate(pages, 1):
        for raw_line in text.splitlines():
            if len(raw_line) > 130 or _MULTI_COL.search(raw_line.strip()):
                continue
            line = " ".join(raw_line.split())
            if not (4 <= len(line) <= 105):
                continue
            if _DIGITS.sub("#", line) in repeating:
                continue
            level = _heading_level(line)
            if level is None:
                continue
            if md := _MD_HEADING.match(line):
                line = md.group(2).strip()
            title = _clean_title(line)
            if title and title != last_title:
                found.append((level, title, page_num))
                last_title = title
    return found


def _with_ranges(
    raw: list[tuple[int, str, int]], total_pages: int, max_entries: int
) -> tuple[tuple[OutlineEntry, ...], bool]:
    if not raw:
        return (), False
    all_entries: list[OutlineEntry] = []
    for index, (level, title, start) in enumerate(raw):
        next_start = next((s for lv, _, s in raw[index + 1 :] if lv <= level), None)
        end = total_pages if next_start is None else max(start, next_start - 1)
        all_entries.append(OutlineEntry(level=level, title=title, start_page=start, end_page=end))

    if len(all_entries) <= max_entries:
        return tuple(all_entries), False

    min_lvl = min(entry.level for entry in all_entries)
    max_lvl = max(entry.level for entry in all_entries)
    chosen: list[OutlineEntry] = []
    for depth in range(min_lvl, max_lvl + 1):
        subset = [entry for entry in all_entries if entry.level <= depth]
        if len(subset) <= max_entries:
            chosen = subset
        else:
            break
    kept = (
        chosen
        if chosen
        else [entry for entry in all_entries if entry.level == min_lvl][:max_entries]
    )
    return tuple(kept), True


def extract_outline(
    bookmarks: Sequence[tuple[int, str, int]],
    pages: Sequence[str],
    *,
    min_pages: int = 2,
    max_entries: int = 60,
) -> PdfOutline:
    """Build a compact PDF outline from bookmarks when present, else structural headings."""
    total_pages = len(pages)
    if total_pages < min_pages:
        return PdfOutline(origin="none", total_pages=total_pages)

    bm_raw = _normalize_bookmarks(bookmarks, total_pages)
    if bm_raw:
        entries, truncated = _with_ranges(bm_raw, total_pages, max_entries)
        return PdfOutline(
            origin="bookmarks",
            total_pages=total_pages,
            entries=entries,
            raw_count=len(bm_raw),
            truncated=truncated,
        )

    hd_raw = _heading_entries(pages)
    if hd_raw:
        entries, truncated = _with_ranges(hd_raw, total_pages, max_entries)
        return PdfOutline(
            origin="headings",
            total_pages=total_pages,
            entries=entries,
            raw_count=len(hd_raw),
            truncated=truncated,
        )

    return PdfOutline(origin="none", total_pages=total_pages)
