"""A Rolodex reading never stops every later reading for good: one the loop guard would pause ends
failed, since a reading is in no list where anyone could press Continue, and its batch settles; one
that waits on a card the user can decide stops holding up other readings, its people still held,
and once its batch settles its people's Touches come even while that other reading works; and a
page that doesn't exist yet is an answer, not a failed call."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, read, write
from tests.api.google_accounts import connect_google
from tests.api.guard_runs import loop_note, tool_result
from tests.api.loop_passes import Passes
from tests.api.rolodex_readings import (
    PRIYA_PAGE,
    READ_PRIYA,
    ended,
    log_heading,
    mail_from_priya,
    readings,
    to_read,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_data import Mail

START = datetime(2026, 10, 9, 3, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(START)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def _reading_tasks() -> list[tuple[str, str, str | None]]:
    with closing(connect()) as database:
        return database.execute(
            "SELECT r.kind, t.status, t.wait_reason FROM rolodex_readings r JOIN tasks t"
            " ON t.id = r.task_id ORDER BY r.started_at"
        ).fetchall()


def test_a_reading_the_loop_guard_stops_ends_failed_and_the_next_one_begins(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """Live 2026-11-16 (run 2026-11-16-15-17-24-11287): the first fill read one thread seven
    times, the loop guard paused it for a Continue nobody can press, and two days later no other
    reading had begun, its people still given to it."""
    config.save_rep_timezone("UTC")
    mail_from_priya(fake_google)
    for _ in range(7):
        fake_openai.reply(READ_PRIYA)  # the model reads the same thread over and over

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: ended("first_fill") == ["failed"])
    assert _reading_tasks() == [("first_fill", "failed", None)]
    # Back on the list, and no try counted: a reading that didn't complete is no one's try.
    wait_until(lambda: to_read() == [("priya@northwind.com", None, 0, 0)])
    assert rpc.call("rolodex.pages")["first_fill"]["done"] is False

    fake_openai.reply("Read Priya.")
    clock.now = START + timedelta(hours=1, minutes=1)
    wait_until(lambda: len(readings(fake_openai)) == 2)
    wait_until(lambda: ended("first_fill") == ["failed", "completed"])


def test_a_reading_waiting_on_its_delete_card_holds_up_no_other_reading(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """A reading's write deleting a page waits on the floor's card, which the user decides on
    Needs you; until they do, the reading's people stay held and the next reading begins."""
    config.save_rep_timezone("UTC")
    old = PRIYA_PAGE.replace("priya@northwind.com", "priya.old@northwind.com")
    write([Change("people/priya-old.md", old)], by="atlas", why="reading")
    page = read("people/priya-old.md")
    assert page is not None
    mail_from_priya(fake_google)
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/priya-old.md", "text": None, "version": page.version}],
                "why": "a duplicate of Priya's page",
            },
        )
    )
    fake_openai.reply("Deleted the duplicate.")
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: _reading_tasks() == [("first_fill", "waiting", "approval")])
    [card] = rpc.call("approval.list")["cards"]
    assert card["heading"] == "Allow Atlas to delete 1 Rolodex page?"

    fake_google.mailbox("dana@example.com").add(
        Mail(
            "t-intro",
            sender="Sam Lee <sam@acme.com>",
            to="dana@example.com",
            subject="Intro",
            received=int((START - timedelta(hours=1)).timestamp() * 1000),
        )
    )
    fake_openai.reply("Read Sam.")
    clock.now = START + timedelta(hours=2)

    wait_until(lambda: len(readings(fake_openai)) == 2)
    assert "Sam Lee <sam@acme.com>" in readings(fake_openai)[1]
    assert ("priya@northwind.com", None, 0, 1) in to_read()


def test_a_batch_settled_while_another_reading_works_brings_its_touches_once_that_one_ends(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ESO-581: a batch that settled on a pass where a reading was at work lost its Touches
    refresh, and with the clock held still none came after."""
    passes = Passes(monkeypatch, "atlas.api.rolodex_reading.note_fills")
    old = PRIYA_PAGE.replace("priya@northwind.com", "priya.old@northwind.com")
    write([Change("people/priya-old.md", old)], by="atlas", why="reading")
    page = read("people/priya-old.md")
    assert page is not None
    mail_from_priya(fake_google)
    fake_openai.reply(READ_PRIYA)
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/priya-shah.md", "text": PRIYA_PAGE}],
                "why": "first fill",
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/priya-old.md", "text": None, "version": page.version}],
                "why": "a duplicate of Priya's page",
            },
        )
    )
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: _reading_tasks() == [("first_fill", "waiting", "approval")])
    working = Hold()
    fake_openai.reply(working, "Looked at it.")
    rpc.call(
        "rolodex.upload_csv", {"name": "hubspot.csv", "text": "Name,Email\nSam,sam@acme.com\n"}
    )
    working.wait_reached()

    fake_openai.reply("Read Priya.")
    [card] = rpc.call("approval.list")["cards"]
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    wait_until(lambda: to_read() == [("priya@northwind.com", "kept", 0, 0)])
    assert "## Touches" not in _page_text("people/priya-shah.md"), "not while a reading works"

    working.release()
    wait_until(lambda: ended("upload") == ["completed"])
    passes.wait()
    assert _page_text("people/priya-shah.md").endswith(
        "## Touches from mail and calendar\n\n"
        "- 2026-10-07 · email · “Pricing” · 1 message, last from Priya Shah · dana@example.com\n"
    )


def _page_text(path: str) -> str:
    page = read(path)
    return page.text if page else ""


def test_reading_a_page_that_isnt_there_yet_is_no_failed_call(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    """RULES.md has a reading look before it makes a page; three looks at pages that don't exist
    yet were counted as three failures ("ReadRolodexFile has failed 3 times on this task. This
    looks like a loop")."""
    mail_from_priya(fake_google)
    for number, path in enumerate(
        ("people/priya-shah.md", "companies/northwind.md", "people/priya.md")
    ):
        fake_openai.reply(ToolCall("ReadRolodexFile", {"path": path}, call_id=f"call-{number}"))
    fake_openai.reply(log_heading("priya@northwind.com: nothing to keep", kind="not kept"))
    fake_openai.reply("Read Priya.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: ended("first_fill") == ["completed"])
    told = tool_result(fake_openai, 2)
    assert loop_note(told) == ""
    assert "error" not in told
    assert "doesn't exist" in tool_result(fake_openai, 0)
