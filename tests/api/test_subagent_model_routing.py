"""Engine-side routing for dedicated interactive subagent models."""

import gzip
import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import httpx2
import zstandard
from pydantic import SecretStr

from atlas.harness import frozen_prompt, own_model
from atlas.model_providers import ServerModel
from atlas.store import model_keys
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_claude import FakeClaude, Session, Use
from tests.fakes.fake_claude import Step as ClaudeStep
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_codex import Call, FakeCodex, Started
from tests.fakes.fake_codex import Step as CodexStep
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import until

NOW = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
REPORT = "Acme renews in March."
RESEARCH: Json = {"subagent_type": "executor", "description": "Research", "prompt": "Research Acme"}


def _claude_atlas(name: str, arguments: Json, call_id: str | None = None) -> Use:
    return Use(f"mcp__atlas__{name}", arguments, call_id)


def _claude_said(content: str, call_id: str = "toolu_send") -> Use:
    return _claude_atlas("SendToUser", {"content": content, "end_turn": True}, call_id)


def _claude_child(session: Session) -> bool:
    return "Your assignment:" in session.prompt


def _claude_reported(session: Session) -> bool:
    return not _claude_child(session) and REPORT in session.prompt


def _codex_said(content: str, call_id: str = "call_send") -> Call:
    return Call("SendToUser", {"content": content, "end_turn": True}, call_id)


def _codex_child(started: Started) -> bool:
    return "Your assignment:" in started.prompt


def _codex_reported(started: Started) -> bool:
    return not _codex_child(started) and REPORT in started.prompt


def _openai_child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _openai_parent(body: Json) -> bool:
    return not _openai_child(body) and not is_side_call(body)


def _runs(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.requests if not is_side_call(body)]


def _codex_setting(argv: list[str], name: str) -> str | None:
    pairs = [argv[at + 1] for at, word in enumerate(argv[:-1]) if word == "-c"]
    return next((pair.split("=", 1)[1] for pair in pairs if pair.startswith(f"{name}=")), None)


class _RecordingTransport(httpx2.AsyncBaseTransport):
    """Forwards Responses API calls to `inner` while recording each request's URL, auth header,
    and parsed JSON body."""

    def __init__(self, inner: FakeOpenAI) -> None:
        self.inner = inner
        self.calls: list[dict[str, Any]] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        raw = request.content
        encoding = request.headers.get("content-encoding", "").strip().lower()
        if raw and encoding == "zstd":
            raw = zstandard.ZstdDecompressor().decompress(raw)
        elif raw and encoding == "gzip":
            raw = gzip.decompress(raw)
        body: Json = json.loads(raw.decode()) if raw else {}
        if not is_side_call(body):
            self.calls.append(
                {
                    "url": str(request.url),
                    "authorization": request.headers.get("authorization"),
                    "body": body,
                }
            )
        return await self.inner.handle_async_request(request)


def test_claude_subscription_routes_subagent_to_dedicated_model_and_effort(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", model="claude-opus-5-5", now=NOW.timestamp())
        model_keys.set_effort(db, "high", now=NOW.timestamp())
        model_keys.save_subagent_subscription(
            db, "claude", "claude-haiku-5-5", effort="low", now=NOW.timestamp()
        )

    hold = Hold()
    fake_claude.turn(
        ClaudeStep(_claude_atlas("Task", RESEARCH, "toolu_task")),
        ClaudeStep(_claude_said("Researching Acme.", "toolu_on_it")),
    )
    fake_claude.turn(ClaudeStep(hold, REPORT), when=_claude_child)
    fake_claude.turn(ClaudeStep(_claude_said("Acme renews in March.")), when=_claude_reported)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")
    hold.release()
    events = rpc.events_until_complete(session_id=session)

    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme renews in March."
    ]
    parent, child = fake_claude.sessions
    assert parent.options.model == "claude-opus-5-5"
    assert parent.options.effort == "high"
    assert len(parent.prompts) == 2
    assert _claude_child(child)
    assert child.options.model == "claude-haiku-5-5"
    assert child.options.effort == "low"
    assert _runs(fake_openai) == []


