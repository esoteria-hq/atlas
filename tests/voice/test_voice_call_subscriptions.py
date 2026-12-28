"""Live voice call tests for ChatGPT/Claude subscriptions, continuous STT gating, and backoff."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.api.app import create_app
from atlas.harness import claude_subscription, claude_turns, codex_app_server, codex_subscription
from atlas.local_tts import LocalTtsDownloads
from atlas.store import db, model_keys, sessions
from atlas.tts_models import KOKORO_82M, LocalTtsModel
from atlas.voice.call_bridge import VoiceCallRegistry, load_call_record
from atlas.voice.call_session import VoiceCallDeps, VoiceCallOptions, VoiceCallSession
from atlas.voice.call_tts import CallTtsConfig
from atlas.voice.stt import OnChecked, OnPartial, SpeechToTextUnavailable
from tests.api.rep_client import rep_client
from tests.fakes import fake_claude, fake_codex

_NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)


async def _fake_tts(deltas: AsyncIterator[str], _config: CallTtsConfig) -> AsyncIterator[bytes]:
    async for delta in deltas:
        if delta.strip():
            yield b"\x01\x00" * 2400


class _StaticSttStream:
    def __init__(self, transcript: str, on_partial: OnPartial | None) -> None:
        self._transcript = transcript
        self._on_partial = on_partial
        self.received_bytes = 0
        self.closed = False

    @property
    def is_closed(self) -> bool:
        return self.closed

    async def send(self, audio: bytes) -> None:
        self.received_bytes += len(audio)
        if self._on_partial is not None and self.received_bytes > 0 and self._transcript:
            await self._on_partial(self._transcript)

    async def finish(self) -> str:
        self.closed = True
        return self._transcript

    async def close(self) -> None:
        self.closed = True


class _ScriptedStt:
    def __init__(self, transcripts: list[str]) -> None:
        self._transcripts = list(transcripts)
        self.opened: list[_StaticSttStream] = []

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: str = "dictation",
        take_id: str | None = None,
    ) -> _StaticSttStream:
        _ = (on_checked, kind, take_id)
        text = self._transcripts.pop(0) if self._transcripts else ""
        stream = _StaticSttStream(text, on_partial)
        self.opened.append(stream)
        return stream


class _FailingStt:
    def __init__(self, message: str = "stt offline") -> None:
        self._message = message
        self.open_calls = 0

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: str = "dictation",
        take_id: str | None = None,
    ) -> _StaticSttStream:
        _ = (on_partial, on_checked, kind, take_id)
        self.open_calls += 1
        raise SpeechToTextUnavailable(self._message)


def _receive_until_assistant_final(ws: Any) -> tuple[str, bytes]:
    audio = bytearray()
    while True:
        msg = ws.receive()
        if msg.get("bytes"):
            audio.extend(msg["bytes"])
            continue
        if msg.get("text"):
            ev = json.loads(msg["text"])
            if ev["type"] == "error":
                raise AssertionError(f"Unexpected voice call error: {ev}")
            if ev["type"] == "transcript" and ev["role"] == "assistant" and ev["final"]:
                return str(ev["text"]), bytes(audio)


def _hang_up(ws: Any) -> dict[str, Any]:
    ws.send_json({"type": "end"})
    while True:
        msg = ws.receive()
        if msg.get("text"):
            ev = json.loads(msg["text"])
            if ev["type"] == "ended":
                return ev


def _seed_session_with_subscription(
    sub_name: str,
    *,
    model: str | None = None,
) -> str:
    conn = db.connect()
    try:
        model_keys.choose_subscription(
            conn,
            "chatgpt" if sub_name == "chatgpt" else "claude",
            now=_NOW.timestamp(),
            model=model,
        )
        sid = "chat-sub-voice-1"
        sessions.create_session(
            conn, sid, source="chat", model=model or "gpt-6.2-sol", now=_NOW.timestamp()
        )
        sessions.add_message(
            conn,
            sid,
            sessions.Message(role="user", content="Acme renews on December 15."),
            now=_NOW.timestamp(),
        )
        return sid
    finally:
        conn.close()


def test_voice_call_works_on_chatgpt_subscription_without_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_DEV_TOKEN", "dev")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    fake = fake_codex.FakeCodex()
    fake.turn(fake_codex.Step("Hey, I'm here. What's up?"))
    fake.turn(
        fake_codex.Step(
            fake_codex.Call("recall_text_messages", {"limit": 8}),
        ),
        fake_codex.Step("Acme renews on December 15."),
    )
    codex_app_server.use_server(fake.start)
    monkeypatch.setattr(codex_subscription, "users_codex", lambda: tmp_path / "codex")
    try:
        sid = _seed_session_with_subscription("chatgpt", model="gpt-6.2-sol")
        app = create_app(
            speech_to_text=_ScriptedStt([]),
            clock=lambda: _NOW,
            voice_call=(None, _fake_tts),
        )
        with rep_client(app) as client, client.websocket_connect("/voice/call") as ws:
            ws.send_json(
                {
                    "type": "start",
                    "call_id": "call-codex-1",
                    "session_id": sid,
                    "greet": True,
                }
            )
            ready = ws.receive_json()
            assert ready["type"] == "ready"
            greeting, greeting_audio = _receive_until_assistant_final(ws)
            assert "What's up" in greeting
            assert len(greeting_audio) > 0

            ws.send_json({"type": "text", "text": "When does Acme renew?"})
            answer, answer_audio = _receive_until_assistant_final(ws)
            assert "December 15" in answer
            assert len(answer_audio) > 0

            ended = _hang_up(ws)
            assert ended["call_id"] == "call-codex-1"

        assert len(fake.runs) == 1
        assert len(fake.runs[0].prompts) == 2
        assert len(fake.runs[0].answers) == 1
        assert fake.runs[0].closed is True
        saved = load_call_record("call-codex-1")
        assert saved is not None
        assert len(saved.turns) >= 2
    finally:
        codex_app_server.use_server(None)


def test_voice_call_works_on_claude_subscription_without_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_DEV_TOKEN", "dev")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    fake = fake_claude.FakeClaude()
    fake.turn(fake_claude.Step("Hey, ready when you are."))
    fake.turn(
        fake_claude.Step(
            fake_claude.Use("mcp__atlas__recall_text_messages", {"limit": 8}),
        ),
        fake_claude.Step("Looks like Acme renews on December 15."),
    )
    claude_turns.use_client(fake.connect)
    monkeypatch.setattr(claude_subscription, "users_claude", lambda: tmp_path / "claude")
    try:
        sid = _seed_session_with_subscription("claude")
        app = create_app(
            speech_to_text=_ScriptedStt([]),
            clock=lambda: _NOW,
            voice_call=(None, _fake_tts),
        )
        with rep_client(app) as client, client.websocket_connect("/voice/call") as ws:
            ws.send_json(
                {
                    "type": "start",
                    "call_id": "call-claude-1",
                    "session_id": sid,
                    "greet": True,
                }
            )
            ready = ws.receive_json()
            assert ready["type"] == "ready"
            greeting, greeting_audio = _receive_until_assistant_final(ws)
            assert "ready when you are" in greeting
            assert len(greeting_audio) > 0

            ws.send_json({"type": "text", "text": "When does Acme renew?"})
            answer, answer_audio = _receive_until_assistant_final(ws)
            assert "December 15" in answer
            assert len(answer_audio) > 0

            ended = _hang_up(ws)
            assert ended["call_id"] == "call-claude-1"

        assert len(fake.sessions) == 1
        assert len(fake.sessions[0].answers) == 1
    finally:
        claude_turns.use_client(None)


def test_voice_call_fails_over_from_limited_chatgpt_to_backup_claude(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_DEV_TOKEN", "dev")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    codex_fake = fake_codex.FakeCodex()
    codex_fake.at_its_limit(_NOW.timestamp() + 3600)
    claude_fake = fake_claude.FakeClaude()
    claude_fake.turn(fake_claude.Step("Backup Claude picking up the call."))

    codex_app_server.use_server(codex_fake.start)
    claude_turns.use_client(claude_fake.connect)
    monkeypatch.setattr(codex_subscription, "users_codex", lambda: tmp_path / "codex")
    monkeypatch.setattr(claude_subscription, "users_claude", lambda: tmp_path / "claude")
    try:
        from atlas.store import subscription_waterfall as waterfall_store

        conn = db.connect()
        try:
            model_keys.choose_subscription(
                conn, "chatgpt", now=_NOW.timestamp(), model="gpt-6.2-sol"
            )
            waterfall_store.save_backup(
                conn, waterfall_store.SubscriptionSpec("claude"), now=_NOW.timestamp()
            )
            sid = "chat-sub-failover-1"
            sessions.create_session(
                conn, sid, source="chat", model="gpt-6.2-sol", now=_NOW.timestamp()
            )
        finally:
            conn.close()

        app = create_app(
            speech_to_text=_ScriptedStt([]),
            clock=lambda: _NOW,
            voice_call=(None, _fake_tts),
        )
        with rep_client(app) as client, client.websocket_connect("/voice/call") as ws:
            ws.send_json(
                {
                    "type": "start",
                    "call_id": "call-failover-1",
                    "session_id": sid,
                    "greet": True,
                }
            )
            ready = ws.receive_json()
            assert ready["type"] == "ready"
            greeting, audio = _receive_until_assistant_final(ws)
            assert "Backup Claude" in greeting
            assert len(audio) > 0
            _hang_up(ws)
        assert len(claude_fake.sessions) == 1
    finally:
        codex_app_server.use_server(None)
        claude_turns.use_client(None)


def test_voice_call_vad_gates_silence_and_flushes_preroll_on_speech(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))

    class _FakeDetector:
        def __init__(self, probs: list[list[float]]) -> None:
            self._probs = list(probs)

        def hear(self, _pcm: bytes) -> list[float]:
            return self._probs.pop(0) if self._probs else [0.0]

    async def _run() -> None:
        from atlas.voice import local_stt

        detector = _FakeDetector([[0.05, 0.05], [0.85, 0.90]])
        monkeypatch.setattr(local_stt, "installed_voice_detector", lambda: detector)
        conn = db.connect()
        try:
            sid = "chat-vad-1"
            sessions.create_session(
                conn, sid, source="chat", model="gpt-6.2-sol", now=_NOW.timestamp()
            )
            stt = _ScriptedStt(["hello"])
            events: list[dict[str, Any]] = []

            class _IdleModel:
                def stream(self, request: Any) -> AsyncIterator[Any]:
                    _ = request

                    async def _empty() -> AsyncIterator[Any]:
                        if False:
                            yield None

                    return _empty()

            session = VoiceCallSession(
                VoiceCallOptions(call_id="call-vad-1", session_id=sid, greet=False),
                VoiceCallDeps(
                    database=conn,
                    speech_to_text=stt,
                    model=_IdleModel(),
                    registry=VoiceCallRegistry(),
                    wake_main=lambda _s, _t: None,
                    tts_downloads=LocalTtsDownloads(),
                    clock=lambda: _NOW,
                    tts_stream=_fake_tts,
                ),
                emit_event=lambda payload: _append_async(events, payload),
                emit_audio=lambda _pcm: _noop_async(),
            )
            await session.start()
            # Silent chunk buffered in pre-roll; STT does not open yet.
            await session.feed_audio(b"\x01\x00" * 800)
            assert len(stt.opened) == 0
            # Speech chunk triggers VAD, opens STT, and flushes both pre-roll and speech chunk.
            await session.feed_audio(b"\x20\x00" * 800)
            assert len(stt.opened) == 1
            assert stt.opened[0].received_bytes == 3200
            await session.close()
        finally:
            conn.close()

    asyncio.run(_run())


class _IdleModel:
    def stream(self, request: Any) -> AsyncIterator[Any]:
        _ = request

        async def _empty() -> AsyncIterator[Any]:
            if False:
                yield None

        return _empty()


def _make_guard_session(
    conn: Any,
    sid: str,
    call_id: str,
    stt: Any,
    downloads: LocalTtsDownloads,
    events: list[dict[str, Any]],
) -> VoiceCallSession:
    return VoiceCallSession(
        VoiceCallOptions(call_id=call_id, session_id=sid, greet=False),
        VoiceCallDeps(
            database=conn,
            speech_to_text=stt,
            model=_IdleModel(),
            registry=VoiceCallRegistry(),
            wake_main=lambda _s, _t: None,
            tts_downloads=downloads,
            clock=lambda: _NOW,
            tts_stream=_fake_tts,
        ),
        emit_event=lambda payload: _append_async(events, payload),
        emit_audio=lambda _pcm: _noop_async(),
    )


def test_voice_call_prefetches_local_tts_and_ignores_mic_while_speaking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))

    async def _run() -> None:
        conn = db.connect()
        try:
            sid = "chat-stt-guard-1"
            sessions.create_session(
                conn, sid, source="chat", model="gpt-6.2-sol", now=_NOW.timestamp()
            )
            events: list[dict[str, Any]] = []
            stt = _ScriptedStt(["echoed words"])
            downloads = LocalTtsDownloads()
            prefetched: list[str] = []

            def _record_prefetch(model: LocalTtsModel) -> None:
                prefetched.append(model.id)

            monkeypatch.setattr(downloads, "prefetch", _record_prefetch)
            session = _make_guard_session(conn, sid, "call-guard-1", stt, downloads, events)
            await session.start()
            assert KOKORO_82M.id in prefetched
            await session._set_state("speaking")  # pyright: ignore[reportPrivateUsage] - test simulates active playback phase
            await session.feed_audio(b"\x10\x00" * 800)
            assert len(stt.opened) == 0
            await session.close()
        finally:
            conn.close()

    asyncio.run(_run())


def test_voice_call_backs_off_stt_errors_and_recovers_closed_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))

    async def _run() -> None:
        conn = db.connect()
        try:
            sid = "chat-stt-guard-2"
            sessions.create_session(
                conn, sid, source="chat", model="gpt-6.2-sol", now=_NOW.timestamp()
            )
            downloads = LocalTtsDownloads()
            events: list[dict[str, Any]] = []

            failing = _FailingStt("stt offline")
            session_err = _make_guard_session(conn, sid, "call-guard-2", failing, downloads, events)
            await session_err.start()
            for _ in range(10):
                await session_err.feed_audio(b"\x10\x00" * 800)
            assert failing.open_calls == 1
            await session_err.close()

            stt_reopen = _ScriptedStt(["first", "second"])
            session_reopen = _make_guard_session(
                conn, sid, "call-guard-3", stt_reopen, downloads, events
            )
            await session_reopen.start()
            await session_reopen.feed_audio(b"\x10\x00" * 800)
            assert len(stt_reopen.opened) == 1
            stt_reopen.opened[0].closed = True
            await session_reopen.feed_audio(b"\x10\x00" * 800)
            assert len(stt_reopen.opened) == 2
            await session_reopen.close()
        finally:
            conn.close()

    asyncio.run(_run())


async def _append_async(target: list[dict[str, Any]], item: dict[str, Any]) -> None:
    target.append(item)


async def _noop_async() -> None:
    return None


def test_voice_call_accepts_live_unstored_session_from_session_create(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_DEV_TOKEN", "dev")
    app = create_app(
        speech_to_text=_ScriptedStt([]),
        clock=lambda: _NOW,
        voice_call=(_IdleModel(), _fake_tts),
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as rpc_ws:
        rpc_ws.send_json({"jsonrpc": "2.0", "id": 1, "method": "session.create", "params": {}})
        sid = rpc_ws.receive_json()["result"]["session_id"]
        with client.websocket_connect("/voice/call") as call_ws:
            call_ws.send_json(
                {"type": "start", "call_id": "call-live-new", "session_id": sid, "greet": False}
            )
            ready = call_ws.receive_json()
            assert ready["type"] == "ready"
            assert ready["session_id"] == sid
            ended = _hang_up(call_ws)
            assert ended["call_id"] == "call-live-new"
