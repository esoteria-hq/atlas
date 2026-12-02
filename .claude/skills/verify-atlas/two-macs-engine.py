"""Two of the user's Macs with Mail switched on, stand-ins on the engine's real device line
(`/device`), and a scripted model that asks for a Mail draft (DraftMacMail) or a Mail search
(SearchMacMail): the Home iMac, used last, takes every ask and never answers; the Work MacBook
answers each draft as saved and each search with one message. The user's "No, it didn't" to the
question after a draft asks for the draft again, and their "Yes, it went through" gets a short
reply. The `home` scenario has the user sit at the Home iMac again, which answers from then on.
The evidence lists the asks each Mac got and what each draft call gave back to the model, so a
draft asked again of the other Mac after the first went quiet shows as two drafts."""

import argparse
import asyncio
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import Request
from starlette.responses import JSONResponse
from websockets.asyncio.client import ClientConnection, connect

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from card_tour import holding, say  # beside this file, on the script's path
from fixture_model import scripted_model

from atlas import paths
from atlas.api.app import create_app
from tests.fakes.fake_openai import Hold, ToolCall
from tests.fakes.side_calls import is_side_call

ASK = "Draft a reply in Mail to Sam about the Acme renewal."
SAID = "I asked Mail on your Mac for the draft."
SEARCH_ASK = "Find Sam's last email about the Acme renewal in Mail."
FOUND = "Found Sam's email about the Acme renewal in Mail."
WENT = "Good, the draft is in Mail."
FOUND_MESSAGE = {
    "id": "m1",
    "subject": "Acme renewal",
    "sender": "sam@acme.com",
    "received": "2026-11-09T10:00:00Z",
    "mailbox": "INBOX",
    "account": "iCloud",
    "read": True,
    "snippet": "Can we do Thursday?",
}
DRAFT = {"to": ["sam@acme.com"], "subject": "Acme renewal", "body": "Hi Sam, Thursday works."}
HOME = {"device_id": "home-imac", "name": "Home iMac"}
WORK = {"device_id": "work-macbook", "name": "Work MacBook"}


class Macs:
    def __init__(self, port: int) -> None:
        self.port = port
        self.asks: dict[str, list[dict[str, Any]]] = {HOME["name"]: [], WORK["name"]: []}
        self.answering = {HOME["name"]: False, WORK["name"]: True}
        self._lines: dict[str, ClientConnection] = {}
        self._kept: set[asyncio.Task[None]] = set()

    async def connect(self) -> None:
        """Both Macs say hello; the Home iMac second, then it says the user is on it."""
        for mac in (WORK, HOME):
            ready = asyncio.Event()
            task = asyncio.create_task(self._line(mac, ready))
            self._kept.add(task)
            await asyncio.wait_for(ready.wait(), 10)

    async def leave(self) -> None:
        """Both Macs close their lines, as Macs gone to sleep do; `connect` brings them back."""
        lines, self._lines = self._lines, {}
        for line in lines.values():
            await line.close()

    async def use_home(self) -> None:
        """The user sits at the Home iMac again: it says so, and answers from now on."""
        self.answering[HOME["name"]] = True
        await self._lines[HOME["name"]].send(json.dumps({"type": "active"}))

    async def _line(self, mac: dict[str, str], ready: asyncio.Event) -> None:
        uri = f"ws://127.0.0.1:{self.port}/device"
        async with connect(uri, additional_headers={"Authorization": "Bearer dev"}) as line:
            hello = {"type": "hello", "platform": "macos", "connectors": ["apple_mail"], **mac}
            await line.send(json.dumps(hello))
            assert json.loads(await line.recv()) == {"type": "ready"}
            if mac is HOME:
                await line.send(json.dumps({"type": "active"}))
            self._lines[mac["name"]] = line
            ready.set()
            await self._serve(line, mac["name"])

    async def _serve(self, line: ClientConnection, name: str) -> None:
        async for message in line:
            frame = json.loads(message)
            if frame.get("type") != "ask":
                continue
            self.asks[name].append({"method": frame["method"], "params": frame["params"]})
            if self.answering[name]:
                result: dict[str, Any] = (
                    {"messages": [FOUND_MESSAGE], "more": False}
                    if frame["method"] == "mail.search"
                    else {"saved": True, "subject": DRAFT["subject"], "account": "iCloud"}
                )
                answer = {"type": "answer", "id": frame["id"], "result": result}
                await line.send(json.dumps(answer))


