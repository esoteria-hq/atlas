"""Mixed AI models: keep subscription + companion key, and dedicated background work model."""

from contextlib import closing
from datetime import UTC, datetime

import httpx2
import pytest
from pydantic import SecretStr

from atlas.harness import frozen_prompt, model_tries, own_model
from atlas.harness.openai_transport import OpenAITransport
from atlas.model_providers import ServerModel
from atlas.store import model_keys, vault
from atlas.store.db import connect
from atlas.store.run_kind import kind_of
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import until

NOW = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)


def test_keep_subscription_saves_companion_key_without_dropping_subscription(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", now=NOW.timestamp())

    async def fake_check_key(_chosen: object, _key: object) -> str:
        return "works"

    async def fake_try_model(_chosen: object, _model: str, _key: object) -> None:
        return None

    monkeypatch.setattr(own_model, "check_key", fake_check_key)
    monkeypatch.setattr(model_tries, "try_model", fake_try_model)

    saved = rpc.call(
        "model_key.save",
        {
            "provider": "openai",
            "model": "gpt-6-luna",
            "key": "sk-companion-key-12345678",
            "keep_subscription": True,
        },
    )
    assert saved["use"] == "claude-subscription"
    assert saved["subscription"]["name"] == "claude"
    assert saved["provider"] == "openai"
    assert saved["model"] == "gpt-6-luna"
    assert "sk-companion-key-12345678" not in str(saved)


def test_background_model_slot_saves_routes_separately_and_removes(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if url.endswith("/models"):
            return httpx2.Response(200, json={"data": [{"id": "qwen3:8b"}]})
        if url.endswith("/api/version"):
            return httpx2.Response(200, json={"version": "0.14.0"})
        if url.endswith("/api/show"):
            return httpx2.Response(
                200,
                json={"capabilities": ["tools"], "model_info": {"qwen.context_length": 131072}},
            )
        if url.endswith("/api/ps"):
            return httpx2.Response(
                200, json={"models": [{"name": "qwen3:8b", "context_length": 131072}]}
            )
        if url.endswith("/responses"):
            return httpx2.Response(200, json={"output": [{"type": "function_call"}]})
        return httpx2.Response(404)

    monkeypatch.setattr(own_model, "http", lambda: httpx2.MockTransport(handle))

    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", now=NOW.timestamp())

    saved = rpc.call(
        "model_key.save_background",
        {
            "provider": "model-server",
            "model": "qwen3:8b",
            "address": "http://127.0.0.1:11434",
            "key": "",
        },
    )
    assert saved["use"] == "claude-subscription"
    assert saved["background"]["mode"] == "provider"
    assert saved["background"]["provider"] == "model-server"
    assert saved["background"]["model"] == "qwen3:8b"
    assert saved["background"]["address"] == "http://127.0.0.1:11434/v1"
    assert saved["background"]["effort"] == "medium"

    with closing(connect()) as db:
        assert vault.holds_sealed(db) is True
        chat_transport = OpenAITransport(
            None, model="deepseek-flash", profile="test", database=db, background=False
        )
        bg_transport = OpenAITransport(
            None, model="deepseek-flash", profile="test", database=db, background=True
        )
        assert chat_transport.uses_background_model() is False
        assert bg_transport.uses_background_model() is True
        assert frozen_prompt.prompt_size(db, kind_of("chat", "chat")) == "full"
        assert frozen_prompt.prompt_size(db, kind_of("job", "routine")) == "slim"

    removed = rpc.call("model_key.remove_background")
    assert removed["background"] == {"mode": "inherit", "effort": "medium", "saved_at": None}
    assert removed["use"] == "claude-subscription"


def test_background_model_falls_back_to_primary_when_unset() -> None:
    with closing(connect()) as db:
        server = ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=False)
        model_keys.save_background(
            db, "model-server", "qwen3:8b", SecretStr(""), now=NOW.timestamp(), server=server
        )
        assert model_keys.has_working_background(db) is True
        model_keys.remove_background(db)
        assert model_keys.has_working_background(db) is False
        bg_transport = OpenAITransport(
            None, model="deepseek-flash", profile="test", database=db, background=True
        )
        assert bg_transport.uses_background_model() is False


def test_chat_subagent_is_not_hijacked_by_background_model_slot(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    bg_hits: list[str] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        bg_hits.append(str(request.url))
        payload = (
            "event: response.completed\n"
            'data: {"type":"response.completed","response":{"id":"r1","status":"completed",'
            '"output":[{"type":"message","role":"assistant","content":[{"type":"output_text",'
            '"text":"From background server."}]}],'
            '"usage":{"input_tokens":1,"output_tokens":1}}}\n\n'
        )
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, content=payload.encode()
        )

    own_model.use_http(httpx2.MockTransport(handle))
    try:
        with closing(connect()) as db:
            server = ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=False)
            model_keys.save_background(
                db, "model-server", "qwen3:8b", SecretStr(""), now=NOW.timestamp(), server=server
            )

        def is_child(body: Json) -> bool:
            return "Your assignment:" in prompt_sent(body)

        def is_parent(body: Json) -> bool:
            return not is_child(body) and not is_side_call(body)

        fake_openai.reply(
            ToolCall(
                "Task",
                {"subagent_type": "executor", "description": "Acme", "prompt": "Check Acme."},
            ),
            when=is_parent,
        )
        fake_openai.reply("Checking Acme.", when=is_parent)
        fake_openai.reply("Acme is active.", when=is_child)
        fake_openai.fallback_reply("Acme is active.", when=is_parent)

        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Check Acme")
        until(
            lambda: (
                bool(bg_hits)
                or all(t["status"] == "completed" for t in rpc.call("task.list")["tasks"])
            )
        )

        assert bg_hits == []
        child_reqs = [body for body in fake_openai.requests if is_child(body)]
        assert len(child_reqs) == 1
        with closing(connect()) as db:
            [child_task] = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
            assert frozen_prompt.frozen_size(db, child_task["session_id"]) == "full"
    finally:
        own_model.use_http(None)


def test_slim_child_subagents_keep_their_core_browser_and_work_tools() -> None:
    from atlas.tools.discovery import defined

    slim_child = defined("child", "slim")
    assert {
        "OpenUrl",
        "ReadPageElements",
        "ClickElement",
        "TypeIntoElement",
        "WaitForPage",
        "Shell",
        "Read",
        "SearchFiles",
        "WriteFile",
        "EditFile",
        "PublishFile",
    } <= slim_child
