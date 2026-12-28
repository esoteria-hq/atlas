"""Codex subscription dead-pipe handling when `codex app-server` exits mid-turn."""

import asyncio
from pathlib import Path
from typing import Any

from atlas.harness import codex_app_server
from atlas.harness.codex_turns import NOT_FINISHED
from atlas.store import model_holds
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.fake_codex import MODEL as CODEX_MODEL
from tests.fakes.fake_codex import FakeCodex

type Json = dict[str, Any]


def test_codex_dying_mid_turn_does_not_interrupt_dead_pipe_or_persist_auth_hold(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    sent_methods: list[str] = []

    class DyingServer:
        def __init__(self) -> None:
            self._out: asyncio.Queue[Json | None] = asyncio.Queue()
            self._dead = False

        async def send(self, message: Json) -> None:
            method = str(message.get("method") or "")
            sent_methods.append(method)
            if self._dead:
                raise BrokenPipeError("Codex stdin pipe closed")
            asked = message.get("id")
            match method:
                case "initialize":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {"userAgent": "atlas/0.172.0 (Linux; x86_64)"},
                        }
                    )
                case "initialized":
                    pass
                case "account/read":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {
                                "account": {"type": "chatgpt", "planType": "pro"},
                                "requiresOpenaiAuth": True,
                            },
                        }
                    )
                case "config/read":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {"config": {"mcp_servers": {}, "plugins": {}, "apps": {}}},
                        }
                    )
                case "thread/start":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {"thread": {"id": "thread-1"}, "model": CODEX_MODEL},
                        }
                    )
                case "turn/start":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {"turn": {"id": "turn-1", "status": "inProgress"}},
                        }
                    )
                    self._dead = True
                    self._out.put_nowait(None)
                case _:
                    raise AssertionError(f"unexpected method: {method}")

        async def receive(self) -> Json | None:
            return await self._out.get()

        async def close(self) -> None:
            pass

    async def start_dying(_argv: list[str], _env: dict[str, str], _cwd: Path) -> DyingServer:
        return DyingServer()

    codex_app_server.use_server(start_dying)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    complete = events[-1]["payload"]
    assert "turn/interrupt" not in sent_methods
    assert complete["status"] == "error"
    assert complete["reason"] == "model_busy"
    assert complete["error"] == NOT_FINISHED
    assert "isn't on this computer" not in str(complete["error"])
    with connect() as database:
        assert model_holds.problem(database) is None
