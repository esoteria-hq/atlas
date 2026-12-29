"""Real-process cold-start end-to-end boot, auth, settings, and live WebSocket chat."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import httpx
import pytest
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect as ws_connect

from tests.api.cold_start_helpers import (
    Json,
    free_port,
    live_engine,
    live_ws,
    loopback_model_server,
    setup_profile,
)
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.no_database


def test_cold_boot_enforces_auth_serves_settings_and_streams_first_chat(tmp_path: Path) -> None:
    home = tmp_path / "fresh-home"
    port = free_port()
    token = setup_profile(home, port)
    fake_openai = FakeOpenAI(side_calls=is_side_call)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Cold-start chat works.", "end_turn": True})
    )

    assert not (home / "atlas.db").exists()
    with (
        loopback_model_server(fake_openai) as model_url,
        live_engine(home, port, token),
    ):
        assert (home / "atlas.db").is_file()

        unauth = httpx.get(f"http://127.0.0.1:{port}/health", timeout=HANG_GUARD)
        assert unauth.status_code == 401

        with (
            pytest.raises(InvalidStatus),
            ws_connect(f"ws://127.0.0.1:{port}/ws", open_timeout=HANG_GUARD),
        ):
            pass

        health = httpx.get(
            f"http://127.0.0.1:{port}/health",
            headers={"Authorization": f"Bearer {token}"},
            timeout=HANG_GUARD,
        )
        assert health.status_code == 200
        body = cast(Json, health.json())
        assert body["ok"] is True
        loops = cast(list[Json], body["loops"])
        assert len(loops) > 0
        unhealthy = [
            loop
            for loop in loops
            if loop.get("state") != "running"
            or loop.get("failure") is not None
            or loop.get("restarts") != 0
        ]
        assert unhealthy == []

        with live_ws(port, token) as ws:
            search_before = ws.call("web_search.get")
            assert search_before["picked"] is None
            assert any(p["id"] == "free" for p in cast(list[Json], search_before["providers"]))
            assert ws.call("web_search.choose", {"provider": "free"})["picked"] == "free"
            assert ws.call("mcp.list")["connections"] == []
            assert len(cast(list[Json], ws.call("mcp.catalog")["presets"])) > 0

            saved_model = ws.call(
                "model_key.save",
                {"provider": "model-server", "model": "qwen3:4b", "address": model_url},
            )
            assert saved_model["use"] == "own-key"
            assert saved_model["model"] == "qwen3:4b"

            session_id = str(ws.call("session.create")["session_id"])
            submitted = ws.call(
                "prompt.submit",
                {"session_id": session_id, "text": "Hello from cold start"},
            )
            assert submitted["status"] in {"streaming", "queued"}

            ws.wait_for_event(
                lambda event: (
                    event.get("type") == "message.complete"
                    and event.get("session_id") == session_id
                )
            )
            history = ws.call("session.history", {"session_id": session_id})
            messages = cast(list[Json], history["messages"])
            assert [msg["role"] for msg in messages] == ["rep", "atlas"], (messages, ws.events)
            atlas_parts = cast(list[Json], messages[1]["parts"])
            shown = [part["content"] for part in atlas_parts if part.get("kind") == "message"]
            assert shown == ["Cold-start chat works."]
