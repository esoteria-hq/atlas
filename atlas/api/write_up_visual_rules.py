"""Smart visual screenshot tagging rules and deterministic reconciliation for meeting write-ups."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from atlas.store.meeting_visuals import TAG_PATTERN, MeetingVisual

SCREEN_VISUAL_RULES = """\
Shared-screen visuals:
- Use what shared screens show in bullets, tagging a screenshot at the end of a bullet as \
"[screen S7 at 12:34 - weekly signups line chart]" ONLY when a reader of the notes would lose \
something without the image itself; most stretches tag none.
- Keep only visuals whose shape carries meaning words cannot: a chart or graph, a diagram or \
flow, a product screen or design shown for how it looks or works, or a table whose rows and \
columns matter together (whole and legible regardless of surrounding toolbars/side panels; a \
speaker reading figures aloud does not make the visual redundant).
- Never tag a screen that is only words (document, notes, agenda, text-only slide, chat, email, \
ticket list, code, terminal), a settings/admin page shown for values, a calendar or video-call \
grid, a blank/loading/title/placeholder screen, or a zoomed/scrolled cut-off view.
- Give a worthwhile visual shown before anyone discusses it its own bullet with its tag.
- Deduplicate: tag only the one frame showing a visual most completely, never tag a visual \
already tagged in the summary, at most one tag per bullet; keep existing tags and descriptions \
on edits unless a newer frame shows whole what was cut off."""

_SCREEN_TAG_RE = re.compile(
    r"\[\s*screen\s+(?P<tag>[sS]\d+)"
    r"(?:\s+at\s+(?P<at>\d{1,2}:\d{2}(?::\d{2})?))?"
    r"(?:\s*[-–—]\s*(?P<caption>[^\]]*))?"
    r"\s*\]",
    re.IGNORECASE,
)
_CLOSING_PUNCT = frozenset(".,;:!?)")


@dataclass(frozen=True)
class ParsedVisualTag:
    raw: str
    tag: str
    at_text: str
    caption: str
    start: int
    end: int


def _format_timestamp(at_sec: float) -> str:
    """Format a visual's capture offset in seconds as `MM:SS`."""
    seconds = max(0, int(at_sec))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def format_visual_inventory(visuals: Sequence[MeetingVisual]) -> str:
    """Render captured frames as a concise timestamped inventory for the prompt."""
    lines: list[str] = []
    for visual in visuals:
        stamp = _format_timestamp(visual.at_sec)
        caption = _clean_caption(visual.caption)
        if caption:
            lines.append(f"- {visual.tag} at {stamp} — {caption}")
        else:
            lines.append(f"- {visual.tag} at {stamp}")
    return "\n".join(lines)


def parse_visual_tags(text: str) -> list[ParsedVisualTag]:
    """Extract well-formed `[screen S<n> ...]` tags from `text` in order."""
    parsed: list[ParsedVisualTag] = []
    for match in _SCREEN_TAG_RE.finditer(text):
        normalized = match.group("tag").upper()
        if not TAG_PATTERN.fullmatch(normalized):
            continue
        parsed.append(
            ParsedVisualTag(
                raw=match.group(0),
                tag=normalized,
                at_text=(match.group("at") or "").strip(),
                caption=_clean_caption(match.group("caption") or ""),
                start=match.start(),
                end=match.end(),
            )
        )
    return parsed


def reconcile_visual_summary(
    summary: str, available: Sequence[MeetingVisual]
) -> tuple[str, list[MeetingVisual]]:
    """Validate, deduplicate, and normalize visual tags in `summary` against `available` frames.

    Strips hallucinated tags, enforces at most one tag per line and one occurrence per tag across
    the summary, and normalizes kept tags to `[screen S<n> at MM:SS - caption]`.
    """
    by_tag = {visual.tag: visual for visual in available}
    seen_tags: set[str] = set()
    kept: list[MeetingVisual] = []
    cleaned_lines = [
        _reconcile_line(line, by_tag, seen_tags, kept) for line in summary.splitlines()
    ]
    return "\n".join(cleaned_lines), kept


def _reconcile_line(
    line: str,
    by_tag: dict[str, MeetingVisual],
    seen_tags: set[str],
    kept: list[MeetingVisual],
) -> str:
    out: list[str] = []
    cursor = 0
    line_has_tag = False
    for match in _SCREEN_TAG_RE.finditer(line):
        out.append(line[cursor : match.start()])
        tag = match.group("tag").upper()
        visual = by_tag.get(tag)
        if visual is not None and not line_has_tag and tag not in seen_tags:
            caption = _clean_caption(match.group("caption") or "") or _clean_caption(visual.caption)
            out.append(_format_tag(visual.tag, visual.at_sec, caption))
            seen_tags.add(tag)
            line_has_tag = True
            kept.append(replace(visual, caption=caption, kept=True))
            cursor = match.end()
        else:
            cursor = _trim_stripped_gap(out, line, match.end())
    out.append(line[cursor:])
    return "".join(out).rstrip()


def _trim_stripped_gap(out: list[str], line: str, end: int) -> int:
    next_char = line[end : end + 1]
    if (
        out
        and out[-1].endswith((" ", "\t"))
        and (not next_char or next_char in (" ", "\t") or next_char in _CLOSING_PUNCT)
    ):
        out[-1] = out[-1][:-1]
        return end
    if next_char == " " and (not out or out[-1] == "" or out[-1].endswith((" ", "\t"))):
        return end + 1
    return end


def _clean_caption(caption: str) -> str:
    return " ".join(caption.replace("]", "").split())


def _format_tag(tag: str, at_sec: float, caption: str) -> str:
    stamp = _format_timestamp(at_sec)
    if caption:
        return f"[screen {tag} at {stamp} - {caption}]"
    return f"[screen {tag} at {stamp}]"
