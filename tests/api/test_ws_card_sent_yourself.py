"""A website card the user chose to send themselves says so at each stage, never "Dismissed"
(`.scratch/ci-runs-per-pr/issues/19-a-card-you-send-yourself-says-so.md`): while they hold the
Screen it says they're sending it, and once their Hand back ends the hand-over it says how it
ended, the same live, in the chat read again after a reload, and on any later read. It names the
state the card hands to the user ("Opened in Mail. Press Send there.") rather than calling it
discarded."""

from contextlib import closing
from typing import Any, cast

import pytest

from atlas.store import db
from tests.api.rpc import Rpc
from tests.api.test_ws_browser_hand_back import (
    handing_back,
    rosas_and_danas_cards,
    sent_it_myself,
    sent_myself,
    settled,
    woken_by_the_hand_back,
)
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import hold_what_reaches_people
from tests.fakes.runs_due import Settle

pytestmark = pytest.mark.usefixtures("streaming_chat")

type Json = dict[str, Any]


def in_the_chat(rpc: Rpc, card: Json) -> Json:
    """`card` as the chat shows it when it is opened again (`session.history`)."""
    history = rpc.call("session.history", {"session_id": card["session_id"]})
    found: list[Json] = []

    def look(value: object) -> None:
        if isinstance(value, dict):
            named = cast(Json, value)
            if named.get("id") == card["id"] and "outcome" in named:
                found.append(named)
            for each in named.values():
                look(each)
        elif isinstance(value, list):
            for each in cast(list[object], value):
                look(each)

    look(history)
    assert found, "the chat doesn't show the card"
    return found[-1]


def last_heard(rpc: Rpc, card: Json) -> Json | None:
    """The newest approval.update every client heard for `card`, of those not yet read."""
    heard = [
        event["payload"]["card"]
        for event in rpc.received()
        if event["type"] == "approval.update" and event["payload"]["card"]["id"] == card["id"]
    ]
    return heard[-1] if heard else None


def says(shown: Json) -> tuple[str, str | None]:
    return shown["outcome"]["state"], shown["outcome"]["word"]


def test_while_the_user_holds_the_screen_their_card_says_theyre_sending_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)

    held = in_the_chat(rpc, card)

    assert says(held) == ("working", "You're sending it"), "the card doesn't say they send it"
    assert "Hand back" in (held["outcome"]["why"] or ""), "the card doesn't say how to finish"


@pytest.mark.parametrize(
    ("ending", "said", "why"),
    [
        (
            "done",
            ("handed_back", "Handed back"),
            "Atlas checks whether it went and tells you here.",
        ),
        ("closed", ("dismissed", "Screen closed"), "You closed the Screen without handing back."),
    ],
    ids=["handed back", "screen closed"],
)
def test_once_the_user_hands_back_their_card_says_how_it_ended(
    ending: str,
    said: tuple[str, str],
    why: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
    rpc.received()

    rpc.call("screen.hand_back", {**handing_back(card, card["id"]), "ending": ending})
    settled(fake_openai)

    heard = last_heard(rpc, card)
    assert heard is not None, "nobody heard the card change at the Hand back"
    assert says(heard) == said, "the card didn't say how the Hand back ended it"
    assert heard["outcome"]["why"] == why, "the card's line doesn't say what happens next"
    assert says(in_the_chat(rpc, card)) == said, "the chat opened again says something else"
    assert rpc.call("trail.dismissed")["cards"] == [], "What Atlas did lists it as dismissed"


def test_a_hand_back_marks_no_run_as_a_failed_tool_step(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Atlas never carried the card out, so the run that proposed it keeps no failed step for it."""
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)

    rpc.call("screen.hand_back", handing_back(card, card["id"]))
    settled(fake_openai)

    assert says(in_the_chat(rpc, card)) == ("handed_back", "Handed back")
    with closing(db.connect()) as database:
        flagged = database.execute(
            "SELECT run_id FROM run_marks WHERE name = 'tool_failure'"
        ).fetchall()
    assert flagged == [], "a run that proposed the card is marked as a failed tool step"


def test_a_hand_back_that_finds_its_hand_over_ended_keeps_the_first_ones_ending(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Two Hand backs at once (the button, and the Screen closing as it hides): the first ends the
    hand-over and keeps its ending; the second finds none, so it changes nothing on the card."""
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)

    rpc.call("screen.hand_back", handing_back(card, card["id"]))
    rpc.call("screen.hand_back", {**handing_back(card, card["id"]), "ending": "closed"})
    settled(fake_openai)

    endings = rpc.call("screen.endings", {"session_id": card["session_id"]})["endings"]
    assert [(e["ask"], e["ending"]) for e in endings] == [(card["id"], "done")], (
        "the second Hand back replaced the ending of the one that ended the hand-over"
    )
    assert says(in_the_chat(rpc, card)) == ("handed_back", "Handed back")


def test_each_card_sent_yourself_in_one_hand_over_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    hold_what_reaches_people(fake_openai)
    rosas, danas = rosas_and_danas_cards(fake_openai, rpc, fake_cloud_computer)
    sent_myself(rpc, rosas)
    sent_myself(rpc, danas)
    settle = fake_openai.settle
    assert isinstance(settle, Settle)
    settle()
    fake_openai.reply("Both are gone from your connections.", when=woken_by_the_hand_back)

    assert [says(in_the_chat(rpc, each)) for each in (rosas, danas)] == [
        ("working", "You're sending it")
    ] * 2

    rpc.call("screen.hand_back", handing_back(danas, danas["id"]))
    settled(fake_openai)

    assert [says(in_the_chat(rpc, each)) for each in (rosas, danas)] == [
        ("handed_back", "Handed back")
    ] * 2
