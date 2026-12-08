"""A Mac on the device line, driven by the test."""

import json
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from typing import Any

import anyio
from anyio.streams.memory import MemoryObjectReceiveStream
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.types import Message

from tests.api.fake_mac_files import MacFolders
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD, quiet_for

type Json = dict[str, Any]

NAME = "Rowan's MacBook Pro"


class FakeMac:
    def __init__(self, socket: WebSocketTestSession) -> None:
        self.socket = socket
        self.strays: list[Json] = []
        """The asks `asks_nothing_for` caught, for a test to answer so its run can end."""
        self.cancelled: list[str] = []
        """Ask ids the engine cancelled with a `cancel` frame."""

    def next_ask(self) -> Json:
        """The next ask frame the engine sent (recording any `cancel` frames that arrived first);
        fails after `HANG_GUARD` rather than waiting for ever when the engine never asks."""
        while True:
            frame = self._next_frame()
            if frame["type"] == "cancel":
                self.cancelled.append(str(frame["id"]))
                continue
            assert frame["type"] == "ask", frame
            return frame

    def next_cancel(self) -> str:
        """The next ask id the engine cancelled with a `cancel` frame."""
        if self.cancelled:
            return self.cancelled.pop(0)
        frame = self._next_frame()
        assert frame["type"] == "cancel", frame
        return str(frame["id"])

    def _next_frame(self) -> Json:
        async def receive() -> Message:
            with anyio.fail_after(HANG_GUARD):
                # The test client's receive has no time limit: a run that never asks the Mac would
                # hang.
                return await self._sent.receive()

        return _frame(self.socket.portal.call(receive))

    def asks_nothing_for(self, seconds: float) -> bool:
        """Whether the engine asked this Mac nothing through `seconds` of real time (`quiet_for`);
        an ask it did send is kept in `strays`."""

        def asked() -> bool:
            try:
                message = self.socket.portal.call(self._sent.receive_nowait)
            except anyio.WouldBlock:
                return False
            frame = _frame(message)
            if frame["type"] == "cancel":
                self.cancelled.append(str(frame["id"]))
                return False
            assert frame["type"] == "ask", frame
            self.strays.append(frame)
            return True

        return quiet_for(seconds, asked)

    @property
    def _sent(self) -> MemoryObjectReceiveStream[Message]:
        return self.socket._send_rx  # pyright: ignore[reportPrivateUsage] - the fake Mac reads what the engine sent on the test socket

    def answer(self, ask: Json, result: Json) -> None:
        self.socket.send_json({"type": "answer", "id": ask["id"], "result": result})

    def refuse(self, ask: Json, code: str, message: str) -> None:
        self.socket.send_json(
            {"type": "refusal", "id": ask["id"], "code": code, "message": message}
        )

    def switch(self, *connectors: str, files_open: Sequence[str] | None = None) -> None:
        """The user changed what is switched on here, or which folders of Files are open to Atlas
        (`files_open`; an older Atlas says nothing of them), never while `serving`."""
        self.socket.send_json(
            {"type": "connectors", "connectors": list(connectors), **_files_open(files_open)}
        )
        assert self.socket.receive_json() == {"type": "ready"}

    def route_switched(self, on: bool) -> None:
        """The user switched the Mac route on or off here; the engine answers ready."""
        self.socket.send_json({"type": "mac_route", "on": on})
        assert self.socket.receive_json() == {"type": "ready"}

    def active(self) -> None:
        """The user is using this Mac (focus, unlock, wake)."""
        self.socket.send_json({"type": "active"})

    def zoned(self, timezone: str) -> None:
        """The Mac's clock is in `timezone` now; the engine answers ready once it has taken it."""
        self.socket.send_json({"type": "timezone", "timezone": timezone})
        assert self.socket.receive_json() == {"type": "ready"}

    def switched_while_serving(self, *connectors: str) -> None:
        """The user switched something here, a folder of Files included, while the Mac serves its
        folders: `serving` takes the ready that answers it."""
        self.socket.send_json({"type": "connectors", "connectors": list(connectors)})

    @contextmanager
    def serving(self, folders: MacFolders) -> Generator[None]:
        """Answer every ask from `folders` until the block ends, on the engine's own loop, so
        whatever asks (a test through Devices, a reading) is answered without the test taking
        each ask."""
        serving = self.socket.portal.start_task_soon(self._serve, folders)
        try:
            yield
        finally:
            serving.cancel()

    async def _serve(self, folders: MacFolders) -> None:
        # On the test client's loop: its blocking calls would wait on the test's thread.
        sent = self._sent
        received = self.socket._receive_tx  # pyright: ignore[reportPrivateUsage] - the fake Mac writes what the engine receives on the test socket
        while True:
            message = await sent.receive()
            if message["type"] != "websocket.send":
                return
            frame: Json = json.loads(message["text"])
            if frame["type"] == "ask":
                reply = json.dumps(folders.answer(frame))
                await received.send({"type": "websocket.receive", "text": reply})


def _files_open(folders: Sequence[str] | None) -> Json:
    return {} if folders is None else {"files_open": list(folders)}


def _frame(message: Message) -> Json:
    assert message["type"] == "websocket.send", message
    frame: Json = json.loads(message["text"])
    return frame


@contextmanager
def mac_on_the_line(
    client: TestClient,
    *connectors: str,
    device_id: str = "mac-1",
    name: str = NAME,
    timezone: str | None = None,
    signed_in_as: str | None = None,
    mac_route: bool | None = None,
    platform: str = "macos",
    files_open: Sequence[str] | None = None,
) -> Generator[FakeMac]:
    """A Mac whose Atlas runs with `connectors` switched on, its line open until the block ends;
    with `timezone`, its hello says the zone its clock is in (an older Atlas says none); with
    `signed_in_as`, the gateway names the Device whose key it signed in with; with `mac_route`,
    whether the cloud computer's browsing goes through it (an older Atlas says nothing); with
    `files_open`, which folders of Files macOS lets Atlas into now (an older Atlas says nothing)."""
    named = {"x-atlas-device": signed_in_as, "x-atlas-device-kind": "desktop"}
    with client.websocket_connect("/device", headers=named if signed_in_as else {}) as socket:
        socket.send_json(
            {
                "type": "hello",
                "device_id": device_id,
                "name": name,
                "platform": platform,
                "connectors": list(connectors),
                **({"timezone": timezone} if timezone else {}),
                **({"mac_route": mac_route} if mac_route is not None else {}),
                **_files_open(files_open),
            }
        )
        assert socket.receive_json() == {"type": "ready"}
        yield FakeMac(socket)


def start_run(fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json) -> str:
    """The user asks; the model calls `name` once, then says Done. Returns the session's id; the
    run's events are still to read (`rpc.events_until_complete`)."""
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id: str = rpc.call("session.create")["session_id"]
    accepted = rpc.call(
        "prompt.submit",
        {
            "session_id": session_id,
            "text": "Perform " + name + " with these requested arguments: " + json.dumps(arguments),
        },
    )
    assert accepted["status"] == "streaming"
    return session_id


def tool_output(fake_openai: FakeOpenAI) -> Json:
    """What the tool call gave back to the model."""
    output = result_item(fake_openai, "call-1")
    return json.loads(output["output"])
