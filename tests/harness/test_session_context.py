"""Every session of one kind sends the model the same instructions and tools, its own context
(the day it started, memory, the Rolodex's index, its own instructions) going as its first
message, so the model API's prompt cache serves the shared start to the next session
(docs/adr/2026-11-05-the-session-context-is-the-first-message.md)."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.fakes.side_calls import is_coordinator_call
from tests.harness.memory_files import remember

pytestmark = pytest.mark.anyio

MONDAY = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)
CHECK_ACME = "Check whether Acme's renewal moved, and tell the user only if it did."
CHECK_GLOBEX = "Summarise Globex's last three emails for the Friday review."


class Kind(NamedTuple):
    trigger: str
    toolset: str
    subagent_type: str | None = None
    surface: str | None = None
    # Whether its run reads the trigger's own instructions (a routine's, an assignment), which
    # then go in its session context; the others leave them out.
    reads_its_job: bool = True


# A chat, the main instructions' job, a routine's run, a brief, an Open item's check, a Subagent,
# a Compose press, the Coordinator (its own job and its hourly Round), the Rolodex reading, the
# tidy-up, a card's value, a Wake-up and first discovery, each started twice.
KINDS = [
    Kind("chat", "chat"),
    Kind("job", "chat"),
    Kind("job", "routine", "routineRun"),
    Kind("job", "brief", "brief"),
    Kind("job", "proactive", "openItemCheck"),
    Kind("job", "child", "executor"),
    Kind("compose", "compose", reads_its_job=False),
    Kind("job", "coordinator", surface="coordinator", reads_its_job=False),
    Kind("round", "round", surface="coordinator", reads_its_job=False),
    Kind("job", "rolodex_reading", surface="rolodex", reads_its_job=False),
    Kind("round", "tidy_up", surface="tidy_up", reads_its_job=False),
    Kind("job", "financial", "financial", "financial", reads_its_job=False),
    Kind("event", "proactive"),
    Kind("job", "first_discovery"),
]


def _model() -> LanguageModelConfig:
    return LanguageModelConfig(
        model="deepseek-flash",
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="high",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=600_000,
    )


async def _start(
    fake_openai: FakeOpenAI,
    session_id: str,
    when: datetime,
    kind: Kind,
    instructions: str,
) -> None:
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: when,
        )
        run = agent.run(
            session_id,
            "Go ahead.",
            trigger=kind.trigger,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
            toolset=kind.toolset,
            instructions=instructions,
            subagent_type=kind.subagent_type,
            surface=kind.surface,  # pyright: ignore[reportArgumentType] - as the trigger above
        )
        async for _ in run.events:
            pass
        await agent.aclose()


def _context(body: dict[str, Any]) -> str:
    first = body["input"][0]
    assert first["role"] == "developer"
    return str(first["content"])


@pytest.mark.parametrize("kind", KINDS, ids=[f"{each.trigger}-{each.toolset}" for each in KINDS])
async def test_two_sessions_of_a_kind_send_the_same_instructions_and_tools(
    fake_openai: FakeOpenAI, isolated_home: Path, kind: Kind
) -> None:
    # A card's value is judged by its own collaborator, answered apart from the runs, and the
    # Coordinator's own job by the fixture's "Nothing to decide.", recorded as a side call.
    isolated = kind.toolset == "financial"
    if kind.toolset != "coordinator":
        fake_openai.reply("Done.", isolated=isolated)
        fake_openai.reply("Done.", isolated=isolated)
    remember(isolated_home, user="Name: Dana.", memory="Sells Atlas Cloud to Acme.")
    await _start(fake_openai, "first", MONDAY, kind, CHECK_ACME)
    # The next day, the user's memory changed and the session has another job to do.
    remember(isolated_home, memory="Sells Atlas Cloud to Acme and Globex.")
    await _start(fake_openai, "second", MONDAY + timedelta(days=1), kind, CHECK_GLOBEX)

    sent = (
        fake_openai.isolated_requests
        if isolated
        else [body for body in fake_openai.side_requests if is_coordinator_call(body)]
        if kind.toolset == "coordinator"
        else fake_openai.requests
    )
    assert len(sent) == 2, f"expected one request from each session, got {len(sent)}"
    first, second = sent
    assert second["instructions"] == first["instructions"], (
        "two sessions of one kind were sent different instructions: what differs between "
        "sessions (the day, memory, the job) goes in the session context (session_context)"
    )
    assert second["tools"] == first["tools"]
    for body, day, job in [
        (first, "Monday, November 02, 2026", CHECK_ACME),
        (second, "Tuesday, November 03, 2026", CHECK_GLOBEX),
    ]:
        context = _context(body)
        assert context.startswith("<session_context>")
        assert f"Conversation started: {day}" in context
        assert job in context or not kind.reads_its_job
        assert job not in body["instructions"]
        assert "Conversation started" not in body["instructions"]


async def test_the_memory_a_session_started_with_goes_in_its_context_not_its_instructions(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    fake_openai.reply("Done.")
    remember(isolated_home, user="Name: Dana.", memory="Sells Atlas Cloud to Acme.")
    await _start(fake_openai, "chat", MONDAY, Kind("chat", "chat"), "")

    [body] = fake_openai.requests
    assert "Sells Atlas Cloud to Acme." in _context(body)
    assert "Sells Atlas Cloud to Acme." not in body["instructions"]
    # The user's own words still come after it, as the conversation.
    assert conversation(body)[-1]["role"] == "user"


async def test_a_sessions_next_run_resends_its_context_word_for_word(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    fake_openai.reply("Done.")
    fake_openai.reply("Done again.")
    remember(isolated_home, memory="Sells Atlas Cloud to Acme.")
    kind = Kind("job", "routine", "routineRun")
    await _start(fake_openai, "routine", MONDAY, kind, CHECK_ACME)
    remember(isolated_home, memory="Sells Atlas Cloud to Acme and Globex.")
    await _start(fake_openai, "routine", MONDAY + timedelta(hours=2), kind, CHECK_ACME)

    first, again = fake_openai.requests
    assert again["instructions"] == first["instructions"]
    assert again["input"][: len(first["input"])] == first["input"]
    assert "Acme and Globex" not in _context(again)
