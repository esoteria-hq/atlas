"""YOUR_VOICE.md: how the user writes, read by the GetUserVoice tool on each call, and the user's
own word on it.

`atlas.your_voice` learns it from the user's sent mail and their edits to Atlas's drafts and saves
it here; the file's modification time is when it was learned, on the engine's clock. The user
corrects a line or takes one off ("Not me") in place, the time it was learned kept; their word
(`paths.your_voice_word_file()`: the lines they put their way, the lines they said aren't them)
holds through every save, so a voice learned again leaves out what they took off and keeps what
they wrote.
"""

import json
import os
import tempfile
from collections.abc import Callable, Sequence
from contextlib import suppress
from pathlib import Path
from typing import TypedDict

from atlas import paths
from atlas.memory.sections import voice_line, voice_mark
from atlas.memory.store import MemoryRefused, file_lock
from atlas.memory.threats import first_threat_message

_HEADING = (
    "YOUR VOICE (patterns from sent mail and edits to drafts, for drafts written on the user's"
    " behalf; adapt to the destination and current request. Atlas's own chat stays direct):"
)


class _Word(TypedDict):
    """The rep's word on their voice, line by line as the page shows them."""

    kept: list[str]
    not_me: list[str]


def prompt_block() -> str | None:
    """The YOUR VOICE block, read from disk now; None until a voice is learned."""
    text = _read()
    return f"{_HEADING}\n{text}" if text else None


def text() -> str | None:
    """The voice as learned, without its heading; None until it is."""
    return _read() or None


def forget() -> bool:
    """Delete the voice and the rep's word on it (learned again from the rep's mail later); True
    when there was a voice."""
    with suppress(FileNotFoundError):
        paths.your_voice_word_file().unlink()
    try:
        paths.your_voice_file().unlink()
    except FileNotFoundError:
        return False
    return True


def learned_at() -> float | None:
    """When the voice was learned, in seconds since the epoch; None until it is."""
    path = paths.your_voice_file()
    return path.stat().st_mtime if path.exists() else None


def save(text: str, *, at: float) -> None:
    """Replace the voice at once (a reader never sees half of it), learned at `at`, with the rep's
    word on it: a line they said isn't them left out, the lines they wrote kept at the end."""
    with file_lock(paths.your_voice_file()):
        word = _read_word()
        not_me = {line.casefold() for line in word["not_me"]}
        lines = [
            raw for raw in text.strip().splitlines() if voice_line(raw).casefold() not in not_me
        ]
        shown = {voice_line(raw).casefold() for raw in lines}
        lines += [line for line in word["kept"] if line.casefold() not in shown]
        _write(lines, at)


def correct(line: str, to: str) -> tuple[int, str, str] | None:
    """Put the line that reads `line` the rep's way, where it stands, and keep their way from now
    on: `(where it stood, the line as the file held it, as it holds it now)`, or None when no line
    reads `line`. Raises MemoryRefused("blocked") for words that read as an instruction."""
    if first_threat_message(to):
        raise MemoryRefused("blocked")

    def change(lines: list[str], at: int) -> str:
        raw = lines[at]
        lines[at] = voice_mark(raw) + to
        return lines[at]

    return _change_line(
        line, change, lambda: _keep_word(kept=[to], not_me=[line], let_go=[line], unsaid=[to])
    )


def take_off(line: str) -> tuple[int, str] | None:
    """Take off the line that reads `line` ("Not me") and leave it out from now on: `(where it
    stood, the line as the file held it)`, or None when no line reads it."""

    def change(lines: list[str], at: int) -> str:
        return lines.pop(at)

    done = _change_line(line, change, lambda: _keep_word(not_me=[line], let_go=[line]))
    return None if done is None else (done[0], done[1])


def put_back(raw: str, at: int, *, instead_of: str | None) -> bool:
    """Undo: the line as the file held it back where it stood (`at`), in place of `instead_of`
    when a correction wrote that, and the rep's word on it as before. False when `instead_of`
    isn't there any more."""
    path = paths.your_voice_file()
    with file_lock(path):
        lines = _lines()
        if instead_of is not None:
            if instead_of not in lines:
                return False
            lines[lines.index(instead_of)] = raw
        elif raw not in lines:
            lines.insert(min(at, len(lines)), raw)
        _write(lines, learned_at() or 0.0)
        _keep_word(let_go=[voice_line(instead_of)] if instead_of else [], unsaid=[voice_line(raw)])
    return True


def _change_line(
    line: str, change: Callable[[list[str], int], str], keep_word: Callable[[], None]
) -> tuple[int, str, str] | None:
    """Change the line that reads `line` and keep the rep's word on it, both under the voice's
    lock, so a voice learned meanwhile is saved with that word."""
    path = paths.your_voice_file()
    with file_lock(path):
        lines = _lines()
        at = next((i for i, raw in enumerate(lines) if voice_line(raw) == line), None)
        if at is None:
            return None
        was = lines[at]
        now = change(lines, at)
        _write(lines, learned_at() or 0.0)
        keep_word()
        return at, was, now


def _keep_word(
    *,
    kept: Sequence[str] = (),
    not_me: Sequence[str] = (),
    let_go: Sequence[str] = (),
    unsaid: Sequence[str] = (),
) -> None:
    """Add lines to the rep's word (`kept`, `not_me`), and take `let_go` off what they kept and
    `unsaid` off what they said isn't them."""
    path = paths.your_voice_word_file()
    with file_lock(path):
        word = _read_word()
        word["kept"] = _merged(word["kept"], kept, let_go)
        word["not_me"] = _merged(word["not_me"], not_me, unsaid)
        _write_at_once(path, json.dumps(word, ensure_ascii=False))


def _merged(lines: list[str], more: Sequence[str], less: Sequence[str]) -> list[str]:
    gone = {line.casefold() for line in less}
    kept = [line for line in lines if line.casefold() not in gone]
    return kept + [line for line in more if line.casefold() not in {k.casefold() for k in kept}]


def _read_word() -> _Word:
    try:
        word = json.loads(paths.your_voice_word_file().read_text(encoding="utf-8"))
        return {"kept": list(word["kept"]), "not_me": list(word["not_me"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"kept": [], "not_me": []}


def _lines() -> list[str]:
    return _read().splitlines()


def _write(lines: list[str], at: float) -> None:
    """The voice's lines, learned at `at`."""
    _write_at_once(paths.your_voice_file(), "\n".join(lines).strip() + "\n", at=at)


def _write_at_once(path: Path, text: str, *, at: float | None = None) -> None:
    """Write a temporary file beside `path` (modified at `at`, when given), then move it over:
    a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".your-voice-")
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)
    if at is not None:
        os.utime(temporary, (at, at))
    Path(temporary).replace(path)


def _read() -> str:
    path = paths.your_voice_file()
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""
