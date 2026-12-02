"""The hourly tidy-up redoes a card that is out of date: it starts a Wake-up for the card's Open
item saying what changed (`StartWakeUp`, the Round's own admission), and that Wake-up's card
replaces the old one, which leaves Home marked "Updated: …". A card the user is working on is never
replaced: the Wake-up adds a note to it instead, and a card holding a waiting draft is never redone
(.scratch/card-lifecycle/issues/05-the-tidy-up-redoes-out-of-date-cards.md;
docs/adr/2026-11-11-a-draft-ends-with-its-card-and-is-never-redone.md)."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest

from atlas import config
from atlas.store import heartbeat_file, open_items, tasks
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.card_drafts import a_draft_by
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_round_starts_wake_ups import at, first_message, is_round, is_wake_up, start
from tests.api.tidy_ups import a_card_on_its_item, tidying
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD, quiet_for

MOVED = "The review moved to Friday: Akash pushed PR #94's deadline."
REDONE = {**RESULT, "title": "PR #94's review is due Friday", "category": "answer"}


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def tidy_up(request: dict[str, Any]) -> bool:
    """The tidy-up's own model call; a Wake-up it started names the tidy-up too."""
    return tidying(request) and not is_wake_up(request)


def until(check: Callable[[], Any]) -> Any:
    deadline = time.monotonic() + HANG_GUARD
    while not (found := check()):
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.05)
    return found


def answers(fake: FakeOpenAI, which: Callable[[dict[str, Any]], bool]) -> list[Any]:
    """What each tool call of the latest request `which` picks answered, in order; none before
    the first such request."""
    picked = [body for body in fake.requests if which(body)]
    sent: list[dict[str, Any]] = picked[-1]["input"] if picked else []
    return [
        json.loads(str(part["output"]))
        for part in sent
        if part.get("type") == "function_call_output"
    ]


def titles(rpc: Rpc) -> list[str]:
    return [card["title"] for card in rpc.call("execution.list")["cards"]]


