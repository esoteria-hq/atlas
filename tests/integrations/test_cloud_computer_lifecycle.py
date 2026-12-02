"""The cloud computer's lifecycle as the user sees it is one declared set
(`atlas.computer_lifecycle`), the stage the machine broker last said, and every session the
engine told about the cloud computer hears each change, not only the one that woke it, as Grok
Bot pushes its computer's state to every window
(.scratch/state-machines/issues/14-cloud-computer-state.md)."""

import asyncio
import logging
from pathlib import Path
from typing import Any, get_args

import httpx
import pytest

from atlas.api.computer_updates import computer_update
from atlas.api.contracts.computer import ComputerLifecycle as WireLifecycle
from atlas.computer_lifecycle import WAKING, ComputerLifecycle, PresenceAnswer
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import ComputerUpdate
from atlas.integrations.machine_broker import Decided, MachineBroker, Waking
from atlas.machines.broker import Broker, Caller
from atlas.machines.records import Records
from tests.fakes.fake_machine_broker import FakeMachineBroker
from tests.fakes.pretend_fleet import PretendFleet
from tests.machines.test_hibernation import HibernationPeer
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

STAGES: tuple[ComputerLifecycle, ...] = get_args(ComputerLifecycle.__value__)


def test_the_wire_names_the_declared_lifecycle() -> None:
    assert WireLifecycle.__value__ is ComputerLifecycle
    assert set(STAGES) == {
        "sleeping",
        "starting",
        "recovering",
        "updating",
        "ready",
        "out_of_hours",
        "unavailable",
    }


def heard_by(heard: list[tuple[str, ComputerUpdate]], session: str) -> list[ComputerUpdate]:
    return [update for told, update in heard if told == session]


@pytest.mark.parametrize("stage", STAGES)
async def test_each_stage_the_broker_says_reaches_every_session_told_before(
    stage: ComputerLifecycle,
) -> None:
    broker = FakeMachineBroker()
    broker.state = Waking(stage, "The broker's words.")
    heard: list[tuple[str, ComputerUpdate]] = []
    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
        waker=broker,
    )
    computer.listen(lambda session, update: heard.append((session, update)))
    # Another chat used the cloud computer before, on a page of its own.
    computer.updates.tell("other-chat", ComputerUpdate("ready", "Acme", "https://acme.test"))
    try:
        await computer.wake_recovery.status("chat")
    finally:
        await computer.aclose()

    for session in ("chat", "other-chat"):
        told = computer_update(heard_by(heard, session)[-1])
        assert told.lifecycle == stage, session
    if stage != "ready":
        assert computer_update(heard_by(heard, "other-chat")[-1]).state == stage
    else:
        assert len(heard_by(heard, "other-chat")) == 1, "nothing changed for the other chat"


class BrokerAtHand(MachineBroker):
    """The server's machine broker, answered in-process for the profile `alice`, keeping each
    stage it answers."""

    def __init__(self, broker: Broker) -> None:
        super().__init__(Path("unused.sock"))
        self._broker = broker
        self.said: list[str] = []

    async def _ask(self, request: dict[str, Any]) -> dict[str, Any]:
        answer = await self._broker.answer(Caller("alice"), request)
        self.said.append(str(answer.get("state")))
        return answer


