"""A call's tokens reach Langfuse in buckets that are never negative: a call recorded with more
reasoning tokens than output tokens (a provider that broke `Usage`'s rule that output holds the
reasoning, or a Gemini call recorded before its thinking was counted as output) goes with its
answer bucket at zero, and a WARNING says the call broke the rule."""

import asyncio
import json
import logging
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import paths
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, Usage
from tests.trace_command_cases import chat

type Json = dict[str, Any]


def test_a_call_with_more_reasoning_than_output_sends_no_negative_bucket_and_says_so(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_langfuse = FakeLangfuse()
    fake_openai.reply("March.", usage=Usage(input_tokens=80, output_tokens=9, reasoning_tokens=900))
    chat(fake_openai, "When does Acme renew?")
    caplog.set_level(logging.WARNING)

    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(connect()) as database:
        clock = MovableClock(datetime(2026, 10, 10, 9, 0, tzinfo=UTC))
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[copy]).look())

    [spans] = fake_langfuse.traces().values()
    generation = next(_attributes(span) for span in spans if span["name"] == "run")
    buckets = json.loads(generation["langfuse.observation.usage_details"])
    assert buckets == {"input": 80, "output_reasoning_tokens": 900}
    [warned] = [
        record.getMessage() for record in caplog.records if "reasoning" in record.getMessage()
    ]
    assert "9 output tokens" in warned and "900 reasoning tokens" in warned


def _attributes(span: Json) -> Json:
    return {each["key"]: next(iter(each["value"].values())) for each in span["attributes"]}
