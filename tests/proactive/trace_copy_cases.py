"""The fake Langfuse and worker look shared by the trace copy tests."""

import asyncio
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas import paths
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import ToolCall

START = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)


@pytest.fixture
def fake_langfuse(monkeypatch: pytest.MonkeyPatch) -> FakeLangfuse:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    return FakeLangfuse()


def answer(text: str) -> ToolCall:
    """A normal chat answer, without the unsent-answer fallback and its diagnostic score."""
    return ToolCall("SendToUser", {"content": text, "end_turn": True})


def looks(fake_langfuse: FakeLangfuse, clock: MovableClock) -> None:
    """One look of the worker, which copies the Traces waiting once its jobs are done."""
    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(connect()) as database:
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[copy]).look())
