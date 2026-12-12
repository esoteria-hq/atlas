"""A profile's model calls on the user's own key (`harness.own_model`) go to the provider they
chose, with their key and model: the Responses API for OpenAI, the Messages API for Anthropic and
OpenRouter."""

import base64
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace

import pytest
from pydantic import SecretStr

from atlas.harness import own_model
from atlas.harness.messages_transport import messages_request
from atlas.harness.model_errors import YourKeyNeeded
from atlas.harness.openai_transport import (
    CallTraced,
    ModelError,
    ModelNotSetUp,
    ModelReply,
    ModelRequest,
    OpenAITransport,
    OutputLimitReached,
    ReasoningDone,
    TextDelta,
    ToolCallDone,
)
from atlas.model_providers import PROVIDERS
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.sessions import Message, ToolCall
from tests.fakes.fake_model_providers import (
    FakeProviders,
    Stopped,
    StreamError,
    Thinking,
    ToolUse,
)
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

VAULT_KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
CLAUDE_KEY = "sk-ant-api03-the-users-own-key"
ROUTER_KEY = "sk-or-v1-the-users-own-key"
OPENAI_KEY = "sk-proj-the-users-own-key"
DEEPSEEK_KEY = "sk-deepseek-the-users-own-key"
KIMI_KEY = "sk-kimi-the-users-own-key"
NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", VAULT_KEY)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={CLAUDE_KEY, ROUTER_KEY, OPENAI_KEY, DEEPSEEK_KEY, KIMI_KEY})
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def _request(history: list[Message] | None = None) -> ModelRequest:
    return ModelRequest(
        "Help the user.",
        history or [Message("user", "Who renews first?")],
        "high",
        100,
        tools=[{"type": "function", "name": "Calendar", "parameters": {"type": "object"}}],
        cache_scope="chat",
        runs_own=False,
    )


def _atlas(fake_openai: FakeOpenAI, database: sqlite3.Connection) -> OpenAITransport:
    return OpenAITransport(
        fake_openai.client(), model="deepseek-flash", profile="dana", database=database
    )


async def _parts(transport: OpenAITransport, request: ModelRequest) -> list[object]:
    return [part async for part in transport.stream(request)]


async def test_a_call_goes_to_anthropic_on_the_users_key_and_model_never_the_servers(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW)
    providers.reply(Thinking("Checking the calendar"), "Acme ", "renews first.")

    parts = await _parts(_atlas(fake_openai, database), _request())

    headers, body = providers.requests[0]
    assert headers["x-api-key"] == CLAUDE_KEY and "authorization" not in headers
    assert body["model"] == "claude-sonnet-5-5"
    assert body["system"][0]["text"] == "Help the user."
    assert body["tools"] == [
        {"name": "Calendar", "description": "", "input_schema": {"type": "object"}}
    ]
    assert [part.text for part in parts if isinstance(part, TextDelta)] == [
        "Acme ",
        "renews first.",
    ]
    reply = parts[-1]
    assert isinstance(reply, ModelReply) and reply.text == "Acme renews first."
    assert reply.model == "claude-sonnet-5-5" and reply.usage.cost_usd == 0
    assert reply.reasoning_items == [
        {"type": "thinking", "thinking": "Checking the calendar", "signature": "sig-1"}
    ]
    assert fake_openai.requests == []


@pytest.mark.parametrize(
    ("name", "model", "key"),
    [("anthropic", "claude-sonnet-5-5", CLAUDE_KEY), ("openai", "gpt-6-luna", OPENAI_KEY)],
)
async def test_a_call_on_the_users_key_names_the_call_it_traced_first_and_in_its_reply(
    database: sqlite3.Connection, providers: FakeProviders, name: str, model: str, key: str
) -> None:
    users_openai = FakeOpenAI()
    providers.openai = users_openai
    model_keys.save(database, name, model, SecretStr(key), now=NOW)
    providers.reply("Acme.")
    users_openai.reply("Acme.")

    parts = await _parts(_atlas(FakeOpenAI(), database), _request())

    [(traced,)] = database.execute("SELECT id FROM trace_calls").fetchall()
    assert parts[0] == CallTraced(traced)
    assert isinstance(parts[-1], ModelReply) and parts[-1].call_id == traced


