"""YOUR_VOICE.md: how the user writes, read by the GetUserVoice tool on each call, and the user's
own word on it.
"""

import json
import os
import tempfile
from collections.abc import Callable, Sequence
from contextlib import suppress
from pathlib import Path
from typing import TypedDict, cast

from atlas import paths
from atlas.memory.credentials import holds_a_credential
from atlas.memory.files import read_raw
from atlas.memory.sections import voice_line, voice_mark
from atlas.memory.store import KeptOut, MemoryRefused, file_lock
from atlas.memory.threats import first_threat_message

_HEADING = (
    "YOUR VOICE (patterns from sent mail and edits to drafts, for drafts written on the user's"
    " behalf; adapt to the destination and current request. Atlas's own chat stays direct):"
)


class _Word(TypedDict):
    kept: list[str]
    not_me: list[str]


def prompt_block() -> str | None:
    """The YOUR VOICE block, read from disk now; None until a voice is learned."""
    text = _read()
    return f"{_HEADING}\n{text}" if text else None


def text() -> str | None:
    """The voice as learned, without its heading; None until it is."""
    return _read() or None


def read_strict() -> str:
    """The voice on disk ("" when missing); raises MemoryRefused("unreadable") when unreadable."""
    raw = read_raw(paths.your_voice_file())
    if raw is None:
        raise MemoryRefused("unreadable")
    return raw.strip()


def forget() -> bool:
    """Delete the voice and the user's word on it; True when there was a voice."""
    with file_lock(paths.your_voice_file()), file_lock(paths.your_voice_word_file()):
        with suppress(FileNotFoundError):
            paths.your_voice_word_file().unlink()
        try:
            paths.your_voice_file().unlink()
        except FileNotFoundError:
            return False
        return True


def forget_holding(forgotten: Callable[[str], bool]) -> None:
    """Remove lines matching `forgotten` from YOUR_VOICE.md and the user's word on it."""
    voice_path = paths.your_voice_file()
    word_path = paths.your_voice_word_file()
    first_error: Exception | None = None
    with file_lock(voice_path), file_lock(word_path):
        if voice_path.exists():
            try:
                raw = voice_path.read_text(encoding="utf-8")
                lines = raw.splitlines()
                kept = [line for line in lines if not forgotten(voice_line(line))]
                if kept != lines:
                    if kept:
                        _write(kept, learned_at() or 0.0)
                    else:
                        with suppress(FileNotFoundError):
                            voice_path.unlink()
            except (OSError, UnicodeDecodeError) as exc:
                first_error = exc
        if word_path.exists():
            try:
                word = _read_word_strict()
                kept_word = {
                    "kept": [line for line in word["kept"] if not forgotten(line)],
                    "not_me": [line for line in word["not_me"] if not forgotten(line)],
                }
                if kept_word != word:
                    _write_at_once(word_path, json.dumps(kept_word, ensure_ascii=False))
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                first_error = first_error or exc
    if first_error is not None:
        raise first_error


def holding(forgotten: Callable[[str], bool]) -> bool:
    """Whether YOUR_VOICE.md or the user's word on it still holds `forgotten` (or is unreadable)."""
    voice_path = paths.your_voice_file()
    if voice_path.exists():
        try:
            raw = voice_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return True
        if any(forgotten(voice_line(line)) for line in raw.splitlines()):
            return True
    word_path = paths.your_voice_word_file()
    if word_path.exists():
        try:
            word = _read_word_strict()
        except (OSError, ValueError, KeyError, TypeError):
            return True
        return any(forgotten(line) for line in (*word["kept"], *word["not_me"]))
    return False


def learned_at() -> float | None:
    """When the voice was learned, in seconds since the epoch; None until it is."""
    path = paths.your_voice_file()
    return path.stat().st_mtime if path.exists() else None


def save(text: str, *, at: float) -> None:
    """Replace the voice at once, learned at `at`, with the user's word on it: a line they said
    isn't them left out, the lines they wrote kept at the end."""
    with file_lock(paths.your_voice_file()), file_lock(paths.your_voice_word_file()):
        word = _read_word_for_write()
        not_me = {line.casefold() for line in word["not_me"]}
        lines = [
            raw for raw in text.strip().splitlines() if voice_line(raw).casefold() not in not_me
        ]
        shown = {voice_line(raw).casefold() for raw in lines}
        lines += [line for line in word["kept"] if line.casefold() not in shown]
        _write(lines, at)


def validate(line: str) -> None:
    """Raise MemoryRefused if `line` holds a threat or service credential."""
    if first_threat_message(line):
        raise MemoryRefused("blocked")
    if holds_a_credential(line):
        raise MemoryRefused("credential")


def add(line: str, *, at: float) -> bool:
    """Keep a writing rule the user added themselves in YOUR_VOICE.md and preserve it across future
    voice refreshes. False when the voice already has that line (case-insensitively)."""
    validate(line)
    with file_lock(paths.your_voice_file()), file_lock(paths.your_voice_word_file()):
        lines = _lines()
        word = _read_word_for_write()
        shown = {voice_line(raw).casefold() for raw in lines}
        if line.casefold() in shown:
            _write_word(word, kept=[line], unsaid=[line])
            return False
        lines.append(line)
        _write(lines, learned_at() or at)
        _write_word(word, kept=[line], unsaid=[line])
        return True


