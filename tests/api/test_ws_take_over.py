"""Take over and Hand back through the engine: the user takes the cloud computer on the Screen and
gives it back. When Atlas asked for them, the chat asked (`RequestTakeOver`, once its computerUse
Subagent reported the step blocked, as Grok Bot's main agent does), and handing back carries the
chat's turn on. A helper's own hand-over, which a profile may keep from before the chat alone
asked (`helpers_hand_over`), is carried on the same way."""

import json
import time
import uuid
from contextlib import closing

import pytest

from atlas.store import db, sessions, tasks
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import Json, in_computer_use, run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import (
    FakeOpenAI,
    Hold,
    ToolCall,
    conversation,
    prompt_sent,
    task_note,
)
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def named() -> None:
    name_cloud_computer()


def computer_updates(rpc: Rpc, count: int) -> list[Json]:
    """The next `count` computer.update events the user's window hears, or those it heard
    within `HANG_GUARD`."""
    found: list[Json] = []
    deadline = time.monotonic() + HANG_GUARD
    while len(found) < count and time.monotonic() < deadline:
        found += [e["payload"] for e in rpc.received() if e["type"] == "computer.update"]
        time.sleep(0.05)
    return found


def chat(body: Json) -> bool:
    return not in_computer_use(body) and not is_side_call(body)


def a_helper_asked_to_take_over(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    arguments: Json,
    asked: str = "Read my account",
    call_id: str | None = None,
) -> Json:
    """The user asks for work on a site; the chat hands it to a computerUse Subagent (its Task
    call `call_id`), which asks them to take over itself (`RequestTakeOver` with `arguments`), as
    one could before the chat alone asked (`helpers_hand_over`). That Subagent's task, waiting."""
    start = {"subagent_type": "computerUse", "description": "The site", "prompt": asked}
    fake_openai.reply(ToolCall("Task", start, call_id=call_id), when=chat)
    fake_openai.reply("Over to you on the Screen when it asks.", when=chat)
    fake_openai.reply(ToolCall("RequestTakeOver", arguments), when=in_computer_use)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, asked)
    [parent] = rpc.call("task.list", {"session_id": session})["tasks"]
    deadline = time.monotonic() + HANG_GUARD
    while True:
        children = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"] == parent["id"]]
        if children and children[0]["status"] == "waiting":
            return children[0]
        assert time.monotonic() < deadline, children
        time.sleep(0.05)


BLOCKED = "Status: blocked\nSales Navigator asks for a sign-in: Email and Password."


def handed_back(body: Json) -> bool:
    """The chat's request once the user's Hand back carried its turn on."""
    return chat(body) and "Hand back returned control" in task_note(body)


def asked_to_take_over(
    fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, asked: str = "Read my account"
) -> Json:
    """The user asks for work on a site; the chat's computerUse Subagent reports it blocked on a
    sign-in, and the chat hands the user the screen (`RequestTakeOver` with `arguments`), as
    Grok Bot's main agent does. The chat's turn, waiting on the user."""
    start = {
        "subagent_type": "computerUse",
        "description": "The site",
        "prompt": asked,
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start), when=chat)
    fake_openai.reply(BLOCKED, when=in_computer_use)
    fake_openai.reply(ToolCall("RequestTakeOver", arguments), when=chat)
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, asked)
    # The chat's window draws its Take over card from this, as no tool step reaches it.
    assert [e for e in events if e["type"] == "screen.requested"], [e["type"] for e in events]
    [turn] = [t for t in settled(rpc) if t["session_id"] == session and not t["parent_id"]]
    return turn


