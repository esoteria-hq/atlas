"""A Rolodex reading's changes are held apart from the Rolodex until a check run confirms them
against their sources, then land together (.scratch/rolodex-wiki/spec.md, Checking a reading):
a chat meanwhile sees none of them, the check works in the reading's held copy, what it removes
never reaches a page, a reading stopped at its limit is checked too, and a check its limit can't
pay for lets the changes land unchecked, saying so in log.md."""

import threading
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import rolodex_held
from atlas.store.allowances import SPEND_CAP_REACHED
from atlas.store.db import connect
from atlas.store.rolodex_held import Applied
from atlas.store.rolodex_pages import Change, changed_by, read, search, version_of, write
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import Passes
from tests.api.rolodex_readings import (
    CHECK_ROLE,
    HELD,
    PRIYA_PAGE,
    READ_PRIYA,
    ROLE,
    ended,
    hosted,
    log_heading,
    mail_from_priya,
    to_read,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, in_session, prompt_sent
from tests.fakes.holds import Hold
from tests.waits import HANG_GUARD

P = "people/priya-shah.md"
RAJ = "people/raj-mehta.md"
RAJ_PAGE = (
    "---\nkind: person\nname: Raj Mehta\nhandles: [raj@acme.com]\nupdated: 2026-10-09\n"
    "---\n\n# Raj Mehta\n\nMet at a conference.\n\nUncertainties: none.\n"
)
CLAIM = "Signs the order form on Friday."
PRIYA_WITH_A_CLAIM = PRIYA_PAGE.replace("Asked for pricing.", f"Asked for pricing. {CLAIM}")
FIRST_FILL = "first fill of 2026-10-09 03:00"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def reading(body: dict[str, Any]) -> bool:
    return ROLE in prompt_sent(body)


def check(body: dict[str, Any]) -> bool:
    return CHECK_ROLE in prompt_sent(body)


def output(fake: FakeOpenAI, call_id: str) -> str:
    for body in fake.requests:
        for part in body["input"]:
            if part.get("type") == "function_call_output" and part.get("call_id") == call_id:
                return str(part["output"])
    raise AssertionError(f"no output for {call_id}")


def reading_task() -> str:
    with closing(connect()) as database:
        (task,) = database.execute("SELECT task_id FROM rolodex_readings").fetchone()
        return str(task)


def check_ended() -> str | None:
    with closing(connect()) as database:
        row = database.execute(
            "SELECT t.status FROM rolodex_readings r JOIN tasks t ON t.id = r.check_task_id"
        ).fetchone()
        return row and row[0]


def log() -> str:
    page = read("log.md")
    return page.text if page else ""


def write_priya(text: str = PRIYA_PAGE) -> ToolCall:
    return ToolCall(
        "UpdateRolodex",
        {"action": "write", "files": [{"path": P, "text": text}], "why": "first fill"},
        call_id="w1",
    )


def test_a_reading_lands_once_its_check_ends_and_a_chat_sees_none_of_it_before(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mail_from_priya(fake_google)
    fake_openai.reply(READ_PRIYA, when=reading)
    fake_openai.reply(write_priya(), when=reading)
    fake_openai.reply("Read Priya; her page is written.", when=reading)
    checking = Hold()
    fake_openai.reply(ToolCall("ReadRolodexFile", {"path": P}, call_id="c1"), when=check)
    fake_openai.reply(checking, log_heading(f"{FIRST_FILL}: checked 1 claims", "check"), when=check)
    fake_openai.reply("Checked 1 claim.", when=check)

    connect_google(rpc, browser, fake_google, "dana@example.com")
    checking.wait_reached()
    task = reading_task()

    sid = rpc.call("session.create")["session_id"]
    chat = in_session(sid)
    fake_openai.reply(ToolCall("SearchRolodex", {"words": "Priya"}, call_id="s1"), when=chat)
    fake_openai.reply(ToolCall("ReadRolodexFile", {"path": P}, call_id="r1"), when=chat)
    raj = {"action": "write", "files": [{"path": RAJ, "text": RAJ_PAGE}], "why": "chat"}
    fake_openai.reply(ToolCall("UpdateRolodex", raj), when=chat)
    fake_openai.reply("Done.", when=chat)
    rpc.submit(sid, "Who is Priya? Add Raj from Acme.")
    assert "priya-shah" not in output(fake_openai, "s1")
    assert f"{P} doesn't exist yet" in output(fake_openai, "r1")
    assert read(P) is None and read(RAJ) is not None
    assert ended("first_fill") == [HELD]

    (asked,) = [body for body in fake_openai.requests if check(body)][:1]
    assert f"`{FIRST_FILL}`" in str(conversation(asked)[0]["content"])
    assert f"### {P} (made)" in str(conversation(asked)[0]["content"])
    assert "Asked for pricing." in output(fake_openai, "c1")
    checking.release()

    wait_until(lambda: ended("first_fill") == ["completed"])
    assert read(P) is not None and read(RAJ) is not None
    assert [hit.page.path for hit in search("Priya").hits] == [P]
    assert P in changed_by(task) and RAJ not in changed_by(task)
    assert f"check | {FIRST_FILL}: checked 1 claims" in log()
    assert rolodex_held.readings() == []
    wait_until(lambda: to_read() == [("priya@northwind.com", "kept", 0, 0)])


def test_a_claim_the_check_removes_never_reaches_a_page(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mail_from_priya(fake_google)
    fake_openai.reply(READ_PRIYA, when=reading)
    fake_openai.reply(write_priya(PRIYA_WITH_A_CLAIM), when=reading)
    fake_openai.reply("Read Priya.", when=reading)
    removed = {
        "action": "edit",
        "path": P,
        "version": version_of(PRIYA_WITH_A_CLAIM),
        "edits": [{"old": f" {CLAIM}", "new": ""}],
        "why": "no source says when she signs",
    }
    fake_openai.reply(READ_PRIYA, when=check)
    fake_openai.reply(ToolCall("UpdateRolodex", removed, call_id="e1"), when=check)
    fake_openai.reply(log_heading(f"{FIRST_FILL}: checked 1, removed 1", "check"), when=check)
    fake_openai.reply("Removed one claim.", when=check)

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: ended("first_fill") == ["completed"])
    (asked,) = [body for body in fake_openai.requests if check(body)][:1]
    assert f"+Asked for pricing. {CLAIM}" in str(conversation(asked)[0]["content"])
    assert "Saved" in output(fake_openai, "e1")
    now = read(P)
    assert now is not None and CLAIM not in now.text and "Asked for pricing." in now.text
    assert f"check | {FIRST_FILL}: checked 1, removed 1" in log()


def test_a_reading_stopped_at_its_spending_limit_is_still_checked_and_lands(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mail_from_priya(fake_google)
    spent = Hold()
    fake_openai.reply(READ_PRIYA, when=reading)
    fake_openai.reply(spent, write_priya(), when=reading)
    fake_openai.reply("Never asked: the limit is spent.", when=reading)
    fake_openai.reply(log_heading(f"{FIRST_FILL}: checked 1 claims", "check"), when=check)
    fake_openai.reply("Checked.", when=check)

    connect_google(rpc, browser, fake_google, "dana@example.com")
    spent.wait_reached()
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET spend_cap_usd = 0.0000001 WHERE id = ?", (reading_task(),)
        )
        database.commit()
    spent.release()

    wait_until(lambda: ended("first_fill") == ["failed"])
    assert any(check(body) for body in fake_openai.requests)
    assert read(P) is not None
    with closing(connect()) as database:
        (why,) = database.execute("SELECT result FROM tasks WHERE id = ?", (reading_task(),))
    assert SPEND_CAP_REACHED in why[0]
    wait_until(lambda: "first fill | stopped at its spending limit" in log())
    assert log().index(f"check | {FIRST_FILL}") < log().index("stopped at its spending limit")


def test_a_check_its_limit_cant_pay_for_lands_the_reading_unchecked_saying_why(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    hosted()
    mail_from_priya(fake_google)
    reading_on = Hold()
    fake_openai.reply(READ_PRIYA, when=reading)
    fake_openai.reply(reading_on, write_priya(), when=reading)
    fake_openai.reply("Read Priya.", when=reading)

    connect_google(rpc, browser, fake_google, "dana@example.com")
    reading_on.wait_reached()
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET spent_usd = ? WHERE id = ?",
            (config.rolodex_settings().first_fill_usd, reading_task()),
        )
        database.commit()
    reading_on.release()

    wait_until(lambda: ended("first_fill") == ["completed"])
    assert not any(check(body) for body in fake_openai.requests)
    assert check_ended() is None
    assert read(P) is not None
    assert f"check | {FIRST_FILL}: not checked: the first fill's spending limit is spent" in log()


def test_a_reading_that_changed_no_page_lands_with_no_check(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mail_from_priya(fake_google)
    fake_openai.reply(READ_PRIYA, when=reading)
    not_kept = log_heading("priya@northwind.com: a pitch nobody answered", "not kept")
    fake_openai.reply(not_kept, when=reading)
    fake_openai.reply("Read Priya; no page.", when=reading)

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: ended("first_fill") == ["completed"])
    assert not any(check(body) for body in fake_openai.requests)
    assert "not kept | priya@northwind.com" in log() and "check |" not in log()
    wait_until(lambda: to_read() == [("priya@northwind.com", "not_kept", 0, 0)])


def _priya_changed_meanwhile(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    """A first fill rewrites Priya's page while the user changes the same line of it."""
    write([Change(P, PRIYA_PAGE)], by="user", why="before the reading")
    mail_from_priya(fake_google)
    meanwhile = Hold()
    twice = PRIYA_PAGE.replace("Asked for pricing.", "Asked for pricing twice.")
    by_the_reading = {
        "action": "write",
        "files": [{"path": P, "text": twice, "version": version_of(PRIYA_PAGE)}],
        "why": "her second ask",
    }
    fake_openai.reply(READ_PRIYA, when=reading)
    fake_openai.reply(meanwhile, ToolCall("UpdateRolodex", by_the_reading), when=reading)
    fake_openai.reply("Read Priya.", when=reading)
    fake_openai.reply(log_heading(f"{FIRST_FILL}: checked 1 claims", "check"), when=check)
    fake_openai.reply("Checked.", when=check)

    connect_google(rpc, browser, fake_google, "dana@example.com")
    meanwhile.wait_reached()
    discount = PRIYA_PAGE.replace("Asked for pricing.", "Asked for a discount.")
    write([Change(P, discount, version_of(PRIYA_PAGE))], by="user", why="the user's word")
    meanwhile.release()


def test_a_page_changed_in_the_same_place_meanwhile_keeps_that_change_and_is_read_again(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    _priya_changed_meanwhile(rpc, browser, fake_google, fake_openai)

    wait_until(lambda: ended("first_fill") == ["completed"])
    now = read(P)
    assert now is not None and "Asked for a discount." in now.text and "twice" not in now.text
    wait_until(lambda: to_read() == [("priya@northwind.com", None, 1, 0)])


def test_a_readings_batch_waits_for_its_landing_to_be_recorded(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    applied, landing_ends = threading.Event(), threading.Event()
    apply = rolodex_held.apply

    def landing(task: str) -> Applied:
        done = apply(task)
        applied.set()
        landing_ends.wait(HANG_GUARD)
        return done

    monkeypatch.setattr(rolodex_held, "apply", landing)
    passes = Passes(monkeypatch, "atlas.api.rolodex_batches.settle_ended")
    _priya_changed_meanwhile(rpc, browser, fake_google, fake_openai)

    try:
        assert applied.wait(HANG_GUARD), "the reading's held copy was never applied"
        assert rolodex_held.readings() == []
        passes.wait()
        assert to_read() == [("priya@northwind.com", None, 0, 1)], "settled while it landed"
    finally:
        landing_ends.set()

    wait_until(lambda: to_read() == [("priya@northwind.com", None, 1, 0)])
