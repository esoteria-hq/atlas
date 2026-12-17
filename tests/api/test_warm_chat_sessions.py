"""End-to-end API tests for warm interactive chat sessions across turns on Claude and Codex."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from claude_agent_sdk import ClaudeSDKError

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
    import time

    from tests.waits import HANG_GUARD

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
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        task = rpc.call("task.list", {"task_id": task_id})["tasks"][0]
        if task["status"] in {"completed", "failed", "waiting", "stopped"}:
            break
        time.sleep(0.01)

    [run] = fake_claude.sessions
    assert run.closed
