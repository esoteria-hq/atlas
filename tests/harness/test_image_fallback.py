"""Image fallback for text-only local Language models (`sees=False`): routes user images and
screenshot calls through a ready vision model when available, or emits an explicit actionable
message naming Settings › Models › Language and Settings › Models › Video."""

import base64
import io
import sqlite3
from collections.abc import AsyncGenerator, Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from PIL import Image
from pydantic import SecretStr

from atlas import video_models
from atlas.harness import image_fallback, own_model
from atlas.harness.model_errors import ModelError
from atlas.harness.openai_transport import (
    ModelReply,
    ModelRequest,
    OpenAITransport,
    StreamPart,
    TextDelta,
)
from atlas.harness.vision import Looker
from atlas.model_providers import ServerModel
from atlas.pictures import Picture
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.sessions import Message
from atlas.tools.registry import LookFailed
from tests.fakes.fake_model_server import FakeModelServer
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

NOW = 1_800_000_000.0
TEXT_ONLY_SERVER = ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=False)


def _png_picture(color: str = "red") -> Picture:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, "PNG")
    return Picture("image/png", base64.b64encode(buf.getvalue()).decode())


class _FakeVisionHelper:
    def __init__(
        self,
        model: str = "qwen2.5vl:7b",
        answer: str = "Invoice #4042 for Acme Corp, total $1,250.00 due Dec 30.",
        *,
        error: ModelError | None = None,
    ) -> None:
        self.model = model
        self._answer = answer
        self._error = error
        self.requests: list[ModelRequest] = []

    async def stream(
        self, request: ModelRequest, *, heard: object = None
    ) -> AsyncGenerator[StreamPart]:
        self.requests.append(request)
        if self._error is not None:
            raise self._error
        yield TextDelta(self._answer)
        yield ModelReply(self.model, self._answer)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    image_fallback.clear_cache()
    image_fallback.use_vision_helper(None)
    yield
    image_fallback.clear_cache()
    image_fallback.use_vision_helper(None)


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


def _save_text_only_language(database: sqlite3.Connection) -> None:
    model_keys.save(
        database, "model-server", "qwen3:4b", SecretStr(""), now=NOW, server=TEXT_ONLY_SERVER
    )


def _atlas_transport(database: sqlite3.Connection) -> OpenAITransport:
    return OpenAITransport(
        FakeOpenAI().client(), model="deepseek-flash", profile="dana", database=database
    )


def _request(
    history: list[Message] | None = None, *, picture: Picture | None = None
) -> ModelRequest:
    return ModelRequest(
        "Help the user.",
        history or [Message("user", "What is on this screen?")],
        "low",
        256,
        picture=picture,
        cache_scope="chat",
        runs_own=False,
    )


async def _reply(transport: OpenAITransport, request: ModelRequest) -> ModelReply:
    parts = [part async for part in transport.stream(request)]
    assert isinstance(parts[-1], ModelReply)
    return parts[-1]


