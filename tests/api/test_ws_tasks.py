"""Durable task state through the rep's public engine socket."""

import pytest

from tests.api.rpc import Json, Rpc
from tests.api.widgets import ask
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, task_note
from tests.waits import HANG_GUARD


def test_finished_task_is_visible_after_the_reply(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Research Acme's renewal")
    tasks = rpc.call("task.list", {"session_id": session_id})["tasks"]
    assert len(tasks) == 1
    assert tasks[0]["instruction"] == "Research Acme's renewal"
    assert tasks[0]["status"] == "completed"
    assert tasks[0]["result"] == "Acme renews in March."


def test_stop_is_a_persisted_task_outcome(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    hold = Hold()
    fake_openai.reply(hold, "never finished")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Research Acme"})
    hold.wait_reached()
    rpc.call("session.interrupt", {"session_id": session_id})
    rpc.events_until_complete()
    tasks = rpc.call("task.list", {"session_id": session_id})["tasks"]
    assert tasks[0]["status"] == "stopped"
    assert tasks[0]["stop_requested"] is True


def test_an_interrupted_engine_recovers_the_task_without_another_rep_message(
    fake_openai: FakeOpenAI,
) -> None:
    from atlas.api.app import create_app
    from tests.api.rep_client import rep_client

    hold = Hold()
    fake_openai.reply(hold, "lost reply")
    with (
        rep_client(
            create_app(openai=fake_openai.client(), learn_your_voice=False, restart_within=0)
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        session_id = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session_id, "text": "Research Acme"})
        hold.wait_reached()
    resumed = Hold()
    fake_openai.reply(resumed, "Recovered findings.")
    with (
        rep_client(
            create_app(openai=fake_openai.client(), learn_your_voice=False, restart_within=0)
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call("session.resume", {"session_id": session_id})
        resumed.wait_reached()
        resumed.release()
        rpc.events_until_complete()
        task = rpc.call("task.list", {"session_id": session_id})["tasks"][0]
        assert task["status"] == "completed"
        history = rpc.call("session.history", {"session_id": session_id})["messages"]
        assert [m["text"] for m in history if m["role"] == "rep"] == ["Research Acme"]
        assert history[-1]["text"] == "Recovered findings."


def test_a_legacy_budget_pause_can_continue_without_raising_a_dollar_allowance(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from contextlib import closing

    from atlas.store.db import connect

    fake_openai.reply(ask("Which year?", ["2027"]))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Analyze renewal")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET wait_reason='budget' WHERE id=?", (task["id"],))
        database.commit()
    fake_openai.reply("Renewal is annual.")

    assert rpc.call("task.continue", {"task_id": task["id"]})["accepted"]
    rpc.events_until_complete()

    completed = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert completed["id"] == task["id"]
    assert completed["status"] == "completed"
    assert completed["spent_usd"] > 0


def test_answering_a_question_continues_the_same_task(fake_openai: FakeOpenAI, rpc: Rpc) -> None:

    fake_openai.reply(
        "Which renewal year?",
        ask("Which renewal year?", ["2026", "2027"]),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Analyze renewal")
    waiting = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert waiting["status"] == "waiting"
    fake_openai.reply("The 2027 renewal is annual.")
    rpc.submit(session, "2027")
    listed = rpc.call("task.list", {"session_id": session})["tasks"]
    assert len(listed) == 1
    assert listed[0]["id"] == waiting["id"]
    assert listed[0]["status"] == "completed"


def test_continue_cannot_bypass_a_protected_login_hold(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    import time

    from tests.api.cloud_computers import name_cloud_computer
    from tests.api.tool_runs import in_computer_use
    from tests.fakes.side_calls import is_side_call

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    name_cloud_computer()
    asked = "Read my account balance"
    start = {
        "subagent_type": "computerUse",
        "description": "The account",
        "prompt": asked,
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start), when=chat)
    fake_openai.reply("Status: blocked\nThe bank asks for a sign-in.", when=in_computer_use)
    fake_openai.reply(ToolCall("RequestTakeOver", {"reason": "Sign in"}), when=chat)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, asked)
    deadline = time.monotonic() + HANG_GUARD
    while (task := rpc.call("task.list", {"session_id": session})["tasks"][0])[
        "status"
    ] != "waiting":
        assert time.monotonic() < deadline, task["status"]
        time.sleep(0.05)
    assert task["wait_reason"] == "sign-in"
    asked_before = len(fake_openai.requests)

    assert rpc.call("task.continue", {"task_id": task["id"]})["accepted"] is False
    assert fake_openai.asked_nothing_new_since(asked_before)


def test_terminal_work_has_a_stable_task_owned_command_identity(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    from tests.api.cloud_computers import name_cloud_computer
    from tests.fakes.fake_openai import ToolCall

    name_cloud_computer()
    fake_openai.reply(ToolCall("Shell", {"command": "printf report"}))
    fake_openai.reply("Report ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make a report in a file")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    starts = [
        request for request in fake_cloud_computer.requests if request.path == "/terminal/start"
    ]
    assert len(starts) == 1
    assert starts[0].body["task_id"] == task["id"]
    assert isinstance(starts[0].body["command_id"], str)


def test_restart_reattaches_to_the_command_instead_of_running_it_again(
    fake_openai: FakeOpenAI,
) -> None:
    from atlas.api.app import create_app
    from tests.api.cloud_computers import name_cloud_computer
    from tests.api.rep_client import rep_client
    from tests.fakes.fake_openai import ToolCall

    name_cloud_computer()
    computer = FakeCloudComputer()
    computer.command_hold = Hold()
    fake_openai.reply(ToolCall("Shell", {"command": "make-report"}))
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                cloud_computer=computer.client(),
                learn_your_voice=False,
                restart_within=0,
            )
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session, "text": "Make the report"})
        computer.command_hold.wait_reached()
    computer.command_hold = None
    final = Hold()
    fake_openai.reply(final, "Report ready.")
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                cloud_computer=computer.client(),
                learn_your_voice=False,
                restart_within=0,
            )
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call("session.resume", {"session_id": session})
        final.wait_reached()
        final.release()
        rpc.events_until_complete()
        task = rpc.call("task.list", {"session_id": session})["tasks"][0]
        assert task["status"] == "completed"
        assert task["result"] == "Report ready."
    assert len([request for request in computer.requests if request.path == "/terminal/start"]) == 1


def test_saved_results_of_an_unfinished_task_survive_the_retention_sweep(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    from datetime import timedelta

    from tests.api.cloud_computers import name_cloud_computer
    from tests.api.tool_runs import browse, in_computer_use, tool_output
    from tests.fakes.side_calls import is_side_call

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    name_cloud_computer()
    page = "\n".join(f"Customer story {n}" for n in range(10000))
    fake_cloud_computer.page("https://acme.com/customers", title="Customers", snapshot=page)
    asked = "Analyze customers"
    start = {
        "subagent_type": "computerUse",
        "description": "Customers",
        "prompt": asked,
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start), when=chat)
    fake_openai.reply(
        ask("Which customer?", ["Acme", "North"]),
        when=chat,
    )
    fake_openai.reply(
        ToolCall("OpenUrl", {"url": "https://acme.com/customers"}, call_id="read-page"),
        when=in_computer_use,
    )
    fake_openai.reply("Status: done\nThe customer stories are saved.", when=in_computer_use)
    waiting = rpc.call("session.create")["session_id"]
    rpc.submit(waiting, asked)
    saved_path = tool_output(fake_openai, "read-page")["saved_as"]
    clock.now += timedelta(days=8)
    browse(
        fake_openai,
        rpc,
        "Research the customers",
        ToolCall("OpenUrl", {"url": "https://acme.com/customers"}),
    )
    fake_openai.reply(
        ToolCall("Read", {"path": saved_path, "offset": 5000, "limit": 3}, call_id="read-saved"),
        when=chat,
    )
    fake_openai.reply("The saved findings are still available.", when=chat)
    rpc.submit(waiting, "Acme")
    result = tool_output(fake_openai, "read-saved")
    assert "error" not in result
    assert "Customer story 5000" in str(result)


def test_an_unknown_command_outcome_waits_instead_of_retrying(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.cloud_computers import name_cloud_computer
    from tests.fakes.fake_openai import ToolCall

    name_cloud_computer()
    fake_cloud_computer.command(
        "charge-customer",
        exit_code=None,
        output="Executor restarted; outcome unknown.",
        status="unknown",
    )
    fake_openai.reply(ToolCall("Shell", {"command": "charge-customer"}))
    fake_openai.reply("This response must not be requested.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Run charge-customer once")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["status"] == "waiting"
    assert task["wait_reason"] == "reconciliation"
    assert len(fake_openai.requests) == 1
    assert rpc.call("task.continue", {"task_id": task["id"]})["accepted"] is False


def test_the_user_can_record_a_known_command_outcome_and_atlas_carries_on_from_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """In a chat the answer reaches Atlas as the user's message and it replies
    (`.scratch/chat-cards/issues/13-did-this-go-through-in-chat.md`); the command never runs
    twice."""
    from tests.api.cloud_computers import name_cloud_computer
    from tests.fakes.fake_openai import ToolCall

    name_cloud_computer()
    fake_cloud_computer.command(
        "make-report",
        exit_code=None,
        output="Executor restarted; outcome unknown.",
        status="unknown",
    )
    fake_openai.reply(ToolCall("Shell", {"command": "make-report"}))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make the report")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    step = task["steps"][0]
    assert step["status"] == "uncertain"
    fake_openai.reply("Report ready: 42 rows.")
    assert rpc.call(
        "task.resolve",
        {
            "task_id": task["id"],
            "call_id": step["call_id"],
            "outcome": "completed",
            "receipt": "I verified report.csv exists and contains 42 rows.",
        },
    )["accepted"]
    rpc.events_until_complete(session_id=session)
    listed = {t["id"]: t for t in rpc.call("task.list", {"session_id": session})["tasks"]}
    asked = listed.pop(task["id"])
    [answered] = listed.values()
    assert answered["status"] == "completed"
    # The turn that asked is over once answered: never left waiting, nor counted as stuck.
    assert asked["status"] == "completed"
    assert "42 rows" in str(conversation(fake_openai.requests[-1]))
    assert len([r for r in fake_cloud_computer.requests if r.path == "/terminal/start"]) == 1


def test_a_quantum_yields_quietly_then_finishes_the_same_task_automatically(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas import paths

    paths.config_file().write_text("execution:\n  iterations: 1\n")
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply("Checked prior records. Next: inspect the renewal date.")
    final = Hold()
    fake_openai.reply(final, "Acme renews in March.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Research Acme's renewal")
    assert events[-1]["payload"]["status"] == "yielded"
    assert events[-1]["payload"]["text"] == ""
    assert not any("Next: inspect" in str(event) for event in events)
    before = rpc.call("task.list", {"session_id": session})["tasks"]
    assert len(before) == 1
    assert before[0]["checkpoint_generation"] == 1
    assert "Next: inspect" in before[0]["checkpoint"]
    assert rpc.call("notification.claim", {"device_id": "checkpoint-test"})["notifications"] == []
    final.wait_reached()
    final.release()
    rpc.events_until_complete()
    after = rpc.call("task.list", {"session_id": session})["tasks"]
    assert after[0]["id"] == before[0]["id"] and after[0]["status"] == "completed"
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert [message["text"] for message in history if message["role"] == "rep"] == [
        "Research Acme's renewal"
    ]
    assert not any("Next: inspect" in message["text"] for message in history)


def test_unchanged_operations_pause_despite_new_call_ids(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    # Refused after the 5th unchanged result; calling it again pauses (Hermes's limits).
    for n in range(7):
        fake_openai.reply(
            ToolCall("SearchPastChats", {"query": "unfindable-acme"}, call_id=f"search-{n}")
        )
    fake_openai.reply("This must never be dispatched.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Find the old Acme conversation")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["status"] == "waiting" and task["wait_reason"] == "stalled"
    assert "SearchPastChats" in task["result"]
    assert len(fake_openai.requests) == 7
    notices = rpc.call("notification.claim", {"device_id": "stall-test"})["notifications"]
    assert len(notices) == 1 and notices[0]["kind"] == "stuck"


# DeepSeek's answer past its account's concurrency limit
# (api-docs.deepseek.com/quick_start/rate_limit): a busy API, tried again like a failing one.
_BUSY = "Rate limit reached for requests"


@pytest.mark.parametrize(("status", "message"), [(503, None), (429, _BUSY)])
def test_temporary_model_failure_retries_after_a_delay_under_the_same_task(
    status: int, message: str | None, fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    from datetime import timedelta

    fake_openai.fail(status, message=message)
    fake_openai.reply("The recovered findings.")
    session = rpc.call("session.create")["session_id"]
    yielded = rpc.submit(session, "Research Acme")
    assert yielded[-1]["payload"]["status"] == "yielded"
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["wait_reason"] == "provider"
    assert len(fake_openai.requests) == 1
    assert rpc.call("notification.claim", {"device_id": "retry-test"})["notifications"] == []
    clock.now += timedelta(seconds=6)
    rpc.events_until_complete()
    recovered = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert recovered["id"] == task["id"] and recovered["status"] == "completed"
    assert len(fake_openai.requests) == 2


def test_a_busy_model_api_is_tried_again_no_sooner_than_it_asked(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import timedelta

    from tests.api.loop_passes import Passes

    wakes = Passes(monkeypatch, "atlas.store.task_progress.wake")
    fake_openai.fail(429, message=_BUSY, headers={"retry-after": "30"})
    fake_openai.reply("The recovered findings.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")

    clock.now += timedelta(seconds=20)
    wakes.wait()
    assert len(fake_openai.requests) == 1
    # Within a tenth past what it asked, so tasks it refused together don't all come back at once.
    clock.now += timedelta(seconds=14)
    rpc.events_until_complete()
    recovered = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert recovered["status"] == "completed"
    assert len(fake_openai.requests) == 2


def test_an_ai_account_out_of_credit_ends_the_turn_saying_so_without_retrying(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.fail(402, message="Insufficient Balance")
    session = rpc.call("session.create")["session_id"]

    done = rpc.submit(session, "Research Acme")[-1]["payload"]

    assert done["status"] == "error"
    assert "out of credit" in done["error"]
    assert "Insufficient Balance" not in done["error"]
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["wait_reason"] != "provider"
    assert len(fake_openai.requests) == 1


def test_a_model_api_busy_for_minutes_pauses_the_work_as_stuck_after_its_sixth_try(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    from datetime import timedelta

    for _ in range(6):
        fake_openai.fail(429, message=_BUSY)
    fake_openai.reply("This must never be dispatched.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    for wait in (5, 10, 20, 40, 80):
        clock.now += timedelta(seconds=wait + 1)
        rpc.events_until_complete()
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["status"] == "waiting" and task["wait_reason"] == "provider-exhausted"
    assert len(fake_openai.requests) == 6


def test_stop_during_an_internal_checkpoint_never_requeues_or_exposes_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas import paths

    paths.config_file().write_text("execution:\n  iterations: 1\n")
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    held = Hold()
    fake_openai.reply("Private progress", held, "must never become a draft")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Research Acme"})
    held.wait_reached()
    rpc.call("session.interrupt", {"session_id": session})
    events = rpc.events_until_complete()
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["status"] == "stopped" and task["stop_requested"]
    assert task["checkpoint_generation"] == 0
    assert not any("Private progress" in str(event) for event in events)
    assert len(fake_openai.requests) == 2


def test_ready_work_beyond_thirty_two_busy_session_candidates_is_not_hidden(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    from contextlib import closing

    from atlas.store import sessions, tasks
    from atlas.store.db import connect

    first = Hold()
    fake_openai.reply(first, "Busy session finished.")
    busy = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": busy, "text": "Long research"})
    first.wait_reached()
    next_run = Hold()
    fake_openai.reply(next_run, "Other research finished.")
    with closing(connect()) as database:
        for index in range(33):
            message_id = sessions.add_message(
                database,
                busy,
                sessions.Message("user", f"Busy queued {index}"),
                now=clock().timestamp(),
            )
            task = tasks.begin(
                database,
                session_id=busy,
                message_id=message_id,
                instruction=f"Busy queued {index}",
                trigger="chat",
                toolset="chat",
                owner="fixture",
                now=clock().timestamp(),
            )
            database.execute(
                "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task.id,)
            )
        sessions.create_session(
            database, "eligible", source="chat", model="gpt-6-luna", now=clock().timestamp()
        )
        message_id = sessions.add_message(
            database,
            "eligible",
            sessions.Message("user", "Other research"),
            now=clock().timestamp(),
        )
        task = tasks.begin(
            database,
            session_id="eligible",
            message_id=message_id,
            instruction="Other research",
            trigger="chat",
            toolset="chat",
            owner="fixture",
            now=clock().timestamp(),
        )
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task.id,)
        )
        database.commit()
    next_run.wait_reached()
    assert "Other research" in task_note(fake_openai.requests[-1])
    next_run.release()
    first.release()


def test_a_yield_moves_behind_other_ready_work_with_one_execution_slot(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas import paths

    paths.config_file().write_text("execution:\n  iterations: 1\n  active_tasks: 1\n")
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    checkpoint = Hold()
    fake_openai.reply(checkpoint, "Acme remaining work.")
    acme = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": acme, "text": "Research Acme"})
    checkpoint.wait_reached()
    globex = rpc.call("session.create")["session_id"]
    queued = rpc.submit(globex, "Research Globex")
    assert "queued" in queued[-1]["payload"]["text"].lower()
    next_run = Hold()
    fake_openai.reply(next_run, "Globex finished.")
    resumed = Hold()
    fake_openai.reply(resumed, "Acme finished.")
    checkpoint.release()
    next_run.wait_reached()
    assert "Research Globex" in task_note(fake_openai.requests[-1])
    next_run.release()
    resumed.wait_reached()
    assert "Research Acme" in task_note(fake_openai.requests[-1])
    resumed.release()


def test_temporary_checkpoint_failure_retries_privately_with_no_tool_dispatch(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas import paths
    from atlas.harness.budget import GRACE_REQUEST

    paths.config_file().write_text("execution:\n  iterations: 1\n")
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    from tests.api.rpc import Json

    def only_checkpoint(body: Json) -> bool:
        return GRACE_REQUEST.split(":")[0] in str(body.get("input", []))

    fake_openai.fail(503, when=only_checkpoint)
    fake_openai.reply("Next: complete research.", when=only_checkpoint)
    fake_openai.reply("Research completed.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Research Acme")
    assert events[-1]["payload"]["status"] == "yielded"
    assert all("Next:" not in str(event) for event in events)
    rpc.events_until_complete()
    checkpoint_calls = [request for request in fake_openai.requests if only_checkpoint(request)]
    assert len(checkpoint_calls) == 2
    assert all(request["tool_choice"] == "none" for request in checkpoint_calls)
    # A private checkpoint's request is never stored: no later call holds it unanswered.
    assert GRACE_REQUEST.split(":")[0] not in str(fake_openai.requests[-1]["input"])
