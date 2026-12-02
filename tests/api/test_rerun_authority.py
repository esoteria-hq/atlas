"""Whole replay keeps the recorded trust contract without granting live tasks that trust."""

import json
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas import config, rerun_run
from atlas.harness import task_authority
from atlas.harness.agent import Agent
from atlas.proactive import scheduler
from atlas.store import runs, tasks
from atlas.store.db import connect
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI
from tests.store.work_origins import NOW, asked, saved_routine, scheduled_from

pytestmark = pytest.mark.anyio


def _trusted(request: dict[str, Any]) -> dict[str, Any]:
    text = request["input"][-1]["content"]
    value, _ = json.JSONDecoder().raw_decode(text[text.index("{") :])
    return value


@pytest.mark.parametrize("continuation", [False, True])
async def test_whole_replay_preserves_routine_and_continuation_authority(
    fake_openai: FakeOpenAI, tmp_path: Path, continuation: bool
) -> None:
    with closing(connect()) as database:
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: datetime.fromtimestamp(NOW, UTC),
        )
        routine = (
            scheduled_from(database, asked(database, "Update Acme's CRM"), limits=("Only Acme",))
            if continuation
            else saved_routine(database)
        )
        admission = scheduler.enqueue(agent, database, routine, NOW, occurrence="manual:test")
        task = tasks.claim(database, admission.task_id or "", agent.owner, now=NOW)
        assert task is not None
        expected = asdict(task_authority.of(database, task))
        fake_openai.reply("Checked.")
        original = agent.run(
            task.session_id, task.instruction, trigger="job", toolset=task.toolset, resume_task=task
        )
        try:
            async for event in original.events:
                assert getattr(event, "status", "complete") == "complete", event
        finally:
            await agent.aclose()
        [run] = runs.recent(database)
        original_note = _trusted(fake_openai.requests[-1])
        database.commit()
        before = len(fake_openai.requests)
        fake_openai.reply("Checked again.")

        again = await rerun_run.whole(
            database, run.id, fake_openai.client(), home=tmp_path / "rerun"
        )

        note = _trusted(fake_openai.requests[before])
        assert again.answer == "Checked again."
        assert note["origin"] == expected["origin"]
        for key in ("routine_mandate", "inherited_scope", "accepted_quote", "trigger"):
            assert note.get(key) == original_note.get(key)
        assert note["user_directions"] == original_note["user_directions"]
        assert note.get("standing_purpose") == original_note.get("standing_purpose")
        assert task_authority.of(database, task).origin == expected["origin"]
        if continuation:
            assert "Only Acme" in json.dumps(note["inherited_scope"])
            assert "Update Acme's CRM" in json.dumps(note["user_directions"])
        else:
            assert note["routine_mandate"]["instruction"] == routine.instruction
            assert note["user_directions"] == []


# MEDIA lines are published only for a chat that names files so, one without SendToUser.
@pytest.mark.usefixtures("streaming_chat")
async def test_replay_does_not_automatically_publish_named_files(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.harness import agent as agent_module
    from atlas.tools.registry import ToolOutcome
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    published: list[str] = []

    async def publish(_context: object, text: str) -> None:
        published.append(text)

    monkeypatch.setattr(agent_module, "publish_named", publish)
    with closing(connect()) as database:
        for replay in (False, True):
            agent = Agent(
                database,
                fake_openai.client(),
                language_model=config.language_model(),
                profile="dana",
                tool_answers=(lambda _name, _args: ToolOutcome("{}", True, "")) if replay else None,
            )
            fake_openai.reply("MEDIA: /tmp/report.pdf")
            try:
                run = agent.run(f"media-{replay}", "Show my report", trigger="chat", toolset="chat")
                async for _ in run.events:
                    pass
            finally:
                await agent.aclose()
    assert published == ["MEDIA: /tmp/report.pdf"]


@pytest.mark.parametrize("pruned", [False, True])
async def test_a_resumed_answer_replays_the_history_at_that_runs_start(
    fake_openai: FakeOpenAI, tmp_path: Path, pruned: bool
) -> None:
    from tests.fakes.fake_openai import conversation

    with closing(connect()) as database:
        # The test's clock, not the wall's: the answer is continued and claimed at NOW, so its
        # runs are timed by NOW too; timed by the wall, the rerun broke once it passed NOW.
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: datetime.fromtimestamp(NOW, UTC),
        )
        fake_openai.reply(
            "Which year?",
            ask("Which year?", ["2026", "2027"]),
        )
        try:
            first = agent.run("renewal", "Find Acme's renewal", trigger="chat", toolset="chat")
            async for _ in first.events:
                pass
            task = tasks.current(database, "renewal")
            assert task is not None and task.status == "waiting"
            assert tasks.continue_task(database, task.id, now=NOW)
            resumed = tasks.claim(database, task.id, agent.owner, now=NOW)
            assert resumed is not None
            fake_openai.reply("Renewal found for 2027.")
            answer = agent.run(
                task.session_id,
                "2027",
                trigger="chat",
                toolset="chat",
                resume_task=resumed,
                answer_text="2027",
            )
            async for _ in answer.events:
                pass
        finally:
            await agent.aclose()
        [run, _] = runs.recent(database)
        expected = conversation(fake_openai.requests[-1])
        if pruned:
            database.execute(
                "DELETE FROM messages WHERE session_id=? AND role IN ('assistant','tool')",
                (task.session_id,),
            )
        database.commit()
        before = len(fake_openai.requests)
        fake_openai.reply("Renewal found again.")

        result = await rerun_run.whole(
            database, run.id, fake_openai.client(), home=tmp_path / "rerun"
        )

        assert result.answer == "Renewal found again."
        actual = conversation(fake_openai.requests[before])
        assert actual == expected
        assert any(item.get("type") == "function_call_output" for item in actual)
        assert "2027" in str(actual[-1])