def test_codex_subscription_routes_subagent_to_dedicated_model_and_effort(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "chatgpt", model="gpt-6.2-sol", now=NOW.timestamp())
        model_keys.set_effort(db, "high", now=NOW.timestamp())
        model_keys.save_subagent_subscription(
            db, "chatgpt", "gpt-5.6-luna", effort="low", now=NOW.timestamp()
        )

    hold = Hold()
    fake_codex.turn(
        CodexStep(Call("Task", RESEARCH, "call_task")),
        CodexStep(_codex_said("Researching Acme.", "call_on_it")),
    )
    fake_codex.turn(CodexStep(hold, REPORT), when=_codex_child)
    fake_codex.turn(CodexStep(_codex_said("Acme renews in March.")), when=_codex_reported)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")
    hold.release()
    events = rpc.events_until_complete(session_id=session)

    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme renews in March."
    ]
    parent, child = fake_codex.runs
    assert parent.models is not None
    assert parent.models["models"][0]["slug"] == "gpt-6.2-sol"
    assert _codex_setting(parent.argv, "model") == '"gpt-6.2-sol"'
    assert parent.models["models"][0]["default_reasoning_level"] == "high"
    assert len(parent.prompts) == 2
    assert _codex_child(child)
    assert child.models is not None
    assert child.models["models"][0]["slug"] == "gpt-5.6-luna"
    assert _codex_setting(child.argv, "model") == '"gpt-5.6-luna"'
    assert child.models["models"][0]["default_reasoning_level"] == "low"
    assert _runs(fake_openai) == []


