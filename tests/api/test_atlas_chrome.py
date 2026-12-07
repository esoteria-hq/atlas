"""A self-hosted Atlas with Atlas's Chrome on the user's own computer and no cloud computer."""

import threading
from contextlib import closing
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api import screen_control
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import Parked, ParkedField
from atlas.store import screen_hand_overs
from atlas.store.db import connect
from tests.api.cloud_computers import name_atlas_chrome
from tests.api.rpc import Rpc
from tests.api.test_ws_browser_hand_back import waiting_turn
from tests.api.tool_runs import (
    browse,
    browse_heard,
    in_computer_use,
    permitted_capabilities,
    tool_output,
)
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent, task_note
from tests.fakes.holds import Hold
from tests.fakes.reviewer import hold_what_reaches_people
from tests.fakes.side_calls import is_side_call
from tests.waits import until

PRICING = "https://acme.com/pricing"
ROSAS_PROFILE = "https://www.linkedin.com/in/rosa-lima"
_ITS_ROUTES = (
    "/browser/",
    "/parked/",
    "/tasks/",
    "/screen/show",
    "/screen/ticket",
    "/screen/take-over",
    "/screen/hand-back",
    "/screen/control",
)
CHROME_CLOSED = bytes.fromhex("0200000022") + b'{"chrome":"closed","window":false}'
COPY = bytes.fromhex("450000000d") + b'{"cut":false}'


class _AtlasChrome(FakeCloudComputer):
    def __init__(self) -> None:
        super().__init__()
        # Each path's answer the service gave, held until the test releases it: a Hand back's, a
        # Take over's, or a look at who holds a task that says Atlas does.
        self.held_answers: dict[str, Hold] = {}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        path = request.url.path
        hold = self.held_answers.get(path)
        if hold is not None and (path != "/screen/control" or response.json()["holder"] == "atlas"):
            await hold.reach()
        return response

    def client(self, key: str = KEY) -> CloudComputer:
        return CloudComputer(
            ADDRESS,
            key,
            transport=self,
            wait=self.wait,
            open_screen=self.screen.open,
            clock=lambda: self.now,
        )


@pytest.fixture
def fake_cloud_computer() -> FakeCloudComputer:
    return _AtlasChrome()


@pytest.fixture(autouse=True)
def atlas_chrome() -> None:
    name_atlas_chrome()


def _not_its_routes(fake: FakeCloudComputer) -> list[str]:
    return [r.path for r in fake.requests if not r.path.startswith(_ITS_ROUTES)]


def test_a_chat_that_doesnt_browse_asks_atlas_chrome_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    permitted_capabilities(fake_openai, rpc)

    assert fake_cloud_computer.requests == []


