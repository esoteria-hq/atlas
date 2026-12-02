"""The outbound watchdog: it tells systemd the engine is alive while it can reach out through the
providers' shared client, keeps telling it through a short failure or an outage the whole server
shares, and once only this process has failed past its grace writes every stack to the journal,
names how long, and has systemd restart it
(docs/adr/2026-11-25-an-atlas-that-cant-reach-out-restarts.md)."""

import asyncio
import logging
import socket
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import pytest
import yaml

from atlas import paths
from atlas.integrations import outbound_watchdog
from atlas.integrations.outbound_watchdog import (
    OutboundCheck,
    OutboundWatchdog,
    SystemdWatchdog,
    outbound_check,
    systemd_watchdog,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_systemd import FakeSystemd

pytestmark = pytest.mark.anyio

SETTINGS = OutboundCheck(every=60, gives_up_after=300, outage_gives_up_after=7200)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Outbound:
    """Whether the shared client and a fresh connection reach the address, as a test sets them."""

    def __init__(self) -> None:
        self.shared_fails: str | None = None
        self.fresh_fails: str | None = None

    async def shared(self) -> str | None:
        return self.shared_fails

    async def fresh(self) -> str | None:
        return self.fresh_fails


class Watched:
    def __init__(
        self, settings: OutboundCheck = SETTINGS, jitter: Callable[[], float] = lambda: 0.0
    ) -> None:
        self.clock = MovableClock(datetime(2026, 11, 22, 17, 3, tzinfo=UTC))
        self.systemd = FakeSystemd()
        self.outbound = Outbound()
        self.dumps = 0
        self.watchdog = OutboundWatchdog(
            self.systemd,
            self.clock,
            shared=self.outbound.shared,
            fresh=self.outbound.fresh,
            settings=settings,
            dump=self._dump,
            jitter=jitter,
        )

    def _dump(self) -> None:
        self.dumps += 1

    async def checks_for(self, seconds: float) -> None:
        """A check now, then one every `every` seconds, `seconds` on from the first."""
        start = self.clock()
        while True:
            await self.watchdog.check()
            moved = self.clock() + timedelta(seconds=SETTINGS.every)
            if (moved - start).total_seconds() > seconds:
                return
            self.clock.now = moved


@pytest.fixture
def watched() -> Watched:
    return Watched()


async def test_a_check_that_reaches_out_tells_systemd_the_engine_is_alive(watched: Watched) -> None:
    await watched.checks_for(180)

    assert watched.systemd.told == ["WATCHDOG=1"] * 4
    assert watched.dumps == 0


async def test_failing_within_the_grace_still_pings_and_dumps_nothing(watched: Watched) -> None:
    watched.outbound.shared_fails = "ConnectTimeout"

    await watched.checks_for(240)

    assert watched.systemd.told == ["WATCHDOG=1"] * 5
    assert watched.dumps == 0


async def test_only_this_process_failing_past_the_grace_dumps_once_and_stops_pinging(
    watched: Watched, caplog: pytest.LogCaptureFixture
) -> None:
    watched.outbound.shared_fails = "PoolTimeout"

    with caplog.at_level(logging.ERROR):
        await watched.checks_for(300)
        await watched.checks_for(120)

    assert watched.systemd.told == ["WATCHDOG=1"] * 5 + ["WATCHDOG=trigger"]
    assert watched.dumps == 1
    errors = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "for 300 s" in errors[0], errors
    assert "PoolTimeout" in errors[0], errors
    assert "www.googleapis.com" in errors[0], "the host the checks ask"


async def test_an_outage_the_whole_server_shares_never_restarts_within_its_ceiling(
    watched: Watched,
) -> None:
    watched.outbound.shared_fails = "ConnectError"
    watched.outbound.fresh_fails = "URLError"

    await watched.checks_for(3600)

    assert set(watched.systemd.told) == {"WATCHDOG=1"}
    assert watched.dumps == 0


async def test_an_outage_past_its_ceiling_gives_up_too() -> None:
    watched = Watched(OutboundCheck(every=60, gives_up_after=300, outage_gives_up_after=600))
    watched.outbound.shared_fails = "ConnectError"
    watched.outbound.fresh_fails = "URLError"

    await watched.checks_for(600)

    assert watched.systemd.told[-1] == "WATCHDOG=trigger"
    assert watched.dumps == 1


async def test_profiles_past_the_outage_ceiling_give_up_up_to_ten_minutes_apart() -> None:
    latest = Watched(
        OutboundCheck(every=60, gives_up_after=300, outage_gives_up_after=600), jitter=lambda: 1.0
    )
    latest.outbound.shared_fails = "ConnectError"
    latest.outbound.fresh_fails = "ConnectError"

    await latest.checks_for(1140)
    assert latest.dumps == 0, "ten minutes on from the ceiling at the latest"
    await latest.checks_for(60)
    assert latest.dumps == 1

    ceiling = SETTINGS.outage_gives_up_after
    offsets = {
        OutboundWatchdog(
            FakeSystemd(),
            latest.clock,
            shared=latest.outbound.shared,
            fresh=latest.outbound.fresh,
            settings=SETTINGS,
        ).outage_after
        - ceiling
        for _ in range(200)
    }
    assert all(0 <= offset <= 600 for offset in offsets), offsets
    assert len(offsets) > 1, "each profile draws its own"


async def test_the_grace_counts_from_the_first_check_only_this_process_failed(
    watched: Watched,
) -> None:
    watched.outbound.shared_fails = "ConnectError"
    watched.outbound.fresh_fails = "URLError"
    await watched.checks_for(600)
    watched.outbound.fresh_fails = None
    watched.clock.now += timedelta(seconds=60)

    await watched.checks_for(240)

    assert watched.dumps == 0, "the server's network came back; the shared client gets its grace"
    assert set(watched.systemd.told) == {"WATCHDOG=1"}


async def test_a_check_that_reaches_out_again_starts_the_grace_over(watched: Watched) -> None:
    watched.outbound.shared_fails = "ReadTimeout"
    await watched.checks_for(240)
    watched.outbound.shared_fails = None
    watched.clock.now += timedelta(seconds=60)
    await watched.watchdog.check()
    watched.outbound.shared_fails = "ReadTimeout"
    watched.clock.now += timedelta(seconds=60)

    await watched.checks_for(240)

    assert watched.dumps == 0
    assert set(watched.systemd.told) == {"WATCHDOG=1"}


async def test_systemds_watchdog_hears_each_ping_on_its_notify_socket(tmp_path: Path) -> None:
    where = tmp_path / "notify"
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as listening:
        listening.bind(str(where))
        told = SystemdWatchdog(str(where))
        told.ping()
        told.trigger()

        assert listening.recv(64) == b"WATCHDOG=1"
        assert listening.recv(64) == b"WATCHDOG=trigger"


def test_the_watchdog_is_off_unless_systemd_watches_this_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    monkeypatch.delenv("WATCHDOG_USEC", raising=False)
    monkeypatch.delenv("WATCHDOG_PID", raising=False)
    assert systemd_watchdog() is None

    monkeypatch.setenv("NOTIFY_SOCKET", "/run/systemd/notify")
    assert systemd_watchdog() is None, "a unit with no WatchdogSec"

    monkeypatch.setenv("WATCHDOG_USEC", "300000000")
    monkeypatch.setenv("WATCHDOG_PID", "1")
    assert systemd_watchdog() is None, "the watchdog is another process's"

    monkeypatch.delenv("WATCHDOG_PID")
    assert systemd_watchdog() is not None


async def test_the_shared_client_probe_counts_any_answer_as_reaching_out() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    def hang(request: httpx.Request) -> httpx.Response:
        raise httpx.PoolTimeout("no connection free", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as answering:
        assert await outbound_watchdog.through(answering, SETTINGS.address) is None
    async with httpx.AsyncClient(transport=httpx.MockTransport(hang)) as wedged:
        failed = await outbound_watchdog.through(wedged, SETTINGS.address)
    assert failed is not None and "PoolTimeout" in failed
    assert "waiting for a free connection" in failed, "the step it failed at"
    assert "www.googleapis.com" in failed, "the host it asked"


class _Certificates(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def certificates() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), _Certificates)
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/oauth2/v1/certs"
    server.shutdown()
    server.server_close()


class BlackHole:
    """A local server that takes every connection and never answers: a proxy or host that
    swallows requests."""

    def __init__(self) -> None:
        self.listening = socket.socket()
        self.listening.bind(("127.0.0.1", 0))
        self.listening.listen()
        self.address = f"http://127.0.0.1:{self.listening.getsockname()[1]}"
        self.taken: list[socket.socket] = []
        threading.Thread(target=self._take, daemon=True).start()

    def _take(self) -> None:
        while True:
            try:
                connection, _ = self.listening.accept()
            except OSError:
                return
            self.taken.append(connection)

    def close(self) -> None:
        self.listening.close()
        for connection in self.taken:
            connection.close()


@pytest.fixture
def black_hole() -> Iterator[BlackHole]:
    hole = BlackHole()
    yield hole
    hole.close()


def _direct() -> httpx.AsyncClient:
    return httpx.AsyncClient(trust_env=False)


async def test_a_fresh_connection_probe_reaches_out_off_the_event_loop(certificates: str) -> None:
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        nobody = f"http://127.0.0.1:{closed.getsockname()[1]}/"

    async with _direct() as like:
        assert await outbound_watchdog.Fresh(certificates, like)() is None
        assert await outbound_watchdog.Fresh(nobody, like)() is not None


async def test_a_proxy_that_black_holes_both_probes_reads_as_the_servers_outage(
    certificates: str, black_hole: BlackHole, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("NO_PROXY", "no_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTP_PROXY", black_hole.address)
    monkeypatch.setenv("http_proxy", black_hole.address)
    settings = OutboundCheck(
        address=certificates, every=60, gives_up_after=120, outage_gives_up_after=7200
    )
    systemd = FakeSystemd()
    clock = MovableClock(datetime(2026, 11, 22, 17, 3, tzinfo=UTC))
    async with httpx.AsyncClient() as providers_client:
        watchdog = OutboundWatchdog(
            systemd,
            clock,
            shared=lambda: outbound_watchdog.through(providers_client, certificates, waits=0.3),
            fresh=outbound_watchdog.Fresh(certificates, providers_client, timeout=0.3, within=2),
            settings=settings,
            dump=lambda: None,
        )
        for _ in range(4):
            await watchdog.check()
            clock.now += timedelta(seconds=60)

    assert set(systemd.told) == {"WATCHDOG=1"}, "a proxy every profile shares restarts none"
    assert isinstance(watchdog.state, outbound_watchdog.Failing)
    assert watchdog.state.alone_since is None


async def test_a_fresh_probe_still_waiting_starts_no_second_connection(
    black_hole: BlackHole,
) -> None:
    async with _direct() as like:
        probe = outbound_watchdog.Fresh(black_hole.address, like, timeout=30, within=0.3)

        first = await probe()
        second = await probe()

    assert first is not None and "no answer within" in first, first
    assert second is not None and "still waiting" in second, second
    assert len(black_hole.taken) == 1, "the slow request goes on alone"


async def test_giving_up_writes_every_threads_stack_and_what_each_task_awaits(
    tmp_path: Path,
) -> None:
    async def waiting_on_google() -> None:
        await asyncio.Event().wait()

    async def calendar_look() -> None:
        await waiting_on_google()

    waiting = asyncio.create_task(calendar_look())
    await asyncio.sleep(0)
    dumped = tmp_path / "stacks"
    with dumped.open("w") as out:
        outbound_watchdog.dump_stacks(out)
    waiting.cancel()
    await asyncio.gather(waiting, return_exceptions=True)

    text = dumped.read_text()
    assert "Current thread" in text or "Thread 0x" in text, text
    assert "in calendar_look" in text, text
    assert "in waiting_on_google" in text, "the task's await chain, down to where it waits"


def test_config_yaml_sets_the_check_and_leaves_out_what_it_doesnt_say() -> None:
    assert outbound_check() == OutboundCheck()
    paths.config_file().write_text(
        yaml.safe_dump(
            {
                "outbound_check": {
                    "address": "https://10.255.255.1/",
                    "every": 5,
                    "gives_up_after": 0,
                }
            }
        )
    )

    assert outbound_check() == OutboundCheck(address="https://10.255.255.1/", every=5)
