"""Atlas works its Open items one block at a time: writes an item's block, closes an item into
CLOSED_ITEMS.md and reopens it with real new news; OPEN_ITEMS.md on disk holds every open block."""

from typing import Any

from atlas import paths
from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

BLOCK = (
    "## Kush's intro call{id}\n"
    "- Done when: Kush has a confirmed call time\n"
    "- Deadline: none\n"
    "- Opened: 2026-10-09\n"
    "- People: Kush Thakker\n"
    "- Whose move: them\n"
    "- Tracking: active\n"
    "- Next check: 2026-10-12 09:00 (Kush said he'd confirm by Monday)\n"
)


def version_of(fake: FakeOpenAI, rpc: Rpc, session: str, item_id: str) -> int:
    return perform(fake, rpc, session, {"action": "read", "id": item_id})["version"]


def write(
    fake: FakeOpenAI, rpc: Rpc, session: str, block: str, version: int | None = None
) -> dict[str, Any]:
    return perform(
        fake,
        rpc,
        session,
        {
            "action": "write",
            "block": block,
            **({"version": version} if version is not None else {}),
            "evidence": "Kush's email.",
        },
    )


def test_a_new_block_becomes_an_item_in_open_items_md(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = write(fake_openai, rpc, session, BLOCK.format(id=""))["item"]
    text = paths.open_items_file().read_text()
    assert f"## Kush's intro call (id: {item['id']})" in text
    assert "- Next check: 2026-10-12 09:00 (Kush said he'd confirm by Monday)" in text
    assert "- Whose move: them" in text


def test_a_closed_item_is_kept_with_why_and_reopens_with_its_id(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = write(fake_openai, rpc, session, BLOCK.format(id=""))["item"]
    closed = perform(
        fake_openai,
        rpc,
        session,
        {"action": "close", "id": item["id"], "why": "done", "evidence": "Call booked."},
    )
    assert closed["item"]["status"] == "fulfilled"
    assert "- Closed: " in paths.closed_items_file().read_text()
    found = perform(fake_openai, rpc, session, {"action": "search_closed", "query": "kush"})
    assert len(found["closed"]) == 1 and item["id"] in found["closed"][0]
    version = version_of(fake_openai, rpc, session, item["id"])
    reopened = write(fake_openai, rpc, session, BLOCK.format(id=f" (id: {item['id']})"), version)
    assert reopened["item"]["id"] == item["id"] and reopened["item"]["status"] == "open"
    assert item["id"] in paths.open_items_file().read_text()


def test_close_needs_a_reason_it_knows(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = write(fake_openai, rpc, session, BLOCK.format(id=""))["item"]
    refused = perform(
        fake_openai, rpc, session, {"action": "close", "id": item["id"], "why": "meh"}
    )
    assert "done, not needed, dropped or merged into" in refused["error"]


def stored_check(item_id: str) -> float | None:
    """The item's Next check as stored."""
    from contextlib import closing

    from atlas.store.db import connect

    with closing(connect()) as database:
        return database.execute(
            "SELECT check_at FROM open_items WHERE id=?", (item_id,)
        ).fetchone()[0]


def test_an_item_with_a_reasoned_next_check_gets_its_check_then(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = write(fake_openai, rpc, session, BLOCK.format(id=""))["item"]
    # The item's Next check is its one timer: no routine stands beside it.
    assert stored_check(item["id"]) == item["check_at"] is not None
    assert rpc.call("routine.list")["routines"] == []


def test_an_item_waiting_for_news_gets_no_check_at_all(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    waiting = BLOCK.replace(
        "- Next check: 2026-10-12 09:00 (Kush said he'd confirm by Monday)",
        "- Next check: none (waiting for Kush's reply)",
    )
    item = write(fake_openai, rpc, session, waiting.format(id=""))["item"]
    assert item["check_at"] is None and item["monitoring"] == "active"
    assert stored_check(item["id"]) is None
    assert "- Next check: none (waiting for Kush's reply)" in paths.open_items_file().read_text()
