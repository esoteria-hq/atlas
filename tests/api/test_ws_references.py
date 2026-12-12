"""Durable user references over /ws, tools, prompt topic index, mid-session task notes, and
Forget everything."""

import asyncio
import base64
import json
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from atlas import paths
from atlas.harness import chat_instructions, compose_instructions, slim_chat_prompt
from atlas.harness.chat_instructions import ChatFacts, chat_facts, references_block, references_now
from atlas.harness.prompt import build_system_prompt
from atlas.harness.task_note import task_note
from atlas.store import references
from atlas.store.db import connect
from atlas.store.forget_everything import forget_everything
from atlas.store.references import NewReference
from atlas.store.sessions import Message, StoredNote
from atlas.tools.references import read_references, update_reference
from atlas.tools.registry import capability_names, kind_tools
from tests.api.rpc import Rpc, RpcError
from tests.harness.run_kinds import kind

STARTED = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)


class _StubStopping:
    async def forget_session(self, session_id: str) -> None:
        return None

    async def delete_routine(self, routine_id: str) -> None:
        return None


@dataclass
class _StubContext:
    database: Any
    memory_writes: str
    clock: Callable[[], datetime]


def _context(
    database: Any,
    *,
    memory_writes: str = "full",
) -> Any:
    return _StubContext(database=database, memory_writes=memory_writes, clock=lambda: STARTED)


def test_ws_references_lifecycle_for_link_text_and_files(rpc: Rpc, isolated_home: Path) -> None:
    assert rpc.call("references.list") == {"references": []}

    with pytest.raises(RpcError) as bad_url:
        rpc.call(
            "references.add",
            {"kind": "link", "title": "Bad", "url": "javascript:alert(1)"},
        )
    assert "http://" in bad_url.value.message

    added_link = rpc.call(
        "references.add",
        {
            "kind": "link",
            "title": "Pricing Handbook",
            "url": "https://example.com/pricing",
            "note": "Check before quoting enterprise tiers.",
            "topics": ["pricing", "enterprise"],
        },
    )["reference"]
    assert added_link["kind"] == "link"
    assert added_link["url"] == "https://example.com/pricing"
    assert added_link["topics"] == ["pricing", "enterprise"]

    added_text = rpc.call(
        "references.add",
        {
            "kind": "text",
            "title": "Escalation Contacts",
            "text": "Primary: oncall@example.com\nBackup: +1-555-0100",
            "note": "Use during outages.",
            "topics": ["support"],
        },
    )["reference"]
    read_text = rpc.call("references.read", {"id": added_text["id"]})
    assert read_text["content"] == "Primary: oncall@example.com\nBackup: +1-555-0100"
    assert read_text["is_binary"] is False

    utf8_payload = base64.b64encode(b"Tier A: $100\nTier B: $250\n").decode("ascii")
    added_file = rpc.call(
        "references.add",
        {
            "kind": "file",
            "title": "Rate Sheet",
            "file_name": "../../rates.csv",
            "file_base64": utf8_payload,
            "topics": ["pricing"],
        },
    )["reference"]
    assert added_file["file_name"] == "rates.csv"
    assert added_file["bytes"] == len(b"Tier A: $100\nTier B: $250\n")

    refs_dir = paths.references_dir(isolated_home)
    assert stat.S_IMODE(os.stat(refs_dir).st_mode) == 0o700
    stored_files = list(refs_dir.iterdir())
    assert len(stored_files) == 1
    assert stat.S_IMODE(os.stat(stored_files[0]).st_mode) == 0o600
    assert stored_files[0].parent == refs_dir

    read_file = rpc.call("references.read", {"id": added_file["id"]})
    assert read_file["content"] == "Tier A: $100\nTier B: $250\n"
    assert read_file["is_binary"] is False

    binary_payload = base64.b64encode(b"\x89PNG\r\n\x1a\n\x00\x00").decode("ascii")
    added_bin = rpc.call(
        "references.add",
        {
            "kind": "file",
            "title": "Logo Mark",
            "file_name": "logo.png",
            "file_base64": binary_payload,
        },
    )["reference"]
    read_bin = rpc.call("references.read", {"id": added_bin["id"]})
    assert read_bin["content"] is None
    assert read_bin["is_binary"] is True

    listed = rpc.call("references.list")["references"]
    assert len(listed) == 4

    removed = rpc.call("references.remove", {"id": added_file["id"]})
    assert removed == {"removed": True}
    assert not stored_files[0].exists()
    assert len(rpc.call("references.list")["references"]) == 3


