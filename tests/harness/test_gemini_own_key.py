"""A profile's model calls on the user's own Gemini key (`harness.generate_content_transport`),
through Gemini's `streamGenerateContent`, which needs a function call's thought signature sent
back with it."""

import base64
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic import SecretStr

from atlas.harness import own_model
from atlas.harness.openai_transport import (
    CallTraced,
    ContextOverflow,
    ModelError,
    ModelNotSetUp,
    ModelReply,
    ModelRequest,
    OpenAITransport,
    OutputLimitReached,
    OutputSchema,
    ReasoningThought,
    TextDelta,
    ToolCallDone,
)
from atlas.model_providers import PROVIDERS
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.sessions import Message, ToolCall
from tests.fakes.fake_model_providers import (
    FakeProviders,
    GoogleError,
    Quota,
    Stopped,
    Thinking,
    ToolUse,
)
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

GEMINI_KEY = "AIzaSy-the-users-own-gemini-key"
NOW = 1_800_000_000.0
STREAM = (
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash"
    ":streamGenerateContent?alt=sse"
)
CALENDAR = {
    "type": "function",
    "name": "Calendar",
    "description": "The user's calendar.",
    "parameters": {
        "type": "object",
        "properties": {"day": {"type": ["string", "null"]}},
        "required": ["day"],
        "additionalProperties": False,
    },
}


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        model_keys.save(
            connection, "gemini", "gemini-3.8-flash", SecretStr(GEMINI_KEY), now=NOW - 60
        )
        yield connection


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={GEMINI_KEY})
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def _atlas(database: sqlite3.Connection, servers: FakeOpenAI | None = None) -> OpenAITransport:
    return OpenAITransport(
        (servers or FakeOpenAI()).client(),
        model="deepseek-flash",
        profile="dana",
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
    )


def _request(history: list[Message] | None = None, **changed: Any) -> ModelRequest:
    request = ModelRequest(
        "Help the user.",
        history or [Message("user", "Who renews first?")],
        "high",
        100,
        tools=[CALENDAR],
        cache_scope="chat",
        runs_own=False,
        reasoning_summary="auto",
    )
    return replace(request, **changed)


async def _parts(transport: OpenAITransport, request: ModelRequest) -> list[object]:
    return [part async for part in transport.stream(request)]


def _sent(providers: FakeProviders, index: int = -1) -> dict[str, Any]:
    return providers.requests[index][1]


async def test_a_call_goes_to_gemini_on_the_users_key_in_its_header_never_the_servers(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    servers = FakeOpenAI()
    providers.reply(Thinking("Looking at renewals"), "Acme ", "renews first.")

    parts = await _parts(_atlas(database, servers), _request())

    headers, body = providers.requests[0]
    assert providers.addresses == [STREAM]
    assert headers["x-goog-api-key"] == GEMINI_KEY and "authorization" not in headers
    assert body["systemInstruction"] == {"parts": [{"text": "Help the user."}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "Who renews first?"}]}]
    assert body["tools"] == [
        {
            "functionDeclarations": [
                {
                    "name": "Calendar",
                    "description": "The user's calendar.",
                    "parametersJsonSchema": CALENDAR["parameters"],
                }
            ]
        }
    ]
    assert body["generationConfig"]["thinkingConfig"] == {
        "thinkingLevel": "high",
        "includeThoughts": True,
    }
    assert body["generationConfig"]["maxOutputTokens"] >= 100
    assert [part.text for part in parts if isinstance(part, ReasoningThought)] == [
        "Looking at renewals"
    ]
    assert [part.text for part in parts if isinstance(part, TextDelta)] == [
        "Acme ",
        "renews first.",
    ]
    reply = parts[-1]
    assert isinstance(reply, ModelReply) and reply.text == "Acme renews first."
    assert reply.model == "gemini-3.8-flash" and reply.usage.cost_usd == 0
    assert (reply.usage.input_tokens, reply.usage.cached_tokens) == (40, 80)
    assert (reply.usage.output_tokens, reply.usage.reasoning_tokens) == (42, 12)
    assert servers.requests == []


