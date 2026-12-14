"""Bounded unified diffs between two text versions of a Doc or Canvas."""

import difflib

from atlas.api.contracts.version_diff import (
    VersionDiffLine,
    VersionDiffLineKind,
    VersionDiffResult,
)

DIFF_LINE_LIMIT = 400


def _classify(raw: str) -> tuple[VersionDiffLineKind, str]:
    if raw.startswith("@@"):
        return ("hunk", raw)
    if raw.startswith("+"):
        return ("add", raw[1:])
    if raw.startswith("-"):
        return ("remove", raw[1:])
    if raw.startswith(" "):
        return ("context", raw[1:])
    return ("context", raw)


def diff_versions(
    before: str, after: str, *, from_version: int, to_version: int
) -> VersionDiffResult:
    """Compute a bounded unified diff from `before` to `after`."""
    raw_lines = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile=f"v{from_version}",
        tofile=f"v{to_version}",
        lineterm="",
        n=2,
    )
    lines: list[VersionDiffLine] = []
    added = 0
    removed = 0
    truncated = False
    for raw in raw_lines:
        if raw.startswith(("--- ", "+++ ")):
            continue
        kind, text = _classify(raw)
        if kind == "add":
            added += 1
        elif kind == "remove":
            removed += 1
        if len(lines) < DIFF_LINE_LIMIT:
            lines.append(VersionDiffLine(kind=kind, text=text))
        else:
            truncated = True
    return VersionDiffResult(
        from_version=from_version,
        to_version=to_version,
        added=added,
        removed=removed,
        lines=lines,
        truncated=truncated,
    )
