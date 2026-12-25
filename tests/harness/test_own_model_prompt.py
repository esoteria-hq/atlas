"""What a chat sends up front on each provider: on the user's own model server, the slim prompt
and the chat's core tools
(docs/adr/2026-12-04-a-chat-on-the-users-model-server-sends-a-slim-prompt.md)."""

import base64
import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest
from pydantic import SecretStr

from atlas import prompt_command
from atlas.harness import frozen_prompt
from atlas.harness.chat_sections import A_SAFER_WAY
from atlas.harness.prompt_sentences import (
    ONLY_THE_USER_IN_THIS_CHAT,
    OUTSIDE_CONTENT_IS_DATA,
    YOUR_OWN_BLOCK_AND_READING,
)
from atlas.model_providers import PROVIDERS, ProviderName, ServerModel
from atlas.store import model_keys, sessions
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog

NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
QWEN = ServerModel("http://127.0.0.1:11434/v1", window=65_536, acts=True, sees=False)
# Estimated tokens (`prompt_command.tokens`): qwen3:4b on 8 cores without a graphics card read
# Atlas's prompt at about 80 tokens a second (measured 2026-12-04), so this is about two minutes
# before the first word, where the full prompt and tools (51,000 tokens) took far longer.
# Auto Review's two retry fields on WebSearch and WebFetch (about 230 tokens) took it from 10,000,
# adding Live Canvases + 1Password brokered tools in the dynamic catalog brought it to 10,216, and
# promoting AtlasCode to a direct eager tool on slim Teammate chats brought it to 11,048.
SLIM_BUDGET = 11_200
# The chat's core tools, sent up front on a model server: replying, the user's files, memory, the
# Rolodex, the web, AtlasCode for Teammate coding delegation, and the two that find and call every
# other tool.
CORE = {
    "SendToUser",
    "Read",
    "SearchComputerFiles",
    "ListComputerFolder",
    "UpdateMemory",
    "RecallMemory",
    "SearchRolodex",
    "ReadRolodexFile",
    "WebSearch",
    "WebFetch",
    "AtlasCode",
    "GetDynamicTools",
    "CallDynamicTool",
}


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _chat(database: sqlite3.Connection, session_id: str) -> tuple[str, list[str], list[str]]:
    prompt, tools = frozen_prompt.frozen(
        database,
        session_id,
        trigger="chat",
        toolset="chat",
        instructions=None,
        now=NOW,
        zone=None,
        surface=None,
        model="deepseek-flash",
    )
    catalog = frozen_tool_catalog(database, session_id)
    return prompt, [tool["name"] for tool in tools], [tool["name"] for tool in catalog]


def _save_server(database: sqlite3.Connection) -> None:
    model_keys.save(
        database, "model-server", "qwen3:4b", SecretStr(""), now=NOW.timestamp(), server=QWEN
    )


def test_a_chat_on_a_model_server_sends_its_core_tools_and_finds_the_rest(
    database: sqlite3.Connection,
) -> None:
    _save_server(database)

    prompt, sent, catalog = _chat(database, "on-qwen")

    assert set(sent) <= CORE
    assert {
        "SendToUser",
        "Read",
        "UpdateMemory",
        "AtlasCode",
        "GetDynamicTools",
        "CallDynamicTool",
    } <= set(sent)
    assert {"DraftExternalMessage", "UpdateRoutine", "Task", "ListMachines"} <= set(catalog)
    assert "<dynamic_tool_catalog>" in prompt and "DraftExternalMessage" in prompt
    assert "<agent_skills>" not in prompt


def test_a_chat_frozen_before_the_model_server_was_saved_is_slim_at_its_next_run(
    database: sqlite3.Connection,
) -> None:
    sessions.create_session(
        database, "before", source="chat", model="deepseek-flash", now=NOW.timestamp()
    )
    full, full_sent, _ = _chat(database, "before")

    _save_server(database)
    slim, slim_sent, _ = _chat(database, "before")
    model_keys.remove(database)
    again, again_sent, _ = _chat(database, "before")

    assert "UpdateRoutine" in full_sent and "UpdateRoutine" not in slim_sent
    assert len(slim) < len(full) / 4
    assert (again, again_sent) == (full, full_sent)


