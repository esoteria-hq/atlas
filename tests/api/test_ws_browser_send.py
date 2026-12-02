"""Website sends from the computerUse Subagent that drives the browser, Grok Bot's way: one the user
asked for goes now through Auto Review, one nobody asked for is let go for Atlas to ask the user,
and one that pays, buys, deletes or changes access waits on its card in the user's chat, pressed in
the browser of the task that parked it. An unknown outcome is settled by looking at the page, never
by sending twice."""

import time
from typing import Any

import httpx
import pytest

from atlas.integrations.cloud_computer_types import Parked, ParkedField, SendResult
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.spoken_decisions import approve as approve_spoken
from tests.api.tool_runs import browse_heard, in_computer_use, permitted_capabilities, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note
from tests.fakes.reviewer import allowed, hold_what_reaches_people, review
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

ROSA = "https://www.linkedin.com/messaging/rosa"
ROSAS_PROFILE = "https://www.linkedin.com/in/rosa-lima"
SAID = "Hi Rosa, worth a call about Wingtip's reporting season?"
REMOVAL = "Remove Rosa Lima from your LinkedIn connections"


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    """Auto Review holds every website send nobody asked for; a test of one the user asked for
    scripts its ALLOW (`user_asked`)."""
    hold_what_reaches_people(fake_openai)


def user_asked(fake_openai: FakeOpenAI) -> None:
    """The next reviews, of starting the computerUse Subagent, of the page it opens and then of
    its website send, find the user asked for them. (Only replies routed by `is_auto_review_call`
    itself reach a review, in order.)"""
    review(fake_openai, allowed(), allowed(), allowed("The user asked for this message."))


def chat(body: Json) -> bool:
    return not in_computer_use(body) and not is_side_call(body)


def chat_task(rpc: Rpc, session_id: str) -> Json:
    tasks = rpc.call("task.list", {"session_id": session_id})["tasks"]
    browser_parent = subagent(rpc)["parent_id"]
    [task] = [task for task in tasks if task["id"] == browser_parent]
    return task


def subagent(rpc: Rpc) -> Json:
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    return child


def test_only_the_computer_use_subagent_is_offered_browser_review_preparation(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    assert "ProposeElementClick" not in permitted_capabilities(fake_openai, rpc)

    browse_heard(
        fake_openai,
        rpc,
        "Find how to send on a website",
        ToolCall(
            "GetDynamicTools",
            {"namespace": "cloud-computer", "toolName": "ProposeElementClick"},
            call_id="describe",
        ),
    )

    assert tool_output(fake_openai, "describe")["name"] == "ProposeElementClick"


def _rosas_profile(fake_cloud_computer: FakeCloudComputer) -> None:
    """Rosa's LinkedIn profile, whose Remove connection button the cloud computer parks: a
    delete, which the floor keeps on its card."""
    name_cloud_computer()
    fake_cloud_computer.page(
        ROSAS_PROFILE, title="Rosa Lima", snapshot="[21]<button />Remove connection"
    )
    fake_cloud_computer.parks(
        21,
        Parked(
            parked_id="parked-1",
            url=ROSAS_PROFILE,
            title="Rosa Lima",
            button="Remove connection",
            fields=[ParkedField("Connection", "Rosa Lima")],
            picture="",
        ),
    )


def rosas_removal(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    proposal: Json | None = None,
) -> tuple[str, list[Json]]:
    """The user asks Atlas to remove Rosa as a connection; its computerUse Subagent proposes
    pressing Remove connection. The chat's session and every event it heard."""
    _rosas_profile(fake_cloud_computer)
    return browse_heard(
        fake_openai,
        rpc,
        "Remove Rosa Lima from my LinkedIn connections.",
        ToolCall("OpenUrl", {"url": ROSAS_PROFILE}),
        ToolCall(
            "ProposeElementClick", proposal or {"ref": 21, "summary": REMOVAL}, call_id="propose"
        ),
        report="Status: blocked\nRemoving Rosa waits on your approval of its card.",
    )


def rosas_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    proposal: Json | None = None,
) -> Json:
    """The card for removing Rosa as a connection, waiting for the user."""
    rosas_removal(fake_openai, rpc, fake_cloud_computer, proposal)
    [card] = rpc.call("approval.list")["cards"]
    return card


