"""An ask goes to the Mac the user used last, and an action to the next only when it never reached
that one."""

import asyncio
import json
from contextlib import closing
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import WebSocket

from atlas.api.device_ws import (
    _SocketLine,  # pyright: ignore[reportPrivateUsage] - the engine's end of a Device's line, given a socket whose send fails
)
from atlas.devices.devices import (
    LINE_CHANGED,
    PRESS_REPLACED,
    Devices,
    JsonObject,
    Line,
    LineLost,
    NotAnswered,
    PressWindow,
    Refused,
)
from atlas.store.db import connect
from atlas.tools import mac_apps

pytestmark = pytest.mark.anyio


class _Line:
    def __init__(self, *, reached: bool = True, answers: bool = False) -> None:
        self.reached = reached
        self.answers = answers
        self.asked: list[str] = []

    async def ask(self, method: str, params: JsonObject) -> JsonObject:
        if not self.reached:
            raise LineLost(reached=False)
        self.asked.append(method)
        if self.answers:
            return {"saved": True}
        await asyncio.Event().wait()
        raise AssertionError("never answered")


def _two_macs(devices: Devices, used_last: Line, other: Line) -> None:
    devices.attach(
        "work", name="Work MacBook", platform="macos", connectors=["apple_mail"], line=other
    )
    devices.attach(
        "home", name="Home iMac", platform="macos", connectors=["apple_mail"], line=used_last
    )


async def test_a_mac_that_took_the_ask_and_never_answered_isnt_followed_by_another() -> None:
    quiet, other = _Line(), _Line(answers=True)
    with closing(connect()) as database:
        devices = Devices(database)
        _two_macs(devices, quiet, other)
        with pytest.raises(NotAnswered) as unanswered:
            await devices.ask("apple_mail", "mail.draft", {}, within_s=0.05)

    assert unanswered.value.asked
    assert (quiet.asked, other.asked) == (["mail.draft"], [])


async def test_a_mac_the_ask_never_reached_hands_it_to_the_next() -> None:
    gone, other = _Line(reached=False), _Line(answers=True)
    with closing(connect()) as database:
        devices = Devices(database)
        _two_macs(devices, gone, other)
        answered = await devices.ask("apple_mail", "mail.draft", {}, within_s=5)

    assert answered.device_name == "Work MacBook"
    assert other.asked == ["mail.draft"]


async def test_a_draft_asked_again_after_the_mac_used_last_went_quiet_goes_to_the_other() -> None:
    quiet, other = _Line(), _Line(answers=True)
    with closing(connect()) as database:
        devices = Devices(database)
        _two_macs(devices, quiet, other)
        with pytest.raises(NotAnswered) as unanswered:
            await devices.ask("apple_mail", "mail.draft", {}, within_s=0.05)
        answered = await devices.ask("apple_mail", "mail.draft", {}, within_s=5)

    assert "Work MacBook" in str(unanswered.value)
    assert answered.device_name == "Work MacBook"
    assert (quiet.asked, other.asked) == (["mail.draft"], ["mail.draft"])


async def test_a_mac_that_went_quiet_is_first_again_once_it_answers() -> None:
    home, work = _Line(), _Line(answers=True)
    with closing(connect()) as database:
        devices = Devices(database)
        _two_macs(devices, home, work)
        with pytest.raises(NotAnswered):
            await devices.ask("apple_mail", "mail.draft", {}, within_s=0.05)
        home.answers = True
        await devices.ask("apple_mail", "mail.search", {}, within_s=5, device_id="home")
        answered = await devices.ask("apple_mail", "mail.draft", {}, within_s=5)

    assert answered.device_name == "Home iMac"


async def test_a_mac_that_went_quiet_is_first_again_once_the_user_uses_it() -> None:
    home, work = _Line(), _Line(answers=True)
    with closing(connect()) as database:
        devices = Devices(database)
        _two_macs(devices, home, work)
        await devices.ask("apple_mail", "mail.search", {}, within_s=0.05, changes=False)
        home.answers = True
        devices.active(next(d for d in devices.switched_on("apple_mail") if d.name == "Home iMac"))
        answered = await devices.ask("apple_mail", "mail.draft", {}, within_s=5)

    assert answered.device_name == "Home iMac"
    assert (home.asked, work.asked) == (["mail.search", "mail.draft"], ["mail.search"])


async def test_a_mac_that_went_quiet_is_back_in_its_place_once_it_redials() -> None:
    home, work = _Line(), _Line(answers=True)
    with closing(connect()) as database:
        devices = Devices(database)
        _two_macs(devices, home, work)
        with pytest.raises(NotAnswered):
            await devices.ask("apple_mail", "mail.draft", {}, within_s=0.05)
        redialed = _Line(answers=True)
        devices.attach(
            "home", name="Home iMac", platform="macos", connectors=["apple_mail"], line=redialed
        )
        answered = await devices.ask("apple_mail", "mail.draft", {}, within_s=5)

    assert answered.device_name == "Home iMac"
    assert (redialed.asked, work.asked) == (["mail.draft"], [])


