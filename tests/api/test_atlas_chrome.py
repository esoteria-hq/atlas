"""A self-hosted Atlas with Atlas's Chrome on the user's own computer and no cloud computer."""

import pytest

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import Parked, ParkedField
from tests.api.cloud_computers import name_atlas_chrome
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import browse, browse_heard, permitted_capabilities, tool_output
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import hold_what_reaches_people

PRICING = "https://acme.com/pricing"
ROSAS_PROFILE = "https://www.linkedin.com/in/rosa-lima"
_ITS_ROUTES = ("/browser/", "/parked/", "/tasks/", "/screen/take-over", "/screen/hand-back")


class _AtlasChrome(FakeCloudComputer):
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
