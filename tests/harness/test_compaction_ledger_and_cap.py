"""Deterministic compaction read-sources ledger, compaction_count, and local model-server cap."""

import base64
import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from pydantic import SecretStr

from atlas.harness.compaction_ledger import (
    MAX_READ_SOURCES,
    build_ledger,
    strip_ledger,
)
from atlas.harness.compression import CompressionPlan, Compressor, summary_body
from atlas.harness.compression_text import COMPACTION_COUNT_PREFIX, READ_SOURCES_HEADER
from atlas.harness.model_apis import OWN_KEY_APIS
from atlas.harness.model_errors import ModelError
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.harness.own_model import (
    LOCAL_MODEL_COMPACTION_CAP,
    NOTHING,
    OwnKeyRoute,
    OwnModel,
)
from atlas.model_providers import ServerModel
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.sessions import (
    Message,
    StoredMessage,
    ToolCall,
    add_message,
    create_session,
)

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
LOCAL_SERVER_256K = ServerModel("http://127.0.0.1:11434/v1", window=262_144, acts=True, sees=False)


def _assistant_calls(msg_id: int, *calls: tuple[str, Mapping[str, object] | str]) -> StoredMessage:
    tool_calls = tuple(
        ToolCall(
            call_id=f"call-{msg_id}-{idx}",
            name=name,
            arguments=args if isinstance(args, str) else json.dumps(args),
        )
        for idx, (name, args) in enumerate(calls)
    )
    return StoredMessage(
        id=msg_id,
        message=Message(role="assistant", content="", tool_calls=tool_calls),
    )


def test_ledger_extracts_read_and_search_tools_deduped_and_ordered() -> None:
    compacted = [
        _assistant_calls(
            1,
            ("Read", {"path": "saved/report.txt"}),
            ("CodeRead", {"path": "atlas/harness/compression.py"}),
            ("ReadConnectedFile", {"file_id": "drive-123", "sheet": "Q4"}),
            ("ReadConnectedFile", {"file_id": "https://docs.google.com/document/d/abc"}),
            ("ReadConnectedFile", {"attachment_name": "contract.pdf", "thread_id": "th-9"}),
            ("ReadConnectedFile", {"message_id": "m-7", "attachment_id": "att-2"}),
            ("ReadMessageFile", {"file_id": "msgf-42", "inside": "invoice.pdf"}),
            ("WebFetch", {"url": "https://example.com/pricing"}),
            ("SearchFiles", {"pattern": "total", "path": "notepad/notes.md"}),
            ("SearchFiles", {"pattern": "*.csv", "target": "files"}),
            ("CodeGrep", {"pattern": "Compressor", "path": "atlas/harness/compression.py"}),
            ("CodeGrep", {"pattern": "def _limit", "glob": "atlas/harness/*.py"}),
            ("CodeGlob", {"path": "atlas/tools", "pattern": "*.py"}),
            ("Shell", {"command": "ls -la"}),
            ("Read", {"path": "saved/report.txt"}),
            ("Read", "{not valid json"),
        )
    ]

    ledger = build_ledger(compacted)

    assert ledger.compaction_count == 1
    assert ledger.read_sources == (
        "saved/report.txt",
        "atlas/harness/compression.py",
        "connected_file:drive-123 (sheet: Q4)",
        "https://docs.google.com/document/d/abc",
        "attachment:th-9/contract.pdf",
        "attachment:m-7/att-2",
        "message_file:msgf-42/invoice.pdf",
        "https://example.com/pricing",
        "notepad/notes.md",
        "*.csv",
        "atlas/harness/*.py",
        "atlas/tools/*.py",
    )
    rendered = ledger.render()
    assert rendered.startswith(f"{COMPACTION_COUNT_PREFIX}1\n{READ_SOURCES_HEADER}\n")
    assert "- saved/report.txt" in rendered