@pytest.mark.parametrize("phase", ["reconciling", "updating"])
async def test_the_lifecycle_shown_follows_the_broker_and_the_cloud_computer_as_it_wakes(
    tmp_path: Path, phase: str
) -> None:
    fleet = HibernationPeer()
    broker = Broker(fleet, Records(tmp_path / "records.json"), fleet.probe, idle=fleet)
    await broker.answer(Caller(None), {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    fleet.machines["i-0001"].idle_for = 300
    await broker.watch()
    at_hand = BrokerAtHand(broker)

    def cloud_computer(request: httpx.Request) -> httpx.Response:
        # Recovery: the cloud computer checked its tasks and is awake.
        return httpx.Response(200, json={"operation_id": fleet.identity, "phase": "awake"})

    waits: list[float] = []

    async def wait(seconds: float) -> None:
        # Between the engine's asks the machine moves on: it boots back from sleep into the
        # recovery phase, then finishes it.
        waits.append(seconds)
        if len(waits) == 1:
            fleet.phase = phase
            fleet.boot("i-0001")
        else:
            fleet.phase = "awake"
            fleet.machines["i-0001"].sleeping = False

    heard: list[tuple[str, ComputerUpdate]] = []
    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(cloud_computer),
        waker=at_hand,
        wait=wait,
    )

    def no_tasks(task_ids: list[str]) -> list[dict[str, object]]:
        # The machine had none: its recovery reports itself awake before asking.
        return []

    computer.recovery_authority = no_tasks
    computer.listen(lambda session, update: heard.append((session, update)))
    try:
        await computer.wake_recovery.status("other-chat")
        await computer.wake_recovery.awake("chat")
    finally:
        await computer.aclose()

    shown = [computer_update(u).lifecycle for u in heard_by(heard, "other-chat")]
    assert shown[0] == "sleeping"
    assert dict.fromkeys(shown) == dict.fromkeys(at_hand.said)
    assert shown[-1] == "ready"
    assert ("updating" if phase == "updating" else "recovering") in shown


async def test_a_sleep_the_broker_decides_itself_reaches_every_session_told_before(
    tmp_path: Path,
) -> None:
    """The broker's watch puts an idle cloud computer to sleep with no engine asking; every window
    that was told Ready hears Sleeping as it happens, not at its next status read, as Grok Bot's
    server pushes its computer's run state (~/code/grok-re/static/wire-schema.txt:6838-6846) on
    the live state it streams to every window (wire-schema.txt:6629-6646). A step's wake right
    after starts it again."""
    fleet = PretendFleet()
    broker = Broker(fleet, Records(tmp_path / "records.json"), fleet.probe, idle=fleet)
    await broker.answer(Caller(None), {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")

    async def wait(seconds: float) -> None:
        # Between a wake's asks, the machine it started finishes booting.
        fleet.boot("i-0001")

    heard: list[tuple[str, ComputerUpdate]] = []
    other_told_asleep = asyncio.Event()

    def listen(session: str, update: ComputerUpdate) -> None:
        heard.append((session, update))
        if session == "other-chat" and update.lifecycle == "sleeping":
            other_told_asleep.set()

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
        waker=BrokerAtHand(broker),
        wait=wait,
    )
    computer.listen(listen)
    # The engine follows the broker from its start (its own work's loop).
    following = asyncio.create_task(computer.follow_broker())
    await asyncio.sleep(0)
    try:
        await computer.wake_recovery.awake("chat")
        computer.updates.tell("chat", ComputerUpdate("ready", "Acme", "https://acme.test"))
        computer.updates.tell("other-chat", ComputerUpdate("ready", "Beta", "https://beta.test"))

        fleet.machines["i-0001"].idle_for = 300
        await broker.watch()
        await asyncio.wait_for(other_told_asleep.wait(), HANG_GUARD)
        asleep = {s: computer_update(heard_by(heard, s)[-1]) for s in ("chat", "other-chat")}

        # The user's next step needs the computer: it wakes again from sleep.
        await computer.wake_recovery.awake("chat")
    finally:
        following.cancel()
        await asyncio.gather(following, return_exceptions=True)
        await computer.aclose()

    assert fleet.slept == ["i-0001"]
    for session in ("chat", "other-chat"):
        assert (asleep[session].state, asleep[session].lifecycle) == ("sleeping", "sleeping")
    shown = [computer_update(u).lifecycle for u in heard_by(heard, "other-chat")]
    assert shown == ["ready", "sleeping", "starting", "ready"]
    assert fleet.started == ["i-0001"]
    assert computer.wake_recovery.starts == 1


class FollowsScripted(FakeMachineBroker):
    """A broker whose follows answer `script` in order (a stage it decided, or a line that
    breaks), keeping the stamp each ask names; then none answers."""

    def __init__(self, *script: Decided | Exception) -> None:
        super().__init__()
        self._script = list(script)
        self.named: list[str] = []
        self.done = asyncio.Event()

    async def follow(self, seen: str) -> Decided:
        self.named.append(seen)
        if not self._script:
            self.done.set()
            await asyncio.Event().wait()
        step = self._script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


async def test_the_engine_names_the_last_stage_it_heard_and_says_a_broken_line_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Each follow names the stamp of the last stage heard, so the broker answers one decided
    between asks at once. An older broker refusing `follow`, or one restarting, is logged once
    each time the line breaks, then dialled again quietly."""
    refused = ValueError("A profile may only wake its own cloud computer.")
    broker = FollowsScripted(
        refused, refused, refused, Decided(Waking("sleeping"), "boot-1"), OSError(), OSError()
    )
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
        waker=broker,
        wait=wait,
    )
    following = asyncio.create_task(computer.follow_broker())
    try:
        with caplog.at_level(logging.DEBUG, logger="atlas.integrations.cloud_computer_wake"):
            await asyncio.wait_for(broker.done.wait(), HANG_GUARD)
    finally:
        following.cancel()
        await asyncio.gather(following, return_exceptions=True)
        await computer.aclose()

    assert broker.named == ["", "", "", "", "boot-1", "boot-1", "boot-1"]
    assert waits == [1.0, 2.0, 4.0, 1.0, 2.0]
    warned = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warned) == 2, [r.getMessage() for r in warned]


async def idle_asleep(tmp_path: Path) -> tuple[PretendFleet, Broker]:
    """The server's broker over a machine its watch put to sleep idle: the service held the sleep
    first, and keeps that hold on its disk, so the machine boots again still holding it until a
    wake releases it."""
    fleet = PretendFleet()
    broker = Broker(fleet, Records(tmp_path / "records.json"), fleet.probe, idle=fleet)
    await broker.answer(Caller(None), {"op": "create", "profile": "alice"})
    fleet.boot("i-0001")
    fleet.machines["i-0001"].idle_for = 300
    await broker.watch()
    assert fleet.slept == ["i-0001"]
    return fleet, broker


async def test_an_early_wake_from_an_idle_sleep_follows_its_start_to_ready(
    tmp_path: Path,
) -> None:
    """The user types in a chat whose cloud computer slept idle: the early wake starts it, and the
    chat hears Starting, then Ready once it has booted, never Sleeping while it runs. The
    broker's status read of the booted machine says sleeping until a wake releases its hold, and
    this wake set the start off (run 2026-11-11-06-24-04-20, ticket 22)."""
    fleet, broker = await idle_asleep(tmp_path)

    async def wait(seconds: float) -> None:
        # Between the early wake's asks, the machine it started finishes booting.
        fleet.boot("i-0001")

    heard: list[tuple[str, ComputerUpdate]] = []
    ended = asyncio.Event()

    def listen(session: str, update: ComputerUpdate) -> None:
        heard.append((session, update))
        if update.state not in WAKING:
            ended.set()

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
        waker=BrokerAtHand(broker),
        wait=wait,
    )
    computer.listen(listen)
    try:
        answer = await computer.wake_recovery.present("typing", session_id="chat")
        await asyncio.wait_for(ended.wait(), HANG_GUARD)
    finally:
        await computer.aclose()

    assert answer == PresenceAnswer("woken", "starting")
    assert [u.lifecycle for u in heard_by(heard, "chat")] == ["starting", "ready"]
    assert fleet.started == ["i-0001"]
    assert not fleet.machines["i-0001"].sleeping, "the service let go of its hold"


async def test_a_status_read_while_a_step_wakes_it_from_an_idle_sleep_says_the_start(
    tmp_path: Path,
) -> None:
    """The Screen opens on another chat while a step wakes the cloud computer from an idle sleep,
    after the machine has booted and before the wake's next ask releases its hold: that chat
    hears the start's stage, not Sleeping, and neither chat ever goes back to Sleeping."""
    fleet, broker = await idle_asleep(tmp_path)
    opened: list[str] = []

    async def wait(seconds: float) -> None:
        fleet.boot("i-0001")
        if not opened:
            opened.append("screen-chat")
            await computer.wake_recovery.status("screen-chat")

    heard: list[tuple[str, ComputerUpdate]] = []
    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
        waker=BrokerAtHand(broker),
        wait=wait,
    )
    computer.listen(lambda session, update: heard.append((session, update)))
    try:
        await computer.wake_recovery.awake("chat")
    finally:
        await computer.aclose()

    assert opened == ["screen-chat"]
    assert [u.lifecycle for u in heard_by(heard, "chat")] == ["starting", "ready"]
    assert [u.lifecycle for u in heard_by(heard, "screen-chat")] == ["starting", "ready"]
    assert fleet.started == ["i-0001"]
