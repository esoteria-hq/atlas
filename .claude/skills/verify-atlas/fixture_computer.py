"""The productivity fixture's cloud computer that sleeps and wakes, drivable without AWS: the real
machine broker (`atlas.machines.broker`) on a Unix socket, as the server runs it, over a pretend
fleet whose machine takes a few seconds to start; the pretend cloud computer (held to the
service's wire, one holder per task) failing to connect while its machine is stopped, as a stopped
EC2 machine does; the driver's `fixture computer sleep|idle|state` (root's sleep, the watch's idle
sleep, and what the broker and the engine say); and three scripted chats whose computerUse Subagent
opens a page on it (features/cloud-computer.md, Sleep, wake and per-task control).

What the real thing does that this doesn't: AWS's own start and stop times, hibernation (the
pretend machine always stops and starts afresh, keeping its tasks' holders as the service's state
files do), the watch's minute-by-minute idle count (`idle` runs one watch with the machine idle
past the grace), snapshots of a real disk, and the live picture (the Screen has none)."""

import asyncio
import json
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import httpx
from card_tour import say  # beside this file, on the script's path

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import ComputerUpdate
from atlas.integrations.machine_broker import MachineBroker
from atlas.machines import socket as broker_socket
from atlas.machines.broker import AWAKE_HOURS_A_MONTH, FOLLOWS, IDLE_AFTER, Broker, Caller
from atlas.machines.records import Records
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.pretend_fleet import PretendFleet
from tests.fakes.side_calls import is_side_call, is_title_call

type Json = dict[str, Any]

# The run's profile, as the broker knows it (on the server, the Linux user `atlas-verify`).
PROFILE = "verify"
ROOT = Caller(profile=None)
# How long the pretend machine takes from start to its service answering: long enough to see
# "Starting…", short enough to drive.
STARTING_FOR = 5.0
# An hour's price the broker says, so the engine admits the work (unpriced, it refuses all of it).
HOUR_USD = 0.05

# The chats that browse, by the words the user types in each, with the page their computerUse
# Subagent opens, its heading and the chat's title in the rail: one page per chat, so each chat's
# task has its own browser. The third is the recipe's new chat for a step's wake from sleep.
BROWSING: dict[str, tuple[str, str, str]] = {
    "Open example.com and tell me its heading": (
        "https://example.com/",
        "Example Domain",
        "Example.com heading",
    ),
    "Open the IANA example domains page and tell me its heading": (
        "https://www.iana.org/help/example-domains",
        "Example Domains",
        "IANA example domains",
    ),
    "Open example.net and tell me its heading": (
        "https://example.net/",
        "Example Domain",
        "Example.net heading",
    ),
}


class BootingFleet(PretendFleet):
    """The pretend fleet, its machine's service answering `starting_for` seconds after a start."""

    def __init__(self, starting_for: float) -> None:
        super().__init__()
        self._starting_for = starting_for

    async def start(self, machine_id: str) -> None:
        await super().start(machine_id)
        asyncio.get_running_loop().call_later(self._starting_for, self.boot, machine_id)

    def boot(self, machine_id: str) -> None:
        # A machine stopped again before it finished starting stays stopped.
        if self.machines[machine_id].state == "pending":
            super().boot(machine_id)
            self.machines[machine_id].idle_for = 0


class SleepingComputer(FakeCloudComputer):
    """The pretend cloud computer, unreachable while `up` says its machine isn't running."""

    def __init__(self, up: Callable[[], bool]) -> None:
        super().__init__()
        self._up = up
        # `fixture computer hold-stops`: a run's Stop (`/tasks/stop`) waits for `release-stops`,
        # a computer slow to answer it; the engine's client gives up after its own 5 s.
        self.stops_held: asyncio.Event | None = None
        self.stops_waiting = 0
        # The tasks whose removal (`/tasks/delete`) waits until released (`hold-cleanup`), and
        # the event each waiting removal waits on.
        self._cleanup_held: set[str] = set()
        self._cleanup_released: asyncio.Event | None = None
        self.cleanup_reached: list[str] = []

    def hold_cleanup(self, task_id: str) -> Json:
        """`fixture hold-cleanup {"task": "<id>"}`: that task's removal waits, as a cloud computer
        slow to answer would, until `release-cleanup` (or the engine stops)."""
        self._cleanup_held.add(task_id)
        return {"holding": f"the cloud computer's removal of task {task_id}"}

    def release_cleanup(self) -> Json:
        reached = list(self.cleanup_reached)
        self._cleanup_held.clear()
        if self._cleanup_released is not None:
            self._cleanup_released.set()
            self._cleanup_released = None
        return {"released": "every held removal", "reached": reached}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not self._up():
            raise httpx.ConnectError("No route to host", request=request)
        if request.url.path == "/tasks/stop" and (held := self.stops_held) is not None:
            self.stops_waiting += 1
            try:
                await held.wait()
            finally:
                self.stops_waiting -= 1
        if request.url.path == "/tasks/delete" and self._cleanup_held:
            task_id = str(json.loads(request.content).get("task_id", ""))
            if task_id in self._cleanup_held:
                self.cleanup_reached.append(task_id)
                self._cleanup_released = self._cleanup_released or asyncio.Event()
                await self._cleanup_released.wait()
        return await super().handle_async_request(request)


