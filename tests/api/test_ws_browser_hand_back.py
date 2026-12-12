"""The hand-back after Send it myself on a website send's card, a pending hand-over."""

import json
import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import timedelta
from typing import Any

import pytest

from atlas.api import screen_control
from atlas.api.app import create_app
from atlas.approvals.site_sends import set_aside_for_rep
from atlas.integrations.cloud_computer_types import Parked, ParkedField
from atlas.store.db import open_database
from tests.api.cloud_computers import name_cloud_computer
from tests.api.loop_passes import engine_acted
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_browser_send import rosas_card
from tests.api.tool_runs import browse_heard, in_computer_use
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, task_note
from tests.fakes.holds import Hold
from tests.fakes.reviewer import hold_what_reaches_people
from tests.fakes.runs_due import Settle
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD, until

pytestmark = pytest.mark.usefixtures("streaming_chat")

type Json = dict[str, Any]


def woken_by_the_hand_back(body: Json) -> bool:
    return "handed the screen back after" in json.dumps(body)


def wakes_since(fake_openai: FakeOpenAI, asked: int) -> int:
    return sum(woken_by_the_hand_back(conversation(r)[-1]) for r in fake_openai.requests[asked:])


def sent_it_myself(fake_openai: FakeOpenAI, rpc: Rpc, computer: FakeCloudComputer) -> Json:
    hold_what_reaches_people(fake_openai)
    card = rosas_card(fake_openai, rpc, computer)
    decide(rpc, card, "do_it_myself")
    updates_until_settled(rpc)
    rpc.call("screen.take_over", {"session_id": card["session_id"]})
    engine_acted(fake_openai)
    fake_openai.reply("I can see your message went to Rosa.", when=woken_by_the_hand_back)
    return card


def handing_back(card: Json, ask: object) -> Json:
    named = {} if ask is None else {"ask": ask}
    return {"session_id": card["session_id"], "continue_session": True, "ending": "done", **named}


def test_handing_back_after_the_subagent_reported_wakes_atlas_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
    asked = len(fake_openai.requests)

    handed = rpc.call("screen.hand_back", handing_back(card, card["id"]))

    engine_acted(fake_openai)
    assert handed["continuation"] == "queued"
    assert wakes_since(fake_openai, asked) == 1, "the hand-back didn't wake Atlas exactly once"


def test_after_a_reload_the_hand_back_names_its_hand_over_and_wakes_atlas_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
    asked = len(fake_openai.requests)

    reloaded = rpc.call("screen.state", {"session_id": card["session_id"]})
    rpc.call("screen.hand_back", handing_back(card, reloaded["ask"]))

    engine_acted(fake_openai)
    assert (reloaded["holder"], reloaded["ask"]) == ("rep", card["id"])
    assert wakes_since(fake_openai, asked) == 1, "the hand-back didn't wake Atlas exactly once"
    assert rpc.call("screen.state", {"session_id": card["session_id"]})["ask"] is None


def test_a_hand_back_naming_another_ask_still_ends_the_hand_over_and_wakes_atlas_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
    asked = len(fake_openai.requests)

    handed = rpc.call("screen.hand_back", handing_back(card, "call-request-take-over"))

    engine_acted(fake_openai)
    endings = rpc.call("screen.endings", {"session_id": card["session_id"]})["endings"]
    assert handed["continuation"] == "queued"
    assert wakes_since(fake_openai, asked) == 1, "the hand-back didn't wake Atlas exactly once"
    assert (card["id"], "done") in {(e["ask"], e["ending"]) for e in endings}, (
        "the card the user sent themselves kept no ending"
    )
    assert rpc.call("screen.state", {"session_id": card["session_id"]})["ask"] is None


