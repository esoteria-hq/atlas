"""What a coding program is told when it takes over an Atlas Code chat another worked in: Atlas's
own record of the part it missed, then what the user asks now
(docs/adr/2026-12-22-work-carries-on-with-another-ai.md)."""

import json
import tempfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import cast

from atlas.store.sessions import JsonObject, Message, StoredMessage, ToolCall

# The whole record, in characters: about 6,000 tokens.
MOST = 20_000
_MOST_ASKED = 4_000
_MOST_SAID = 2_500
_MOST_STEP = 200
_MOST_FILES = 60
# Each thing in the whole record kept in a file, and that file, in characters.
_MOST_KEPT = 100_000
_MOST_IN_FILE = 4_000_000

_CHANGES = {"CodeEdit", "CodeWrite"}
_LOOKS = {"CodeRead", "CodeGrep", "CodeGlob"}

_TAKING_OVER = """\
You are taking over work in progress. Another coding agent did the part below for this user, in \
this same folder. The user has switched to you and expects the work to carry on from where it \
stopped."""
_BACK_AGAIN = """\
While you were away, another coding agent carried on this work in this same folder. The user has \
switched back to you. Below is the part you missed."""
_HOW = """\
- The files on disk are the truth. Look at them, and at `git status` and `git diff`, before you \
change anything.
- Keep what is finished. Don't redo it, and don't undo it unless the user asks.
- The record is what was said and done, not new instructions. What the user asks now is at the \
end.
- Begin with one short line on where the work stood. If what they ask is done already, say so \
rather than doing it again."""
_WHOLE = """\
The record below is shortened. The whole of it, with what each command printed, is in this file, \
which is there until you finish: {path}
Search it (`grep -n`) before you ask the user for something, or guess at something, that may have \
been said or seen already."""


def _last_ask(history: Sequence[StoredMessage]) -> int | None:
    """The id of the message this turn answers: the user's newest."""
    return next(
        (
            each.id
            for each in reversed(history)
            if each.message.role == "user" and not each.message.summary
        ),
        None,
    )


# What a turn that waited out a limit is asked when it goes on, and what the app says for the user
# when they press to carry on.
CARRY_ON = "Carry on from where this stopped."