def test_the_computer_use_subagent_reads_a_page_in_atlas_chrome_and_asks_it_nothing_else(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.page(
        PRICING, title="Acme pricing", snapshot="The Team plan is $40 a seat.\n[18]<a />Sales"
    )

    session, heard = browse_heard(
        fake_openai,
        rpc,
        "What does Acme's Team plan cost?",
        ToolCall("OpenUrl", {"url": PRICING}, call_id="open"),
        ToolCall("ReadPageText", {}, call_id="read"),
    )

    assert tool_output(fake_openai, "open")["title"] == "Acme pricing"
    updates = [e["payload"] for e in heard if e["type"] == "computer.update"]
    assert updates
    assert {u["browser"] for u in updates} == {"atlas_chrome"}
    assert rpc.call("screen.state", {"session_id": session})["browser"] == "atlas_chrome"
    assert "error" not in tool_output(fake_openai, "read")
    assert "/browser/navigate" in fake_cloud_computer.paths()
    assert _not_its_routes(fake_cloud_computer) == []


def test_a_click_that_reads_as_a_delete_waits_on_its_card_and_goes_once_approved(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.test_ws_approvals import decide, updates_until_settled

    hold_what_reaches_people(fake_openai)
    fake_cloud_computer.page(
        ROSAS_PROFILE, title="Rosa Lima", snapshot="[21]<button />Remove connection"
    )
    fake_cloud_computer.reads_as_sending(21)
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

    browse(
        fake_openai,
        rpc,
        "Remove Rosa Lima from my LinkedIn connections.",
        ToolCall("OpenUrl", {"url": ROSAS_PROFILE}),
        ToolCall("ClickElement", {"ref": 21}, call_id="click"),
        report="Status: blocked\nRemoving Rosa waits on your approval of its card.",
    )

    [card] = rpc.call("approval.list")["cards"]
    assert (card["kind"], card["status"]) == ("browser.send", "pending")
    assert "/browser/click" not in fake_cloud_computer.paths()
    assert "/parked/send" not in fake_cloud_computer.paths()
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert fake_cloud_computer.paths().count("/parked/send") == 1
    assert _not_its_routes(fake_cloud_computer) == []


def _chat(body: dict[str, Any]) -> bool:
    return not in_computer_use(body) and not is_side_call(body)


def _resumed(body: dict[str, Any], told: str) -> bool:
    return _chat(body) and told in task_note(body)


def _shown_for_its_ask(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, told: str
) -> tuple[str, str, str | None]:
    """A chat whose Atlas asked the user to sign in, its browser shown to them: the chat, its
    waiting turn and the browser's task on the service. Told `told` as it carries on, it replies."""
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="Sign in to see prices.")
    session, _ = browse_heard(
        fake_openai, rpc, "Open Acme's pricing", ToolCall("OpenUrl", {"url": PRICING})
    )
    take_over = {"reason": "other", "instruction": "Sign in to Acme"}
    fake_openai.reply(ToolCall("RequestTakeOver", take_over, call_id="ask"), when=_chat)
    fake_openai.reply("I'll look at the page again.", when=lambda body: _resumed(body, told))
    rpc.submit(session, "Sign in for me")
    turn = waiting_turn(rpc, session)
    rpc.call("screen.take_over", {"session_id": session, "task_id": turn["id"]})
    [shown] = [r for r in fake_cloud_computer.requests if r.path == "/screen/take-over"]
    rpc.received()
    return session, turn["id"], shown.body.get("task_id")


CLOSED = "closed the screen"


def test_a_window_the_user_closed_ends_the_hand_over_atlas_asked_for_with_no_app_on_its_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, _, browser = _shown_for_its_ask(fake_openai, rpc, fake_cloud_computer, CLOSED)

    fake_cloud_computer.controls.switch(browser, "atlas")

    until(lambda: [body for body in fake_openai.requests if _resumed(body, CLOSED)])
    endings = rpc.call("screen.endings", {"session_id": session})["endings"]
    assert {"ask": "ask", "ending": "closed"} in endings
    told = [e["payload"] for e in rpc.received() if e["type"] == "computer.update"]
    assert told and told[-1]["held_by"] == "atlas"
    assert "/screen/hand-back" not in fake_cloud_computer.paths()


def test_a_hand_back_still_under_way_is_never_taken_for_a_closed_window(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: _AtlasChrome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(screen_control, "CLOSED_WINDOW_LOOK_SECONDS", 0.05)
    done = "handed the screen back to you"
    session, turn, _ = _shown_for_its_ask(fake_openai, rpc, fake_cloud_computer, done)
    hold = fake_cloud_computer.held_answers["/screen/hand-back"] = Hold()
    handing_back = {"session_id": session, "task_id": turn, "continue_session": True}

    asked = rpc.send("screen.hand_back", {**handing_back, "ending": "done", "ask": "ask"})
    hold.wait_reached()
    looked = len(fake_cloud_computer.requests)
    until(lambda: _looks_since(fake_cloud_computer, looked) >= 2 or _closed_it(fake_openai))
    hold.release()

    assert not _closed_it(fake_openai), "the Hand back under way was taken for a closed window"
    assert rpc.answer(asked)["continuation"] == "queued"
    until(lambda: [body for body in fake_openai.requests if _resumed(body, done)])
    endings = rpc.call("screen.endings", {"session_id": session})["endings"]
    assert {"ask": "ask", "ending": "done"} in endings


@pytest.mark.usefixtures("helpers_hand_over")
def test_a_helpers_sign_in_window_the_user_closed_settles_its_card_as_closed(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(screen_control, "CLOSED_WINDOW_LOOK_SECONDS", 0.05)

    def helpers(body: dict[str, Any]) -> bool:
        return "Your assignment:" in prompt_sent(body)

    start = {"subagent_type": "computerUse", "description": "Subagent", "prompt": "Read my account"}
    fake_openai.reply(ToolCall("Task", start), when=_chat)
    take_over = {"reason": "other", "instruction": "Sign in to Acme"}
    fake_openai.reply(ToolCall("RequestTakeOver", take_over), when=helpers)
    fake_openai.reply("Account read.", when=helpers)
    fake_openai.fallback_reply("Handed off.", when=_chat)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Have a helper read my account")
    helper = until(
        lambda: next(
            (
                t
                for t in rpc.call("task.list")["tasks"]
                if t["parent_id"] and t["status"] == "waiting"
            ),
            None,
        )
    )
    rpc.call("screen.take_over", {"session_id": helper["session_id"], "task_id": helper["id"]})
    [shown] = [r for r in fake_cloud_computer.requests if r.path == "/screen/take-over"]

    fake_cloud_computer.controls.switch(shown.body.get("task_id"), "atlas")

    until(
        lambda: (
            {"ask": helper["id"], "ending": "closed"}
            in rpc.call("screen.endings", {"session_id": session})["endings"]
        )
    )


def test_the_chats_screen_read_says_the_user_holds_it_until_the_engine_ends_the_hand_over(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: _AtlasChrome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(screen_control, "CLOSED_WINDOW_LOOK_SECONDS", 0.05)
    session, _, browser = _shown_for_its_ask(fake_openai, rpc, fake_cloud_computer, CLOSED)
    look = fake_cloud_computer.held_answers["/screen/control"] = Hold()
    fake_cloud_computer.controls.switch(browser, "atlas")
    look.wait_reached()
    # Lets a screen read that asks the service go on, so the test fails rather than hangs.
    letting_go = threading.Timer(2.0, look.release)
    letting_go.start()

    read = rpc.call("screen.state", {"session_id": session})
    letting_go.cancel()
    look.release()

    assert read["holder"] == "rep", "the chat read Atlas holding it while its hand-over held"
    until(lambda: rpc.call("screen.state", {"session_id": session})["holder"] == "atlas")
    until(lambda: _closed_it(fake_openai))


@pytest.mark.parametrize("answered", [True, False], ids=["taken again", "taking it again"])
def test_a_look_from_before_the_user_took_the_browser_again_ends_nothing(
    answered: bool,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: _AtlasChrome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(screen_control, "CLOSED_WINDOW_LOOK_SECONDS", 0.05)
    session, turn, browser = _shown_for_its_ask(fake_openai, rpc, fake_cloud_computer, CLOSED)
    look = fake_cloud_computer.held_answers["/screen/control"] = Hold()
    fake_cloud_computer.controls.switch(browser, "atlas")
    look.wait_reached()
    showing = fake_cloud_computer.held_answers["/screen/take-over"] = Hold()
    if answered:
        showing.release()

    asked = rpc.send("screen.take_over", {"session_id": session, "task_id": turn})
    showing.wait_reached()
    looked = len(fake_cloud_computer.requests)
    look.release()
    until(lambda: _looks_since(fake_cloud_computer, looked) >= 2 or _closed_it(fake_openai))
    showing.release()
    rpc.answer(asked)
    looked = len(fake_cloud_computer.requests)
    until(lambda: _looks_since(fake_cloud_computer, looked) >= 2 or _closed_it(fake_openai))

    assert not _closed_it(fake_openai), "a look from before the Take over ended the hand-over"
    assert rpc.call("screen.state", {"session_id": session})["holder"] == "rep"
    assert fake_cloud_computer.controls.holder_of(browser) == "rep"


def test_show_opens_atlas_browser_for_the_user_to_watch_and_hands_nothing_over(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="The Team plan is $40.")
    session, _ = browse_heard(
        fake_openai, rpc, "Open Acme's pricing", ToolCall("OpenUrl", {"url": PRICING})
    )
    [opened] = [r for r in fake_cloud_computer.requests if r.path == "/browser/navigate"]

    shown = rpc.call("screen.show", {"session_id": session})

    assert shown["holder"] == "atlas"
    [asked] = [r for r in fake_cloud_computer.requests if r.path == "/screen/show"]
    assert asked.body.get("task_id") == opened.body["task_id"]
    assert fake_cloud_computer.controls.holder_of(asked.body.get("task_id")) == "atlas"
    assert rpc.call("screen.state", {"session_id": session})["holder"] == "atlas"
    assert "/screen/take-over" not in fake_cloud_computer.paths()


def test_a_web_step_waiting_its_turn_in_atlas_chrome_names_atlas_browser(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="The Team plan is $40.")
    fake_cloud_computer.busy_next(2)

    _, heard = browse_heard(
        fake_openai, rpc, "Open Acme's pricing", ToolCall("OpenUrl", {"url": PRICING})
    )

    told = [e["payload"]["text"] for e in heard if e["type"] == "computer.update"]
    assert told == ["Waiting for Atlas's browser…", "Using Atlas's browser"]


def test_a_web_step_that_never_gets_its_turn_in_atlas_chrome_says_so_in_its_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.busy_next(1_000)
    waiting = fake_cloud_computer.wait_hold = Hold()
    start = {"subagent_type": "computerUse", "description": "Page", "prompt": "Open the pricing"}
    fake_openai.reply(ToolCall("Task", start), when=_chat)
    fake_openai.reply(ToolCall("OpenUrl", {"url": PRICING}, call_id="open"), when=in_computer_use)
    fake_openai.reply("Status: blocked", when=in_computer_use)
    fake_openai.fallback_reply("It's busy.", when=_chat)
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Open Acme's pricing"})
    waiting.wait_reached()

    fake_cloud_computer.now += 121
    waiting.release()

    refused = until(lambda: _output_of(fake_openai, "open"))
    assert refused["error"].startswith("Atlas's browser is still busy"), refused


def _output_of(fake_openai: FakeOpenAI, call_id: str) -> dict[str, Any] | None:
    try:
        return tool_output(fake_openai, call_id)
    except (StopIteration, KeyError, ValueError, AssertionError):
        return None


def test_a_hand_over_whose_service_lost_its_task_data_ends_as_a_closed_window(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: _AtlasChrome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(screen_control, "CLOSED_WINDOW_LOOK_SECONDS", 0.05)
    session, _, browser = _shown_for_its_ask(fake_openai, rpc, fake_cloud_computer, CLOSED)

    fake_cloud_computer.controls.wipe(browser)

    until(lambda: _closed_it(fake_openai))
    assert rpc.call("screen.state", {"session_id": session})["holder"] == "atlas"


def test_a_take_over_whose_answer_was_lost_still_hands_the_browser_over_the_service_gave(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="Sign in to see prices.")
    session, _ = browse_heard(
        fake_openai, rpc, "Open Acme's pricing", ToolCall("OpenUrl", {"url": PRICING})
    )
    [opened] = [r for r in fake_cloud_computer.requests if r.path == "/browser/navigate"]
    fake_cloud_computer.times_out_next("/screen/take-over")
    fake_cloud_computer.switches_as_the_engine_waits(opened.body["task_id"], "rep")

    taken = rpc.call("screen.take_over", {"session_id": session})

    assert taken["holder"] == "rep"
    assert rpc.call("screen.state", {"session_id": session})["holder"] == "rep"


def test_a_hand_over_left_held_from_before_ends_once_atlas_chrome_says_atlas_holds_it(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(screen_control, "CLOSED_WINDOW_LOOK_SECONDS", 0.05)
    fake_openai.fallback_reply("Hello.", when=_chat)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Hello")
    with closing(connect()) as database:
        screen_hand_overs.taken(database, session, "a-task-long-gone")

    until(lambda: rpc.call("screen.state", {"session_id": session})["holder"] == "atlas")


def _closed_it(fake_openai: FakeOpenAI) -> bool:
    return any(_resumed(body, CLOSED) for body in fake_openai.requests)


def _looks_since(fake_cloud_computer: FakeCloudComputer, looked: int) -> int:
    return [r.path for r in fake_cloud_computer.requests[looked:]].count("/screen/control")


def test_the_screen_is_relayed_from_atlas_chrome_and_feeds_still_need_a_cloud_computer(
    client: TestClient, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    ticket = rpc.call("screen.open")["ticket"]
    fake_cloud_computer.screen.shows(CHROME_CLOSED)

    with client.websocket_connect(f"/screen?ticket={ticket}") as viewer:
        assert viewer.receive_bytes() == CHROME_CLOSED
        viewer.send_bytes(COPY)
        fake_cloud_computer.screen.wait_for(COPY)

    assert fake_cloud_computer.screen.opened_with == [ticket]
    assert rpc.call("research.feed_list")["available"] is False
    assert _not_its_routes(fake_cloud_computer) == []


def test_show_atlas_chrome_takes_over_asking_for_the_window_and_take_over_asks_for_none(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    assert rpc.call("screen.take_over", {"window": True})["holder"] == "rep"
    assert fake_cloud_computer.requests[-1].body == {"task_id": None, "window": True}
    rpc.call("screen.hand_back")

    assert rpc.call("screen.take_over")["holder"] == "rep"
    assert fake_cloud_computer.requests[-1].body == {"task_id": None}


def test_chat_is_offered_the_computer_use_subagent_and_no_cloud_computer_tools(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    offered = set(permitted_capabilities(fake_openai, rpc))

    assert "ReadPageElements" in offered
    assert not offered & {"AwaitShell", "Computer", "CopyToCloudComputer", "ListDownloads"}


def test_the_chats_screen_read_says_whether_atlass_browser_is_shown_in_its_window(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="Plans and prices.")
    session, _ = browse_heard(
        fake_openai, rpc, "Open Acme's pricing", ToolCall("OpenUrl", {"url": PRICING})
    )
    [opened] = [r for r in fake_cloud_computer.requests if r.path == "/browser/navigate"]
    assert "shown" not in rpc.call("screen.state", {"session_id": session})

    task = rpc.call("screen.show", {"session_id": session})["task_id"]
    shown = rpc.call("screen.state", {"session_id": session})
    named = rpc.call("screen.state", {"session_id": session, "task_id": task})
    not_its = rpc.call("screen.state", {"session_id": session, "task_id": "another chat's task"})
    fake_cloud_computer.windows_open.discard(opened.body["task_id"])
    closed = rpc.call("screen.state", {"session_id": session, "task_id": task})

    assert (shown["shown"], shown["holder"]) == (True, "atlas")
    assert named["shown"] is True
    assert not_its["shown"] is True
    assert "shown" not in closed
