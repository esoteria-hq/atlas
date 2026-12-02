"""Paid work records costs without dollar caps and infrastructure allocations are counted once."""

from collections.abc import Callable

import pytest

from atlas import paths
from atlas.api import task_recovery
from atlas.integrations.machine_broker import ComputerUsage
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import browse, in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import FakeTavily
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def test_cached_web_reads_do_not_pay_twice(
    fake_openai: FakeOpenAI, fake_tavily: FakeTavily, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme"}))
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme"}))
    fake_openai.reply("Research complete.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    task = rpc.call("task.list")["tasks"][0]
    costs = rpc.call("cost.read", {"task_id": task["id"]})
    assert costs["paid_tools_estimated_usd"] == 0
    assert costs["reserved_or_uncertain_usd"] == 0.008
    assert len(fake_tavily.requests) == 1
    assert costs["model_billed_usd"] > 0


def test_expensive_runtime_is_tracked_without_blocking_the_machine(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    rpc: Rpc,
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    fake_cloud_computer.broker.meter = ComputerUsage("expensive-test-computer", 0, 1000, True)
    session = browse(
        fake_openai, rpc, "Research Acme", ToolCall("OpenUrl", {"url": "https://acme.com"})
    )
    # The chat's own task holds the browser its computerUse Subagent drove, and its reservation.
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["status"] == "completed"
    assert fake_cloud_computer.broker.wakes > 0
    assert any(r.path == "/browser/navigate" for r in fake_cloud_computer.requests)
    assert rpc.call("cost.read", {"task_id": task["id"]})["reserved_or_uncertain_usd"] > 100


def test_expensive_paid_search_runs_and_its_cost_is_tracked(
    fake_openai: FakeOpenAI,
    fake_tavily: FakeTavily,
    rpc: Rpc,
) -> None:
    paths.config_file().write_text("execution:\n  tavily_credit_usd: 10\n")
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme"}))
    fake_openai.reply("Research complete.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Research Acme"})
    rpc.events_until_complete()
    task = rpc.call("task.list")["tasks"][0]
    assert task["status"] == "completed"
    assert len(fake_tavily.requests) == 1
    costs = rpc.call("cost.read", {"task_id": task["id"]})
    assert costs["paid_tools_estimated_usd"] == 0
    assert costs["reserved_or_uncertain_usd"] == 10


@pytest.fixture(autouse=True)
def paid_web_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")


def test_sleeping_computer_releases_unused_runtime_reservations(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    fake_cloud_computer.broker.meter = ComputerUsage("sleeping-meter", 0, 0.1, True)
    session = browse(
        fake_openai, rpc, "Research Acme", ToolCall("OpenUrl", {"url": "https://acme.com"})
    )
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert rpc.call("cost.read", {"task_id": task["id"]})["reserved_or_uncertain_usd"] > 0
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 1300)
    costs = rpc.call("cost.read", {"task_id": task["id"]})
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        costs = rpc.call("cost.read", {"task_id": task["id"]})
        if costs["reserved_or_uncertain_usd"] == 0:
            break
        time.sleep(0.1)
    assert costs["reserved_or_uncertain_usd"] == 0
    assert costs["computer_estimated_usd"] == 0


def test_the_months_hours_used_settle_the_window_they_drop_at_what_was_used(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    rpc: Rpc,
) -> None:
    import time
    from contextlib import closing

    from atlas.store.db import connect
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    fake_cloud_computer.broker.meter = ComputerUsage("hours-meter", 0, 0.1, True)
    session = browse(
        fake_openai, rpc, "Research Acme", ToolCall("OpenUrl", {"url": "https://acme.com"})
    )
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert rpc.call("cost.read", {"task_id": task["id"]})["reserved_or_uncertain_usd"] > 0
    fake_cloud_computer.broker.meter = ComputerUsage(
        "hours-meter", 60, 0.1, True, out_of_hours=True
    )
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        with closing(connect()) as database:
            if not database.execute(
                "SELECT 1 FROM computer_admissions WHERE task_id=?", (task["id"],)
            ).fetchone():
                break
        time.sleep(0.05)
    costs = rpc.call("cost.read", {"task_id": task["id"]})
    assert costs["reserved_or_uncertain_usd"] == 0
    assert costs["computer_estimated_usd"] == pytest.approx(60 * 0.1 / 3600)


class _Browsing:
    """A chat that handed browsing to a computerUse Subagent in the background, which holds the
    chat task's computer window; the Subagent's model call after its first step is held."""

    def __init__(self, fake_openai: FakeOpenAI, rpc: Rpc, held: ToolCall | str) -> None:
        from tests.api.cloud_computers import name_cloud_computer
        from tests.fakes.fake_openai import Hold

        name_cloud_computer()
        self.rpc, self.held = rpc, Hold()
        start = {"subagent_type": "computerUse", "description": "Acme", "prompt": "Research Acme"}
        fake_openai.reply(ToolCall("Task", start), when=self.chat)
        fake_openai.reply("Looking into Acme.", when=self.chat)
        fake_openai.reply(ToolCall("OpenUrl", {"url": "https://acme.com"}), when=in_computer_use)
        fake_openai.reply(self.held, held, when=in_computer_use)
        fake_openai.fallback_reply("Status: done. Acme is verified.", when=in_computer_use)
        fake_openai.fallback_reply("Acme is verified.", when=self.chat)
        self.session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": self.session, "text": "Research Acme"})
        self.held.wait_reached()

    @staticmethod
    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    def tasks(self) -> tuple[Json, Json]:
        listed = self.rpc.call("task.list")["tasks"]
        [parent] = [task for task in listed if task["session_id"] == self.session]
        [subagent] = [task for task in listed if task["parent_id"] == parent["id"]]
        return parent, subagent

    def until(self, done: Callable[[Json, Json], bool]) -> tuple[Json, Json]:
        import time

        deadline = time.monotonic() + HANG_GUARD
        found = self.tasks()
        while not done(*found) and time.monotonic() < deadline:
            time.sleep(0.1)
            found = self.tasks()
        return found


def _upkeep_passes() -> None:
    import time

    time.sleep(task_recovery.UPKEEP_EVERY * 2.1)


def test_running_work_idle_on_the_computer_past_its_window_carries_on(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    browsing = _Browsing(fake_openai, rpc, "Status: done. Acme is verified.")
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 1300)
    _upkeep_passes()
    parent, subagent = browsing.tasks()
    assert subagent["status"] == "running"
    assert "budget" not in (parent["wait_reason"], subagent["wait_reason"])
    browsing.held.release()
    parent, subagent = browsing.until(lambda p, s: p["status"] == s["status"] == "completed")
    assert (parent["status"], subagent["status"]) == ("completed", "completed")


def test_running_work_out_of_the_months_hours_stops_at_its_next_turn(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    rpc: Rpc,
) -> None:
    browsing = _Browsing(fake_openai, rpc, ToolCall("OpenUrl", {"url": "https://acme.com/a"}))
    fake_cloud_computer.broker.meter = ComputerUsage(
        "local-test-computer", 720_000, 0.1, True, out_of_hours=True
    )
    _upkeep_passes()
    assert browsing.tasks()[1]["status"] == "running"
    asked = len([body for body in fake_openai.requests if in_computer_use(body)])
    browsing.held.release()
    parent, subagent = browsing.until(lambda p, s: p["status"] == s["status"] == "waiting")
    assert (parent["wait_reason"], subagent["wait_reason"]) == ("budget", "budget")
    assert len([body for body in fake_openai.requests if in_computer_use(body)]) == asked
    assert fake_cloud_computer.paths().count("/browser/navigate") == 1