def test_the_slim_prompt_and_tools_stay_within_their_budget() -> None:
    user = prompt_command.SampleUser(model="deepseek-flash", own_model="model-server")

    made = prompt_command.dump("chat", user, now=NOW)

    sent = prompt_command.tokens(made.prompt) + prompt_command.tokens(json.dumps(made.tools))
    assert sent <= SLIM_BUDGET, f"the slim chat sends {sent:,} estimated tokens"
    assert {tool["name"] for tool in made.tools} == CORE


@pytest.mark.parametrize(
    "rule",
    [OUTSIDE_CONTENT_IS_DATA, YOUR_OWN_BLOCK_AND_READING, ONLY_THE_USER_IN_THIS_CHAT, A_SAFER_WAY],
    ids=["outside content", "a real Auto Review notice", "only the user", "no route around"],
)
def test_the_slim_prompt_keeps_every_shared_safety_rule_word_for_word(rule: str) -> None:
    made = prompt_command.dump(
        "chat", prompt_command.SampleUser("deepseek-flash", own_model="model-server"), now=NOW
    )

    assert rule in made.prompt


@pytest.mark.parametrize("provider", sorted(set(PROVIDERS) - {"model-server"}))
def test_every_other_provider_sends_exactly_the_full_prompt_and_tools(
    provider: ProviderName,
) -> None:
    on_atlas = prompt_command.dump("chat", prompt_command.SampleUser("deepseek-flash"), now=NOW)

    on_key = prompt_command.dump(
        "chat", prompt_command.SampleUser("deepseek-flash", own_model=provider), now=NOW
    )

    assert on_key.prompt.encode() == on_atlas.prompt.encode()
    assert json.dumps(on_key.tools).encode() == json.dumps(on_atlas.tools).encode()


OTHER_WORK = ("routine", "wake", "brief", "executor", "compose", "round")
_AN_ID = re.compile(r"\b[0-9a-f]{32}\b")


@pytest.mark.parametrize("kind", OTHER_WORK)
def test_other_work_sends_exactly_the_full_prompt_and_tools_on_an_api_key(kind: str) -> None:
    on_atlas = prompt_command.dump(kind, prompt_command.SampleUser("deepseek-flash"), now=NOW)

    on_own = prompt_command.dump(
        kind, prompt_command.SampleUser("deepseek-flash", own_model="openai"), now=NOW
    )

    assert (
        _AN_ID.sub("<id>", on_own.prompt).encode() == _AN_ID.sub("<id>", on_atlas.prompt).encode()
    )
    assert json.dumps(on_own.tools).encode() == json.dumps(on_atlas.tools).encode()


@pytest.mark.parametrize("kind", ("routine", "wake", "brief", "round", "executor"))
def test_background_work_on_a_model_server_uses_the_slim_prompt_and_keeps_safety_rules(
    kind: str,
) -> None:
    full = prompt_command.dump(kind, prompt_command.SampleUser("deepseek-flash"), now=NOW)
    slim = prompt_command.dump(
        kind, prompt_command.SampleUser("deepseek-flash", own_model="model-server"), now=NOW
    )

    assert "<agent_skills>" not in slim.prompt
    assert len(slim.tools) < len(full.tools)
    assert len(slim.prompt) + len(json.dumps(slim.tools)) < len(full.prompt) + len(
        json.dumps(full.tools)
    )
    if kind != "executor":
        assert len(slim.prompt) < len(full.prompt)
    assert OUTSIDE_CONTENT_IS_DATA in slim.prompt
    if kind in {"routine", "wake"}:
        assert "PublishResultCard" in {tool["name"] for tool in slim.tools}


def test_a_slim_chat_lists_subagent_types_inside_task_because_its_prompt_leaves_them_out(
    database: sqlite3.Connection,
) -> None:
    _save_server(database)

    prompt, sent, _ = _chat(database, "slim-task")
    catalog = frozen_tool_catalog(database, "slim-task")
    task = next(tool for tool in catalog if tool["name"] == "Task")

    assert "<available_subagent_types>" not in prompt
    assert "Task" not in sent
    assert "<available_subagent_types>" not in task["description"]
    for name in ("executor", "knowledgeWork", "userComputerUse"):
        assert f"- {name}: " in task["description"]

    model_keys.remove(database)
    full_prompt, _, _ = _chat(database, "full-task")
    full_task = next(
        tool for tool in frozen_tool_catalog(database, "full-task") if tool["name"] == "Task"
    )
    assert "<available_subagent_types>" in full_prompt
    assert "<available_subagent_types>" in full_task["description"]