def test_ledger_redacts_secrets_and_caps_at_40_most_recent() -> None:
    calls = [("CodeRead", {"path": f"src/file_{i:02d}.py"}) for i in range(45)]
    calls.append(
        (
            "WebFetch",
            {
                "url": "https://user:supersecretpass@internal.example.com/api?api_key=sk-proj-1234567890abcdef1234567890"
            },
        )
    )
    compacted = [_assistant_calls(1, *calls)]

    ledger = build_ledger(compacted)

    assert len(ledger.read_sources) == MAX_READ_SOURCES == 40
    assert "src/file_00.py" not in ledger.read_sources
    assert "src/file_44.py" in ledger.read_sources
    last = ledger.read_sources[-1]
    assert "supersecretpass" not in last
    assert "sk-proj-1234567890abcdef1234567890" not in last
    assert "internal.example.com" in last


def test_ledger_carries_forward_and_increments_across_compactions() -> None:
    first_compacted = [_assistant_calls(1, ("Read", {"path": "saved/a.txt"}))]
    first_plan = CompressionPlan(previous_summary=None, compacted=first_compacted)
    body1, _ = summary_body(
        "sess-1",
        first_plan,
        ModelReply(text="## Active task\nCheck a.txt.", model="gpt-6-luna"),
    )
    assert f"{COMPACTION_COUNT_PREFIX}1" in body1
    assert f"{READ_SOURCES_HEADER}\n- saved/a.txt" in body1

    previous = StoredMessage(
        id=2,
        message=Message(role="user", content=body1, summary=True),
    )
    second_compacted = [
        _assistant_calls(
            3,
            ("Read", {"path": "saved/a.txt"}),
            ("CodeRead", {"path": "atlas/harness/own_model.py"}),
        )
    ]
    second_plan = CompressionPlan(previous_summary=previous, compacted=second_compacted)
    # Even if the summarizer echoes the earlier ledger in its text, summary_body strips it and
    # emits one authoritative incremented ledger.
    body2, _ = summary_body(
        "sess-1",
        second_plan,
        ModelReply(
            text=(
                "## Active task\nCheck both files.\n\n"
                f"{COMPACTION_COUNT_PREFIX}1\n"
                f"{READ_SOURCES_HEADER}\n"
                "- saved/a.txt\n"
            ),
            model="gpt-6-luna",
        ),
    )

    assert body2.count(COMPACTION_COUNT_PREFIX) == 1
    assert f"{COMPACTION_COUNT_PREFIX}2" in body2
    assert body2.count(READ_SOURCES_HEADER) == 1
    assert f"{READ_SOURCES_HEADER}\n- saved/a.txt\n- atlas/harness/own_model.py" in body2


def test_ledger_upgrades_legacy_previous_summary_without_count_to_count_2() -> None:
    legacy = StoredMessage(
        id=1,
        message=Message(role="user", content="## Active task\nLegacy summary.", summary=True),
    )
    ledger = build_ledger([], previous_summary=legacy)

    assert ledger.compaction_count == 2
    assert ledger.read_sources == ()
    assert ledger.render() == f"{COMPACTION_COUNT_PREFIX}2"


def test_strip_ledger_preserves_surrounding_summary_sections() -> None:
    text = (
        "## Active task\nDo X.\n\n"
        f"{COMPACTION_COUNT_PREFIX}3\n"
        f"{READ_SOURCES_HEADER}\n"
        "- a.py\n"
        "- b.py\n\n"
        "## Decisions\nKeep Y."
    )
    assert strip_ledger(text) == "## Active task\nDo X.\n\n## Decisions\nKeep Y."


def test_summary_body_rejects_checkpoint_that_contains_only_echoed_ledger() -> None:
    plan = CompressionPlan(
        previous_summary=None,
        compacted=[_assistant_calls(1, ("Read", {"path": "saved/a.txt"}))],
    )
    with pytest.raises(ModelError, match="Invalid or empty compression checkpoint"):
        summary_body(
            "sess-1",
            plan,
            ModelReply(
                text=f"{COMPACTION_COUNT_PREFIX}1\n{READ_SOURCES_HEADER}\n- saved/a.txt",
                model="gpt-6-luna",
            ),
        )