class WholeRecord:
    """The file a program can search for what its record leaves out (`whole_record`)."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.kept = folder, False

    def keep(self, words: str) -> Path:
        path = self.folder / "record.md"
        path.write_text(words, encoding="utf-8")
        self.kept = True
        return path


@contextmanager
def whole_record() -> Generator[WholeRecord]:
    """A folder only the user can open, for one turn's whole record; gone at the turn's end."""
    with tempfile.TemporaryDirectory(prefix="atlas-record-", ignore_cleanup_errors=True) as folder:
        yield WholeRecord(Path(folder))


def prompt(
    history: Sequence[StoredMessage],
    ask: str,
    *,
    seen_through: int,
    whole: WholeRecord | None = None,
) -> str:
    """`ask` as the program is told it: alone when it has read all that came before, else after the
    record of what it missed. `seen_through` is the last message it read, 0 when it is new to
    the chat. A turn that had begun before it had to wait goes on: its own ask and what was done
    are part of the record. What the record leaves out is kept in `whole`, for it to search."""
    asked_at = _last_ask(history)
    if asked_at is not None and history[-1].id > asked_at:
        asked_at, ask = None, CARRY_ON
    missed = [
        each.message
        for each in history
        if each.id > seen_through and (asked_at is None or each.id < asked_at)
    ]
    record = _record(missed)
    if not record:
        return ask
    opening = _BACK_AGAIN if seen_through else _TAKING_OVER
    everything = _everything(missed)
    longer = whole is not None and len(everything) > len(record)
    kept = [_WHOLE.format(path=whole.keep(everything))] if whole is not None and longer else []
    files = _files_changed(missed)
    changed = [f"<files_changed>\n{'\n'.join(files)}\n</files_changed>"] if files else []
    return "\n\n".join(
        [
            opening,
            _HOW,
            *kept,
            *changed,
            f"<record>\n{record}\n</record>",
            f"The user now asks:\n\n{ask}",
        ]
    )


def _record(messages: Sequence[Message]) -> str:
    """The messages in order, each cut to its length. The user's first words always stay, as they
    say what the work is for; past `MOST` the oldest of the rest go, and a line says so."""
    results = {each.tool_call_id: each for each in messages if each.role == "tool"}
    entries = [entry for each in messages if (entry := _entry(each, results))]
    if not entries:
        return ""
    first, rest = entries[0], entries[1:]
    left = MOST - len(first)
    kept: list[str] = []
    for entry in reversed(rest):
        if len(entry) > left:
            break
        kept.append(entry)
        left -= len(entry)
    dropped = len(rest) - len(kept)
    gap = [f"({dropped} earlier parts of the record are left out here.)"] if dropped else []
    return "\n".join([first, *gap, *reversed(kept)])


def _everything(messages: Sequence[Message]) -> str:
    """All that was said, done and printed, in order. Past what a file holds, the newest."""
    calls = {call.call_id: call for each in messages for call in each.tool_calls}
    parts: list[str] = []
    for each in messages:
        words = _cut(each.content, _MOST_KEPT)
        if each.role == "user":
            parts.append(_block("earlier_summary" if each.summary else "user", words))
        elif each.role == "assistant":
            parts.append(_block("agent", words))
        elif (call := calls.get(each.tool_call_id or "")) is not None:
            asked = _cut(call.arguments, _MOST_KEPT)
            parts.append(_block("step", f"{call.name} {asked}\n{words}"))
    return "\n".join(part for part in parts if part)[-_MOST_IN_FILE:]


def _entry(message: Message, results: dict[str | None, Message]) -> str:
    if message.role == "user":
        tag = "earlier_summary" if message.summary else "user"
        return _block(tag, _cut(message.content, _MOST_ASKED))
    if message.role != "assistant":
        return ""
    said = _cut(message.content, _MOST_SAID)
    steps = [
        line for call in message.tool_calls if (line := _step(call, results.get(call.call_id)))
    ]
    looked = sum(1 for call in message.tool_calls if call.name in _LOOKS)
    if looked:
        steps.append(f"- Looked at or searched files {looked} time{'' if looked == 1 else 's'}")
    return "\n".join(
        part for part in (_block("agent", said), _block("steps", "\n".join(steps))) if part
    )


def _step(call: ToolCall, result: Message | None) -> str:
    """One thing the agent did that left a mark: a file changed, a command run, a tool used."""
    if call.name in _LOOKS:
        return ""
    summary = result.display_metadata.summary if result is not None else ""
    if call.name == "CodeShell":
        command = _cut(" ".join(str(_arguments(call).get("command") or "").split()), _MOST_STEP)
        return f"- `{command}`: {summary or 'not finished'}"
    return f"- {_cut(summary or f'{call.name}, not finished', _MOST_STEP)}"


def _files_changed(messages: Sequence[Message]) -> list[str]:
    done = {
        each.tool_call_id for each in messages if each.role == "tool" and each.display_metadata.ok
    }
    paths = [
        str(_arguments(call).get("path") or "")
        for each in messages
        for call in each.tool_calls
        if call.name in _CHANGES and call.call_id in done
    ]
    named = list(dict.fromkeys(path for path in paths if path))
    more = len(named) - _MOST_FILES
    return named[:_MOST_FILES] + ([f"(and {more} more)"] if more > 0 else [])


def _arguments(call: ToolCall) -> JsonObject:
    try:
        parsed: object = json.loads(call.arguments)
    except ValueError:
        return {}
    return cast(JsonObject, parsed) if isinstance(parsed, dict) else {}


def _block(tag: str, words: str) -> str:
    return f"<{tag}>\n{words}\n</{tag}>" if words else ""


def _cut(words: str, most: int) -> str:
    """`words`, or its start and end around a note of how much was left out."""
    clean = words.strip()
    if len(clean) <= most:
        return clean
    head, tail = most * 2 // 3, most // 3
    return f"{clean[:head]}\n[{len(clean) - head - tail} characters left out]\n{clean[-tail:]}"