async def test_a_read_goes_on_to_the_next_mac_when_the_first_goes_quiet() -> None:
    quiet, other = _Line(), _Line(answers=True)
    with closing(connect()) as database:
        devices = Devices(database)
        _two_macs(devices, quiet, other)
        answered = await devices.ask("apple_mail", "mail.search", {}, within_s=0.05, changes=False)

    assert answered.device_name == "Work MacBook"
    assert (quiet.asked, other.asked) == (["mail.search"], ["mail.search"])


class _FailingSocket:
    async def send_text(self, data: str) -> None:
        raise OSError("connection reset")


async def test_a_draft_whose_send_failed_may_have_gone_out_so_no_other_mac_is_asked() -> None:
    other = _Line(answers=True)
    dropped = _SocketLine(cast(WebSocket, _FailingSocket()))
    draft = {
        "reply_to": None,
        "to": ["sam@acme.com"],
        "cc": [],
        "subject": "Acme renewal",
        "body": "Thursday works.",
        "sender": None,
    }
    with closing(connect()) as database:
        devices = Devices(database)
        _two_macs(devices, dropped, other)
        with pytest.raises(NotAnswered) as unanswered:
            await devices.ask("apple_mail", "mail.draft", draft, within_s=5)

    assert unanswered.value.asked
    assert other.asked == []


class _RecordingSocket:
    def __init__(self, *, hold_cancel: bool = False) -> None:
        self.sent: list[JsonObject] = []
        self.asked = asyncio.Event()
        self.cancel_started = asyncio.Event()
        self.release_cancel = asyncio.Event()
        self._hold_cancel = hold_cancel

    async def send_text(self, data: str) -> None:
        frame: JsonObject = json.loads(data)
        self.sent.append(frame)
        if frame.get("type") == "ask":
            self.asked.set()
        elif frame.get("type") == "cancel" and self._hold_cancel:
            self.cancel_started.set()
            await self.release_cancel.wait()


async def test_cancelling_the_task_awaiting_devices_ask_sends_cancel_and_propagates() -> None:
    socket = _RecordingSocket()
    line = _SocketLine(cast(WebSocket, socket))
    with closing(connect()) as database:
        devices = Devices(database)
        devices.attach(
            "home", name="Home iMac", platform="macos", connectors=["apple_notes"], line=line
        )
        asking = asyncio.create_task(
            devices.ask("apple_notes", "notes.search", {"query": "Acme", "limit": 20}, within_s=5)
        )
        await socket.asked.wait()
        asking.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asking

    assert [frame["type"] for frame in socket.sent] == ["ask", "cancel"]
    assert socket.sent[1]["id"] == socket.sent[0]["id"]


async def test_outer_cancellation_during_device_cancel_propagates_instead_of_stopped() -> None:
    socket = _RecordingSocket(hold_cancel=True)
    line = _SocketLine(cast(WebSocket, socket))
    stopped = asyncio.Event()
    with closing(connect()) as database:
        devices = Devices(database)
        devices.attach(
            "home", name="Home iMac", platform="macos", connectors=["apple_notes"], line=line
        )
        asking = asyncio.create_task(
            devices.ask(
                "apple_notes",
                "notes.search",
                {"query": "Acme", "limit": 20},
                within_s=5,
                stopped=stopped,
            )
        )
        try:
            await socket.asked.wait()
            stopped.set()
            await socket.cancel_started.wait()
            asking.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asking
        finally:
            socket.release_cancel.set()
            await asyncio.sleep(0)

    assert [frame["type"] for frame in socket.sent] == ["ask", "cancel"]
    assert socket.sent[1]["id"] == socket.sent[0]["id"]


_CLICK: JsonObject = {
    "pid": 412,
    "expected_bundle_id": "invalid.atlas.test",
    "window": 17,
    "front_only": True,
    "element": 6,
    "snapshot": "before",
}


@pytest.mark.parametrize("method", ["apps.scroll", "apps.click"])
@pytest.mark.parametrize("queued", [False, True], ids=["already-stopped", "stop-before-send"])
async def test_stop_before_dispatch_sends_no_app_input(method: str, queued: bool) -> None:
    socket = _RecordingSocket()
    line = _SocketLine(cast(WebSocket, socket))
    stopped = asyncio.Event()
    params = {**_CLICK, "direction": "down", "amount": 3} if method == "apps.scroll" else _CLICK
    with closing(connect()) as database:
        devices = Devices(database)
        devices.attach("here", name="Mac", platform="macos", connectors=["mac_apps"], line=line)
        if queued:
            # The tool checked the press. Stop runs before the separate task that writes the ask.
            asyncio.get_running_loop().call_soon(stopped.set)
        else:
            stopped.set()
        with pytest.raises(NotAnswered) as error:
            await devices.ask(
                "mac_apps", method, params, within_s=5, device_id="here", stopped=stopped
            )

    assert socket.sent == []
    assert error.value.stopped and not error.value.asked


