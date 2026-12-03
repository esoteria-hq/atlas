"""The engine copies this profile's Traces to the user's own Langfuse itself, no other process
needed: switched on with `atlas langfuse set`, a chat's run arrives there within a copy; switched
off with `atlas langfuse off`, the next chat's stays in the profile. The engine takes up either
as it runs, with no restart."""

import io
from contextlib import closing
from typing import Any

import pytest

from atlas import paths
from atlas.cli import main
from atlas.proactive import trace_copy
from atlas.store import runs
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import quiet_for, until


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"trace_copy"}}


@pytest.fixture(autouse=True)
def fake_langfuse(monkeypatch: pytest.MonkeyPatch) -> FakeLangfuse:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    fake = FakeLangfuse()
    monkeypatch.setattr(trace_copy, "_client", fake.client)
    monkeypatch.setattr(trace_copy, "EVERY", 0.05)
    return fake


def _langfuse(monkeypatch: pytest.MonkeyPatch, *argv: str, keys: str = "") -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(keys))
    main(["langfuse", *argv])


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, text: str) -> str:
    """The id of the run a new chat's message makes."""
    fake_openai.reply(ToolCall("SendToUser", {"content": "Noted.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, text)
    with closing(connect()) as database:
        [run] = [run for run in runs.recent(database) if run.session_id == session]
    return run.id


def test_a_chats_trace_reaches_the_users_langfuse_until_it_is_switched_off(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_langfuse: FakeLangfuse,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _langfuse(monkeypatch, "set", ADDRESS, keys=f"{PUBLIC_KEY}\n{SECRET_KEY}\n")

    copied = _chat(fake_openai, rpc, "I cover the Nordics")

    until(lambda: copied in fake_langfuse.traces())
    assert fake_langfuse.unauthorized == 0

    _langfuse(monkeypatch, "off")
    kept = _chat(fake_openai, rpc, "And the Baltics")

    assert quiet_for(1.0, lambda: kept in fake_langfuse.traces())
    assert "LANGFUSE" not in paths.key_file().read_text()
