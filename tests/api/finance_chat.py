"""Connecting a pretend finance app the way the user does (Connect on its tile, then the
sign-in's return), switching finance providers in the profile's config, and a chat run in which
the model calls one tool."""

import json
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fastapi.testclient import TestClient

from atlas import paths
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.api.tool_runs import steps
from tests.fakes.fake_brex import BrexUser, FakeBrex
from tests.fakes.fake_finance_mcp import FakeFinanceMcp, FinanceUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]


def start(rpc: Rpc) -> str:
    """Press Connect on the Brex tile: the page the user's browser opens."""
    return rpc.call("connection.start", {"provider": "brex"})["url"]


def query(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query))


def connect_brex(rpc: Rpc, browser: TestClient, fake_brex: FakeBrex, user: BrexUser) -> str:
    """Connect `user` through Brex's page; the page the browser comes back to, as text."""
    url = start(rpc)
    code = fake_brex.sign_in(url, user)
    return browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]}).text


def connect(rpc: Rpc, browser: TestClient, fake: FakeFinanceMcp, user: FinanceUser) -> str:
    """Connect `user` through the fake app's page, or come back with its refusal; the page the
    browser comes back to, as text."""
    url = rpc.call("connection.start", {"provider": fake.app().provider})["url"]
    return browser.get("/oauth/callback", params=fake.returned(url, user)).text


def switch_finance(**providers: bool) -> None:
    """The profile's config.yaml switches these finance providers on or off."""
    config = paths.config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    lines = "".join(f"    {name}: {'on' if on else 'off'}\n" for name, on in providers.items())
    config.write_text(f"finance:\n  providers:\n{lines}")


def run_tool(fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json) -> tuple[Json, Json]:
    """A chat run in which the model calls `name` once: what the tool gave back to the model, and
    the step its Trace keeps (`tool_runs.steps`)."""
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "What did I spend on cards this week?")
    output = result_item(fake_openai, "call-1")
    [step] = steps(session_id)
    return json.loads(output["output"]), step
