"""Every kind of run on the user's ChatGPT subscription, not only their chat
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import time
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.harness.budget import GRACE_REQUEST, SUBAGENT_LIMIT_REQUEST
from tests.api.keyless_engine import keyless_engine, went_on
from tests.api.rpc import Rpc
from tests.fakes.fake_codex import Call, FakeCodex, Started, Step
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

REPORT = "Acme renews in March."
RESEARCH: Json = {"subagent_type": "executor", "description": "Research", "prompt": "Research Acme"}


def _said(content: str, call_id: str = "call_send") -> Call:
    return Call("SendToUser", {"content": content, "end_turn": True}, call_id)


def _child(started: Started) -> bool:
    return "Your assignment:" in started.prompt


def _reported(started: Started) -> bool:
    return not _child(started) and REPORT in started.prompt


def _runs(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.requests if not is_side_call(body)]


def _settled(rpc: Rpc, task_id: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        task = rpc.call("task.list", {"task_id": task_id})["tasks"][0]
        if task["status"] in {"completed", "failed", "waiting", "stopped"}:
            return task
        time.sleep(0.01)
    raise AssertionError("the run did not settle")


def test_a_routines_run_runs_on_codex_with_its_own_tools_and_brings_no_card(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_codex.turn(
        Step(Call("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        Step("Nothing changed."),
    )

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]

    assert _settled(rpc, task_id)["status"] == "completed"
    [run] = fake_codex.runs
    assert "Check shipping changes" in run.prompt
    assert "UpdateRoutineProgress" in run.tools and "SendToUser" not in run.tools
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("routine.list")["routines"][0]["checks"][0]["outcome"] == "quiet"
    assert _runs(fake_openai) == []


def test_a_subagent_runs_on_codex_and_its_report_wakes_its_parent(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(
        Step(Call("Task", RESEARCH, "call_task")),
        Step(_said("Researching Acme in the background.", "call_on_it")),
    )
    fake_codex.turn(Step(REPORT), when=_child)
    fake_codex.turn(Step(_said("Acme renews in March, per the research.")), when=_reported)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")
    events = rpc.events_until_complete(session_id=session)

    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme renews in March, per the research."
    ]
    parent, child = fake_codex.runs
    assert _child(child) and "Research Acme" in child.prompt
    assert "SendToUser" in parent.tools and "SendToUser" not in child.tools
    assert "Task" not in child.tools
    assert REPORT in parent.prompts[-1]
    [helper] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    assert helper["status"] == "completed"
    assert _runs(fake_openai) == []


def test_a_parent_on_codex_waits_for_its_subagent_inside_the_call(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    waited = {**RESEARCH, "run_in_background": False}
    fake_codex.turn(Step(Call("Task", waited, "call_task")), Step(_said("Acme renews in March.")))
    fake_codex.turn(Step(REPORT), when=_child)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Find out when Acme renews")

    answered = str(fake_codex.runs[0].answers["call_task"]["contentItems"][0]["text"])
    assert '"status": "completed"' in answered and REPORT in answered
    assert events[-1]["payload"]["status"] == "complete"


@pytest.fixture
def short(isolated_home: Path) -> None:
    (isolated_home / "config.yaml").write_text(
        "model: chatgpt-subscription\n"
        "execution:\n  iterations: 3\n  subagent_calls: 4\n  check_in_calls: 40\n"
    )


@pytest.mark.usefixtures("short")
def test_a_subagent_on_codex_checkpoints_then_reports_at_its_limit(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(
        Step(Call("Task", RESEARCH, "call_task")),
        Step(_said("Researching Acme in the background.", "call_on_it")),
    )
    for first in (True, False):
        searches = [Step(Call("SearchPastChats", {"query": f"acme {n} {first}"})) for n in range(4)]
        fake_codex.turn(*searches, when=_child)
    fake_codex.answer(
        "Checkpoint: three searches on Acme.", when=lambda c: GRACE_REQUEST in c.prompt
    )
    fake_codex.answer(REPORT, when=lambda c: SUBAGENT_LIMIT_REQUEST in c.prompt)
    fake_codex.turn(Step(_said("The helper ran out of room.")), when=_reported)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")
    rpc.events_until_complete(session_id=session)

    first, second = [s for s in fake_codex.runs if _child(s)]
    assert first.played == second.played == 3
    assert first.interrupted and len(first.answers) == 3
    assert "Checkpoint: three searches on Acme." in second.prompt
    woken = fake_codex.runs[0]
    assert (
        "Stopped at its limit of 4 model calls" in woken.prompts[-1] and REPORT in woken.prompts[-1]
    )
    [helper] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    assert (helper["status"], helper["wait_reason"]) == ("completed", None)


def test_a_compose_press_on_codex_says_its_kind_and_never_shows_its_tag_line(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(Step("[to type]\nThursday works for me."))
    screen = {
        "app": "Google Chrome",
        "title": "Re: Pricing for Q4 - priya@acme.com - Gmail",
        "url": "https://mail.google.com/mail/u/0/#inbox/FMfcgzQXJWhvbRCnzQ",
        "selection": "Could we move our call to Thursday?",
    }

    rpc.call("compose.submit", {"instruction": "reply saying Thursday works", "screen": screen})
    events = rpc.events_until_complete()

    assert events[-1]["payload"]["text"] == "Thursday works for me."
    assert events[-1]["payload"]["to_type"] is True
    [press] = fake_codex.runs
    assert "reply saying Thursday works" in press.prompt


def test_a_turn_that_works_on_the_plan_lets_work_held_for_the_model_go_on(
    fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Chosen in config.yaml, the way in without the app, the plan's working turns never told the
    # held work: it went on one a minute, and the health line still said there was no AI.
    config.save_line("model", "null")
    fake_codex.turn(Step(_said("Done on the plan.")))
    fake_codex.turn(Step(_said("The held one, on the plan.")))
    with keyless_engine(monkeypatch) as rpc:
        rpc.submit(rpc.call("session.create")["session_id"], "Before any model is chosen")
        [held] = rpc.call("task.list")["tasks"]
        assert (held["status"], held["wait_reason"]) == ("waiting", "model")

        config.save_line("model", "chatgpt-subscription")
        rpc.submit(rpc.call("session.create")["session_id"], "On the plan")

        assert went_on(rpc, held["id"]) == "completed", "held work waits on a plan that works"
        assert rpc.call("model.health")["problem"] is None


def test_codex_chat_receives_delegation_nudges_after_two_rounds_and_on_handoff(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    from atlas.harness.delegating_prompt import DELEGATE_NOW, HANDED_OFF

    fake_codex.turn(
        Step(Call("SearchRolodex", {"words": "Acme"}, "call_one")),
        Step(Call("SearchRolodex", {"words": "Globex"}, "call_two")),
        Step(Call("SearchRolodex", {"words": "Contoso"}, "call_three")),
        Step(_said("Checked all three.")),
    )
    rpc.submit(rpc.call("session.create")["session_id"], "Review Acme, Globex and Contoso")

    chat = fake_codex.runs[-1]
    assert DELEGATE_NOW not in chat.answers["call_one"]["contentItems"][0]["text"]
    assert DELEGATE_NOW in chat.answers["call_two"]["contentItems"][0]["text"]
    assert DELEGATE_NOW not in chat.answers["call_three"]["contentItems"][0]["text"]

    fake_codex.turn(
        Step(Call("Task", RESEARCH, "call_task")),
        Step(_said("Researching Acme.", "call_on_it")),
    )
    fake_codex.turn(Step(REPORT), when=_child)
    fake_codex.turn(Step(_said("Acme renews in March.")), when=_reported)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    rpc.events_until_complete(session_id=session)

    parent = next(s for s in fake_codex.runs if "call_task" in s.answers)
    assert HANDED_OFF in parent.answers["call_task"]["contentItems"][0]["text"]


def test_a_codex_run_can_update_its_todo_checklist(rpc: Rpc, fake_codex: FakeCodex) -> None:
    fake_codex.turn(
        Step(Call("GetDynamicTools", {"namespace": "atlas", "toolName": "TodoWrite"}, "call_get")),
        Step(
            Call(
                "CallDynamicTool",
                {
                    "namespace": "atlas",
                    "toolName": "TodoWrite",
                    "arguments": {
                        "merge": True,
                        "todos": [{"id": "check", "content": "Check fares", "status": "completed"}],
                    },
                },
                "call_todo",
            )
        ),
        Step(_said("Done.")),
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Track the fare check")

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    answer = str(fake_codex.runs[-1].answers["call_todo"]["contentItems"][0]["text"])
    assert "checklist update rejected" not in answer
    assert [item["text"] for item in task["todos"]["items"]] == ["Check fares"]


def test_a_background_codex_run_defers_for_retry_after_transient_codex_drop(
    rpc: Rpc, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.harness import codex_turns
    from atlas.harness.codex_app_server import CodexBroke

    turn_cls = codex_turns._Turn  # pyright: ignore[reportPrivateUsage] - injects startup drop
    original_start = turn_cls._start  # pyright: ignore[reportPrivateUsage] - calls real start on retry
    dropped = {"once": False}

    async def flaky_start(self: Any, codex: Any, body: Any) -> None:
        if not dropped["once"]:
            dropped["once"] = True
            raise CodexBroke("Codex subprocess exited unexpectedly")
        await original_start(self, codex, body)

    monkeypatch.setattr(turn_cls, "_start", flaky_start)

    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_codex.turn(
        Step(Call("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        Step("Nothing changed."),
    )

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    settled = _settled(rpc, task_id)
    assert settled["status"] == "waiting"
    assert settled["wait_reason"] == "provider"


def test_a_comeback_codex_run_defers_for_retry_after_transient_account_read_failure(
    rpc: Rpc, fake_codex: FakeCodex, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import closing

    from atlas.harness import codex_turns
    from atlas.harness.codex_app_server import CodexBroke
    from atlas.store import db
    from tests.api.comeback_chats import at, turn_of, wait_until
    from tests.api.open_item_writes import file_call

    config.save_rep_timezone("UTC")
    clock.now = at(8)
    raw_args = file_call(
        {
            "action": "add",
            "goal_key": "nightly-ui-check",
            "text": "Restore Atlas nightly UI exploration",
            "done_when": "Green on main.",
            "next": "Check workflow run.",
            "waiting_on": "atlas",
            "check_at": at(9).timestamp(),
            "check_reason": "check the nightly run",
            "evidence": "Tracked from chat.",
        }
    )
    add_args = raw_args({}) if callable(raw_args) else raw_args
    assert isinstance(add_args, dict)
    fake_codex.turn(
        Step(Call("UpdateOpenItems", add_args, "call_add_item")),
        Step(_said("I will keep an eye on the nightly UI check.")),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Watch the nightly UI check")
    with closing(db.connect()) as database:
        item_id = str(
            database.execute(
                "SELECT id FROM open_items ORDER BY created_at DESC LIMIT 1"
            ).fetchone()[0]
        )

    original_start_process = codex_turns.start_codex_process
    original_check_account = codex_turns.check_account
    failed_once = {"done": False}

    async def flaky_start_process(*args: Any, **kwargs: Any) -> Any:
        if not failed_once["done"]:
            failed_once["done"] = True
            raise CodexBroke("Codex refused account/read: workspace routing discovery failed")
        return await original_start_process(*args, **kwargs)

    async def flaky_check_account(*args: Any, **kwargs: Any) -> Any:
        if not failed_once["done"]:
            failed_once["done"] = True
            raise CodexBroke("Codex refused account/read: workspace routing discovery failed")
        return await original_check_account(*args, **kwargs)

    monkeypatch.setattr(codex_turns, "start_codex_process", flaky_start_process)
    monkeypatch.setattr(codex_turns, "check_account", flaky_check_account)

    fake_codex.turn(Step("Nothing changed."))
    clock.now = at(9, 5)
    wait_until(lambda: turn_of(item_id) is not None)
    comeback = turn_of(item_id)
    assert comeback is not None

    settled = _settled(rpc, comeback.id)
    assert settled["status"] == "waiting"
    assert settled["wait_reason"] == "provider"