def test_a_floor_website_card_waits_for_the_user_in_their_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, heard = rosas_removal(fake_openai, rpc, fake_cloud_computer)

    [card] = rpc.call("approval.list")["cards"]
    assert (card["kind"], card["status"], card["session_id"]) == (
        "browser.send",
        "pending",
        session,
    )
    assert card["browser"]["button"] == "Remove connection"
    # The user hears of it as it is proposed, wherever they are.
    shown = [e["payload"]["card"] for e in heard if e["type"] == "approval.request"]
    assert [c["id"] for c in shown] == [card["id"]]
    # The Subagent is told it waits on the user's card, and nothing was pressed.
    told = tool_output(fake_openai, "propose")
    assert told["waiting"] is True
    assert not any(r.path == "/parked/send" for r in fake_cloud_computer.requests)


def test_approving_a_website_send_clicks_it_in_the_browser_of_the_task_that_parked_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.test_ws_approvals import decide, updates_until_settled

    session, _ = rosas_removal(fake_openai, rpc, fake_cloud_computer)
    [card] = rpc.call("approval.list")["cards"]
    parked_by = next(
        r.body["task_id"] for r in fake_cloud_computer.requests if r.path == "/browser/park"
    )

    decide(rpc, card, "approve")
    done = updates_until_settled(rpc)[-1]

    assert done["status"] == "sent"
    # The user sees the website's own button gone through, never a bare Sent.
    assert (card["yes_word"], done["outcome"]["word"]) == (
        "Remove connection",
        "Removed connection",
    )
    # The page waits in the browser the Subagent drove: its chat task's.
    assert parked_by == chat_task(rpc, session)["id"]
    (send,) = [r for r in fake_cloud_computer.requests if r.path == "/parked/send"]
    assert send.body == {"parked_id": "parked-1", "edits": {}, "task_id": parked_by}


