"""Wire rendering of compacted summary messages and local model-server compaction caps."""

import base64
import hashlib
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from pydantic import SecretStr

from atlas.harness import own_model, session_context
from atlas.harness.generate_content_transport import GenerateContentTransport, contents_request
from atlas.harness.messages_transport import MessagesTransport, messages_request
from atlas.harness.model_apis import DEEPSEEK, OPENAI
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.harness.own_model import NOTHING, OwnKeyRoute
from atlas.harness.request_size import input_tokens
from atlas.model_providers import ServerModel
from atlas.source_evidence import summary_evidence
from atlas.source_refs import SourceRef
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.sessions import DisplayMetadata, Message, StoredNote, ToolCall
from tests.fakes.fake_model_providers import FakeProviders
from tests.fakes.fake_openai import FakeOpenAI


def _request(
    history: list[Message],
    *,
    instructions: str = "Help the user.",
    tools: list[dict[str, object]] | None = None,
) -> ModelRequest:
    return ModelRequest(
        instructions,
        history,
        "medium",
        100,
        tools=tools
        if tools is not None
        else [{"type": "function", "name": "Read", "parameters": {"type": "object"}}],
        cache_scope="chat",
        runs_own=False,
    )


def _transport(model: str = "gpt-6-luna") -> OpenAITransport:
    return OpenAITransport(FakeOpenAI().client(), model=model, profile="dana")


def test_summary_message_renders_as_deterministic_virtual_compact_conversation_tool_pair() -> None:
    refs = (SourceRef(tool="ReadEmailThread", resource="t1", call_id="c-1"),)
    summary = Message(
        "user",
        "Short UI summary.",
        api_content="[EARLIER CONVERSATION, SUMMARISED]\nCheckpoint body.",
        summary=True,
        source_refs=refs,
    )
    req = _request([summary, Message("user", "Continue the work.")])

    body_first = _transport().responses_body(req)
    body_second = _transport().responses_body(req)

    expected_output = summary_evidence("[EARLIER CONVERSATION, SUMMARISED]\nCheckpoint body.", refs)
    expected_id = (
        "compact_conversation_" + hashlib.sha256(expected_output.encode()).hexdigest()[:16]
    )

    assert body_first["input"] == body_second["input"]
    call, output, user_turn = body_first["input"]
    assert call == {
        "type": "function_call",
        "call_id": expected_id,
        "name": "compact_conversation",
        "arguments": "{}",
    }
    assert output == {
        "type": "function_call_output",
        "call_id": expected_id,
        "output": expected_output,
    }
    assert user_turn == {"type": "message", "role": "user", "content": "Continue the work."}
    assert all(tool["name"] != "compact_conversation" for tool in body_first["tools"])


def test_summary_message_redacts_secrets_before_hashing_call_id_and_emitting_output() -> None:
    secret_text = "Checkpoint with Authorization: Bearer abcdefghijklmnopqrstuvwxyz."
    summary = Message("user", secret_text, summary=True)
    body = _transport().responses_body(_request([summary]))

    call, output = body["input"]
    assert "abcdefghijklmnopqrstuvwxyz" not in output["output"]
    assert call["call_id"] == output["call_id"]
    assert call["call_id"].startswith("compact_conversation_")
    assert len(call["call_id"]) <= 40


def test_deepseek_prepends_placeholder_thought_before_virtual_compact_conversation_call() -> None:
    summary = Message("user", "Earlier checkpoint.", summary=True)
    body = _transport("deepseek-flash").responses_body(_request([summary]))

    thought, call, output = body["input"]
    assert thought["type"] == "reasoning"
    assert thought["id"] == f"rs_earlier_{call['call_id']}"
    assert call["type"] == "function_call" and call["name"] == "compact_conversation"
    assert output == {
        "type": "function_call_output",
        "call_id": call["call_id"],
        "output": "Earlier checkpoint.",
    }


def test_request_size_accounts_for_virtual_compact_conversation_overhead() -> None:
    plain = _request([Message("user", "Same length summary text.")])
    summarized = _request([Message("user", "Same length summary text.", summary=True)])

    assert input_tokens(summarized) > input_tokens(plain)


def test_anthropic_messages_request_prepends_continued_turn_and_keeps_tool_result_first() -> None:
    summary = Message("user", "Checkpoint text.", summary=True)
    req = _request([summary, Message("user", "Next step.")])
    body = _transport().responses_body(req)
    call_id = body["input"][0]["call_id"]

    sent = messages_request(body, effort="medium", summaries=False)

    assert sent["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "(continued)"}]},
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": call_id,
                    "name": "compact_conversation",
                    "input": {},
                }
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": call_id,
                    "content": "Checkpoint text.",
                },
                {"type": "text", "text": "Next step."},
            ],
        },
    ]
    assert "is_error" not in sent["messages"][2]["content"][0]