class FixtureBroker:
    """The real broker and its socket, on an event loop of their own in a background thread, over
    a `BootingFleet` holding the run profile's one machine, awake to begin with. Root's requests
    (`sleep`, `idle`, `machines`) are asked in-process; every connection to `socket` is the run's
    profile. Its records and socket are in a folder of its own with a short path (macOS refuses a
    socket path over 104 characters), which `close` removes."""

    def __init__(self, *, starting_for: float = STARTING_FOR) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="atlas-broker-", dir="/tmp"))
        self.fleet = BootingFleet(starting_for)
        self.records = Records(self.folder / "machines.json")
        self.broker = Broker(
            self.fleet,
            self.records,
            self.fleet.probe,
            idle=self.fleet,
            computer_hour_usd=HOUR_USD,
        )
        self.socket = self.folder / "broker.sock"
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._loop.run_forever, name="fixture-broker", daemon=True
        )
        self._thread.start()
        self._server: asyncio.Server | None = None
        self._run(self._open())

    async def _open(self) -> None:
        await self.broker.answer(ROOT, {"op": "create", "profile": PROFILE})
        self.fleet.boot(self.machine_id)
        # The kernel names this run's own user, neither root nor a profile's `atlas-<name>`:
        # whoever reaches the fixture's socket is the run's profile.
        broker_socket.caller_named = lambda _user: Caller(profile=PROFILE)
        self._server = await broker_socket.serve_broker(
            self.broker.answer, self.socket, waits=FOLLOWS
        )

    def running(self) -> bool:
        """Whether its thread still runs the broker."""
        return self._thread.is_alive()

    def close(self) -> None:
        """Stop the socket and every request on it (a profile's follow waits for ever), end the
        thread, and remove the folder. Safe to call twice."""
        if self._thread.is_alive():
            self._run(self._shut())
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=30)
            self._loop.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    async def _shut(self) -> None:
        if self._server is not None:
            # Not `wait_closed`: it waits for every open connection, a follow's among them.
            self._server.close()
        here = asyncio.current_task()
        others = [task for task in asyncio.all_tasks() if task is not here]
        for task in others:
            task.cancel()
        await asyncio.gather(*others, return_exceptions=True)

    @property
    def machine_id(self) -> str:
        return next(iter(self.fleet.machines))

    def up(self) -> bool:
        """Whether the machine runs and its service answers."""
        machine = self.fleet.machines[self.machine_id]
        return machine.state == "running" and machine.service_up

    def sleep(self) -> Json:
        """Root's sleep now, as the server's builder stops a Locked profile's machine: the
        profile's follow hears it once the stop went through."""
        return self._run(self.broker.answer(ROOT, {"op": "sleep", "profile": PROFILE}))

    def idle(self) -> Json:
        """The watch's idle sleep: one watch with the machine unused past the grace."""

        async def unused() -> None:
            self.fleet.machines[self.machine_id].idle_for = IDLE_AFTER
            await self.broker.watch()

        if not self.up():
            raise ValueError("The cloud computer isn't awake, so it has no idle sleep to take.")
        self._run(unused())
        return {"asleep": not self.up()}

    def use_the_months_hours(self) -> Json:
        """The machine was awake the month's hours (`AWAKE_HOURS_A_MONTH`), so the broker says
        they are used (`out_of_hours`) and wakes it no more this month, as the server's does."""

        async def awake_all_month() -> None:
            month = time.strftime("%Y-%m", time.gmtime())
            self.records.add_awake(PROFILE, month, AWAKE_HOURS_A_MONTH * 3600)

        self._run(awake_all_month())
        return {"cloud_computer": "out of this month's hours"}

    def machines(self) -> Json:
        """The broker's records, as root lists them."""
        return self._run(self.broker.answer(ROOT, {"op": "list"}))

    def _run[T](self, work: Coroutine[Any, Any, T]) -> T:
        return asyncio.run_coroutine_threadsafe(work, self._loop).result(timeout=30)


