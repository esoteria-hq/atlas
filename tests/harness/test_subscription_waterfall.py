"""Subscription fallback waterfall: automatic $0 subscription-to-subscription failover with
auto-return at `resets_at`, and explicit-consent gate before using a saved paid API key."""

import asyncio
import base64
import json
import sqlite3
from collections.abc import Generator, Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import SecretStr

from atlas import config
from atlas.harness import (
    claude_subscription,
    claude_turns,
    codex_app_server,
    codex_subscription,
    own_model,
    subscription_waterfall,
)
from atlas.harness.agent import Agent
from atlas.harness.events import (
    MessageComplete,
    MessageDelta,
    MessageRetract,
    MessageSent,
    MessageSentDelta,
    MessageSentRetract,
    RunEvent,
    SubscriptionFallback,
)
from atlas.harness.openai_transport import ModelError, ModelRequest, OpenAITransport
from atlas.store import model_holds, model_keys, sessions
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.db import connect
from atlas.store.sessions import Message
from atlas.store.subscription_waterfall import SubscriptionSpec
from tests.fakes import fake_claude, fake_codex
from tests.fakes.fake_claude import FakeClaude
from tests.fakes.fake_codex import FakeCodex
from tests.fakes.fake_openai import FakeOpenAI

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path / "home"))
    claude_bin = fake_claude.claude_program(tmp_path)
    codex_bin = fake_codex.codex_program(tmp_path)
    monkeypatch.setattr(claude_subscription, "users_claude", lambda: claude_bin)
    monkeypatch.setattr(codex_subscription, "users_codex", lambda: codex_bin)
    yield


@contextmanager
def _fakes() -> Generator[tuple[FakeClaude, FakeCodex]]:
    claude = FakeClaude()
    codex = FakeCodex()
    claude_turns.use_client(claude.connect)
    codex_app_server.use_server(codex.start)
    try:
        yield claude, codex
    finally:
        claude_turns.use_client(None)
        codex_app_server.use_server(None)


def _run_chat(
    database: sqlite3.Connection,
    *,
    now: list[float],
    prompt: str = "Hi",
) -> list[RunEvent]:
    def clock() -> datetime:
        return datetime.fromtimestamp(now[0], tz=UTC)

    agent = Agent(
        database,
        None,
        language_model=config.language_model(),
        profile="dana",
        clock=clock,
    )
    session_id = f"s-{int(now[0])}"
    sessions.create_session(
        database,
        session_id,
        source="chat",
        model=config.language_model().model,
        now=now[0],
    )

    async def collect() -> list[RunEvent]:
        events: list[RunEvent] = []
        run = agent.run(session_id, prompt, trigger="chat", toolset="chat")
        async for event in run.events:
            events.append(event)
        return events

    return asyncio.run(collect())


def _side_call(database: sqlite3.Connection, *, now: list[float]) -> str:
    def clock() -> datetime:
        return datetime.fromtimestamp(now[0], tz=UTC)

    transport = OpenAITransport(
        None,
        model=config.language_model().model,
        profile="dana",
        database=database,
        clock=clock,
    )
    request = ModelRequest(
        instructions="Answer with one word.",
        history=[Message("user", "Say ready")],
        effort="low",
        answer_tokens=64,
        cache_scope="title",
        runs_own=False,
        calls_allowed=False,
    )
    return asyncio.run(transport.reply(request)).text