async def test_openrouter_takes_the_key_as_a_bearer_and_the_model_it_routes_to(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.save(
        database, "openrouter", "anthropic/claude-sonnet-5.5", SecretStr(ROUTER_KEY), now=NOW
    )
    providers.reply(ToolUse("Calendar", {"day": "today"}))

    parts = await _parts(_atlas(fake_openai, database), _request())

    headers, body = providers.requests[0]
    assert headers["authorization"] == f"Bearer {ROUTER_KEY}"
    assert body["model"] == "anthropic/claude-sonnet-5.5"
    assert [part.call for part in parts if isinstance(part, ToolCallDone)] == [
        ToolCall("toolu_1", "Calendar", '{"day":"today"}')
    ]


async def test_the_users_openai_key_goes_through_the_responses_api_with_their_model(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    users_openai = FakeOpenAI()
    providers.openai = users_openai
    servers_openai = FakeOpenAI()
    model_keys.save(database, "openai", "gpt-6-luna", SecretStr(OPENAI_KEY), now=NOW)
    users_openai.reply("Acme.")

    parts = await _parts(_atlas(servers_openai, database), _request())

    assert isinstance(parts[-1], ModelReply) and parts[-1].text == "Acme."
    assert users_openai.requests[0]["model"] == "gpt-6-luna"
    assert servers_openai.requests == []


def _after_another_models_call(*, calls_allowed: bool = True) -> ModelRequest:
    history = [
        Message("user", "Who renews first?"),
        Message("assistant", "", tool_calls=[ToolCall("call_1", "Calendar", "{}")]),
        Message("tool", "Acme, 1 Dec", tool_call_id="call_1", tool_name="Calendar"),
    ]
    return replace(_request(history), effort="medium", calls_allowed=calls_allowed)


async def _sent_on_atlass_key(model: str, request: ModelRequest) -> dict[str, object]:
    servers = FakeOpenAI()
    servers.reply("Acme.")
    await _parts(OpenAITransport(servers.client(), model=model, profile="dana"), request)
    return servers.requests[0]


@pytest.mark.parametrize(
    ("name", "model", "key", "address"),
    [
        ("openai", "gpt-6-luna", OPENAI_KEY, "api.openai.com/v1/responses"),
        ("deepseek", "deepseek-flash", DEEPSEEK_KEY, "api.deepseek.com/responses"),
        ("kimi", "kimi-k3.1-pro", KIMI_KEY, "api.moonshot.ai/v1/responses"),
    ],
)
@pytest.mark.parametrize("calls_allowed", [True, False])
async def test_a_call_on_the_users_key_is_shaped_as_atlass_own_call_to_that_api(
    database: sqlite3.Connection,
    providers: FakeProviders,
    name: str,
    model: str,
    key: str,
    address: str,
    calls_allowed: bool,
) -> None:
    users = FakeOpenAI()
    providers.openai = users
    model_keys.save(database, name, model, SecretStr(key), now=NOW)
    users.reply("Acme.")
    request = _after_another_models_call(calls_allowed=calls_allowed)

    parts = await _parts(_atlas(FakeOpenAI(), database), request)

    assert isinstance(parts[-1], ModelReply) and parts[-1].usage.cost_usd == 0
    assert [(sent, headers["authorization"]) for sent, headers in providers.responses] == [
        (address, f"Bearer {key}")
    ]
    assert users.requests == [await _sent_on_atlass_key(model, request)]


async def test_a_users_deepseek_key_takes_deepseeks_efforts_ids_and_a_thought_before_calls(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    users = FakeOpenAI()
    providers.openai = users
    model_keys.save(database, "deepseek", "deepseek-flash", SecretStr(DEEPSEEK_KEY), now=NOW)
    users.reply("Acme.")

    await _parts(_atlas(FakeOpenAI(), database), _after_another_models_call())

    body = users.requests[0]
    assert body["model"] == "deepseek-flash"
    assert body["reasoning"] == {"effort": "high"}
    assert "include" not in body and body["user"]
    kinds = [item.get("type") for item in body["input"]]
    assert kinds[kinds.index("function_call") - 1] == "reasoning"


async def test_a_users_kimi_key_takes_kimis_efforts_and_a_wrap_up_without_tools(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    users = FakeOpenAI()
    providers.openai = users
    model_keys.save(database, "kimi", "kimi-k3.1-pro", SecretStr(KIMI_KEY), now=NOW)
    users.reply("Acme.")
    request = replace(_after_another_models_call(calls_allowed=False), effort="none")

    await _parts(_atlas(FakeOpenAI(), database), request)

    body = users.requests[0]
    assert body["model"] == "kimi-k3.1-pro"
    assert body["reasoning"] == {"effort": "low"}
    assert "tools" not in body and "tool_choice" not in body
    assert "include" not in body and "user" not in body


async def test_a_users_openai_key_keeps_openais_efforts_and_encrypted_reasoning(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    users = FakeOpenAI()
    providers.openai = users
    model_keys.save(database, "openai", "gpt-6-luna", SecretStr(OPENAI_KEY), now=NOW)
    users.reply("Acme.")

    await _parts(_atlas(FakeOpenAI(), database), _after_another_models_call(calls_allowed=False))

    body = users.requests[0]
    assert body["reasoning"] == {"effort": "medium"}
    assert body["tool_choice"] == "none" and body["tools"]
    assert body["include"] == ["reasoning.encrypted_content"] and "user" not in body


async def test_a_key_the_provider_refuses_is_kept_as_refused_and_said_plainly(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.remember_plan(database, "own-key")
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW)
    providers.fail(401)
    transport = _atlas(fake_openai, database)

    with pytest.raises(ModelNotSetUp, match="Anthropic refused your key. Save a working one"):
        await _parts(transport, _request())
    with pytest.raises(ModelNotSetUp, match="Anthropic refused your key"):
        await _parts(transport, _request())

    saved = model_keys.saved(database)
    assert saved is not None and saved.refused_at is not None
    assert len(providers.requests) == 1 and fake_openai.requests == []


async def test_on_the_own_key_plan_with_no_key_nothing_goes_out_on_atlass(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.remember_plan(database, "own-key")

    with pytest.raises(ModelNotSetUp, match="Your plan runs on your own AI key"):
        await _parts(_atlas(fake_openai, database), _request())

    assert fake_openai.requests == [] and providers.requests == []


async def test_with_no_gateway_and_no_key_a_call_says_so_and_sizing_one_still_answers(
    database: sqlite3.Connection,
) -> None:
    keyless = OpenAITransport(None, model="deepseek-flash", profile="dana", database=database)

    usable = keyless.usable_tokens(1_000, 16_000)

    assert usable > 0
    with pytest.raises(YourKeyNeeded, match="Add your own AI key, or choose your Claude"):
        await _parts(keyless, _request())


async def test_on_atlass_plan_a_refused_key_falls_back_to_atlass_own(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW)
    model_keys.refused(database, "invalid x-api-key", now=NOW, saved_at=NOW)
    fake_openai.reply("On Atlas's key.")

    parts = await _parts(_atlas(fake_openai, database), _request())

    assert isinstance(parts[-1], ModelReply) and parts[-1].text == "On Atlas's key."
    assert providers.requests == []


@pytest.mark.parametrize("kind", ["overloaded_error", "api_error", "rate_limit_error"])
async def test_an_error_mid_stream_after_a_200_is_worth_trying_again(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders, kind: str
) -> None:
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW)
    providers.reply("Acme ", StreamError(kind))

    with pytest.raises(ModelError) as failed:
        await _parts(_atlas(fake_openai, database), _request())

    assert failed.value.retryable


async def test_a_reply_that_filled_the_models_context_window_is_cut_off_not_an_answer(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW)
    providers.reply("Acme renews", Stopped("model_context_window_exceeded"))

    with pytest.raises(OutputLimitReached):
        await _parts(_atlas(fake_openai, database), _request())


def _unsealable(database: sqlite3.Connection) -> None:
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW)
    database.execute("UPDATE own_model_key SET sealed = ?", (bytes(40),))
    database.commit()


async def test_on_atlass_plan_a_key_that_wont_open_falls_back_to_atlass_own(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    _unsealable(database)
    fake_openai.reply("On Atlas's key.")

    parts = await _parts(_atlas(fake_openai, database), _request())

    assert isinstance(parts[-1], ModelReply) and parts[-1].text == "On Atlas's key."
    assert providers.requests == []


async def test_on_the_own_key_plan_a_key_that_wont_open_waits_for_a_new_one(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.remember_plan(database, "own-key")
    _unsealable(database)

    with pytest.raises(ModelNotSetUp, match="Save it again in Settings › Language"):
        await _parts(_atlas(fake_openai, database), _request())

    assert fake_openai.requests == [] and providers.requests == []


async def test_openai_refusing_the_users_key_with_403_is_kept_as_refused_and_logged_as_theirs(
    database: sqlite3.Connection, providers: FakeProviders, caplog: pytest.LogCaptureFixture
) -> None:
    users_openai = FakeOpenAI()
    providers.openai = users_openai
    model_keys.save(database, "openai", "gpt-6-luna", SecretStr(OPENAI_KEY), now=NOW)
    users_openai.fail(403)

    with pytest.raises(ModelNotSetUp, match="OpenAI refused your key. Save a working one"):
        await _parts(_atlas(FakeOpenAI(), database), _request())

    saved = model_keys.saved(database)
    assert saved is not None and saved.refused_at is not None
    assert "the user's key" in caplog.text and "server's key" not in caplog.text


@pytest.mark.parametrize(
    ("status", "said"),
    [(402, "Your Anthropic account is out of credit"), (403, "Anthropic refused your key")],
)
async def test_a_key_the_provider_wont_use_is_said_by_why(
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    providers: FakeProviders,
    status: int,
    said: str,
) -> None:
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW)
    providers.fail(status)

    with pytest.raises(ModelNotSetUp, match=said):
        await _parts(_atlas(fake_openai, database), _request())


async def test_a_thinking_turn_goes_back_to_the_same_model_unchanged_before_its_tool_use(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW)
    providers.reply(Thinking("Look it up"), ToolUse("Calendar", {"day": "today"}))
    providers.reply("Acme renews first.")
    transport = _atlas(fake_openai, database)
    first = await _parts(transport, _request())
    reply = first[-1]
    assert isinstance(reply, ModelReply)
    assert [part for part in first if isinstance(part, ReasoningDone)]
    history = [
        Message("user", "Who renews first?"),
        reply.message(),
        Message("tool", "Acme, 1 Dec", tool_call_id="toolu_1", tool_name="Calendar"),
    ]

    await _parts(transport, _request(history))

    turns = providers.requests[1][1]["messages"]
    assert [turn["role"] for turn in turns] == ["user", "assistant", "user"]
    assert turns[1]["content"] == [
        {"type": "thinking", "thinking": "Look it up", "signature": "sig-1"},
        {"type": "tool_use", "id": "toolu_1", "name": "Calendar", "input": {"day": "today"}},
    ]
    assert turns[2]["content"][0]["type"] == "tool_result"
    assert turns[2]["content"][0]["tool_use_id"] == "toolu_1"


def test_a_responses_body_says_the_same_as_a_messages_request() -> None:
    body = {
        "model": "claude-sonnet-5-5",
        "instructions": "Help the user.",
        "input": [
            {"type": "message", "role": "developer", "content": "Today is Monday."},
            {"type": "message", "role": "user", "content": "Plan my week."},
            {"type": "reasoning", "id": "rs_1", "encrypted_content": "openai-only"},
            {"type": "message", "role": "assistant", "content": "On it."},
            {"type": "function_call", "call_id": "c1", "name": "Calendar", "arguments": "{}"},
            {"type": "function_call_output", "call_id": "c1", "output": "Nothing booked."},
            {"type": "message", "role": "user", "content": "Read this mail too."},
        ],
        "tools": [{"type": "function", "name": "Calendar", "parameters": {"type": "object"}}],
        "tool_choice": "none",
        "text": {"format": {"type": "json_schema", "name": "plan", "schema": {"type": "object"}}},
        "max_output_tokens": 16_100,
        "user": "anon",
    }

    sent = messages_request(body, effort="medium", summaries=True)

    assert sent["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "[Atlas] Today is Monday."},
                {"type": "text", "text": "Plan my week."},
            ],
        },
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "On it."},
                {"type": "tool_use", "id": "c1", "name": "Calendar", "input": {}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "c1", "content": "Nothing booked."},
                {"type": "text", "text": "Read this mail too."},
            ],
        },
    ]
    assert sent["tool_choice"] == {"type": "none"}
    assert sent["output_config"] == {
        "effort": "medium",
        "format": {"type": "json_schema", "schema": {"type": "object"}},
    }
    assert sent["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert sent["max_tokens"] == 16_100 and sent["metadata"] == {"user_id": "anon"}
    assert sent["cache_control"] == {"type": "ephemeral"}


async def test_failed_tool_results_carry_is_error_on_messages_transport(
    fake_openai: FakeOpenAI, database: sqlite3.Connection, providers: FakeProviders
) -> None:
    from atlas.store.sessions import DisplayMetadata, Message, ToolCall

    model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW)
    providers.reply("Handled.")
    messages = [
        Message("user", "Check both."),
        Message(
            "assistant",
            "",
            tool_calls=[
                ToolCall("c-fail", "Read", '{"path": "missing.txt"}'),
                ToolCall("c-ok", "Read", '{"path": "ok.txt"}'),
            ],
        ),
        Message(
            "tool",
            '{"error": "not found"}',
            tool_call_id="c-fail",
            tool_name="Read",
            display_metadata=DisplayMetadata(ok=False),
        ),
        Message(
            "tool",
            '{"content": "hello"}',
            tool_call_id="c-ok",
            tool_name="Read",
            display_metadata=DisplayMetadata(ok=True),
        ),
    ]
    request = replace(_request(), history=messages)

    await _parts(_atlas(fake_openai, database), request)

    _, sent = providers.requests[0]
    results = {
        block["tool_use_id"]: block
        for block in sent["messages"][-1]["content"]
        if block.get("type") == "tool_result"
    }
    assert results["c-fail"].get("is_error") is True
    assert "is_error" not in results["c-ok"]


