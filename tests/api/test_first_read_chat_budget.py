"""A long chat's newest history page stays within its budget, including older streamed turns."""

from typing import Any

from tests.api import heavy_profile as seed
from tests.api.first_read_budget import KB, sent
from tests.api.first_read_budget import database as database
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock


def test_a_long_chats_newest_page_stays_within_budget(
    rpc: Rpc, database: Any, clock: MovableClock
) -> None:
    now = clock().timestamp()
    chat = seed.long_chat(database, now=now, turns=300)
    streamed = seed.long_streamed_chat(database, now=now, turns=300)

    page = rpc.call("session.history", {"session_id": chat, "turns": 100, "before": None})
    old = rpc.call("session.history", {"session_id": streamed, "turns": 100, "before": None})

    assert sent(page) < 405 * KB
    assert len(page["messages"]) == 200 and page["older"] is not None
    # A chat from before SendToUser sends each step with its arguments.
    assert sent(old) < 1_200 * KB
    assert len(old["messages"]) == 200
