"""A round builds on what other work already did: it opens with when each app was last looked at
(by a round that went over it, or a Wake-up that read it), the Wake-ups and checks that began,
ended or changed since the last round with their results, the Open item changes they made, and the
cards the user has in front of them, set aside or dismissed in the last few days."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_round_starts_wake_ups import is_round, is_wake_up, wait_until
from tests.api.test_rounds import at, wait_rounds
from tests.api.test_source_observers import gmail_tells_atlas
from tests.api.test_unanswered_cards_remembered import a_card, gone
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_data import Mail


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    """A round goes over apps that can't tell Atlas of changes and standing checks; give it one,
    so these rounds have something to do."""
    from atlas.store import heartbeat_file

    heartbeat_file.add("Watch for any charge over $100")


WATCHING = {"run_briefs": False, "own_work": {"rounds", "tidy_up"}, "observe_sources": True}


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def watched_gmail(
    rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI, clock: MovableClock
) -> str:
    """The rep's Google account, connected and assessed at night, then the day's 09:00 round."""
    config.save_rep_timezone("UTC")
    model.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, google, "rep@acme.com")
    wait_calls(rpc, model, 1)
    model.reply("Nothing needs the user.")
    clock.now = at(9)
    wait_rounds(model, 1)
    wait_calls(rpc, model, 2)
    return account


def dana_writes(google: FakeGoogle, clock: MovableClock, account: str) -> None:
    google.mailbox("rep@acme.com").add(
        Mail(
            "dana-thread",
            sender="Dana <dana@globex.com>",
            subject="Pricing",
            text="Could you send the pricing sheet before Friday?",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)


def line_with(text: str, words: str) -> str:
    return next(line for line in text.splitlines() if words in line)


def part(opening: str, heading: str) -> str:
    """The paragraph of a round's first message that opens with `heading`."""
    return next(each for each in opening.split("\n\n") if each.startswith(heading))


def wake_up_statuses() -> list[str]:
    with closing(connect()) as database:
        return [
            str(row[0])
            for row in database.execute(
                "SELECT status FROM tasks WHERE parent_id IS NULL AND trigger='event'"
            )
        ]


@pytest.mark.parametrize("app_options", [WATCHING])
def test_a_card_the_rep_dismissed_is_in_the_next_rounds_message(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = watched_gmail(rpc, browser, fake_google, fake_openai, clock)
    item = an_open_item("globex-pricing", "Dana at Globex wants the pricing sheet.")
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Dana wants the pricing sheet",
                "text": "Dana asked for the pricing sheet before Friday.",
                "category": "answer",
                "reason": "Dana is waiting on the rep.",
                "open_item": item,
            },
        )
    )
    clock.now = at(9, 30)
    dana_writes(fake_google, clock, account)
    wait_calls(rpc, fake_openai, 3)
    [card] = rpc.call("execution.list")["cards"]
    rpc.call("execution.attention", {"task_id": card["id"], "action": "dismiss"})

    fake_openai.reply("Nothing needs the user.")
    clock.now = at(10)
    second = wait_rounds(fake_openai, 2)[1]

    about = [line for line in second.splitlines() if "Dana wants the pricing sheet" in line]
    assert any("dismissed" in line and item in line for line in about)


@pytest.mark.parametrize("app_options", [WATCHING])
def test_a_round_hears_how_a_wake_up_an_earlier_round_saw_still_running_ended(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = watched_gmail(rpc, browser, fake_google, fake_openai, clock)
    working = Hold()
    fake_openai.reply(working, "Dana's pricing sheet is drafted.", when=is_wake_up)
    clock.now = at(9, 30)
    dana_writes(fake_google, clock, account)
    working.wait_reached()
    try:
        fake_openai.reply("Nothing needs the user.", when=is_round)
        clock.now = at(10)
        still = wait_rounds(fake_openai, 2)[1]
        clock.now = at(10, 30)
    finally:
        working.release()
    wait_until(lambda: set(wake_up_statuses()) == {"completed"})
    fake_openai.reply("Nothing needs the user.", when=is_round)
    clock.now = at(11)
    opening = wait_rounds(fake_openai, 3)[2]

    heading = "Other Wake-ups and Open item checks"
    assert "running" in line_with(part(still, heading), "- Wake-up")
    ended = line_with(part(opening, heading), "- Wake-up")
    assert "completed" in ended
    assert "Dana's pricing sheet is drafted." in ended
    assert "ended Friday, October 09, 2026, 10:30" in ended


def test_a_card_that_went_unanswered_is_in_the_next_rounds_message_on_its_item(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")
    clock.now = at(9)
    wait_rounds(fake_openai, 1)
    clock.now = at(9, 5)
    card, item = a_card(clock, "approval", deadline=at(9, 20))
    clock.now = at(9, 30)
    gone(rpc, card)

    fake_openai.reply("Nothing needs the user.")
    clock.now = at(10)
    second = wait_rounds(fake_openai, 2)[1]

    items = part(second, "Open items, ")
    block = items.split(f"- {item}: ", 1)[1].split("\n- ", 1)[0]
    assert (
        '"Reply to Kush: Kush asked for an intro call this week." (09 Oct) (not responded: '
        "ready-to-approve card, asked 09 Oct 09:05, went unanswered 09 Oct 09:20)"
    ) in block
