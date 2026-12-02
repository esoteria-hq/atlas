"""Changing what Atlas knows over /ws (ws.HANDLERS takes them from MEMORY_EDIT_ANSWERS): the
user's edits, removes, undos, new lines and How you sell answers, made by `atlas.memory.rep_word`,
and their Keep or Dismiss of a line Atlas heard (`atlas.memory.heard`), each checked against the
user's Vault (`store.vault.memory_refusal`): memory never repeats a detail it holds. A line the
user adds, corrects, answers or keeps on a "don't relearn" marker's topic is kept and lifts that
marker (`_their_word`), as their word in a chat does; only Undo stays refused there.
A refusal answers MEMORY_REFUSED with the page's word for it as the message (changed, full,
outside, oneSentence, inTheVault, vaultShut), or why in words when the page has none; a request
naming no line or field answers INVALID_PARAMS. A brief note or switch (`memory_briefs`) changes
in the profile's database instead of a memory file."""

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
    MemoryRemoveLineParams,
    MemoryRemoveLineResult,
    MemoryRemoveParams,
    MemoryRestoreParams,
    MemorySaveSellingParams,
    MemoryUndoResult,
)
from atlas.api.contracts.registry_memory import (
    MEMORY_ADD_LINE,
    MEMORY_DISMISS_HEARD,
    MEMORY_EDIT,
    MEMORY_FIX_LINE,
    MEMORY_KEEP_HEARD,
    MEMORY_REMOVE,
    MEMORY_REMOVE_LINE,
    MEMORY_RESTORE,
    MEMORY_SAVE_SELLING,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.forgotten_topics import Topic
from atlas.memory import daily, heard, rep_word
from atlas.memory.store import KeptOut, MemoryRefused, Refusal
from atlas.store import brief_notes, rolodex_forgotten, vault

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# What a refusal the page has no word for says.
_SAID: dict[Refusal, str] = {
    "unreadable": "Atlas can't read that memory file right now, so nothing was changed.",
    "blocked": "Atlas doesn't keep words that read as instructions to it.",
    "credential": "Atlas never keeps a password, key or other service credential in memory.",
}


def _now(connection: RpcConnection) -> datetime:
    """Now on the engine's clock, in the user's time zone: the day a learning is the user's."""
    return connection.accounts.clock().astimezone(config.rep_timezone() or UTC)


def _kept_out(connection: RpcConnection) -> KeptOut:
    return partial(vault.memory_refusal, connection.database)


def _their_word(connection: RpcConnection, *lines: str) -> None:
    """The user kept `lines` on What Atlas knows in their own words: each "don't relearn" marker
    with a topic one of them is on is lifted, so Atlas uses and updates the line again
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
        now = connection.accounts.clock().timestamp()
        return MemoryUndoResult(
            undo=_changing(lambda: memory_briefs.forget(connection.database, params.id, now))
        )
    return MemoryUndoResult(
        undo=_changing(lambda: rep_word.remove(params.id, kept_out=_kept_out(connection)))
    )


async def restore(connection: RpcConnection, params: MemoryRestoreParams) -> MemoryChangedResult:
    if brief_notes.undoes(params.undo):
        now = connection.accounts.clock().timestamp()
        _changing(lambda: brief_notes.restore(connection.database, params.undo, now=now))
    else:

        def kept_out(texts: list[str]) -> Refusal | None:
            if any(rolodex_forgotten.topics_in(connection.database, text) for text in texts):
                return "changed"
            return vault.memory_refusal(connection.database, texts)

        _changing(lambda: rep_word.restore(params.undo, kept_out=kept_out))
    return MemoryChangedResult()


async def add_line(connection: RpcConnection, params: MemoryAddLineParams) -> MemoryAddLineResult:
    at = _now(connection)
    added = _changing(
        lambda: rep_word.add_line(params.file, params.text, at=at, kept_out=_kept_out(connection))
    )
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
    kept_out = _kept_out(connection)
    undo = _changing(lambda: rep_word.remove_line(params.file, params.text, kept_out=kept_out))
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
    _changing(lambda: heard.keep(params.key, kept_out=_kept_out(connection)))
    if heard_line is not None:
        _their_word(connection, heard_line.learning)
    return MemoryChangedResult()


async def dismiss_heard(_: RpcConnection, params: MemoryHeardParams) -> MemoryChangedResult:
    _changing(lambda: heard.dismiss(params.key))
    return MemoryChangedResult()


MEMORY_EDIT_ANSWERS = (
    answered_by(MEMORY_EDIT, edit),
    answered_by(MEMORY_REMOVE, remove),
    answered_by(MEMORY_RESTORE, restore),
    answered_by(MEMORY_ADD_LINE, add_line),
    answered_by(MEMORY_FIX_LINE, fix_line),
    answered_by(MEMORY_REMOVE_LINE, remove_line),
    answered_by(MEMORY_SAVE_SELLING, save_selling),
    answered_by(MEMORY_KEEP_HEARD, keep_heard),
    answered_by(MEMORY_DISMISS_HEARD, dismiss_heard),
)