def test_claude_limit_automatically_fails_over_to_chatgpt_and_returns_at_reset() -> None:
    now = [NOW]
    reset = NOW + 600.0
    with closing(connect()) as db, _fakes() as (claude, codex):
        model_keys.choose_subscription(db, "claude", now=NOW)
        waterfall_store.save_backup(db, SubscriptionSpec("chatgpt", version="0.172.0"), now=NOW + 1)

        claude.at_its_limit(reset)
        codex.turn(
            fake_codex.Step(
                fake_codex.Call("SendToUser", {"content": "Answered on ChatGPT.", "end_turn": True})
            )
        )

        events = _run_chat(db, now=now, prompt="First turn")
        complete = [e for e in events if isinstance(e, MessageComplete)][-1]
        assert complete.status == "complete"
        assert any(
            isinstance(e, SubscriptionFallback)
            and e.primary == "claude"
            and e.active == "chatgpt"
            and e.resets_at == reset
            for e in events
        )
        assert model_holds.raised(db, now=now[0]) is None
        assert len(claude.sessions) == 1
        assert len(codex.runs) == 1

        now[0] = NOW + 100.0
        codex.turn(
            fake_codex.Step(
                fake_codex.Call("SendToUser", {"content": "Still ChatGPT.", "end_turn": True})
            )
        )
        events2 = _run_chat(db, now=now, prompt="Second turn")
        assert [e for e in events2 if isinstance(e, MessageComplete)][-1].status == "complete"
        assert len(claude.sessions) == 1
        assert len(codex.runs) == 2

        now[0] = reset + 1.0
        claude.plan_resets()
        claude.turn(
            fake_claude.Step(
                fake_claude.Use(
                    "mcp__atlas__SendToUser",
                    {"content": "Back on Claude.", "end_turn": True},
                )
            )
        )
        events3 = _run_chat(db, now=now, prompt="Third turn")
        assert [e for e in events3 if isinstance(e, MessageComplete)][-1].status == "complete"
        assert len(claude.sessions) == 2
        assert len(codex.runs) == 2


def test_chatgpt_limit_automatically_fails_over_to_claude_backup() -> None:
    now = [NOW]
    reset = NOW + 600.0
    with closing(connect()) as db, _fakes() as (claude, codex):
        model_keys.choose_subscription(db, "chatgpt", version="0.172.0", now=NOW)
        waterfall_store.save_backup(db, SubscriptionSpec("claude"), now=NOW + 1)

        codex.at_its_limit(reset)
        claude.turn(
            fake_claude.Step(
                fake_claude.Use(
                    "mcp__atlas__SendToUser",
                    {"content": "Answered on Claude backup.", "end_turn": True},
                )
            )
        )

        events = _run_chat(db, now=now, prompt="Hello")
        complete = [e for e in events if isinstance(e, MessageComplete)][-1]
        assert complete.status == "complete"
        assert any(
            isinstance(e, SubscriptionFallback) and e.primary == "chatgpt" and e.active == "claude"
            for e in events
        )
        assert model_holds.raised(db, now=now[0]) is None
        assert len(codex.runs) == 1
        assert len(claude.sessions) == 1


def test_exhausted_subscriptions_never_silently_use_paid_api_key_until_approved() -> None:
    now = [NOW]
    reset = NOW + 600.0
    fake_api = FakeOpenAI()
    own_model.use_http(fake_api)
    try:
        with closing(connect()) as db, _fakes() as (claude, codex):
            model_keys.choose_subscription(db, "claude", now=NOW)
            waterfall_store.save_backup(
                db, SubscriptionSpec("chatgpt", version="0.172.0"), now=NOW + 1
            )
            model_keys.save(
                db,
                "openai",
                "gpt-6-luna",
                SecretStr("sk-proj-reallylongopenaikey12345"),
                now=NOW + 2,
                keep_subscription=True,
            )

            claude.at_its_limit(reset)
            codex.at_its_limit(reset + 300.0)

            events = _run_chat(db, now=now, prompt="Needs an answer")
            complete = [e for e in events if isinstance(e, MessageComplete)][-1]
            assert complete.status == "yielded"
            assert len(fake_api.requests) == 0

            with pytest.raises(ModelError):
                _side_call(db, now=now)
            assert len(fake_api.requests) == 0

            until = subscription_waterfall.earliest_reset(db, now=now[0])
            assert until == reset and until is not None
            waterfall_store.approve_paid_fallback(db, now=now[0], until_at=until)

            fake_api.reply("Paid key answer.")
            assert _side_call(db, now=now) == "Paid key answer."
            assert len(fake_api.requests) == 1

            now[0] = reset + 1.0
            claude.plan_resets()
            claude.answer("Free again")
            assert _side_call(db, now=now) == "Free again"
            assert len(fake_api.requests) == 1
    finally:
        own_model.use_http(None)


