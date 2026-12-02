"""Connecting the pretend Slack's workspaces the way the rep does (Connect Slack, then the
sign-in's return), and a chat run in which the model calls one tool."""

import json
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.tool_results import result_item, tools_own
from tests.api.tool_runs import steps
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace

type Json = dict[str, Any]


def slack_state(rpc: Rpc) -> str:
    """Press Connect Slack: the state on Slack's page's link."""
    url: str = rpc.call("connection.start", {"provider": "slack"})["url"]
    return dict(parse_qsl(urlsplit(url).query))["state"]


def connect_slack(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    workspace: SlackWorkspace,
    member: SlackMember,
) -> str:
    """Connect `member` in `workspace` through Slack's page; the page's text."""
    code = f"code-{workspace.team_id}-{member.member_id}-{len(fake_slack.requests)}"
    fake_slack.accept_code(code, workspace, member)
    state = slack_state(rpc)
    return browser.get("/oauth/callback", params={"code": code, "state": state}).text


def run_tool(fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json) -> Json:
    """Drive a tool; explicitly click generic write reviews for provider conformance tests.

    Dedicated card tests retain their pending cards. New review tests inspect effects before clicks.
    """
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply(
        "Done.",
        when=lambda body: any(
            item.get("type") == "function_call_output" and item.get("call_id") == "call-1"
            for item in body.get("input", [])
        ),
    )
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Perform the requested tool operation")
    try:
        output: Json | None = result_item(fake_openai, "call-1")
    except StopIteration:
        output = None
    if output is None:
        step = steps(session_id)[0]
        [task] = rpc.call("task.list", {"session_id": session_id})["tasks"]
        assert task["wait_reason"] == "reconciliation"
        return {"error": step["summary"], "uncertain": True}
    result = tools_own(output)
    if "approval_id" in result:
        from tests.api.test_ws_approvals import card_of, decide, updates_until_settled

        card = card_of(events)
        if card["kind"] == "tool.action":
            # The chat turn ended with the card: its yes runs it without another run.
            decide(rpc, card, "approve")
            done = updates_until_settled(rpc)[-1]
            return (
                json.loads(done["action_result"])
                if done.get("action_result")
                else {"error": done["problem"]}
            )
    return result