def test_messages_request_keeps_adaptive_thinking_when_summaries_are_off() -> None:
    body = {
        "model": "claude-opus-5-5",
        "max_output_tokens": 16_000,
        "instructions": "Help the user.",
        "input": [{"type": "message", "role": "user", "content": "Hi."}],
    }

    without_summaries = messages_request(body, effort="high", summaries=False)
    with_summaries = messages_request(body, effort="high", summaries=True)
    without_effort = messages_request(body, effort=None, summaries=False)

    assert without_summaries["thinking"] == {"type": "adaptive"}
    assert with_summaries["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert "thinking" not in without_effort


@pytest.mark.parametrize(
    ("name", "key", "said"),
    [
        ("anthropic", CLAUDE_KEY, "works"),
        ("openrouter", ROUTER_KEY, "works"),
        ("openai", OPENAI_KEY, "works"),
        ("anthropic", "sk-ant-api03-revoked", "refused"),
        ("deepseek", DEEPSEEK_KEY, "works"),
        ("deepseek", "sk-deepseek-revoked", "refused"),
        ("kimi", KIMI_KEY, "works"),
        ("kimi", "sk-kimi-revoked", "refused"),
    ],
)
async def test_a_key_is_checked_with_one_free_read(
    providers: FakeProviders, name: str, key: str, said: str
) -> None:
    assert await own_model.check_key(PROVIDERS[name], SecretStr(key)) == said  # pyright: ignore[reportArgumentType] - names from the table
    assert len(providers.checks) == 1


@pytest.mark.parametrize(
    ("name", "key", "read"),
    [
        ("deepseek", DEEPSEEK_KEY, "api.deepseek.com/models"),
        ("kimi", KIMI_KEY, "api.moonshot.ai/v1/models"),
    ],
)
async def test_deepseek_and_kimi_keys_are_checked_by_listing_models_and_unreached_is_no_refusal(
    providers: FakeProviders, name: str, key: str, read: str
) -> None:
    assert await own_model.check_key(PROVIDERS[name], SecretStr(key)) == "works"  # pyright: ignore[reportArgumentType] - names from the table
    providers.unreachable.add(read.split("/")[0])

    assert await own_model.check_key(PROVIDERS[name], SecretStr(key)) == "unreached"  # pyright: ignore[reportArgumentType] - names from the table
    assert providers.checks == [read, read]


async def test_openai_transport_steps_down_and_omits_effort_when_model_refuses_it(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    import json
    from typing import Any

    import httpx2

    sent_bodies: list[dict[str, Any]] = []
    users_openai = FakeOpenAI()
    users_openai.reply("Answered without reasoning.")
    users_openai.reply("Second turn remembers.")

    class _OpenAiOnly(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            body: dict[str, Any] = json.loads(request.content)
            sent_bodies.append(body)
            if "reasoning" in body:
                return httpx2.Response(
                    400,
                    json={
                        "error": {
                            "message": (
                                "Unsupported parameter: 'reasoning.effort' is not supported"
                                " with this model."
                            ),
                            "type": "invalid_request_error",
                            "param": "reasoning.effort",
                        }
                    },
                )
            return await users_openai.handle_async_request(request)

    own_model.use_http(_OpenAiOnly())
    model_keys.save(database, "openai", "gpt-4.1", SecretStr(OPENAI_KEY), now=NOW)
    transport = _atlas(FakeOpenAI(), database)

    req_max = replace(_request(), effort="max")
    first = await _parts(transport, req_max)
    second = await _parts(transport, req_max)

    assert isinstance(first[-1], ModelReply) and first[-1].text == "Answered without reasoning."
    assert isinstance(second[-1], ModelReply) and second[-1].text == "Second turn remembers."
    # First turn tries xhigh -> high -> omitted; second turn goes straight to omitted.
    assert [body.get("reasoning") for body in sent_bodies] == [
        {"effort": "xhigh"},
        {"effort": "high"},
        None,
        None,
    ]


async def test_messages_and_gemini_transports_omit_effort_when_model_refuses_it(
    database: sqlite3.Connection,
) -> None:
    import json
    from typing import Any

    import httpx2

    from tests.fakes.fake_model_providers import GoogleError

    # Anthropic / OpenRouter Messages fallback
    msg_bodies: list[dict[str, Any]] = []
    fake = FakeProviders(keys={CLAUDE_KEY, "AIzaSy-test-gemini-key"})
    fake.reply("Works without effort.")
    fake.reply("Second turn remembers.")

    class _MessagesGate(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.method == "POST":
                body: dict[str, Any] = json.loads(request.content)
                msg_bodies.append(body)
                if "output_config" in body and "effort" in body["output_config"]:
                    return httpx2.Response(
                        400,
                        json={
                            "type": "error",
                            "error": {
                                "type": "invalid_request_error",
                                "message": "This model does not support the effort parameter.",
                            },
                        },
                    )
            return await fake.handle_async_request(request)

    own_model.use_http(_MessagesGate())
    model_keys.save(database, "anthropic", "claude-3-5-sonnet", SecretStr(CLAUDE_KEY), now=NOW)
    transport = _atlas(FakeOpenAI(), database)

    first = await _parts(transport, replace(_request(), effort="high"))
    second = await _parts(transport, replace(_request(), effort="high"))
    assert isinstance(first[-1], ModelReply) and first[-1].text == "Works without effort."
    assert isinstance(second[-1], ModelReply) and second[-1].text == "Second turn remembers."
    assert [body.get("output_config") for body in msg_bodies] == [{"effort": "high"}, None, None]

    # Gemini generateContent fallback
    gem_bodies: list[dict[str, Any]] = []
    gem_fake = FakeProviders(keys={"AIzaSy-test-gemini-key"})
    gem_fake.reply("Gemini works without thinkingLevel.")

    class _GeminiGate(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.method == "POST":
                body: dict[str, Any] = json.loads(request.content)
                gem_bodies.append(body)
                gen = body.get("generationConfig")
                if isinstance(gen, dict) and "thinkingConfig" in gen:
                    return GoogleError(
                        400, "INVALID_ARGUMENT", "Thinking level is not supported for this model."
                    ).answer()
            return await gem_fake.handle_async_request(request)

    own_model.use_http(_GeminiGate())
    model_keys.save(
        database, "gemini", "gemini-2.0-flash", SecretStr("AIzaSy-test-gemini-key"), now=NOW + 1
    )
    gem_reply = await _parts(transport, replace(_request(), effort="high"))
    assert isinstance(gem_reply[-1], ModelReply)
    assert gem_reply[-1].text == "Gemini works without thinkingLevel."
    assert [
        isinstance(body.get("generationConfig"), dict)
        and "thinkingConfig" in body["generationConfig"]
        for body in gem_bodies
    ] == [True, False]


async def test_openrouter_requests_enforce_no_data_collection_and_anthropic_omits_it(
    database: sqlite3.Connection,
) -> None:
    from atlas.model_providers import PROVIDERS

    or_key = "sk-or-v1-zdr-test-key"
    fake = FakeProviders(keys={or_key, CLAUDE_KEY})
    fake.reply("From OpenRouter.")
    fake.reply("From Anthropic.")

    own_model.use_http(fake)
    try:
        model_keys.save(
            database, "openrouter", "anthropic/claude-sonnet-5.5", SecretStr(or_key), now=NOW
        )
        transport = _atlas(FakeOpenAI(), database)
        await _parts(transport, _request())

        model_keys.save(
            database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=NOW + 1
        )
        await _parts(transport, _request())
    finally:
        own_model.use_http(None)

    assert len(fake.requests) == 2
    _, or_body = fake.requests[0]
    _, ant_body = fake.requests[1]
    assert or_body.get("provider") == {"data_collection": "deny"}
    assert "provider" not in ant_body

    or_sent = own_model.sent(
        PROVIDERS["openrouter"], "anthropic/claude-sonnet-5.5", _request(), "p"
    )
    ant_sent = own_model.sent(PROVIDERS["anthropic"], "claude-sonnet-5-5", _request(), "p")
    assert or_sent.get("provider") == {"data_collection": "deny"}
    assert "provider" not in ant_sent