async def test_text_only_local_model_routes_message_image_through_vision_helper(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save_text_only_language(database)
    helper = _FakeVisionHelper()
    image_fallback.use_vision_helper(lambda _p, _db, _clk: helper)
    assert server.openai is not None
    server.openai.reply("The invoice total is $1,250.00.")

    picture = _png_picture("blue")
    history = [Message("user", "What is the total on this invoice?", pictures=(picture,))]
    reply = await _reply(_atlas_transport(database), _request(history))

    assert reply.text == "The invoice total is $1,250.00."
    assert len(helper.requests) == 1
    assert helper.requests[0].picture == picture
    assert "What is the total on this invoice?" in helper.requests[0].history[0].content

    assert len(server.calls) == 1
    _, body = server.calls[0]
    sent_text = str(body["input"][-1])
    assert "input_image" not in sent_text
    assert "What is the total on this invoice?" in sent_text
    assert "Visual notes from qwen2.5vl:7b" in sent_text
    assert "Invoice #4042 for Acme Corp, total $1,250.00" in sent_text


async def test_text_only_local_model_caches_visual_notes_across_turns(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save_text_only_language(database)
    helper = _FakeVisionHelper()
    image_fallback.use_vision_helper(lambda _p, _db, _clk: helper)
    assert server.openai is not None
    server.openai.reply("Turn 1.")
    server.openai.reply("Turn 2.")

    picture = _png_picture("green")
    history = [Message("user", "Check this receipt.", pictures=(picture,))]
    transport = _atlas_transport(database)
    await _reply(transport, _request(history))
    await _reply(transport, _request(history))

    assert len(helper.requests) == 1
    assert len(server.calls) == 2


async def test_text_only_local_model_uses_configured_video_model_server_end_to_end(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save_text_only_language(database)
    video_models.save_server("http://127.0.0.1:11434/v1", "qwen2.5vl:7b")
    assert server.openai is not None
    server.openai.reply("Red banner with text 'Deploy complete'.")
    server.openai.reply("The screenshot confirms the deploy completed.")

    picture = _png_picture("red")
    history = [Message("user", "Did the deploy succeed?", pictures=(picture,))]
    reply = await _reply(_atlas_transport(database), _request(history))

    assert reply.text == "The screenshot confirms the deploy completed."
    assert server.asked == [
        "POST http://127.0.0.1:11434/v1/responses",
        "POST http://127.0.0.1:11434/v1/responses",
    ]
    _, vision_body = server.calls[0]
    _, text_body = server.calls[1]
    assert vision_body["model"] == "qwen2.5vl:7b"
    assert "input_image" in str(vision_body["input"])
    assert text_body["model"] == "qwen3:4b"
    assert "input_image" not in str(text_body["input"])
    assert "Deploy complete" in str(text_body["input"][-1])


async def test_looker_screenshot_routes_through_vision_fallback_on_text_only_model(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save_text_only_language(database)
    video_models.save_server("http://127.0.0.1:11434/v1", "gemma3:12b")
    assert server.openai is not None
    server.openai.reply("The Checkout button is disabled.")

    looker = Looker(
        database,
        _atlas_transport(database),
        effort="low",
        clock=lambda: datetime.now(UTC),
    )
    answer = await looker.for_session("sess-1")(
        _png_picture("yellow"), "Is the Checkout button enabled?"
    )

    assert answer == "The Checkout button is disabled."
    assert server.asked == ["POST http://127.0.0.1:11434/v1/responses"]
    assert server.calls[0][1]["model"] == "gemma3:12b"


async def test_text_only_local_model_emits_actionable_note_when_no_vision_model_configured(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save_text_only_language(database)
    assert server.openai is not None
    server.openai.reply("I cannot see attached images right now.")

    history = [Message("user", "Read this chart.", pictures=(_png_picture("purple"),))]
    await _reply(_atlas_transport(database), _request(history))

    assert len(server.calls) == 1
    _, body = server.calls[0]
    sent_text = str(body["input"][-1])
    assert "input_image" not in sent_text
    assert "Read this chart." in sent_text
    assert "text-only" in sent_text
    assert "Settings › Models › Language" in sent_text
    assert "Settings › Models › Video" in sent_text


async def test_looker_emits_actionable_error_when_no_vision_model_configured(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save_text_only_language(database)
    looker = Looker(
        database,
        _atlas_transport(database),
        effort="low",
        clock=lambda: datetime.now(UTC),
    )

    with pytest.raises(LookFailed) as failed:
        await looker.for_session("sess-2")(_png_picture("white"), "What is shown?")

    message = str(failed.value)
    assert "text-only" in message
    assert "Settings › Models › Language" in message
    assert "Settings › Models › Video" in message
    assert server.calls == []


async def test_vision_helper_failure_falls_back_to_explicit_note_without_400(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save_text_only_language(database)
    broken = _FakeVisionHelper(error=ModelError("vision backend unavailable", retryable=True))
    image_fallback.use_vision_helper(lambda _p, _db, _clk: broken)
    assert server.openai is not None
    server.openai.reply("The vision helper was unavailable, please paste the text.")

    history = [Message("user", "What error is shown?", pictures=(_png_picture("black"),))]
    reply = await _reply(_atlas_transport(database), _request(history))

    assert reply.text == "The vision helper was unavailable, please paste the text."
    _, body = server.calls[0]
    sent_text = str(body["input"][-1])
    assert "input_image" not in sent_text
    assert "vision backend unavailable" in sent_text
    assert "Settings › Models › Video" in sent_text


async def test_vision_fallback_error_on_screenshot_not_rewritten_as_local_server_error(
    database: sqlite3.Connection, server: FakeModelServer
) -> None:
    _save_text_only_language(database)
    broken = _FakeVisionHelper(error=ModelError("Gemini quota reached", status=500))
    image_fallback.use_vision_helper(lambda _p, _db, _clk: broken)

    with pytest.raises(ModelError, match="Gemini quota reached"):
        await _reply(_atlas_transport(database), replace(_request(), picture=_png_picture("gray")))

    assert server.calls == []
