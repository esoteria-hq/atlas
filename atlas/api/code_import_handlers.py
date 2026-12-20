"""WebSocket handlers for Claude Code and Codex import (`code_import.scan`, `code_import.apply`)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from atlas.api.code_importer import (
    apply_scanned_import,
    read_existing_state,
    scan_disk_sources,
)
from atlas.api.contracts.code_import import (
    CodeImportApplyParams,
    CodeImportApplyResult,
    CodeImportScanParams,
    CodeImportScanResult,
)
from atlas.api.method_answers import rpc

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def scan(connection: RpcConnection, params: CodeImportScanParams) -> CodeImportScanResult:
    """Scan local Claude Code and Codex files for importable MCP servers, skills, and chats."""
    existing = read_existing_state(connection.database)
    snapshot = await asyncio.to_thread(
        scan_disk_sources,
        existing,
        workspace_root=params.workspace_root,
        source=params.source,
    )
    return snapshot.to_result()


async def apply(connection: RpcConnection, params: CodeImportApplyParams) -> CodeImportApplyResult:
    """Import selected MCP servers, skills, and recent chats into Atlas idempotently."""
    existing = read_existing_state(connection.database)
    snapshot = await asyncio.to_thread(
        scan_disk_sources,
        existing,
        workspace_root=params.workspace_root,
        source=params.source,
    )
    return apply_scanned_import(
        connection.database,
        snapshot,
        params,
        now=connection.now(),
    )


CODE_IMPORT_ANSWERS = (
    rpc(
        "code_import.scan",
        scan,
        (
            "Scan local Claude Code and Codex configurations for importable MCP servers,"
            " skills, and recent chats."
        ),
    ),
    rpc(
        "code_import.apply",
        apply,
        (
            "Import selected MCP servers, skills, and recent chats from Claude Code or Codex"
            " into Atlas."
        ),
    ),
)