@pytest.fixture
def database(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    del isolated_home
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    with closing(connect()) as opened:
        yield opened


def test_own_key_route_local_compaction_cap_only_applies_to_local_server() -> None:
    assert LOCAL_MODEL_COMPACTION_CAP == 100_000
    api = OWN_KEY_APIS["openai"]
    local_route = OwnKeyRoute(api, NOTHING, 262_144, server=LOCAL_SERVER_256K)
    cloud_route = OwnKeyRoute(api, NOTHING, 262_144, server=None)

    assert local_route.local_compaction_cap() == 100_000
    assert cloud_route.local_compaction_cap() is None


def test_own_model_local_compaction_cap_across_slots_and_plans(
    database: sqlite3.Connection,
) -> None:
    def clock() -> datetime:
        return NOW

    own_primary = OwnModel(database, "dana", clock, atlas_key=False, slot="primary")
    own_bg = OwnModel(database, "dana", clock, atlas_key=False, slot="background")
    own_sub = OwnModel(database, "dana", clock, atlas_key=False, slot="subagent")

    model_keys.remember_plan(database, "own-key")
    assert own_primary.local_compaction_cap() is None

    # Local model server on primary slot returns 100K cap.
    model_keys.save(
        database,
        "model-server",
        "qwen3:32b",
        SecretStr(""),
        now=NOW.timestamp(),
        server=LOCAL_SERVER_256K,
    )
    assert own_primary.local_compaction_cap() == 100_000

    # Cloud key on primary slot returns None.
    model_keys.save(
        database,
        "openai",
        "gpt-5",
        SecretStr("sk-test-cloud-key-1234567890"),
        now=NOW.timestamp() + 1,
    )
    assert own_primary.local_compaction_cap() is None

    # Dedicated local background model returns 100K cap on background slot only.
    model_keys.save_background(
        database,
        "model-server",
        "qwen3:8b",
        SecretStr(""),
        now=NOW.timestamp() + 2,
        server=LOCAL_SERVER_256K,
    )
    assert own_bg.local_compaction_cap() == 100_000
    assert own_primary.local_compaction_cap() is None

    # Dedicated local subagent provider returns 100K cap on subagent slot only.
    model_keys.save_subagent_provider(
        database,
        model_keys.SubagentProviderSpec(
            provider="model-server",
            model="qwen3:14b",
            key=SecretStr(""),
            server=LOCAL_SERVER_256K,
        ),
        now=NOW.timestamp() + 3,
    )
    assert own_sub.local_compaction_cap() == 100_000
    assert own_primary.local_compaction_cap() is None

    # Working local server still routes to the local server even when Atlas can stand in, until
    # refused or removed (when Atlas's cloud key takes over).
    saved_at = NOW.timestamp() + 4
    model_keys.save(
        database,
        "model-server",
        "qwen3:32b",
        SecretStr(""),
        now=saved_at,
        server=LOCAL_SERVER_256K,
    )
    model_keys.remember_plan(database, "atlas-key")
    standing_in = OwnModel(database, "dana", clock, atlas_key=True, slot="primary")
    assert standing_in.local_compaction_cap() == 100_000
    model_keys.refused(database, "401", now=saved_at + 1, saved_at=saved_at)
    assert standing_in.local_compaction_cap() is None


class _CappedTransport:
    model = "qwen3:32b"

    def __init__(self, usable: int, cap: int | None) -> None:
        self._usable = usable
        self._cap = cap

    def usable_tokens(self, _answer: int, _reasoning: int) -> int:
        return self._usable

    def compaction_cap(self) -> int | None:
        return self._cap


class _UncappedTransport:
    model = "gpt-6-luna"

    def __init__(self, usable: int) -> None:
        self._usable = usable

    def usable_tokens(self, _answer: int, _reasoning: int) -> int:
        return self._usable


def _seed_session(connection: sqlite3.Connection, session_id: str) -> None:
    create_session(connection, session_id, source="chat", model="qwen3:32b", now=NOW.timestamp())
    for n in range(3):
        add_message(connection, session_id, Message("user", f"user {n} " + "x" * 200), now=n * 2)
        add_message(
            connection,
            session_id,
            Message("assistant", f"assistant {n} " + "y" * 200),
            now=n * 2 + 1,
        )


def test_compressor_limit_caps_256k_local_server_at_100k_and_leaves_smaller_and_cloud_unchanged(
    database: sqlite3.Connection,
) -> None:
    _seed_session(database, "cap-sess")
    request = ModelRequest(
        "Help.",
        [Message("user", "Hi")],
        "high",
        16_000,
        cache_scope="cap-sess",
        runs_own=False,
    )

    cases: list[tuple[object, ModelRequest | None, int]] = [
        # 256K local server -> capped at 100K (both with request and with request=None).
        (_CappedTransport(230_144, 100_000), request, 100_000),
        (_CappedTransport(230_144, 100_000), None, 100_000),
        # 128K local server -> capacity (99_072) < 100K, unchanged.
        (_CappedTransport(99_072, 100_000), request, 99_072),
        # 96K local server -> capacity (66_304) < 100K, unchanged.
        (_CappedTransport(66_304, 100_000), request, 66_304),
        # Cloud model returning None cap -> threshold (250_000), unchanged.
        (_CappedTransport(968_000, None), request, 250_000),
        # Transport without compaction_cap method -> threshold (250_000), unchanged.
        (_UncappedTransport(968_000), request, 250_000),
    ]

    for transport, req, expected_limit in cases:
        compressor = Compressor(
            database,
            cast(OpenAITransport, transport),
            threshold_tokens=250_000,
            effort="high",
            clock=lambda: NOW,
            rebuild_prompt=lambda _sid: "prompt",
        )
        plan = compressor.plan("cap-sess", overflowed=True, request=req)
        assert plan is not None
        assert plan.limit == expected_limit


def test_real_openai_transport_with_local_model_server_caps_compressor_limit_at_100k(
    database: sqlite3.Connection,
) -> None:
    _seed_session(database, "real-cap-sess")
    request = ModelRequest(
        "Help.",
        [Message("user", "Hi")],
        "high",
        16_000,
        cache_scope="real-cap-sess",
        runs_own=False,
    )
    transport = OpenAITransport(None, model="deepseek-flash", profile="dana", database=database)
    compressor = Compressor(
        database,
        transport,
        threshold_tokens=250_000,
        effort="high",
        clock=lambda: NOW,
        rebuild_prompt=lambda _sid: "prompt",
    )

    # 256K local model-server: capped at 100K.
    model_keys.save(
        database,
        "model-server",
        "qwen3:32b",
        SecretStr(""),
        now=NOW.timestamp(),
        server=LOCAL_SERVER_256K,
    )
    plan_256k = compressor.plan("real-cap-sess", overflowed=True, request=request)
    assert plan_256k is not None
    assert plan_256k.limit == 100_000

    # 128K local model-server: usable_tokens (99_072) < 100K, unchanged.
    model_keys.save(
        database,
        "model-server",
        "qwen3:8b",
        SecretStr(""),
        now=NOW.timestamp() + 1,
        server=ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=False),
    )
    plan_128k = compressor.plan("real-cap-sess", overflowed=True, request=request)
    assert plan_128k is not None
    assert plan_128k.limit == 131_072 - 32_000

    # Cloud model: no local cap, uses full threshold (250K) when capacity allows.
    model_keys.save(
        database,
        "openai",
        "gpt-5",
        SecretStr("sk-test-cloud-key-1234567890"),
        now=NOW.timestamp() + 2,
    )
    plan_cloud = compressor.plan("real-cap-sess", overflowed=True, request=request)
    assert plan_cloud is not None
    assert plan_cloud.limit == 250_000