async def test_a_function_call_and_its_result_go_back_with_the_calls_signature(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.reply(Thinking("I'll check"), ToolUse("Calendar", {"day": "today"}, id="fc_1"))
    providers.reply("Acme renews today.")
    transport = _atlas(database)

    parts = await _parts(transport, _request())
    reply = parts[-1]
    assert isinstance(reply, ModelReply)
    assert [part.call for part in parts if isinstance(part, ToolCallDone)] == [
        ToolCall("fc_1", "Calendar", json.dumps({"day": "today"}, separators=(",", ":")))
    ]
    history = [
        Message("user", "Who renews first?"),
        reply.message(),
        Message("tool", "Acme, today", tool_call_id="fc_1", tool_name="Calendar"),
    ]
    await _parts(transport, _request(history))

    model, results = _sent(providers)["contents"][1:]
    assert model == {
        "role": "model",
        "parts": [
            {
                "functionCall": {"id": "fc_1", "name": "Calendar", "args": {"day": "today"}},
                "thoughtSignature": "sig-fc_1",
            }
        ],
    }
    assert results["role"] == "user"
    response = results["parts"][0]["functionResponse"]
    assert (response["id"], response["name"]) == ("fc_1", "Calendar")
    assert "Acme, today" in response["response"]["output"]


async def test_a_call_on_the_users_gemini_key_names_the_call_it_traced_first_and_in_its_reply(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.reply("Acme.")

    parts = await _parts(_atlas(database), _request())

    [(traced,)] = database.execute("SELECT id FROM trace_calls").fetchall()
    assert parts[0] == CallTraced(traced)
    assert isinstance(parts[-1], ModelReply) and parts[-1].call_id == traced


async def test_calls_gemini_gave_no_id_get_one_each_and_the_signature_rides_the_first(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.reply(ToolUse("Calendar", {"day": "today"}, id=""), ToolUse("Calendar", {}, id=""))

    parts = await _parts(_atlas(database), _request())

    calls = [part.call for part in parts if isinstance(part, ToolCallDone)]
    assert len({call.call_id for call in calls}) == 2 and all(call.call_id for call in calls)
    reply = parts[-1]
    assert isinstance(reply, ModelReply)
    providers.reply("Done.")
    results = [
        Message("tool", "free", tool_call_id=call.call_id, tool_name="Calendar") for call in calls
    ]
    await _parts(_atlas(database), _request([Message("user", "Who?"), reply.message(), *results]))
    model = _sent(providers)["contents"][1]
    assert [part.get("thoughtSignature") for part in model["parts"]] == ["sig-Calendar", None]
    assert [part["functionCall"]["id"] for part in model["parts"]] == [c.call_id for c in calls]


async def test_calls_another_model_made_go_with_googles_skip_signature(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.reply("Acme.")
    history = [
        Message("user", "Who renews first?"),
        Message(
            "assistant",
            "",
            tool_calls=[ToolCall("call_1", "Calendar", "{}"), ToolCall("call_2", "Calendar", "{}")],
        ),
        Message("tool", "Acme, 1 Dec", tool_call_id="call_1", tool_name="Calendar"),
        Message("tool", "Beta, 3 Dec", tool_call_id="call_2", tool_name="Calendar"),
    ]

    await _parts(_atlas(database), _request(history))

    model = _sent(providers)["contents"][1]
    assert [part.get("thoughtSignature") for part in model["parts"]] == [
        "skip_thought_signature_validator",
        None,
    ]


async def test_a_reply_with_no_call_keeps_its_signature_for_its_words(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.reply("Acme.")
    transport = _atlas(database)
    reply = (await _parts(transport, _request()))[-1]
    assert isinstance(reply, ModelReply)
    providers.reply("Beta.")

    await _parts(
        transport, _request([Message("user", "Who?"), reply.message(), Message("user", "And?")])
    )

    assert _sent(providers)["contents"][1] == {
        "role": "model",
        "parts": [{"text": "Acme.", "thoughtSignature": "sig-text"}],
    }


async def test_structured_output_and_a_call_that_may_call_nothing_are_said_as_geminis(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.reply("Acme.")
    schema = {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]}
    request = _request(
        output=OutputSchema("title", schema),
        calls_allowed=False,
        effort="none",
        reasoning_summary="none",
    )

    await _parts(_atlas(database), request)

    config = _sent(providers)["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"] == schema
    assert config["thinkingConfig"] == {"thinkingLevel": "low"}
    assert _sent(providers)["toolConfig"] == {"functionCallingConfig": {"mode": "NONE"}}


async def test_a_key_google_refuses_mid_run_is_kept_as_refused_and_said_plainly(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.remember_plan(database, "own-key")
    providers.keys.clear()
    transport = _atlas(database)

    with pytest.raises(ModelNotSetUp, match="Gemini refused your key. Save a working one"):
        await _parts(transport, _request())
    with pytest.raises(ModelNotSetUp, match="Gemini refused your key"):
        await _parts(transport, _request())

    saved = model_keys.saved(database)
    assert saved is not None and saved.refused_at is not None
    assert len(providers.requests) == 1


async def test_the_free_tiers_limit_a_minute_is_waited_out_as_google_asks(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.fail(Quota("minute", retry_delay="31s"))

    with pytest.raises(ModelError) as raised:
        await _parts(_atlas(database), _request())

    error = raised.value
    assert error.retryable and error.status == 429 and error.retry_after == 31
    assert str(error) == (
        "Gemini's free tier takes only so many calls a minute, and Atlas reached it."
        " Try again in a minute."
    )
    assert error.failure == "model_busy"


async def test_the_free_tiers_allowance_used_up_today_is_said_and_waited_until_it_renews(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.fail(Quota("day", retry_delay="12s"))
    pacific = datetime.fromtimestamp(NOW, ZoneInfo("America/Los_Angeles"))
    renews = (pacific + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    with pytest.raises(ModelError) as raised:
        await _parts(_atlas(database), _request())

    error = raised.value
    assert error.retryable and error.status == 429
    assert error.retry_after == renews.timestamp() - NOW
    hours = round((renews.timestamp() - NOW) / 3600)
    assert str(error) == (
        "Your free Gemini allowance for gemini-3.8-flash is used up for today. It renews at"
        f" midnight Pacific time, in about {hours} hours. Until then, choose another Gemini"
        " model in Settings › Language."
    )
    saved = model_keys.saved(database)
    assert saved is not None and saved.refused_at is None


async def test_a_model_the_free_tier_doesnt_include_is_said_so_not_used_up_for_today(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    model_keys.remember_plan(database, "own-key")
    providers.fail(Quota("none", retry_delay="52409s"))

    with pytest.raises(ModelNotSetUp) as raised:
        await _parts(_atlas(database), _request())

    error = raised.value
    assert not error.retryable
    assert str(error) == (
        "Gemini's free tier doesn't include gemini-3.8-flash. Choose another Gemini model in"
        " Settings › Language, or turn on billing for your key in Google AI Studio."
    )
    saved = model_keys.saved(database)
    assert saved is not None and saved.refused_at is None


async def test_a_model_google_says_is_too_busy_is_said_so_and_tried_again(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.fail(
        GoogleError(
            503,
            "UNAVAILABLE",
            "This model is currently experiencing high demand. Spikes in demand are usually"
            " temporary. Please try again later.",
        )
    )

    with pytest.raises(ModelError) as raised:
        await _parts(_atlas(database), _request())

    error = raised.value
    assert error.retryable and error.status == 503
    assert str(error) == (
        "Gemini's gemini-3.8-flash is too busy to answer right now. Try again in a moment, or"
        " choose another Gemini model in Settings › Language."
    )


async def test_a_reply_cut_off_at_its_limit_or_withheld_is_no_answer(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.reply("Acme ", Stopped("MAX_TOKENS"))
    providers.reply(Stopped("SAFETY"))
    transport = _atlas(database)

    with pytest.raises(OutputLimitReached):
        await _parts(transport, _request())
    with pytest.raises(ModelError, match="declined") as raised:
        await _parts(transport, _request())
    assert not raised.value.retryable


async def test_a_conversation_longer_than_the_models_window_is_too_long_not_a_fault(
    database: sqlite3.Connection, providers: FakeProviders
) -> None:
    providers.fail(
        GoogleError(
            400,
            "INVALID_ARGUMENT",
            "The input token count (1200000) exceeds the maximum number of tokens allowed"
            " (1048576).",
        )
    )

    with pytest.raises(ContextOverflow):
        await _parts(_atlas(database), _request())


@pytest.mark.parametrize(("key", "said"), [(GEMINI_KEY, "works"), ("AIza-deleted", "refused")])
async def test_a_gemini_key_is_checked_by_listing_models_with_the_key_in_its_header(
    providers: FakeProviders, key: str, said: str
) -> None:
    assert await own_model.check_key(PROVIDERS["gemini"], SecretStr(key)) == said
    providers.unreachable.add("generativelanguage.googleapis.com")
    assert await own_model.check_key(PROVIDERS["gemini"], SecretStr(key)) == "unreached"

    assert providers.addresses == [
        "https://generativelanguage.googleapis.com/v1beta/models",
        "https://generativelanguage.googleapis.com/v1beta/models",
    ]