def test_a_hand_back_atlas_asked_for_tells_it_to_check_the_pages_sent_yourself_too(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    def resumed(body: Json) -> bool:
        return chat(body) and "Hand back returned control" in task_note(body)

    more = "Read my Sales Navigator account too."
    take_over = {"reason": "other", "instruction": "Sign in to Sales Navigator"}
    fake_openai.reply(ToolCall("RequestTakeOver", take_over), when=chat)
    fake_openai.reply("Your account is read.", when=resumed)
    rpc.received()
    rpc.submit(card["session_id"], more)
    turn = waiting_turn(rpc, card["session_id"])

    handed = rpc.call(
        "screen.hand_back",
        {
            "session_id": turn["session_id"],
            "task_id": turn["id"],
            "continue_session": True,
            "ending": "done",
            "ask": "call-request-take-over",
        },
    )

    engine_acted(fake_openai)
    carried_on = [task_note(body) for body in fake_openai.requests if resumed(body)]
    endings = rpc.call("screen.endings", {"session_id": card["session_id"]})["endings"]
    assert handed["continuation"] == "queued"
    assert carried_on, "the Hand back didn't carry the chat on"
    assert card["summary"] in carried_on[-1], (
        "Atlas wasn't told to check the page the user sent themselves"
    )
    assert (card["id"], "done") in {(e["ask"], e["ending"]) for e in endings}


def waiting_turn(rpc: Rpc, session_id: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        turns = rpc.call("task.list", {"session_id": session_id})["tasks"]
        if waiting := [turn for turn in turns if turn["wait_reason"] == "sign-in"]:
            return waiting[0]
        assert time.monotonic() < deadline, [(t["status"], t["wait_reason"]) for t in turns]
        time.sleep(0.05)


def test_a_second_hand_back_after_sending_it_yourself_wakes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
    assert rpc.call("screen.hand_back", handing_back(card, card["id"]))["continuation"] == "queued"
    engine_acted(fake_openai)
    asked = len(fake_openai.requests)

    rpc.call("screen.take_over", {"session_id": card["session_id"]})
    again = rpc.call("screen.hand_back", handing_back(card, card["id"]))

    engine_acted(fake_openai)
    assert again["continuation"] == "not_waiting"
    assert wakes_since(fake_openai, asked) == 0, "the second hand-back woke Atlas again"


@pytest.mark.parametrize("named", [False, True], ids=["naming nothing", "naming the card"])
def test_a_hand_back_wakes_nothing_for_a_card_whose_hand_over_this_engine_never_opened(
    named: bool,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    settle = fake_openai.settle
    assert isinstance(settle, Settle)
    hold_what_reaches_people(fake_openai)
    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    with closing(open_database()) as database:
        set_aside_for_rep(database, card["id"], now=clock.now.timestamp())
    settle()
    fake_openai.reply("I can see your message went to Rosa.", when=woken_by_the_hand_back)
    asked = len(fake_openai.requests)

    rpc.call("screen.take_over", {"session_id": card["session_id"]})
    handed = rpc.call("screen.hand_back", handing_back(card, card["id"] if named else None))

    engine_acted(fake_openai)
    assert handed["continuation"] == "not_waiting"
    assert wakes_since(fake_openai, asked) == 0, "a hand-back woke Atlas about an old card"


@pytest.mark.parametrize("late", [0, 11], ids=["on time", "late"])
def test_handing_back_after_sending_it_yourself_wakes_atlas_to_check_the_page(
    late: float, fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    fake_openai.late(late, when=woken_by_the_hand_back)
    fake_openai.reply("I can see your message went to Rosa.", when=woken_by_the_hand_back)
    decide(rpc, card, "do_it_myself")
    updates_until_settled(rpc)
    asked = len(fake_openai.requests)

    rpc.call("screen.take_over", {"session_id": card["session_id"]})
    rpc.call(
        "screen.hand_back",
        {
            "session_id": card["session_id"],
            "continue_session": True,
            "ending": "done",
            "ask": card["id"],
        },
    )

    deadline = time.monotonic() + HANG_GUARD
    while not any(
        "handed the screen back after choosing" in json.dumps(r["input"])
        for r in fake_openai.requests[asked:]
    ):
        assert time.monotonic() < deadline, "Atlas was never woken after the hand-back"
        time.sleep(0.05)
    told = [
        json.dumps(r["input"])
        for r in fake_openai.requests[asked:]
        if woken_by_the_hand_back(conversation(r)[-1])
    ]
    assert len(told) == 1, "the hand-back didn't wake Atlas exactly once"
    assert "Don't send it again" in told[0]
    assert not any(r.path == "/parked/send" for r in fake_cloud_computer.requests)


def test_a_hand_back_while_the_chat_still_answers_wakes_atlas_after_that_answer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    answering = Hold()

    def heard_the_report(body: Json) -> bool:
        chat = not in_computer_use(body) and not is_side_call(body)
        return chat and not woken_by_the_hand_back(body)

    fake_openai.reply("Status: done\nThe user sends it on the Screen.", when=in_computer_use)
    fake_openai.reply(answering, "Rosa's removal is yours to send.", when=heard_the_report)
    fake_openai.reply("I can see your message went to Rosa.", when=woken_by_the_hand_back)
    decide(rpc, card, "do_it_myself")
    updates_until_settled(rpc)
    answering.wait_reached()
    asked = len(fake_openai.requests)

    rpc.call("screen.take_over", {"session_id": card["session_id"]})
    rpc.call("screen.hand_back", handing_back(card, card["id"]))
    answering.release()

    woke = until(
        lambda: [
            r for r in fake_openai.requests[asked:] if "handed the screen back after" in str(r)
        ]
    )
    said = [
        (item.get("role"), str(item.get("content")))
        for item in conversation(woke[0])
        if item.get("type") == "message"
    ]
    assert woken_by_the_hand_back(conversation(woke[0])[-1]), said[-3:]
    assert ("assistant", "Rosa's removal is yours to send.") in said, said[-3:]


def test_a_window_opening_the_chat_again_reads_the_screen_its_card_or_the_user_waits_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    session = card["session_id"]

    waiting = rpc.call("screen.state", {"session_id": session})

    assert waiting["computer"]["state"] == "ready"
    assert (waiting["holder"], waiting["task_id"], waiting["card_waiting"], waiting["ask"]) == (
        "atlas",
        None,
        True,
        None,
    )

    fake_openai.reply("Over to you on the Screen.", when=lambda body: card["id"] in task_note(body))
    decide(rpc, card, "do_it_myself")
    updates_until_settled(rpc)
    taken = rpc.call("screen.take_over", {"session_id": session})

    held = rpc.call("screen.state", {"session_id": session})

    assert held["computer"]["state"] == "rep_has_control"
    assert (held["holder"], held["task_id"], held["card_waiting"], held["ask"]) == (
        "rep",
        taken["task_id"],
        False,
        card["id"],
    )

    rpc.call("screen.hand_back", {"session_id": session, "ending": "done", "ask": card["id"]})

    handed_back = rpc.call("screen.state", {"session_id": session})
    assert (handed_back["holder"], handed_back["ask"]) == ("atlas", None)


def test_a_chat_the_cloud_computer_never_worked_for_has_no_screen_waiting(rpc: Rpc) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]

    assert rpc.call("screen.state", {"session_id": session}) == {
        "computer": None,
        "holder": "atlas",
        "task_id": None,
        "card_waiting": False,
        "ask": None,
    }


@contextmanager
def engine(
    fake_openai: FakeOpenAI, clock: MovableClock, computer: FakeCloudComputer
) -> Generator[Rpc]:
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        cloud_computer=computer.client(),
        run_briefs=False,
        restart_within=0,
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def rosas_and_danas_cards(
    fake_openai: FakeOpenAI, rpc: Rpc, computer: FakeCloudComputer
) -> tuple[Json, Json]:
    name_cloud_computer()
    pages = (
        ("Rosa Lima", "https://www.linkedin.com/in/rosa-lima", 21),
        ("Dana Reyes", "https://www.linkedin.com/in/dana-reyes", 22),
    )
    calls: list[ToolCall] = []
    for name, url, ref in pages:
        computer.page(url, title=name, snapshot=f"[{ref}]<button />Remove connection")
        computer.parks(
            ref,
            Parked(
                parked_id=f"parked-{ref}",
                url=url,
                title=name,
                button="Remove connection",
                fields=[ParkedField("Connection", name)],
                picture="",
            ),
        )
        calls += [
            ToolCall("OpenUrl", {"url": url}),
            ToolCall(
                "ProposeElementClick",
                {"ref": ref, "summary": f"Remove {name} from your LinkedIn connections"},
            ),
        ]
    browse_heard(
        fake_openai,
        rpc,
        "Remove Rosa Lima and Dana Reyes from my LinkedIn connections.",
        *calls,
        report="Status: blocked\nRemoving both waits on your approval of their cards.",
    )
    cards = rpc.call("approval.list")["cards"]
    [rosas] = [card for card in cards if "Rosa Lima" in card["summary"]]
    [danas] = [card for card in cards if "Dana Reyes" in card["summary"]]
    return rosas, danas


def sent_myself(rpc: Rpc, card: Json) -> None:
    decide(rpc, card, "do_it_myself")
    while True:
        event = rpc.event()
        updated: Json = event["payload"]["card"] if event["type"] == "approval.update" else {}
        if updated.get("id") == card["id"] and updated["status"] not in ("pending", "sending"):
            break
    rpc.call("screen.take_over", {"session_id": card["session_id"]})


def test_after_an_engine_restart_the_user_still_holds_the_screen_and_the_hand_back_wakes_atlas_once(
    fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer, clock: MovableClock
) -> None:
    with engine(fake_openai, clock, fake_cloud_computer) as rpc:
        card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)

    with engine(fake_openai, clock, fake_cloud_computer) as rpc:
        asked = len(fake_openai.requests)
        reloaded = rpc.call("screen.state", {"session_id": card["session_id"]})
        handed = rpc.call("screen.hand_back", handing_back(card, reloaded["ask"]))
        engine_acted(fake_openai)
        again = rpc.call("screen.state", {"session_id": card["session_id"]})

    assert (reloaded["holder"], reloaded["ask"]) == ("rep", card["id"]), (
        "the restarted engine forgot the user holds the Screen for the card"
    )
    assert reloaded["task_id"] is not None
    assert handed["continuation"] == "queued"
    assert wakes_since(fake_openai, asked) == 1, "the hand-back didn't wake Atlas exactly once"
    assert (again["holder"], again["ask"]) == ("atlas", None)


def test_an_engine_restart_after_the_hand_back_wakes_nothing(
    fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer, clock: MovableClock
) -> None:
    with engine(fake_openai, clock, fake_cloud_computer) as rpc:
        card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
        rpc.call("screen.hand_back", handing_back(card, card["id"]))
        engine_acted(fake_openai)
        asked = len(fake_openai.requests)

    with engine(fake_openai, clock, fake_cloud_computer) as rpc:
        engine_acted(fake_openai)
        restarted = rpc.call("screen.state", {"session_id": card["session_id"]})
        rpc.call("screen.take_over", {"session_id": card["session_id"]})
        again = rpc.call("screen.hand_back", handing_back(card, card["id"]))
        engine_acted(fake_openai)

    assert (restarted["holder"], restarted["ask"]) == ("atlas", None)
    assert again["continuation"] == "not_waiting"
    assert wakes_since(fake_openai, asked) == 0, "a hand-over already ended woke Atlas again"


def test_one_hand_back_after_sending_two_cards_yourself_wakes_atlas_once_to_check_both(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """One press, one wake (docs/adr/2026-11-09-one-card-for-many-approvals.md)."""
    hold_what_reaches_people(fake_openai)
    rosas, danas = rosas_and_danas_cards(fake_openai, rpc, fake_cloud_computer)
    sent_myself(rpc, rosas)
    sent_myself(rpc, danas)
    settle = fake_openai.settle
    assert isinstance(settle, Settle)
    settle()
    fake_openai.reply("Both are gone from your connections.", when=woken_by_the_hand_back)
    asked = len(fake_openai.requests)
    holding = rpc.call("screen.state", {"session_id": rosas["session_id"]})

    handed = rpc.call("screen.hand_back", handing_back(danas, holding["ask"]))

    engine_acted(fake_openai)
    woken = [
        json.dumps(conversation(r)[-1])
        for r in fake_openai.requests[asked:]
        if woken_by_the_hand_back(conversation(r)[-1])
    ]
    endings = rpc.call("screen.endings", {"session_id": rosas["session_id"]})["endings"]
    assert handed["continuation"] == "queued"
    assert len(woken) == 1, "the hand-back didn't wake Atlas exactly once"
    assert "Remove Rosa Lima" in woken[0], "the wake didn't ask Atlas to check Rosa's page"
    assert "Remove Dana Reyes" in woken[0], "the wake didn't ask Atlas to check Dana's page"
    assert {(e["ask"], e["ending"]) for e in endings} >= {
        (rosas["id"], "done"),
        (danas["id"], "done"),
    }, "each card the user sent themselves didn't keep its ending"

    asked = len(fake_openai.requests)
    rpc.call("screen.take_over", {"session_id": rosas["session_id"]})
    again = rpc.call("screen.hand_back", handing_back(danas, danas["id"]))

    engine_acted(fake_openai)
    assert again["continuation"] == "not_waiting"
    assert wakes_since(fake_openai, asked) == 0, "the second hand-back woke Atlas again"


@pytest.fixture
def fast_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(screen_control, "EXPIRE_LOOK_SECONDS", 0.05)


def test_send_it_myself_hand_over_expires_after_24_hours(
    fast_expiry: None,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
    rpc.received()
    asked = len(fake_openai.requests)

    clock.now += timedelta(hours=24, minutes=2)
    until(
        lambda: (
            (card["id"], "expired")
            in {
                (e["ask"], e["ending"])
                for e in rpc.call("screen.endings", {"session_id": card["session_id"]})["endings"]
            }
        )
    )
    until(lambda: wakes_since(fake_openai, asked) == 1)

    state = rpc.call("screen.state", {"session_id": card["session_id"]})
    assert (state["holder"], state["ask"]) == ("atlas", None)
    updates = [
        e["payload"]["card"]
        for e in rpc.received()
        if e["type"] == "approval.update" and e["payload"]["card"]["id"] == card["id"]
    ]
    assert updates, "expiring a Send it myself hand-over did not restate its card"
    updated = updates[-1]
    assert updated["outcome"]["state"] == "expired"
    assert updated["outcome"]["word"] == "Expired"
    told = [
        json.dumps(r["input"])
        for r in fake_openai.requests[asked:]
        if woken_by_the_hand_back(conversation(r)[-1])
    ]
    assert len(told) == 1
    assert "24 hours" in told[0]
