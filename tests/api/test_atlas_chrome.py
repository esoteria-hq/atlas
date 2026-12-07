"""A self-hosted Atlas with Atlas's Chrome on the user's own computer and no cloud computer."""

from typing import Any

import httpx
import pytest

from atlas.api import screen_control
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import Parked, ParkedField
from tests.api.cloud_computers import name_atlas_chrome
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_browser_hand_back import waiting_turn
from tests.api.tool_runs import (
    browse,
    browse_heard,
    in_computer_use,
    permitted_capabilities,
    tool_output,
)
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note
from tests.fakes.holds import Hold
from tests.fakes.reviewer import hold_what_reaches_people
from tests.fakes.side_calls import is_side_call
from tests.waits import until

PRICING = "https://acme.com/pricing"
ROSAS_PROFILE = "https://www.linkedin.com/in/rosa-lima"
_ITS_ROUTES = ("/browser/", "/parked/", "/tasks/", "/screen/take-over", "/screen/hand-back")


class _AtlasChrome(FakeCloudComputer):
    # Holds a Hand back's answer once the service gave the browser back, until the test releases it.
    hand_back_hold: Hold | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        if request.url.path == "/screen/hand-back" and self.hand_back_hold is not None:
            await self.hand_back_hold.reach()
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


def test_a_window_the_user_closed_reads_as_atlas_holding_it_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="The Team plan is $40.")
    session, _ = browse_heard(
        fake_openai, rpc, "Open Acme's pricing", ToolCall("OpenUrl", {"url": PRICING})
    )
    taken = rpc.call("screen.take_over", {"session_id": session})
    assert rpc.call("screen.state", {"session_id": session})["holder"] == "rep"

    fake_cloud_computer.controls.switch(taken["task_id"], "atlas")

    assert rpc.call("screen.state", {"session_id": session})["holder"] == "atlas"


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
    monkeypatch.setattr(screen_control, "CLOSED_WINDOWS_EVERY", 0.05)
    done = "handed the screen back to you"
    session, turn, _ = _shown_for_its_ask(fake_openai, rpc, fake_cloud_computer, done)
    hold = fake_cloud_computer.hand_back_hold = Hold()
    handing_back = {"session_id": session, "task_id": turn, "continue_session": True}

    asked = rpc.send("screen.hand_back", {**handing_back, "ending": "done", "ask": "ask"})
    hold.wait_reached()
    looked = len(fake_cloud_computer.requests)

    def closed_it() -> bool:
        return any(_resumed(body, CLOSED) for body in fake_openai.requests)

    def looked_twice() -> bool:
        reads = [r.path for r in fake_cloud_computer.requests[looked:]].count("/screen/control")
        return reads >= 2

    until(lambda: looked_twice() or closed_it())
    hold.release()

    assert not closed_it(), "the Hand back under way was taken for a closed window"
    assert rpc.answer(asked)["continuation"] == "queued"
    until(lambda: [body for body in fake_openai.requests if _resumed(body, done)])
    endings = rpc.call("screen.endings", {"session_id": session})["endings"]
    assert {"ask": "ask", "ending": "done"} in endings


def test_the_screen_isnt_streamed_from_atlas_chrome_and_feeds_say_they_need_a_cloud_computer(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("screen.open")

    assert "its own window" in refused.value.message
    assert rpc.call("research.feed_list")["available"] is False
    assert fake_cloud_computer.requests == []


def test_chat_is_offered_the_computer_use_subagent_and_no_cloud_computer_tools(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    offered = set(permitted_capabilities(fake_openai, rpc))

    assert "ReadPageElements" in offered
    assert not offered & {"AwaitShell", "Computer", "CopyToCloudComputer", "ListDownloads"}
