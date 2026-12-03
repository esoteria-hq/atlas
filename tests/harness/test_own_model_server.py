"""A profile's model calls on the user's own model server (`harness.own_model`, the `model-server`
row of `model_providers`): they go to the address its check kept, with the model and any key the
user gave; their budget is the window the server runs the model with; a model that can't call
tools is sent none, and one that can't take pictures none either, the user told plainly; the
first word may take many minutes; and a server that stops answering is named in the user's
words."""

import base64
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace

import pytest
from pydantic import SecretStr

from atlas.config import ExecutionPolicy
from atlas.harness import own_model
from atlas.harness.model_call_limits import Limits
from atlas.harness.model_errors import ContextOverflow, ModelError
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.model_providers import ServerModel
from atlas.pictures import Picture
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.fakes.fake_model_server import FakeModelServer
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

NOW = 1_800_000_000.0
QWEN = ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=False)
PICTURE = Picture("image/png", base64.b64encode(b"a page").decode())


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


@pytest.fixture
def server() -> Iterator[FakeModelServer]:
    fake = FakeModelServer(openai=FakeOpenAI())
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def _save(
    database: sqlite3.Connection, found: ServerModel = QWEN, key: str = "", now: float = NOW
) -> None:
    model_keys.save(database, "model-server", "qwen3:4b", SecretStr(key), now=now, server=found)


def _request(history: list[Message] | None = None) -> ModelRequest:
    return ModelRequest(
        "Help the user.",
        history or [Message("user", "Who renews first?")],
        "medium",
        100,
        tools=[{"type": "function", "name": "Calendar", "parameters": {"type": "object"}}],
        cache_scope="chat",
    )


def _atlas(database: sqlite3.Connection) -> OpenAITransport:
    servers = FakeOpenAI()
    return OpenAITransport(
        servers.client(), model="deepseek-flash", profile="dana", database=database
    )


async def _reply(transport: OpenAITransport, request: ModelRequest) -> ModelReply:
    parts = [part async for part in transport.stream(request)]
    assert isinstance(parts[-1], ModelReply)
    return parts[-1]


async def test_a_call_goes_to_the_servers_address_with_the_users_model_and_costs_nothing(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save(database)
    assert server.openai is not None
    server.openai.reply("Acme renews first.")

    reply = await _reply(_atlas(database), _request())

    assert reply.text == "Acme renews first." and reply.usage.cost_usd == 0
    assert server.asked == ["POST http://127.0.0.1:11434/v1/responses"]
    headers, body = server.calls[0]
    assert body["model"] == "qwen3:4b" and body["store"] is False
    assert body["reasoning"] == {"effort": "medium"} and "include" not in body
    assert body["tools"][0]["name"] == "Calendar"
    assert "user" not in body
    assert headers["authorization"] == "Bearer no-key"


async def test_a_key_the_user_gave_goes_as_a_bearer(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save(database, key="vllm-token-for-the-gpu-box")
    assert server.openai is not None
    server.openai.reply("Acme.")

    await _reply(_atlas(database), _request())

    headers, _ = server.calls[0]
    assert headers["authorization"] == "Bearer vllm-token-for-the-gpu-box"


async def test_the_budget_is_the_window_the_server_runs_the_model_with(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save(database)
    transport = _atlas(database)

    assert transport.usable_tokens(16_000, 16_000) == 131_072 - 32_000
    _save(database, replace(QWEN, window=None), now=NOW + 1)
    assert transport.usable_tokens(16_000, 16_000) == 131_072 - 32_000
    _save(database, replace(QWEN, window=200_000), now=NOW + 2)
    assert transport.usable_tokens(16_000, 16_000) == 200_000 - 32_000


async def test_a_model_that_cant_call_tools_is_sent_none_and_its_words_come_back(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save(database, replace(QWEN, acts=False))
    assert server.openai is not None
    server.openai.reply("I can only chat here.")

    reply = await _reply(_atlas(database), _request())

    _, body = server.calls[0]
    assert "tools" not in body and "tool_choice" not in body
    assert reply.text == "I can only chat here."


async def test_a_picture_the_user_sent_reaches_a_model_that_cant_see_as_a_plain_note(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save(database)
    assert server.openai is not None
    server.openai.reply("I can't see it.")
    history = [Message("user", "What does this say?", pictures=(PICTURE,))]

    await _reply(_atlas(database), _request(history))

    _, body = server.calls[0]
    sent = body["input"][-1]
    assert "input_image" not in str(sent)
    assert "can't take pictures" in str(sent)
    assert "What does this say?" in str(sent)


async def test_a_model_that_sees_is_sent_the_picture(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save(database, replace(QWEN, sees=True))
    assert server.openai is not None
    server.openai.reply("It says Acme.")
    history = [Message("user", "What does this say?", pictures=(PICTURE,))]

    await _reply(_atlas(database), _request(history))

    _, body = server.calls[0]
    assert "input_image" in str(body["input"][-1])


async def test_looking_at_a_page_on_a_model_that_cant_see_says_so_and_sends_nothing(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save(database)
    request = replace(_request(), tools=(), picture=PICTURE)

    with pytest.raises(ModelError, match="can't take pictures") as refused:
        await _reply(_atlas(database), request)

    assert refused.value.retryable is False
    assert server.calls == []


async def test_a_server_whose_window_the_conversation_outgrew_is_an_overflow(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save(database)
    assert server.openai is not None
    server.openai.fail(
        400,
        message="request (140067 tokens) exceeds the available context size (131072 tokens),"
        " try increasing it",
    )

    with pytest.raises(ContextOverflow):
        await _reply(_atlas(database), _request())


async def test_a_server_that_stopped_answering_is_named_in_the_users_words(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save(database)
    server.unreachable = True

    with pytest.raises(
        ModelError, match="couldn't reach your model server at http://127.0.0.1:11434"
    ) as failed:
        await _reply(_atlas(database), _request())

    assert failed.value.retryable is True


def test_a_model_server_may_take_many_minutes_to_begin_answering() -> None:
    policy = ExecutionPolicy()

    hosted = Limits.of(policy, quiet_thinking=False)
    own = Limits.of(policy, quiet_thinking=False, own_server=True)

    assert hosted.first_token == policy.model_first_token_seconds
    assert own.first_token == policy.model_server_first_token_seconds >= 30 * 60
    assert own.idle == policy.model_server_idle_seconds > hosted.idle