async def test_stop_after_dispatch_cancels_the_click_without_replaying_it() -> None:
    socket = _RecordingSocket()
    line = _SocketLine(cast(WebSocket, socket))
    other = _Line(answers=True)
    stopped = asyncio.Event()
    with closing(connect()) as database:
        devices = Devices(database)
        devices.attach("other", name="Other", platform="macos", connectors=["mac_apps"], line=other)
        devices.attach("here", name="Mac", platform="macos", connectors=["mac_apps"], line=line)
        asking = asyncio.create_task(
            devices.ask("mac_apps", "apps.click", _CLICK, within_s=5, stopped=stopped)
        )
        await socket.asked.wait()
        stopped.set()
        with pytest.raises(NotAnswered) as error:
            await asking

    assert error.value.stopped and error.value.asked
    assert [frame["type"] for frame in socket.sent] == ["ask", "cancel"]
    assert socket.sent[0]["id"] == socket.sent[1]["id"]
    assert not other.asked


async def test_a_received_click_result_still_wins_a_simultaneous_stop() -> None:
    stopped = asyncio.Event()

    class Replying:
        async def ask(self, method: str, params: JsonObject) -> JsonObject:
            stopped.set()
            return {"via": "ax_press"}

    with closing(connect()) as database:
        devices = Devices(database)
        devices.attach(
            "here", name="Mac", platform="macos", connectors=["mac_apps"], line=Replying()
        )
        reply = await devices.ask("mac_apps", "apps.click", _CLICK, within_s=5, stopped=stopped)

    assert reply.result == {"via": "ax_press"}


def _bind(devices: Devices, task: str, device: str, told: list[tuple[str, str]]) -> None:
    def lost(gone: str, _now: float, why: str) -> None:
        told.append((gone, why))

    window = PressWindow((7, 8, "org.example.paper", "Paper", "List"), lost)
    devices.bind_press(
        task, device_id=device, signed_in_as=None, blocked_apps=("vault",), window=window
    )


async def test_a_press_holds_the_very_line_it_was_made_on() -> None:
    told: list[tuple[str, str]] = []
    with closing(connect()) as database:
        devices = Devices(database)
        _two_macs(devices, _Line(), _Line())
        _bind(devices, "at-home", "home", told)
        _bind(devices, "at-work", "work", told)
        assert devices.compose_window("at-home") and devices.compose_window("at-work")
        assert not devices.compose_device("at-home", app="Vault")
        # The same Mac, back on another line.
        devices.attach("home", name="Home iMac", platform="macos", connectors=[], line=_Line())
        assert devices.compose_device("at-home") is None and told == [("at-home", LINE_CHANGED)]
        assert devices.compose_device("at-work")
        _bind(devices, "again", "work", told)
        assert devices.compose_device("at-work") is None and devices.compose_device("again")
        assert told[1:] == [("at-work", PRESS_REPLACED)]


@pytest.mark.parametrize("named", [True, False])
async def test_a_window_that_changed_hands_is_refused_as_the_ask_goes_out(
    monkeypatch: pytest.MonkeyPatch, named: bool
) -> None:
    device = SimpleNamespace(connectors={"mac_apps"})
    identity = (7, 8, "org.example.paper", "Paper", "List")

    def compose_window(_task: str) -> tuple[int, int, str, str, str]:
        return identity

    def desktop(_context: object) -> object:
        return device

    def still_allowed(_context: object, _pid: int) -> bool:
        return True

    holder = SimpleNamespace(compose_window=compose_window)
    context: Any = SimpleNamespace(
        run_state=SimpleNamespace(task=SimpleNamespace(id="press")),
        services=SimpleNamespace(devices=holder),
    )
    monkeypatch.setattr(mac_apps.compose_control, "desktop", desktop)
    monkeypatch.setattr(mac_apps, "still_allowed", still_allowed)
    params: JsonObject = {"pid": 7, "window": 8, "expected_bundle_id": "org.example.paper"}
    if named:
        params["front_only"] = True
    dispatch = mac_apps._before_dispatch(  # pyright: ignore[reportPrivateUsage] - the rule itself is what is tested
        context, cast(Any, device), "ReadComputerAppState", params
    )
    dispatch()
    identity = (7, 9, "org.example.paper", "Paper", "List")
    if named:
        with pytest.raises(Refused) as refused:
            dispatch()
        assert refused.value.code == "access_revoked"
    else:
        dispatch()