def test_the_tidy_up_redoes_an_out_of_date_card_whose_new_card_replaces_it_marked_updated(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    fake_openai.reply(start(item, MOVED), when=tidy_up)
    fake_openai.reply("Started a redo of the PR #94 card.", when=tidy_up)
    fake_openai.reply(ToolCall("PublishResultCard", REDONE), when=is_wake_up)
    fake_openai.reply("Redone.", when=is_wake_up)

    clock.now += timedelta(hours=1, minutes=1)

    until(lambda: titles(rpc) == [REDONE["title"]])
    [started] = answers(fake_openai, tidy_up)[:1]
    assert started["started"] is True
    opening = first_message(next(body for body in fake_openai.requests if is_wake_up(body)))
    assert "Not a message from the user" in opening.split("\n")[0]
    for said in [item, card, MOVED]:
        assert said in opening
    [new] = rpc.call("execution.list")["cards"]
    assert new["open_item_id"] == item
    old = rpc.call("execution.get", {"task_id": card})["card"]
    assert old["withdrawn_reason"] == f"Updated: {MOVED}"
    result = until(lambda: _record(rpc, f"result:{new['id']}"))
    assert result["origin"] == "atlas:tidy_up"
    assert result["by"] == {"kind": "tidy_up", "name": MOVED}


def _record(rpc: Rpc, identifier: str) -> Any:
    """What Atlas did's record by its id, once it is there."""
    records = {each["id"]: each for each in rpc.call("trail.list", {})["records"]}
    return records.get(identifier)


def discussed(card: str) -> None:
    """The user opened a discussion of the card with Atlas."""
    with closing(connect()) as database:
        database.execute(
            "UPDATE execution_cards SET discussion_session_id='talking-it-over' WHERE task_id=?",
            (card,),
        )
        database.commit()


def test_a_card_the_user_is_discussing_is_not_replaced_and_gets_a_note_instead(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    discussed(card)
    note = "Heads-up: the review moved to Friday."
    fake_openai.reply(start(item, MOVED), when=tidy_up)
    fake_openai.reply("Started a redo.", when=tidy_up)
    fake_openai.reply(ToolCall("PublishResultCard", REDONE), when=is_wake_up)
    # Joining another card ends the run: the note is its last step.
    fake_openai.reply(
        ToolCall("PublishResultCard", {"join_card": card, "open_item": item, "text": note}),
        when=is_wake_up,
    )

    clock.now += timedelta(hours=1, minutes=1)

    shown = until(
        lambda: (
            (got := rpc.call("execution.get", {"task_id": card})["card"])
            and note in (got["communication"] or "")
            and got
        )
    )
    [refused] = answers(fake_openai, is_wake_up)
    assert "working on" in refused["error"] and card in refused["error"]
    assert shown["communication"].startswith("The review is still open.")
    assert shown["withdrawn_reason"] is None
    assert titles(rpc) == ["PR #94 waits on its review"]


def test_the_tidy_up_is_refused_a_second_start_for_an_item_and_a_closed_item(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    other = an_open_item("pr-95", "Review PR #95 for Akash")
    with closing(connect()) as database:
        found = open_items.get(database, other)
        assert found is not None
        open_items.change(
            database,
            other,
            found.revision,
            {},
            evidence="Merged.",
            task_id="",
            now=time.time(),
            resolution="fulfilled",
        )
    fake_openai.reply(start(item, MOVED), when=tidy_up)
    fake_openai.reply(start(item, MOVED), when=tidy_up)
    fake_openai.reply(start(other, MOVED), when=tidy_up)
    fake_openai.reply("Started one redo.", when=tidy_up)
    fake_openai.reply("Nothing changed after all.", when=is_wake_up)

    clock.now += timedelta(hours=1, minutes=1)

    until(
        lambda: any(map(tidy_up, fake_openai.requests)) and len(answers(fake_openai, tidy_up)) >= 3
    )
    first, again, was_closed = answers(fake_openai, tidy_up)[:3]
    assert first["started"] is True
    assert "already started a Wake-up for it" in again["error"]
    assert "closed" in was_closed["error"]
    assert titles(rpc) == ["PR #94 waits on its review"]
    assert rpc.call("execution.get", {"task_id": card})["card"]["withdrawn_reason"] is None


def test_a_wake_up_the_round_started_never_replaces_the_items_card(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch for any charge over $100")
    clock.now = at(3)
    card, item = a_card_on_its_item(clock)
    fake_openai.reply(start(item, MOVED), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started PR #94's."}), when=is_round)
    fake_openai.reply(ToolCall("PublishResultCard", REDONE), when=is_wake_up)
    fake_openai.reply("Left it.", when=is_wake_up)

    clock.now = at(9)

    until(lambda: len(answers(fake_openai, is_wake_up)) == 1)
    [refused] = answers(fake_openai, is_wake_up)
    assert f"already has its card ({card})" in refused["error"]
    assert titles(rpc) == ["PR #94 waits on its review"]


def waits_on_a_draft(card: str) -> str:
    """The card's work waits on a reply it drafted, offering a time an hour away: its draft."""
    with closing(connect()) as database:
        task = tasks.find(database, card)
        assert task is not None
        made = a_draft_by(
            database,
            task,
            "akash@example.com",
            "Re: PR #94",
            "Hi Akash,\n\nCould we look at it together today at 16:00 for $12,000?",
            time.time(),
        )
        database.commit()
    return made


def waiting_drafts(rpc: Rpc) -> list[str]:
    return [each["id"] for each in rpc.call("approval.list")["cards"]]


def test_the_tidy_up_never_redoes_a_card_whose_draft_waits_so_it_is_never_re_dated_as_new(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    draft = waits_on_a_draft(card)
    stale = "The 16:00 it offers is 17 minutes away and can no longer be confirmed."
    fake_openai.reply(start(item, stale), when=tidy_up)
    fake_openai.reply("Left the draft as it is.", when=tidy_up)
    fake_openai.reply(ToolCall("PublishResultCard", REDONE), when=is_wake_up)
    fake_openai.reply("Redone.", when=is_wake_up)

    clock.now += timedelta(hours=1, minutes=1)

    [refused] = until(lambda: answers(fake_openai, tidy_up)[:1])
    assert "draft waiting for the user's yes" in refused["error"] and card in refused["error"]
    assert quiet_for(0.5, lambda: any(map(is_wake_up, fake_openai.requests)))
    assert titles(rpc) == ["PR #94 waits on its review"]
    assert waiting_drafts(rpc) == [draft]
    assert rpc.call("execution.get", {"task_id": card})["card"]["withdrawn_reason"] is None


def test_for_a_real_change_in_its_source_the_tidy_up_withdraws_a_draft_and_starts_afresh(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    draft = waits_on_a_draft(card)
    priced = "The draft quotes $12,000, and the deal in HubSpot now says $14,000."
    corrected = {**REDONE, "title": "PR #94: the reply now quotes $14,000"}
    withdrawing = {"action": "withdraw_card", "id": item, "card": card, "reason": priced}
    fake_openai.reply(start(item, priced), when=tidy_up)
    fake_openai.reply(ToolCall("UpdateOpenItems", withdrawing), when=tidy_up)
    fake_openai.reply(start(item, priced), when=tidy_up)
    fake_openai.reply("Withdrew the old draft and started a corrected one.", when=tidy_up)
    fake_openai.reply(ToolCall("PublishResultCard", corrected), when=is_wake_up)
    fake_openai.reply("Corrected.", when=is_wake_up)

    clock.now += timedelta(hours=1, minutes=1)

    until(lambda: titles(rpc) == [corrected["title"]])
    refused, withdrawn, started = answers(fake_openai, tidy_up)[:3]
    # The refusal tells the tidy-up how a real change still reaches the user.
    assert "withdraw the card saying what changed, then start a Wake-up" in refused["error"]
    assert withdrawn["withdrawn"] is True
    assert started["started"] is True
    old = rpc.call("execution.get", {"task_id": card})["card"]
    assert old["withdrawn_reason"] == priced
    [ended] = old["reviews"]
    assert (ended["id"], ended["status"]) == (draft, "dismissed")
    assert draft not in waiting_drafts(rpc)
