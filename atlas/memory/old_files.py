"""The files' lines whatever shape they are in, and the one-time move of Hermes's `§` files into
sections (`convert`), under both files' locks, every line moved in the memory log.

A converted file's old text is kept beside it as `<file>.bak.<time>`. A file Atlas can't decode is
kept the same way and started again empty; one it can't open at all is left alone until the next
try. Each is reported.
"""

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from atlas.memory import log
from atlas.memory.convert import placed
from atlas.memory.files import file_lock, path_of, write_file
from atlas.memory.layout import DEFAULT_SECTION, Line, Target, is_layout, ordered, parse, render

logger = logging.getLogger(__name__)


def lines_of(target: Target, raw: str) -> list[Line]:
    """A file's lines: as the layout reads them, or, for a file still in Hermes's shape (one the
    conversion had to leave), its entries placed within this file."""
    if is_layout(raw):
        return parse(target, raw).lines
    return ordered(
        [
            spot.line if spot.line.target == target else Line(DEFAULT_SECTION[target], spot.was)
            for spot in placed(target, raw)
        ]
    )


def convert_unlocked(*, every_time: bool = False) -> list[str]:
    """Convert what is still in Hermes's shape and give a missing file its empty layout; what it
    couldn't do, in words. The caller holds the snapshot lock; this takes both files' locks, but
    only when a file needs it (or `every_time`, at engine start, so a file it can't open is
    reported), so readers never wait on a writer's file lock for nothing."""
    reports: list[str] = []
    if not every_time and not any(map(_needs_converting, ("user", "memory"))):
        return reports
    with file_lock(path_of("user")), file_lock(path_of("memory")):
        user_raw, memory_raw = _raw("user", reports), _raw("memory", reports)
        memory = _Plan.of("memory", memory_raw)
        user = _Plan.of("user", user_raw)
        to_memory = [(line, was) for line, was in user.moves if line.target == "memory"]
        if user.converting and to_memory and memory.lines is None:
            user, to_memory = _Plan(None, []), []
            reports.append(
                "USER.md is still in its old shape: its preferences and How you sell answers go "
                "to MEMORY.md, which Atlas can't change until it is readable and in its sections."
            )
        if memory.lines is not None and (memory.converting or to_memory):
            lines = list(memory.lines)
            for line, _ in to_memory:
                if not any(
                    (held.section, held.text) == (line.section, line.text) for held in lines
                ):
                    lines.append(line)
            lines = ordered(lines)
            _keep_old(path_of("memory"), memory_raw if memory.converting else None)
            write_file(path_of("memory"), render("memory", lines))
            log.append("memory", _logged(memory.moves), session_id=None, moved_from="memory")
        if user.converting and user.lines is not None:
            _keep_old(path_of("user"), user_raw)
            write_file(path_of("user"), render("user", user.lines))
            stays = [(line, was) for line, was in user.moves if line.target == "user"]
            log.append("user", _logged(stays), session_id=None, moved_from="user")
            log.append("memory", _logged(to_memory), session_id=None, moved_from="user")
        if moved := len(memory.moves) + len(user.moves):
            logger.info("Memory moved into its sections: %d lines", moved)
    for report in reports:
        logger.warning("Memory conversion: %s", report)
    return reports


@dataclass(frozen=True)
class _Plan:
    """What a file will hold (None: it can't be changed now) and the old entries' lines moved
    into it, each with the entry it came from. `converting`: it is in Hermes's shape, or missing."""

    lines: list[Line] | None
    moves: list[tuple[Line, str]]
    converting: bool = False

    @classmethod
    def of(cls, target: Target, raw: str | None) -> "_Plan":
        if raw is None:
            return cls(None, [])
        if is_layout(raw):
            parsed = parse(target, raw)
            return cls(None if parsed.unplaced else parsed.lines, [])
        moves = [(spot.line, spot.was) for spot in placed(target, raw)]
        kept = ordered([line for line, _ in moves if line.target == target])
        return cls(kept, moves, converting=True)


def _keep_old(path: Path, raw: str | None) -> None:
    """A copy of a file in Hermes's shape, `<file>.bak.<time>`, before it is converted: what a
    rollback to a release that reads only that shape puts back."""
    if raw and raw.strip():
        backup = path.with_name(f"{path.name}.bak.{int(time.time())}")  # noqa: TID251 - names a backup file, nothing compares it
        backup.write_text(raw, encoding="utf-8", newline="")


def _needs_converting(target: Target) -> bool:
    """Whether a file is missing, not text, or still in Hermes's shape; not one Atlas can't open,
    which is left alone."""
    path = path_of(target)
    if not path.exists():
        return True
    try:
        return not is_layout(path.read_bytes().decode("utf-8-sig"))
    except UnicodeDecodeError:
        return True
    except OSError:
        return False


def _logged(moved: list[tuple[Line, str]]) -> list[tuple[log.Operation, str, str | None]]:
    return [("move", line.text, was) for line, was in moved]


def _raw(target: Target, reports: list[str]) -> str | None:
    """The file's text ("" when missing), or None when it must be left alone. One that isn't
    text is kept as a `.bak` copy and read as empty."""
    path = path_of(target)
    if not path.exists():
        return ""
    try:
        data = path.read_bytes()
    except OSError as error:
        reports.append(f"{path.name} can't be opened ({error}); it was left as it is.")
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        backup = path.with_name(f"{path.name}.bak.{int(time.time())}")  # noqa: TID251 - names a backup file, nothing compares it
        try:
            backup.write_bytes(data)
        except OSError:
            reports.append(f"{path.name} isn't readable text and couldn't be copied; left as is.")
            return None
        reports.append(f"{path.name} isn't readable text; it was kept as {backup.name}.")
        return ""
