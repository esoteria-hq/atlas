"""Changing what Atlas knows over /ws: the user's edits, removes, undos and new lines."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING

from atlas import config
from atlas.api import memory_briefs
from atlas.api.contracts.memory_edits import (
    MemoryAddLineParams,
    MemoryAddLineResult,
    MemoryChangedResult,
    MemoryEditParams,
    MemoryFixLineParams,
    MemoryHeardParams,
    MemoryRefreshVoiceParams,
    MemoryRefreshVoiceResult,
    MemoryRemoveLineParams,
    MemoryRemoveLineResult,
    MemoryRemoveParams,
    MemoryRestoreParams,
    MemorySaveSellingParams,
    MemoryUndoResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.forgotten_topics import Topic
from atlas.memory import daily, heard, rep_word
from atlas.memory.store import KeptOut, MemoryRefused, Refusal
from atlas.store import brief_notes, rolodex_forgotten, vault

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_SAID: dict[Refusal, str] = {
    "unreadable": "Atlas can't read that memory file right now, so nothing was changed.",
    "blocked": "Atlas doesn't keep words that read as instructions to it.",
    "credential": "Atlas never keeps a password, key or other service credential in memory.",
}


def _now(connection: RpcConnection) -> datetime:
    return connection.accounts.clock().astimezone(config.rep_timezone() or UTC)


def _kept_out(connection: RpcConnection) -> KeptOut:
    return partial(vault.memory_refusal, connection.database)


def _their_word(connection: RpcConnection, *lines: str) -> None:
    """Lift the "don't relearn" markers on the topics of the `lines` the user kept
    (docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md)."""
    database = connection.database
    lifted = [
        marker.id
        for marker in rolodex_forgotten.markers(database)
        if any(Topic(topic).holds(line) for topic in marker.topics for line in lines)
    ]
    if lifted:
        rolodex_forgotten.lift(database, lifted)


def _changing[T](change: Callable[[], T]) -> T:
    try:
        return change()
    except MemoryRefused as refused:
        said = _SAID.get(refused.refusal, refused.refusal)
        raise RpcError(RpcErrorCode.MEMORY_REFUSED, said) from refused
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def edit(connection: RpcConnection, params: MemoryEditParams) -> MemoryChangedResult:
    if memory_briefs.owns(params.id):
        _changing(lambda: memory_briefs.edit(connection.database, params.id, params.text))
    else:
        _changing(
            lambda: rep_word.edit(
                params.id, params.text, at=_now(connection), kept_out=_kept_out(connection)
            )
        )
        if not params.id.startswith("voice:"):
            _their_word(connection, params.text)
    return MemoryChangedResult()


async def remove(connection: RpcConnection, params: MemoryRemoveParams) -> MemoryUndoResult:
    if memory_briefs.owns(params.id):
        now = connection.now()
        return MemoryUndoResult(
            undo=_changing(lambda: memory_briefs.forget(connection.database, params.id, now))
        )
    return MemoryUndoResult(
        undo=_changing(
            lambda: rep_word.remove(params.id, at=_now(connection), kept_out=_kept_out(connection))
        )
    )


async def restore(connection: RpcConnection, params: MemoryRestoreParams) -> MemoryChangedResult:
    if brief_notes.undoes(params.undo):
        now = connection.now()
        _changing(lambda: brief_notes.restore(connection.database, params.undo, now=now))
    else:

        def kept_out(texts: list[str]) -> Refusal | None:
            if any(rolodex_forgotten.topics_in(connection.database, text) for text in texts):
                return "changed"
            return vault.memory_refusal(connection.database, texts)

        at = _now(connection)
        _changing(lambda: rep_word.restore(params.undo, at=at, kept_out=kept_out))
    return MemoryChangedResult()


async def add_line(connection: RpcConnection, params: MemoryAddLineParams) -> MemoryAddLineResult:
    at = _now(connection)
    added = _changing(
        lambda: rep_word.add_line(params.file, params.text, at=at, kept_out=_kept_out(connection))
    )
    if params.file != "voice":
        _their_word(connection, params.text)
    return MemoryAddLineResult(added=added)


async def fix_line(connection: RpcConnection, params: MemoryFixLineParams) -> MemoryUndoResult:
    at = _now(connection)
    kept_out = _kept_out(connection)
    undo = _changing(
        lambda: rep_word.fix_line(params.file, params.line, params.to, at=at, kept_out=kept_out)
    )
    if params.file != "voice":
        _their_word(connection, params.to)
    return MemoryUndoResult(undo=undo)


async def remove_line(
    connection: RpcConnection, params: MemoryRemoveLineParams
) -> MemoryRemoveLineResult:
    at, kept_out = _now(connection), _kept_out(connection)
    undo = _changing(
        lambda: rep_word.remove_line(params.file, params.text, at=at, kept_out=kept_out)
    )
    return MemoryRemoveLineResult(undo=undo)


async def save_selling(
    connection: RpcConnection, params: MemorySaveSellingParams
) -> MemoryChangedResult:
    at = _now(connection)
    kept_out = _kept_out(connection)
    _changing(lambda: rep_word.save_selling(params.key, params.value, at=at, kept_out=kept_out))
    _their_word(connection, params.value)
    return MemoryChangedResult()


async def keep_heard(connection: RpcConnection, params: MemoryHeardParams) -> MemoryChangedResult:
    heard_line = daily.find([params.key]).get(params.key)
    now = connection.now()
    _changing(lambda: heard.keep(params.key, now=now, kept_out=_kept_out(connection)))
    if heard_line is not None:
        _their_word(connection, heard_line.learning)
    return MemoryChangedResult()


async def dismiss_heard(
    connection: RpcConnection, params: MemoryHeardParams
) -> MemoryChangedResult:
    now = connection.now()
    _changing(lambda: heard.dismiss(params.key, now=now))
    return MemoryChangedResult()


async def refresh_voice(
    connection: RpcConnection, _: MemoryRefreshVoiceParams
) -> MemoryRefreshVoiceResult:
    return MemoryRefreshVoiceResult(status=connection.your_voice.refresh_now())


MEMORY_EDIT_ANSWERS = (
    rpc("memory.edit", edit, "Put a line of the overview (by its id) in the user's words."),
    rpc(
        "memory.remove",
        remove,
        ("Remove a line of the overview (by its id); the memory log keeps it for Undo."),
    ),
    rpc(
        "memory.restore",
        restore,
        "Undo a remove or a correction: the line back where and as it was.",
    ),
    rpc(
        "memory.add_line",
        add_line,
        "Keep a new line in About you, Context, Preferences, Facts or Your voice.",
    ),
    rpc("memory.fix_line", fix_line, "Correct a line of a memory file, by its words."),
    rpc(
        "memory.remove_line",
        remove_line,
        "Remove a line of a memory file, by its words (Your voice's Not me).",
    ),
    rpc(
        "memory.save_selling", save_selling, "Answer one How you sell field; empty words clear it."
    ),
    rpc(
        "memory.keep_heard",
        keep_heard,
        ("Keep a line Atlas heard from someone else: it enters its file, still theirs."),
    ),
    rpc(
        "memory.dismiss_heard",
        dismiss_heard,
        ("Dismiss a line Atlas heard from someone else: it leaves Heard, not yet kept."),
    ),
    rpc(
        "memory.refresh_voice",
        refresh_voice,
        ("Refresh Your voice now from sent mail and edited drafts, preserving user rules."),
    ),
)