def test_uncustomized_subagent_and_routine_default_to_medium_independent_of_chat_effort(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "chatgpt", model="gpt-6.2-sol", now=NOW.timestamp())

    hold = Hold()
    fake_codex.turn(
        CodexStep(Call("Task", RESEARCH, "call_task")),
        CodexStep(_codex_said("Researching Acme.", "call_on_it")),
    )
    fake_codex.turn(CodexStep(hold, REPORT), when=_codex_child)
    fake_codex.turn(CodexStep(_codex_said("Acme renews in March.")), when=_codex_reported)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")
    hold.release()
    rpc.events_until_complete(session_id=session)

    parent, child = fake_codex.runs
    assert _codex_child(child)
    assert parent.models is not None and child.models is not None
    assert len(parent.prompts) == 2
    assert parent.models["models"][0]["default_reasoning_level"] == "medium"
    assert child.models["models"][0]["default_reasoning_level"] == "medium"
    assert _codex_setting(child.argv, "model_reasoning_effort") == '"medium"'

    rpc.call("model_key.set_effort", {"effort": "high"})
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_codex.turn(
        CodexStep(Call("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        CodexStep("Nothing changed."),
    )
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    until(lambda: rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"] == "completed")

    routine_run = fake_codex.runs[-1]
    assert routine_run.models is not None
    assert routine_run.models["models"][0]["default_reasoning_level"] == "medium"
    assert _codex_setting(routine_run.argv, "model_reasoning_effort") == '"medium"'
    assert _runs(fake_openai) == []


def test_claude_subscription_parent_with_provider_subagent_bypasses_subscription(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    hold = Hold()
    provider_fake = FakeOpenAI(side_calls=is_side_call)
    provider_fake.reply(hold, REPORT, when=_openai_child)
    recorded = _RecordingTransport(provider_fake)
    own_model.use_http(recorded)
    try:
        with closing(connect()) as db:
            model_keys.choose_subscription(
                db, "claude", model="claude-opus-5-5", now=NOW.timestamp()
            )
            model_keys.save_subagent_provider(
                db,
                model_keys.SubagentProviderSpec(
                    "openai",
                    "gpt-5.6-luna",
                    SecretStr("sk-subagent-key-12345678"),
                    effort="low",
                ),
                now=NOW.timestamp(),
            )

        fake_claude.turn(
            ClaudeStep(_claude_atlas("Task", RESEARCH, "toolu_task")),
            ClaudeStep(_claude_said("Researching Acme.", "toolu_on_it")),
        )
        fake_claude.turn(ClaudeStep(_claude_said("Acme renews in March.")), when=_claude_reported)
        session = rpc.call("session.create")["session_id"]

        rpc.submit(session, "Delegate the Acme research")
        hold.release()
        events = rpc.events_until_complete(session_id=session)

        assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
            "Acme renews in March."
        ]
        [parent] = fake_claude.sessions
        assert not _claude_child(parent)
        assert parent.options.model == "claude-opus-5-5"
        assert len(parent.prompts) == 2
        assert len(recorded.calls) == 1
        [sub_call] = recorded.calls
        assert sub_call["body"]["model"] == "gpt-5.6-luna"
        assert sub_call["body"]["reasoning"]["effort"] == "low"
        assert sub_call["authorization"] == "Bearer sk-subagent-key-12345678"
        assert _runs(fake_openai) == []
    finally:
        own_model.use_http(None)


def test_own_api_key_primary_routes_subagent_to_cheaper_provider_model(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    hold = Hold()
    provider_fake = FakeOpenAI(side_calls=is_side_call)
    provider_fake.reply(ToolCall("Task", RESEARCH, "call_task"), when=_openai_parent)
    provider_fake.reply(
        ToolCall("SendToUser", {"content": "Researching Acme.", "end_turn": True}, "call_on_it"),
        when=_openai_parent,
    )
    provider_fake.reply(hold, REPORT, when=_openai_child)
    provider_fake.fallback_reply(
        ToolCall("SendToUser", {"content": "Acme renews in March.", "end_turn": True}),
        when=_openai_parent,
    )
    recorded = _RecordingTransport(provider_fake)
    own_model.use_http(recorded)
    try:
        with closing(connect()) as db:
            model_keys.save(
                db,
                "openai",
                "gpt-6-luna",
                SecretStr("sk-primary-key-12345678"),
                now=NOW.timestamp(),
            )
            model_keys.save_subagent_provider(
                db,
                model_keys.SubagentProviderSpec(
                    "openai",
                    "gpt-5.6-luna",
                    SecretStr("sk-subagent-key-87654321"),
                    effort="low",
                ),
                now=NOW.timestamp(),
            )

        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Delegate the Acme research")
        hold.release()
        events = rpc.events_until_complete(session_id=session)

        assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
            "Acme renews in March."
        ]
        parent_calls = [c for c in recorded.calls if _openai_parent(c["body"])]
        child_calls = [c for c in recorded.calls if _openai_child(c["body"])]
        assert len(parent_calls) >= 2
        assert all(c["body"]["model"] == "gpt-6-luna" for c in parent_calls)
        assert all(c["authorization"] == "Bearer sk-primary-key-12345678" for c in parent_calls)
        assert len(child_calls) == 1
        assert child_calls[0]["body"]["model"] == "gpt-5.6-luna"
        assert child_calls[0]["body"]["reasoning"]["effort"] == "low"
        assert child_calls[0]["authorization"] == "Bearer sk-subagent-key-87654321"
        assert _runs(fake_openai) == []
    finally:
        own_model.use_http(None)


def test_non_vision_local_server_routes_executor_slim_and_falls_back_computer_use_full(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page("https://acme.com", title="Acme", snapshot="[1]<h1 />Acme")

    exec_hold = Hold()
    local_fake = FakeOpenAI(side_calls=is_side_call)
    local_fake.reply(exec_hold, REPORT, when=_openai_child)
    recorded = _RecordingTransport(local_fake)
    own_model.use_http(recorded)
    try:
        with closing(connect()) as db:
            server = ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=False)
            model_keys.save_subagent_provider(
                db,
                model_keys.SubagentProviderSpec(
                    "model-server",
                    "qwen3:8b",
                    SecretStr(""),
                    server=server,
                ),
                now=NOW.timestamp(),
            )

        fake_openai.reply(ToolCall("Task", RESEARCH, "call_exec"), when=_openai_parent)
        fake_openai.reply(
            ToolCall("SendToUser", {"content": "Researching Acme.", "end_turn": True}),
            when=_openai_parent,
        )
        fake_openai.reply(
            ToolCall("SendToUser", {"content": "Acme renews in March.", "end_turn": True}),
            when=_openai_parent,
        )

        exec_session = rpc.call("session.create")["session_id"]
        rpc.submit(exec_session, "Check Acme")
        exec_hold.release()
        rpc.events_until_complete(session_id=exec_session)

        assert len(recorded.calls) == 1
        assert recorded.calls[0]["url"].startswith("http://127.0.0.1:11434/v1/")
        assert recorded.calls[0]["body"]["model"] == "qwen3:8b"
        assert [b for b in fake_openai.requests if _openai_child(b)] == []
        with closing(connect()) as db:
            [exec_child] = [
                t
                for t in rpc.call("task.list")["tasks"]
                if t["parent_id"] and t["subagent_type"] == "executor"
            ]
            assert frozen_prompt.frozen_size(db, exec_child["session_id"]) == "slim"

        cu_hold = Hold()
        cu_args = {
            "subagent_type": "computerUse",
            "description": "Acme's site",
            "prompt": "Open acme.com and report its heading.",
        }
        fake_openai.reply(ToolCall("Task", cu_args, "call_cu"), when=_openai_parent)
        fake_openai.reply(
            ToolCall("SendToUser", {"content": "Opening Acme's site.", "end_turn": True}),
            when=_openai_parent,
        )
        fake_openai.reply(cu_hold, "Status: done\nThe heading is Acme.", when=_openai_child)
        fake_openai.fallback_reply(
            ToolCall("SendToUser", {"content": "The heading is Acme.", "end_turn": True}),
            when=_openai_parent,
        )

        cu_session = rpc.call("session.create")["session_id"]
        rpc.submit(cu_session, "Open acme.com")
        cu_hold.release()
        rpc.events_until_complete(session_id=cu_session)

        assert len(recorded.calls) == 1, "computerUse must fall back off a non-vision local server"
        cu_primary_reqs = [b for b in fake_openai.requests if _openai_child(b)]
        assert len(cu_primary_reqs) == 1
        with closing(connect()) as db:
            [cu_child] = [
                t
                for t in rpc.call("task.list")["tasks"]
                if t["parent_id"] and t["subagent_type"] == "computerUse"
            ]
            assert frozen_prompt.frozen_size(db, cu_child["session_id"]) == "full"
    finally:
        own_model.use_http(None)


def test_subagent_provider_401_records_refusal_without_refusing_primary_key(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    provider_fake = FakeOpenAI(side_calls=is_side_call)
    provider_fake.reply(ToolCall("Task", RESEARCH, "call_task"), when=_openai_parent)
    provider_fake.reply(
        ToolCall("SendToUser", {"content": "Working on it.", "end_turn": True}, "call_on_it"),
        when=_openai_parent,
    )
    provider_fake.fail(401, when=_openai_child)
    provider_fake.fallback_reply(
        ToolCall("SendToUser", {"content": "Subagent failed.", "end_turn": True}),
        when=_openai_parent,
    )
    own_model.use_http(provider_fake)
    try:
        with closing(connect()) as db:
            model_keys.save(
                db,
                "openai",
                "gpt-6-luna",
                SecretStr("sk-primary-key-12345678"),
                now=NOW.timestamp(),
            )
            model_keys.save_subagent_provider(
                db,
                model_keys.SubagentProviderSpec(
                    "openai",
                    "gpt-5.6-luna",
                    SecretStr("sk-bad-subagent-12345678"),
                ),
                now=NOW.timestamp(),
            )

        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Delegate the Acme research")
        until(
            lambda: any(
                t["parent_id"] and t["status"] in {"failed", "waiting"}
                for t in rpc.call("task.list")["tasks"]
            )
        )

        with closing(connect()) as db:
            sub = model_keys.saved_subagent(db)
            primary = model_keys.saved(db)
            assert sub is not None and sub.mode == "provider" and sub.refused_at is not None
            assert primary is not None and primary.refused_at is None
            assert model_keys.has_working_subagent_provider(db) is False
    finally:
        own_model.use_http(None)


def test_claude_subscription_background_slot_and_background_spawned_subagent_route_cleanly(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", model="claude-opus-5-5", now=NOW.timestamp())
        model_keys.set_effort(db, "high", now=NOW.timestamp())
        model_keys.save_background_subscription(
            db, "claude", "claude-sonnet-5-5", effort="low", now=NOW.timestamp()
        )
        model_keys.save_subagent_subscription(
            db, "claude", "claude-haiku-5-5", effort="medium", now=NOW.timestamp()
        )

    routine = rpc.call(
        "routine.save",
        {
            "name": "Deal check",
            "instruction": "Delegate Acme lookup and log update",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]

    hold = Hold()
    fake_claude.turn(
        ClaudeStep(_claude_atlas("Task", RESEARCH, "toolu_bg_task")),
        ClaudeStep(_claude_atlas("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        ClaudeStep("Waiting for helper."),
    )
    fake_claude.turn(ClaudeStep(hold, REPORT), when=_claude_child)
    fake_claude.turn(ClaudeStep("Logged Acme."), when=_claude_reported)

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    hold.release()
    until(
        lambda: all(
            t["status"] == "completed"
            for t in rpc.call("task.list")["tasks"]
            if t["id"] == task_id or t["parent_id"] == task_id
        )
    )

    bg_parent = next(s for s in fake_claude.sessions if not _claude_child(s))
    bg_child = next(s for s in fake_claude.sessions if _claude_child(s))
    assert bg_parent.options.model == "claude-sonnet-5-5"
    assert bg_parent.options.effort == "low"
    assert bg_child.options.model == "claude-haiku-5-5"
    assert bg_child.options.effort == "medium"
    assert _runs(fake_openai) == []


def test_claude_subscription_clone_inherits_parent_model_and_effort_over_subagent_setting(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "claude", model="claude-opus-5-5", now=NOW.timestamp())
        model_keys.set_effort(db, "high", now=NOW.timestamp())
        model_keys.save_subagent_subscription(
            db, "claude", "claude-haiku-5-5", effort="low", now=NOW.timestamp()
        )

    clone_req: Json = {
        "subagent_type": "clone",
        "description": "Clone check",
        "prompt": "Check Acme from the shared context.",
    }
    hold = Hold()

    def _is_clone(session: Session) -> bool:
        return "Clone Subagent" in session.prompt

    def _is_clone_reported(session: Session) -> bool:
        return not _is_clone(session) and REPORT in session.prompt

    fake_claude.turn(
        ClaudeStep(_claude_atlas("Task", clone_req, "toolu_clone")),
        ClaudeStep(_claude_said("Checking in clone.", "toolu_on_it")),
    )
    fake_claude.turn(ClaudeStep(hold, REPORT), when=_is_clone)
    fake_claude.turn(ClaudeStep(_claude_said("Clone found March.")), when=_is_clone_reported)

    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fork a clone to check Acme")
    hold.release()
    rpc.events_until_complete(session_id=session)

    parent, clone = fake_claude.sessions
    assert _is_clone(clone)
    assert parent.options.model == "claude-opus-5-5"
    assert parent.options.effort == "high"
    assert clone.options.model == "claude-opus-5-5"
    assert clone.options.effort == "high"
    assert _runs(fake_openai) == []


def test_codex_subscription_background_slot_routes_to_dedicated_model_and_effort(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    with closing(connect()) as db:
        model_keys.choose_subscription(db, "chatgpt", model="gpt-6.2-sol", now=NOW.timestamp())
        model_keys.set_effort(db, "high", now=NOW.timestamp())
        model_keys.save_background_subscription(
            db, "chatgpt", "gpt-5.6-luna", effort="low", now=NOW.timestamp()
        )

    routine = rpc.call(
        "routine.save",
        {
            "name": "Digest",
            "instruction": "Check digest",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_codex.turn(
        CodexStep(Call("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        CodexStep("Nothing changed."),
    )
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    until(lambda: rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"] == "completed")

    bg_run = fake_codex.runs[-1]
    assert bg_run.models is not None
    assert bg_run.models["models"][0]["slug"] == "gpt-5.6-luna"
    assert _codex_setting(bg_run.argv, "model") == '"gpt-5.6-luna"'
    assert bg_run.models["models"][0]["default_reasoning_level"] == "low"
    assert _codex_setting(bg_run.argv, "model_reasoning_effort") == '"low"'
    assert _runs(fake_openai) == []


def _seed_routing_tasks(db: Any, now: float) -> dict[str, Any]:
    from atlas.store import sessions, tasks

    def _make_task(
        sid: str,
        trigger: str,
        toolset: str,
        *,
        parent_id: str | None = None,
        subagent_type: str | None = None,
    ) -> tasks.Task:
        sessions.create_session(
            db, sid, source="chat" if trigger == "chat" else "job", model="gpt-6-luna", now=now
        )
        mid = sessions.add_message(db, sid, sessions.Message("user", "go"), now=now)
        return tasks.begin(
            db,
            session_id=sid,
            message_id=mid,
            instruction="go",
            trigger=trigger,
            toolset=toolset,
            owner="test",
            now=now,
            parent_id=parent_id,
            subagent_type=subagent_type,
        )

    chat_task = _make_task("s-chat", "chat", "chat")
    bg_task = _make_task("s-bg", "job", "routine")
    return {
        "chat": chat_task,
        "bg": bg_task,
        "sub": _make_task(
            "s-sub", "job", "child", parent_id=chat_task.id, subagent_type="executor"
        ),
        "bg_sub": _make_task(
            "s-bg-sub", "job", "child", parent_id=bg_task.id, subagent_type="executor"
        ),
        "clone_chat": _make_task(
            "s-clone-chat", "job", "child", parent_id=chat_task.id, subagent_type="clone"
        ),
        "clone_bg": _make_task(
            "s-clone-bg", "job", "child", parent_id=bg_task.id, subagent_type="clone"
        ),
    }


def test_deepseek_and_kimi_own_keys_default_background_and_subagent_effort_to_low(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from atlas import config
    from atlas.harness.subagent_routing import TurnRouter

    del rpc, fake_openai
    now = NOW.timestamp()
    with closing(connect()) as db:
        router = TurnRouter(
            None,
            language_model=config.language_model(),
            profile="test",
            database=db,
            clock=lambda: NOW,
        )
        seeded = _seed_routing_tasks(db, now)
        model = config.language_model().model

        for prov, model_name in (("deepseek", "deepseek-flash"), ("kimi", "kimi-k3.1-pro")):
            model_keys.save(db, prov, model_name, SecretStr("sk-provider-key-12345678"), now=now)
            assert router.effort_for(seeded["chat"], model=model) == "medium"
            assert router.effort_for(seeded["bg"], model=model) == "low"
            assert router.effort_for(seeded["sub"], model=model) == "low"
            assert router.effort_for(seeded["bg_sub"], model=model) == "low"
            assert router.effort_for(seeded["clone_chat"], model=model) == "medium"
            assert router.effort_for(seeded["clone_bg"], model=model) == "low"

        for prov, model_name in (("openai", "gpt-6-luna"), ("anthropic", "claude-sonnet-5-5")):
            model_keys.save(db, prov, model_name, SecretStr("sk-provider-key-12345678"), now=now)
            assert router.effort_for(seeded["chat"], model=model) == "medium"
            assert router.effort_for(seeded["bg"], model=model) == "medium"
            assert router.effort_for(seeded["sub"], model=model) == "medium"
            assert router.effort_for(seeded["bg_sub"], model=model) == "medium"
            assert router.effort_for(seeded["clone_chat"], model=model) == "medium"
            assert router.effort_for(seeded["clone_bg"], model=model) == "medium"


def test_background_and_subagent_overrides_route_effort_and_transport(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from atlas import config
    from atlas.harness.openai_transport import OpenAITransport
    from atlas.harness.subagent_routing import TurnRouter

    del rpc, fake_openai
    now = NOW.timestamp()
    with closing(connect()) as db:
        router = TurnRouter(
            None,
            language_model=config.language_model(),
            profile="test",
            database=db,
            clock=lambda: NOW,
        )
        seeded = _seed_routing_tasks(db, now)
        model = config.language_model().model
        model_keys.save(db, "openai", "gpt-6-luna", SecretStr("sk-provider-key-12345678"), now=now)

        model_keys.set_effort(db, "low", now=now)
        assert router.effort_for(seeded["chat"], model=model) == "low"
        assert router.effort_for(seeded["clone_chat"], model=model) == "low"
        assert router.effort_for(seeded["bg"], model=model) == "medium"
        assert router.effort_for(seeded["sub"], model=model) == "medium"

        model_keys.save_background_inherit(db, effort="high", now=now)
        assert router.effort_for(seeded["bg"], model=model) == "high"
        assert router.effort_for(seeded["clone_bg"], model=model) == "high"

        model_keys.save_background_provider(
            db,
            model_keys.BackgroundProviderSpec(
                "openai", "gpt-5.6-luna", SecretStr("sk-bg-key-12345678"), effort="low"
            ),
            now=now + 1,
        )
        model_keys.save_subagent_provider(
            db,
            model_keys.SubagentProviderSpec(
                "anthropic", "claude-haiku-5-5", SecretStr("sk-sub-key-12345678"), effort="high"
            ),
            now=now + 2,
        )
        primary_transport = OpenAITransport(
            None, model=model, profile="test", database=db, clock=lambda: NOW
        )
        bg_effort, bg_transport = router.route(
            seeded["bg"], model=model, transport_for=lambda _: primary_transport
        )
        sub_effort, sub_transport = router.route(
            seeded["bg_sub"], model=model, transport_for=lambda _: primary_transport
        )
        assert bg_effort == "low"
        assert bg_transport.uses_background_model() is True
        assert sub_effort == "high"
        assert sub_transport.uses_subagent_model() is True

        model_keys.choose_subscription(db, "claude", model="claude-opus-5-5", now=now + 3)
        model_keys.save_background_subscription(
            db, "claude", "claude-sonnet-5-5", effort="low", now=now + 4
        )
        sub_bg_effort, sub_bg_transport = router.route(
            seeded["bg"], model=model, transport_for=lambda _: primary_transport
        )
        assert sub_bg_effort == "low"
        assert sub_bg_transport is primary_transport
        assert sub_bg_transport.uses_background_model() is False
