"""Forget on What Atlas knows over /ws (memory.forget, memory.markers, memory.remove_marker).

See docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from atlas.api.contracts.memory_edits import (
    ForgetStore,
    MemoryChangedResult,
    MemoryForgetParams,
    MemoryForgetResult,
    MemoryMarker,
    MemoryMarkersParams,
    MemoryMarkersResult,
    MemoryRemoveMarkerParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.harness import conversation_notes
from atlas.memory import forget as memory_forget
from atlas.memory import your_voice
from atlas.memory.forget import Forgetting
from atlas.store import (
    brief_notes,
    glances,
    rolodex_forget,
    rolodex_forgotten,
    rolodex_notes,
    suggestion_events,
)
from atlas.store.rolodex_forgotten import Marker, whole_words
from atlas.store.rolodex_pages import Refused, edit_day

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

logger = logging.getLogger(__name__)

_WHY = "a line the user forgot on What Atlas knows"


async def forget(connection: RpcConnection, params: MemoryForgetParams) -> MemoryForgetResult:
    words = params.text.strip()
    if not words or "\n" in words or "\r" in words:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Forget takes one line's words")
    database = connection.database
    forgetting = memory_forget.of_line(words)
    now = connection.accounts.clock().timestamp()
    marker = rolodex_forgotten.keep_marker(database, forgetting.topics, now=now)
    forgetting = forgetting.with_topics(marker.topics)
    patterns = [topic.line_pattern() for topic in forgetting.topics]
    try:
        memory_forget.purge(forgetting, now=now)
    except (OSError, RuntimeError) as error:
        logger.warning("Forget: a memory store couldn't be rewritten: %s", error)
    try:
        rolodex_forget.forget(
            lines=forgetting.wordings,
            pages=[],
            why=_WHY,
            today=edit_day(now),
            patterns=patterns,
        )
    except (Refused, OSError) as error:
        logger.warning("Forget: the Rolodex couldn't be rewritten: %s", error)
    rolodex_notes.forget_holding(database, forgetting.holds)
    brief_notes.forget_holding(database, forgetting.holds)
    try:
        your_voice.forget_holding(forgetting.holds)
    except (OSError, ValueError, KeyError, TypeError) as error:
        logger.warning("Forget: YOUR_VOICE couldn't be rewritten: %s", error)
    glances.forget_holding(database, forgetting.mentioned_in, words=_stems(forgetting))
    suggestion_events.forget_holding(database, _named_by(forgetting))
    still_shown = conversation_notes.forget_shown(database, forgetting.holds)
    still_in = _still_in(connection, forgetting)
    return MemoryForgetResult(
        marker=_shown(marker), still_in=[*still_in, *(["open chats"] if still_shown else [])]
    )


def _still_in(connection: RpcConnection, forgetting: Forgetting) -> list[ForgetStore]:
    held: list[ForgetStore] = [*memory_forget.still_holding(forgetting)]
    named = _named_by(forgetting)
    if any(named(text) for _, text in rolodex_forget.exported_files()):
        held.append("Rolodex")
    if rolodex_notes.holding(connection.database, forgetting.holds):
        held.append("Rolodex notes")
    if your_voice.holding(forgetting.holds):
        held.append("YOUR_VOICE.md")
    if glances.holding(connection.database, forgetting.mentioned_in, words=_stems(forgetting)):
        held.append("Glances")
    return held


async def markers(connection: RpcConnection, _: MemoryMarkersParams) -> MemoryMarkersResult:
    return MemoryMarkersResult(
        markers=[_shown(each) for each in rolodex_forgotten.markers(connection.database)]
    )


async def remove_marker(
    connection: RpcConnection, params: MemoryRemoveMarkerParams
) -> MemoryChangedResult:
    if any(each.id == params.id for each in rolodex_forgotten.markers(connection.database)):
        rolodex_forgotten.lift(connection.database, [params.id])
    return MemoryChangedResult()


def _named_by(forgetting: Forgetting) -> Callable[[str], bool]:
    patterns = [
        *(topic.line_pattern() for topic in forgetting.topics),
        *map(whole_words, forgetting.wordings),
    ]
    return lambda text: any(pattern.search(text) for pattern in patterns)


def _stems(forgetting: Forgetting) -> list[str]:
    return list(dict.fromkeys(stem for topic in forgetting.topics for stem in topic.stems))


def _shown(marker: Marker) -> MemoryMarker:
    return MemoryMarker(
        id=marker.id, topic=marker.topics[0], topics=list(marker.topics), at=marker.at
    )


MEMORY_FORGET_ANSWERS = (
    rpc(
        "memory.forget",
        forget,
        (
            "Forget a line everywhere, History and the Rolodex included, keeping a"
            " don't-relearn marker; checked after."
        ),
    ),
    rpc("memory.markers", markers, "The don't-relearn markers Forget kept."),
    rpc(
        "memory.remove_marker",
        remove_marker,
        "Remove a don't-relearn marker: Atlas may learn that topic again.",
    ),
)
