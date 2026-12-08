"""The desktop hears where Atlas browses, on `screen.state`, `browser.health` and every
`computer.update` event: Atlas's Chrome, nowhere, or its cloud computer, which the wire leaves
unsaid."""

from collections.abc import Callable

import pytest

from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import browse_heard
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

PRICING = "https://acme.com/pricing"


def _nothing_named() -> None:
    pass


def _assert_browser_field(payload: Json, expected: str | None) -> None:
    if expected is None:
        assert "browser" not in payload, payload
    else:
        assert payload.get("browser") == expected, payload


@pytest.mark.parametrize(
    ("named", "heard"),
    [
        (_nothing_named, "none"),
        (name_atlas_chrome, "atlas_chrome"),
        (name_cloud_computer, None),
    ],
)
def test_the_desktop_hears_where_atlas_browses(
    rpc: Rpc, named: Callable[[], None], heard: str | None
) -> None:
    named()

    _assert_browser_field(rpc.call("screen.state", {"session_id": "a-chat"}), heard)
    _assert_browser_field(rpc.call("browser.health"), heard)


@pytest.mark.parametrize(
    ("named", "browser", "waiting_text", "ready_text", "control_text"),
    [
        (
            name_atlas_chrome,
            "atlas_chrome",
            "Waiting for Atlas's browser…",
            "Using Atlas's browser",
            "You have Atlas's browser. Atlas waits until you press Hand back.",
        ),
        (
            name_cloud_computer,
            None,
            "Waiting for the cloud computer…",
            "Using the cloud computer",
            "You have the cloud computer",
        ),
    ],
)
def test_an_update_says_where_atlas_browses_by_its_name(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    named: Callable[[], None],
    browser: str | None,
    waiting_text: str,
    ready_text: str,
    control_text: str,
) -> None:
    named()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="The Team plan is $40.")
    fake_cloud_computer.busy_next(1)

    session, heard = browse_heard(
        fake_openai,
        rpc,
        "What does Acme's Team plan cost?",
        ToolCall("OpenUrl", {"url": PRICING}),
    )

    updates = [event["payload"] for event in heard if event["type"] == "computer.update"]
    waiting = next(update for update in updates if update["state"] == "waiting_for_turn")
    ready = next(update for update in updates if update["state"] == "ready")
    assert waiting["text"] == waiting_text
    assert ready["text"] == ready_text
    for update in (waiting, ready):
        _assert_browser_field(update, browser)

    after_browse = rpc.call("screen.state", {"session_id": session})
    _assert_browser_field(after_browse, browser)
    assert after_browse["computer"]["state"] == "ready"
    assert after_browse["computer"]["text"] == ready_text
    _assert_browser_field(after_browse["computer"], browser)

    rpc.call("screen.take_over", {"session_id": session})
    control_updates = [
        event["payload"]
        for event in rpc.received()
        if event["type"] == "computer.update" and event["payload"]["state"] == "rep_has_control"
    ]
    assert control_updates
    assert control_updates[-1]["text"] == control_text
    _assert_browser_field(control_updates[-1], browser)

    after_take_over = rpc.call("screen.state", {"session_id": session})
    _assert_browser_field(after_take_over, browser)
    assert after_take_over["computer"]["state"] == "rep_has_control"
    assert after_take_over["computer"]["text"] == control_text
    _assert_browser_field(after_take_over["computer"], browser)