def test_tools_read_update_and_enforce_write_guard(isolated_home: Path) -> None:
    database = connect()
    try:
        unattended = _context(database, memory_writes="heard")
        refused = json.loads(
            update_reference(
                {
                    "action": "add",
                    "kind": "link",
                    "title": "Blocked",
                    "url": "https://example.com",
                },
                unattended,
            )
        )
        assert refused["success"] is False
        assert "only when the user asks directly" in refused["error"]

        user_ctx = _context(database, memory_writes="full")
        added = json.loads(
            update_reference(
                {
                    "action": "add",
                    "kind": "text",
                    "title": "Security FAQ",
                    "text": "SOC 2 Type II renewed annually.",
                    "note": "Standard customer answers.",
                    "topics": ["security", "compliance"],
                },
                user_ctx,
            )
        )
        assert added["success"] is True
        ref_id = added["reference"]["id"]
        assert [r["id"] for r in added["references"]] == [ref_id]

        sample = isolated_home / "saved" / "brief.txt"
        sample.parent.mkdir(parents=True, exist_ok=True)
        sample.write_text("Quarterly target notes.", encoding="utf-8")
        copied = json.loads(
            update_reference(
                {
                    "action": "add",
                    "kind": "file",
                    "title": "Q4 Brief",
                    "file_path": str(sample),
                    "topics": ["q4"],
                },
                user_ctx,
            )
        )
        assert copied["success"] is True
        assert len(copied["references"]) == 2

        outside = json.loads(
            update_reference(
                {
                    "action": "add",
                    "kind": "file",
                    "title": "Outside",
                    "file_path": "/etc/hosts",
                },
                user_ctx,
            )
        )
        assert outside["success"] is False

        queried = json.loads(read_references({"query": "compliance"}, unattended))
        assert queried["success"] is True
        assert [r["id"] for r in queried["references"]] == [ref_id]

        full = json.loads(read_references({"id": ref_id}, unattended))
        assert full["content"] == "SOC 2 Type II renewed annually."

        removed = json.loads(update_reference({"action": "remove", "id": ref_id}, user_ctx))
        assert removed["success"] is True
        assert [r["id"] for r in removed["references"]] == [copied["reference"]["id"]]
    finally:
        database.close()


def test_prompt_topic_index_empty_and_populated(isolated_home: Path) -> None:
    database = connect()
    try:
        tools, catalog = kind_tools(kind("chat"))
        names = capability_names(tools, catalog)
        empty_facts = chat_facts(database)
        assert empty_facts.reference_topics == ()
        assert references_block(empty_facts.reference_topics) == ""

        frozen_empty = build_system_prompt(
            kind=kind("chat"),
            trigger="chat",
            model="gpt-6-luna",
            started_at=STARTED,
            zone=ZoneInfo("Europe/Berlin"),
            tool_names=names,
            chat_facts=empty_facts,
        )
        assert "<references>" not in frozen_empty
        assert "<references>" not in slim_chat_prompt.build(
            names,
            started_at=STARTED,
            zone=ZoneInfo("Europe/Berlin"),
            memory=(),
            rolodex_index="",
            task_folder=None,
            cloud_computer=False,
            facts=empty_facts,
        )
        assert "<references>" not in compose_instructions.build(
            names,
            model="gpt-6-luna",
            started_at=STARTED,
            zone=ZoneInfo("Europe/Berlin"),
            memory=(),
            rolodex_index="",
            connected=(),
            facts=empty_facts,
        )

        references.add_reference(
            database,
            NewReference(
                kind="link",
                title="API Spec",
                url="https://example.com/api",
                topics=["api", "webhooks"],
            ),
            now=STARTED.timestamp(),
        )
        populated_facts = chat_facts(database)
        assert populated_facts.reference_topics == ("api", "webhooks")

        expected_line = (
            "<references>Saved references cover: api, webhooks. "
            "Use ReadReferences to inspect links, files, or notes on these topics.</references>"
        )
        frozen_with_refs = build_system_prompt(
            kind=kind("chat"),
            trigger="chat",
            model="gpt-6-luna",
            started_at=STARTED,
            zone=ZoneInfo("Europe/Berlin"),
            tool_names=names,
            chat_facts=populated_facts,
        )
        assert expected_line in frozen_with_refs
        assert expected_line in slim_chat_prompt.build(
            names,
            started_at=STARTED,
            zone=ZoneInfo("Europe/Berlin"),
            memory=(),
            rolodex_index="",
            task_folder=None,
            cloud_computer=False,
            facts=populated_facts,
        )
        assert expected_line in compose_instructions.build(
            names,
            model="gpt-6-luna",
            started_at=STARTED,
            zone=ZoneInfo("Europe/Berlin"),
            memory=(),
            rolodex_index="",
            connected=(),
            facts=populated_facts,
        )
        assert references_now(database, frozen_with_refs) == ""
        assert ChatFacts().reference_topics == ()
    finally:
        database.close()


