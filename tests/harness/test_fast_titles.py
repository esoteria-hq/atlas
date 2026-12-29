"""Fast chat title & lightweight side-call routing, warm subscription workers, and token trims."""

from __future__ import annotations

import asyncio
import gzip
import json
import time
from collections.abc import AsyncIterator
from contextlib import closing
from pathlib import Path
from typing import Any, cast

import httpx2
import pytest
from claude_agent_sdk import (
    AssistantMessage,
    ResultMessage,
    SystemMessage,
    TextBlock,
)
from claude_agent_sdk import (
    Message as ClaudeMessage,
)
from pydantic import SecretStr

from atlas import config
from atlas.harness import claude_once, claude_turns, codex_app_server, codex_once, own_model
from atlas.harness.agent import Agent
from atlas.harness.fast_side_calls import CLAUDE_FAST_MODEL
from atlas.harness.messages_transport import messages_request
from atlas.harness.openai_transport import (
    REASONING_HEADROOM_TOKENS,
    ModelError,
    ModelRequest,
    OpenAITransport,
)
from atlas.harness.side_workers import SideCallPool
from atlas.harness.status_line_text import status_line_request
from atlas.harness.titles import TITLE_ANSWER_TOKENS, TITLE_PROMPT, title_request
from atlas.one_off_tasks import OneOffTasks
from atlas.store import model_keys, sessions
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.fakes.fake_claude import FakeClaude, claude_program
from tests.fakes.fake_codex import FakeCodex, codex_program
from tests.waits import HANG_GUARD


def _json_body(request: httpx2.Request) -> dict[str, Any]:
    raw = request.content
    if request.headers.get("content-encoding") == "gzip":
        raw = gzip.decompress(raw)
    return json.loads(raw)


def _anthropic_sse(model: str, title: str) -> str:
    msg_start = json.dumps(
        {
            "type": "message_start",
            "message": {
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "content": [],
                "model": model,
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 0},
            },
        }
    )
    block_start = json.dumps(
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}
    )
    block_delta = json.dumps(
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": json.dumps({"title": title})},
        }
    )
    block_stop = json.dumps({"type": "content_block_stop", "index": 0})
    msg_delta = json.dumps(
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn", "stop_sequence": None},
            "usage": {"output_tokens": 8},
        }
    )
    msg_stop = json.dumps({"type": "message_stop"})
    return (
        f"event: message_start\ndata: {msg_start}\n\n"
        f"event: content_block_start\ndata: {block_start}\n\n"
        f"event: content_block_delta\ndata: {block_delta}\n\n"
        f"event: content_block_stop\ndata: {block_stop}\n\n"
        f"event: message_delta\ndata: {msg_delta}\n\n"
        f"event: message_stop\ndata: {msg_stop}\n\n"
    )


def _body(request: ModelRequest) -> dict[str, Any]:
    transport = OpenAITransport(None, model=config.language_model().model, profile="dana")
    return transport.responses_body(request)


def test_title_request_uses_compact_token_budget_without_reasoning_headroom() -> None:
    assert TITLE_ANSWER_TOKENS == 96
    req = title_request("Check unread emails", "none")
    body = _body(req)
    assert body["max_output_tokens"] == 96

    high_req = ModelRequest(
        "Help.", [Message("user", "Hi")], "high", 100, cache_scope="chat", runs_own=True
    )
    assert _body(high_req)["max_output_tokens"] == 100 + REASONING_HEADROOM_TOKENS


def test_messages_request_omits_thinking_and_effort_when_effort_is_none() -> None:
    body = {
        "model": "claude-haiku-5-5",
        "max_output_tokens": 96,
        "instructions": TITLE_PROMPT,
        "input": [{"type": "message", "role": "user", "content": "Check unread emails"}],
    }
    sent = messages_request(body, effort="none", summaries=False)
    assert "thinking" not in sent
    assert "output_config" not in sent


class _SlowCloseClient:
    def __init__(
        self, idx: int, model: str | None, close_release: asyncio.Event, close_started: list[int]
    ) -> None:
        self.idx = idx
        self.model = model
        self._close_release = close_release
        self._close_started = close_started

    async def __aenter__(self) -> _SlowCloseClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        self._close_started.append(self.idx)
        await self._close_release.wait()

    async def query(self, prompt: str) -> None:
        del prompt

    async def interrupt(self) -> None:
        pass

    async def receive_response(self) -> AsyncIterator[ClaudeMessage]:
        yield SystemMessage("init", {"apiKeySource": "none", "model": self.model or "haiku"})
        usage = {"input_tokens": 20, "output_tokens": 8}
        yield AssistantMessage(
            [TextBlock('{"title": "Unread emails"}')],
            self.model or "haiku",
            usage=usage,
            message_id="m1",
        )
        yield ResultMessage(
            "success", 5, 5, False, 1, "call", usage=usage, result='{"title": "Unread emails"}'
        )