def test_side_calls_fail_over_between_subscriptions_automatically() -> None:
    now = [NOW]
    reset = NOW + 600.0
    with closing(connect()) as db, _fakes() as (claude, codex):
        model_keys.choose_subscription(db, "claude", now=NOW)
        waterfall_store.save_backup(db, SubscriptionSpec("chatgpt", version="0.172.0"), now=NOW + 1)

        claude.at_its_limit(reset)
        codex.answer("CodexTitle")

        assert _side_call(db, now=now) == "CodexTitle"
        assert waterfall_store.active_cooldown(db, "claude", now=now[0]) is not None
        assert len(codex.calls) == 1


def test_model_override_routes_to_backup_subscription_or_saved_api_key() -> None:
    now = [NOW]
    fake_api = FakeOpenAI()
    own_model.use_http(fake_api)
    try:
        with closing(connect()) as db, _fakes() as (claude, codex):
            model_keys.choose_subscription(db, "claude", now=NOW)
            waterfall_store.save_backup(
                db, SubscriptionSpec("chatgpt", version="0.172.0"), now=NOW + 1
            )
            model_keys.save(
                db,
                "deepseek",
                "deepseek-flash",
                SecretStr("sk-deepseek-test-key-1234567890"),
                now=NOW + 2,
                keep_subscription=True,
            )

            def clock() -> datetime:
                return datetime.fromtimestamp(now[0], tz=UTC)

            agent = Agent(
                db,
                None,
                language_model=config.language_model(),
                profile="dana",
                clock=clock,
            )

            codex.turn(fake_codex.Step("Answered on backup ChatGPT."))
            sessions.create_session(
                db,
                "s-backup",
                source="chat",
                model=config.language_model().model,
                now=now[0],
                chat_options=sessions.ChatOptions(chat_mode="direct", model_override="gpt-5.4"),
            )

            async def run_direct(session_id: str, prompt: str) -> list[RunEvent]:
                run = agent.run(session_id, prompt, trigger="chat", toolset="direct_chat")
                return [event async for event in run.events]

            backup_events = asyncio.run(run_direct("s-backup", "Use GPT"))
            complete_backup = [e for e in backup_events if isinstance(e, MessageComplete)][-1]
            assert complete_backup.status == "complete"
            assert not any(isinstance(e, SubscriptionFallback) for e in backup_events)
            assert len(claude.sessions) == 0
            assert len(codex.runs) == 1

            fake_api.reply("Answered via saved API key.")
            sessions.create_session(
                db,
                "s-api",
                source="chat",
                model=config.language_model().model,
                now=now[0] + 1,
                chat_options=sessions.ChatOptions(
                    chat_mode="direct", model_override="deepseek-v4-pro"
                ),
            )
            api_events = asyncio.run(run_direct("s-api", "Use DeepSeek"))
            complete_api = [e for e in api_events if isinstance(e, MessageComplete)][-1]
            assert complete_api.status == "complete"
            assert len(claude.sessions) == 0
            assert len(codex.runs) == 1
            assert len(fake_api.requests) == 1
            assert fake_api.requests[0]["model"] == "deepseek-v4-pro"
    finally:
        own_model.use_http(None)


