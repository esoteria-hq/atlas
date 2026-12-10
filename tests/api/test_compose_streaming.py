"""Live Compose streaming, slow STT open cancellation, and single opening skill catalog walk."""

import asyncio
import threading
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.api.app import create_app
from atlas.config import Efforts, LanguageModelConfig
from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
from atlas.harness.agent import Agent
from atlas.listened import Listening
from atlas.skills import catalog as skill_catalog
from atlas.store.db import connect
from atlas.tools import skill_retrieval
from atlas.voice.stt import OnChecked, OnPartial
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, task_note
from tests.fakes.fake_stt import ScriptedStream
from tests.left_out_pages import left_out, person

GMAIL = {
    "app": "Google Chrome",
    "title": "Re: Pricing for Q4 - priya@acme.com - Gmail",
    "url": "https://mail.google.com/mail/u/0/#inbox/FMfcgzQXJWhvbRCnzQ",
    "selection": "Could we move our call to Thursday?",
}
NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def _press(rpc: Rpc, instruction: str, screen: Json | None = None) -> tuple[Json, list[Json]]:
    accepted = rpc.call("compose.submit", {"instruction": instruction, "screen": screen or GMAIL})
    return accepted, rpc.events_until_complete()


def _model() -> LanguageModelConfig:
    return LanguageModelConfig(
        model="gpt-6-luna",
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="low",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=250_000,
    )


def _embedding_model() -> CloudEmbeddingModel:
    return CloudEmbeddingModel(
        id="openai:test-3d",
        name="Test 3D",
        provider=OPENAI_PROVIDER,
        model="test-3d",
        dimensions=3,
        floor=0.25,
    )


