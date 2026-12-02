"""A result's Dismiss takes the approval cards its work prepared with it, and Bring back returns
them together; an approval card's own Not now and Dismiss follow the rules an Atlas card's do."""

import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.api.card_endings import EVERY
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import HANG_GUARD

# The test clock's 15:00 UTC on 9 October is 11:00 in New York; its next 8am is noon UTC on the
# 10th.
_NEXT_MORNING = datetime(2026, 10, 10, 12, 0, tzinfo=UTC).timestamp()


@pytest.fixture
def linear_clock(clock: MovableClock) -> MovableClock:
    return clock


def _listed(rpc: Rpc) -> list[str]:
    return [card["id"] for card in rpc.call("execution.list")["cards"]]


def test_a_results_dismiss_takes_the_approval_cards_its_work_prepared_and_brings_them_back(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The pilot comment waits for your review.")
    fake_openai.reply("You set the comment aside, so Atlas left it.")
    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    card, draft = reviewing(rpc)
    rpc.call("execution.attention", {"task_id": card["id"], "action": "dismiss"})
    assert rpc.call("approval.list")["cards"] == []
    [review] = rpc.call("execution.get", {"task_id": card["id"]})["card"]["reviews"]
    assert review["status"] == "dismissed"
    assert [each["id"] for each in rpc.call("trail.dismissed")["cards"]] == [card["id"]]
    rpc.call("trail.bring_back", {"card": "atlas", "id": card["id"]})
    [back] = rpc.call("approval.list")["cards"]
    assert back["id"] == draft["id"]
    assert back["status"] == "pending"
    assert card["id"] in _listed(rpc)


def test_an_approval_cards_not_now_and_dismiss_follow_the_same_rules(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    hold_what_reaches_people(fake_openai)
    config.save_rep_timezone("America/New_York")
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The pilot comment waits for your review.")
    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    card, draft = reviewing(rpc)
    rpc.call("notification.ack", {"device_id": "mac", "ids": _notices(rpc)})
    aside = rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "not_now"})
    assert aside["card"]["status"] == "pending"
    assert aside["card"]["set_aside_until"] == _NEXT_MORNING
    assert rpc.call("approval.list")["cards"] == []
    # Approvals lists it apart, under Set aside, until its morning.
    [apart] = rpc.call("approval.list", {"set_aside": True})["cards"]
    assert (apart["id"], apart["set_aside_until"]) == (draft["id"], _NEXT_MORNING)
    assert rpc.call("execution.get", {"task_id": card["id"]})["card"]["needs_you"] is False
    rpc.received()
    clock.now = datetime.fromtimestamp(_NEXT_MORNING, UTC)
    # Woken by Home's list, it is shown again everywhere it was (approval.update).
    rpc.call("execution.list")
    updates = [e for e in rpc.received() if e["type"] == "approval.update"]
    assert [
        (u["payload"]["card"]["id"], u["payload"]["card"]["set_aside_until"]) for u in updates
    ] == [(draft["id"], None)]
    [back] = rpc.call("approval.list")["cards"]
    assert back["id"] == draft["id"]
    assert back["set_aside_until"] is None
    # Back as it was: it needs nothing new of the rep, so it tells them nothing new.
    assert _notices(rpc) == []
    fake_openai.reply("You dismissed the comment.")
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "dismiss"})
    [dismissed] = rpc.call("trail.dismissed")["cards"]
    assert (dismissed["card"], dismissed["id"]) == ("approval", draft["id"])
    rpc.call("trail.bring_back", {"card": "approval", "id": draft["id"]})
    [again] = rpc.call("approval.list")["cards"]
    assert again["status"] == "pending"
    assert rpc.call("trail.dismissed")["cards"] == []


def _notices(rpc: Rpc) -> list[str]:
    return [n["id"] for n in rpc.call("notification.claim", {"device_id": "mac"})["notifications"]]


