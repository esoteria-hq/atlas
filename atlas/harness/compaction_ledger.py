"""Deterministic touched-files/sources ledger and compaction counter for compressed summaries."""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, cast, runtime_checkable

from atlas.harness.compression_text import COMPACTION_COUNT_PREFIX, READ_SOURCES_HEADER
from atlas.store.sessions import StoredMessage
from atlas.text_security import redact

MAX_READ_SOURCES = 40
_MAX_ENTRY_CHARS = 240

type _ArgExtractor = Callable[[Mapping[str, object]], str | None]


@dataclass(frozen=True)
class CompactionLedger:
    """Deterministic metadata carried across compactions without LLM cost."""

    compaction_count: int
    read_sources: tuple[str, ...]

    def render(self) -> str:
        lines = [f"{COMPACTION_COUNT_PREFIX}{self.compaction_count}"]
        if self.read_sources:
            lines.append(READ_SOURCES_HEADER)
            lines.extend(f"- {source}" for source in self.read_sources)
        return "\n".join(lines)


def _str_arg(args: Mapping[str, object], key: str) -> str | None:
    value = args.get(key)
    if not isinstance(value, str):
        return None
    stripped = " ".join(value.split())
    return stripped or None


def _read_path(args: Mapping[str, object]) -> str | None:
    return _str_arg(args, "path")


def _web_fetch_url(args: Mapping[str, object]) -> str | None:
    return _str_arg(args, "url")


def _read_message_file(args: Mapping[str, object]) -> str | None:
    file_id = _str_arg(args, "file_id")
    if file_id is None:
        return None
    inside = _str_arg(args, "inside")
    return f"message_file:{file_id}/{inside}" if inside else f"message_file:{file_id}"


def _read_connected_file(args: Mapping[str, object]) -> str | None:
    file_id = _str_arg(args, "file_id")
    if file_id is not None:
        label = (
            file_id if file_id.startswith(("http://", "https://")) else f"connected_file:{file_id}"
        )
        sheet = _str_arg(args, "sheet")
        return f"{label} (sheet: {sheet})" if sheet else label
    attachment_name = _str_arg(args, "attachment_name")
    if attachment_name is not None:
        thread_id = _str_arg(args, "thread_id")
        return (
            f"attachment:{thread_id}/{attachment_name}"
            if thread_id
            else f"attachment:{attachment_name}"
        )
    message_id = _str_arg(args, "message_id")
    attachment_id = _str_arg(args, "attachment_id")
    if message_id and attachment_id:
        return f"attachment:{message_id}/{attachment_id}"
    return None


def _search_files(args: Mapping[str, object]) -> str | None:
    if path := _str_arg(args, "path"):
        return path
    if file_glob := _str_arg(args, "file_glob"):
        return file_glob
    if _str_arg(args, "target") == "files":
        return _str_arg(args, "pattern")
    return None


def _code_grep(args: Mapping[str, object]) -> str | None:
    return _str_arg(args, "path") or _str_arg(args, "glob")


def _code_glob(args: Mapping[str, object]) -> str | None:
    path = _str_arg(args, "path")
    pattern = _str_arg(args, "pattern")
    if path and pattern:
        return f"{path.rstrip('/')}/{pattern}"
    return path or pattern


_EXTRACTORS: Mapping[str, _ArgExtractor] = {
    "Read": _read_path,
    "CodeRead": _read_path,
    "ReadConnectedFile": _read_connected_file,
    "ReadMessageFile": _read_message_file,
    "WebFetch": _web_fetch_url,
    "SearchFiles": _search_files,
    "CodeGrep": _code_grep,
    "CodeGlob": _code_glob,
}


def _clean_entry(raw: str) -> str | None:
    normalized = " ".join(redact(raw).split())
    if not normalized:
        return None
    if len(normalized) > _MAX_ENTRY_CHARS:
        return normalized[: _MAX_ENTRY_CHARS - 3] + "..."
    return normalized


def _parse_args(raw: str) -> Mapping[str, object] | None:
    try:
        parsed: object = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    raw_dict = cast(dict[object, object], parsed)
    return {str(key): value for key, value in raw_dict.items()}


def _extract_read_sources(messages: Sequence[StoredMessage]) -> list[str]:
    """Extract redacted, single-line file paths and URLs read/searched by assistant tool calls."""
    found: list[str] = []
    for stored in messages:
        if stored.message.role != "assistant":
            continue
        for call in stored.message.tool_calls:
            extractor = _EXTRACTORS.get(call.name)
            if extractor is None:
                continue
            args = _parse_args(call.arguments)
            if args is None:
                continue
            raw = extractor(args)
            if raw and (entry := _clean_entry(raw)):
                found.append(entry)
    return found


def _parse_previous_count(text: str) -> int | None:
    """Read the carried compaction count from an earlier summary body, if present."""
    for line in text.splitlines():
        if not line.startswith(COMPACTION_COUNT_PREFIX):
            continue
        raw = line.removeprefix(COMPACTION_COUNT_PREFIX).strip()
        if raw.isdigit() and (value := int(raw)) > 0:
            return value
    return None


def _parse_previous_sources(text: str) -> list[str]:
    """Read carried `Files and sources already read:` bullet entries from an earlier summary."""
    sources: list[str] = []
    in_section = False
    for line in text.splitlines():
        if line == READ_SOURCES_HEADER:
            in_section = True
            continue
        if in_section:
            if line.startswith("- "):
                if entry := _clean_entry(line.removeprefix("- ")):
                    sources.append(entry)
            else:
                in_section = False
    return sources


def build_ledger(
    compacted: Sequence[StoredMessage], *, previous_summary: StoredMessage | None = None
) -> CompactionLedger:
    """Build the incremented compaction counter and deduplicated, capped read-sources ledger."""
    previous_text = previous_summary.message.content if previous_summary is not None else ""
    previous_count = _parse_previous_count(previous_text)
    if previous_count is not None:
        count = previous_count + 1
    else:
        count = 2 if previous_summary is not None else 1
    combined = [*_parse_previous_sources(previous_text), *_extract_read_sources(compacted)]
    deduped = list(dict.fromkeys(combined))
    return CompactionLedger(compaction_count=count, read_sources=tuple(deduped[-MAX_READ_SOURCES:]))


def strip_ledger(text: str) -> str:
    """Remove any echoed compaction count or read-sources ledger lines from a model checkpoint."""
    kept: list[str] = []
    in_sources = False
    skipped_any = False
    for line in text.splitlines():
        if line.startswith(COMPACTION_COUNT_PREFIX):
            in_sources = False
            skipped_any = True
            continue
        if line == READ_SOURCES_HEADER:
            in_sources = True
            skipped_any = True
            continue
        if in_sources:
            if line.startswith("- "):
                continue
            in_sources = False
        if skipped_any and not line.strip() and kept and not kept[-1].strip():
            skipped_any = False
            continue
        skipped_any = False
        kept.append(line)
    return "\n".join(kept).strip()


@runtime_checkable
class CompactionCapTransport(Protocol):
    def compaction_cap(self) -> int | None: ...


def transport_cap(transport: object) -> int | None:
    """Return a positive per-transport compaction token cap (e.g. local model server), or None."""
    if not isinstance(transport, CompactionCapTransport):
        return None
    cap = transport.compaction_cap()
    return cap if cap is not None and cap > 0 else None
