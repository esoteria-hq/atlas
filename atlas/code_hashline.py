"""Hashline line anchoring, atomic edits, exact replacements, and unified diffs for Atlas Code.

Base layer module: Python standard library only, zero Atlas imports.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

type HashlineOp = Literal["replace", "insert_after", "delete"]

_FNV_OFFSET_BASIS = 0x811C9DC5
_FNV_PRIME = 0x01000193
_MASK32 = 0xFFFFFFFF
_REF_PATTERN = re.compile(r"^(\d+):([0-9a-fA-F]{2})$")
_CONTEXT_RADIUS = 2


@dataclass(frozen=True)
class HashlineEdit:
    """One anchored edit referencing `<line>:<2-char-hash>` tags emitted by `format_hashlines`."""

    op: HashlineOp
    start_ref: str
    end_ref: str | None = None
    content: str = ""


class HashlineMismatchError(ValueError):
    """Raised when one or more hashline anchors fail line-bounds or hash validation."""

    def __init__(self, message: str, *, mismatches: tuple[str, ...], snippets: str) -> None:
        super().__init__(message)
        self.mismatches = mismatches
        self.snippets = snippets


def line_hash(line: str) -> str:
    """Compute the 2-char lowercase hex FNV-1a folded hash of a line without trailing `\\r`."""
    data = line.rstrip("\r").encode("utf-8")
    h = _FNV_OFFSET_BASIS
    for byte in data:
        h ^= byte
        h = (h * _FNV_PRIME) & _MASK32
    folded = ((h >> 24) ^ (h >> 16) ^ (h >> 8) ^ h) & 0xFF
    return f"{folded:02x}"


def format_hashlines(lines: Sequence[str], start_line: int = 1) -> str:
    """Format lines as `<num>:<hash>|<line>` starting from 1-indexed `start_line`."""
    if start_line < 1:
        raise ValueError(f"start_line must be >= 1, got {start_line}")
    return "\n".join(
        f"{start_line + idx}:{line_hash(line)}|{line.rstrip('\r')}"
        for idx, line in enumerate(lines)
    )


def _split_document(text: str) -> tuple[list[str], str, bool]:
    """Split text strictly on `\\n` so line numbers match JS/TS, preserving EOL and trailing LF."""
    if text == "":
        return [], "\n", False
    had_trailing_newline = text.endswith("\n")
    body = text[:-1] if had_trailing_newline else text
    raw_lines = body.split("\n")
    eol = "\r\n" if any(part.endswith("\r") for part in raw_lines) else "\n"
    lines = [part[:-1] if part.endswith("\r") else part for part in raw_lines]
    return lines, eol, had_trailing_newline


def _split_replacement_content(content: str) -> list[str]:
    if content == "":
        return [""]
    trimmed = content[:-1] if content.endswith("\n") else content
    return [part[:-1] if part.endswith("\r") else part for part in trimmed.split("\n")]


def _parse_ref(ref: str) -> tuple[int, str]:
    match = _REF_PATTERN.fullmatch(ref.strip())
    if match is None:
        raise ValueError(f"Invalid hashline reference {ref!r}; expected '<line>:<2-hex-chars>'.")
    line_num = int(match.group(1))
    if line_num < 1:
        raise ValueError(f"Line number must be >= 1 in reference {ref!r}.")
    return line_num, match.group(2).lower()


def _fresh_snippets(lines: Sequence[str], mismatched_lines: Sequence[int]) -> str:
    """Render fresh `<num>:<hash>|<line>` windows around every mismatched line number."""
    if not lines:
        return "(file is empty)"
    total = len(lines)
    ranges: list[tuple[int, int]] = []
    for line_num in sorted(set(mismatched_lines)):
        clamped = min(max(line_num, 1), total)
        start = max(1, clamped - _CONTEXT_RADIUS)
        end = min(total, clamped + _CONTEXT_RADIUS)
        if ranges and start <= ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], end))
        else:
            ranges.append((start, end))
    blocks = [format_hashlines(lines[start - 1 : end], start_line=start) for start, end in ranges]
    return "\n...\n".join(blocks)


@dataclass(frozen=True)
class _ResolvedEdit:
    op: HashlineOp
    start_idx: int
    end_idx: int
    replacement: list[str]


def _check_ref(
    lines: Sequence[str],
    line_num: int,
    expected_hash: str,
) -> str | None:
    if line_num > len(lines):
        return f"line {line_num} out of range (file has {len(lines)} lines)"
    actual = line_hash(lines[line_num - 1])
    if actual != expected_hash:
        return f"line {line_num} hash mismatch: expected {expected_hash}, actual {actual}"
    return None


def _validate_edit(
    lines: Sequence[str],
    edit: HashlineEdit,
    mismatches: list[str],
    mismatched_lines: list[int],
) -> tuple[HashlineEdit, int, int]:
    if edit.op not in ("replace", "insert_after", "delete"):
        raise ValueError(f"Unsupported hashline edit op: {edit.op!r}")
    if edit.op == "insert_after" and edit.end_ref is not None:
        raise ValueError("insert_after edit must not specify end_ref.")
    start_line, start_hash = _parse_ref(edit.start_ref)
    if edit.end_ref is not None:
        end_line, end_hash = _parse_ref(edit.end_ref)
        if end_line < start_line:
            raise ValueError(f"end_ref line {end_line} is before start_ref line {start_line}.")
    else:
        end_line, end_hash = start_line, start_hash

    if start_err := _check_ref(lines, start_line, start_hash):
        mismatches.append(start_err)
        mismatched_lines.append(start_line)
    if edit.end_ref is not None and (end_err := _check_ref(lines, end_line, end_hash)):
        mismatches.append(end_err)
        mismatched_lines.append(end_line)
    return edit, start_line - 1, end_line - 1


def _apply_ordered_edits(lines: Sequence[str], edits: Sequence[_ResolvedEdit]) -> list[str]:
    ordered = sorted(
        edits,
        key=lambda item: (item.start_idx, 1 if item.op == "insert_after" else 0),
        reverse=True,
    )
    result = list(lines)
    for item in ordered:
        if item.op == "insert_after":
            pos = item.start_idx + 1
            result[pos:pos] = item.replacement
        elif item.op == "delete":
            del result[item.start_idx : item.end_idx + 1]
        else:
            result[item.start_idx : item.end_idx + 1] = item.replacement
    return result


def apply_hashline_edits(original: str, edits: Sequence[HashlineEdit]) -> str:
    """Validate every edit anchor and apply non-overlapping hashline edits bottom-up."""
    if not edits:
        return original
    lines, eol, had_trailing_newline = _split_document(original)
    mismatches: list[str] = []
    mismatched_line_nums: list[int] = []
    parsed = [_validate_edit(lines, edit, mismatches, mismatched_line_nums) for edit in edits]

    if mismatches:
        snippets = _fresh_snippets(lines, mismatched_line_nums)
        detail = "; ".join(mismatches)
        raise HashlineMismatchError(
            f"Hashline mismatch ({detail}). Fresh lines:\n{snippets}",
            mismatches=tuple(mismatches),
            snippets=snippets,
        )

    resolved = [
        _ResolvedEdit(
            edit.op,
            start_idx,
            end_idx,
            [] if edit.op == "delete" else _split_replacement_content(edit.content),
        )
        for edit, start_idx, end_idx in parsed
    ]
    _ensure_no_overlaps(resolved)
    result = _apply_ordered_edits(lines, resolved)
    if not result:
        return ""
    return eol.join(result) + (eol if had_trailing_newline else "")


def _check_pair_overlap(first: _ResolvedEdit, second: _ResolvedEdit) -> None:
    if first.op == "insert_after" and second.op == "insert_after":
        if first.start_idx == second.start_idx:
            raise ValueError(f"Overlapping insert_after edits at line {first.start_idx + 1}.")
        return
    if first.op == "insert_after":
        if second.start_idx <= first.start_idx <= second.end_idx:
            raise ValueError(
                f"Overlapping edits: insert_after line {first.start_idx + 1} "
                f"conflicts with range {second.start_idx + 1}-{second.end_idx + 1}."
            )
        return
    if second.op == "insert_after":
        if first.start_idx <= second.start_idx <= first.end_idx:
            raise ValueError(
                f"Overlapping edits: insert_after line {second.start_idx + 1} "
                f"conflicts with range {first.start_idx + 1}-{first.end_idx + 1}."
            )
        return
    if first.start_idx <= second.end_idx and second.start_idx <= first.end_idx:
        raise ValueError(
            f"Overlapping edits: lines {first.start_idx + 1}-{first.end_idx + 1} "
            f"and {second.start_idx + 1}-{second.end_idx + 1}."
        )


def _ensure_no_overlaps(edits: Sequence[_ResolvedEdit]) -> None:
    for i, first in enumerate(edits):
        for second in edits[i + 1 :]:
            _check_pair_overlap(first, second)


def apply_exact_edit(
    original: str,
    old_string: str,
    new_string: str,
    *,
    replace_all: bool = False,
) -> str:
    """Replace an exact substring once (requiring uniqueness) or everywhere when `replace_all`."""
    if old_string == "":
        raise ValueError("old_string must be non-empty.")
    occurrences = original.count(old_string)
    if occurrences == 0:
        raise ValueError("old_string not found in file.")
    if not replace_all and occurrences > 1:
        raise ValueError(
            f"old_string matched {occurrences} places; pass replace_all=True or include more "
            "surrounding context."
        )
    if replace_all:
        return original.replace(old_string, new_string)
    return original.replace(old_string, new_string, 1)


def unified_diff(path: str, before: str, after: str) -> tuple[str, int, int]:
    """Return `(diff_text, added_lines, removed_lines)` for `before` -> `after` at `path`."""
    before_lines, _, _ = _split_document(before)
    after_lines, _, _ = _split_document(after)
    diff_lines = list(
        difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            lineterm="",
        )
    )
    added = sum(1 for line in diff_lines if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff_lines if line.startswith("-") and not line.startswith("---"))
    return "\n".join(diff_lines), added, removed


def changed_hashline_windows(
    before: str,
    after: str,
    *,
    context: int = _CONTEXT_RADIUS,
    max_lines: int = 40,
) -> str:
    """Return compact `<line>:<hash>|<text>` windows around edited lines in `after` so follow-up
    `CodeEdit` calls do not require an extra `CodeRead` round-trip."""
    before_lines, _, _ = _split_document(before)
    after_lines, _, _ = _split_document(after)
    if not after_lines:
        return ""
    total = len(after_lines)
    ranges: list[tuple[int, int]] = []
    matcher = difflib.SequenceMatcher(None, before_lines, after_lines)
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        start = max(1, j1 + 1 - context)
        end = min(total, max(j1 + 1, j2) + context)
        if ranges and start <= ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], end))
        else:
            ranges.append((start, end))
    if not ranges:
        return ""
    blocks: list[str] = []
    emitted = 0
    for start, end in ranges:
        room = max_lines - emitted
        if room <= 0:
            break
        capped_end = min(end, start + room - 1)
        blocks.append(format_hashlines(after_lines[start - 1 : capped_end], start_line=start))
        emitted += capped_end - start + 1
    return "\n...\n".join(blocks)
