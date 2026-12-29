"""A Subagent never sends: it has no send tool, so a message that would need the user's yes comes
back to Atlas as an exact draft, and a browser send is withheld; requested sales work that needs no
card still runs from it."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from atlas.browser_state import browser_tools
from tests.api.app_sign_ins import connect_app
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_apps_api_call import PRIYA
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.mcp_vendors import serve_hunter_tools
from tests.fakes.reviewer import allowed, blocked, review
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

ACCOUNT = "rowan@example.com"
TO_PRIYA = {"to": ["priya@acme.com"], "subject": "Renewal", "body": "Hi Priya,\n\nThursday?"}
TAG_ANNA = {"app": "hunter", "action": "Tag-Lead", "arguments": {"id": "9", "tag": "Berlin"}}


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _assign(tools: list[str]) -> ToolCall:
    browses = any(tool in browser_tools() for tool in tools)
    return ToolCall(
        "Task",
        {
            "subagent_type": "computerUse" if browses else "executor",
            "description": "Priya's renewal",
            "prompt": "Handle Priya",
        },
    )


def _child_output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    *_, item = (
        item
        for body in fake_openai.requests
        if _child(body)
        for item in conversation(body)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])


@pytest.fixture
def hunter(rpc: Rpc, browser: TestClient, fake_hunter: FakeMcpVendor) -> FakeMcpVendor:
    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, PRIYA)
    return fake_hunter


@pytest.fixture
def google(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> FakeGoogle:
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")
    return fake_google


def _message_rosa(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, asked: str
) -> list[Json]:
    from atlas.integrations.cloud_computer_types import Parked, ParkedField

    name_cloud_computer()
    fake_cloud_computer.page(
        "https://www.linkedin.com/messaging/rosa",
        title="Message Rosa Lima",
        snapshot="[21]<button />Send",
    )
    fake_cloud_computer.parks(
        21,
        Parked(
            parked_id="parked-1",
            url="https://www.linkedin.com/messaging/rosa",
            title="Message Rosa Lima",
            button="Send",
            fields=[ParkedField("Message", "Hi Rosa, worth a call?")],
            picture="",
        ),
    )
    fake_openai.reply(_assign(["OpenUrl", "ProposeElementClick"]), when=_parent)
    fake_openai.reply("A subagent is preparing Rosa's message.", when=_parent)
    fake_openai.reply(
        ToolCall("OpenUrl", {"url": "https://www.linkedin.com/messaging/rosa"}),
        when=_child,
    )
    fake_openai.reply(
        ToolCall("ProposeElementClick", {"ref": 21, "summary": "Message to Rosa"}, call_id="send"),
        when=_child,
    )
    answered = Hold()
    fake_openai.reply(answered, "Status: blocked\nRosa's message waits on the user.", when=_child)
    fake_openai.reply("Shall I send Rosa: Hi Rosa, worth a call?", when=_parent)
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, asked)
    answered.release()
    return events + rpc.events_until_complete(session_id=session)


def test_a_website_send_the_user_named_goes_from_computeruse_once_auto_review_lets_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _message_rosa(
        fake_openai,
        rpc,
        fake_cloud_computer,
        "Message Rosa Lima on LinkedIn: Hi Rosa, worth a call?",
    )

    assert any(r.path == "/parked/send" for r in fake_cloud_computer.requests)
    assert rpc.call("approval.list")["cards"] == []


def test_a_website_send_auto_review_blocks_is_brought_back_with_no_card_and_its_page_let_go(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    review(fake_openai, allowed(), blocked("The user never said what to send Rosa.", None))

    events = _message_rosa(
        fake_openai, rpc, fake_cloud_computer, "Have a subagent message Rosa Lima on LinkedIn"
    )

    brought = _child_output(fake_openai, "send")
    assert brought["not_run"] is True
    assert "so Atlas can ask the user" in brought["message"]
    chat = next(t for t in rpc.call("task.list")["tasks"] if not t["parent_id"])["session_id"]
    assert not any(
        e["type"] == "approval.request" and e["payload"]["card"]["session_id"] == chat
        for e in events
    )
    assert rpc.call("approval.list")["cards"] == []
    deadline = time.monotonic() + HANG_GUARD
    while not any(r.path == "/parked/release" for r in fake_cloud_computer.requests):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert not any(r.path == "/parked/send" for r in fake_cloud_computer.requests)