def test_claude_pool_uses_haiku_warm_slot_and_nonblocking_close(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    claude = claude_program(tmp_path)
    monkeypatch.setattr("atlas.harness.claude_subscription.users_claude", lambda: claude)

    async def scenario() -> None:
        close_release = asyncio.Event()
        opened_models: list[str | None] = []
        close_started: list[int] = []

        def open_fake(options: Any) -> Any:
            idx = len(opened_models)
            opened_models.append(options.model)
            return _SlowCloseClient(idx, options.model, close_release, close_started)

        monkeypatch.setattr(claude_turns, "open_session", open_fake)

        one_offs = OneOffTasks()
        pool = SideCallPool(one_offs=one_offs)
        with closing(connect()) as database:
            model_keys.choose_subscription(
                database, "claude", sign_in="program", model="claude-opus-5-5", now=time.time()
            )
            pool.warm_for(database)
            await asyncio.sleep(0.02)
            assert opened_models == [CLAUDE_FAST_MODEL]

            transport = OpenAITransport(
                None,
                model=config.language_model().model,
                profile="dana",
                database=database,
                side_pool=pool,
            )
            req = title_request("Check unread emails", "none")
            reply = await asyncio.wait_for(transport.reply(req), timeout=HANG_GUARD)
            assert reply.text == '{"title": "Unread emails"}'
            assert opened_models[0] == CLAUDE_FAST_MODEL

            close_release.set()
            await asyncio.sleep(0.02)
            assert 0 in close_started
            assert len(opened_models) == 2 and opened_models[1] == CLAUDE_FAST_MODEL

            review_req = ModelRequest(
                "Review action.",
                [Message("user", "Send")],
                "low",
                100,
                cache_scope="auto_review",
                runs_own=False,
            )
            await transport.reply(review_req)
            assert opened_models[-1] == "claude-opus-5-5"

        await pool.aclose()
        await one_offs.aclose()

    asyncio.run(scenario())


def test_claude_pool_does_not_replenish_on_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude = claude_program(tmp_path)
    monkeypatch.setattr("atlas.harness.claude_subscription.users_claude", lambda: claude)
    fake = FakeClaude()
    fake.answer(None)
    claude_turns.use_client(fake.connect)
    try:

        async def scenario() -> None:
            one_offs = OneOffTasks()
            pool = SideCallPool(one_offs=one_offs)
            req = title_request("Check unread emails", "none")
            with pytest.raises(ModelError):
                await claude_once.reply_to(
                    req,
                    _body(req),
                    claude_once.ClaudeTarget(
                        claude, "program", chosen_model=CLAUDE_FAST_MODEL, side_pool=pool
                    ),
                )
            await asyncio.sleep(0.02)
            assert len(fake.opened_calls) == 1
            await pool.aclose()
            await one_offs.aclose()

        asyncio.run(scenario())
    finally:
        claude_turns.use_client(None)


def test_codex_pool_reuses_warm_server_and_recovers_after_disconnect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex = codex_program(tmp_path)
    monkeypatch.setattr("atlas.harness.codex_subscription.users_codex", lambda: codex)
    fake = FakeCodex()
    fake.config_mcp_servers = {"node_repl": {"command": "/bin/false"}}
    fake.answer('{"title": "Unread emails"}')
    fake.answer('{"title": "Bangalore weather"}')
    fake.answer('{"title": "Resume lookup"}')
    codex_app_server.use_server(fake.start)
    try:

        async def scenario() -> None:
            one_offs = OneOffTasks()
            pool = SideCallPool(one_offs=one_offs)
            req1 = title_request("Check unread emails", "none")
            req2 = title_request("Rain in Bangalore?", "none")

            target = codex_once.CodexTarget(codex, "program", side_pool=pool)
            r1 = await codex_once.reply_to(req1, _body(req1), target)
            r2 = await codex_once.reply_to(req2, _body(req2), target)

            assert r1.text == '{"title": "Unread emails"}'
            assert r2.text == '{"title": "Bangalore weather"}'
            assert len(fake.started) == 1
            assert [call.prompt for call in fake.calls] == [
                "Check unread emails",
                "Rain in Bangalore?",
            ]
            assert fake.started[0].thread is not None
            assert fake.started[0].thread["config"] == {
                "mcp_servers": {"node_repl": {"enabled": False}}
            }

            title_slot = pool._codex_slots["title"]  # pyright: ignore[reportPrivateUsage] - simulates process death
            assert title_slot.idle

            async def broken_send(_message: object) -> None:
                raise BrokenPipeError("codex exited")

            monkeypatch.setattr(title_slot.idle[-1].server, "send", broken_send)
            req3 = title_request("Find my resume", "none")
            r3 = await codex_once.reply_to(req3, _body(req3), target)
            assert r3.text == '{"title": "Resume lookup"}'
            assert len(fake.started) == 2

            await pool.aclose()
            await one_offs.aclose()

        asyncio.run(scenario())
    finally:
        codex_app_server.use_server(None)


class _ScriptedCodexServer:
    def __init__(
        self,
        *,
        on_turn: Any,
        closed_events: list[int],
        server_id: int,
    ) -> None:
        self._out: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self._on_turn = on_turn
        self._closed_events = closed_events
        self.server_id = server_id
        self.closed = False
        self._turn_seq = 0
        self._thread_seq = 0
        self._tasks: list[asyncio.Task[None]] = []

    def emit(self, message: dict[str, Any]) -> None:
        self._out.put_nowait(message)

    async def send(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        asked = message.get("id")
        raw_params = message.get("params")
        params: dict[str, Any] = (
            cast(dict[str, Any], raw_params) if isinstance(raw_params, dict) else {}
        )
        if method == "initialize":
            self.emit({"jsonrpc": "2.0", "id": asked, "result": {"userAgent": "atlas/0.174.0"}})
        elif method == "initialized":
            return
        elif method == "account/read":
            self.emit(
                {
                    "jsonrpc": "2.0",
                    "id": asked,
                    "result": {"account": {"type": "chatgpt", "planType": "pro"}},
                }
            )
        elif method == "config/read":
            self.emit({"jsonrpc": "2.0", "id": asked, "result": {"config": {}}})
        elif method == "thread/start":
            self._thread_seq += 1
            thread_id = f"thread-{self.server_id}-{self._thread_seq}"
            self.emit(
                {
                    "jsonrpc": "2.0",
                    "id": asked,
                    "result": {"thread": {"id": thread_id}, "model": "gpt-6.2-sol"},
                }
            )
        elif method == "turn/start":
            self._turn_seq += 1
            thread_id = str(params["threadId"])
            turn_id = f"turn-{self.server_id}-{self._turn_seq}"
            prompt = str(params["input"][0]["text"])
            self.emit(
                {
                    "jsonrpc": "2.0",
                    "id": asked,
                    "result": {"turn": {"id": turn_id, "status": "inProgress"}},
                }
            )
            task = asyncio.get_running_loop().create_task(
                self._on_turn(self, thread_id, turn_id, prompt)
            )
            self._tasks.append(task)

    async def receive(self) -> dict[str, Any] | None:
        return await self._out.get()

    async def close(self) -> None:
        self.closed = True
        self._closed_events.append(self.server_id)
        for task in self._tasks:
            task.cancel()
        self._out.put_nowait(None)


def _emit_turn_result(
    server: _ScriptedCodexServer,
    thread_id: str,
    turn_id: str,
    text: str,
    *,
    input_tokens: int,
    output_tokens: int,
) -> None:
    server.emit(
        {
            "jsonrpc": "2.0",
            "method": "item/completed",
            "params": {
                "threadId": thread_id,
                "turnId": turn_id,
                "item": {"type": "agentMessage", "id": f"msg-{turn_id}", "text": text},
            },
        }
    )
    server.emit(
        {
            "jsonrpc": "2.0",
            "method": "thread/tokenUsage/updated",
            "params": {
                "threadId": thread_id,
                "turnId": turn_id,
                "tokenUsage": {
                    "last": {
                        "inputTokens": input_tokens,
                        "cachedInputTokens": 0,
                        "outputTokens": output_tokens,
                    }
                },
            },
        }
    )
    server.emit(
        {
            "jsonrpc": "2.0",
            "method": "turn/completed",
            "params": {
                "threadId": thread_id,
                "turn": {"id": turn_id, "status": "completed", "error": None, "items": []},
            },
        }
    )


def _status_then_title_handler(
    status_started: asyncio.Event,
    release_cancelled_status: asyncio.Event,
) -> Any:
    status_turn_count = 0

    async def on_turn(
        server: _ScriptedCodexServer, thread_id: str, turn_id: str, prompt: str
    ) -> None:
        nonlocal status_turn_count
        if prompt.startswith("User request:"):
            status_turn_count += 1
            if status_turn_count == 1:
                status_started.set()
                await release_cancelled_status.wait()
                _emit_turn_result(
                    server,
                    thread_id,
                    turn_id,
                    '{"status": "is opening Spotify"}',
                    input_tokens=561,
                    output_tokens=21,
                )
                return
            _emit_turn_result(
                server,
                thread_id,
                turn_id,
                '{"status": "is checking playback"}',
                input_tokens=580,
                output_tokens=19,
            )
            return
        _emit_turn_result(
            server,
            thread_id,
            turn_id,
            '{"title": "Play Kannada song on Spotify"}',
            input_tokens=581,
            output_tokens=14,
        )

    return on_turn


def test_codex_pool_isolates_title_from_cancelled_status_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex = codex_program(tmp_path)
    monkeypatch.setattr("atlas.harness.codex_subscription.users_codex", lambda: codex)

    async def scenario() -> None:
        status_started = asyncio.Event()
        release_cancelled_status = asyncio.Event()
        started_servers: list[_ScriptedCodexServer] = []
        closed_events: list[int] = []
        on_turn = _status_then_title_handler(status_started, release_cancelled_status)

        async def start_server(
            _argv: list[str], _env: dict[str, str], _cwd: Path
        ) -> _ScriptedCodexServer:
            server = _ScriptedCodexServer(
                on_turn=on_turn,
                closed_events=closed_events,
                server_id=len(started_servers) + 1,
            )
            started_servers.append(server)
            return server

        codex_app_server.use_server(start_server)
        try:
            one_offs = OneOffTasks()
            pool = SideCallPool(one_offs=one_offs)
            target = codex_once.CodexTarget(codex, "program", side_pool=pool)

            status_req = status_line_request(
                "User request: play a kannada song in spotify\nPhase: working on reply", "none"
            )
            title_req = title_request("play a kannada song in spotify", "none")

            status_task = asyncio.create_task(
                codex_once.reply_to(status_req, _body(status_req), target)
            )
            await asyncio.wait_for(status_started.wait(), timeout=HANG_GUARD)

            title_reply = await asyncio.wait_for(
                codex_once.reply_to(title_req, _body(title_req), target),
                timeout=HANG_GUARD,
            )
            assert title_reply.text == '{"title": "Play Kannada song on Spotify"}'
            assert title_reply.usage.input_tokens == 581

            status_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await status_task
            assert 1 in closed_events

            release_cancelled_status.set()
            next_status = await asyncio.wait_for(
                codex_once.reply_to(status_req, _body(status_req), target),
                timeout=HANG_GUARD,
            )
            assert next_status.text == '{"status": "is checking playback"}'
            assert next_status.usage.input_tokens == 580

            await pool.aclose()
            await one_offs.aclose()
        finally:
            codex_app_server.use_server(None)

    asyncio.run(scenario())


def test_codex_once_ignores_stale_notifications_from_prior_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex = codex_program(tmp_path)
    monkeypatch.setattr("atlas.harness.codex_subscription.users_codex", lambda: codex)

    async def scenario() -> None:
        closed_events: list[int] = []

        async def on_turn(
            server: _ScriptedCodexServer, thread_id: str, turn_id: str, _prompt: str
        ) -> None:
            _emit_turn_result(
                server,
                "thread-stale",
                "turn-stale",
                '{"status": "is opening Spotify"}',
                input_tokens=561,
                output_tokens=21,
            )
            _emit_turn_result(
                server,
                thread_id,
                turn_id,
                '{"title": "Play Kannada song on Spotify"}',
                input_tokens=581,
                output_tokens=14,
            )

        async def start_server(
            _argv: list[str], _env: dict[str, str], _cwd: Path
        ) -> _ScriptedCodexServer:
            return _ScriptedCodexServer(on_turn=on_turn, closed_events=closed_events, server_id=1)

        codex_app_server.use_server(start_server)
        try:
            req = title_request("play a kannada song in spotify", "none")
            reply = await asyncio.wait_for(
                codex_once.reply_to(req, _body(req), codex_once.CodexTarget(codex, "program")),
                timeout=HANG_GUARD,
            )
            assert reply.text == '{"title": "Play Kannada song on Spotify"}'
            assert reply.usage.input_tokens == 581
            assert reply.usage.output_tokens == 14
        finally:
            codex_app_server.use_server(None)

    asyncio.run(scenario())


def test_byo_anthropic_routes_title_to_fast_sibling_and_falls_back_on_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_models: list[str] = []
    seen_bodies: list[dict[str, Any]] = []
    fail_fast = False

    def handler(request: httpx2.Request) -> httpx2.Response:
        payload = _json_body(request)
        seen_models.append(payload["model"])
        seen_bodies.append(payload)
        if fail_fast and payload["model"] == "claude-haiku-5-5":
            return httpx2.Response(
                404,
                json={
                    "type": "error",
                    "error": {"type": "not_found_error", "message": "model not found"},
                },
            )
        return httpx2.Response(
            200,
            text=_anthropic_sse(payload["model"], "Unread emails"),
            headers={"content-type": "text/event-stream"},
        )

    monkeypatch.setattr(own_model, "_http", [httpx2.MockTransport(handler)])

    async def scenario() -> None:
        nonlocal fail_fast
        with closing(connect()) as database:
            model_keys.save(
                database,
                "anthropic",
                "claude-opus-5-5",
                SecretStr("sk-ant-test-key"),
                now=time.time(),
            )
            transport = OpenAITransport(
                None, model=config.language_model().model, profile="dana", database=database
            )
            req = title_request("Check unread emails", "none")
            reply = await transport.reply(req)
            assert reply.text == '{"title": "Unread emails"}'
            assert seen_models == ["claude-haiku-5-5"]
            assert "thinking" not in seen_bodies[0]

            fail_fast = True
            model_keys.save(
                database,
                "anthropic",
                "claude-opus-5-5",
                SecretStr("sk-ant-test-key-2"),
                now=time.time() + 1.0,
            )
            reply2 = await transport.reply(req)
            assert reply2.text == '{"title": "Unread emails"}'
            assert seen_models[-2:] == ["claude-haiku-5-5", "claude-opus-5-5"]

            await transport.reply(req)
            assert seen_models[-1] == "claude-opus-5-5"

    asyncio.run(scenario())


def test_subscription_with_background_key_routes_titles_over_http(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude = claude_program(tmp_path)
    monkeypatch.setattr("atlas.harness.claude_subscription.users_claude", lambda: claude)
    fake = FakeClaude()
    claude_turns.use_client(fake.connect)
    seen_models: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        payload = _json_body(request)
        seen_models.append(payload["model"])
        return httpx2.Response(
            200,
            text=_anthropic_sse(payload["model"], "Inbox check"),
            headers={"content-type": "text/event-stream"},
        )

    monkeypatch.setattr(own_model, "_http", [httpx2.MockTransport(handler)])
    try:

        async def scenario() -> None:
            landed: list[tuple[str, str]] = []
            with closing(connect()) as database:
                model_keys.choose_subscription(
                    database, "claude", sign_in="program", now=time.time()
                )
                model_keys.save_background(
                    database,
                    "anthropic",
                    "claude-haiku-5-5",
                    SecretStr("sk-ant-bg-key"),
                    now=time.time(),
                )
                agent = Agent(
                    database,
                    None,
                    language_model=config.language_model(),
                    profile="dana",
                    on_title=lambda sid, title: landed.append((sid, title)),
                )
                agent.warm_side_calls()
                sid = "sess-bg-1"
                sessions.create_session(
                    database, sid, source="chat", model="claude-opus-5-5", now=time.time()
                )
                sessions.add_message(
                    database, sid, Message("user", "Check unread emails"), now=time.time()
                )
                agent._titler.rep_message_saved(sid)  # pyright: ignore[reportPrivateUsage] - drives Titler directly
                await asyncio.sleep(0.05)
                await agent.aclose()

            assert landed == [(sid, "Inbox check")]
            assert seen_models == ["claude-haiku-5-5"]
            assert fake.opened_calls == []

        asyncio.run(scenario())
    finally:
        claude_turns.use_client(None)


def test_codex_process_send_converts_broken_pipe_to_codex_broke(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class BrokenStdin:
        def write(self, _data: bytes) -> None:
            pass

        async def drain(self) -> None:
            raise BrokenPipeError("broken pipe")

        def is_closing(self) -> bool:
            return True

        def close(self) -> None:
            pass

    class FakeProcess:
        stdin = BrokenStdin()
        stdout = None

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            pass

        async def wait(self) -> int:
            return 1

    async def fake_spawn(*_args: Any, **_kwargs: Any) -> FakeProcess:
        return FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_spawn)
    codex_app_server.use_server(None)

    async def scenario() -> None:
        server = await codex_app_server.start(["codex", "app-server"], {}, tmp_path)
        with pytest.raises(codex_app_server.CodexBroke):
            await server.send({"jsonrpc": "2.0", "method": "initialized"})

    asyncio.run(scenario())
