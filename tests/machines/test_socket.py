"""The broker's socket: the kernel says who is asking; root and a profile's own Linux user are
answered, anyone else is refused. The profile side (`atlas.integrations.machine_broker`) speaks
to it."""

import asyncio
import json
import os
from pathlib import Path

import pytest

from atlas.integrations.machine_broker import MachineBroker, Waking
from atlas.machines.broker import Broker, Caller
from atlas.machines.records import Records
from atlas.machines.socket import caller_named, serve_broker
from tests.fakes.pretend_fleet import PretendFleet
from tests.fakes.unix_server import short_dir
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio


def test_callers_are_known_by_their_linux_user() -> None:
    assert caller_named("root") == Caller(profile=None)
    assert caller_named("atlas-alice") == Caller(profile="alice")
    assert caller_named("caddy") is None
    assert caller_named("atlas-") is None
    # The gateway's own user is named like a profile and isn't one.
    assert caller_named("atlas-gateway") is None


@pytest.mark.skipif(os.geteuid() == 0, reason="root is answered")
async def test_someone_neither_root_nor_a_profile_is_refused(tmp_path: Path) -> None:
    fleet = PretendFleet()
    broker = Broker(fleet, Records(tmp_path / "m.json"), fleet.probe)
    with short_dir() as directory:
        socket = directory / "broker.sock"
        server = await serve_broker(broker.answer, socket)
        try:
            open_to_all = socket.stat().st_mode & 0o777
            waking = await MachineBroker(socket).wake()
        finally:
            server.close()
            await server.wait_closed()

    assert open_to_all == 0o666  # anyone may ask; the kernel says who did
    assert waking == Waking(
        "unavailable", "Only root and Atlas's profiles may use the machine broker."
    )


async def test_a_profile_hears_its_cloud_computer_cant_wake_when_the_broker_is_down() -> None:
    with short_dir() as directory:
        waking = await MachineBroker(directory / "missing.sock").wake()

    assert waking == Waking(
        "unavailable",
        "Atlas's cloud computer can't be woken right now. Try again in a few minutes.",
    )


async def test_a_wake_names_why_on_the_socket_and_a_steps_own_wake_names_nothing() -> None:
    asked: list[dict[str, object]] = []

    async def respond(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        asked.append(json.loads(await reader.readline()))
        writer.write(b'{"state": "starting"}\n')
        await writer.drain()
        writer.close()

    with short_dir() as directory:
        server = await asyncio.start_unix_server(respond, path=directory / "broker.sock")
        async with server:
            broker = MachineBroker(directory / "broker.sock")
            await broker.wake("a link in the request")
            await broker.wake()

    assert asked == [{"op": "wake", "reason": "a link in the request"}, {"op": "wake"}]


@pytest.mark.parametrize("failure", [RuntimeError("AWS refused"), ValueError("AWS refused")])
async def test_an_answer_that_fails_is_still_answered_with_why(
    failure: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    """profilectl reads one JSON line back; an AWS error (botocore's ClientError) or a refusal
    raised as ValueError must reach it as an error, not as nothing."""

    def root(user: str) -> Caller:
        return Caller(profile=None)

    monkeypatch.setattr("atlas.machines.socket.caller_named", root)

    async def answer(caller: Caller, request: dict[str, object]) -> dict[str, object]:
        raise failure

    with short_dir() as directory:
        path = directory / "broker.sock"
        server = await serve_broker(answer, path)
        try:
            reader, writer = await asyncio.open_unix_connection(path)
            writer.write(b'{"op": "delete", "profile": "alice"}\n')
            await writer.drain()
            reply = await reader.readline()
            writer.close()
        finally:
            server.close()
            await server.wait_closed()

    assert json.loads(reply) == {"error": "AWS refused"}


async def test_a_follow_whose_asker_hangs_up_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    """A follow waits for news as long as it takes; an engine that restarts or is deployed hangs
    up, and the broker stops waiting for it, holding nothing open."""

    def alice(user: str) -> Caller:
        return Caller(profile="alice")

    monkeypatch.setattr("atlas.machines.socket.caller_named", alice)
    asked = asyncio.Event()
    dropped = asyncio.Event()

    async def answer(caller: Caller, request: dict[str, object]) -> dict[str, object]:
        asked.set()
        try:
            await asyncio.Event().wait()  # no news, ever
        except asyncio.CancelledError:
            dropped.set()
            raise
        return {}

    with short_dir() as directory:
        path = directory / "broker.sock"
        server = await serve_broker(answer, path, waits={"follow"})
        try:
            _, writer = await asyncio.open_unix_connection(path)
            writer.write(b'{"op": "follow", "seen": ""}\n')
            await writer.drain()
            await asyncio.wait_for(asked.wait(), HANG_GUARD)
            writer.close()
            await asyncio.wait_for(dropped.wait(), HANG_GUARD)
        finally:
            server.close()
            await server.wait_closed()

    assert dropped.is_set()
