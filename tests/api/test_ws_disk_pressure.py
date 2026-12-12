"""Cloud computer low-disk reminder: non-waking storage polling, throttling, and once-per-episode
injection into speaking chat runs."""

import asyncio
from datetime import timedelta
from typing import Any, cast

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import in_computer_use
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]


def _low_status(episode_id: str, *, pressure: str = "soft") -> Json:
    return {
        "used_bytes": 1_000_000,
        "limit_bytes": 10 * 1024**3,
        "warning": True,
        "free_bytes": int(1.1 * 1024**3),
        "total_bytes": 10 * 1024**3,
        "pressure": pressure,
        "episode_id": episode_id,
        "largest": [
            {"path": "downloads", "bytes": 4 * 1024**3, "kind": "folder"},
            {"path": "archive.tar.gz", "bytes": 1500 * 1024**2, "kind": "file"},
        ],
    }


def _developer_notes(request: Json) -> list[str]:
    sent = request.get("input")
    if not isinstance(sent, list):
        return []
    notes: list[str] = []
    for raw in cast(list[object], sent):
        if isinstance(raw, dict):
            item = cast(Json, raw)
            if item.get("role") == "developer":
                notes.append(str(item.get("content") or ""))
    return notes


def _run_requests(fake_openai: FakeOpenAI) -> list[Json]:
    return [req for req in fake_openai.requests if not is_side_call(req)]


def _storage_requests(fake: FakeCloudComputer) -> list[Any]:
    return [req for req in fake.requests if req.path == "/storage"]


def _warm_cloud_computer(fake_openai: FakeOpenAI, rpc: Rpc, session: str) -> None:
    fake_openai.reply(
        ToolCall("Read", {"path": "notes.txt"}),
        when=lambda body: not is_side_call(body),
    )
    fake_openai.reply("Checked files.", when=lambda body: not is_side_call(body))
    rpc.submit(session, "Read notes.txt on the cloud computer")


def test_speaking_chat_injects_low_disk_reminder_once_per_episode_and_throttles(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    _warm_cloud_computer(fake_openai, rpc, session)

    clock.now += timedelta(seconds=65)
    fake_cloud_computer.storage_status = _low_status("ep-low-1", pressure="soft")
    fake_openai.reply("Your cloud computer is running low on disk space.")

    rpc.submit(session, "Hello")

    first_notes = _developer_notes(_run_requests(fake_openai)[-1])
    assert sum("Cloud computer storage is low" in note for note in first_notes) == 1
    first_text = "\n".join(first_notes)
    assert "1.1 GB free of 10.0 GB" in first_text
    assert "~/downloads (4.0 GB)" in first_text
    assert "~/archive.tar.gz (1.5 GB)" in first_text
    assert "Avoid disk-heavy work" in first_text
    assert "never delete any files without their explicit yes" in first_text
    assert len(_storage_requests(fake_cloud_computer)) == 1

    fake_openai.reply("Second reply.")
    rpc.submit(session, "And another thing")
    assert len(_storage_requests(fake_cloud_computer)) == 1
    second_notes = _developer_notes(_run_requests(fake_openai)[-1])
    assert sum("Cloud computer storage is" in note for note in second_notes) == 1

    clock.now += timedelta(seconds=65)
    fake_openai.reply("Third reply.")
    rpc.submit(session, "Later message")
    assert len(_storage_requests(fake_cloud_computer)) == 2
    third_notes = _developer_notes(_run_requests(fake_openai)[-1])
    assert sum("Cloud computer storage is" in note for note in third_notes) == 1

    clock.now += timedelta(seconds=65)
    fake_cloud_computer.storage_status = _low_status("ep-low-2", pressure="hard")
    fake_openai.reply("Warned again for the new episode.")
    rpc.submit(session, "New episode message")
    assert len(_storage_requests(fake_cloud_computer)) == 3
    fourth_notes = _developer_notes(_run_requests(fake_openai)[-1])
    assert sum("Cloud computer storage is" in note for note in fourth_notes) == 2
    assert any("Cloud computer storage is critically low" in note for note in fourth_notes)


def test_storage_status_never_wakes_asleep_or_unreachable_cloud_computer() -> None:
    fake = FakeCloudComputer()
    fake.asleep_for_next(2)
    client = fake.client()

    result = asyncio.run(client.storage_status())

    assert result is None
    assert fake.broker.wakes == 0

    fake.down = True
    assert asyncio.run(client.storage_status()) is None
    assert fake.broker.wakes == 0
    asyncio.run(client.aclose())


def test_subagent_run_does_not_inject_low_disk_reminder(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    _warm_cloud_computer(fake_openai, rpc, session)
    clock.now += timedelta(seconds=65)
    fake_openai.reply("First chat done.", when=lambda body: not is_side_call(body))
    rpc.submit(session, "Warm up")
    assert len(_storage_requests(fake_cloud_computer)) == 1

    clock.now += timedelta(seconds=65)
    fake_cloud_computer.storage_status = _low_status("ep-sub-2")
    child_start = {
        "subagent_type": "computerUse",
        "description": "Quick check",
        "prompt": "Check something quickly.",
        "run_in_background": False,
    }

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    fake_openai.reply(ToolCall("Task", child_start, call_id="spawn"), when=chat)
    fake_openai.reply("Status: done\nChecked.", when=in_computer_use)
    fake_openai.reply("Done.", when=chat)

    rpc.submit(session, "Run a subagent")

    subagent_requests = [req for req in _run_requests(fake_openai) if in_computer_use(req)]
    assert subagent_requests
    assert len(_storage_requests(fake_cloud_computer)) == 2
    assert all(
        "Cloud computer storage is" not in "\n".join(_developer_notes(req))
        for req in subagent_requests
    )
