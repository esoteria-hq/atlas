"""Stage 2 tests: live voice call WebSocket (`WS /voice/call`), Teammate & Normal Chat identity,
streaming PCM replies, barge-in truncation, mute-to-commit, `send_task` <-> `SendToUser(channel=
'voice:<call>')` <-> `work_landed` bridge, transcript persistence, and search/recall tools."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.api.app import create_app
from atlas.harness.openai_stream_events import ModelReply, StreamPart, TextDelta, ToolCallDone
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.send_stream import SendStreamParser
from atlas.memory.store import MemoryStore
from atlas.store import db, sessions, teammates
from atlas.store.sessions import ToolCall
from atlas.tools.send_to_user import send_to_user
from atlas.tools.sent_message import VOICE_CHANNEL_IS_PLAIN_TEXT, read_sent
from atlas.tools.tool_context import ServiceContext, ToolContext
from atlas.voice.call_bridge import (
    VoiceCallRegistry,
    list_call_records,
    load_call_record,
    validate_send_task,
)
from atlas.voice.call_prompt import (
    MAX_SEND_TASK_CHARS,
    VOICE_TASK_TOO_LONG,
    format_relay_wake,
    voice_call_tools,
)
from atlas.voice.call_tts import CallTtsConfig
from atlas.voice.stt import OnChecked, OnPartial
from tests.api.rep_client import rep_client

_NOW = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)


class FakeCallSttStream:
    """In-memory STT stream returning queued transcripts on partial/finish."""

    def __init__(self, transcript: str, on_partial: OnPartial | None) -> None:
        self._transcript = transcript
        self._on_partial = on_partial
        self.received_bytes = 0

    async def send(self, audio: bytes) -> None:
        self.received_bytes += len(audio)
        if self._on_partial is not None and self.received_bytes > 0:
            await self._on_partial(self._transcript)

    async def finish(self) -> str:
        return self._transcript

    async def close(self) -> None:
        return None


class FakeCallStt:
    def __init__(self, transcripts: list[str]) -> None:
        self._transcripts = list(transcripts)

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: str = "dictation",
        take_id: str | None = None,
    ) -> FakeCallSttStream:
        _ = (on_checked, kind, take_id)
        text = self._transcripts.pop(0) if self._transcripts else ""
        return FakeCallSttStream(text, on_partial)


class ScriptedVoiceModel:
    """Feeds scripted `StreamPart` sequences to `VoiceCallSession` and records requests."""

    def __init__(self, handler: Callable[[ModelRequest, int], AsyncIterator[StreamPart]]) -> None:
        self._handler = handler
        self.requests: list[ModelRequest] = []

    def stream(self, request: ModelRequest) -> AsyncIterator[StreamPart]:
        idx = len(self.requests)
        self.requests.append(request)
        return self._handler(request, idx)


async def _fake_tts(deltas: AsyncIterator[str], _config: CallTtsConfig) -> AsyncIterator[bytes]:
    async for delta in deltas:
        if delta.strip():
            # 4800 bytes = 100 ms of 24 kHz mono Int16 PCM per streamed delta
            yield b"\x01\x00" * 2400


def _reply(text: str, tool_calls: list[ToolCall] | None = None) -> ModelReply:
    return ModelReply(model="gpt-5.4", text=text, tool_calls=tool_calls or [])


def _seed_sessions(atlas_home: Path) -> tuple[str, str, str]:
    _ = atlas_home
    conn = db.connect()
    try:
        member = teammates.create_teammate(
            conn,
            teammates.TeammateCreateOptions(
                name="Priya Ops",
                description="Speak in crisp executive bullets turned into short spoken sentences.",
            ),
            now=_NOW.timestamp(),
        )
        normal_id = "chat-normal-1"
        sessions.create_session(
            conn,
            normal_id,
            source="chat",
            model="gpt-5.4",
            now=_NOW.timestamp(),
        )
        sessions.add_message(
            conn,
            normal_id,
            sessions.Message(
                role="user",
                content="Remember the Acme renewal date is November 30.",
            ),
            now=_NOW.timestamp(),
        )
        return member.session_id, member.id, normal_id
    finally:
        conn.close()


def test_send_to_user_voice_channel_validation_and_stream_suppression(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_DEV_TOKEN", "dev")

    # Plain text on voice:<call> parses cleanly; images/cards/widgets/voice_memo are refused.
    parsed = read_sent({"type": "text", "content": "Acme renews Nov 30.", "channel": "voice:c1"})
    assert not isinstance(parsed, str)
    assert getattr(parsed, "channel", None) == "voice:c1"

    assert (
        read_sent(
            {
                "type": "text",
                "content": "Here is a photo.",
                "images": [{"url": "file:///data/home/a.png"}],
                "channel": "voice:c1",
            }
        )
        == VOICE_CHANNEL_IS_PLAIN_TEXT
    )
    assert (
        read_sent(
            {
                "type": "text",
                "content": "Memo.",
                "voice_memo": True,
                "channel": "voice:c1",
            }
        )
        == VOICE_CHANNEL_IS_PLAIN_TEXT
    )

    # SendStreamParser suppresses streaming into text chat when channel is voice:<call>.
    parser = SendStreamParser()
    u1 = parser.feed('{"content": "Spoken only", ')
    assert u1.delta == "Spoken only"
    u2 = parser.feed('"channel": "voice:call-1"}')
    assert u2.retract is True
    assert parser.emitted is False


def test_send_to_user_delivers_to_active_call_and_refuses_closed_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    conn = db.connect()
    try:
        registry = VoiceCallRegistry()
        landed: list[str] = []
        registry.register("call-42", "sess-1", landed.append)
        ctx = ToolContext(
            session_id="sess-1",
            memory=MemoryStore(),
            database=conn,
            services=ServiceContext(deliver_voice_channel=registry.deliver),
        )

        async def _run() -> None:
            ok_raw = await send_to_user(
                {
                    "type": "text",
                    "content": "Your flight leaves at 3 PM.",
                    "channel": "voice:call-42",
                },
                ctx,
            )
            assert json.loads(ok_raw) == {"sent": True, "channel": "voice:call-42"}
            assert landed == ["Your flight leaves at 3 PM."]

            registry.unregister("call-42")
            closed_raw = await send_to_user(
                {"type": "text", "content": "Late update.", "channel": "voice:call-42"},
                ctx,
            )
            closed = json.loads(closed_raw)
            assert "is closed" in closed["error"]

        asyncio.run(_run())
    finally:
        conn.close()


def _receive_until_assistant_final(ws: Any) -> tuple[str, bytearray]:
    audio = bytearray()
    while True:
        msg = ws.receive()
        if msg.get("bytes"):
            audio.extend(msg["bytes"])
        elif msg.get("text"):
            ev = json.loads(msg["text"])
            if ev["type"] == "transcript" and ev["role"] == "assistant" and ev["final"] is True:
                return str(ev["text"]), audio


def _hang_up_and_read_ended(ws: Any) -> dict[str, Any]:
    ws.send_json({"type": "end"})
    while True:
        msg = ws.receive()
        if msg.get("text"):
            ev = json.loads(msg["text"])
            if ev["type"] == "ended":
                return ev


def test_voice_call_ws_teammate_and_normal_chat_flow_and_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_DEV_TOKEN", "dev")

    async def model_script(request: ModelRequest, turn: int) -> AsyncIterator[StreamPart]:
        _ = request
        if turn == 0:
            yield TextDelta("Good morning, ready when you are.")
            yield _reply("Good morning, ready when you are.")
            return
        if turn == 1:
            yield ToolCallDone(
                call=ToolCall(
                    call_id="tc_recall",
                    name="recall_text_messages",
                    arguments=json.dumps({"limit": 8}),
                )
            )
            yield _reply("")
            return
        yield TextDelta("Acme renews on November 30.")
        yield _reply("Acme renews on November 30.")

    model = ScriptedVoiceModel(model_script)
    app = create_app(
        speech_to_text=FakeCallStt(["When does Acme renew?"]),
        clock=lambda: _NOW,
        voice_call=(model, _fake_tts),
    )
    teammate_sid, teammate_id, normal_sid = _seed_sessions(tmp_path)

    with rep_client(app) as client:
        with client.websocket_connect("/voice/call") as ws:
            ws.send_json(
                {
                    "type": "start",
                    "call_id": "call-teammate-1",
                    "session_id": teammate_sid,
                    "speed": 1.25,
                    "greet": True,
                }
            )
            ready = ws.receive_json()
            assert (ready["type"], ready["agent_name"], ready["teammate_id"], ready["speed"]) == (
                "ready",
                "Priya Ops",
                teammate_id,
                1.25,
            )
            greeting, got_audio = _receive_until_assistant_final(ws)
            assert "Good morning" in greeting
            assert len(got_audio) > 0
            assert "Priya Ops" in model.requests[0].instructions
            assert "crisp executive bullets" in model.requests[0].instructions
            ended = _hang_up_and_read_ended(ws)
            assert ended["call_id"] == "call-teammate-1"
            assert ended["turns_count"] >= 1

        saved = load_call_record("call-teammate-1")
        assert saved is not None
        assert saved.teammate_id == teammate_id
        assert saved.agent_name == "Priya Ops"

        with client.websocket_connect("/voice/call") as ws:
            ws.send_json(
                {
                    "type": "start",
                    "call_id": "call-normal-1",
                    "session_id": normal_sid,
                    "greet": False,
                }
            )
            ready = ws.receive_json()
            assert (ready["type"], ready["agent_name"], ready["teammate_id"]) == (
                "ready",
                "Atlas",
                None,
            )
            ws.send_bytes(b"\x02\x00" * 1600)
            ws.send_json({"type": "mute", "muted": True})
            answer, pcm = _receive_until_assistant_final(ws)
            assert "November 30" in answer
            assert len(pcm) > 0
            _hang_up_and_read_ended(ws)

    assert {r.call_id for r in list_call_records()} >= {"call-teammate-1", "call-normal-1"}


def test_voice_call_barge_in_truncates_and_records_heard_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_DEV_TOKEN", "dev")
    gate = asyncio.Event()

    async def slow_model(_request: ModelRequest, turn: int) -> AsyncIterator[StreamPart]:
        if turn == 0:
            yield TextDelta("First sentence spoken aloud. ")
            await gate.wait()
            yield TextDelta("Second sentence never heard.")
            yield _reply("First sentence spoken aloud. Second sentence never heard.")
            return
        yield TextDelta("Got it, switching topics.")
        yield _reply("Got it, switching topics.")

    model = ScriptedVoiceModel(slow_model)
    app = create_app(
        speech_to_text=FakeCallStt([]),
        clock=lambda: _NOW,
        voice_call=(model, _fake_tts),
    )
    _, _, normal_sid = _seed_sessions(tmp_path)

    with rep_client(app) as client, client.websocket_connect("/voice/call") as ws:
        ws.send_json(
            {
                "type": "start",
                "call_id": "call-barge-1",
                "session_id": normal_sid,
                "greet": True,
            }
        )
        while not ws.receive().get("bytes"):
            pass
        ws.send_json({"type": "barge_in", "heard_ms": 50})
        interrupted: dict[str, Any] | None = None
        while interrupted is None:
            msg = ws.receive()
            if msg.get("text") and (ev := json.loads(msg["text"]))["type"] == "interrupted":
                interrupted = ev
        assert interrupted["heard_ms"] == 50

        ws.send_json({"type": "text", "text": "Switch to budget instead."})
        reply_text, _ = _receive_until_assistant_final(ws)
        assert "switching topics" in reply_text
        _hang_up_and_read_ended(ws)

    assert len(model.requests) >= 2
    assert any(
        "[Interrupted mid-reply after:" in (m.content or "") for m in model.requests[1].history
    )


def test_voice_call_send_task_and_work_landed_bridge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_DEV_TOKEN", "dev")
    woken: list[tuple[str, str]] = []

    async def model_script(request: ModelRequest, turn: int) -> AsyncIterator[StreamPart]:
        if turn == 0:
            yield ToolCallDone(
                call=ToolCall(
                    call_id="tc_task",
                    name="send_task",
                    arguments=json.dumps({"request": "Check whether the Q4 deck is ready."}),
                )
            )
            yield _reply("")
            return
        if turn == 1:
            yield TextDelta("On it, anything else while I check?")
            yield _reply("On it, anything else while I check?")
            return
        assert any("[work_landed]" in (m.content or "") for m in request.history)
        yield TextDelta("The Q4 deck is ready and finalized.")
        yield _reply("The Q4 deck is ready and finalized.")

    from atlas.local_tts import LocalTtsDownloads
    from atlas.voice.call_session import VoiceCallDeps, VoiceCallOptions, VoiceCallSession

    conn = db.connect()
    try:
        _, _, normal_sid = _seed_sessions(tmp_path)
        registry = VoiceCallRegistry()
        events: list[dict[str, Any]] = []
        audio: list[bytes] = []

        async def emit_event(ev: dict[str, Any]) -> None:
            events.append(ev)

        async def emit_audio(pcm: bytes) -> None:
            audio.append(pcm)

        async def run_flow() -> None:
            session = VoiceCallSession(
                VoiceCallOptions(call_id="call-bridge-1", session_id=normal_sid, greet=False),
                VoiceCallDeps(
                    database=conn,
                    speech_to_text=FakeCallStt([]),
                    model=ScriptedVoiceModel(model_script),
                    registry=registry,
                    wake_main=lambda sid, text: woken.append((sid, text)),
                    tts_downloads=LocalTtsDownloads(),
                    clock=lambda: _NOW,
                    tts_stream=_fake_tts,
                ),
                emit_event=emit_event,
                emit_audio=emit_audio,
            )
            await session.start()
            await session.handle_user_text("Can you check if the Q4 deck is ready?")
            await session.wait_idle()
            assert len(woken) == 1
            assert "voice:call-bridge-1" in woken[0][1]

            assert (
                registry.deliver(normal_sid, "voice:call-bridge-1", "Q4 deck is finalized.") is None
            )
            await session.wait_idle()
            assert any(
                ev.get("type") == "transcript"
                and ev.get("role") == "assistant"
                and ev.get("final")
                and "finalized" in ev.get("text", "")
                for ev in events
            )
            assert len(audio) > 0

            record = await session.close()
            assert len(record.nudges) == 1
            assert record.nudges[0].reply == "Q4 deck is finalized."
            assert len(woken) == 2
            assert "Voice call voice:call-bridge-1 ended." in woken[1][1]

        asyncio.run(run_flow())
    finally:
        conn.close()


def test_voice_call_unknown_session_returns_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_DEV_TOKEN", "dev")

    async def empty_model(_request: ModelRequest, _turn: int) -> AsyncIterator[StreamPart]:
        yield _reply("")

    app = create_app(
        speech_to_text=FakeCallStt([]),
        clock=lambda: _NOW,
        voice_call=(ScriptedVoiceModel(empty_model), _fake_tts),
    )
    with rep_client(app) as client, client.websocket_connect("/voice/call") as ws:
        ws.send_json(
            {
                "type": "start",
                "call_id": "call-missing",
                "session_id": "does-not-exist",
                "greet": False,
            }
        )
        err = ws.receive_json()
        assert err["type"] == "error"
        assert err["code"] == "session_not_found"


def test_voice_call_send_task_limit_is_8000_chars() -> None:
    assert MAX_SEND_TASK_CHARS == 8_000
    assert "8000" in VOICE_TASK_TOO_LONG
    send_task_tool = next(tool for tool in voice_call_tools() if tool["name"] == "send_task")
    assert "8000" in send_task_tool["description"]

    ok_5000, err_5000 = validate_send_task("x" * 5_000)
    assert ok_5000 == "x" * 5_000 and err_5000 is None

    ok_8000, err_8000 = validate_send_task("y" * 8_000)
    assert ok_8000 == "y" * 8_000 and err_8000 is None

    too_long, err_8001 = validate_send_task("z" * 8_001)
    assert too_long is None
    assert err_8001 == VOICE_TASK_TOO_LONG


def test_format_relay_wake_instructs_rich_chat_content_and_honest_confirmations() -> None:
    wake = format_relay_wake("call-rich-1", "Give me a quick spoken answer about Tokyo hotels.")

    assert 'SendToUser with channel set to "voice:call-rich-1"' in wake
    assert "post, write, or leave text, code" in wake
    assert "cards, links, images, tables, maps, or structured details" in wake
    assert "even if the caller only asked for a brief spoken answer" in wake
    assert "SendToUser with no channel" in wake
    assert "unless the caller says not to post in chat" in wake
    assert "Never say something is in the chat unless you posted it there." in wake
