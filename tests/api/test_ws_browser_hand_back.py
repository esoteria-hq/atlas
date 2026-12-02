"""The hand-back after Send it myself on a website send's card, Grok Bot's pending hand-over
(`~/code/atlas-studies/grokbot/prompts/real-system-prompt/cards/CARD-PRESSES.md:432`): pressing it
opens the chat's one hand-over, or adds the card to the one already open, and the Hand back that
ends it, whatever it names, has Atlas check every page it covers once, in the order a real user
meets (the Subagent's report reaches the chat first), after a reload and after an engine restart.
A Hand back that ends no hand-over holding a card wakes nothing. A window that opens the chat
again reads its Screen (`screen.state`), the hand-over among it."""

import json
import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from typing import Any

import pytest

from atlas.api.app import create_app
from atlas.approvals.site_sends import set_aside_for_rep
from atlas.integrations.cloud_computer_types import Parked, ParkedField
from atlas.store.db import open_database
from tests.api.cloud_computers import name_cloud_computer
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
    """How many turns the hand-back started since the first `asked` requests: each one's first
    request ends with the hidden wake."""
    return sum(woken_by_the_hand_back(conversation(r)[-1]) for r in fake_openai.requests[asked:])


def sent_it_myself(fake_openai: FakeOpenAI, rpc: Rpc, computer: FakeCloudComputer) -> Json:
    """Rosa's card, which the user chose to send themselves, the Subagent's report heard in the
    chat before they hand the screen back; the reply to a hand-back's wake scripted."""
    settle = fake_openai.settle
    assert isinstance(settle, Settle)
    hold_what_reaches_people(fake_openai)
    card = rosas_card(fake_openai, rpc, computer)
    decide(rpc, card, "do_it_myself")
    updates_until_settled(rpc)
    rpc.call("screen.take_over", {"session_id": card["session_id"]})
    # The Subagent ends and the chat takes its report before the user hands back. A routed reply
    # doesn't wait for that by itself, so the test does.
    settle()
    fake_openai.reply("I can see your message went to Rosa.", when=woken_by_the_hand_back)
    return card


def handing_back(card: Json, ask: object) -> Json:
    named = {} if ask is None else {"ask": ask}
    return {"session_id": card["session_id"], "continue_session": True, "ending": "done", **named}


def settled(fake_openai: FakeOpenAI) -> None:
    settle = fake_openai.settle
    assert isinstance(settle, Settle)
    settle.engine.passes(2)
    settle()


def test_handing_back_after_the_subagent_reported_wakes_atlas_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
    asked = len(fake_openai.requests)

    handed = rpc.call("screen.hand_back", handing_back(card, card["id"]))

    settled(fake_openai)
    assert handed["continuation"] == "queued"
    assert wakes_since(fake_openai, asked) == 1, "the hand-back didn't wake Atlas exactly once"


def test_after_a_reload_the_hand_back_names_its_hand_over_and_wakes_atlas_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
    asked = len(fake_openai.requests)

    reloaded = rpc.call("screen.state", {"session_id": card["session_id"]})
    rpc.call("screen.hand_back", handing_back(card, reloaded["ask"]))

    settled(fake_openai)
    assert (reloaded["holder"], reloaded["ask"]) == ("rep", card["id"])
    assert wakes_since(fake_openai, asked) == 1, "the hand-back didn't wake Atlas exactly once"
    assert rpc.call("screen.state", {"session_id": card["session_id"]})["ask"] is None


def test_a_hand_back_naming_another_ask_still_ends_the_hand_over_and_wakes_atlas_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """While the user holds the Screen after Send it myself, something else asks for it (Atlas's
    run asking them to take over), so the desktop's Hand back names that ask instead of the card:
    it ends the chat's hand-over all the same, so the card keeps its ending and Atlas is woken
    once to check the page."""
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
    asked = len(fake_openai.requests)

    handed = rpc.call("screen.hand_back", handing_back(card, "call-request-take-over"))

    settled(fake_openai)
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
    """While the user holds the Screen after Send it myself, they ask for more in the chat and
    the chat asks them to take over: their Hand back carries the chat's turn on, and the same
    Hand back ends the hand-over, so what it carries on with tells it to check the page the user
    sent themselves (no separate wake starts beside the carried-on turn)."""
    card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    def resumed(body: Json) -> bool:
        return chat(body) and "Hand back returned control" in task_note(body)

    more = "Read my Sales Navigator account too."
    take_over = {"reason": "other", "instruction": "Sign in to Sales Navigator"}
    fake_openai.reply(ToolCall("RequestTakeOver", take_over), when=chat)
    fake_openai.reply("Your account is read.", when=resumed)
    rpc.received()  # what Rosa's Subagent's report turn said, read before the user writes again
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

    settled(fake_openai)
    carried_on = [task_note(body) for body in fake_openai.requests if resumed(body)]
    endings = rpc.call("screen.endings", {"session_id": card["session_id"]})["endings"]
    assert handed["continuation"] == "queued"
    assert carried_on, "the Hand back didn't carry the chat on"
    assert card["summary"] in carried_on[-1], (
        "Atlas wasn't told to check the page the user sent themselves"
    )
    assert (card["id"], "done") in {(e["ask"], e["ending"]) for e in endings}