class CloudFixture:
    """The fixture's cloud computer: `FixtureBroker`, the pretend service it wakes, the engine's
    client on both (`client`), and what the engine last told each session. `aclose` ends them."""

    def __init__(self, *, starting_for: float = STARTING_FOR) -> None:
        self.broker = FixtureBroker(starting_for=starting_for)
        self.computer = SleepingComputer(self.broker.up)
        self.client = CloudComputer(
            ADDRESS,
            KEY,
            transport=self.computer,
            open_screen=self.computer.screen.open,
            waker=MachineBroker(self.broker.socket),
        )
        self.told: dict[str, Json] = {}
        self.client.listen(self._heard)

    async def aclose(self) -> None:
        """Close the engine's client, then the broker (`FixtureBroker.close`)."""
        try:
            await self.client.aclose()
        finally:
            self.broker.close()

    def _heard(self, session_id: str, update: ComputerUpdate) -> None:
        self.told[session_id] = {
            "state": update.state,
            "lifecycle": update.lifecycle,
            "held_by": update.held_by,
            "task_id": update.task_id,
        }

    def control(self, action: str) -> Json:
        """`fixture computer <action>`: sleep, idle, state, or hold-stops and release-stops (a
        run's Stop answered only once released)."""
        match action:
            case "hold-stops":
                self.computer.stops_held = asyncio.Event()
                return {"holding": "the cloud computer's answer to a run's Stop"}
            case "release-stops":
                if self.computer.stops_held is not None:
                    self.computer.stops_held.set()
                self.computer.stops_held = None
                return {"released": "a run's Stop", "were_waiting": self.computer.stops_waiting}
            case "sleep":
                return {**self.broker.sleep(), **self.state()}
            case "idle":
                return {**self.broker.idle(), **self.state()}
            case "state":
                return self.state()
            case _:
                raise ValueError(
                    "Choose fixture computer sleep, idle, state, hold-stops or release-stops."
                )

    def state(self) -> Json:
        """The broker's records of the machine, the pretend machine itself, and what the engine
        last told each session (its stage, and who holds the task the session is on)."""
        [record] = self.broker.machines()["machines"]
        machine = self.broker.fleet.machines[self.broker.machine_id]
        return {
            "broker": record,
            "machine": {
                "state": machine.state,
                "answering": machine.service_up,
                "starts": len(self.broker.fleet.started),
                "stops": len(self.broker.fleet.slept),
            },
            "engine": {"starts_seen": self.client.wake_recovery.starts, "told": self.told},
        }


def browsing_chats(model: FakeOpenAI, computer: FakeCloudComputer) -> None:
    """Script each `BROWSING` chat, every time the user writes in it: the chat hands the page to a
    computerUse Subagent, which opens it on the cloud computer and reports; then the chat says the
    heading. Each chat is matched by the words it was started with, so it browses again on every
    later message, and has its own title, so the rail tells the two apart."""
    for words, (url, heading, title) in BROWSING.items():
        computer.page(url, title=heading, snapshot=f"[1]<h1>{heading}</h1>")
        model.fallback_reply(json.dumps({"title": title}), when=_titling(words))
        assignment = f"Open {url} and read its main heading."
        start = {
            "subagent_type": "computerUse",
            "description": "Open the page",
            "prompt": assignment,
            "run_in_background": False,
        }
        model.fallback_reply(ToolCall("Task", start), when=_chat(words, answered=False))
        model.fallback_reply(
            say(f"Its heading is “{heading}”.", end_turn=True), when=_chat(words, answered=True)
        )
        model.fallback_reply(ToolCall("OpenUrl", {"url": url}), when=_helper(assignment, False))
        model.fallback_reply(
            f"Status: done. The heading is {heading}.", when=_helper(assignment, True)
        )


def _titling(words: str) -> Callable[[Json], bool]:
    """The title call of the chat started with `words`."""
    return lambda body: is_title_call(body) and words in json.dumps(body, ensure_ascii=False)


def _chat(words: str, *, answered: bool) -> Callable[[Json], bool]:
    """The chat started with `words`: its turn's first call (`answered` False), or its call once
    the Subagent answered."""
    return lambda body: not in_computer_use(body) and _turn(body, words, answered=answered)


def _helper(assignment: str, answered: bool) -> Callable[[Json], bool]:
    """The computerUse Subagent given `assignment`: its first call, or its call once the page
    opened."""
    return lambda body: in_computer_use(body) and _turn(body, assignment, answered=answered)


def _turn(body: Json, words: str, *, answered: bool) -> bool:
    """A run's call whose input holds `words`, its last item a tool's answer (`answered`) or the
    user's message."""
    if is_side_call(body) or words not in json.dumps(body.get("input"), ensure_ascii=False):
        return False
    said = conversation(body)
    return bool(said) and (said[-1].get("type") == "function_call_output") == answered
