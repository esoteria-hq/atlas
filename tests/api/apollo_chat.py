"""Connecting the pretend Apollo the way the user does (Connect on the Apollo tile, then the
sign-in's return), and a chat run in which the model calls one tool."""

from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.tool_results import result_item, tools_own
from tests.api.tool_runs import steps
from tests.fakes.fake_apollo import ApolloUser, FakeApollo
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]


def start(rpc: Rpc) -> str:
    """Press Connect on the Apollo tile: the page the user's browser opens."""
    return rpc.call("connection.start", {"provider": "apollo"})["url"]


def query(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query))


def connect_apollo(rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo, user: ApolloUser) -> str:
    """Connect `user` through Apollo's page; the page the browser comes back to, as text."""
    url = start(rpc)
    code = fake_apollo.sign_in(url, user)
    return browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]}).text


def run_tool(fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json) -> tuple[Json, Json]:
    """A chat run in which the model calls `name` once: what the tool gave back to the model, and
    the step its Trace keeps (`tool_runs.steps`)."""
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Find people")
    output = result_item(fake_openai, "call-1")
    [step] = steps(session_id)
    result = tools_own(output)
    if "approval_id" in result:
        from tests.api.action_decisions import commit
        from tests.api.action_decisions import result as reviewed_result
        from tests.api.test_ws_approvals import card_of

        if card_of(events)["kind"] == "tool.action":
            result = reviewed_result(commit(fake_openai, rpc, events))
    return result, step
