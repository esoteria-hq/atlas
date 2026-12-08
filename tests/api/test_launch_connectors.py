"""Launch-4 connector fixes: loopback DCR redirect normalization, public /oauth/client.json,
ConnectionView.connected_at on same-account re-auth, and stdio MCP reconnect env preservation."""

import sys
import textwrap
from pathlib import Path

from fastapi.testclient import TestClient

from atlas import client_description
from atlas.api.app import create_app
from atlas.api.connections import connection_view
from atlas.api.sign_ins import return_address
from atlas.connections.custom_mcp import load_stdio_env
from atlas.integrations.providers import Providers
from atlas.store import custom_mcp
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI


def test_dcr_return_address_normalizes_loopback_to_localhost() -> None:
    providers = Providers()
    assert (
        return_address(providers, "linear", "http://127.0.0.1:8700").address
        == "http://localhost:8700/oauth/callback"
    )
    assert (
        return_address(providers, "linear", "https://atlas.example.com").address
        == "https://atlas.example.com/oauth/callback"
    )


def test_oauth_client_metadata_is_public_over_https_and_404_over_http(
    fake_openai: FakeOpenAI,
) -> None:
    app = create_app(openai=fake_openai.client(), providers=Providers(FakeGoogle().provider()))
    with TestClient(app) as browser:
        plain = browser.get(client_description.PATH)
        assert plain.status_code == 404

        forwarded = {
            "x-forwarded-host": "atlas.example.com",
            "x-forwarded-proto": "https",
        }
        secured = browser.get(client_description.PATH, headers=forwarded)
        assert secured.status_code == 200
        assert secured.json() == client_description.description("https://atlas.example.com")


def test_connection_view_exposes_updated_connected_at_on_same_account_reconnect() -> None:
    db = connect()
    try:
        first = save_connection(
            db,
            provider="google",
            address="alex@example.com",
            name="Alex",
            scopes=("email",),
            now=1000.0,
        )
        second = save_connection(
            db,
            provider="google",
            address="alex@example.com",
            name="Alex",
            scopes=("email",),
            now=2500.0,
        )
        assert first.id == second.id
        first_view = connection_view(first)
        second_view = connection_view(second)
        assert first_view.connected_at == 1000.0
        assert second_view.connected_at == 2500.0
        assert first_view.model_dump() != second_view.model_dump()
    finally:
        db.close()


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
