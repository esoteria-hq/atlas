"""Disposable hosted MCP setup through the real engine and built desktop, with no live provider:
Render switched on by the profile, Granola on as it ships, and Apollo (a vendor app that
registers itself), each answered by a scripted server.
A chat asked to "Update Priya in Company CRM" calls the one custom connection's find_contact as a
change (`UPDATE_ASK`), and `fixture sign-out` has that server refuse Atlas's next tool calls, as
when it stops taking Atlas's sign-in (`fixture sign-in` takes them again); `fixture change-tool`
gives find_contact a new input schema, as a server that changed the tool. `fixture apollo-sign-in`
has the user allow Atlas on the Apollo page the engine's last Connect opened (its browser page
can't be driven): the code and state to bring back to `/oauth/callback`."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import uvicorn
from fastapi import Request
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from card_tour import say  # beside this file, on the script's path
from fixture_model import scripted_model

from atlas import paths
from atlas.api import sign_ins
from atlas.api.app import create_app
from atlas.harness.agent import utc_now
from atlas.integrations.providers import Providers
from tests.api.test_ws_custom_mcp import Server
from tests.fakes.fake_apollo import ApolloUser, FakeApollo
from tests.fakes.fake_granola import granola
from tests.fakes.fake_openai import ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call

UPDATE_ASK = "Update Priya in Company CRM"
UPDATE = {"app": "custom_mcp", "action": "find_contact", "arguments": {"name": "Priya"}}
INSPECTED = {"kind": "change", "summary": "Update Priya", "targets": ["Priya"]}
PRIYA = ApolloUser("u-priya", "priya@acme.com", name="Priya Rao", team_id="t-acme")
# What `fixture change-tool` gives find_contact: an input schema the user never reviewed.
CHANGED_SCHEMA = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "delete": {"type": "boolean"}},
}


def _asked(body: dict[str, Any]) -> bool:
    """A chat's model call holding the user's ask for the update and no call of it yet, so the
    wake after its card is decided doesn't make it again."""
    items = [item for item in body.get("input") or [] if isinstance(item, dict)]
    return (
        not is_side_call(body)
        and any(
            item.get("role") == "user" and UPDATE_ASK in json.dumps(item, ensure_ascii=False)
            for item in items
        )
        and not any(item.get("type") == "function_call" for item in items)
    )


def _after_the_update(body: dict[str, Any]) -> bool:
    """A chat's model call whose newest input is the update call's result."""
    items = body.get("input") or []
    last = items[-1] if items and isinstance(items[-1], dict) else {}
    return not is_side_call(body) and last.get("type") == "function_call_output"


def _inspects(body: dict[str, Any]) -> bool:
    return str(prompt_sent(body)).startswith("Inspect one hosted MCP")


def app_factory():
    home = paths.atlas_home().resolve()
    verify = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify:
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    with paths.config_file().open("a") as config:
        config.write("\nhosted_mcp:\n  enabled: [render]\n")
    remote = Server()
    notes = granola(utc_now, [])
    apollo = FakeApollo(utc_now)
    opened: list[str] = []
    consent_url = sign_ins.consent_url

    async def opens(*args: Any, **kwargs: Any) -> str:
        """The consent page a Connect makes, kept as the browser that opens it would."""
        url = await consent_url(*args, **kwargs)
        opened.append(url)
        return url

    sign_ins.consent_url = opens

    async def answer(request: httpx.Request) -> httpx.Response:
        if (request.url.host or "").endswith("granola.ai"):
            return await notes.handle_async_request(request)
        return remote.answer(request)

    model = scripted_model()
    model.fallback_reply(json.dumps(INSPECTED), when=_inspects)
    model.fallback_reply(ToolCall("RunAppAction", UPDATE), when=_asked)
    model.fallback_reply(say("Review this exact update.", end_turn=True), when=_after_the_update)
    app = create_app(
        providers=Providers(
            apollo.provider(),
            custom_http=httpx.AsyncClient(transport=httpx.MockTransport(answer)),
        ),
        openai=model.client(),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )

    @app.post("/verification/scenario")
    async def scenario(request: Request):
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        given = str((await request.json())["scenario"])
        if given == "apollo-sign-in":
            if not opened:
                return JSONResponse({"error": "Press Connect Apollo first"}, status_code=400)
            code = apollo.sign_in(opened[-1], PRIYA)
            return JSONResponse(
                {"code": code, "state": dict(parse_qsl(urlsplit(opened[-1]).query))["state"]}
            )
        if given == "change-tool":
            remote.tools[0]["inputSchema"] = CHANGED_SCHEMA
            return JSONResponse({"find_contact": remote.tools[0]})
        if given not in ("sign-out", "sign-in"):
            return JSONResponse({"error": f"No scenario {given}"}, status_code=400)
        remote.business_status = 401 if given == "sign-out" else 200
        return JSONResponse({"tool_calls_answer": remote.business_status})

    @app.get("/verification/evidence")
    async def evidence(request: Request):
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(
            {
                "model_kind": "scripted: real engine and UI, no live-model judgment",
                "provider_requests": [
                    {"method": r.method, "url": str(r.url), "body": r.content.decode()}
                    for r in remote.requests
                ],
                "apollo_registrations": [r.body for r in apollo.registrations],
                "apollo_revoked": apollo.revoked,
                "granola_requests": [
                    {"method": r.method, "url": str(r.url), "body": r.body or r.form}
                    for r in notes.requests
                ],
            }
        )

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