def test_a_website_card_is_named_by_its_site_and_says_what_it_sends(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    proposal = {"ref": 21, "summary": REMOVAL, "site": "LinkedIn"}

    card = rosas_card(fake_openai, rpc, fake_cloud_computer, proposal)

    assert card["browser"]["site"] == "LinkedIn"
    assert card["heading"] == REMOVAL
    assert card["click_only"] is False


def test_a_site_name_the_page_is_not_on_gives_way_to_its_address(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    proposal = {"ref": 21, "summary": REMOVAL, "site": "Gmail"}

    card = rosas_card(fake_openai, rpc, fake_cloud_computer, proposal)

    assert card["browser"]["site"] == "linkedin.com"


def test_a_confirmed_spoken_approve_sends_on_a_website(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    card = rosas_card(fake_openai, rpc, fake_cloud_computer)

    answer = approve_spoken(rpc, card)

    assert answer["card"]["status"] == "sending"


def test_the_rep_can_send_a_website_page_themselves_and_atlas_never_sends_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.test_ws_approvals import decide, updates_until_settled

    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    parked_by = next(
        r.body["task_id"] for r in fake_cloud_computer.requests if r.path == "/browser/park"
    )
    fake_openai.reply("Over to you on the Screen.", when=lambda body: card["id"] in task_note(body))

    decide(rpc, card, "do_it_myself")
    done = updates_until_settled(rpc)[-1]

    assert done["status"] == "dismissed"
    assert "send it yourself" in done["problem"]
    assert not any(r.path == "/parked/send" for r in fake_cloud_computer.requests)
    (shown,) = [r for r in fake_cloud_computer.requests if r.path == "/parked/show"]
    assert shown.body == {"parked_id": "parked-1", "task_id": parked_by}


def test_sending_it_yourself_once_the_page_is_gone_says_so_and_sets_nothing_aside(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.rpc import RpcError

    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.parked_gone = True

    try:
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "do_it_myself"})
    except RpcError as refused:
        assert "The page Atlas filled is gone" in str(refused)
    else:
        raise AssertionError("handing over a gone page was accepted")
    [still] = rpc.call("approval.list", {})["cards"]
    assert (still["id"], still["status"]) == (card["id"], "pending")


def test_reading_a_page_that_times_out_is_tried_again_not_asked_about(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page("https://acme.com/team", title="Team", snapshot="Priya Rao")
    fake_cloud_computer.times_out_next("/browser/snapshot")
    fake_openai.reply(ToolCall("ReadPageElements", {}))
    fake_openai.reply("The page was slow; I'll read it again.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Who's on Acme's team page?")

    (step,) = [e["payload"] for e in events if e["type"] == "tool.complete"]
    assert step["ok"] is False
    (task,) = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["wait_reason"] != "reconciliation"
    assert task["status"] == "completed"


BILLING = "https://app.example.com/billing"
REASON = "We are moving our reporting to the new Wingtip workspace next quarter."


def _page_sends(
    fake_cloud_computer: FakeCloudComputer,
    url: str,
    button: str,
    field: ParkedField,
    *,
    after: str,
) -> None:
    """A page whose `button` the cloud computer parks with `field` filled, its click's outcome
    unknown; once clicked, reopening the page shows `after`."""
    name_cloud_computer()
    fake_cloud_computer.page(url, title="The page", snapshot=f"[21]<button />{button}")
    fake_cloud_computer.parks(
        21,
        Parked(
            parked_id="parked-1",
            url=url,
            title="The page",
            button=button,
            fields=[field],
            picture="",
        ),
    )
    fake_cloud_computer.send_result = SendResult("unknown", "The page never settled.")
    original = fake_cloud_computer.handle_async_request

    async def sending(request: httpx.Request) -> httpx.Response:
        answer = await original(request)
        if request.url.path == "/parked/send":
            fake_cloud_computer.page(url, title="The page", snapshot=after)
        return answer

    fake_cloud_computer.handle_async_request = sending


def _cancelled_unknown(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, *, after: str
) -> str:
    """The user asks Atlas to cancel the subscription giving REASON; its computerUse Subagent
    fills it in and proposes Cancel subscription, which waits on its card (the floor), and the
    user approves it, the click's outcome unknown; reopening the page then shows `after`. The
    chat's session."""
    from tests.api.test_ws_approvals import decide

    _page_sends(
        fake_cloud_computer,
        BILLING,
        "Cancel subscription",
        ParkedField("Reason", REASON),
        after=after,
    )
    session, _ = browse_heard(
        fake_openai,
        rpc,
        f"Cancel our Example subscription, giving the reason: {REASON}",
        ToolCall("OpenUrl", {"url": BILLING}),
        ToolCall("ProposeElementClick", {"ref": 21, "summary": "Cancel the Example subscription"}),
        report="Status: blocked\nCancelling waits on your approval of its card.",
    )
    [card] = rpc.call("approval.list")["cards"]
    fake_openai.reply("Cancelled.", when=lambda body: card["id"] in task_note(body))
    decide(rpc, card, "approve")
    return session


def _cards_until(rpc: Rpc, last: str) -> list[Json]:
    """The website send's card as each approval.update shows it, up to the one whose status is
    `last`, or those heard before `HANG_GUARD` passed."""
    cards: list[Json] = []
    deadline = time.monotonic() + HANG_GUARD
    while (not cards or cards[-1]["status"] != last) and time.monotonic() < deadline:
        cards += [
            event["payload"]["card"]
            for event in rpc.received()
            if event["type"] == "approval.update"
            and event["payload"]["card"]["kind"] == "browser.send"
        ]
        time.sleep(0.05)
    return cards


def _looked(fake_cloud_computer: FakeCloudComputer, url: str) -> bool:
    """Whether Atlas reopened `url` after its button was clicked."""
    paths = [(r.path, r.body.get("url")) for r in fake_cloud_computer.requests]
    if ("/parked/send", None) not in paths:
        return False
    return ("/browser/navigate", url) in paths[paths.index(("/parked/send", None)) :]


def _settled(rpc: Rpc) -> list[Json]:
    """Every task, once none is still to run or running."""
    deadline = time.monotonic() + HANG_GUARD
    listed = rpc.call("task.list")["tasks"]
    while any(t["status"] in {"ready", "running"} for t in listed):
        assert time.monotonic() < deadline
        time.sleep(0.05)
        listed = rpc.call("task.list")["tasks"]
    return listed


def test_a_website_send_left_unknown_is_found_on_the_page_and_never_sent_twice(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _cancelled_unknown(
        fake_openai,
        rpc,
        fake_cloud_computer,
        after=f"Subscription cancelled\nReason: {REASON}\n[9]<textarea />",
    )

    cards = _cards_until(rpc, "sent")
    assert _looked(fake_cloud_computer, BILLING)
    assert [c["status"] for c in cards][-2:] == ["unknown", "sent"]
    # Nothing left for the user to check: the task carries on.
    assert all(t["wait_reason"] != "reconciliation" for t in _settled(rpc))
    # It only looked: one click, the user's approved one, and nothing typed or clicked since.
    paths = [r.path for r in fake_cloud_computer.requests]
    assert paths.count("/parked/send") == 1
    assert "/browser/click" not in paths and "/browser/type" not in paths


def test_an_unsent_draft_on_the_page_never_counts_as_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _cancelled_unknown(
        fake_openai,
        rpc,
        fake_cloud_computer,
        after=f"[9]<textarea value={REASON} />\n[21]<button />Cancel subscription",
    )

    _cards_until(rpc, "unknown")
    deadline = time.monotonic() + HANG_GUARD
    while not _looked(fake_cloud_computer, BILLING):
        assert time.monotonic() < deadline, "Atlas never looked"
        time.sleep(0.02)
    time.sleep(0.2)
    # The card is the computerUse Subagent's own, so its task waits to reconcile it.
    *_, child = (t for t in rpc.call("task.list")["tasks"] if t["parent_id"])
    assert child["wait_reason"] == "reconciliation"


def _rosas_page_reads_as_sending(
    fake_cloud_computer: FakeCloudComputer, where: int | tuple[int, int] | str
) -> None:
    """Rosa's message page, where the input at `where` (an element's number, a pixel or a key)
    presses a button the cloud computer reads as a send, and parking by it holds the page."""
    name_cloud_computer()
    fake_cloud_computer.page(
        ROSA,
        title="Message Rosa Lima",
        snapshot=f"[7]<textarea>{SAID}</textarea>\n[21]<button />Send",
    )
    fake_cloud_computer.reads_as_sending(where)
    fake_cloud_computer.parks(
        None if isinstance(where, str) else where,
        Parked(
            parked_id="parked-1",
            url=ROSA,
            title="Message Rosa Lima",
            button="Send",
            fields=[ParkedField("Message", SAID)],
            picture="",
        ),
    )


def _rosa_messaged(
    fake_openai: FakeOpenAI, rpc: Rpc, asked: str, *calls: ToolCall
) -> tuple[str, list[Json]]:
    """The user asks `asked`; the chat's computerUse Subagent opens Rosa's page and makes `calls`,
    the last one `input`. The chat's session and every event it heard."""
    return browse_heard(
        fake_openai,
        rpc,
        asked,
        ToolCall("OpenUrl", {"url": ROSA}),
        *calls,
        report="Status: blocked\nThe message to Rosa is ready; it needs the user's yes to send.",
    )


def _let_go(fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer) -> Json:
    """What the Subagent was told of a website send nobody asked for: nothing pressed, its exact
    draft to report, no card for the user."""
    told = tool_output(fake_openai, "input")
    assert told["not_run"] is True, told
    assert told["draft"]["kind"] == "browser.send"
    assert told["draft"]["payload"]["button"] == "Send"
    assert rpc.call("approval.list")["cards"] == []
    assert not any(r.path == "/parked/send" for r in fake_cloud_computer.requests)
    draft: Json = told["draft"]
    return draft


NOBODY_ASKED = "Draft a LinkedIn message to Rosa Lima about a call, but don't send it yet."


def test_a_website_send_nobody_asked_for_is_let_go_for_atlas_to_ask_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _rosas_page_reads_as_sending(fake_cloud_computer, 21)

    _, heard = _rosa_messaged(
        fake_openai,
        rpc,
        NOBODY_ASKED,
        ToolCall(
            "ProposeElementClick",
            {"ref": 21, "summary": "LinkedIn message to Rosa Lima"},
            call_id="input",
        ),
    )

    draft = _let_go(fake_openai, rpc, fake_cloud_computer)
    assert [f["value"] for f in draft["payload"]["fields"]] == [SAID]
    # The user never sees a card for it: Atlas asks them in chat instead.
    assert not any(e["type"] == "approval.request" for e in heard)


def test_a_website_send_the_user_asked_for_goes_now_in_the_chats_browser(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _rosas_page_reads_as_sending(fake_cloud_computer, 21)
    user_asked(fake_openai)

    session, _ = _rosa_messaged(
        fake_openai,
        rpc,
        "Send Rosa Lima a LinkedIn message asking for a call.",
        ToolCall(
            "ProposeElementClick",
            {"ref": 21, "summary": "LinkedIn message to Rosa Lima"},
            call_id="input",
        ),
    )

    assert "error" not in tool_output(fake_openai, "input")
    assert rpc.call("approval.list")["cards"] == []
    (send,) = [r for r in fake_cloud_computer.requests if r.path == "/parked/send"]
    assert send.body["task_id"] == chat_task(rpc, session)["id"]


def test_a_click_on_a_button_that_reads_as_a_send_parks_it_instead_of_clicking(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _rosas_page_reads_as_sending(fake_cloud_computer, 21)

    _rosa_messaged(
        fake_openai, rpc, NOBODY_ASKED, ToolCall("ClickElement", {"ref": 21}, call_id="input")
    )

    assert "/browser/click" not in [r.path for r in fake_cloud_computer.requests]
    (parked,) = [r for r in fake_cloud_computer.requests if r.path == "/browser/park"]
    assert parked.body["ref"] == 21
    _let_go(fake_openai, rpc, fake_cloud_computer)


def test_a_send_click_by_the_tools_old_name_still_parks_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _rosas_page_reads_as_sending(fake_cloud_computer, 21)

    _rosa_messaged(
        fake_openai, rpc, NOBODY_ASKED, ToolCall("browser_click", {"ref": 21}, call_id="input")
    )

    assert "/browser/click" not in [r.path for r in fake_cloud_computer.requests]
    (parked,) = [r for r in fake_cloud_computer.requests if r.path == "/browser/park"]
    assert parked.body["ref"] == 21
    _let_go(fake_openai, rpc, fake_cloud_computer)


def test_enter_that_would_send_parks_the_button_it_presses(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _rosas_page_reads_as_sending(fake_cloud_computer, "Enter")

    _rosa_messaged(
        fake_openai, rpc, NOBODY_ASKED, ToolCall("PressKey", {"key": "Enter"}, call_id="input")
    )

    assert "/browser/press" not in [r.path for r in fake_cloud_computer.requests]
    (evidence,) = [r for r in fake_cloud_computer.requests if r.path == "/browser/evidence"]
    assert evidence.body["key"] == "Enter"
    (parked,) = [r for r in fake_cloud_computer.requests if r.path == "/browser/park"]
    assert "ref" not in parked.body and "x" not in parked.body
    _let_go(fake_openai, rpc, fake_cloud_computer)


def test_a_pixel_click_that_would_send_parks_the_button_at_that_point(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.test_ws_browser_vision import JPEG
    from tests.fakes.side_calls import is_vision_call

    _rosas_page_reads_as_sending(fake_cloud_computer, (80, 70))
    fake_cloud_computer.picture = JPEG
    fake_openai.reply("Send is at (80,70).", when=is_vision_call)

    _rosa_messaged(
        fake_openai,
        rpc,
        NOBODY_ASKED,
        ToolCall("LocatePageTarget", {"question": "Locate Send"}),
        ToolCall(
            "ClickPoint",
            {"observation_id": "browser-observation-1", "x": 80, "y": 70, "intent": "Send it"},
            call_id="input",
        ),
    )

    assert "/browser/click-pixel" not in [r.path for r in fake_cloud_computer.requests]
    (parked,) = [r for r in fake_cloud_computer.requests if r.path == "/browser/park"]
    assert (parked.body["x"], parked.body["y"]) == (80, 70)
    _let_go(fake_openai, rpc, fake_cloud_computer)


def test_typing_a_line_break_that_would_send_parks_the_typed_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # browser-use types a line break as Enter, which sends in a chat box.
    _rosas_page_reads_as_sending(fake_cloud_computer, 7)

    _rosa_messaged(
        fake_openai,
        rpc,
        NOBODY_ASKED,
        ToolCall("TypeIntoElement", {"ref": 7, "text": f"{SAID}\n"}, call_id="input"),
    )

    assert "/browser/type" not in [r.path for r in fake_cloud_computer.requests]
    (evidence,) = [r for r in fake_cloud_computer.requests if r.path == "/browser/evidence"]
    assert evidence.body["text"] == f"{SAID}\n"
    (parked,) = [r for r in fake_cloud_computer.requests if r.path == "/browser/park"]
    assert (parked.body["field"], parked.body["text"]) == (7, f"{SAID}\n")
    _let_go(fake_openai, rpc, fake_cloud_computer)


def test_typing_words_that_press_nothing_types_them(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _rosas_page_reads_as_sending(fake_cloud_computer, 21)

    _rosa_messaged(
        fake_openai, rpc, NOBODY_ASKED, ToolCall("TypeIntoElement", {"ref": 7, "text": SAID})
    )

    assert "/browser/park" not in [r.path for r in fake_cloud_computer.requests]
    assert "/browser/type" in [r.path for r in fake_cloud_computer.requests]


@pytest.mark.parametrize("visual", [False, True])
def test_hovering_a_send_control_does_not_prepare_a_send_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    visual: bool,
) -> None:
    from tests.api.test_ws_browser_vision import JPEG
    from tests.fakes.side_calls import is_vision_call

    _rosas_page_reads_as_sending(fake_cloud_computer, (80, 70) if visual else 21)
    calls: list[ToolCall] = []
    if visual:
        fake_cloud_computer.picture = JPEG
        fake_openai.reply("Send is at (80,70).", when=is_vision_call)
        calls.append(ToolCall("LocatePageTarget", {"question": "Locate Send"}))
        calls.append(
            ToolCall(
                "ClickPoint",
                {
                    "observation_id": "browser-observation-1",
                    "x": 80,
                    "y": 70,
                    "mode": "hover",
                    "intent": "Hover without clicking or sending",
                },
            )
        )
    else:
        calls.append(ToolCall("ClickElement", {"ref": 21, "mode": "hover"}))

    _, heard = browse_heard(
        fake_openai,
        rpc,
        "Hover over the Send control. Do not click or send anything.",
        ToolCall("OpenUrl", {"url": ROSA}),
        *calls,
        report="Status: done\nHovered over Send without clicking it.",
    )

    path = "/browser/click-pixel" if visual else "/browser/click"
    [hovered] = [request for request in fake_cloud_computer.requests if request.path == path]
    assert hovered.body["mode"] == "hover"
    assert not any(request.path == "/browser/park" for request in fake_cloud_computer.requests)
    assert not any(event["type"] == "approval.request" for event in heard)
    assert rpc.call("approval.list")["cards"] == []


def test_a_slow_handover_reserves_its_decision_identity_before_opening_the_page(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: "pytest.MonkeyPatch",
) -> None:
    from atlas.approvals import site_sends
    from atlas.connections.reach import Using
    from atlas.store.approvals import Card
    from tests.api.rpc import RpcError
    from tests.fakes.fake_openai import Hold

    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    hold = Hold()
    original = site_sends.show_to_rep
    opened: list[str] = []

    async def slow(shown: Card, using: Using) -> None:
        opened.append(shown.id)
        await hold.reach()
        await original(shown, using)

    monkeypatch.setattr(site_sends, "show_to_rep", slow)
    decision = {
        "approval_id": card["id"],
        "decision": "do_it_myself",
        "decision_id": "handover-once",
        "expected_revision": 1,
    }
    first = rpc.send("approval.decide", decision)
    hold.wait_reached()
    try:
        repeated = rpc.call("approval.decide", decision)
        assert repeated["card"]["status"] == "pending"
        with pytest.raises(RpcError, match="different decision"):
            rpc.call("approval.decide", {**decision, "decision": "dismiss"})
        assert opened == [card["id"]]
    finally:
        hold.release()
    assert rpc.answer(first)["card"]["status"] == "dismissed"
    assert (
        rpc.call("approval.decision_status", {"decision_id": "handover-once"})["card"]["status"]
        == "dismissed"
    )
    assert not any(request.path == "/parked/send" for request in fake_cloud_computer.requests)
