"""Prompt-cache prefix ordering tests across chats, routines, wake-ups, and coordinator rounds."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from atlas.harness import chat_instructions, session_context, slim_chat_prompt
from atlas.harness.chat_instructions import ChatFacts
from atlas.harness.prompt import build_system_prompt
from atlas.store.run_kind import kind_of
from atlas.tools.registry import capability_names, kind_tools
from tests.harness.memory_files import remember
from tests.harness.test_rolodex_index_prompt import HEADER, company, keep, line, person

NOW = datetime(2026, 12, 17, 17, 0, tzinfo=UTC)
ZONE = ZoneInfo("UTC")


def _rolodex() -> None:
    keep(
        [person("priya-shah", "Priya Shah", None, "companies/acme"), company("acme", "Acme")],
        "# Rolodex\n\n## People\n\n"
        + line("people/priya-shah", "Priya Shah, VP Sales at Acme")
        + "\n\n## Companies\n\n"
        + line("companies/acme", "Acme, a logistics firm in Ohio")
        + "\n\n## Groups\n",
    )


def test_session_context_places_stable_profile_blocks_before_task_folder_and_instructions() -> None:
    facts = ChatFacts(
        connector_notes=("Gmail: always draft before sending.",),
        reference_topics=("Q4 pricing",),
    )
    kind = kind_of("routine", "routineRun", subagent=False)
    tools, catalog = kind_tools(kind)
    names = capability_names(tools, catalog)
    memory = ("- **Name:** Dana\n- Never email the board.",)
    rolodex = f"{HEADER}\n- Priya Shah, VP Sales at Acme"

    full_a = chat_instructions.build(
        names,
        model="gpt-6-luna",
        started_at=NOW,
        zone=ZONE,
        memory=memory,
        rolodex_index=rolodex,
        task_folder="routines/a",
        cloud_computer=True,
        connected=(),
        facts=facts,
        kind=kind,
        instructions="Run A",
    )
    full_b = chat_instructions.build(
        names,
        model="gpt-6-luna",
        started_at=NOW,
        zone=ZONE,
        memory=memory,
        rolodex_index=rolodex,
        task_folder="routines/b",
        cloud_computer=True,
        connected=(),
        facts=facts,
        kind=kind,
        instructions="Run B",
    )
    slim_a = slim_chat_prompt.build(
        names,
        started_at=NOW,
        zone=ZONE,
        memory=memory,
        rolodex_index=rolodex,
        task_folder="routines/a",
        cloud_computer=True,
        facts=facts,
        instructions="Run A",
    )
    slim_b = slim_chat_prompt.build(
        names,
        started_at=NOW,
        zone=ZONE,
        memory=memory,
        rolodex_index=rolodex,
        task_folder="routines/b",
        cloud_computer=True,
        facts=facts,
        instructions="Run B",
    )

    for first, second in ((full_a, full_b), (slim_a, slim_b)):
        _, first_ctx = session_context.split(first)
        _, second_ctx = session_context.split(second)
        shared = os.path.commonprefix([first_ctx, second_ctx])

        assert "Gmail: always draft before sending." in shared
        assert "Q4 pricing" in shared
        assert "Never email the board." in shared
        assert "Priya Shah, VP Sales at Acme" in shared
        assert "routines/a" in first_ctx and "routines/a" not in shared
        assert first_ctx.index(rolodex) < first_ctx.index("routines/a") < first_ctx.index("Run A")


def test_coordinator_round_places_memory_and_rolodex_before_task_folder(
    isolated_home: Path,
) -> None:
    remember(isolated_home, user="- **Name:** Dana", memory="- Never email the board.")
    _rolodex()
    kind = kind_of("round", None, subagent=False)
    tools, catalog = kind_tools(kind)
    names = capability_names(tools, catalog)

    first = build_system_prompt(
        kind=kind,
        trigger="round",
        model="gpt-6-luna",
        started_at=NOW,
        zone=ZONE,
        tool_names=names,
        surface="coordinator",
        cloud_computer=True,
        task_folder="rounds/one",
    )
    second = build_system_prompt(
        kind=kind,
        trigger="round",
        model="gpt-6-luna",
        started_at=NOW,
        zone=ZONE,
        tool_names=names,
        surface="coordinator",
        cloud_computer=True,
        task_folder="rounds/two",
    )
    _, first_ctx = session_context.split(first)
    _, second_ctx = session_context.split(second)
    shared = os.path.commonprefix([first_ctx, second_ctx])

    assert "Never email the board." in shared
    assert "Priya Shah, VP Sales at Acme" in shared
    assert first_ctx.index("Priya Shah, VP Sales at Acme") < first_ctx.index("rounds/one")
