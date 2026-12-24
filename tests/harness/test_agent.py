"""Agent.run's trigger instructions, at the harness's public face."""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import routine_reading, session_context
from atlas.harness.agent import Agent
from atlas.harness.prompt import Trigger
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent, task_note

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)
CHECK_ACME = "Check whether Acme's renewal moved, and tell the rep only if it did."


@pytest.mark.parametrize(
    "trigger,toolset",
    [("chat", "chat"), ("compose", "compose"), ("job", "proactive"), ("event", "proactive")],
)
async def test_every_surface_prepares_before_asking_and_limits_review_to_the_actual_effect(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str
) -> None:
    fake_openai.reply("Prepared the requested work.")
    with closing(connect()) as connection:
        agent = Agent(
            connection, fake_openai.client(), language_model=_model("gpt-6-luna"), profile="dana"
        )
        run = agent.run("ordinary-work", "Update the Acme notes", trigger=trigger, toolset=toolset)
        async for _ in run.events:
            pass
        await agent.aclose()
    prompt = prompt_sent(fake_openai.requests[0])
    assert "Commit only after the rep's card click" not in prompt
    if trigger in {"chat", "compose"}:
        assert "Act without asking when the action is reversible and inside what the user" in prompt
        assert "deleting, sending messages, submitting forms, purchasing" in prompt
        if trigger == "compose":
            assert "Writing isn't sending." in prompt
            assert "finish what doesn't depend on it, then ask with AskUserQuestion" in prompt
        return
    if trigger == "event":
        assert "finish unaffected work" in prompt
        assert "Act without asking when the action is reversible and inside what the user" in (
            prompt
        )
        return
    assert "finish everything that doesn't depend on the answer first" in prompt
    assert "Do these directly." in prompt
    assert "Payments, purchases, subscriptions, signing, permanent deletes and access changes" in (
        prompt
    )
    assert "If you're blocked, finish the independent work and ask for the exact missing" in prompt
    assert "If useful work remains within scope, continue." in prompt


def _model(name: str) -> LanguageModelConfig:
    return LanguageModelConfig(
        model=name,
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="high",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=250_000,
    )


async def _run(agent: Agent, session_id: str, text: str, instructions: str | None) -> None:
    run = agent.run(session_id, text, trigger="job", toolset="chat", instructions=instructions)
    async for _ in run.events:
        pass


async def test_a_triggers_instructions_close_its_session_context_after_the_session_start(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Acme still renews in March.")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: NOW,
        )
        await _run(agent, "job-1", "Run the Acme check", CHECK_ACME)
        await agent.aclose()

    instructions, context = session_context.split(prompt_sent(fake_openai.requests[0]))
    assert "Replying is sending: no automatic replies" in instructions
    assert CHECK_ACME not in instructions
    assert context.index("Conversation started: Friday, October 09, 2026") < context.index(
        CHECK_ACME
    )
    assert context.endswith(f"\n\n{CHECK_ACME}\n\n{session_context.CLOSE}")


async def test_the_instructions_stay_frozen_with_the_prompt_and_survive_its_rebuild(
    fake_openai: FakeOpenAI,
) -> None:
    for answer in ["Acme still renews in March.", "Unchanged.", "Still unchanged."]:
        fake_openai.reply(answer)
    with closing(connect()) as connection:
        agent = Agent(
            connection, fake_openai.client(), language_model=_model("gpt-6-luna"), profile="dana"
        )
        await _run(agent, "job-1", "Run the Acme check", CHECK_ACME)
        await _run(agent, "job-1", "Run the Acme check again", None)
        await agent.aclose()
        switched = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-5.6-luna"),
            profile="dana",
        )
        await _run(switched, "job-1", "And once more", None)
        await switched.aclose()

    first, again, rebuilt = (prompt_sent(request) for request in fake_openai.requests)
    assert again == first
    assert rebuilt.endswith(f"\n\n{CHECK_ACME}\n\n{session_context.CLOSE}")