def test_compose_streams_message_deltas_with_kind_tags_stripped_across_chunks(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("[to ", "type]\n", "Thursday ", "works for me.")
    _, typed_events = _press(rpc, "reply saying Thursday works")

    typed_deltas = [
        event["payload"]["text"] for event in typed_events if event["type"] == "message.delta"
    ]
    assert typed_deltas == ["Thursday ", "works for me."]
    assert typed_events[-1]["payload"]["text"] == "Thursday works for me."
    assert typed_events[-1]["payload"]["to_type"] is True

    fake_openai.reply("[to ", "read]\n", "\n", "Total is ", "$4,200.")
    _, read_events = _press(rpc, "what is the total?")

    read_deltas = [
        event["payload"]["text"] for event in read_events if event["type"] == "message.delta"
    ]
    assert read_deltas == ["Total is ", "$4,200."]
    assert read_events[-1]["payload"]["text"] == "Total is $4,200."
    assert read_events[-1]["payload"]["to_type"] is False

    fake_openai.reply("  [TO TYPE]  \r", "\n", "    ", "indented line")
    _, indented_events = _press(rpc, "indent the reply")

    indented_deltas = [
        event["payload"]["text"] for event in indented_events if event["type"] == "message.delta"
    ]
    assert "".join(indented_deltas) == "    indented line"
    assert indented_events[-1]["payload"]["text"] == "    indented line"
    assert indented_events[-1]["payload"]["to_type"] is True

    fake_openai.reply("[to type]")
    _, empty_events = _press(rpc, "say nothing")

    assert [event for event in empty_events if event["type"] == "message.delta"] == []
    assert empty_events[-1]["payload"]["text"] == ""

    hold = Hold()
    fake_openai.reply("[to type]\nFirst ", hold, "second.")
    accepted = rpc.call("compose.submit", {"instruction": "reply yes", "screen": GMAIL})
    hold.wait_reached()
    resumed = rpc.call("session.resume", {"session_id": accepted["session_id"]})
    hold.release()
    held_events = rpc.events_until_complete()

    assert resumed["inflight"] is not None
    assert resumed["inflight"]["text"] == "First "
    assert held_events[-1]["payload"]["text"] == "First second."


def test_compose_retracts_streamed_preamble_when_tool_call_starts(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        "[to ",
        "read]\nChecking ",
        "now.",
        ToolCall("SearchPastChats", {"query": "Acme"}, call_id="c1"),
    )
    fake_openai.reply("[to read]\nAcme ", "renews in March.")

    _, events = _press(rpc, "when does Acme renew?")

    assert [(event["type"], event["payload"].get("text")) for event in events] == [
        ("message.delta", "Checking "),
        ("message.delta", "now."),
        ("message.retract", "Checking now."),
        ("status_line.set", "is thinking back"),
        ("message.delta", "Acme "),
        ("message.delta", "renews in March."),
        ("status_line.cleared", None),
        ("message.complete", "Acme renews in March."),
    ]
    assert events[-1]["payload"]["to_type"] is False


def test_compose_streams_without_left_out_and_holds_back_when_left_out_exists(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("[to type]\nThursday ", "works.")
    _, open_events = _press(rpc, "reply saying Thursday works")
    assert [
        event["payload"]["text"] for event in open_events if event["type"] == "message.delta"
    ] == ["Thursday ", "works."]

    person("Dan Ortiz", "dan@acme.com")
    left_out("dan@acme.com", by="user")

    fake_openai.reply("[to type]\nHi Dan, ", "Thursday works.")
    _, refused_events = _press(rpc, "reply to Dan Ortiz saying Thursday works")
    assert [event for event in refused_events if event["type"] == "message.delta"] == []
    assert all("Thursday works" not in str(event) for event in refused_events)
    assert "left out" in refused_events[-1]["payload"]["text"]
    assert refused_events[-1]["payload"]["to_type"] is False

    fake_openai.reply("[to type]\nFriday ", "works.")
    _, guarded_events = _press(rpc, "reply to Priya saying Friday works")
    assert [event for event in guarded_events if event["type"] == "message.delta"] == []
    assert guarded_events[-1]["payload"]["text"] == "Friday works."
    assert guarded_events[-1]["payload"]["to_type"] is True


class _SlowOpenSpeechToText:
    def __init__(self, *, release_after_s: float = 0.5) -> None:
        self.started = threading.Event()
        self.cancelled = threading.Event()
        self.release_after_s = release_after_s
        self.streams: list[ScriptedStream] = []

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> ScriptedStream:
        self.started.set()
        try:
            await asyncio.wait_for(asyncio.Event().wait(), timeout=self.release_after_s)
        except TimeoutError:
            stream = ScriptedStream("late", [], on_partial)
            self.streams.append(stream)
            return stream
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        raise AssertionError


class _GatedOpenSpeechToText:
    def __init__(self, text: str) -> None:
        self.text = text
        self.started = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._gate: asyncio.Event | None = None
        self.streams: list[ScriptedStream] = []

    def release(self) -> None:
        assert self._loop is not None and self._gate is not None
        self._loop.call_soon_threadsafe(self._gate.set)

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> ScriptedStream:
        self._loop = asyncio.get_running_loop()
        self._gate = asyncio.Event()
        self.started.set()
        await self._gate.wait()
        stream = ScriptedStream(self.text, [], on_partial)
        self.streams.append(stream)
        return stream


def test_dictate_cancel_and_disconnect_cancel_in_flight_speech_to_text_open() -> None:
    slow = _SlowOpenSpeechToText(release_after_s=0.5)
    client = rep_client(create_app(speech_to_text=slow))

    with client.websocket_connect("/voice/compose") as socket:
        socket.send_json({"type": "start", "take_id": "press-cancel"})
        assert slow.started.wait(timeout=2.0)
        socket.send_bytes(b"\x01\x00")
        socket.send_json({"type": "cancel"})
        reply = socket.receive()

    assert reply["type"] == "websocket.close"
    assert slow.cancelled.wait(timeout=1.0)
    assert slow.streams == []

    slow_disconnect = _SlowOpenSpeechToText(release_after_s=0.5)
    disconnect_client = rep_client(create_app(speech_to_text=slow_disconnect))

    with disconnect_client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-disconnect"})
        assert slow_disconnect.started.wait(timeout=2.0)
        socket.send_bytes(b"\x01\x00")
        socket.close()

    disconnect_client.close()
    assert slow_disconnect.cancelled.wait(timeout=1.0)
    assert slow_disconnect.streams == []

    gated = _GatedOpenSpeechToText("hello world")
    gated_client = rep_client(create_app(speech_to_text=gated))

    with gated_client.websocket_connect("/voice/compose") as socket:
        socket.send_json({"type": "start", "take_id": "press-buffered"})
        assert gated.started.wait(timeout=2.0)
        socket.send_bytes(b"\x01\x00")
        socket.send_bytes(b"\x02\x00")
        socket.send_json({"type": "stop"})
        gated.release()
        final = socket.receive_json()

    assert final == {
        "type": "transcript.final",
        "take_id": "press-buffered",
        "text": "hello world",
    }
    assert gated.streams[0].audio == [b"\x01\x00", b"\x02\x00"]
    assert gated.streams[0].finished is True


@pytest.mark.anyio
async def test_opening_step_builds_skill_catalog_once_for_context_and_retrieval(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_embeddings, "active_embedding_model", _embedding_model)

    async def fake_embed(
        model: Any, texts: list[str], *, is_query: bool = False
    ) -> np.ndarray[Any, Any]:
        rows = [
            [1.0, 0.0, 0.0]
            if "stakeholder" in text.lower() or "decision" in text.lower()
            else [0.0, 1.0, 0.0]
            for text in texts
        ]
        return np.asarray(rows, dtype=np.float32)

    monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here is the map.", "end_turn": True}, call_id="send-1")
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "skill-catalog-once",
            "Map the key decision makers at Acme",
            trigger="chat",
            toolset="chat",
        )

        catalog_calls = 0
        metadata_calls = 0
        real_catalog = skill_catalog.catalog
        real_metadata = skill_catalog.metadata

        def counting_catalog(*args: Any, **kwargs: Any) -> Any:
            nonlocal catalog_calls
            catalog_calls += 1
            return real_catalog(*args, **kwargs)

        def counting_metadata(*args: Any, **kwargs: Any) -> str:
            nonlocal metadata_calls
            metadata_calls += 1
            return real_metadata(*args, **kwargs)

        monkeypatch.setattr(skill_catalog, "catalog", counting_catalog)
        monkeypatch.setattr(skill_catalog, "metadata", counting_metadata)
        monkeypatch.setattr(skill_retrieval, "catalog", counting_catalog, raising=False)
        monkeypatch.setattr(skill_retrieval, "metadata", counting_metadata, raising=False)

        _ = [event async for event in run.events]
        await agent.aclose()

    note = task_note(fake_openai.requests[0])
    assert "<relevant_skills>" in note
    assert catalog_calls == 1, f"expected 1 catalog build on opening step, got {catalog_calls}"
    assert metadata_calls == 1, f"expected 1 metadata build on opening step, got {metadata_calls}"
