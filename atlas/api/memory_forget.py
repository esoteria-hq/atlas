"""Forget on What Atlas knows over /ws (memory.forget, memory.markers, memory.remove_marker;
.scratch/atlas-memory/spec.md, Remove and Forget;
docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md).

Forget finds every wording the line had in the memory log, before and after the forgotten one,
and keeps one "don't relearn" marker for all their topics first, so every writer that checks
markers refuses each of them from then on. It then takes the words, every wording and every line
on their topics out of the memory stores (`atlas.memory.forget`), the Rolodex's pages and their
History (`rolodex_forget.forget`), its notes and the Glances that hold them
(`glances.forget_holding`), the suggestions shown and picked that name them with every kept
starter and page suggestion (`suggestion_events.forget_holding`), and out of what sessions were
shown of memory: their Task notes' copies of it and their frozen prompts, built again
(`conversation_notes.forget_shown`; the chats' own messages stay). It then reads every store
again and names those still holding them: the page says "forgotten" only when it names none.
Running it again, from any of the line's wordings, ends the same, with the one marker, and takes
every topic that marker kept, so a Forget a store stopped halfway is finished by the next one,
though the memory log no longer names the line's other wordings.
"""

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
from atlas.api.contracts.registry_memory import MEMORY_FORGET, MEMORY_MARKERS, MEMORY_REMOVE_MARKER
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.harness import conversation_notes
from atlas.memory import forget as memory_forget
from atlas.memory.forget import Forgetting
from atlas.store import (
    glances,
    rolodex_forget,
    rolodex_forgotten,
    rolodex_notes,
    suggestion_events,
)
from atlas.store.rolodex_forgotten import Marker, whole_words
from atlas.store.rolodex_pages import Refused

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

logger = logging.getLogger(__name__)

# The Rolodex's commit, which names no forgotten words.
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
        memory_forget.purge(forgetting)
    except (OSError, RuntimeError) as error:
        logger.warning("Forget: a memory store couldn't be rewritten: %s", error)
    try:
        rolodex_forget.forget(lines=forgetting.wordings, pages=[], why=_WHY, patterns=patterns)
    except (Refused, OSError) as error:
        logger.warning("Forget: the Rolodex couldn't be rewritten: %s", error)
    rolodex_notes.forget_holding(database, forgetting.holds)
    glances.forget_holding(database, forgetting.mentioned_in, words=_stems(forgetting))
    suggestion_events.forget_holding(database, _named_by(forgetting))
    still_shown = conversation_notes.forget_shown(database, forgetting.holds)
    still_in = _still_in(connection, forgetting)
    return MemoryForgetResult(
        marker=_shown(marker), still_in=[*still_in, *(["open chats"] if still_shown else [])]
    )


def _still_in(connection: RpcConnection, forgetting: Forgetting) -> list[ForgetStore]:
    """Every store that still holds the words, read again now, but the sessions' prompts, which
    `forget_shown` answers for as it builds them again."""
    held: list[ForgetStore] = [*memory_forget.still_holding(forgetting)]
    named = _named_by(forgetting)
    if any(named(text) for _, text in rolodex_forget.exported_files()):
        held.append("Rolodex")
    if rolodex_notes.holding(connection.database, forgetting.holds):
        held.append("Rolodex notes")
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
    """Whether a text names a forgotten topic or one of the line's wordings, by whole words, as
    the Rolodex is read for them."""
    patterns = [
        *(topic.line_pattern() for topic in forgetting.topics),
        *map(whole_words, forgetting.wordings),
    ]
    return lambda text: any(pattern.search(text) for pattern in patterns)


def _stems(forgetting: Forgetting) -> list[str]:
    """The starts of every forgotten topic's words, which a Glance must hold to be read."""
    return list(dict.fromkeys(stem for topic in forgetting.topics for stem in topic.stems))


def _shown(marker: Marker) -> MemoryMarker:
    return MemoryMarker(
        id=marker.id, topic=marker.topics[0], topics=list(marker.topics), at=marker.at
    )


MEMORY_FORGET_ANSWERS = (
    answered_by(MEMORY_FORGET, forget),
    answered_by(MEMORY_MARKERS, markers),
    answered_by(MEMORY_REMOVE_MARKER, remove_marker),
)