@pytest.mark.parametrize(
    ("pinned", "limited", "carries_on"),
    [("claude-opus-5-5", "claude", "chatgpt"), ("gpt-5.4", "chatgpt", "claude")],
)
def test_a_chat_on_a_plans_model_carries_on_with_the_other_plan_at_its_limit(
    pinned: str, limited: str, carries_on: str
) -> None:
    """The backup answers on a model of its own, told everything before, and the chat keeps the
    model the user picked for when its plan resets."""
    reset = NOW + 600.0
    with closing(connect()) as db, _fakes() as (claude, codex):
        model_keys.choose_subscription(db, "claude", model="claude-sonnet-5-5", now=NOW)
        backup = SubscriptionSpec("chatgpt", version="0.172.0", model="gpt-6-luna")
        waterfall_store.save_backup(db, backup, now=NOW + 1)
        sessions.create_session(
            db,
            "pinned",
            source="chat",
            model=config.language_model().model,
            now=NOW,
            chat_options=sessions.ChatOptions(chat_mode="direct", model_override=pinned),
        )
        if limited == "claude":
            claude.at_its_limit(reset)
            codex.turn(fake_codex.Step("ChatGPT carried on."))
        else:
            codex.at_its_limit(reset)
            claude.turn(fake_claude.Step("Claude carried on."))
        agent = Agent(
            db,
            None,
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: datetime.fromtimestamp(NOW, tz=UTC),
        )

        async def talk() -> list[RunEvent]:
            run = agent.run("pinned", "Sum it up", trigger="chat", toolset="direct_chat")
            return [event async for event in run.events]

        events = asyncio.run(talk())

        ending = next(each for each in events if isinstance(each, MessageComplete))
        assert (ending.status, ending.text) == (
            "complete",
            "ChatGPT carried on." if carries_on == "chatgpt" else "Claude carried on.",
        )
        switched = next(each for each in events if isinstance(each, SubscriptionFallback))
        assert (switched.primary, switched.active) == (limited, carries_on)
        if carries_on == "chatgpt":
            assert "gpt-6-luna" in json.dumps(codex.runs[-1].argv)
            assert "claude" not in json.dumps(codex.runs[-1].argv)
        else:
            assert claude.sessions[-1].options.model == "claude-sonnet-5-5"
        kept = sessions.find_session(db, "pinned")
        assert kept is not None and kept.model_override == pinned


def test_words_claude_was_writing_at_its_limit_go_before_the_other_plan_answers() -> None:
    with closing(connect()) as db, _fakes() as (claude, codex):
        model_keys.choose_subscription(db, "claude", model="claude-sonnet-5-5", now=NOW)
        backup = SubscriptionSpec("chatgpt", version="0.172.0", model="gpt-6-luna")
        waterfall_store.save_backup(db, backup, now=NOW + 1)
        send = "mcp__atlas__SendToUser"
        cut = fake_claude.Cut(send, "send-cut", ('{"content": "Half',), told=False, limit=NOW + 600)
        claude.turn(fake_claude.Step(cut))
        codex.turn(fake_codex.Step("ChatGPT carried on."))
        sessions.create_session(
            db, "cut", source="chat", model=config.language_model().model, now=NOW
        )
        agent = Agent(
            db,
            None,
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: datetime.fromtimestamp(NOW, tz=UTC),
        )

        async def talk() -> list[RunEvent]:
            run = agent.run("cut", "Sum it up", trigger="chat", toolset="chat")
            return [event async for event in run.events]

        shown = [
            event
            for event in asyncio.run(talk())
            if isinstance(event, MessageSentDelta | MessageSentRetract | MessageSent)
        ]
        assert shown[:2] == [MessageSentDelta("send-cut", "Half"), MessageSentRetract("send-cut")]
        assert [e.message.content for e in shown[2:] if isinstance(e, MessageSent)] == [
            "ChatGPT carried on."
        ]


