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

import pytest

from atlas import paths
from atlas.store import references
from atlas.store.db import connect
from atlas.store.forget_everything import forget_everything
from atlas.store.references import NewReference
from atlas.tools.references import read_references, update_reference
from tests.api.rpc import Rpc, RpcError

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
