"""Ids and parameters from the model can't steer a request anywhere else: each id is one path
segment, any-product path parameters can't climb, and only the provider's own hosts are called."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]

OUTLOOK = "rowan@contoso.com"


def run_tool(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json
) -> tuple[Json, list[Json]]:
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Do it")
    item = result_item(fake_openai, "call-1")
    return json.loads(item["output"]), events


def test_an_event_id_that_climbs_the_path_reaches_nothing_else(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.mailbox(OUTLOOK).add(OutlookMail("m1", "c1", "Raj <raj@acme.com>", "Contract"))

    result, events = run_tool(
        fake_openai, rpc, "EditCalendarEvent", {"action": "cancel", "event_id": "../messages/m1"}
    )

    assert "error" in result
    assert "approval.request" not in [e["type"] for e in events]
    graph = [r for r in fake_microsoft.requests if r.url.host == "graph.microsoft.com"]
    assert [r.method for r in graph if r.method != "GET"] == []
    assert all(b"/me/messages/m1" not in r.url.raw_path for r in graph)
    assert any(b"..%2Fmessages%2Fm1" in r.url.raw_path for r in graph)


def test_a_thread_id_that_climbs_the_path_stays_one_segment(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")

    run_tool(
        fake_openai,
        rpc,
        "ReadEmailThread",
        {"account": "rowan@example.com", "thread_id": "../settings/forwardingAddresses"},
    )

    [call] = [r for r in fake_google.requests if r.url.host == "gmail.googleapis.com"]
    assert call.url.raw_path.startswith(b"/gmail/v1/users/me/threads/..%2Fsettings%2F")


@pytest.mark.parametrize("parent", ["conferenceRecords/../../../gmail", "..", "a//b", ""])
def test_an_any_product_path_parameter_cant_climb(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, parent: str
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {"method": "meet.conferenceRecords.transcripts.list", "parameters": {"parent": parent}},
    )

    assert result == {"error": "parent can't hold '.' or '..' as part of a path."}
    assert fake_google.calls("meet.googleapis.com") == []
