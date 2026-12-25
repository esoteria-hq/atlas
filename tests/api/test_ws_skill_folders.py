"""WebSocket RPC tests for personal skill folders, conflict checks, history, and rollback."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from atlas.tools import skills as skill_tools

_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def _b64(content: str | bytes) -> str:
    raw = content.encode("utf-8") if isinstance(content, str) else content
    return base64.b64encode(raw).decode("ascii")


def test_ws_skill_folder_edit_stale_conflict_and_rollback(rpc: Any, isolated_home: Path) -> None:
    skill_md = (
        "---\nname: sales-follow-up\ndescription: Draft sales follow-ups.\n---\n\n"
        "1. Read references/rubric.md.\n"
    )
    imported = rpc.call("skill.import", {"files": {"SKILL.md": _b64(skill_md)}})
    skill_id = imported["id"]
    assert skill_id == "personal:sales-follow-up"

    added = rpc.call(
        "skill.file_write",
        {
            "id": skill_id,
            "file_path": "references/rubric.md",
            "content": "# Rubric\n\nSend within 2 hours.\n",
            "opened_sha256": None,
            "summary": "Added follow-up rubric",
        },
    )["outcome"]
    assert added["status"] == "saved"
    rubric_sha = added["sha256"]

    listed = rpc.call("skill.list", {})
    mine = next(s for s in listed["skills"] if s["id"] == skill_id)
    assert mine["file_count"] == 2

    added_png = rpc.call(
        "skill.file_write",
        {
            "id": skill_id,
            "file_path": "assets/chart.png",
            "content_base64": _b64(_PNG_1X1),
            "opened_sha256": None,
        },
    )["outcome"]
    assert added_png["status"] == "saved"

    read_png = rpc.call("skill.file_read", {"id": skill_id, "file_path": "assets/chart.png"})
    assert read_png["editable"] is False
    assert read_png["content"] is None
    assert len(read_png["files"]) == 3

    updated = rpc.call(
        "skill.file_write",
        {
            "id": skill_id,
            "file_path": "references/rubric.md",
            "content": "# Rubric\n\nSend within 1 hour.\n",
            "opened_sha256": rubric_sha,
            "summary": "Tightened cadence to 1 hour",
        },
    )["outcome"]
    assert updated["status"] == "saved"

    stale = rpc.call(
        "skill.file_write",
        {
            "id": skill_id,
            "file_path": "references/rubric.md",
            "content": "# Rubric\n\nStale edit.\n",
            "opened_sha256": rubric_sha,
        },
    )["outcome"]
    assert stale["status"] == "stale"
    assert stale["sha256"] == updated["sha256"]

    hist = rpc.call("skill.history", {"id": skill_id})
    assert hist["revisions"][0]["line"] == "Tightened cadence to 1 hour"
    assert hist["revisions"][0]["restorable"] is True

    rolled = rpc.call(
        "skill.rollback",
        {"id": skill_id, "revision_id": hist["revisions"][0]["id"]},
    )
    assert "references/rubric.md" in rolled["restored_paths"]

    after = rpc.call("skill.file_read", {"id": skill_id, "file_path": "references/rubric.md"})
    assert "Send within 2 hours." in after["content"]

    deleted = rpc.call(
        "skill.file_delete",
        {"id": skill_id, "file_path": "assets/chart.png", "opened_sha256": added_png["sha256"]},
    )["outcome"]
    assert deleted["status"] == "saved"
    assert len(rpc.call("skill.file_read", {"id": skill_id})["files"]) == 2


def test_skill_tool_reads_supporting_text_and_handles_binary_without_computer(
    isolated_home: Path,
    monkeypatch: Any,
) -> None:
    import asyncio
    from types import SimpleNamespace

    skill_md = "---\nname: asset-skill\ndescription: Skill with assets.\n---\n\nUse files.\n"
    skill_id = rpc_install_personal(skill_md)

    ctx: Any = SimpleNamespace(
        catalog=SimpleNamespace(offered=frozenset(), skill_roots=[]),
        run=SimpleNamespace(subagent=False, round=False),
    )

    async def _noop_refresh(_: Any) -> None:
        return None

    monkeypatch.setattr(skill_tools.skill_sources, "refresh", _noop_refresh)

    text_raw = asyncio.run(
        skill_tools.view({"name": skill_id, "file_path": "references/notes.md"}, ctx)
    )
    assert "Keep answers crisp." in text_raw

    bin_raw = asyncio.run(
        skill_tools.view({"name": skill_id, "file_path": "assets/chart.png"}, ctx)
    )
    assert '"binary": true' in bin_raw
    assert "cannot be displayed as plain text" in bin_raw


def rpc_install_personal(skill_md: str) -> str:
    from atlas.skills import management

    return management.install(
        {
            "SKILL.md": _b64(skill_md),
            "references/notes.md": _b64("Keep answers crisp."),
            "assets/chart.png": _b64(_PNG_1X1),
        }
    )