def test_an_answer_claude_was_writing_at_its_limit_goes_before_the_other_plan_answers() -> None:
    with closing(connect()) as db, _fakes() as (claude, codex):
        model_keys.choose_subscription(db, "claude", model="claude-sonnet-5-5", now=NOW)
        backup = SubscriptionSpec("chatgpt", version="0.172.0", model="gpt-6-luna")
        waterfall_store.save_backup(db, backup, now=NOW + 1)
        cut = fake_claude.Said(("Half ", "an"), cut=True, limit=NOW + 600)
        claude.turn(fake_claude.Step(cut))
        codex.turn(fake_codex.Step("ChatGPT carried on."))
        sessions.create_session(
            db,
            "cut",
            source="chat",
            model=config.language_model().model,
            now=NOW,
            chat_options=sessions.ChatOptions(chat_mode="direct"),
        )
        agent = Agent(
            db,
            None,
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: datetime.fromtimestamp(NOW, tz=UTC),
        )

        async def talk() -> list[RunEvent]:
            run = agent.run("cut", "Sum it up", trigger="chat", toolset="direct_chat")
            return [event async for event in run.events]

        events = asyncio.run(talk())
        shown = [each for each in events if isinstance(each, MessageDelta | MessageRetract)]
        assert shown[:3] == [MessageDelta("Half "), MessageDelta("an"), MessageRetract("Half an")]
        [ending] = [each for each in events if isinstance(each, MessageComplete)]
        assert (ending.status, ending.text) == ("complete", "ChatGPT carried on.")
        kept = [
            each.message.content
            for each in sessions.active_history(db, "cut")
            if each.message.role == "assistant"
        ]
        assert kept == ["ChatGPT carried on."]


def test_code_session_failover_auto_return_and_side_call_routing(tmp_path: Path) -> None:
    from atlas.store import code_sessions, tasks
    from atlas.store.code_sessions import CodeSession

    now = [NOW]
    reset = NOW + 600.0
    with closing(connect()) as db, _fakes() as (claude, codex):
        model_keys.choose_subscription(db, "claude", model="claude-opus-5-5", now=NOW)
        waterfall_store.save_backup(
            db, SubscriptionSpec("chatgpt", version="0.172.0", model="gpt-5.4"), now=NOW + 1
        )
        sessions.create_session(
            db,
            "code-wf",
            source="chat",
            model="claude-opus-5-5",
            now=NOW,
            surface="code",
        )
        code_sessions.upsert(
            db,
            CodeSession(
                session_id="code-wf",
                workspace_root=str(tmp_path),
                branch="main",
                repo="acme/app",
                approval_mode="auto",
                model_override="gpt-5.4",
                updated_at=NOW,
            ),
        )
        msg_id = sessions.add_message(db, "code-wf", Message("user", "Fix"), now=NOW)
        task = tasks.begin(
            db,
            session_id="code-wf",
            message_id=msg_id,
            instruction="Fix",
            trigger="chat",
            toolset="code",
            owner="owner",
            now=NOW,
        )
        config.save_value("at_plan_limit", "ask")
        token = sessions.model_task_context.set(task.id)
        try:
            assert subscription_waterfall.ordered_subscriptions(db, now=now[0]) == ("chatgpt",)
        finally:
            sessions.model_task_context.reset(token)

        config.save_value("at_plan_limit", "switch")
        code_sessions.set_model_override(db, "code-wf", None, now=NOW + 2)
        agent = Agent(
            db,
            None,
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: datetime.fromtimestamp(now[0], tz=UTC),
        )
        claude.at_its_limit(reset)
        codex.turn(fake_codex.Step("Code answered on ChatGPT backup."))
        events = asyncio.run(_collect_code_run(agent, "code-wf", "Run tests"))
        assert any(
            isinstance(e, SubscriptionFallback)
            and e.primary == "claude"
            and e.active == "chatgpt"
            and e.resets_at == reset
            for e in events
        )
        assert [e for e in events if isinstance(e, MessageComplete)][-1].status == "complete"

        sessions_before_reset = len(claude.sessions)
        now[0] = reset + 1.0
        claude.plan_resets()
        claude.turn(fake_claude.Step("Back on Claude for code."))
        events_after = asyncio.run(_collect_code_run(agent, "code-wf", "Check status"))
        assert [e for e in events_after if isinstance(e, MessageComplete)][-1].status == "complete"
        assert len(claude.sessions) == sessions_before_reset + 1