async def test_an_older_waiting_task_keeps_shared_history_after_a_newer_task_compacts(
    fake_openai: FakeOpenAI,
) -> None:
    from atlas.store import tasks
    from tests.api.test_ws_compression import LONG_BRIEF, PAST_THE_THRESHOLD
    from tests.fakes.fake_openai import ToolCall
    from tests.fakes.side_calls import is_compression_call

    fake_openai.reply(LONG_BRIEF)
    fake_openai.reply(
        "Which year?",
        ToolCall(
            "SendToUser",
            {
                "type": "widget",
                "widget": {
                    "prompt": "Which year?",
                    "options": [{"label": "2026"}, {"label": "2027"}],
                },
            },
        ),
    )
    fake_openai.reply("Private newer research.", usage=PAST_THE_THRESHOLD)
    fake_openai.reply("Newer task summary.", when=is_compression_call)
    fake_openai.reply("Newer task done.")
    fake_openai.reply(ToolCall("ReadTranscript", {"session_id": "shared"}))
    fake_openai.reply("The old task recovered its source.")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: NOW,
        )
        await _run(agent, "shared", "Research Acme", None)
        await _run(agent, "shared", "Analyze the renewal year", None)
        waiting = tasks.current(connection, "shared")
        assert waiting is not None and waiting.status == "waiting"
        await _run(agent, "shared", "Research Globex privately", None)
        await _run(agent, "shared", "Finish Globex", None)
        tasks.continue_task(connection, waiting.id, now=NOW.timestamp())
        resumed = tasks.claim(connection, waiting.id, agent.owner, now=NOW.timestamp())
        assert resumed is not None
        run = agent.run("shared", "", trigger="job", toolset="chat", resume_task=resumed)
        async for _ in run.events:
            pass
        await agent.aclose()

    recovered = str(conversation(fake_openai.requests[-1]))
    assert "Their champion is Dana Ruiz" in recovered
    assert "Newer task summary" not in recovered
    assert "Private newer research" not in recovered


@pytest.mark.parametrize("prefix", ["a", "ß"])
async def test_a_large_first_source_is_a_saved_result_whose_middle_can_be_read_later(
    fake_openai: FakeOpenAI, prefix: str
) -> None:
    import json
    import re

    from tests.fakes.fake_openai import ToolCall, conversation

    source = "Meeting source data:\n" + prefix * 1_200_000 + " MIDDLE: deal-731 " + "z" * 1_200_000
    fake_openai.reply("Source retained.")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "large-source", "Inspect the meeting", trigger="chat", toolset="chat", model_text=source
        )
        async for _ in run.events:
            pass
        first = str(conversation(fake_openai.requests[-1]))
        assert len(first) < 100_000
        path = re.search(r"saved/[a-z0-9-]+\.txt", first)
        assert path is not None
        fake_openai.reply(
            ToolCall("SearchFiles", {"pattern": "deal-731", "path": path[0]}, call_id="found"),
            ToolCall("Read", {"path": path[0], "limit": 2000}, call_id="page"),
        )
        fake_openai.reply("The meeting names deal-731.")
        await _run(agent, "large-source", "Find the deal in the source", None)
        await agent.aclose()

    found = next(
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output" and item.get("call_id") == "found"
    )
    assert "MIDDLE: deal-731" in json.dumps(found, ensure_ascii=False)
    page = next(
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output" and item.get("call_id") == "page"
    )
    assert 25_000 < len(page) <= 40_000 and not page.startswith("[Saved result")
    assert all(tool["name"] != "ReadRetainedSource" for tool in fake_openai.requests[-1]["tools"])


async def test_a_retained_source_from_before_saved_results_is_still_read_with_read_file(
    fake_openai: FakeOpenAI,
) -> None:
    import json

    from atlas.store import tasks
    from atlas.store.db import transaction
    from tests.fakes.fake_openai import ToolCall, conversation

    old = "a" * 90_000 + "OLD-SOURCE-731"
    fake_openai.reply("First look.")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: NOW,
        )
        await _run(agent, "legacy-source", "Look at the export", None)
        task = tasks.current(connection, "legacy-source")
        assert task is not None
        with transaction(connection):
            connection.execute(
                "INSERT INTO task_sources (id,task_id,label,content,created_at) VALUES (?,?,?,?,?)",
                ("f" * 64, task.id, "request source", old, NOW.timestamp()),
            )
        fake_openai.reply(
            ToolCall("Read", {"path": f"saved/{'f' * 64}.txt", "offset": 45}, call_id="old")
        )
        fake_openai.reply("It ends with OLD-SOURCE-731.")
        await _run(agent, "legacy-source", "Read the end of the old source", None)
        await agent.aclose()

    read = next(
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output" and item.get("call_id") == "old"
    )
    assert "OLD-SOURCE-731" in json.dumps(read)


