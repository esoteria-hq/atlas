"""Launch-4 connector fixes: loopback DCR redirect normalization, public /oauth/client.json,
ConnectionView.connected_at on same-account re-auth, and stdio MCP reconnect env preservation."""

import sys
import textwrap
from pathlib import Path

from atlas.connections.custom_mcp import load_stdio_env
from atlas.store import custom_mcp
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock


def _write_stdio_mcp_script(path: Path) -> None:
    path.write_text(
        textwrap.dedent(
            """\
            import json, os, sys
            for line in sys.stdin:
                msg = json.loads(line)
                method = msg.get("method")
                if method == "initialize":
                    out = {"jsonrpc": "2.0", "id": msg["id"], "result": {"capabilities": {}}}
                elif method == "tools/list":
                    if os.environ.get("API_TOKEN") != "secret-123":
                        out = {
                            "jsonrpc": "2.0",
                            "id": msg["id"],
                            "error": {"code": -32000, "message": "missing secret"},
                        }
                    else:
                        out = {
                            "jsonrpc": "2.0",
                            "id": msg["id"],
                            "result": {
                                "tools": [
                                    {
                                        "name": "ping",
                                        "description": "Ping tool",
                                        "inputSchema": {"type": "object", "properties": {}},
                                    }
                                ]
                            },
                        }
                else:
                    continue
                sys.stdout.write(json.dumps(out) + "\\n")
                sys.stdout.flush()
            """
        ),
        encoding="utf-8",
    )


def test_stdio_mcp_reconnect_preserves_saved_env_secrets_when_blank(
    rpc: Rpc, clock: MovableClock, tmp_path: Path
) -> None:
    script_dir = tmp_path / "my tools"
    script_dir.mkdir()
    script = script_dir / "echo server.py"
    _write_stdio_mcp_script(script)

    started = rpc.call(
        "mcp.start",
        {
            "name": "Local Echo",
            "transport": "stdio",
            "auth": "anonymous",
            "command": sys.executable,
            "args": [str(script)],
            "env": {"API_TOKEN": "secret-123"},
        },
    )
    assert started["ready"] is True
    connected = rpc.call(
        "mcp.connect",
        {"attempt_id": started["attempt_id"], "selected_tools": ["ping"]},
    )
    connection_id = connected["connection"]["id"]

    # Reconnect with empty env: engine keeps sealed API_TOKEN instead of wiping it.
    restarted = rpc.call(
        "mcp.start",
        {
            "name": "Local Echo",
            "transport": "stdio",
            "auth": "anonymous",
            "command": sys.executable,
            "args": [str(script)],
            "env": {},
            "connection_id": connection_id,
        },
    )
    assert restarted["ready"] is True
    reconnected = rpc.call(
        "mcp.connect",
        {"attempt_id": restarted["attempt_id"], "selected_tools": ["ping"]},
    )
    assert reconnected["connection"]["env_keys"] == ["API_TOKEN"]
    db = connect()
    try:
        saved = custom_mcp.get(db, connection_id)
        assert load_stdio_env(saved) == {"API_TOKEN": "secret-123"}
    finally:
        db.close()


def test_self_hosted_n8n_allows_localhost_and_lan_but_blocks_metadata() -> None:
    import pytest

    from atlas.apps import app_named
    from atlas.integrations.mcp_apps import AddressRefused, own_address

    n8n = app_named("n8n")
    assert n8n is not None
    assert own_address(n8n, "http://localhost:5678") == "http://localhost:5678"
    assert (
        own_address(n8n, "http://192.168.1.20:5678/mcp-server/http") == "http://192.168.1.20:5678"
    )
    with pytest.raises(AddressRefused):
        own_address(n8n, "http://169.254.169.254")
    with pytest.raises(AddressRefused):
        own_address(n8n, "http://user:pass@localhost:5678")
