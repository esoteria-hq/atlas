"""Safe bounded consolidation of Hot Memory (USER.md and MEMORY.md): merges near-duplicate lines
and archives stale non-protected lines through the one memory writer so raw history and Undo stay
intact while active prompts stay tight."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from atlas import paths
from atlas.memory import archive, layout
from atlas.memory.evidence import EARLIER_KEPT, parse
from atlas.memory.files import file_lock, read_raw, snapshot_lock, write_file
from atlas.memory.layout import CHAR_LIMIT, RULES, Line, Section, Target
from atlas.memory.log import Operation
from atlas.memory.store import KeptOut, RepChange, change_for_rep

CONSOLIDATE_AT = int(CHAR_LIMIT * 0.75)
MIN_LINES = 6
COOLDOWN_SECONDS = 86_400.0


@dataclass(frozen=True)
class MergeOp:
    """Replace 2+ verbatim lines in one section with a single tighter line."""

    replace: tuple[str, ...]
    into: str


@dataclass(frozen=True)
class ArchiveOp:
    """Move a stale non-protected verbatim line into Archived memory."""

    line: str


@dataclass(frozen=True)
class ConsolidationPlan:
    merges: tuple[MergeOp, ...] = ()
    archive: tuple[ArchiveOp, ...] = ()


@dataclass(frozen=True)
class ConsolidationResult:
    merged: int = 0
    archived: int = 0
    chars_saved: int = 0


def _stamp_path() -> Path:
    return paths.memory_file().with_name(".consolidated.json")


def _last_consolidated(target: Target) -> float:
    raw = read_raw(_stamp_path())
    if not raw:
        return 0.0
    try:
        parsed = json.loads(raw)
    except ValueError:
        return 0.0
    if not isinstance(parsed, dict):
        return 0.0
    value = cast("dict[str, object]", parsed).get(target)
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0.0


def record_consolidated(target: Target, *, now: float) -> None:
    stamp = _stamp_path()
    with file_lock(snapshot_lock()):
        data: dict[str, float] = {}
        raw = read_raw(stamp)
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    data = {
                        str(k): float(v)
                        for k, v in cast("dict[str, object]", parsed).items()
                        if isinstance(v, int | float) and not isinstance(v, bool)
                    }
            except ValueError:
                data = {}
        data[target] = now
        write_file(stamp, json.dumps(data, sort_keys=True))


def needs_consolidation(target: Target, lines: Sequence[Line], *, now: float) -> bool:
    if len(lines) < MIN_LINES:
        return False
    if layout.used(target, list(lines)) < CONSOLIDATE_AT:
        return False
    return (now - _last_consolidated(target)) >= COOLDOWN_SECONDS


def _merged_evidence(matched: Sequence[Line]) -> str:
    parsed = [ev for line in matched if (ev := parse(line.evidence)) is not None]
    if not parsed:
        return ""
    parsed.sort(key=lambda ev: (ev.on, ev.at.timestamp() if ev.at else 0.0), reverse=True)
    newest = parsed[0]
    all_inferred = all(ev.inferred for ev in parsed)
    earlier = [
        lid for ev in parsed for lid in (ev.learning, *ev.earlier) if lid and lid != newest.learning
    ]
    deduped = tuple(dict.fromkeys(earlier))[:EARLIER_KEPT]
    return replace(newest, inferred=all_inferred, earlier=deduped).text()


def _plan_merges(
    target: Target,
    lines: list[Line],
    merges: Sequence[MergeOp],
    used_indices: set[int],
) -> tuple[dict[int, Line | None], list[tuple[Operation, str, str | None]], int]:
    edits: dict[int, Line | None] = {}
    logged: list[tuple[Operation, str, str | None]] = []
    seen_outputs: set[tuple[Section, str]] = set()
    merged_groups = 0
    for op in merges:
        if len(op.replace) < 2:
            continue
        indices = _match_verbatim(lines, op.replace, used_indices)
        if indices is None:
            continue
        matched = [lines[i] for i in indices]
        section = matched[0].section
        if any(line.section != section for line in matched) or RULES[section].single:
            continue
        placed = layout.place(target, op.into, RULES[section].title)
        if isinstance(placed, str) or len(placed.text) >= sum(len(m.text) for m in matched):
            continue
        if _collides(lines, indices, section, placed.text, seen_outputs):
            continue
        edits[indices[0]] = Line(section, placed.text, _merged_evidence(matched))
        logged.append(("replace", placed.text, matched[0].text))
        for extra_idx, extra_line in zip(indices[1:], matched[1:], strict=True):
            edits[extra_idx] = None
            logged.append(("remove", extra_line.text, None))
        used_indices.update(indices)
        seen_outputs.add((section, placed.text))
        merged_groups += 1
    return edits, logged, merged_groups


def _collides(
    lines: Sequence[Line],
    replacing: Sequence[int],
    section: Section,
    text: str,
    seen_outputs: set[tuple[Section, str]],
) -> bool:
    if (section, text) in seen_outputs:
        return True
    replacing_set = set(replacing)
    selling_key = layout.selling_key(text) if section == "how_you_sell" else None
    for i, line in enumerate(lines):
        if i in replacing_set or line.section != section:
            continue
        if line.text == text:
            return True
        if selling_key is not None and layout.selling_key(line.text) == selling_key:
            return True
    return False


def _match_verbatim(
    lines: Sequence[Line], texts: Sequence[str], used_indices: set[int]
) -> list[int] | None:
    found: list[int] = []
    local_used = set(used_indices)
    for text in texts:
        idx = next(
            (i for i, line in enumerate(lines) if i not in local_used and line.text == text),
            None,
        )
        if idx is None:
            return None
        found.append(idx)
        local_used.add(idx)
    return found


def apply_plan(
    target: Target,
    plan: ConsolidationPlan,
    *,
    kept_out: KeptOut,
    now: float,
) -> ConsolidationResult:
    """Apply `plan` atomically to `target` through the one memory writer. Never drops `stays=True`
    lines, never expands character usage, and archives retired non-protected lines with Undo."""
    if not plan.merges and not plan.archive:
        return ConsolidationResult()
    outcome = [ConsolidationResult()]

    def change(lines: list[Line]) -> RepChange:
        before_chars = layout.used(target, lines)
        used_indices: set[int] = set()
        edits, logged, merged_groups = _plan_merges(target, lines, plan.merges, used_indices)
        to_archive: list[archive.Archived] = []
        for op in plan.archive:
            idx = next(
                (
                    i
                    for i, line in enumerate(lines)
                    if i not in used_indices and line.text == op.line
                ),
                None,
            )
            if idx is None or RULES[lines[idx].section].stays:
                continue
            line = lines[idx]
            section_pos = sum(1 for prev in lines[:idx] if prev.section == line.section)
            edits[idx] = None
            used_indices.add(idx)
            to_archive.append(archive.Archived(line, at=section_pos, moved_at=now))
            logged.append(("archive", line.text, None))
        if not edits:
            return RepChange(lines, [])
        updated = [
            new_line for i, line in enumerate(lines) if (new_line := edits.get(i, line)) is not None
        ]
        after_chars = layout.used(target, updated)
        if after_chars >= before_chars:
            return RepChange(lines, [])
        outcome[0] = ConsolidationResult(
            merged=merged_groups,
            archived=len(to_archive),
            chars_saved=before_chars - after_chars,
        )
        return RepChange(updated, logged, archived=tuple(to_archive))

    change_for_rep(
        target,
        change,
        source=None,
        kept_out=kept_out,
        now=now,
    )
    return outcome[0]
