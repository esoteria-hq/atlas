"""Automatic routine continuity through the authenticated engine API."""

import json
import time
from datetime import timedelta
from pathlib import Path

import pytest

from tests.api.model_calls import deciding
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.waits import HANG_GUARD


def completed(rpc: Rpc, task_id: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        task = next(t for t in rpc.call("task.list")["tasks"] if t["id"] == task_id)
        if task["status"] in {"completed", "failed", "stopped", "waiting"} and not deciding():
            return task
        time.sleep(0.02)
    raise AssertionError("Routine did not finish")


def saved(rpc: Rpc, **extra: object) -> Json:
    return rpc.call(
        "routine.save",
        {
            "name": "New calls",
            "instruction": "Review new sales calls",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
            **extra,
        },
    )["routine"]


def earlier_runs(body: Json) -> Json:
    """What earlier runs recorded, as a run's first message gives it."""
    opening = next(
        str(item["content"])
        for item in conversation(body)
        if "What earlier runs recorded" in str(item.get("content"))
    )
    return json.loads(opening.split("What earlier runs recorded", 1)[1].split("\n")[1])


def watching(url: str) -> Json:
    """A daily schedule that watches the public page at `url`."""
    return {
        "kind": "schedule",
        "cron": "0 9 * * *",
        "timezone": "UTC",
        "watches": [{"kind": "page", "url": url}],
    }


def test_every_routine_carries_its_previous_useful_result(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = saved(rpc)
    fake_openai.reply("Reviewed call-123; quote still pending.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    fake_openai.reply("Reviewed only the new call.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert "Reviewed call-123; quote still pending." in str(fake_openai.requests[-1])
    current = rpc.call("routine.list")["routines"][0]
    assert current["memory"]["previous_result"] == "Reviewed only the new call."


def test_processed_items_and_unfinished_work_are_routine_scoped(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.fakes.fake_openai import ToolCall

    routine = saved(rpc)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutineProgress",
            {
                "action": "update",
                "processed_items": ["call-123"],
                "pending_items": ["quote for Acme"],
                "notes": "Source: call-123 transcript",
            },
        )
    )
    fake_openai.reply("Call reviewed.")
    assert (
        completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])["status"]
        == "completed"
    )
    memory = rpc.call("routine.list")["routines"][0]["memory"]
    assert memory["progress"]["processed_items"] == ["call-123"]
    assert memory["progress"]["pending_items"] == ["quote for Acme"]
    other = saved(rpc, name="Other calls")
    fake_openai.reply("Another routine.")
    completed(rpc, rpc.call("routine.run", {"routine_id": other["id"]})["task_id"])
    assert "quote for Acme" not in str(fake_openai.requests[-1])


def test_quiet_monitor_success_stays_in_history_without_card_or_notice(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.fakes.fake_openai import ToolCall

    routine = saved(rpc)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutineProgress",
            {
                "action": "update",
                "quiet": True,
                "notes": "Checked the news; nothing relevant changed.",
            },
        )
    )
    fake_openai.reply("Nothing relevant changed.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert completed(rpc, task_id)["status"] == "completed"
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    current = rpc.call("routine.list")["routines"][0]
    assert current["checks"][0]["outcome"] == "quiet"
    assert current["runs"][0]["id"] == task_id
    assert current["memory"]["previous_result"] == ""
    assert (
        rpc.call("execution.get", {"task_id": task_id})["card"]["task"]["result"]
        == "Nothing relevant changed."
    )


def test_web_monitor_baseline_and_unchanged_checks_do_not_call_model(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, clock: MovableClock
) -> None:
    from datetime import timedelta

    url = "https://acme.com/news"
    fake_tavily.page(url, "# Acme\n\nNo funding announcement.")
    routine = saved(rpc, trigger=watching(url))
    first = completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert first["status"] == "completed"
    assert fake_openai.requests == []
    clock.now += timedelta(minutes=30)
    fake_tavily.page(url, "# Acme \n\n No funding   announcement.\n")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert fake_openai.requests == []
    assert rpc.call("execution.list")["cards"] == []
    clock.now += timedelta(minutes=30)
    fake_tavily.page(url, "# Acme\nRaised $20m in Series A.")
    from tests.fakes.fake_openai import ToolCall

    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": False}))
    fake_openai.reply("Acme raised $20m. Evidence: https://acme.com/news")
    changed = completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert changed["status"] == "completed"
    assert len(fake_openai.requests) == 2
    assert "Raised $20m" in str(fake_openai.requests[0])
    assert len(rpc.call("execution.list")["cards"]) == 1


@pytest.fixture(autouse=True)
def web_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)


