"""The memory upkeep's test calls: the user's chat, a learning as the model answers it resting on
the user's message, the upkeep's model calls, and waiting for its check."""

import time
from collections.abc import Callable
from contextlib import closing

from atlas.store import memory_upkeep
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_memory_upkeep_call
from tests.waits import HANG_GUARD


def wait_until(happened: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not happened():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not happen in {HANG_GUARD:.0f}s")
        time.sleep(0.02)


def upkeep_checked_at() -> float | None:
    with closing(connect()) as database:
        return memory_upkeep.checked_at(database)


def upkeep_checked(clock: MovableClock) -> None:
    """Wait for the upkeep's check at the clock's time."""
    wait_until(lambda: upkeep_checked_at() == clock.now.timestamp(), "the upkeep's check")


def message_holding(words: str) -> int:
    """The id of the user's message holding `words`."""
    with closing(connect()) as database:
        row = database.execute(
            "SELECT id FROM messages WHERE role = 'user' AND content LIKE ? ORDER BY id DESC",
            (f"%{words}%",),
        ).fetchone()
    assert row is not None, words
    return int(row[0])


def answered_learning(
    words: str,
    line: str,
    *,
    kind: str = "about_user",
    section: str = "notes",
    scope: str = "always",
    change: str = "add",
    replaces: str | None = None,
    inferred: bool = False,
    in_message: str | None = None,
) -> Json:
    """A learning as the model answers it, resting on the user's message holding `words` (or
    `in_message`)."""
    return {
        "kind": kind,
        "section": section,
        "scope": scope,
        "change": change,
        "line": line,
        "replaces": replaces,
        "words": words,
        "message_id": message_holding(in_message or words),
        "inferred": inferred,
        "about": None,
        "about_kind": None,
    }


def upkeep_calls(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.side_requests if is_memory_upkeep_call(body)]


def user_says(fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, *texts: str) -> None:
    for text in texts:
        fake_openai.reply("Noted.")
        rpc.submit(session_id, text)