@pytest.mark.parametrize(
    "toolset,trigger", [("compose", "compose"), ("proactive", "job"), ("child", "chat")]
)
async def test_skills_load_and_file_tools_are_offered_on_every_surface(
    fake_openai: FakeOpenAI, toolset: str, trigger: str
) -> None:
    from typing import cast

    from atlas.harness.prompt import Trigger
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    fake_openai.reply(ToolCall("Skill", {"name": "pdf"}, call_id="load-pdf"))
    fake_openai.reply(
        ToolCall(
            "GetDynamicTools",
            {"namespace": "atlas", "toolName": "WriteDocument"},
            call_id="describe-document",
        )
    )
    fake_openai.reply("Loaded PDF instructions.")
    with closing(connect()) as connection:
        agent = Agent(
            connection, fake_openai.client(), language_model=_model("gpt-6-luna"), profile="dana"
        )
        run = agent.run(
            "skill-surface", "Use the PDF skill", trigger=cast(Trigger, trigger), toolset=toolset
        )
        async for _ in run.events:
            pass
        await agent.aclose()
    assert tool_output(fake_openai, "describe-document")["name"] == "WriteDocument"
    assert tool_output(fake_openai, "load-pdf")["id"] == "bundled:pdf"


async def test_a_long_message_keeps_its_approval_outcomes_and_its_text_once(
    fake_openai: FakeOpenAI,
) -> None:
    from atlas.store import approvals

    fake_openai.reply("Drafted.")
    fake_openai.reply("Read it.")
    source = "Quarterly pipeline export:\n" + "row\n" * 30_000
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: NOW,
        )
        await _run(agent, "long-ask", "Draft the Acme note", None)
        card = approvals.create_card(
            connection,
            session_id="long-ask",
            tool_call_id="call-1",
            connection_id=None,
            account="dana@acme.com",
            kind="email.send",
            payload={},
            summary="Email Lee at Acme",
            now=NOW.timestamp(),
        )
        approvals.dismiss(connection, card.id, now=NOW.timestamp(), by="pressed")
        run = agent.run(
            "long-ask",
            "Read the export",
            trigger="chat",
            toolset="chat",
            model_text="Read the export\n\n" + source,
        )
        async for _ in run.events:
            pass
        await agent.aclose()

    asked = [
        item["content"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("role") == "user"
    ][-1]
    told = asked if isinstance(asked, str) else " ".join(part["text"] for part in asked)
    assert (
        f"[Cards decided since the user's last message: card {card.id}, Email Lee at Acme" in told
    )
    assert told.count("dismissed by the user") == 1
    assert "[Now: Friday, October 09, 2026" in told
    assert told.count("Read the export") == 1


async def test_a_long_message_whose_own_words_are_long_still_sends_them_once(
    fake_openai: FakeOpenAI,
) -> None:
    from tests.fakes.fake_openai import conversation

    fake_openai.reply("Read it.")
    words = "Context on the Acme renewal. " * 1_500 + "WORDS-END"
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "long-words",
            words,
            trigger="chat",
            toolset="chat",
            model_text=words + "\n\n" + "export row\n" * 10_000,
        )
        async for _ in run.events:
            pass
        await agent.aclose()

    told = str(conversation(fake_openai.requests[-1])[0]["content"])
    assert told.count("Context on the Acme renewal.") <= 1_500
    assert len(told) < 40_000


async def test_reading_a_routine_an_app_act_and_a_draft_records_each_calls_usage(
    fake_openai: FakeOpenAI,
) -> None:
    import json

    from atlas.harness import app_act_reading, draft_revising
    from atlas.store.usage import calls_of
    from tests.fakes.fake_openai import Usage
    from tests.fakes.side_calls import routine_reading_reply

    fake_openai.reply(
        routine_reading_reply(problem="no time"),
        usage=Usage(input_tokens=1_100),
        when=lambda body: prompt_sent(body).startswith(routine_reading.INSTRUCTIONS),
    )
    fake_openai.reply(
        json.dumps(
            {
                "verb": "none",
                "phrase_ids": [],
                "words": None,
                "amount": None,
                "currency": None,
                "book": None,
            }
        ),
        usage=Usage(input_tokens=1_200),
        when=lambda body: prompt_sent(body) == app_act_reading.INSTRUCTIONS,
    )
    fake_openai.reply(
        json.dumps({"outcome": "revised", "reason": None, "fields": {"subject": "Thursday"}}),
        usage=Usage(input_tokens=1_300),
        when=lambda body: prompt_sent(body) == draft_revising.INSTRUCTIONS,
    )
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: NOW,
        )
        await agent.read_routine("Every Monday, list quiet deals")
        await agent.read_app_act("hmm, not sure about that one")
        await agent.revise_draft("an email", {"subject": "Tuesday"}, "say Thursday instead")
        await agent.aclose()
        calls = {
            kind: [call.usage.input_tokens for call in calls_of(connection, kind)]
            for kind in ("routine_reading", "app_act_reading", "draft_revising")
        }

    assert calls == {
        "routine_reading": [1_100],
        "app_act_reading": [1_200],
        "draft_revising": [1_300],
    }
    sent = fake_openai.side_requests[-3:]
    assert {request["reasoning"]["effort"] for request in sent} == {"low"}


