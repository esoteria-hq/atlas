"""A Rolodex reading never stops every later reading for good."""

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
    config.save_rep_timezone("UTC")
    mail_from_priya(fake_google)
    for _ in range(7):
        fake_openai.reply(READ_PRIYA)

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: ended("first_fill") == ["failed"])
    assert _reading_tasks() == [("first_fill", "failed", None)]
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
    assert card["heading"] == "Allow Atlas to delete 1 page from People?"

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
    passes = Passes(monkeypatch, "atlas.api.rolodex_reading.note_fills")
    settles = Passes(monkeypatch, "atlas.api.rolodex_batches.settle_ended")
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
    settles.wait()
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
