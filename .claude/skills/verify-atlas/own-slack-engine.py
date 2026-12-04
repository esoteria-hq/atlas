"""Throwaway real API for a Self-hosted Atlas connecting Slack through the user's own Slack app:
no client of Esoteria's, and Slack's requests reach a scripted Slack (`tests.fakes.fake_slack`)
where the user installed their own app, made from Atlas's manifest, to one workspace. Its User
OAuth Token is `TOKEN`; any other `xoxp-` token is refused as Slack refuses it (`invalid_auth`).
The workspace has a #deals channel with two messages, and the chat's scripted model reads it with
`ReadSlackConversation` when the user's words carry `ASK`. `/verification/evidence` lists each
request that reached Slack (method, path, workspace; never a token) and what the read handed the
model."""

import argparse
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import Request
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import productivity_memory  # beside this file, on the script's path
from card_tour import say
from fixture_model import scripted_model

from atlas import paths
from atlas.api.app import create_app
from atlas.harness.agent import utc_now
from atlas.integrations.providers import Providers
from tests.fakes.fake_openai import ToolCall
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.side_calls import is_title_call
from tests.fakes.slack_content import SlackChannel, SlackPost

# The User OAuth Token Slack's OAuth & Permissions page shows once the user's own app is installed.
TOKEN = "xoxp-verification-own-slack-token"
WORKSPACE = SlackWorkspace("T0VERIFY", "Verification Co", "verification-co")
USER = SlackMember(
    "U0USER", "user@verification.example", real_name="Verification User", handle="user"
)
RAJ = SlackMember("U0RAJ", "raj@verification.example", real_name="Raj Patel", handle="raj")
ASK = "Read the deals channel in Slack"
SAID = "Raj says the Acme pilot starts Monday and the quote is ready."

type Json = dict[str, Any]


def _slack() -> FakeSlack:
    slack = FakeSlack(utc_now)
    # The fake names the token it gives; Slack's page shows the driver this one.
    installed = slack.install(WORKSPACE, USER)
    slack._tokens[TOKEN] = slack._tokens.pop(installed)
    now = int(time.time())
    slack.content(WORKSPACE).add(
        USER,
        RAJ,
        SlackChannel("C0DEALS", "deals", members=(USER.member_id, RAJ.member_id)),
        SlackPost("C0DEALS", "U0RAJ", f"{now - 600}.000100", "The Acme pilot starts Monday."),
        SlackPost("C0DEALS", "U0RAJ", f"{now - 300}.000200", "Quote for Acme is ready."),
    )
    return slack


def _asked(body: Json) -> bool:
    """A chat run's call (one with tools) carrying the user's ask."""
    return bool(body.get("tools")) and ASK in str(body.get("input"))


def _read_outputs(model_requests: list[Json]) -> list[str]:
    """What each ReadSlackConversation call handed the model, as its next request carried it."""
    calls: set[str] = set()
    outputs: dict[str, str] = {}
    for body in model_requests:
        for item in body.get("input") or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "function_call" and item.get("name") == "ReadSlackConversation":
                calls.add(str(item.get("call_id")))
            if item.get("type") == "function_call_output" and item.get("call_id") in calls:
                outputs[str(item["call_id"])] = str(item.get("output"))
    return list(outputs.values())


def app_factory():
    home = paths.atlas_home().resolve()
    verify = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify:
        raise ValueError("This fixture requires a driver-owned throwaway profile.")
    slack = _slack()
    model = scripted_model()
    model.fallback_reply('{"title": "Slack read"}', when=is_title_call)
    model.fallback_reply(
        "Connected source assessed quietly.",
        when=lambda body: "What changed: connection.ready" in str(body.get("input")),
    )
    productivity_memory.quiet_upkeep(model)
    model.reply(ToolCall("ReadSlackConversation", {"channel": "deals"}), when=_asked)
    model.reply(say(SAID, end_turn=True), when=_asked)
    blocked = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    app = create_app(
        openai=model.client(),
        providers=Providers(
            public_http=blocked, own_app_http=lambda: httpx.AsyncClient(transport=slack)
        ),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )

    @app.get("/verification/evidence")
    async def evidence(request: Request):
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(
            {
                "model_kind": "scripted: real engine and UI, no live-model judgment",
                "provider_kind": "synthetic FakeSlack; no real Slack traffic",
                "slack_requests": [
                    {"method": each.method, "path": each.url.path, "team_id": each.team_id}
                    for each in slack.requests
                ],
                "read_outputs": _read_outputs(list(model.requests)),
            }
        )

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
