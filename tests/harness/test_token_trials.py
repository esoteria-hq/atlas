"""Token trials (`token_trials:` in config.yaml), each off unless switched on: the Task note's
field definitions move from every call's note into the session's cached prompt. A session's prompt
is built again at its next run when the trials switched on change, and the note always matches the
prompt it is sent with."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from atlas import config, paths
from atlas.harness import frozen_prompt
from atlas.harness.prompt import build_system_prompt, prompt_version
from atlas.harness.prompt_fingerprint import fingerprint
from atlas.harness.prompt_text import TASK_NOTE_TERMS
from atlas.harness.task_note import task_note
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.store.sessions import find_session
from atlas.tools.registry import ToolContext
from atlas.tools.skill_guides import connector_guides, connector_skills
from atlas.tools.toolsets import tools_in
from tests.harness.run_kinds import kind
from tests.store.work_origins import NOW, asked

STARTED = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)
NAMES = {*tools_in("chat"), "GetDynamicTools", "CallDynamicTool"}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def _switch(**trials: bool) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    lines = [f"  {name}: {'on' if on else 'off'}" for name, on in trials.items()]
    paths.config_file().write_text("\n".join(["token_trials:", *lines]) + "\n")


# Every connector connected, so the prompt lists every connector guide and skill.
EVERY = frozenset(connector_guides().values()) | frozenset(connector_skills().values())


def _prompt(connected: frozenset[str] = EVERY) -> str:
    return build_system_prompt(
        kind=kind("chat"),
        trigger="chat",
        model="gpt-6-luna",
        started_at=STARTED,
        zone=ZoneInfo("Europe/Berlin"),
        tool_names=NAMES,
        connected=connected,
    )


def _note(database: sqlite3.Connection, prompt: str) -> str:
    task = asked(database, "Find Acme's CFO")
    context = ToolContext(
        task.session_id,
        MemoryStore(),
        database,
        task=task,
        clock=lambda: datetime.fromtimestamp(NOW + 60, UTC),
    )
    return task_note(
        database,
        task,
        frozen_prompt=prompt,
        tools=[],
        history=[],
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=STARTED,
        context=context,
    ).trusted


def test_no_trial_is_on_unless_config_switches_it_on() -> None:
    assert config.token_trials() == frozenset()

    # A retired trial (skill_catalog_once) left on in a config is ignored like an unknown one.
    _switch(task_note_definitions_in_prompt=True, skill_catalog_once=True, unknown_trial=True)

    assert config.token_trials() == {"task_note_definitions_in_prompt"}


def test_the_prompt_version_names_the_trials_switched_on() -> None:
    assert prompt_version() == fingerprint()

    _switch(task_note_definitions_in_prompt=True, browser_history_compaction=True)

    assert prompt_version() == (
        f"{fingerprint()}+browser_history_compaction+task_note_definitions_in_prompt"
    )


def test_by_default_every_call_s_note_defines_its_fields(database: sqlite3.Connection) -> None:
    prompt = _prompt()

    note = _note(database, prompt)

    assert TASK_NOTE_TERMS not in prompt
    assert TASK_NOTE_TERMS in note
    assert note.index("Keep working on this task") < note.index(TASK_NOTE_TERMS)


def test_under_the_trial_the_fields_are_defined_once_in_the_cached_prompt(
    database: sqlite3.Connection,
) -> None:
    _switch(task_note_definitions_in_prompt=True)
    prompt = _prompt()

    note = _note(database, prompt)

    # The chat's prompt holds them, after its memory (v2's chat prompt).
    assert f"The task note sent with each turn: {TASK_NOTE_TERMS}" in prompt
    assert prompt.index("<memory_context>") < prompt.index(TASK_NOTE_TERMS)
    assert TASK_NOTE_TERMS not in note
    assert "Keep working on this task" in note
    assert '"origin": "chat"' in note


def test_a_session_whose_prompt_has_the_fields_keeps_them_out_of_its_note_after_a_switch_off(
    database: sqlite3.Connection,
) -> None:
    _switch(task_note_definitions_in_prompt=True)
    prompt = _prompt()
    _switch(task_note_definitions_in_prompt=False)

    assert TASK_NOTE_TERMS not in _note(database, prompt)


def test_switching_a_trial_rebuilds_a_session_s_prompt_at_its_next_run(
    database: sqlite3.Connection,
) -> None:
    def frozen() -> str:
        prompt, _ = frozen_prompt.frozen(
            database,
            "chat-1",
            trigger="chat",
            toolset="chat",
            instructions=None,
            now=STARTED,
            zone=None,
            surface=None,
            model="gpt-6-luna",
        )
        return prompt

    before = frozen()
    _switch(task_note_definitions_in_prompt=True)

    after = frozen()

    assert TASK_NOTE_TERMS not in before and TASK_NOTE_TERMS in after
    session = find_session(database, "chat-1")
    assert session is not None
    assert session.prompt_version == f"{fingerprint()}+task_note_definitions_in_prompt"
