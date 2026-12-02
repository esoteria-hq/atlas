"""Compression's free first pass (Hermes's `_prune_old_tool_results`, agent/context_compressor.py):
before anything is summarized, the old tool results a request sends are pruned, with no model
call. A result the same as a later one becomes a stub naming that call; one over `LONG_CHARS`
becomes one line saying how long it was and where the whole of it is saved. The originals stay for
the user's history and SearchPastChats (.scratch/context-and-cache/spec.md, Compression and context
size)."""

import logging
from collections.abc import Sequence

from atlas.browser_state import browser_tools
from atlas.harness.browser_history import pruned_result as browser_result
from atlas.source_refs import capture_sources
from atlas.store import saved_results
from atlas.store.sessions import StoredMessage
from atlas.text_security import redact
from atlas.tool_names import current_name

logger = logging.getLogger(__name__)

LONG_CHARS = 200


def pruned(
    session_id: str,
    older: Sequence[StoredMessage],
    later: Sequence[StoredMessage],
    *,
    now: float,
    browser_history: bool = False,
) -> list[tuple[int, str]]:
    """What each of `older`'s tool results reads as once pruned (its id and its new model text),
    leaving out those that stay as they are. `later` is the recent tail, whose results a repeat
    may point to."""
    sent = [(stored, _model_text(stored)) for stored in [*older, *later]]
    browser = browser_tools() if browser_history else frozenset[str]()
    shorter: list[tuple[int, str]] = []
    for index, (stored, text) in enumerate(sent[: len(older)]):
        message = stored.message
        if message.role != "tool" or len(text) <= LONG_CHARS:
            continue
        if current_name(message.tool_name or "") in browser:
            if retained := browser_result(session_id, message, now=now):
                shorter.append((stored.id, retained))
            continue
        repeat = next(
            (
                other.message.tool_call_id
                for other, later_text in sent[index + 1 :]
                if other.message.role == "tool" and later_text == text
            ),
            None,
        )
        if repeat:
            shorter.append((stored.id, f"Same output as the later call {repeat}."))
            continue
        try:
            # The label the result was bounded under, so its saved whole is stored once.
            with capture_sources(initial=message.source_refs):
                saved = saved_results.save(
                    session_id,
                    f"tool result {message.tool_call_id}",
                    redact(message.content),
                    now=now,
                )
        except OSError:
            logger.exception("couldn't save the result of %s", message.tool_call_id)
            continue
        tool = message.tool_name or "The tool"
        shorter.append(
            (
                stored.id,
                f"{tool} returned {len(message.content):,} characters"
                f" (saved as saved/{saved.name}.txt)",
            )
        )
    return shorter


def saves_chars(older: Sequence[StoredMessage], shorter: Sequence[tuple[int, str]]) -> int:
    """How many characters of model text the pruned results take out."""
    texts = {stored.id: _model_text(stored) for stored in older}
    return sum(len(texts[message_id]) - len(text) for message_id, text in shorter)


def _model_text(stored: StoredMessage) -> str:
    message = stored.message
    return message.content if message.api_content is None else message.api_content
