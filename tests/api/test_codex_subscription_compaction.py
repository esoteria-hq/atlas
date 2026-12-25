"""Codex subscription compaction cap and turn/start length-refusal overflow recovery."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from atlas import config
from atlas.harness import codex_app_server
from atlas.harness.codex_app_server import AppServer
from atlas.harness.compression_text import SUMMARIZER_INSTRUCTIONS
from atlas.store.db import connect
from atlas.store.sessions import JsonObject, Message, add_message, create_session, find_session
from tests.api.keyless_engine import keyless_engine
from tests.api.rpc import Rpc
from tests.fakes.fake_codex import Call, FakeCodex, Started, Step

type Json = dict[str, Any]

SUMMARY_TEXT = "## Active task\nContinue helping the user on Primary.\n\n## Decisions\nAll settled."


def _said(content: str, call_id: str = "call_send") -> Call:
    return Call("SendToUser", {"content": content, "end_turn": True}, call_id)


def _is_summary_call(call: Started) -> bool:
    return SUMMARIZER_INSTRUCTIONS in call.instructions or "checkpoint" in call.prompt.lower()


def _compacted_events(events: list[Json]) -> list[Json]:
    return [
        e["payload"]
        for e in events
        if e["type"] == "status.update" and e["payload"].get("kind") == "compacted"
    ]


def _seed_conversation(session_id: str, *, turns: int, chars_per_msg: int) -> None:
    with connect() as database:
        if find_session(database, session_id) is None:
            create_session(
                database, session_id, source="chat", model=config.language_model().model, now=1.0
            )
        for n in range(turns):
            add_message(
                database,
                session_id,
                Message("user", f"Older user turn {n}: " + ("u" * chars_per_msg)),
                now=n * 2 + 1,
            )
            add_message(
                database,
                session_id,
                Message("assistant", f"Older assistant reply {n}: " + ("a" * chars_per_msg)),
                now=n * 2 + 2,
            )


def test_codex_cold_start_compacts_proactively_before_one_mib_on_subscription_only(
    fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    high_threshold = replace(config.language_model(), compress_at_tokens=600_000)
    monkeypatch.setattr(config, "language_model", lambda: high_threshold)
    assert config.language_model().compress_at_tokens == 600_000
    fake_codex.answer(SUMMARY_TEXT, when=_is_summary_call)
    fake_codex.turn(Step(_said("All caught up after compaction.")))

    with keyless_engine(monkeypatch) as rpc:
        session = rpc.call("session.create")["session_id"]
        # 20 turns * 2 messages * 20,000 chars = ~800,000 chars (~200,000 tokens):
        # well below deepseek-flash's 600,000-token threshold, above Codex's safe cap.
        _seed_conversation(session, turns=20, chars_per_msg=20_000)

        events = rpc.submit(session, "What is our status?")

    assert events[-1]["payload"]["status"] == "complete"
    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "All caught up after compaction."
    ]
    assert _compacted_events(events)
    assert any(_is_summary_call(call) for call in fake_codex.calls)
    [chat_run] = fake_codex.runs
    assert len(chat_run.prompt) < 750_000
    assert "Continue helping the user on Primary." in chat_run.prompt


def test_codex_cold_start_compacts_when_serialized_first_message_exceeds_char_ceiling(
    rpc: Rpc, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.harness import codex_compaction

    monkeypatch.setattr(codex_compaction, "CODEX_MAX_INPUT_CHARS", 25_000)
    fake_codex.answer(SUMMARY_TEXT, when=_is_summary_call)
    fake_codex.turn(Step(_said("Trimmed to fit.")))

    session = rpc.call("session.create")["session_id"]
    # ~40,000 chars (~10,000 tokens): far below 175K token cap, above 25,000 char ceiling.
    _seed_conversation(session, turns=10, chars_per_msg=2_000)

    events = rpc.submit(session, "Keep going")

    assert events[-1]["payload"]["status"] == "complete"
    assert _compacted_events(events)
    [chat_run] = fake_codex.runs
    assert len(chat_run.prompt) <= 25_000
    assert "Continue helping the user on Primary." in chat_run.prompt


def test_codex_cold_start_compacts_when_older_base64_picture_exceeds_char_ceiling(
    rpc: Rpc, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from atlas.harness import codex_compaction, sent_pictures
    from atlas.pictures import Picture

    monkeypatch.setattr(codex_compaction, "CODEX_MAX_INPUT_CHARS", 25_000)
    fake_codex.answer(SUMMARY_TEXT, when=_is_summary_call)
    fake_codex.turn(Step(_said("Compacted oversized picture.")))

    session = rpc.call("session.create")["session_id"]
    with connect() as database:
        if find_session(database, session) is None:
            create_session(
                database, session, source="chat", model=config.language_model().model, now=1.0
            )
        first_user_id = add_message(
            database, session, Message("user", "Older screenshot attached."), now=1.0
        )
        add_message(database, session, Message("assistant", "Got the screenshot."), now=2.0)
        for n in range(1, 6):
            add_message(database, session, Message("user", f"Short turn {n}"), now=n * 2 + 1)
            add_message(database, session, Message("assistant", f"Short reply {n}"), now=n * 2 + 2)

    sent_pictures.remember(session, first_user_id, [Picture("image/png", "A" * 40_000)])
    try:
        events = rpc.submit(session, "What about now?")
    finally:
        sent_pictures.forget(session)

    assert events[-1]["payload"]["status"] == "complete"
    assert _compacted_events(events)
    [chat_run] = fake_codex.runs
    assert len(json.dumps(chat_run.inputs, ensure_ascii=False)) <= 25_000
    assert "Continue helping the user on Primary." in chat_run.prompt


class _RefusingServer:
    """Wraps a FakeCodex AppServer to refuse chat `turn/start` with Codex's 1 MiB error when
    `should_refuse` returns True."""

    def __init__(self, inner: AppServer, should_refuse: Callable[[JsonObject], bool]) -> None:
        self._inner = inner
        self._should_refuse = should_refuse
        self._has_tools = False
        self._refused: list[JsonObject] = []

    async def send(self, message: JsonObject) -> None:
        if message.get("method") == "thread/start":
            params = message.get("params")
            self._has_tools = bool(
                isinstance(params, dict) and cast(JsonObject, params).get("dynamicTools")
            )
        if (
            self._has_tools
            and message.get("method") == "turn/start"
            and self._should_refuse(message)
        ):
            self._refused.append(
                {
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "error": {
                        "code": -1,
                        "message": "Input exceeds the maximum length of 1048576 characters.",
                    },
                }
            )
            return
        await self._inner.send(message)

    async def receive(self) -> JsonObject | None:
        if self._refused:
            return self._refused.pop(0)
        return await self._inner.receive()

    async def close(self) -> None:
        await self._inner.close()


def _install_length_refuser(
    fake_codex: FakeCodex, should_refuse: Callable[[JsonObject], bool]
) -> None:
    async def start(argv: list[str], env: dict[str, str], cwd: Path) -> AppServer:
        inner = await fake_codex.start(argv, env, cwd)
        return _RefusingServer(inner, should_refuse)

    codex_app_server.use_server(start)


def test_codex_turn_start_length_refusal_triggers_overflow_compaction_and_retries(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    refusals = 0

    def refuse_first(_message: JsonObject) -> bool:
        nonlocal refusals
        if refusals == 0:
            refusals += 1
            return True
        return False

    _install_length_refuser(fake_codex, refuse_first)
    fake_codex.answer(SUMMARY_TEXT, when=_is_summary_call)
    fake_codex.turn(Step(_said("Recovered after overflow compaction.")))

    session = rpc.call("session.create")["session_id"]
    _seed_conversation(session, turns=6, chars_per_msg=1_000)

    events = rpc.submit(session, "Please continue")

    assert refusals == 1
    assert events[-1]["payload"]["status"] == "complete"
    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Recovered after overflow compaction."
    ]
    assert len(_compacted_events(events)) == 1
    assert any(_is_summary_call(call) for call in fake_codex.calls)
    assert len(fake_codex.runs) == 2
    assert "Continue helping the user on Primary." in fake_codex.runs[-1].prompt


def test_codex_turn_start_length_refusal_stops_cleanly_without_loop_when_unshrinkable(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    # Case 1: no older history before the tail (plan is None) -> fails cleanly after 1 refusal.
    single_refusals = 0

    def refuse_always_single(_message: JsonObject) -> bool:
        nonlocal single_refusals
        single_refusals += 1
        return True

    _install_length_refuser(fake_codex, refuse_always_single)
    session_one = rpc.call("session.create")["session_id"]
    events_one = rpc.submit(session_one, "Single huge turn")

    assert single_refusals == 1
    assert events_one[-1]["payload"]["status"] == "error"
    assert "context limit" in events_one[-1]["payload"]["error"].lower()
    assert _compacted_events(events_one) == []

    # Case 2: compaction succeeds once, yet retry still refuses -> bounded to 1 retry (2 refusals).
    multi_refusals = 0

    def refuse_always_multi(_message: JsonObject) -> bool:
        nonlocal multi_refusals
        multi_refusals += 1
        return True

    _install_length_refuser(fake_codex, refuse_always_multi)
    fake_codex.answer(SUMMARY_TEXT, when=_is_summary_call)
    session_two = rpc.call("session.create")["session_id"]
    _seed_conversation(session_two, turns=6, chars_per_msg=1_000)

    events_two = rpc.submit(session_two, "Still too big after retry")

    assert multi_refusals == 2
    assert len(_compacted_events(events_two)) == 1
    assert events_two[-1]["payload"]["status"] == "error"
    assert "context limit" in events_two[-1]["payload"]["error"].lower()