def test_an_approval_card_stays_dismissed_while_its_item_has_another_card(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from contextlib import closing

    from atlas.store.db import connect
    from tests.api.document_records import work
    from tests.api.open_item_cards import an_open_item
    from tests.api.rpc import RpcError

    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The pilot comment waits for your review.")
    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    card, draft = reviewing(rpc)
    fake_openai.reply("You dismissed the comment.")
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "dismiss"})
    item = an_open_item()
    other = work("chat", "Pilot handoff", clock.now)
    now = clock.now.timestamp()
    with closing(connect()) as database:
        database.execute(
            "UPDATE execution_cards SET open_item_id=?,visible=0 WHERE task_id=?",
            (item, card["id"]),
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id,communication) VALUES(?,NULL,"
            "'Pilot handoff ready',?,'event','o',1,?,?,'Ready.')",
            (other.id, now, now, item),
        )
        database.commit()

    with pytest.raises(RpcError, match="already has a card"):
        rpc.call("trail.bring_back", {"card": "approval", "id": draft["id"]})
    assert rpc.call("approval.list")["cards"] == []


# New York's working day ends at 20:00: midnight UTC on the 10th, and on the 11th the next day.
_DAY_END = datetime(2026, 10, 10, 0, 0, tzinfo=UTC)
_NEXT_DAY_END = datetime(2026, 10, 11, 0, 0, tzinfo=UTC)


def _set_aside(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock, at: datetime
) -> tuple[str, str]:
    """An Atlas card whose work waits on a review card, that review set aside with Not now at
    `at`: (card, review)."""
    hold_what_reaches_people(fake_openai)
    config.save_rep_timezone("America/New_York")
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The pilot comment waits for your review.")
    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    card, draft = reviewing(rpc)
    clock.now = at
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "not_now"})
    return card["id"], draft["id"]


def _after_passes(rpc: Rpc, card: str) -> dict[str, object]:
    """The card once the end-time tick has had its passes at the clock's time (each 50 ms)."""
    time.sleep(1)
    return rpc.call("execution.get", {"task_id": card})["card"]


def test_back_now_on_a_set_aside_approval_card_after_the_days_end_keeps_its_card(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, draft = _set_aside(rpc, browser, fake_openai, clock, clock.now)
    clock.now = _DAY_END + timedelta(hours=1)  # 21:00 in New York, the review still aside

    rpc.call("approval.decide", {"approval_id": draft, "decision": "back_now"})
    clock.now += timedelta(seconds=EVERY)
    after = _after_passes(rpc, card)
    assert after["dismissed"] is False
    assert after["needs_you"] is True
    assert [each["id"] for each in rpc.call("approval.list")["cards"]] == [draft]


def test_a_card_set_aside_at_seven_lasts_the_night_and_ends_at_the_next_days_end(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    seven = datetime(2026, 10, 9, 23, 0, tzinfo=UTC)  # 19:00 in New York
    card, draft = _set_aside(rpc, browser, fake_openai, clock, seven)
    clock.now = _DAY_END + timedelta(seconds=EVERY)
    assert _after_passes(rpc, card)["dismissed"] is False

    clock.now = datetime.fromtimestamp(_NEXT_MORNING, UTC)
    assert _after_passes(rpc, card)["needs_you"] is True
    assert [each["id"] for each in rpc.call("approval.list")["cards"]] == [draft]
    clock.now = _NEXT_DAY_END - timedelta(minutes=1)
    assert _after_passes(rpc, card)["dismissed"] is False

    clock.now = _NEXT_DAY_END + timedelta(seconds=EVERY)
    deadline = time.monotonic() + HANG_GUARD
    while not (after := rpc.call("execution.get", {"task_id": card})["card"])["dismissed"]:
        assert time.monotonic() < deadline, "the card is still on Home"
        time.sleep(0.05)
    assert after["withdrawn_reason"].startswith("This ready-to-approve card went unanswered")