def test_the_chat_hands_the_user_the_screen_and_resumes_its_helper_after_hand_back(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Grok Bot's computerUse "can't talk to the user or hand off the box" and reports the human
    step (grok-re `system-prompt/helpers/computerUse.md:55`); its main agent hands off the box
    ("The handoff is the ask", `box-prompt.ts:41`) and, after the hand-back, dispatches the
    Subagent again. The screen handed over is the browser the helper drove: the chat's own."""
    turn = asked_to_take_over(
        fake_openai, rpc, {"reason": "auth", "instruction": "Sign in to Sales Navigator"}
    )
    assert (turn["status"], turn["wait_reason"]) == ("waiting", "sign-in"), turn["result"]
    [helper] = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"] == turn["id"]]
    assert helper["status"] == "completed", helper
    rpc.call("screen.take_over", {"session_id": turn["session_id"]})
    assert fake_cloud_computer.requests[-1].body["task_id"] == turn["id"]
    rpc.received()
    resume = {
        "subagent_type": "computerUse",
        "description": "The site",
        "prompt": "The user signed in. Read the account.",
        "resume": helper["id"],
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", resume), when=handed_back)
    fake_openai.reply("Status: done\nThe account is read.", when=in_computer_use)
    fake_openai.fallback_reply("You're signed in; your account is read.", when=chat)

    handed = rpc.call(
        "screen.hand_back", {"session_id": turn["session_id"], "continue_session": True}
    )
    heard = computer_updates(rpc, 1)
    listed = settled(rpc)

    assert (handed["holder"], handed["continuation"]) == ("atlas", "queued")
    assert (handed["task_id"], handed["message_id"]) == (turn["id"], None)
    [hand_back] = [r for r in fake_cloud_computer.requests if r.path == "/screen/hand-back"]
    assert hand_back.body["task_id"] == turn["id"]
    # The orb hears Atlas has the cloud computer again.
    assert [update["state"] for update in heard][:1] == ["ready"]
    woken = [body for body in fake_openai.requests if handed_back(body)][0]
    assert f"Hand back returned control for task {turn['id']}." in task_note(woken)
    user_said = [item for item in conversation(woken) if item.get("role") == "user"][-1]
    assert not user_said["content"].startswith("I'm done")
    assert all(task["status"] == "completed" for task in listed), listed
    resumed = json.dumps(conversation([b for b in fake_openai.requests if in_computer_use(b)][-1]))
    assert "The user signed in. Read the account." in resumed
    assert "asks for a sign-in: Email and Password." in resumed, "the helper kept its context"


def settled(rpc: Rpc) -> list[Json]:
    """Every task, once none is still to run or running."""
    deadline = time.monotonic() + HANG_GUARD
    listed = rpc.call("task.list")["tasks"]
    while any(
        task["status"] in {"ready", "running"}
        or (
            task["wait_reason"] == "children"
            and any(
                child["parent_id"] == task["id"]
                and child["status"] in {"ready", "running", "completed"}
                for child in listed
            )
        )
        for task in listed
    ):
        assert time.monotonic() < deadline, [(t["status"], t["wait_reason"]) for t in listed]
        time.sleep(0.05)
        listed = rpc.call("task.list")["tasks"]
    return listed


def quiet(fake_openai: FakeOpenAI, rpc: Rpc) -> int:
    """The number of run requests once no task runs and none came for a second."""
    while True:
        settled(rpc)
        before = len(fake_openai.requests)
        time.sleep(1)
        if len(fake_openai.requests) == before:
            return before


def test_take_over_gives_the_rep_the_cloud_computer_and_the_orb_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    turn = asked_to_take_over(fake_openai, rpc, {"reason": "Sales Navigator wants a sign-in"})
    rpc.received()

    taken = rpc.call("screen.take_over", {"session_id": turn["session_id"]})

    assert taken["holder"] == "rep"
    assert taken["task_id"] == turn["id"]
    assert taken["continuation"] == "not_requested"
    assert fake_cloud_computer.paths()[-1] == "/screen/take-over"
    assert fake_cloud_computer.requests[-1].body["task_id"] == turn["id"]
    assert computer_updates(rpc, 1) == [
        {
            "state": "rep_has_control",
            "text": "You have the cloud computer",
            "page_title": None,
            "page_url": None,
            "task_id": None,
            "route": "cloud",
            "held_by": "user",
            "lifecycle": "ready",
        }
    ]


def test_handing_back_without_an_ask_starts_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    turn = asked_to_take_over(fake_openai, rpc, {"reason": "a code"})
    rpc.call("screen.take_over", {"session_id": turn["session_id"]})
    requests_before = len(fake_openai.requests)

    handed = rpc.call("screen.hand_back", {"session_id": turn["session_id"]})

    assert handed["holder"] == "atlas"
    assert handed["continuation"] == "not_requested"
    assert fake_openai.asked_nothing_new_since(requests_before)


def test_browser_ask_user_asks_for_the_rep_and_its_step_offers_take_over(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    turn = asked_to_take_over(fake_openai, rpc, {"reason": "Sales Navigator wants a sign-in"})

    [step] = [step for step in turn["steps"] if step["name"] == "RequestTakeOver"]
    assert step["summary"] == (
        "Asked you to take over on the Screen: Sales Navigator wants a sign-in."
    )
    assert step["status"] == "completed"


def test_a_browser_tool_while_the_rep_has_control_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    has_control = "The rep has control of the cloud computer: wait until they hand it back."
    fake_cloud_computer.refuse_next("/browser/snapshot", 409, has_control)

    result = run_tool(fake_openai, rpc, "ReadPageElements", {}).result

    assert result == {"error": has_control}


def test_manual_human_step_retains_its_purpose_and_owned_task(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    turn = asked_to_take_over(
        fake_openai, rpc, {"purpose": "manual", "reason": "Inspect this public chart"}
    )

    assert turn["human_control"] == {
        "task_id": turn["id"],
        "purpose": "manual",
        "reason": "Inspect this public chart",
    }


def test_the_step_atlas_asked_for_outlives_the_hand_back(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    """The settled card names the step Atlas asked for, as Grok Bot's shows its instruction
    (`updates-2026-11-13/areas/07-computers/prompts/take-over-and-hand-back.md:12`): the step is
    still read once the chat carries on and finishes."""
    turn = asked_to_take_over(
        fake_openai,
        rpc,
        {"reason": "other", "instruction": "Click Continue on the Vendor portal page"},
        "Open the Vendor portal, click Continue and tell me what it shows",
    )
    fake_openai.fallback_reply("It's blocked.", when=chat)

    rpc.call(
        "screen.hand_back",
        {"session_id": turn["session_id"], "continue_session": True, "ending": "skipped"},
    )
    [after] = [task for task in settled(rpc) if task["id"] == turn["id"]]

    assert after["status"] == "completed"
    assert after["human_control"] == {
        "task_id": turn["id"],
        "purpose": "manual",
        "reason": "Click Continue on the Vendor portal page",
    }


def test_handback_refuses_a_task_from_another_session_before_returning_control(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    first, second = (
        asked_to_take_over(fake_openai, rpc, {"reason": "Sign in"}, "Open the site; I'll sign in")
        for _ in range(2)
    )
    rpc.call("screen.take_over", {"session_id": second["session_id"]})
    before = fake_cloud_computer.paths()
    with pytest.raises(RpcError, match="task"):
        rpc.call(
            "screen.hand_back",
            {"session_id": second["session_id"], "task_id": first["id"], "continue_session": True},
        )
    assert fake_cloud_computer.paths() == before
    [still] = [t for t in rpc.call("task.list")["tasks"] if t["id"] == first["id"]]
    assert still["status"] == "waiting"


def test_handback_does_not_restart_a_cancelled_wait_or_change_another_task(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    first, second = (
        asked_to_take_over(
            fake_openai,
            rpc,
            {"purpose": "manual", "reason": "Inspect this chart"},
            "Let me inspect this public chart",
        )
        for _ in range(2)
    )
    rpc.call("screen.take_over", {"session_id": first["session_id"], "task_id": first["id"]})
    rpc.call("task.stop", {"task_id": first["id"]})
    requests = quiet(fake_openai, rpc)
    result = rpc.call(
        "screen.hand_back",
        {"session_id": first["session_id"], "task_id": first["id"], "continue_session": True},
    )
    assert result["continuation"] == "not_waiting"
    assert result["holder"] == "atlas"
    status = {t["id"]: t["status"] for t in rpc.call("task.list")["tasks"]}
    assert (status[first["id"]], status[second["id"]]) == ("stopped", "waiting")
    assert fake_openai.asked_nothing_new_since(requests)


@pytest.mark.parametrize(
    ("ending", "told"),
    [
        ("done", "This does not confirm sign-in or task success."),
        ("skipped", "Treat it as declined: do not assume the step happened"),
        ("closed", "they may or may not have finished the step you asked for"),
    ],
)
def test_each_way_back_tells_atlas_what_happened_grok_bots_way(
    fake_openai: FakeOpenAI, rpc: Rpc, ending: str, told: str
) -> None:
    """I'm done, Skip, or closing the screen (`.scratch/chat-cards/issues/10-take-over-on-the-chat-
    card.md`): each resumes Atlas with its own words."""
    turn = asked_to_take_over(fake_openai, rpc, {"reason": "a sign-in"})
    rpc.call("screen.take_over", {"session_id": turn["session_id"]})
    computer_updates(rpc, 1)
    fake_openai.fallback_reply("Carrying on.", when=chat)

    handed = rpc.call(
        "screen.hand_back",
        {"session_id": turn["session_id"], "continue_session": True, "ending": ending},
    )
    settled(rpc)

    assert handed["continuation"] == "queued"
    resumed = [body for body in fake_openai.requests if handed_back(body)][-1]
    assert told in task_note(resumed)


@pytest.mark.parametrize(
    ("ending", "took_it"),
    [("done", True), ("skipped", True), ("skipped", False), ("closed", True)],
)
def test_every_way_back_has_atlas_look_at_the_page_again_first(
    fake_openai: FakeOpenAI, rpc: Rpc, ending: str, took_it: bool
) -> None:
    """Live run 2026-11-17-07-41-04-32650 (b1): the user typed a password and pressed Skip, and the
    helper reported the password box "empty" from its look before they took the screen. Grok
    Bot's resume: "start by using the read-only Screenshot tool to see what they changed" and
    "you never see their password or code" (grok-re `system-prompt/tools-all/TOOLS.md:243`)."""
    turn = asked_to_take_over(fake_openai, rpc, {"reason": "a sign-in"})
    if took_it:
        rpc.call("screen.take_over", {"session_id": turn["session_id"]})
        computer_updates(rpc, 1)
    fake_openai.fallback_reply("Carrying on.", when=chat)

    rpc.call(
        "screen.hand_back",
        {"session_id": turn["session_id"], "continue_session": True, "ending": ending},
    )
    settled(rpc)

    resumed = task_note([body for body in fake_openai.requests if handed_back(body)][-1])
    assert "Start by looking at the page again" in resumed
    assert "see what they changed" in resumed
    assert "you never see their password or code" in resumed


@pytest.mark.parametrize(
    ("took_it", "told", "not_told"),
    [
        (
            True,
            "The user took the screen, then pressed Skip: they declined the step you asked for",
            "dismissed your request",
        ),
        (False, "The user dismissed your request for the screen", "took the screen"),
    ],
)
def test_a_skip_says_whether_the_user_had_taken_the_screen(
    fake_openai: FakeOpenAI, rpc: Rpc, took_it: bool, told: str, not_told: str
) -> None:
    """Live run 2026-11-16-20-25-09-31054 (b5): told "dismissed your request" after the user took
    the screen and typed, the chat said the hand-over expired before they took it."""
    turn = asked_to_take_over(fake_openai, rpc, {"reason": "a sign-in"})
    if took_it:
        rpc.call("screen.take_over", {"session_id": turn["session_id"]})
    fake_openai.fallback_reply("It's blocked.", when=chat)

    rpc.call(
        "screen.hand_back",
        {"session_id": turn["session_id"], "continue_session": True, "ending": "skipped"},
    )
    settled(rpc)

    resumed = task_note([body for body in fake_openai.requests if handed_back(body)][-1])
    assert told in resumed
    assert not_told not in resumed


def test_an_asks_ending_is_kept_for_the_chat_that_shows_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    turn = asked_to_take_over(fake_openai, rpc, {"reason": "a sign-in"})
    fake_openai.fallback_reply("Carrying on.", when=chat)

    rpc.call(
        "screen.hand_back",
        {
            "session_id": turn["session_id"],
            "continue_session": True,
            "ending": "skipped",
            "ask": "call-ask",
        },
    )
    settled(rpc)

    shown = {"ask": "call-ask", "ending": "skipped"}
    endings = rpc.call("screen.endings", {"session_id": turn["session_id"]})["endings"]
    assert endings == [shown]
    assert rpc.call("screen.endings", {"session_id": "another-chat"})["endings"] == []


def _atlas_took_a_turn_of_its_own(session_id: str) -> None:
    """A finished turn Atlas started itself in the chat, as a decided chat card's hidden wake
    starts one (`chat_wakes.own_turn`): the chat's newest top-level task."""
    now = time.time()
    with closing(db.connect()) as database:
        woke = sessions.add_message(
            database,
            session_id,
            sessions.Message(
                "user",
                "The user sent the email.",
                display_metadata=sessions.DisplayMetadata(from_atlas=True),
            ),
            now=now,
        )
        turn = tasks.begin(
            database,
            session_id=session_id,
            message_id=woke,
            instruction="The user sent the email.",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now,
        )
        tasks.finish(database, turn, "completed", now=now)


@pytest.mark.usefixtures("helpers_hand_over")
def test_a_hand_over_is_read_with_its_call_after_a_newer_turn_in_the_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """A helper's Take over card stays where it was asked, whatever turn comes later, as Grok
    Bot's hand-over is a transcript entry drawn in place (`host-main.cjs:796708-796713`): the chat
    reads every hand-over of its turns with the Task call that started its helper, though the
    newest turn's read no longer holds that helper."""
    child = a_helper_asked_to_take_over(
        fake_openai, rpc, {"reason": "a sign-in"}, call_id="task-call"
    )
    [parent] = [t for t in rpc.call("task.list")["tasks"] if t["id"] == child["parent_id"]]
    _atlas_took_a_turn_of_its_own(parent["session_id"])
    newest = rpc.call("task.list", {"session_id": parent["session_id"], "latest": True})["tasks"]
    assert child["id"] not in [t["id"] for t in newest], newest

    listed = rpc.call("task.list", {"session_id": parent["session_id"], "hand_overs": True})

    assert [
        (t["id"], t["started_by"], t["status"], t["wait_reason"], t["human_control"]["reason"])
        for t in listed["tasks"]
    ] == [(child["id"], "task-call", "waiting", "sign-in", "a sign-in")]


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    *_, item = (
        item
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])


def _asked_the_chat_meanwhile(
    fake_openai: FakeOpenAI, rpc: Rpc, child: Json, call: ToolCall
) -> None:
    """The user, holding the Screen, asks the chat something that has it make `call`."""
    [parent] = [t for t in rpc.call("task.list")["tasks"] if t["id"] == child["parent_id"]]
    fake_openai.reply(call, when=chat)
    fake_openai.fallback_reply("It waits on you to hand back the screen.", when=chat)
    rpc.submit(parent["session_id"], "Have it read the invoices too")
    quiet(fake_openai, rpc)


def _still_waiting_on_the_hand_back(rpc: Rpc, child: Json) -> None:
    [now] = rpc.call("task.list", {"task_id": child["id"]})["tasks"]
    assert (now["status"], now["wait_reason"]) == ("waiting", "sign-in"), now


@pytest.mark.usefixtures("helpers_hand_over")
def test_a_message_to_a_helper_waiting_on_hand_back_is_refused_and_leaves_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Live run 2026-11-17-07-41-04-32650 (B4): the chat's message woke a helper waiting on the
    user's Hand back, and its Take over card went while the user still held the Screen. Grok Bot
    ends a hand-over only on the user's press (`forever-box.ts:2`) and refuses a message to a
    Subagent that isn't running (`sand-subagent-management-tools.ts:302`)."""
    child = a_helper_asked_to_take_over(fake_openai, rpc, {"reason": "a sign-in"})
    rpc.call("screen.take_over", {"session_id": child["session_id"]})
    message = {"subagent_id": child["id"], "message": "Also read the invoices."}

    _asked_the_chat_meanwhile(
        fake_openai, rpc, child, ToolCall("MessageSubagent", message, call_id="m")
    )

    refused = _output(fake_openai, "m")["error"]
    assert "waiting on the user to hand back the screen" in refused, refused
    assert "revived" in refused, refused
    _still_waiting_on_the_hand_back(rpc, child)
    fake_openai.reply("Status: done\nSigned in.", when=in_computer_use)
    handed = rpc.call(
        "screen.hand_back", {"session_id": child["session_id"], "continue_session": True}
    )
    settled(rpc)
    assert handed["continuation"] == "queued"
    [done] = rpc.call("task.list", {"task_id": child["id"]})["tasks"]
    assert done["status"] == "completed"
    resumed = [body for body in fake_openai.requests if in_computer_use(body)][-1]
    assert "Also read the invoices." not in json.dumps(conversation(resumed))


@pytest.mark.usefixtures("helpers_hand_over")
@pytest.mark.parametrize("by_id", [True, False])
def test_the_chat_cant_stop_a_helper_waiting_on_hand_back(
    fake_openai: FakeOpenAI, rpc: Rpc, by_id: bool
) -> None:
    """Only the user's press ends a hand-over (Grok Bot's `forever-box.ts:2`): the chat's
    StopSubagent leaves the helper waiting and its card up, and says the user ends it."""
    child = a_helper_asked_to_take_over(fake_openai, rpc, {"reason": "a sign-in"})
    rpc.call("screen.take_over", {"session_id": child["session_id"]})
    stop = {"subagent_id": child["id"]} if by_id else {"all": True}

    _asked_the_chat_meanwhile(fake_openai, rpc, child, ToolCall("StopSubagent", stop, call_id="s"))

    said = _output(fake_openai, "s")
    words = said["error"] if by_id else said["message"]
    assert "waiting on the user to hand back the screen" in words, said
    assert by_id or said["not_stopped"] == [child["id"]], said
    _still_waiting_on_the_hand_back(rpc, child)


@pytest.mark.usefixtures("helpers_hand_over")
@pytest.mark.parametrize("stop", ["session.interrupt", "task.stop"])
def test_the_users_stop_leaves_a_helper_waiting_on_hand_back(
    fake_openai: FakeOpenAI, rpc: Rpc, stop: str
) -> None:
    """The user's Stop stops what runs, never a hand-over: Grok Bot's Stop reaches only a turn in
    flight (`sand-host/host-main.cjs:245335`) and its interrupt never ends the hand-over
    (`runner/turn-run-shell.js:65-84`). The helper keeps waiting, its card stays, and Hand back
    carries it on to report to the chat, which still waits on it."""
    child = a_helper_asked_to_take_over(fake_openai, rpc, {"reason": "a sign-in"})
    rpc.call("screen.take_over", {"session_id": child["session_id"]})
    [parent] = [t for t in rpc.call("task.list")["tasks"] if t["id"] == child["parent_id"]]

    if stop == "session.interrupt":
        rpc.call(stop, {"session_id": parent["session_id"]})
    else:
        rpc.call(stop, {"task_id": parent["id"]})

    _still_waiting_on_the_hand_back(rpc, child)
    [kept] = [t for t in rpc.call("task.list")["tasks"] if t["id"] == parent["id"]]
    assert (kept["status"], kept["wait_reason"], kept["stop_requested"]) == (
        "waiting",
        "children",
        False,
    )
    fake_openai.reply("Status: done\nSigned in.", when=in_computer_use)
    fake_openai.fallback_reply("You're signed in.", when=chat)
    handed = rpc.call(
        "screen.hand_back", {"session_id": child["session_id"], "continue_session": True}
    )
    settled(rpc)
    assert handed["continuation"] == "queued"
    ended = {t["id"]: t["status"] for t in rpc.call("task.list")["tasks"]}
    assert (ended[child["id"]], ended[parent["id"]]) == ("completed", "completed")


def _steps_of(rpc: Rpc, task_id: str) -> list[str]:
    [task] = [t for t in rpc.call("task.list", {"task_id": task_id})["tasks"] if t["id"] == task_id]
    return [step["name"] for step in task["steps"]]


@pytest.mark.usefixtures("helpers_hand_over")
def test_a_message_not_yet_read_when_a_helper_asks_to_take_over_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """The chat's message reaches a helper's run while its model call that asks for Take over
    closes: the run ends waiting on the hand-over, the message is dropped unread and the chat is
    told it wasn't sent. Grok Bot ends the turn once at a hand-over (`endTurnOnce`,
    `sand-host/host-main.cjs:796667-796671`) and settles every steer not yet delivered as not
    delivered (`runner/steer/turn-steer.js:68-72`)."""
    asking = Hold()
    start = {"subagent_type": "computerUse", "description": "The site", "prompt": "Read my account"}
    fake_openai.reply(ToolCall("Task", start), when=chat)
    fake_openai.reply("Over to you on the Screen when it asks.", when=chat)
    fake_openai.reply(
        ToolCall("RequestTakeOver", {"reason": "a sign-in"}), closing=asking, when=in_computer_use
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Read my account")
    asking.wait_reached()
    [child] = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
    message = {"subagent_id": child["id"], "message": "Also read the invoices."}
    fake_openai.reply(ToolCall("MessageSubagent", message, call_id="m"), when=chat)
    fake_openai.fallback_reply("It waits on you to hand back the screen.", when=chat)

    rpc.call("prompt.submit", {"session_id": session, "text": "Have it read the invoices too"})
    deadline = time.monotonic() + HANG_GUARD
    while "MessageSubagent" not in _steps_of(rpc, child["parent_id"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    asking.release()
    rpc.events_until_complete(session_id=session)
    quiet(fake_openai, rpc)

    refused = _output(fake_openai, "m")["error"]
    assert "waiting on the user to hand back the screen" in refused, refused
    assert "nothing was sent to it" in refused, refused
    _still_waiting_on_the_hand_back(rpc, child)
    helpers = [body for body in fake_openai.requests if in_computer_use(body)]
    assert all("Also read the invoices." not in json.dumps(conversation(b)) for b in helpers)


def _executor(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body) and not in_computer_use(body)


def _the_chat(body: Json) -> bool:
    return chat(body) and not _executor(body)


def _held_under(executor: Json) -> str:
    """A helper under `executor`, waiting on the user's Hand back. Atlas's background work can
    nest one so (a routine's run starting a computerUse helper), which the chat's executor can't,
    so it is written here as the store writes it."""
    now = time.time()
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="job", model="gpt-6-luna", now=now)
        said = sessions.add_message(database, session, sessions.Message("user", "Sign in"), now=now)
        helper = tasks.begin(
            database,
            session_id=session,
            message_id=said,
            instruction="Sign in there",
            trigger="job",
            toolset="child",
            owner="test",
            now=now,
            parent_id=executor["id"],
            subagent_type="computerUse",
        )
        assert tasks.finish(database, helper, "waiting", now=now, wait_reason="sign-in")
        return helper.id


def test_stopping_a_helpers_parent_leaves_it_waiting_on_hand_back(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Grok Bot's helpers never hold a hand-over (`tool-policy/manifests/main.js:53`), so no stop
    from above ends one. The chat's StopSubagent on an executor leaves the helper under it waiting
    and says so in the words it uses for a helper it was asked to stop."""
    cut = Hold()
    start = {"subagent_type": "executor", "description": "Portal", "prompt": "Check the portal."}
    fake_openai.reply(ToolCall("Task", start), when=_the_chat)
    fake_openai.reply("Checking the portal.", when=_the_chat)
    fake_openai.reply(cut, "never sent", when=_executor)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Check the portal")
    cut.wait_reached()
    [executor] = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
    helper = _held_under(executor)
    stop = {"subagent_id": executor["id"]}
    fake_openai.reply(ToolCall("StopSubagent", stop, call_id="s"), when=_the_chat)
    fake_openai.fallback_reply("It waits on you to hand back the screen.", when=_the_chat)

    rpc.submit(session, "Stop it")
    cut.release()

    said = _output(fake_openai, "s")
    assert helper in said["not_stopped"], said
    assert f"Subagent {helper} is waiting on the user to hand back the screen" in said["message"]
    [now] = rpc.call("task.list", {"task_id": helper})["tasks"]
    assert (now["status"], now["wait_reason"], now["stop_requested"]) == (
        "waiting",
        "sign-in",
        False,
    )
