"""A task browser nothing has used for 30 minutes, or for 5 while the machine runs low on memory,
is closed to its page note; its task's next browser request reopens it on its last page
(`docs/specs/2026-10-29-park-idle-browsers.md`)."""

import asyncio
import logging
import queue
import re
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.idle_closing import IdleClosing, memory_is_low
from cloud_computer.keys import hash_of
from tests.page_view import ref

MINUTE = 60.0


class Checks:
    def __init__(self) -> None:
        self._go: queue.Queue[None] = queue.Queue()
        self._waiting: queue.Queue[None] = queue.Queue()

    async def between(self) -> None:
        self._waiting.put(None)
        while True:
            try:
                return self._go.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.02)

    def run(self) -> None:
        self._waiting.get(timeout=30)
        self._go.put(None)
        self._waiting.get(timeout=120)
        self._waiting.put(None)


class Machine:
    def __init__(self) -> None:
        self.now = 1000.0
        self.low = False


@contextmanager
def serving(
    tmp_path: Path,
    machine: Machine,
    checks: Checks,
    *,
    at_most: int = 5,
    browser_limit: int = 4,
    holder_quiet_after: float = 120.0,
) -> Generator[TestClient]:
    app = create_app(
        data_dir=tmp_path,
        key_hash=hash_of("k"),
        headless=True,
        holder_quiet_after=holder_quiet_after,
        browser_limit=browser_limit,
        clock=lambda: machine.now,
        idle_closing=IdleClosing(
            memory_low=lambda: machine.low, between_checks=checks.between, at_most=at_most
        ),
    )
    with TestClient(app, headers={"Authorization": "Bearer k"}) as client:
        yield client


def task(name: str) -> dict[str, object]:
    return {"session_id": name, "trigger": "chat", "task_id": name}


def closed(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        found.group(1)
        for record in caplog.records
        if record.name == "cloud_computer.browsers"
        and (found := re.match(r"Closed (.+)'s idle browser", record.getMessage()))
    ]


@pytest.fixture
def machine() -> Machine:
    return Machine()


@pytest.fixture
def checks() -> Checks:
    return Checks()


def test_a_browser_idle_30_minutes_closes_and_reopens_on_its_last_page(
    tmp_path: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    owner = task("quiet")
    with serving(tmp_path, machine, checks) as client:
        opened = client.post("/browser/navigate", json={**owner, "url": f"{pages}/pricing.html"})
        assert opened.status_code == 200
        client.post("/browser/release", json=owner)

        machine.now += 29 * MINUTE
        checks.run()
        assert closed(caplog) == []

        machine.now += 2 * MINUTE
        checks.run()
        assert closed(caplog) == ["quiet"]

        reopened = client.post("/browser/snapshot", json=owner)
        assert reopened.status_code == 200
        assert reopened.json()["url"] == f"{pages}/pricing.html"


def test_low_memory_closes_after_5_idle_minutes_oldest_first_up_to_the_most_a_check(
    tmp_path: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    with serving(tmp_path, machine, checks, at_most=2) as client:
        for name in ("first", "second", "third"):
            opened = client.post(
                "/browser/navigate", json={**task(name), "url": f"{pages}/pricing.html"}
            )
            assert opened.status_code == 200
            client.post("/browser/release", json=task(name))
            machine.now += MINUTE

        machine.now += 6 * MINUTE
        checks.run()
        assert closed(caplog) == []

        machine.low = True
        checks.run()
        assert closed(caplog) == ["first", "second"]
        assert "while memory runs low" in caplog.records[-1].getMessage()

        checks.run()
        assert closed(caplog) == ["first", "second", "third"]


def test_a_busy_browser_is_never_closed(
    tmp_path: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    with serving(tmp_path, machine, checks, browser_limit=5) as client:
        for name in ("mid-run", "taken-over", "send-waiting", "command", "idle"):
            opened = client.post(
                "/browser/navigate", json={**task(name), "url": f"{pages}/inmail.html"}
            )
            assert opened.status_code == 200
            if name == "send-waiting":
                send = ref(str(opened.json()["snapshot"]), "button", "Send")
                parked = client.post("/browser/park", json={**task(name), "ref": send})
                assert parked.status_code == 200, parked.json()
            if name != "mid-run":
                client.post("/browser/release", json=task(name))
        assert client.post("/screen/take-over", json={"task_id": "taken-over"}).status_code == 200
        started = client.post(
            "/terminal/start",
            json={**task("command"), "command_id": "long", "command": "sleep 60", "timeout": 90},
        )
        assert started.status_code == 200, started.text

        try:
            machine.low = True
            machine.now += 60 * MINUTE
            checks.run()
            assert closed(caplog) == ["idle"]
        finally:
            client.post("/terminal/stop", json=task("command"))


def test_a_queued_task_starts_once_an_idle_browser_closes(
    tmp_path: Path, pages: str, machine: Machine, checks: Checks
) -> None:
    first = {**task("first"), "epoch": 1}
    queued = {**task("queued"), "epoch": 1}
    with serving(tmp_path, machine, checks, browser_limit=1, holder_quiet_after=0) as client:
        assert client.post("/tasks/claim", json=first).status_code == 200
        opened = client.post("/browser/navigate", json={**first, "url": f"{pages}/form.html"})
        assert opened.status_code == 200
        assert client.post("/tasks/claim", json=queued).status_code == 200
        waiting = client.post("/browser/navigate", json={**queued, "url": f"{pages}/pricing.html"})
        assert waiting.status_code == 423

        machine.low = True
        machine.now += 6 * MINUTE
        checks.run()

        started = client.post("/browser/navigate", json={**queued, "url": f"{pages}/pricing.html"})
        assert started.status_code == 200


def test_memory_reads_low_under_15_percent_available_or_under_pressure(tmp_path: Path) -> None:
    meminfo, pressure = tmp_path / "meminfo", tmp_path / "pressure"

    def reads(available_kb: int, stalled: float | None = None) -> bool:
        meminfo.write_text(
            f"MemTotal:        8000000 kB\nMemFree:          100000 kB\n"
            f"MemAvailable:    {available_kb} kB\n"
        )
        if stalled is None:
            pressure.unlink(missing_ok=True)
        else:
            pressure.write_text(
                f"some avg10={stalled:.2f} avg60=0.00 avg300=0.00 total=1\n"
                "full avg10=0.00 avg60=0.00 avg300=0.00 total=1\n"
            )
        return memory_is_low(meminfo, pressure)

    assert reads(2_000_000) is False
    assert reads(1_100_000) is True
    assert reads(2_000_000, stalled=2.5) is False
    assert reads(2_000_000, stalled=25.0) is True
    assert memory_is_low(tmp_path / "absent", tmp_path / "absent") is False


def test_macos_vm_stat_parsing_detects_low_and_plenty_memory() -> None:
    from cloud_computer.idle_closing import parse_darwin_memory

    total_16gb = 16 * 1024**3
    low_vm = (
        "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
        "Pages free:                               10000.\n"
        "Pages inactive:                           20000.\n"
        "Pages speculative:                         5000.\n"
        "Pages purgeable:                           5000.\n"
    )
    plenty_vm = (
        "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
        "Pages free:                              200000.\n"
        "Pages inactive:                          100000.\n"
    )
    assert parse_darwin_memory(total_16gb, low_vm) < 0.15
    assert parse_darwin_memory(total_16gb, plenty_vm) > 0.15
