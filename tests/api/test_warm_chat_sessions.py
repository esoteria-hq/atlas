"""End-to-end API tests for warm interactive chat sessions across turns on Claude and Codex."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from claude_agent_sdk import ClaudeSDKError

from atlas.harness import warm_chat_sessions
from atlas.harness.codex_app_server import CodexBroke
from atlas.harness.codex_turns import ON_AN_API_KEY
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_claude import MODEL as CLAUDE_MODEL
from tests.fakes.fake_claude import FakeClaude, Use
from tests.fakes.fake_claude import Step as ClaudeStep
from tests.fakes.fake_codex import MODEL as CODEX_MODEL
from tests.fakes.fake_codex import Call, FakeCodex
from tests.fakes.fake_codex import Step as CodexStep

type Json = dict[str, Any]

LOOKUP: Json = {"words": "Dana"}
ANSWER = "I couldn't find Dana in your Rolodex yet."


def _claude_atlas(name: str, arguments: Json, call_id: str | None = None) -> Use:
    return Use(f"mcp__atlas__{name}", arguments, call_id)


def _claude_said(content: str, call_id: str = "toolu_send") -> Use:
    return _claude_atlas("SendToUser", {"content": content, "end_turn": True}, call_id)


def _codex_said(content: str, call_id: str = "call_send") -> Call:
    return Call("SendToUser", {"content": content, "end_turn": True}, call_id)


def _sent(events: list[Json]) -> list[str]:
    return [e["payload"]["content"] for e in events if e["type"] == "message.sent"]


def test_claude_chat_reuses_warm_session_across_turns_with_delta_prompt_and_tools(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    fake_claude.turn(
        ClaudeStep(_claude_atlas("SearchRolodex", LOOKUP, "toolu_look_1")),
        ClaudeStep(_claude_said(ANSWER, "toolu_send_1")),
    )
    fake_claude.turn(
        ClaudeStep(_claude_atlas("SearchRolodex", {"words": "Sam"}, "toolu_look_2")),
        ClaudeStep(_claude_said("No Sam either.", "toolu_send_2")),
    )
    session = rpc.call("session.create")["session_id"]

    first = rpc.submit(session, "Who is Dana?")
    clock.now += timedelta(seconds=60)
    second = rpc.submit(session, "What about Sam?")

    assert _sent(first) == [ANSWER]
    assert _sent(second) == ["No Sam either."]
    [claude] = fake_claude.sessions
    assert len(claude.prompts) == 2
    assert "Who is Dana?" in claude.prompts[0]
    assert "What about Sam?" in claude.prompts[1]
    assert "The chat so far" not in claude.prompts[1]
    assert ANSWER not in claude.prompts[1]
    assert '<atlas_called tool="SearchRolodex">' not in claude.prompts[1]
    assert '"atlas_source"' in claude.answers["toolu_look_2"]
    with connect() as database:
        ran_on = [
            model
            for (model,) in database.execute(
                "SELECT model FROM runs WHERE session_id = ? ORDER BY id", (session,)
            )
        ]
    assert ran_on == [CLAUDE_MODEL, CLAUDE_MODEL]


def test_claude_chat_falls_back_to_cold_session_after_idle_ttl_expiry(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    fake_claude.turn(
        ClaudeStep(_claude_atlas("SearchRolodex", LOOKUP, "toolu_look")),
        ClaudeStep(_claude_said(ANSWER)),
    )
    fake_claude.turn(ClaudeStep(_claude_said("Then add her when you meet her.", "toolu_again")))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana?")
    clock.now += timedelta(seconds=301)
    events = rpc.submit(session, "OK, what now?")

    assert _sent(events) == ["Then add her when you meet her."]
    assert len(fake_claude.sessions) == 2
    assert fake_claude.sessions[0].closed
    later = fake_claude.sessions[1].prompt
    assert "Who is Dana?" in later and ANSWER in later and "OK, what now?" in later
    assert '<atlas_called tool="SearchRolodex">' in later


@pytest.mark.parametrize(
    ("chat_mode", "long_from", "sessions"),
    [("direct", 1500, 1), ("direct", 1501, 2), (None, 1500, 2)],
    ids=["a long chat", "a short chat", "a chat that answers through SendToUser"],
)
def test_only_a_long_chat_goes_on_in_the_same_claude_session_after_half_an_hour(
    rpc: Rpc,
    fake_claude: FakeClaude,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    chat_mode: str | None,
    long_from: int,
    sessions: int,
) -> None:
    monkeypatch.setattr(warm_chat_sessions, "LONG_CHAT_TOKENS", long_from)
    monkeypatch.setattr(warm_chat_sessions, "SLEPT_AFTER_SECONDS", 3600.0)
    for words, call_id in ((ANSWER, "toolu_send_1"), ("Then add her.", "toolu_send_2")):
        fake_claude.turn(
            ClaudeStep(words if chat_mode == "direct" else _claude_said(words, call_id))
        )
    session = rpc.call("session.create", {"chat_mode": chat_mode})["session_id"]

    rpc.submit(session, "Who is Dana?")
    clock.now += timedelta(minutes=30)
    events = rpc.submit(session, "OK, what now?")

    assert "Then add her." in json.dumps(events)
    assert len(fake_claude.sessions) == sessions
    last = fake_claude.sessions[-1].prompt
    assert "OK, what now?" in last
    assert ("The chat so far" in last) == (sessions == 2)


def test_claude_chat_retries_cold_when_warm_client_dies_before_next_turn(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: Any
) -> None:
    fake_claude.turn(ClaudeStep(_claude_said(ANSWER, "toolu_send_1")))
    fake_claude.turn(ClaudeStep(_claude_said("Recovered cleanly.", "toolu_send_2")))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana?")
    first_client = fake_claude.clients[0]

    async def broken_query(_prompt: Any) -> None:
        raise ClaudeSDKError("process exited while parked")

    monkeypatch.setattr(first_client, "query", broken_query)

    events = rpc.submit(session, "Still there?")

    assert _sent(events) == ["Recovered cleanly."]
    assert events[-1]["payload"]["status"] == "complete"
    assert len(fake_claude.sessions) == 2
    assert fake_claude.sessions[0].closed
    assert "Who is Dana?" in fake_claude.sessions[1].prompt
    assert "Still there?" in fake_claude.sessions[1].prompt


def test_codex_chat_reuses_warm_session_across_turns_with_delta_prompt_and_tools(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    fake_codex.turn(
        CodexStep(Call("SearchRolodex", LOOKUP, "call_look_1")),
        CodexStep(_codex_said(ANSWER, "call_send_1")),
    )
    fake_codex.turn(
        CodexStep(Call("SearchRolodex", {"words": "Sam"}, "call_look_2")),
        CodexStep(_codex_said("No Sam either.", "call_send_2")),
    )
    session = rpc.call("session.create")["session_id"]

    first = rpc.submit(session, "Who is Dana?")
    clock.now += timedelta(seconds=60)
    second = rpc.submit(session, "What about Sam?")

    assert _sent(first) == [ANSWER]
    assert _sent(second) == ["No Sam either."]
    [codex] = fake_codex.runs
    assert len(codex.prompts) == 2
    assert "Who is Dana?" in codex.prompts[0]
    assert "What about Sam?" in codex.prompts[1]
    assert "The chat so far" not in codex.prompts[1]
    assert ANSWER not in codex.prompts[1]
    assert '<atlas_called tool="SearchRolodex">' not in codex.prompts[1]
    assert "call_look_2" in codex.answers
    with connect() as database:
        ran_on = [
            model
            for (model,) in database.execute(
                "SELECT model FROM runs WHERE session_id = ? ORDER BY id", (session,)
            )
        ]
    assert ran_on == [CODEX_MODEL, CODEX_MODEL]


def test_codex_chat_falls_back_to_cold_session_after_idle_ttl_expiry(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    fake_codex.turn(
        CodexStep(Call("SearchRolodex", LOOKUP, "call_look")),
        CodexStep(_codex_said(ANSWER)),
    )
    fake_codex.turn(CodexStep(_codex_said("Then add her when you meet her.", "call_again")))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana?")
    clock.now += timedelta(seconds=301)
    events = rpc.submit(session, "OK, what now?")

    assert _sent(events) == ["Then add her when you meet her."]
    assert len(fake_codex.runs) == 2
    assert fake_codex.runs[0].closed
    later = fake_codex.runs[1].prompt
    assert "Who is Dana?" in later and ANSWER in later and "OK, what now?" in later
    assert '<atlas_called tool="SearchRolodex">' in later


def test_codex_chat_retries_cold_when_warm_server_dies_before_next_turn(
    rpc: Rpc, fake_codex: FakeCodex, monkeypatch: Any
) -> None:
    fake_codex.turn(CodexStep(_codex_said(ANSWER, "call_send_1")))
    fake_codex.turn(CodexStep(_codex_said("Recovered cleanly.", "call_send_2")))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana?")
    first_server = fake_codex.servers[0]

    async def broken_send(_message: Json) -> None:
        raise CodexBroke("process exited while parked")

    monkeypatch.setattr(first_server, "send", broken_send)

    events = rpc.submit(session, "Still there?")

    assert _sent(events) == ["Recovered cleanly."]
    assert events[-1]["payload"]["status"] == "complete"
    assert len(fake_codex.runs) == 2
    assert fake_codex.runs[0].closed
    assert "Who is Dana?" in fake_codex.runs[1].prompt
    assert "Still there?" in fake_codex.runs[1].prompt


def test_codex_chat_refuses_if_account_switched_to_api_key_between_turns(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(CodexStep(_codex_said(ANSWER, "call_send_1")))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana?")
    fake_codex.account = "apiKey"

    events = rpc.submit(session, "Second turn on API key?")

    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == ON_AN_API_KEY
    assert fake_codex.runs[0].closed


def test_effort_change_evicts_warm_claude_session_and_reopens_with_new_effort(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(ClaudeStep(_claude_said(ANSWER, "toolu_send_1")))
    fake_claude.turn(ClaudeStep(_claude_said("Low effort reply.", "toolu_send_2")))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana?")
    rpc.call("model_key.set_effort", {"effort": "low"})
    events = rpc.submit(session, "Try again with low effort")

    assert _sent(events) == ["Low effort reply."]
    assert len(fake_claude.sessions) == 2
    assert fake_claude.sessions[0].closed
    assert fake_claude.sessions[1].options.effort == "low"


def test_session_delete_closes_parked_warm_session(rpc: Rpc, fake_claude: FakeClaude) -> None:
    fake_claude.turn(ClaudeStep(_claude_said(ANSWER, "toolu_send_1")))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana?")
    assert not fake_claude.sessions[0].closed

    rpc.call("session.delete", {"session_id": session})

    assert fake_claude.sessions[0].closed


def test_routine_run_does_not_park_warm_session(rpc: Rpc, fake_claude: FakeClaude) -> None:
    from tests.waits import until

    routine = rpc.call(
        "routine.save",
        {
            "name": "Morning check",
            "instruction": "Check morning updates",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_claude.turn(
        ClaudeStep(_claude_atlas("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        ClaudeStep("Nothing changed."),
    )
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    until(
        lambda: (
            rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"]
            in {"completed", "failed", "waiting", "stopped"}
        )
    )

    [run] = fake_claude.sessions
    assert run.closed


def test_card_discussion_reuses_warm_claude_session_across_turns(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    from tests.api.atlas_card_results import RESULT
    from tests.waits import until

    routine = rpc.call(
        "routine.save",
        {
            "name": "Weekly prospects",
            "instruction": "Find prospects",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_claude.turn(
        ClaudeStep(_claude_atlas("PublishResultCard", RESULT, "toolu_pub")),
        ClaudeStep("Found three prospects."),
    )
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    until(lambda: rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"] == "completed")
    assert fake_claude.sessions[0].closed

    fake_claude.turn(
        ClaudeStep("Noted."),
        when=lambda s: "report from the user's background work" in s.prompt,
    )
    fake_claude.turn(
        ClaudeStep("No financial risk."),
        when=lambda s: "Assess the prepared card" in s.prompt,
    )
    fake_claude.turn(
        ClaudeStep("They each hired a sales lead."),
        when=lambda s: "Why these three?" in s.prompt,
    )
    fake_claude.turn(
        ClaudeStep("Acme is the largest."),
        when=lambda s: "Which one is largest?" in s.prompt,
    )
    asked = rpc.call("execution.ask", {"task_id": task_id, "text": "Why these three?"})
    discussion_session = asked["session_id"]
    until(
        lambda: (
            len(
                [
                    t
                    for t in rpc.call("task.list")["tasks"]
                    if t["session_id"] == discussion_session and t["status"] == "completed"
                ]
            )
            == 1
        )
    )

    clock.now += timedelta(seconds=60)
    rpc.call("execution.ask", {"task_id": task_id, "text": "Which one is largest?"})
    until(
        lambda: (
            len(
                [
                    t
                    for t in rpc.call("task.list")["tasks"]
                    if t["session_id"] == discussion_session and t["status"] == "completed"
                ]
            )
            == 2
        )
    )

    discussions = [
        s for s in fake_claude.sessions if s.prompts and "Why these three?" in s.prompts[0]
    ]
    assert len(discussions) == 1
    assert len(discussions[0].prompts) == 2
    assert "Which one is largest?" in discussions[0].prompts[1]
    assert "The chat so far" not in discussions[0].prompts[1]


def test_resumed_subagent_reuses_warm_claude_session(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    from tests.waits import until

    research: Json = {
        "subagent_type": "executor",
        "description": "Renewals",
        "prompt": "Find Acme renewal.",
    }
    fake_claude.turn(
        ClaudeStep(_claude_atlas("Task", research, "toolu_task_1")),
        ClaudeStep(_claude_said("Checking Acme.", "toolu_on_it_1")),
    )
    fake_claude.turn(
        ClaudeStep("Acme renews in March."),
        when=lambda s: "Find Acme renewal." in s.prompt,
    )
    fake_claude.turn(
        ClaudeStep(_claude_said("Acme renews in March.", "toolu_done_1")),
        when=lambda s: "Acme renews in March." in s.prompt,
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Check Acme renewal")
    rpc.events_until_complete(session_id=session)
    [first_child] = until(
        lambda: [
            t
            for t in rpc.call("task.list")["tasks"]
            if t["parent_id"] and t["status"] == "completed"
        ]
    )

    clock.now += timedelta(seconds=60)
    resumed_args: Json = {
        "subagent_type": "executor",
        "description": "Renewals",
        "prompt": "Now check Globex renewal.",
        "resume": first_child["id"],
    }
    fake_claude.turn(
        ClaudeStep(_claude_atlas("Task", resumed_args, "toolu_task_2")),
        ClaudeStep(_claude_said("Checking Globex too.", "toolu_on_it_2")),
        when=lambda s: "And Globex?" in s.prompt,
    )
    fake_claude.turn(
        ClaudeStep("Globex renews in June."),
        when=lambda s: "Now check Globex renewal." in s.prompt,
    )
    fake_claude.turn(
        ClaudeStep(_claude_said("Globex renews in June.", "toolu_done_2")),
        when=lambda s: "Globex renews in June." in s.prompt,
    )
    rpc.submit(session, "And Globex?")
    rpc.events_until_complete(session_id=session)

    children = [s for s in fake_claude.sessions if "Your assignment:" in s.prompts[0]]
    assert len(children) == 1
    assert len(children[0].prompts) == 2
    assert "Now check Globex renewal." in children[0].prompts[1]
    assert "The chat so far" not in children[0].prompts[1]


def test_routine_waiting_on_subagent_reuses_warm_claude_session_then_closes(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    from tests.waits import until

    routine = rpc.call(
        "routine.save",
        {
            "name": "Deep check",
            "instruction": "Delegate Acme lookup and summarize",
            "trigger": {"kind": "schedule", "cron": "0 17 * * *"},
        },
    )["routine"]
    research: Json = {
        "subagent_type": "executor",
        "description": "Acme lookup",
        "prompt": "Check Acme status.",
    }
    fake_claude.turn(
        ClaudeStep(_claude_atlas("Task", research, "toolu_bg_task")),
        ClaudeStep("Waiting for Acme lookup."),
        when=lambda s: "Delegate Acme lookup" in s.prompt,
    )
    fake_claude.turn(
        ClaudeStep("Acme status is green."),
        when=lambda s: "Check Acme status." in s.prompt,
    )
    fake_claude.turn(
        ClaudeStep(_claude_atlas("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        ClaudeStep("Summary recorded."),
        when=lambda s: "Acme status is green." in s.prompt,
    )

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    until(
        lambda: (
            next(
                t
                for t in rpc.call("task.list", {"task_id": task_id})["tasks"]
                if t["id"] == task_id
            )["status"]
            == "completed"
        )
    )

    routine_sessions = [s for s in fake_claude.sessions if "UpdateRoutineProgress" in s.tools]
    assert len(routine_sessions) == 1
    assert len(routine_sessions[0].prompts) == 2
    assert "Acme status is green." in routine_sessions[0].prompts[1]
    assert "The chat so far" not in routine_sessions[0].prompts[1]
    assert routine_sessions[0].closed


def test_resumed_subagent_reuses_warm_codex_session(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    from tests.waits import until

    research: Json = {
        "subagent_type": "executor",
        "description": "Renewals",
        "prompt": "Find Acme renewal.",
    }
    fake_codex.turn(
        CodexStep(Call("Task", research, "call_task_1")),
        CodexStep(_codex_said("Checking Acme.", "call_on_it_1")),
    )
    fake_codex.turn(
        CodexStep("Acme renews in March."),
        when=lambda s: "Find Acme renewal." in s.prompt,
    )
    fake_codex.turn(
        CodexStep(_codex_said("Acme renews in March.", "call_done_1")),
        when=lambda s: "Acme renews in March." in s.prompt,
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Check Acme renewal")
    rpc.events_until_complete(session_id=session)
    [first_child] = until(
        lambda: [
            t
            for t in rpc.call("task.list")["tasks"]
            if t["parent_id"] and t["status"] == "completed"
        ]
    )

    clock.now += timedelta(seconds=60)
    resumed_args: Json = {
        "subagent_type": "executor",
        "description": "Renewals",
        "prompt": "Now check Globex renewal.",
        "resume": first_child["id"],
    }
    fake_codex.turn(
        CodexStep(Call("Task", resumed_args, "call_task_2")),
        CodexStep(_codex_said("Checking Globex too.", "call_on_it_2")),
        when=lambda s: "And Globex?" in s.prompt,
    )
    fake_codex.turn(
        CodexStep("Globex renews in June."),
        when=lambda s: "Now check Globex renewal." in s.prompt,
    )
    fake_codex.turn(
        CodexStep(_codex_said("Globex renews in June.", "call_done_2")),
        when=lambda s: "Globex renews in June." in s.prompt,
    )
    rpc.submit(session, "And Globex?")
    rpc.events_until_complete(session_id=session)

    children = [s for s in fake_codex.runs if "Your assignment:" in s.prompts[0]]
    assert len(children) == 1
    assert len(children[0].prompts) == 2
    assert "Now check Globex renewal." in children[0].prompts[1]
    assert "The chat so far" not in children[0].prompts[1]


def _run_codex_routine(rpc: Rpc, fake_codex: FakeCodex, name: str, instruction: str) -> str:
    from tests.waits import until

    routine = rpc.call(
        "routine.save",
        {
            "name": name,
            "instruction": instruction,
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_codex.turn(
        CodexStep(Call("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        CodexStep(f"Done: {name}."),
        when=lambda s: instruction in s.prompt or instruction in s.instructions,
    )
    task_id = str(rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])
    until(
        lambda: (
            next(
                t
                for t in rpc.call("task.list", {"task_id": task_id})["tasks"]
                if t["id"] == task_id
            )["status"]
            == "completed"
        )
    )
    return task_id


def test_codex_sequential_one_shot_routines_reuse_standby_process_with_isolated_threads(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    _run_codex_routine(rpc, fake_codex, "Morning check", "Check morning inbox")
    clock.now += timedelta(seconds=60)
    _run_codex_routine(rpc, fake_codex, "Evening check", "Check evening inbox")

    assert len(fake_codex.started) == 1
    assert len(fake_codex.runs) == 2
    first, second = fake_codex.runs
    assert first.thread_id == "thread-1"
    assert second.thread_id == "thread-2"
    assert first.thread is not None and second.thread is not None
    assert first.thread.get("ephemeral") is True and second.thread.get("ephemeral") is True
    assert "Check morning inbox" in first.prompt
    assert "Check evening inbox" in second.prompt
    assert "Check morning inbox" not in second.prompt


def test_codex_standby_falls_back_cold_when_idle_process_dies(
    rpc: Rpc, fake_codex: FakeCodex, monkeypatch: Any
) -> None:
    _run_codex_routine(rpc, fake_codex, "First check", "Check alpha updates")
    assert len(fake_codex.started) == 1
    first_server = fake_codex.servers[0]

    async def broken_send(_message: Json) -> None:
        raise CodexBroke("standby process died while idle")

    monkeypatch.setattr(first_server, "send", broken_send)

    _run_codex_routine(rpc, fake_codex, "Second check", "Check beta updates")

    assert len(fake_codex.started) == 2
    assert fake_codex.started[0].closed
    assert len(fake_codex.runs) == 2
    assert "Check beta updates" in fake_codex.runs[1].prompt


def test_codex_standby_refuses_when_account_switches_to_api_key_while_idle(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    rpc.call("model_key.save_background", {"mode": "inherit", "effort": "medium"})
    _run_codex_routine(rpc, fake_codex, "Morning check", "Check morning inbox")
    assert len(fake_codex.started) == 1
    fake_codex.account = "apiKey"

    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Run on API key?")

    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == ON_AN_API_KEY
    assert len([s for s in fake_codex.started if s.tools]) == 1
    assert fake_codex.started[0].closed


def test_codex_standby_evicts_on_effort_change_and_boots_fresh_with_new_effort(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    _run_codex_routine(rpc, fake_codex, "High check", "Check high effort")
    assert len(fake_codex.started) == 1
    assert not fake_codex.started[0].closed

    rpc.call("model_key.save_background", {"mode": "inherit", "effort": "low"})
    assert fake_codex.started[0].closed

    _run_codex_routine(rpc, fake_codex, "Low check", "Check low effort")
    assert len(fake_codex.started) == 2
    assert fake_codex.runs[-1].models is not None
    assert fake_codex.runs[-1].models["models"][0]["default_reasoning_level"] == "low"


def test_codex_standby_from_routine_serves_fresh_chat_and_warm_follow_up_on_one_process(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    rpc.call("model_key.save_background", {"mode": "inherit", "effort": "medium"})
    _run_codex_routine(rpc, fake_codex, "Pre-chat check", "Check inbox before chat")
    clock.now += timedelta(seconds=30)

    fake_codex.turn(
        CodexStep(_codex_said(ANSWER, "call_send_1")),
        when=lambda s: "Who is Dana?" in s.prompt,
    )
    fake_codex.turn(
        CodexStep(_codex_said("Still no Dana.", "call_send_2")),
        when=lambda s: "Any luck?" in s.prompt,
    )
    session = rpc.call("session.create")["session_id"]
    first = rpc.submit(session, "Who is Dana?")
    clock.now += timedelta(seconds=30)
    second = rpc.submit(session, "Any luck?")

    assert _sent(first) == [ANSWER]
    assert _sent(second) == ["Still no Dana."]
    assert len([s for s in fake_codex.started if s.tools]) == 1
    assert len(fake_codex.runs) == 2
    routine_run, chat_run = fake_codex.runs
    assert routine_run.thread_id == "thread-1"
    assert chat_run.thread_id == "thread-2"
    assert "UpdateRoutineProgress" in routine_run.tools
    assert "SendToUser" in chat_run.tools
    assert len(chat_run.prompts) == 2
    assert "Any luck?" in chat_run.prompts[1]
    assert "The chat so far" not in chat_run.prompts[1]
