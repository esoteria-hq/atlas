"""Every kind of run on the user's Claude subscription, not only their chat
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import time
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.harness.budget import GRACE_REQUEST, SUBAGENT_LIMIT_REQUEST
from atlas.harness.claude_subscription import NEEDS_A_KEY
from tests.api.keyless_engine import keyless_engine, went_on
from tests.api.message_uploads import PIXEL, upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.fakes.fake_claude import FakeClaude, Session, Step, Use
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

REPORT = "Acme renews in March."
RESEARCH: Json = {"subagent_type": "executor", "description": "Research", "prompt": "Research Acme"}


def _atlas(name: str, arguments: Json, call_id: str | None = None) -> Use:
    return Use(f"mcp__atlas__{name}", arguments, call_id)


def _said(content: str, call_id: str = "toolu_send") -> Use:
    return _atlas("SendToUser", {"content": content, "end_turn": True}, call_id)


def _child(session: Session) -> bool:
    return "Your assignment:" in session.prompt


def _reported(session: Session) -> bool:
    return not _child(session) and REPORT in session.prompt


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


def test_a_routines_run_runs_on_claude_with_its_own_tools_and_brings_no_card(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_claude.turn(
        Step(_atlas("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        Step("Nothing changed."),
    )

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]

    assert _settled(rpc, task_id)["status"] == "completed"
    [run] = fake_claude.sessions
    assert "Check shipping changes" in run.prompt
    assert "UpdateRoutineProgress" in run.tools and "SendToUser" not in run.tools
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("routine.list")["routines"][0]["checks"][0]["outcome"] == "quiet"
    assert _runs(fake_openai) == []


def test_a_subagent_runs_on_claude_and_its_report_wakes_its_parent(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        Step(_atlas("Task", RESEARCH, "toolu_task")),
        Step(_said("Researching Acme in the background.", "toolu_on_it")),
    )
    fake_claude.turn(Step(REPORT), when=_child)
    fake_claude.turn(Step(_said("Acme renews in March, per the research.")), when=_reported)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")
    events = rpc.events_until_complete(session_id=session)

    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme renews in March, per the research."
    ]
    parent, child = fake_claude.sessions
    assert _child(child) and "Research Acme" in child.prompt
    assert "SendToUser" in parent.tools and "SendToUser" not in child.tools
    assert "Task" not in child.tools
    assert REPORT in parent.prompts[-1]
    [helper] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    assert helper["status"] == "completed"
    assert _runs(fake_openai) == []


def test_a_parent_on_claude_waits_for_its_subagent_inside_the_call(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    waited = {**RESEARCH, "run_in_background": False}
    fake_claude.turn(
        Step(_atlas("Task", waited, "toolu_task")),
        Step(_said("Acme renews in March.")),
    )
    fake_claude.turn(Step(REPORT), when=_child)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Find out when Acme renews")

    answered = fake_claude.sessions[0].answers["toolu_task"]
    assert '"status": "completed"' in answered and REPORT in answered
    assert events[-1]["payload"]["status"] == "complete"


@pytest.fixture
def short(isolated_home: Path) -> None:
    (isolated_home / "config.yaml").write_text(
        "model: claude-subscription\n"
        "execution:\n  iterations: 3\n  subagent_calls: 4\n  check_in_calls: 40\n"
    )


@pytest.mark.usefixtures("short")
def test_a_subagent_on_claude_checkpoints_then_reports_at_its_limit(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        Step(_atlas("Task", RESEARCH, "toolu_task")),
        Step(_said("Researching Acme in the background.", "toolu_on_it")),
    )
    for first in (True, False):
        searches = [
            Step(_atlas("SearchPastChats", {"query": f"acme {n} {first}"})) for n in range(4)
        ]
        fake_claude.turn(*searches, when=_child)
    fake_claude.answer(
        "Checkpoint: three searches on Acme.", when=lambda c: GRACE_REQUEST in c.prompt
    )
    fake_claude.answer(REPORT, when=lambda c: SUBAGENT_LIMIT_REQUEST in c.prompt)
    fake_claude.turn(Step(_said("The helper ran out of room.")), when=_reported)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")
    rpc.events_until_complete(session_id=session)

    first, second = [s for s in fake_claude.sessions if _child(s)]
    assert first.played == second.played == 3
    assert first.options.max_turns == 3
    assert "Checkpoint: three searches on Acme." in second.prompt
    woken = fake_claude.sessions[0]
    assert (
        "Stopped at its limit of 4 model calls" in woken.prompts[-1] and REPORT in woken.prompts[-1]
    )
    [helper] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    assert (helper["status"], helper["wait_reason"]) == ("completed", None)


def test_a_compose_press_on_claude_says_its_kind_and_never_shows_its_tag_line(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(Step("[to type]\nThursday works for me."))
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
    [press] = fake_claude.sessions
    assert "reply saying Thursday works" in press.prompt


def test_a_picture_read_on_the_plan_with_no_key_looks_through_claude(
    fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    fake_claude.answer(
        "A business card for Dana Park at Acme.", when=lambda call: bool(call.messages)
    )
    with keyless_engine(monkeypatch) as rpc:
        session = rpc.call("session.create")["session_id"]
        card = upload(rpc, session, "card.png", PIXEL, "image/png")
        read = {"namespace": "atlas", "toolName": "ReadMessageFile", "arguments": {"file_id": card}}
        fake_claude.turn(
            Step(_atlas("CallDynamicTool", read, "toolu_read")),
            Step(_said("It's Dana Park's card.")),
        )

        send(rpc, session, "What does this card say?", [card])

    [chat] = fake_claude.sessions
    assert "Dana Park" in chat.answers["toolu_read"]
    assert NEEDS_A_KEY not in chat.answers["toolu_read"]
    assert any(
        msg["message"]["content"][1]["type"] == "image"
        for call in fake_claude.calls
        for msg in call.messages
    )
    tried = [r.getMessage() for r in caplog.records if "no model key" in r.getMessage()]
    assert tried == [], "vision on the Claude plan tries no missing API key"


def test_a_turn_that_works_on_the_plan_lets_work_held_for_the_model_go_on(
    fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Chosen in config.yaml, the way in without the app, the plan's working turns never told the
    # held work: it went on one a minute, and the health line still said there was no AI.
    config.save_line("model", "null")
    fake_claude.turn(Step(_said("Done on the plan.")))
    fake_claude.turn(Step(_said("The held one, on the plan.")))
    with keyless_engine(monkeypatch) as rpc:
        rpc.submit(rpc.call("session.create")["session_id"], "Before any model is chosen")
        [held] = rpc.call("task.list")["tasks"]
        assert (held["status"], held["wait_reason"]) == ("waiting", "model")

        config.save_line("model", "claude-subscription")
        rpc.submit(rpc.call("session.create")["session_id"], "On the plan")

        assert went_on(rpc, held["id"]) == "completed", "held work waits on a plan that works"
        assert rpc.call("model.health")["problem"] is None


def test_claude_chat_receives_delegation_nudges_after_two_rounds_and_on_handoff(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    from atlas.harness.delegating_prompt import DELEGATE_NOW, HANDED_OFF

    fake_claude.turn(
        Step(_atlas("SearchRolodex", {"words": "Acme"}, "toolu_one")),
        Step(_atlas("SearchRolodex", {"words": "Globex"}, "toolu_two")),
        Step(_atlas("SearchRolodex", {"words": "Contoso"}, "toolu_three")),
        Step(_said("Checked all three.")),
    )
    rpc.submit(rpc.call("session.create")["session_id"], "Review Acme, Globex and Contoso")

    chat = fake_claude.sessions[-1]
    assert DELEGATE_NOW not in chat.answers["toolu_one"]
    assert DELEGATE_NOW in chat.answers["toolu_two"]
    assert DELEGATE_NOW not in chat.answers["toolu_three"]

    fake_claude.turn(
        Step(_atlas("SendToUser", {"content": "Checking."}, "toolu_ack")),
        Step(_atlas("SearchRolodex", {"words": "Acme"}, "toolu_w1")),
        Step(_atlas("SearchRolodex", {"words": "Globex"}, "toolu_w2")),
        Step(_said("Checked both.")),
    )
    rpc.submit(rpc.call("session.create")["session_id"], "Check Acme and Globex")

    with_ack = fake_claude.sessions[-1]
    assert DELEGATE_NOW not in with_ack.answers["toolu_ack"]
    assert DELEGATE_NOW not in with_ack.answers["toolu_w1"]
    assert DELEGATE_NOW in with_ack.answers["toolu_w2"]

    fake_claude.turn(
        Step(_atlas("Task", RESEARCH, "toolu_task")),
        Step(_said("Researching Acme.", "toolu_on_it")),
    )
    fake_claude.turn(Step(REPORT), when=_child)
    fake_claude.turn(Step(_said("Acme renews in March.")), when=_reported)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    rpc.events_until_complete(session_id=session)

    parent = next(s for s in fake_claude.sessions if "toolu_task" in s.answers)
    assert HANDED_OFF in parent.answers["toolu_task"]


def test_a_claude_run_can_update_its_todo_checklist(rpc: Rpc, fake_claude: FakeClaude) -> None:
    fake_claude.turn(
        Step(
            _atlas("GetDynamicTools", {"namespace": "atlas", "toolName": "TodoWrite"}, "toolu_get")
        ),
        Step(
            _atlas(
                "CallDynamicTool",
                {
                    "namespace": "atlas",
                    "toolName": "TodoWrite",
                    "arguments": {
                        "merge": True,
                        "todos": [{"id": "check", "content": "Check fares", "status": "completed"}],
                    },
                },
                "toolu_todo",
            )
        ),
        Step(_said("Done.")),
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Track the fare check")

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert "checklist update rejected" not in fake_claude.sessions[-1].answers["toolu_todo"]
    assert [item["text"] for item in task["todos"]["items"]] == ["Check fares"]
