"""Drives the engine's WebSocket JSON-RPC from a test: calls, their answers and session events.

Like the desktop, it approves a card that spends with this computer's passkey: before a pressed
approve or try again it asks `passkey.begin` for a challenge (registering `THIS_COMPUTER` first
when the profile has no passkey for it) and sends the signature with the decision. A card that
spends nothing, or one `passkey.begin` refuses, goes without. `Rpc(socket, passkey=None)` never
signs, as a client without the passkey.

A chat's turn state (`turn.state`) comes to every client following the chat; only a client made
with `turn_states=True` reads it, so the other tests read the events they always did."""

import itertools
import time
from collections import deque
from typing import Any

from starlette.testclient import WebSocketTestSession

from tests.fakes import report_turns
from tests.fakes.fake_passkey import FakePasskey
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

# This computer's passkey, one for every client in the test process, as one Mac has one.
THIS_COMPUTER = FakePasskey()


class RpcError(Exception):
    """A JSON-RPC error answer; `code` is the error code the engine sent."""

    def __init__(self, code: int, message: str, data: Json | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.data = data


class Rpc:
    """One client socket. Frames arrive in order: answers to calls and session events interleave."""

    def __init__(
        self,
        socket: WebSocketTestSession,
        passkey: FakePasskey | None = THIS_COMPUTER,
        *,
        turn_states: bool = False,
    ) -> None:
        self._socket = socket
        self._turn_states = turn_states
        self._ids = itertools.count(1)
        self._pending: deque[Json] = deque()
        self._passkey = passkey

    def send(self, method: str, params: Json | None = None) -> int:
        """Send a request without waiting; returns its id."""
        if method == "approval.decide" and params is not None:
            params = self._signed(params)
        request_id = next(self._ids)
        self._socket.send_json(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}
        )
        return request_id

    def _signed(self, params: Json) -> Json:
        """The decision with this computer's passkey signature, when it is a pressed yes on a card
        that spends."""
        passkey = self._passkey
        if (
            passkey is None
            or "passkey" in params
            or params.get("decision") not in ("approve", "try_again")
            or params.get("by", "pressed") != "pressed"
        ):
            return params
        asked: Json = {
            "approval_id": params["approval_id"],
            "expected_revision": params.get("expected_revision", 1),
            "device_id": passkey.device_id,
            **({"edits": params["edits"]} if params.get("edits") else {}),
        }
        try:
            begun = self.call("passkey.begin", asked)
            if not begun["registered"]:
                self.call(
                    "passkey.register",
                    {
                        "device_id": passkey.device_id,
                        "public_key": passkey.public_key,
                        "algorithm": passkey.algorithm,
                    },
                )
                begun = self.call("passkey.begin", asked)
        except RpcError:
            return params
        signature = passkey.sign(begun["challenge"])
        return {
            **params,
            "passkey": {"challenge_id": begun["challenge_id"], "signature": signature},
        }

    def call(self, method: str, params: Json | None = None) -> Json:
        """Send a request and return its answer, buffering interleaved events."""
        return self.answer(self.send(method, params))

    def answer(self, request_id: int) -> Json:
        """Read through interleaved events to the answer; raises RpcError for an error answer."""
        frame = self._receive()
        while frame.get("method") == "event":
            self._pending.append(frame)
            frame = self._receive()
        assert frame.get("id") == request_id, f"expected the answer to {request_id}, got {frame}"
        if "error" in frame:
            raise RpcError(
                frame["error"]["code"], frame["error"]["message"], frame["error"].get("data")
            )
        return frame["result"]

    def before_answer(self, request_id: int) -> list[str]:
        """The types of the events that came before the answer to `request_id`, oldest first,
        reading through to the answer (each event stays to be read after). For a test that an
        answer goes out before the event it caused: the profile's own events, such as
        financial.changed from its own poll, may come at any point."""
        already = len(self._pending)
        self.answer(request_id)
        return [frame["params"]["type"] for frame in list(self._pending)[already:]]

    def frame(self) -> Json:
        frame: Json = self._pending.popleft() if self._pending else self._receive()
        assert frame["jsonrpc"] == "2.0", frame
        return frame

    def _receive(self) -> Json:
        """The next frame off the socket, passing over turn states unless this client reads them."""
        while True:
            frame: Json = self._socket.receive_json()
            if self._turn_states or frame.get("params", {}).get("type") != "turn.state":
                return frame

    def event(self) -> Json:
        """The next frame, which must be an event (a session's, or the profile's, such as
        rolodex.changed); returns its params."""
        frame = self.frame()
        assert frame.get("method") == "event", f"expected an event, got {frame}"
        return frame["params"]

    def session_event(self, session_id: str) -> Json:
        """The next session event, passing profile notifications while preserving its order."""
        event = self.event()
        while "session_id" not in event:
            event = self.event()
        assert event["session_id"] == session_id, event
        return event

    def received(self) -> list[Json]:
        """The params of every event already received and not yet read, oldest first, without
        waiting for more; each is read once."""
        self.call("ping")
        events = [frame["params"] for frame in self._pending]
        self._pending.clear()
        return events

    def submit(self, session_id: str, text: str) -> list[Json]:
        """Send the rep's text and return the run's events, through message.complete."""
        accepted = self.call("prompt.submit", {"session_id": session_id, "text": text})
        assert accepted["status"] == "streaming", accepted
        return self.events_until_complete(session_id=session_id)

    def events_until_complete(self, *, session_id: str | None = None) -> list[Json]:
        """Every event up to and including the next message.complete. Fails at the completion of
        a report turn only a slow Subagent brought (`tests/fakes/report_turns.py`)."""
        events = [self.event()]
        while events[-1]["type"] != "message.complete" or (
            session_id is not None and events[-1].get("session_id") != session_id
        ):
            events.append(self.event())
        if why := report_turns.why_not_wait(events[-1]["session_id"], events[-1]["seq"]):
            raise AssertionError(why)
        return events

    def settle_review_turns(self) -> None:
        """Finish automatic receipt turns before queuing the next scripted reply: every task about
        to run or running, such as one resuming after its card was decided, would take that reply.
        Their buffered completions are consumed even when the task finished before the snapshot.
        Found by status, not its steps' words: those are the rep's and needn't name an approval."""
        reviewing = [
            t for t in self.call("task.list")["tasks"] if t["status"] in {"ready", "running"}
        ]
        deadline = time.monotonic() + HANG_GUARD
        for task in reviewing:
            while self.call("task.list", {"task_id": task["id"]})["tasks"][0]["status"] in {
                "ready",
                "running",
            }:
                assert time.monotonic() < deadline
                time.sleep(0.01)
            self.events_until_complete(session_id=task["session_id"])
        self._pending = deque(
            frame
            for frame in self._pending
            if frame.get("params", {}).get("type") != "message.complete"
        )
