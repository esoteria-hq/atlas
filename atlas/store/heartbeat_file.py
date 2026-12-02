"""HEARTBEAT.md, the user's standing checks ("watch for any charge over $100"), one per line, from
OpenClaw's heartbeat: the hourly round runs every one, and a file holding only blank lines,
comments or headings is empty, so the round makes no model call for it. The user can edit it;
Atlas adds a line when asked to keep an eye out for something. At most `MOST_CHARS`, never a
secret (.scratch/proactivity/spec.md)."""

import os
import re

from atlas import paths
from atlas.store.forgetting import Phase, Step

MOST_CHARS = 2000
STARTS_AS = (
    '<!-- Standing checks: one per line, such as "- Watch for any charge over $100". Atlas '
    "runs each one every round; an empty file costs nothing. -->\n"
)
_NOT_A_CHECK = re.compile(r"^\s*(#+\s.*|[-*]\s*(\[ \])?\s*|```.*)?$")


def read() -> str:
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


def add(check: str) -> list[str]:
    """Add one standing check; the same check twice keeps one. ValueError past the size."""
    words = " ".join(check.split())
    if not words:
        raise ValueError("Say the standing check in a few words.")
    if words.casefold() in {each.casefold() for each in checks()}:
        return checks()
    text = read().rstrip("\n") + f"\n- {words}\n"
    if len(text) > MOST_CHARS:
        raise ValueError(f"The standing checks hold at most {MOST_CHARS} characters; remove one.")
    _write(text)
    return checks()


def remove(check: str) -> list[str]:
    """Take out the standing check saying `check`."""
    wanted = " ".join(check.split()).casefold()
    kept = [line for line in read().splitlines() if line.strip().lstrip("-* ").casefold() != wanted]
    _write("\n".join(kept) + "\n")
    return checks()


def forget() -> None:
    """Forget everything: back to how it starts."""
    _write(STARTS_AS)


def _write(text: str) -> None:
    path = paths.heartbeat_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_suffix(".md.tmp")
    staged.write_text(text, encoding="utf-8")
    os.replace(staged, path)


FORGETTING = (Step("heartbeat file", Phase.AFTER_THE_SESSIONS, lambda _: forget()),)
