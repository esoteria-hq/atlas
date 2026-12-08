"""HEARTBEAT.md, the user's standing checks ("watch for any charge over $100"), one per line, from
OpenClaw's heartbeat: the hourly round runs every one, and a file holding only blank lines,
comments or headings is empty, so the round makes no model call for it. The user can edit it;
Atlas adds a line when asked to keep an eye out for something. At most `MOST_CHARS`, never a
secret.

A work area's check (what the user asked its page's Tune to bring them) is a line led by the area's
name and Tune's mark, "- Marketing (Tune): Watch Fieldline's pricing page", one per area. The area
stays in the line, not beside the file, so the round and the Decision model read it as the user
would and the user can edit it by hand. Only Tune writes the mark: a check the user typed that
starts with an area's name, "Sales: send me weekly numbers", is no area's, so saving Sales' Tune
leaves it."""

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from atlas import paths
from atlas.memory.files import file_lock
from atlas.store.forgetting import Phase, Step
from atlas.work_areas import WorkArea

MOST_CHARS = 2000
STARTS_AS = (
    '<!-- Standing checks: one per line, such as "- Watch for any charge over $100". Atlas '
    "runs each one every round; an empty file costs nothing. -->\n"
)
_NOT_A_CHECK = re.compile(r"^\s*(#+\s.*|[-*]\s*(\[ \])?\s*|```.*)?$")
NAMES: dict[WorkArea, str] = {
    "make": "Make",
    "sales": "Sales",
    "marketing": "Marketing",
    "finance": "Finance",
    "operations": "Operations",
}
_BY_NAME: dict[str, WorkArea] = {name.casefold(): area for area, name in NAMES.items()}
_TUNES = re.compile(r"(?P<name>\w+) \(Tune\):(?P<words>.*)", re.I)


@dataclass(frozen=True)
class Check:
    """One standing check: the user's words, and the work area whose check it is."""

    words: str
    area: WorkArea | None


def read() -> str:
    with file_lock(paths.heartbeat_file()):
        return _read_unlocked()


def _read_unlocked() -> str:
    try:
        return paths.heartbeat_file().read_text(encoding="utf-8")
    except FileNotFoundError:
        return STARTS_AS


def checks(text: str | None = None) -> list[str]:
    """The standing checks, without comments, headings or empty list marks."""
    body = re.sub(r"<!--.*?-->", "", read() if text is None else text, flags=re.S)
    return [
        line.strip().lstrip("-* ").strip()
        for line in body.splitlines()
        if not _NOT_A_CHECK.fullmatch(line)
    ]


def kept(text: str | None = None) -> list[Check]:
    """The standing checks, each with its area when Tune wrote its line."""
    return [_parsed(line) for line in checks(text)]


def add(check: str, area: WorkArea | None = None) -> list[str]:
    """Add one standing check; the same check twice keeps one. With an area, it replaces that
    area's check. ValueError past the size."""
    words = " ".join(check.split())
    if not words:
        raise ValueError("Say the standing check in a few words.")
    line = _line(words, area)
    with file_lock(paths.heartbeat_file()):
        current = _read_unlocked()
        if line.casefold() in {each.casefold() for each in checks(current)}:
            return checks(current)
        lines = current.splitlines()
        if area is not None:
            lines = [
                each for each in lines if _NOT_A_CHECK.fullmatch(each) or _area_of(each) != area
            ]
        text = "\n".join(lines).rstrip("\n") + f"\n- {line}\n"
        if len(text) > MOST_CHARS:
            raise ValueError(
                f"The standing checks hold at most {MOST_CHARS} characters; remove one."
            )
        _write_unlocked(text)
        return checks(text)


def remove(check: str, area: WorkArea | None = None) -> list[str]:
    """Take out the standing check saying `check`, the area's with an area."""
    wanted = _line(" ".join(check.split()), area).casefold()
    with file_lock(paths.heartbeat_file()):
        left = [
            line
            for line in _read_unlocked().splitlines()
            if line.strip().lstrip("-* ").casefold() != wanted
        ]
        text = "\n".join(left) + "\n"
        _write_unlocked(text)
        return checks(text)


def _line(words: str, area: WorkArea | None) -> str:
    return words if area is None else f"{NAMES[area]} (Tune): {words}"


def _parsed(line: str) -> Check:
    tuned = _TUNES.fullmatch(line)
    area = _BY_NAME.get(tuned["name"].casefold()) if tuned else None
    words = tuned["words"].strip() if tuned else ""
    return Check(words, area) if area and words else Check(line, None)


def _area_of(line: str) -> WorkArea | None:
    return _parsed(line.strip().lstrip("-* ").strip()).area


def forget() -> None:
    with file_lock(paths.heartbeat_file()):
        _write_unlocked(STARTS_AS)


def _write_unlocked(text: str) -> None:
    path = paths.heartbeat_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".heartbeat-")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


FORGETTING = (Step("heartbeat file", Phase.AFTER_THE_SESSIONS, lambda _: forget()),)
