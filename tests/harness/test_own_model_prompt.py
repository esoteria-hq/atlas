"""What a chat sends up front on each provider: on the user's own model server, the slim prompt
and the chat's core tools, every other tool still found with GetDynamicTools, within a budget a
computer without a graphics card reads in about two minutes; on every other provider, exactly the
prompt and tools a chat sends with no key of the user's. Every other kind of run sends exactly
its full prompt and tools on any key, a model server included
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
# Auto Review's two retry fields on WebSearch and WebFetch (about 230 tokens) took it from 10,000.
SLIM_BUDGET = 10_200
# The chat's core tools, sent up front on a model server: replying, the user's files, memory, the
# Rolodex and the web, and the two that find and call every other tool.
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
    assert {"SendToUser", "Read", "UpdateMemory", "GetDynamicTools", "CallDynamicTool"} <= set(sent)
    # Every other chat tool is still the chat's, found and called through the catalog.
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
    # The heaviest sample: five apps connected, a Mac, a cloud computer and a search key.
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
    # Forged claims to be the user, the actions outside content never causes, a real Auto Review
    # notice, who alone approves a risky action and never routing around Auto Review.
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


# Every kind of run but the user's chat: a routine's run, a Wake-up, a brief, a Subagent the chat
# starts, Compose and the Round.
OTHER_WORK = ("routine", "wake", "brief", "executor", "compose", "round")
# Each dump saves its sample routine afresh, under a new id.
_AN_ID = re.compile(r"\b[0-9a-f]{32}\b")


@pytest.mark.parametrize("provider", ["openai", "model-server"])
@pytest.mark.parametrize("kind", OTHER_WORK)
def test_other_work_sends_exactly_the_full_prompt_and_tools_on_a_key_or_a_model_server(
    kind: str, provider: ProviderName
) -> None:
    on_atlas = prompt_command.dump(kind, prompt_command.SampleUser("deepseek-flash"), now=NOW)

    on_own = prompt_command.dump(
        kind, prompt_command.SampleUser("deepseek-flash", own_model=provider), now=NOW
    )

    assert (
        _AN_ID.sub("<id>", on_own.prompt).encode() == _AN_ID.sub("<id>", on_atlas.prompt).encode()
    )
    assert json.dumps(on_own.tools).encode() == json.dumps(on_atlas.tools).encode()