async def test_a_routines_calls_keep_the_frozen_prompt_and_extend_each_other(
    fake_openai: FakeOpenAI,
) -> None:
    from tests.fakes.fake_openai import ToolCall, conversation, task_note

    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme renewal"}))
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme March"}))
    fake_openai.reply("Acme still renews in March.")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: NOW,
        )
        await _run(agent, "routine-1", "Run the Acme check", CHECK_ACME)
        await agent.aclose()

    first, *later = fake_openai.requests
    assert len(later) == 2
    for before, after in zip(fake_openai.requests, later, strict=False):
        assert prompt_sent(after) == prompt_sent(before) == prompt_sent(first)
        assert conversation(after)[: len(conversation(before))] == conversation(before)
    assert all(CHECK_ACME in prompt_sent(body) for body in fake_openai.requests)
    assert all("[CURRENT TASK]" in task_note(body) for body in fake_openai.requests)


async def test_a_narrowed_sessions_prompt_is_built_once_and_kept_across_its_runs(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    fake_openai.reply("First look done.")
    fake_openai.reply("Second look done.")
    narrowed = frozenset({"SearchPastChats", "TodoWrite"})
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: NOW,
        )
        for text in ("Look at Acme", "Look again"):
            if text == "Look again":
                (isolated_home / "memories").mkdir(exist_ok=True)
                (isolated_home / "memories" / "USER.md").write_text("Rep prefers bullet points.")
            run = agent.run(
                "narrowed",
                text,
                trigger="job",
                toolset="proactive",
                instructions=CHECK_ACME,
                allowed_tools=narrowed,
            )
            async for _ in run.events:
                pass
        await agent.aclose()

    first, second = fake_openai.requests
    assert prompt_sent(second) == prompt_sent(first)
    assert second["tools"] == first["tools"]
    assert "Rep prefers bullet points." in task_note(second)
    assert "Rep prefers bullet points." not in second["input"][-1]["content"]


async def test_a_background_retryable_failure_after_sleep_defers_instead_of_sticking(
    fake_openai: FakeOpenAI,
) -> None:
    from datetime import timedelta

    from atlas.harness.events import MessageComplete
    from atlas.store import stuck_cards, task_progress, tasks

    clock = [NOW]

    def sleep_during_call(_body: dict[str, object]) -> bool:
        clock[0] = clock[0] + timedelta(seconds=tasks.LEASE + 600)
        return True

    fake_openai.fail(504, when=sleep_during_call)
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: clock[0],
        )
        run = agent.run(
            "wake-sleep",
            "Check the new email",
            trigger="event",
            toolset="proactive",
            instructions=CHECK_ACME,
        )
        events = [event async for event in run.events]
        await agent.aclose()

        completes = [event for event in events if isinstance(event, MessageComplete)]
        assert len(completes) == 1 and completes[0].status == "yielded"
        found = tasks.find(connection, run.task_id)
        assert found is not None
        assert (found.status, found.wait_reason) == ("waiting", "provider")
        assert task_progress.retrying(connection, run.task_id)
        assert not stuck_cards.holds(connection, run.task_id)


async def test_a_chat_error_after_sleep_requeues_and_yields_instead_of_failing(
    fake_openai: FakeOpenAI,
) -> None:
    from datetime import timedelta

    from atlas.harness.events import MessageComplete
    from atlas.store import tasks

    clock = [NOW]

    def sleep_during_call(_body: dict[str, object]) -> bool:
        clock[0] = clock[0] + timedelta(seconds=tasks.LEASE + 600)
        return True

    fake_openai.fail(400, message="Bad request after wake", when=sleep_during_call)
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model("gpt-6-luna"),
            profile="dana",
            clock=lambda: clock[0],
        )
        run = agent.run("chat-sleep", "Check flights", trigger="chat", toolset="chat")
        events = [event async for event in run.events]
        await agent.aclose()

        completes = [event for event in events if isinstance(event, MessageComplete)]
        assert len(completes) == 1 and completes[0].status == "yielded"
        found = tasks.find(connection, run.task_id)
        assert found is not None and found.status == "ready"
        ending = connection.execute(
            "SELECT ending FROM runs WHERE task_id = ?", (run.task_id,)
        ).fetchone()
        assert ending is not None and ending[0] == "yielded"