def app_factory(port: int):
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != Path(__file__).resolve().parents[3] / ".verify":
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    model = scripted_model()
    # Atlas's line once a draft call came back; a call left uncertain ends the run without it.
    model.fallback_reply(say(SAID, end_turn=True), when=_after("DraftMacMail"))
    model.fallback_reply(say(FOUND, end_turn=True), when=_after("SearchMacMail"))
    # The user said the draft didn't go through: Atlas asks for it again.
    model.fallback_reply(ToolCall("DraftMacMail", DRAFT), when=_answered("No, it didn't"))
    model.fallback_reply(say(WENT, end_turn=True), when=_answered("Yes, it went through"))
    macs = Macs(port)
    held: list[Hold] = []
    app = create_app(openai=model.client(), learn_your_voice=False, run_briefs=False)

    def authorized(request: Request) -> bool:
        return request.headers.get("authorization") == "Bearer dev"

    @app.post("/verification/scenario")
    async def scenario(request: Request) -> JSONResponse:
        if not authorized(request):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        given = str((await request.json())["scenario"])
        if given == "macs":
            await macs.connect()
            return JSONResponse({"macs": [HOME["name"], WORK["name"]]})
        if given == "away":
            await macs.leave()
            return JSONResponse({"away": [HOME["name"], WORK["name"]]})
        if given == "search-later":
            held.append(Hold())
            model.reply(
                held[-1], ToolCall("SearchMacMail", {"query": "Acme"}), when=holding(SEARCH_ASK)
            )
            return JSONResponse({"say": SEARCH_ASK, "then": "release"})
        if given == "release":
            for hold in held:
                hold.release()
            return JSONResponse({"released": len(held)})
        if given == "home":
            await macs.use_home()
            return JSONResponse({"used": HOME["name"]})
        if given == "draft":
            model.reply(ToolCall("DraftMacMail", DRAFT), when=holding(ASK))
            return JSONResponse({"say": ASK})
        if given == "search":
            model.reply(ToolCall("SearchMacMail", {"query": "Acme"}), when=holding(SEARCH_ASK))
            return JSONResponse({"say": SEARCH_ASK})
        return JSONResponse(
            {"error": "scenarios: macs, away, home, draft, search, search-later, release"},
            status_code=400,
        )

    @app.get("/verification/evidence")
    async def evidence(request: Request) -> JSONResponse:
        if not authorized(request):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(
            {
                "model_kind": "scripted FakeOpenAI; no live model judgment",
                "asks": macs.asks,
                "draft_results": _draft_results(model.requests),
            }
        )

    return app


def _answered(words: str) -> Callable[[dict[str, Any]], bool]:
    """A run's model call whose input holds the user's message with `words` and no DraftMacMail
    call after it, so the draft is asked for again once."""

    def matches(body: dict[str, Any]) -> bool:
        items = [item for item in body.get("input") or [] if isinstance(item, dict)]
        said = [
            at
            for at, item in enumerate(items)
            if item.get("role") == "user" and words in json.dumps(item, ensure_ascii=False)
        ]
        return (
            not is_side_call(body)
            and bool(said)
            and not any(
                item.get("type") == "function_call" and item.get("name") == "DraftMacMail"
                for item in items[said[-1] :]
            )
        )

    return matches


def _after(tool: str) -> Callable[[dict[str, Any]], bool]:
    """A run's model call whose newest input is a `tool` call's result."""

    def matches(body: dict[str, Any]) -> bool:
        items = body.get("input") or []
        last = items[-1] if items and isinstance(items[-1], dict) else {}
        return (
            not is_side_call(body)
            and last.get("type") == "function_call_output"
            and any(
                isinstance(item, dict)
                and item.get("type") == "function_call"
                and item.get("name") == tool
                and item.get("call_id") == last.get("call_id")
                for item in items
            )
        )

    return matches


def _draft_results(requests: list[dict[str, Any]]) -> list[str]:
    """What each DraftMacMail call gave back to the model, once each."""
    calls: set[str] = set()
    outputs: dict[str, str] = {}
    for body in requests:
        for item in body.get("input") or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "function_call" and item.get("name") == "DraftMacMail":
                calls.add(item["call_id"])
            if item.get("type") == "function_call_output" and item.get("call_id") in calls:
                outputs[item["call_id"]] = str(item.get("output"))
    return list(outputs.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(args.port), host="127.0.0.1", port=args.port, access_log=False)