def test_mid_session_task_note_tracks_reference_changes(isolated_home: Path) -> None:
    database = connect()
    try:
        tools, catalog = kind_tools(kind("chat"))
        names = capability_names(tools, catalog)
        frozen_empty = build_system_prompt(
            kind=kind("chat"),
            trigger="chat",
            model="gpt-6-luna",
            started_at=STARTED,
            zone=ZoneInfo("Europe/Berlin"),
            tool_names=names,
            chat_facts=chat_facts(database),
        )
        assert references_now(database, frozen_empty) == ""

        item = references.add_reference(
            database,
            NewReference(
                kind="link",
                title="API Spec",
                url="https://example.com/api",
                topics=["api", "webhooks"],
            ),
            now=STARTED.timestamp(),
        )
        frozen_with_refs = build_system_prompt(
            kind=kind("chat"),
            trigger="chat",
            model="gpt-6-luna",
            started_at=STARTED,
            zone=ZoneInfo("Europe/Berlin"),
            tool_names=names,
            chat_facts=chat_facts(database),
        )
        expected_line = (
            "<references>Saved references cover: api, webhooks. "
            "Use ReadReferences to inspect links, files, or notes on these topics.</references>"
        )
        note_added = task_note(
            database,
            None,
            frozen_prompt=frozen_empty,
            tools=tools,
            history=(),
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=STARTED,
        )
        assert expected_line in note_added.context
        assert "[Saved references changed since this chat began" in note_added.context

        prior_history = [
            Message(
                role="user",
                content="hi",
                notes=(StoredNote(evidence=note_added.evidence_text()),),
            )
        ]
        references.remove_reference(database, item.id)
        note_removed = task_note(
            database,
            None,
            frozen_prompt=frozen_empty,
            tools=tools,
            history=prior_history,
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=STARTED,
        )
        assert "none are saved now" in note_removed.context
        assert chat_instructions.references_now(database, frozen_with_refs) != ""
    finally:
        database.close()


def test_forget_everything_wipes_references_table_and_folder(isolated_home: Path) -> None:
    database = connect()
    try:
        references.add_reference(
            database,
            NewReference(
                kind="file",
                title="Contract",
                file_name="contract.txt",
                file_bytes=b"Confidential terms",
                topics=["legal"],
            ),
            now=STARTED.timestamp(),
        )
        refs_dir = paths.references_dir(isolated_home)
        assert refs_dir.is_dir() and any(refs_dir.iterdir())
        assert len(references.list_references(database)) == 1

        asyncio.run(
            forget_everything(
                database,
                _StubStopping(),
                now=STARTED.timestamp(),
                today=STARTED.date(),
                profile="test",
            )
        )

        assert references.list_references(database) == []
        assert not refs_dir.exists()
    finally:
        database.close()