def waiting_turn(rpc: Rpc, session_id: str) -> Json:
    """The turn of `session_id`'s chat that waits on the user's take over."""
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
    settled(fake_openai)
    asked = len(fake_openai.requests)

    rpc.call("screen.take_over", {"session_id": card["session_id"]})
    again = rpc.call("screen.hand_back", handing_back(card, card["id"]))

    settled(fake_openai)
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
    """A Send it myself card an engine before this one set aside (from before hand-overs, or one
    restarted since): a later Take over and Hand back in the chat, for anything, mustn't start a
    turn out of the blue about that card."""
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

    settled(fake_openai)
    assert handed["continuation"] == "not_waiting"
    assert wakes_since(fake_openai, asked) == 0, "a hand-back woke Atlas about an old card"


@pytest.mark.parametrize("late", [0, 11], ids=["on time", "late"])
def test_handing_back_after_sending_it_yourself_wakes_atlas_to_check_the_page(
    late: float, fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Grok Bot's "do it on the screen" (`.scratch/chat-cards/issues/11-send-it-myself.md`): the
    user's Hand back, naming the card's hand-over, resumes Atlas once, told they sent it
    themselves, never to send it again. Late: the wake reaches the model after the 10 s this test
    once waited (2026-11-08, eight workers). Its reply is scripted before the decision, so nothing
    waits for the Subagent to report first (`tests/fakes/runs_due.py`): that order is
    `sent_it_myself`'s."""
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
    """The Subagent's report wakes the chat, and the user hands back while that turn still
    answers (the order a busy machine gave CI's shard every time): the turn the hand-back wakes
    reads the answer first and the hand-back last, never the hand-back as already answered."""
    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    answering = Hold()

    def heard_the_report(body: Json) -> bool:
        chat = not in_computer_use(body) and not is_side_call(body)
        return chat and not woken_by_the_hand_back(body)

    # The Subagent can end only once the card is decided, which wakes its report turn.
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
    """A reloaded window hears no `computer.update` from before it attached
    (`.scratch/ci-runs-per-pr/issues/16-a-reload-keeps-the-screen-a-card-waits-on.md`):
    `screen.state` tells it what the cloud computer last told the chat, that the website card
    waits on its page, and, after Send it myself, that the user holds the computer, for which
    task, and the hand-over whose Hand back wakes Atlas (`ask`: the card), until they hand it
    back."""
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
    """One run of the engine on the test's ATLAS_HOME and cloud computer, with one client
    socket: a second in the same test is the engine restarted (a deploy, a crash)."""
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
    """Asked to remove Rosa and Dana as connections, the computerUse Subagent parks each one's
    Remove connection on its own card: two cards waiting in the one chat."""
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
    """The user's Send it myself on `card`, as the desktop presses it: the card set aside, then
    the chat's cloud computer taken for it."""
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
    """The engine restarts (a deploy, a crash) while the user holds the Screen after Send it
    myself: Grok Bot keeps the pending hand-over on its server, in the agent's live state
    (`box_handoff_request_id`, `~/code/atlas-studies/grokbot/changelog/trace-D.md:82`), so a
    window that opens the chat again still shows Hand back, and pressing it still wakes Atlas to
    check the page, once."""
    with engine(fake_openai, clock, fake_cloud_computer) as rpc:
        card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)

    with engine(fake_openai, clock, fake_cloud_computer) as rpc:
        asked = len(fake_openai.requests)
        reloaded = rpc.call("screen.state", {"session_id": card["session_id"]})
        handed = rpc.call("screen.hand_back", handing_back(card, reloaded["ask"]))
        settled(fake_openai)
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
    """A hand-over already ended stays ended through a restart: neither the restart nor a later
    Take over and Hand back naming the card starts a turn about it."""
    with engine(fake_openai, clock, fake_cloud_computer) as rpc:
        card = sent_it_myself(fake_openai, rpc, fake_cloud_computer)
        rpc.call("screen.hand_back", handing_back(card, card["id"]))
        settled(fake_openai)
        asked = len(fake_openai.requests)

    with engine(fake_openai, clock, fake_cloud_computer) as rpc:
        settled(fake_openai)
        restarted = rpc.call("screen.state", {"session_id": card["session_id"]})
        rpc.call("screen.take_over", {"session_id": card["session_id"]})
        again = rpc.call("screen.hand_back", handing_back(card, card["id"]))
        settled(fake_openai)

    assert (restarted["holder"], restarted["ask"]) == ("atlas", None)
    assert again["continuation"] == "not_waiting"
    assert wakes_since(fake_openai, asked) == 0, "a hand-over already ended woke Atlas again"


def test_one_hand_back_after_sending_two_cards_yourself_wakes_atlas_once_to_check_both(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Send it myself on a second card before handing back adds it to the chat's one pending
    hand-over (Grok Bot keeps one per agent: `box_handoff_request_id`, `changelog/trace-D.md:82`),
    so the one Hand back wakes Atlas once, told of both pages, and keeps both cards' endings, as a
    card group's one press wakes it once (docs/adr/2026-11-09-one-card-for-many-approvals.md)."""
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

    settled(fake_openai)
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

    settled(fake_openai)
    assert again["continuation"] == "not_waiting"
    assert wakes_since(fake_openai, asked) == 0, "the second hand-back woke Atlas again"
