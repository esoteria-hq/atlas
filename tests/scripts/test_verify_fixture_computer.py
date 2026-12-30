"""SleepingComputer.release_cleanup resets its release event so later holds still wait."""

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import httpx
import pytest

from tests.fakes.fake_cloud_computer import ADDRESS, KEY
from tests.waits import HANG_GUARD

SKILL = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas"


def _load_fixture_computer(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(sys, "path", [str(SKILL), *sys.path])
    specification = importlib.util.spec_from_file_location(
        "fixture_computer", SKILL / "fixture_computer.py"
    )
    assert specification and specification.loader
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def _delete_request(task_id: str) -> httpx.Request:
    return httpx.Request(
        "POST",
        f"{ADDRESS}/tasks/delete",
        headers={"Authorization": f"Bearer {KEY}"},
        json={"task_id": task_id, "session_id": "s-1", "trigger": "chat", "epoch": 1},
    )


def test_sleeping_computer_holds_cleanup_again_after_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_fixture_computer(monkeypatch)

    async def exercise() -> None:
        computer = module.SleepingComputer(lambda: True)

        computer.hold_cleanup("task-1")
        first = asyncio.create_task(computer.handle_async_request(_delete_request("task-1")))
        await asyncio.sleep(0)
        assert "task-1" in computer.cleanup_reached
        assert not first.done()
        computer.release_cleanup()
        await asyncio.wait_for(first, timeout=HANG_GUARD)

        computer.hold_cleanup("task-2")
        second = asyncio.create_task(computer.handle_async_request(_delete_request("task-2")))
        await asyncio.sleep(0)
        assert "task-2" in computer.cleanup_reached
        try:
            assert not second.done(), "second hold_cleanup returned immediately without waiting"
        finally:
            computer.release_cleanup()
            await asyncio.wait_for(second, timeout=HANG_GUARD)

    asyncio.run(exercise())
