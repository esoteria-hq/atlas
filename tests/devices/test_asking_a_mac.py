"""An ask goes to the Mac the user used last, and an action to the next only when it never reached
that one: a Mac that took it and went quiet may have done it (.scratch/one-send-one-key/issues/05).
A read goes on to the next awake Mac."""

import asyncio
from contextlib import closing
from typing import cast

import pytest
from fastapi import WebSocket

from atlas.api.device_ws import (
    _SocketLine,  # pyright: ignore[reportPrivateUsage] - the engine's end of a Device's line, given a socket whose send fails
)
from atlas.devices.devices import Devices, JsonObject, Line, LineLost, NotAnswered
from atlas.store.db import connect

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
        # The user said it didn't go through, and Atlas asks for the draft again.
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
        # One slow read sends it on to the Work MacBook and leaves the Home iMac quiet.
        await devices.ask("apple_mail", "mail.search", {}, within_s=0.05, changes=False)
        home.answers = True
        # The user sits at the Home iMac again.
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
    """A Device's socket whose send fails, as one that drops while its frame drains does: the
    frame may already have gone out."""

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