def test_code_session_env_key_model_override_bypasses_subscription_waterfall(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.harness import model_transports
    from atlas.store import code_sessions
    from atlas.store.code_sessions import CodeSession

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai-env-key")
    fake_api = FakeOpenAI()
    fake_api.reply("Answered via OpenAI env key.")

    def _fake_client(_model: str) -> object:
        return fake_api.client()

    monkeypatch.setattr(model_transports, "client_from_config", _fake_client)
    with closing(connect()) as db, _fakes() as (claude, codex):
        model_keys.choose_subscription(db, "claude", model="claude-opus-5-5", now=NOW)
        sessions.create_session(
            db, "code-env", source="chat", model="claude-opus-5-5", now=NOW, surface="code"
        )
        code_sessions.upsert(
            db,
            CodeSession(
                session_id="code-env",
                workspace_root=str(tmp_path),
                branch="main",
                repo="acme/app",
                approval_mode="auto",
                model_override="gpt-6-luna",
                updated_at=NOW,
            ),
        )
        api_agent = Agent(
            db,
            fake_api.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: datetime.fromtimestamp(NOW, tz=UTC),
        )
        env_events = asyncio.run(_collect_code_run(api_agent, "code-env", "Use GPT"))
        done = [e for e in env_events if isinstance(e, MessageComplete)][-1]
        assert done.status == "complete"
        assert len(claude.sessions) == 0
        assert len(codex.runs) == 0
        assert len(fake_api.requests) == 1
        assert fake_api.requests[0]["model"] == "gpt-6-luna"


async def _collect_code_run(agent: Agent, session_id: str, prompt: str) -> list[RunEvent]:
    run = agent.run(session_id, prompt, trigger="chat", toolset="code")
    return [event async for event in run.events]


def test_stale_past_reset_timestamp_falls_back_to_default_cooldown() -> None:
    now = [NOW]
    stale_past = NOW - 120.0
    with closing(connect()) as db, _fakes() as (claude, codex):
        model_keys.choose_subscription(db, "claude", now=NOW)
        waterfall_store.save_backup(db, SubscriptionSpec("chatgpt", version="0.172.0"), now=NOW + 1)

        claude.at_its_limit(stale_past)
        codex.answer("Recovered on backup")

        assert _side_call(db, now=now) == "Recovered on backup"
        cooldown = waterfall_store.active_cooldown(db, "claude", now=now[0] + 1.0)
        assert cooldown is not None
        assert cooldown.resets_at is None
        assert cooldown.effective_reset() == NOW + waterfall_store.DEFAULT_COOLDOWN_SECONDS


def test_subscription_capabilities_reports_claude_chatgpt_and_antigravity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas import config_coding_agents

    now = NOW
    reset = NOW + 900.0
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", now=now)
        waterfall_store.save_backup(db, SubscriptionSpec("chatgpt", version="0.172.0"), now=now + 1)
        waterfall_store.record_cooldown(db, "claude", now=now, resets_at=reset, reason="rate_limit")

        agy_bin = tmp_path / "agy"
        agy_bin.write_text("#!/bin/sh\n", encoding="utf-8")
        agy_bin.chmod(0o755)

        def _find(cmd: str) -> Path | None:
            return agy_bin if cmd == "agy" else None

        monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", _find)

        caps = subscription_waterfall.subscription_capabilities(db, now=now)
        by_name = {cap.name: cap for cap in caps}
        assert set(by_name) == {"claude", "chatgpt", "gemini"}
        assert by_name["claude"].role == "primary"
        assert by_name["claude"].native_harness is True
        assert by_name["claude"].external_harness == "claude_code"
        assert by_name["claude"].cooling_down is True
        assert by_name["claude"].resets_at == reset
        assert by_name["claude"].active_fallback == "chatgpt"

        assert by_name["chatgpt"].role == "backup"
        assert by_name["chatgpt"].native_harness is True
        assert by_name["chatgpt"].external_harness == "codex"
        assert by_name["chatgpt"].cooling_down is False

        assert by_name["gemini"].role == "program"
        assert by_name["gemini"].native_harness is False
        assert by_name["gemini"].external_harness == "antigravity"
        assert by_name["gemini"].cli_available is True