@pytest.mark.anyio
async def test_anthropic_with_session_context_and_failed_tail_tool_never_marks_summary_as_error(
    database: sqlite3.Connection,
) -> None:
    claude_key = "sk-ant-api03-test-key"
    providers = FakeProviders(keys={claude_key})
    providers.reply("Handled.")
    own_model.use_http(providers)
    try:
        model_keys.save(
            database,
            "anthropic",
            "claude-sonnet-5-5",
            SecretStr(claude_key),
            now=1_800_000_000.0,
        )
        instructions = (
            f"Help the user.\n\n{session_context.OPEN}\nMemory facts.\n{session_context.CLOSE}"
        )
        summary = Message(
            "user",
            "Checkpoint text.",
            summary=True,
            display_metadata=DisplayMetadata(ok=False),
            notes=(StoredNote(evidence="Evidence note."),),
        )
        history = [
            summary,
            Message("assistant", "Checking.", tool_calls=[ToolCall("c-fail", "Read", "{}")]),
            Message(
                "tool",
                '{"error": "missing"}',
                tool_call_id="c-fail",
                tool_name="Read",
                display_metadata=DisplayMetadata(ok=False),
            ),
        ]
        req = _request(history, instructions=instructions)
        transport = OpenAITransport(
            FakeOpenAI().client(),
            model="gpt-6-luna",
            profile="dana",
            database=database,
            clock=_clock,
        )
        _ = [part async for part in transport.stream(req)]
    finally:
        own_model.use_http(None)

    _, sent = providers.requests[0]
    assert [turn["role"] for turn in sent["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
    ]
    assert sent["messages"][0]["content"][0]["text"].startswith(f"[Atlas] {session_context.OPEN}")
    assert sent["messages"][1]["content"][0]["name"] == "compact_conversation"
    summary_turn = sent["messages"][2]["content"]
    assert summary_turn[0]["type"] == "tool_result"
    assert "is_error" not in summary_turn[0]
    assert summary_turn[1] == {"type": "text", "text": "Evidence note."}
    assert sent["messages"][4]["content"][0]["is_error"] is True


def test_gemini_contents_request_attaches_skip_signature_and_matching_function_response() -> None:
    summary = Message("user", "Checkpoint text.", summary=True)
    req = _request([summary, Message("user", "Next step.")])
    body = _transport().responses_body(req)
    call_id = body["input"][0]["call_id"]

    sent = contents_request(body, effort="medium", summaries=False)

    assert sent["contents"] == [
        {"role": "user", "parts": [{"text": "(continued)"}]},
        {
            "role": "model",
            "parts": [
                {
                    "functionCall": {
                        "id": call_id,
                        "name": "compact_conversation",
                        "args": {},
                    },
                    "thoughtSignature": "skip_thought_signature_validator",
                }
            ],
        },
        {
            "role": "user",
            "parts": [
                {
                    "functionResponse": {
                        "id": call_id,
                        "name": "compact_conversation",
                        "response": {"output": "Checkpoint text."},
                    }
                },
                {"text": "Next step."},
            ],
        },
    ]


def test_gemini_with_session_context_and_assistant_tail_keeps_strict_turn_alternation() -> None:
    instructions = (
        f"Help the user.\n\n{session_context.OPEN}\nMemory facts.\n{session_context.CLOSE}"
    )
    summary = Message("user", "Checkpoint text.", summary=True)
    history = [
        summary,
        Message("assistant", "Continuing."),
        Message("user", "Great."),
    ]
    body = _transport().responses_body(_request(history, instructions=instructions))
    sent = contents_request(body, effort="high", summaries=True)

    assert [turn["role"] for turn in sent["contents"]] == [
        "user",
        "model",
        "user",
        "model",
        "user",
    ]
    assert sent["contents"][0]["parts"][0]["text"].startswith(f"[Atlas] {session_context.OPEN}")
    assert sent["contents"][1]["parts"][0]["functionCall"]["name"] == "compact_conversation"
    assert sent["contents"][2]["parts"][0]["functionResponse"]["name"] == "compact_conversation"


@pytest.fixture
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def database(vault_key: None) -> Iterator[sqlite3.Connection]:
    del vault_key
    with closing(connect()) as connection:
        yield connection


def _clock() -> datetime:
    return datetime.fromtimestamp(1_800_000_000.0, UTC)


def test_compaction_cap_returns_100k_only_for_local_model_server_routes(
    database: sqlite3.Connection,
) -> None:
    now = 1_800_000_000.0
    cloud = _transport()
    assert cloud.compaction_cap() is None

    local_server = ServerModel("http://127.0.0.1:11434/v1", window=262_144, acts=True, sees=False)
    direct_local = OpenAITransport(
        None,
        model="qwen3:32b",
        profile="dana",
        own=OwnKeyRoute(OPENAI, NOTHING, 262_144, server=local_server),
        clock=_clock,
    )
    direct_cloud = OpenAITransport(
        None,
        model="deepseek-flash",
        profile="dana",
        own=OwnKeyRoute(DEEPSEEK, NOTHING, 128_000, server=None),
        clock=_clock,
    )
    assert direct_local.compaction_cap() == 100_000
    assert direct_cloud.compaction_cap() is None

    routed = OpenAITransport(
        FakeOpenAI().client(),
        model="gpt-6-luna",
        profile="dana",
        database=database,
        clock=_clock,
    )
    assert routed.compaction_cap() is None

    model_keys.save(
        database, "model-server", "qwen3:32b", SecretStr(""), now=now, server=local_server
    )
    assert routed.compaction_cap() == 100_000

    model_keys.save(
        database, "anthropic", "claude-sonnet-5-5", SecretStr("sk-ant-key"), now=now + 1
    )
    assert routed.compaction_cap() is None

    model_keys.save(database, "gemini", "gemini-3.8-flash", SecretStr("AIza-key"), now=now + 2)
    assert routed.compaction_cap() is None

    model_keys.save(database, "openai", "gpt-6-luna", SecretStr("sk-openai-key"), now=now + 3)
    assert routed.compaction_cap() is None


def test_compaction_cap_returns_none_when_own_key_plan_has_no_saved_key(
    database: sqlite3.Connection,
) -> None:
    model_keys.remember_plan(database, "own-key")
    routed = OpenAITransport(None, model="gpt-6-luna", profile="dana", database=database)
    assert routed.compaction_cap() is None


def test_messages_and_gemini_transports_expose_compaction_cap() -> None:
    cloud_shape = _transport()
    local_shape = OpenAITransport(
        None,
        model="local-model",
        profile="dana",
        own=OwnKeyRoute(
            OPENAI,
            NOTHING,
            262_144,
            server=ServerModel("http://127.0.0.1:11434/v1", window=262_144, acts=True, sees=False),
        ),
        clock=_clock,
    )
    msg_cloud = MessagesTransport(
        client=cast(Any, object()),
        shape=cloud_shape,
        model="claude-sonnet-5-5",
        price=NOTHING,
        budget=200_000,
        database=None,
        name="Anthropic",
        clock=_clock,
    )
    msg_local = MessagesTransport(
        client=cast(Any, object()),
        shape=local_shape,
        model="local-model",
        price=NOTHING,
        budget=262_144,
        database=None,
        name="Local",
        clock=_clock,
    )
    gem_cloud = GenerateContentTransport(
        http=cast(Any, object()),
        key="k",
        base_url="https://example.invalid",
        shape=cloud_shape,
        model="gemini-3.8-flash",
        price=NOTHING,
        budget=200_000,
        database=None,
        name="Gemini",
        clock=_clock,
    )
    gem_local = GenerateContentTransport(
        http=cast(Any, object()),
        key="k",
        base_url="https://example.invalid",
        shape=local_shape,
        model="local-model",
        price=NOTHING,
        budget=262_144,
        database=None,
        name="Local",
        clock=_clock,
    )

    assert msg_cloud.compaction_cap() is None
    assert msg_local.compaction_cap() == 100_000
    assert gem_cloud.compaction_cap() is None
    assert gem_local.compaction_cap() == 100_000


def test_summary_falls_back_to_user_message_when_request_defines_no_tools() -> None:
    summary = Message("user", "Checkpoint text.", summary=True)
    req = ModelRequest(
        "Help the user.",
        [summary, Message("user", "Continue.")],
        "low",
        2_000,
        tools=(),
        cache_scope="s",
        runs_own=True,
    )
    body = _transport().responses_body(req)
    assert body["input"][0] == {"type": "message", "role": "user", "content": "Checkpoint text."}
    sent = messages_request(body, effort="low", summaries=True)
    assert all(
        block["type"] not in ("tool_use", "tool_result")
        for turn in sent["messages"]
        for block in turn["content"]
    )
