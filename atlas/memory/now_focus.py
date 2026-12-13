"""NOW.md: cached active focus and already-handled / in-flight suppression brief refreshed
periodically by memory upkeep.

Narrow by design: holds only top active projects (max 5) and things already handled or actively
in-flight right now (max 8), so proactive passes suppress nagging without relying on a lossy
replacement for raw events or Open items."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from atlas import paths
from atlas.memory.credentials import holds_a_credential
from atlas.memory.files import file_lock, read_raw, write_file
from atlas.memory.threats import first_threat_message

MAX_ACTIVE = 5
MAX_HANDLED = 8
MAX_LINE_CHARS = 180
DEFAULT_STALE_HOURS = 48.0

_TITLE = "# NOW.md"
_UPDATED_RE = re.compile(r"^<!--\s*updated_at:\s*(?P<ts>[^>]+?)\s*-->$")
_ACTIVE_HEADING = "## Active focus"
_HANDLED_HEADING = "## Already handled / in-flight right now"


@dataclass(frozen=True)
class NowFocus:
    """Current cached active focus and already-handled / in-flight suppression items."""

    active_focus: tuple[str, ...] = ()
    already_handled: tuple[str, ...] = ()
    updated_at: datetime | None = None

    @property
    def empty(self) -> bool:
        return not self.active_focus and not self.already_handled


def _clean_lines(lines: tuple[str, ...] | list[str], *, limit: int) -> tuple[str, ...]:
    kept: list[str] = []
    seen: set[str] = set()
    for raw in lines:
        cleaned = " ".join(str(raw).split()).lstrip("-* ").strip()
        if not cleaned:
            continue
        if len(cleaned) > MAX_LINE_CHARS:
            cleaned = cleaned[: MAX_LINE_CHARS - 1].rstrip() + "…"
        if holds_a_credential(cleaned) or first_threat_message(cleaned) is not None:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        kept.append(cleaned)
        if len(kept) >= limit:
            break
    return tuple(kept)


def _render_file(focus: NowFocus) -> str:
    parts = [_TITLE]
    if focus.updated_at is not None:
        parts.append(f"<!-- updated_at: {focus.updated_at.astimezone(UTC).isoformat()} -->")
    parts.extend(["", _ACTIVE_HEADING])
    parts.extend(f"- {line}" for line in focus.active_focus)
    parts.extend(["", _HANDLED_HEADING])
    parts.extend(f"- {line}" for line in focus.already_handled)
    return "\n".join(parts) + "\n"


def _parse_timestamp(line: str) -> datetime | None:
    match = _UPDATED_RE.match(line)
    if not match:
        return None
    try:
        return datetime.fromisoformat(match["ts"])
    except ValueError:
        return None


def _parse_file(raw: str) -> NowFocus:
    if not raw.strip():
        return NowFocus()
    updated_at: datetime | None = None
    buckets: dict[str, list[str]] = {"active": [], "handled": []}
    section: str | None = None
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if (parsed_ts := _parse_timestamp(stripped)) is not None:
            updated_at = parsed_ts
        elif stripped == _ACTIVE_HEADING:
            section = "active"
        elif stripped == _HANDLED_HEADING:
            section = "handled"
        elif section is not None and stripped.startswith(("- ", "* ")) and stripped[2:].strip():
            buckets[section].append(stripped[2:].strip())
    return NowFocus(
        active_focus=tuple(buckets["active"][:MAX_ACTIVE]),
        already_handled=tuple(buckets["handled"][:MAX_HANDLED]),
        updated_at=updated_at,
    )


def read() -> NowFocus:
    """Read cached NOW.md; empty NowFocus when missing or unreadable."""
    raw = read_raw(paths.now_file())
    if not raw:
        return NowFocus()
    return _parse_file(raw)


def write(focus: NowFocus, *, now: datetime) -> NowFocus:
    """Atomically write a cleaned, bounded NOW.md under its file lock."""
    cleaned = NowFocus(
        active_focus=_clean_lines(focus.active_focus, limit=MAX_ACTIVE),
        already_handled=_clean_lines(focus.already_handled, limit=MAX_HANDLED),
        updated_at=now.astimezone(UTC),
    )
    path = paths.now_file()
    with file_lock(path):
        write_file(path, _render_file(cleaned))
    return cleaned


def merge(
    *,
    active: tuple[str, ...] | list[str] = (),
    handled: tuple[str, ...] | list[str] = (),
    now: datetime,
) -> NowFocus:
    """Prepend new active focus and already-handled lines onto cached NOW.md, dropping oldest
    beyond bounds and automatically clearing entries older than `DEFAULT_STALE_HOURS`."""
    if not active and not handled:
        return read()
    path = paths.now_file()
    with file_lock(path):
        raw = read_raw(path)
        current = _parse_file(raw) if raw else NowFocus()
        if current.updated_at is not None:
            age_hours = (
                now.astimezone(UTC) - current.updated_at.astimezone(UTC)
            ).total_seconds() / 3600.0
            if age_hours > DEFAULT_STALE_HOURS:
                current = NowFocus()
        cleaned = NowFocus(
            active_focus=_clean_lines([*active, *current.active_focus], limit=MAX_ACTIVE),
            already_handled=_clean_lines([*handled, *current.already_handled], limit=MAX_HANDLED),
            updated_at=now.astimezone(UTC),
        )
        write_file(path, _render_file(cleaned))
    return cleaned


def record_handled(label: str, *, now: datetime) -> NowFocus:
    """Record a card or topic the user marked already handled in NOW.md."""
    cleaned = " ".join(label.split()).strip()
    if not cleaned:
        return read()
    return merge(handled=(cleaned,), now=now)


def render_for_prompt(
    focus: NowFocus,
    *,
    now: datetime,
    stale_after_hours: float = DEFAULT_STALE_HOURS,
) -> str:
    """Render NOW.md for a proactive pass; empty when missing, empty, or stale."""
    if focus.empty:
        return ""
    if focus.updated_at is not None:
        age_hours = (
            now.astimezone(UTC) - focus.updated_at.astimezone(UTC)
        ).total_seconds() / 3600.0
        if age_hours > stale_after_hours:
            return ""
    lines = [
        "NOW.md (cached active focus & do-not-nag list; verify specifics against raw sources):"
    ]
    if focus.active_focus:
        lines.append("Active focus:")
        lines.extend(f"- {item}" for item in focus.active_focus)
    if focus.already_handled:
        lines.append("Already handled / in-flight right now (do not nag about these):")
        lines.extend(f"- {item}" for item in focus.already_handled)
    return "\n".join(lines)


def holding(matches: Callable[[str], bool]) -> bool:
    """Whether NOW.md currently holds any line matching `matches`."""
    current = read()
    return any(matches(line) for line in (*current.active_focus, *current.already_handled))


def forget_holding(matches: Callable[[str], bool]) -> bool:
    """Remove any lines in NOW.md matching `matches`. Returns True if modified."""
    path = paths.now_file()
    with file_lock(path):
        raw = read_raw(path)
        if not raw:
            return False
        current = _parse_file(raw)
        active = tuple(line for line in current.active_focus if not matches(line))
        handled = tuple(line for line in current.already_handled if not matches(line))
        if active == current.active_focus and handled == current.already_handled:
            return False
        if not active and not handled:
            path.unlink(missing_ok=True)
            return True
        write_file(path, _render_file(NowFocus(active, handled, current.updated_at)))
        return True


def forget_all() -> bool:
    """Delete NOW.md for Forget everything. Returns True when it held any line."""
    path = paths.now_file()
    with file_lock(path):
        raw = read_raw(path)
        had = bool(raw and not _parse_file(raw).empty)
        path.unlink(missing_ok=True)
        return had