def test_failed_progress_stays_unfinished_without_replacing_success(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.fakes.fake_openai import ToolCall

    routine = saved(rpc)
    fake_openai.reply("Original useful report.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    fake_openai.reply(
        ToolCall(
            "UpdateRoutineProgress",
            {
                "action": "update",
                "processed_items": ["call-unverified"],
                "pending_items": ["Check delivery receipt"],
            },
        )
    )
    fake_openai.fail(400, "investigation_failed")
    failed = completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert failed["status"] == "failed"
    memory = rpc.call("routine.list")["routines"][0]["memory"]
    assert memory["previous_result"] == "Original useful report."
    assert "call-unverified" not in memory["progress"].get("processed_items", [])
    assert memory["unfinished"][0]["progress"]["pending_items"] == ["Check delivery receipt"]
    fake_openai.reply("Recovered.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert "Check delivery receipt" in str(fake_openai.requests[-1])


def test_a_run_reads_each_earlier_failure_with_its_reason_and_when_it_ran(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, fake_tavily: FakeTavily
) -> None:
    url = "https://acme.com/news"
    fake_tavily.page(url, "No funding.")
    routine = saved(rpc, instruction="Report Acme funding news", trigger=watching(url))
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    failures: list[float] = []
    for _ in range(2):
        fake_tavily.refuse_next(403, "Access removed")
        failures.append(clock().timestamp())
        completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
        clock.now += timedelta(hours=1)
    fake_tavily.page(url, "Acme raised a Series B.")
    fake_openai.reply("Acme raised a Series B.")
    # Two failures in a row leave the routine stuck on Routines; Try again runs it once.
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("routine.list")["routines"][0]["stuck"]:
        assert time.monotonic() < deadline
        time.sleep(0.05)

    assert rpc.call("routine.fix", {"routine_id": routine["id"]})["accepted"] is True

    while len(rpc.call("routine.list")["routines"][0]["runs"]) < 4:
        assert time.monotonic() < deadline + 10
        time.sleep(0.05)
    newest = max(rpc.call("routine.list")["routines"][0]["runs"], key=lambda r: r["created_at"])
    completed(rpc, newest["id"])
    unfinished = earlier_runs(fake_openai.requests[-1])["unfinished"]
    assert [(u["status"], u["at"]) for u in unfinished] == [
        ("failed", failures[1]),
        ("failed", failures[0]),
    ]
    assert all(u["result"].startswith("Monitoring source could not be checked") for u in unfinished)


def test_failed_change_investigation_is_retried_on_unchanged_source(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, clock: MovableClock
) -> None:
    url = "https://acme.com/news"
    fake_tavily.page(url, "No funding.")
    routine = saved(rpc, trigger=watching(url))
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    fake_tavily.page(url, "Raised $20m.")
    fake_openai.fail(400, "investigation_failed")
    assert (
        completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])["status"]
        == "failed"
    )
    fake_openai.reply("Funding verified: $20m.")
    recovered = completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert recovered["result"] == "Funding verified: $20m."
    assert len(fake_openai.requests) == 2
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert len(fake_openai.requests) == 2


