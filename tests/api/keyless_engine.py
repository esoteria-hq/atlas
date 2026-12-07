"""An engine whose key file holds no model key, as a Self-hosted Atlas is before the user chooses
an AI: no fake model behind it, so a run meets the missing key for real."""

import time
from collections.abc import Generator
from contextlib import contextmanager

import pytest

from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.waits import HANG_GUARD


@contextmanager
def keyless_engine(monkeypatch: pytest.MonkeyPatch, plan: str | None = None) -> Generator[Rpc]:
    """The engine's socket, reached as the gateway names `plan` (None: no gateway, as on a
    Self-hosted Atlas)."""
    from atlas.api.app import create_app

    for name in ("OPENAI_API_KEY", "MOONSHOT_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    headers = {"x-atlas-plan": plan} if plan else {}
    with rep_client(create_app()) as engine, engine.websocket_connect("/ws", headers=headers) as ws:
        yield Rpc(ws)


def went_on(rpc: Rpc, task_id: str) -> str:
    """The task's status once it no longer waits, is ready or runs; "waiting" if it never did."""
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        status = rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"]
        if status not in {"waiting", "ready", "running"}:
            return status
        time.sleep(0.02)
    return "waiting"
