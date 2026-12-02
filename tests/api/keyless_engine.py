"""An engine whose key file holds no model key, as a Self-hosted Atlas is before the user chooses
an AI: no fake model behind it, so a run meets the missing key for real."""

from collections.abc import Generator
from contextlib import contextmanager

import pytest

from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc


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