def test_a_read_failure_ends_quiet_in_history_and_does_not_erase_monitor_snapshot(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    url = "https://acme.com/news"
    fake_tavily.page(url, "No funding.")
    routine = saved(rpc, trigger=watching(url))
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    fake_tavily.refuse_next(403, "Access removed")
    failed = completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert failed["status"] == "failed"
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    [unfinished] = rpc.call("routine.list")["routines"][0]["memory"]["unfinished"]
    assert unfinished["result"].startswith("Monitoring source could not be checked")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert fake_openai.requests == []


def test_a_deliverable_run_with_nothing_to_report_finishes_quietly_on_what_atlas_did(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-10-20 "Gmail inbox: no replies needed" was a whole card (live-test-fixes 10).
    from tests.fakes.fake_openai import ToolCall

    routine = saved(rpc, instruction="List the emails that need a reply from me")
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("No email needs a reply today.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    [run] = [
        r for r in rpc.call("trail.list", {"limit": 10})["records"] if r["id"].startswith("run:")
    ]
    assert run["detail"] == "No email needs a reply today."


def test_a_deliverable_run_with_a_result_is_shown(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    routine = saved(rpc, instruction="Make a morning brief")
    fake_openai.reply("Here is today's morning brief.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert len(rpc.call("execution.list")["cards"]) == 1


def test_memory_survives_restart_and_is_used_by_a_scheduled_run(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from datetime import UTC, datetime

    from atlas.api.app import create_app
    from tests.api.rep_client import rep_client
    from tests.fakes.fake_openai import ToolCall

    with (
        rep_client(
            create_app(openai=fake_openai.client(), clock=clock, learn_your_voice=False)
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        routine = saved(rpc)
        fake_openai.reply(
            ToolCall(
                "UpdateRoutineProgress",
                {
                    "action": "update",
                    "processed_items": ["call-123"],
                    "pending_items": ["Acme quote"],
                },
            )
        )
        fake_openai.reply("Prior useful report.")
        assert (
            completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])[
                "status"
            ]
            == "completed"
        )
        assert next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine["id"])[
            "memory"
        ]["progress"].get("processed_items") == ["call-123"]
    with (
        rep_client(
            create_app(openai=fake_openai.client(), clock=clock, learn_your_voice=False)
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        assert next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine["id"])[
            "memory"
        ]["progress"]["processed_items"] == ["call-123"]
        fake_openai.reply("Scheduled new calls reviewed.")
        clock.now = datetime.fromtimestamp(routine["next_at"], UTC)
        deadline = time.monotonic() + HANG_GUARD
        while len(fake_openai.requests) < 3 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert "Prior useful report." in str(fake_openai.requests[-1])
        assert "Acme quote" in str(fake_openai.requests[-1])


def test_rename_preserves_memory_but_new_work_has_a_fresh_scope(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = saved(rpc)
    fake_openai.reply("Old source findings.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    renamed = saved(
        rpc,
        id=routine["id"],
        name="Renamed",
        trigger={"kind": "schedule", "cron": "0 10 * * *", "timezone": "UTC"},
    )
    assert renamed["memory"]["previous_result"] == "Old source findings."
    changed = saved(rpc, id=routine["id"], instruction="Review a different account")
    assert changed["memory"]["previous_result"] == ""
    fake_openai.reply("New source findings.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert "Old source findings." not in str(fake_openai.requests[-1])


def test_an_old_execution_cannot_overwrite_new_scope(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    from tests.fakes.fake_openai import Hold

    hold = Hold()
    fake_openai.reply(hold, "Old scope result.")
    routine = saved(rpc)
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    hold.wait_reached()
    saved(rpc, id=routine["id"], instruction="New scope work")
    hold.release()
    completed(rpc, task_id)
    assert rpc.call("routine.list")["routines"][0]["memory"]["previous_result"] == ""


def test_later_success_can_resolve_retained_unfinished_work(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.fakes.fake_openai import ToolCall

    routine = saved(rpc)
    fake_openai.reply(
        ToolCall("UpdateRoutineProgress", {"action": "update", "pending_items": ["Verify quote"]})
    )
    fake_openai.fail(400, "failed")
    failed = completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    fake_openai.reply(
        ToolCall(
            "UpdateRoutineProgress",
            {"action": "update", "resolved_tasks": [failed["id"]], "pending_items": []},
        )
    )
    fake_openai.reply("Quote verified.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    assert rpc.call("routine.list")["routines"][0]["memory"]["unfinished"] == []


def test_stop_keeps_staged_work_unfinished_and_visible(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    from tests.fakes.fake_openai import Hold, ToolCall

    hold = Hold()
    routine = saved(rpc)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutineProgress",
            {
                "action": "update",
                "processed_items": ["call-123"],
                "pending_items": ["Verify call"],
                "quiet": True,
            },
        )
    )
    fake_openai.reply(hold, "Nothing new.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    hold.wait_reached()
    assert rpc.call("task.stop", {"task_id": task_id})["accepted"]
    hold.release()
    assert completed(rpc, task_id)["status"] == "stopped"
    memory = rpc.call("routine.list")["routines"][0]["memory"]
    assert "call-123" not in memory["progress"].get("processed_items", [])
    assert memory["unfinished"][0]["progress"]["pending_items"] == ["Verify call"]
    assert rpc.call("execution.list")["cards"] == []


def test_queued_event_receives_memory_at_dispatch(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    from tests.fakes.fake_openai import Hold

    hold = Hold()
    routine = saved(rpc)
    fake_openai.reply(hold, "First occurrence completed its call review.")
    first = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    hold.wait_reached()
    second = rpc.call(
        "event.ingest",
        {"routine_id": routine["id"], "event_id": "second-call", "payload": {"call": "call-234"}},
    )["task_id"]
    fake_openai.reply("Second occurrence reviewed new calls.")
    hold.release()
    completed(rpc, first)
    # Runs of one routine start at least 5 minutes apart.
    clock.now += timedelta(minutes=5)
    completed(rpc, second)
    assert "First occurrence completed its call review." in str(fake_openai.requests[-1])


def legacy_scopes() -> None:
    from contextlib import closing

    from atlas.store.db import open_database, transaction

    with closing(open_database()) as database, transaction(database):
        database.execute("UPDATE routine_memory SET scope=''")
        database.execute("UPDATE execution_cards SET memory_scope=''")


def test_changing_what_the_trigger_watches_starts_its_memory_afresh(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = saved(rpc)
    fake_openai.reply("Reviewed call-123 from the old source.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])

    current = saved(rpc, id=routine["id"], trigger=watching("https://acme.com/calls"))

    assert current["memory"]["previous_result"] == ""


def test_legacy_results_are_not_adopted_across_source_changes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = saved(rpc)
    fake_openai.reply("Old account's private result.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    legacy_scopes()
    current = saved(rpc, id=routine["id"], trigger=watching("https://acme.com/calls"))
    assert current["memory"]["previous_result"] == ""


def test_compatible_legacy_unfinished_attempts_are_adopted(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = saved(rpc)
    fake_openai.fail(400, "failed")
    failed = completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    legacy_scopes()
    current = saved(rpc, id=routine["id"])
    assert current["memory"]["unfinished"][0]["task_id"] == failed["id"]


def test_unfinished_progress_is_bounded_and_can_be_read_in_pages(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import json

    from tests.fakes.fake_openai import ToolCall

    routine = saved(rpc)
    items = [f"call-{number}" for number in range(201)]
    fake_openai.reply(
        ToolCall("UpdateRoutineProgress", {"action": "update", "processed_items": items[:200]})
    )
    fake_openai.reply(
        ToolCall("UpdateRoutineProgress", {"action": "update", "processed_items": items[200:]})
    )
    fake_openai.fail(400, "failed")
    failed = completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    preview = rpc.call("routine.list")["routines"][0]["memory"]["unfinished"][0]["progress"]
    assert len(preview["processed_items"]) == 8
    assert preview["more_processed_items"]
    fake_openai.reply(
        ToolCall("UpdateRoutineProgress", {"action": "read", "unfinished_task": failed["id"]})
    )
    fake_openai.reply(
        ToolCall(
            "UpdateRoutineProgress",
            {"action": "read", "unfinished_task": failed["id"], "offset": 200},
        )
    )
    fake_openai.reply("Retained evidence read.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    outputs = [
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output"
    ]
    pages = [output for output in outputs if "next_offset" in output]
    assert pages[0]["unfinished"][0]["progress"]["processed_items"] == items[:200]
    assert pages[0]["next_offset"] == 200
    assert pages[1]["unfinished"][0]["progress"]["processed_items"] == items[200:]
    assert pages[1]["next_offset"] is None


@pytest.fixture
def checkpoint_quantum(isolated_home: Path) -> None:
    isolated_home.mkdir(parents=True, exist_ok=True)
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 1\n")


def test_a_monitor_checkpoint_resumes_its_investigation_without_rechecking_the_source(
    checkpoint_quantum: None,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_tavily: FakeTavily,
) -> None:
    from tests.fakes.fake_openai import Hold, ToolCall

    url = "https://acme.com/news"
    baseline = "No funding announcement."
    fake_tavily.page(url, baseline)
    routine = saved(rpc, trigger=watching(url))
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    fake_tavily.page(url, "Raised $20m; announcement funding-731.")
    fake_openai.reply(
        ToolCall(
            "UpdateRoutineProgress",
            {"action": "update", "processed_items": ["funding-731"]},
        )
    )
    checkpoint = Hold()
    fake_openai.reply(checkpoint, "Next: finish the funding investigation.")
    fake_openai.reply("Funding investigation completed; page was reverted after observation.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    checkpoint.wait_reached()
    assert rpc.call("routine.list")["routines"][0]["memory"]["progress"]["processed_items"] == []
    fake_tavily.page(url, baseline)
    checkpoint.release()

    task = completed(rpc, task_id)
    assert task["status"] == "completed"
    assert task["result"] == "Funding investigation completed; page was reverted after observation."
    assert task["checkpoint_generation"] == 1
    assert len(fake_tavily.requests) == 2
    assert len(fake_openai.requests) == 3
    assert "Raised $20m" in str(fake_openai.requests[-1])
    memory = rpc.call("routine.list")["routines"][0]["memory"]
    assert memory["progress"]["processed_items"] == ["funding-731"]


def test_a_quiet_monitor_keeps_staged_progress_through_automatic_checkpoint_claims(
    checkpoint_quantum: None, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.fakes.fake_openai import ToolCall

    routine = saved(rpc)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutineProgress",
            {"action": "update", "quiet": True, "processed_items": ["checked-731"]},
        )
    )
    fake_openai.reply("Next: finish this unchanged check quietly.")
    fake_openai.reply("No relevant changes found.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    task = completed(rpc, task_id)
    assert task["status"] == "completed"
    assert task["checkpoint_generation"] == 1
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    memory = rpc.call("routine.list")["routines"][0]["memory"]
    assert memory["progress"]["processed_items"] == ["checked-731"]
    assert memory["previous_result"] == ""


def test_explicit_continue_reconsiders_a_failed_monitors_staged_quiet_outcome(
    checkpoint_quantum: None, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.fakes.fake_openai import ToolCall

    routine = saved(rpc)
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("Next: verify whether attention is needed.")
    fake_openai.fail(400, "investigation_failed")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert completed(rpc, task_id)["status"] == "failed"
    fake_openai.reply("Funding needs your attention.")
    assert rpc.call("task.continue", {"task_id": task_id})["accepted"]
    assert completed(rpc, task_id)["result"] == "Funding needs your attention."
    assert len(rpc.call("execution.list")["cards"]) == 1
    assert rpc.call("routine.list")["routines"][0]["memory"]["previous_result"] == (
        "Funding needs your attention."
    )