def correct(
    line: str, to: str, *, kept_out: KeptOut = lambda _: None
) -> tuple[int, str, str] | None:
    """Put the line that reads `line` the user's way, where it stands, and keep their way from
    now on: `(where it stood, the line as the file held it, as it holds it now)`, or None when no
    line reads `line`. Raises MemoryRefused for threats, credentials or Vault-protected words."""
    if first_threat_message(to):
        raise MemoryRefused("blocked")
    if holds_a_credential(to):
        raise MemoryRefused("credential")
    if (refusal := kept_out([to])) is not None:
        raise MemoryRefused(refusal)

    def change(lines: list[str], at: int) -> str:
        raw = lines[at]
        lines[at] = voice_mark(raw) + to
        return lines[at]

    return _change_line(
        line,
        change,
        lambda word: _write_word(word, kept=[to], not_me=[line], let_go=[line], unsaid=[to]),
    )


def take_off(line: str) -> tuple[int, str] | None:
    """Take off the line that reads `line` ("Not me") and leave it out from now on: `(where it
    stood, the line as the file held it)`, or None when no line reads it."""

    def change(lines: list[str], at: int) -> str:
        return lines.pop(at)

    done = _change_line(line, change, lambda word: _write_word(word, not_me=[line], let_go=[line]))
    return None if done is None else (done[0], done[1])


def put_back(raw: str, at: int, *, instead_of: str | None) -> bool:
    """Undo: the line as the file held it back where it stood (`at`), in place of `instead_of`
    when a correction wrote that, and the user's word on it as before. False when `instead_of`
    isn't there any more."""
    with file_lock(paths.your_voice_file()), file_lock(paths.your_voice_word_file()):
        lines = _lines()
        word = _read_word_for_write()
        if instead_of is not None:
            if instead_of not in lines:
                return False
            lines[lines.index(instead_of)] = raw
        elif raw not in lines:
            lines.insert(min(at, len(lines)), raw)
        _write(lines, learned_at() or 0.0)
        _write_word(
            word,
            let_go=[voice_line(instead_of)] if instead_of else [],
            unsaid=[voice_line(raw)],
        )
    return True


def _change_line(
    line: str,
    change: Callable[[list[str], int], str],
    keep_word: Callable[[_Word], None],
) -> tuple[int, str, str] | None:
    with file_lock(paths.your_voice_file()), file_lock(paths.your_voice_word_file()):
        lines = _lines()
        word = _read_word_for_write()
        at = next((i for i, raw in enumerate(lines) if voice_line(raw) == line), None)
        if at is None:
            return None
        was = lines[at]
        now = change(lines, at)
        _write(lines, learned_at() or 0.0)
        keep_word(word)
        return at, was, now


def _write_word(
    word: _Word,
    *,
    kept: Sequence[str] = (),
    not_me: Sequence[str] = (),
    let_go: Sequence[str] = (),
    unsaid: Sequence[str] = (),
) -> None:
    updated: _Word = {
        "kept": _merged(word["kept"], kept, let_go),
        "not_me": _merged(word["not_me"], not_me, unsaid),
    }
    _write_at_once(paths.your_voice_word_file(), json.dumps(updated, ensure_ascii=False))


def _merged(lines: list[str], more: Sequence[str], less: Sequence[str]) -> list[str]:
    gone = {line.casefold() for line in less}
    kept = [line for line in lines if line.casefold() not in gone]
    return kept + [line for line in more if line.casefold() not in {k.casefold() for k in kept}]


def _read_word_strict() -> _Word:
    parsed: object = json.loads(paths.your_voice_word_file().read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("Voice word file must hold a JSON object.")
    word = cast(dict[str, object], parsed)
    kept = word["kept"]
    not_me = word["not_me"]
    if not isinstance(kept, list) or not isinstance(not_me, list):
        raise ValueError("Voice word lists must be JSON arrays.")
    kept_items = cast(list[object], kept)
    not_me_items = cast(list[object], not_me)
    if not all(isinstance(item, str) for item in kept_items) or not all(
        isinstance(item, str) for item in not_me_items
    ):
        raise ValueError("Voice word entries must be strings.")
    return {
        "kept": [cast(str, item) for item in kept_items],
        "not_me": [cast(str, item) for item in not_me_items],
    }


def _read_word_for_write() -> _Word:
    try:
        return _read_word_strict()
    except FileNotFoundError:
        return {"kept": [], "not_me": []}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise MemoryRefused("unreadable") from error


def _lines() -> list[str]:
    return read_strict().splitlines()


def _write(lines: list[str], at: float) -> None:
    _write_at_once(paths.your_voice_file(), "\n".join(lines).strip() + "\n", at=at)


def _write_at_once(path: Path, text: str, *, at: float | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".your-voice-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        if at is not None:
            os.utime(temporary, (at, at))
        Path(temporary).replace(path)
    except BaseException:
        with suppress(OSError):
            Path(temporary).unlink()
        raise


def _read() -> str:
    path = paths.your_voice_file()
    try:
        return path.read_text(encoding="utf-8").strip() if path.exists() else ""
    except (OSError, UnicodeDecodeError):
        return ""
