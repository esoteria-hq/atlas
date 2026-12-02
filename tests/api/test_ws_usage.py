"""Tokens and cost over /ws: each model call's usage, priced, recorded and summed per run."""

from collections.abc import Iterator
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas import paths
from atlas.api.app import create_app
from atlas.store.db import connect
from atlas.store.usage import Usage as StoredUsage
from atlas.store.usage import model_calls, session_usage
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Usage

NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)


@pytest.fixture
def rpc(fake_openai: FakeOpenAI) -> Iterator[Rpc]:
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=lambda: NOW)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)


def test_message_complete_carries_the_runs_tokens_with_input_split_and_its_cost(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # OpenAI counts cached and cache-write tokens inside input_tokens, reasoning inside output.
    fake_openai.reply(
        "Hello",
        usage=Usage(
            input_tokens=10_000,
            cached_tokens=6_000,
            cache_write_tokens=1_000,
            output_tokens=800,
            reasoning_tokens=300,
        ),
    )

    events = rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    # 3,000 × $0.10/M + 6,000 × $0.01/M + 1,000 × $0.125/M + 800 × $0.50/M
    #   = $0.000300 + $0.000060 + $0.000125 + $0.000400 = $0.000885
    assert events[-1]["payload"]["usage"] == {
        # 10,000 sent - 6,000 read from the cache - 1,000 written to it.
        "input_tokens": 3_000,
        "cached_tokens": 6_000,
        "cache_write_tokens": 1_000,
        "output_tokens": 800,
        "reasoning_tokens": 300,
        "cost_usd": pytest.approx(0.000885),
    }


def test_a_request_over_272k_input_tokens_bills_input_double_and_output_one_and_a_half(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        "Hello",
        usage=Usage(
            input_tokens=300_000,
            cached_tokens=200_000,
            cache_write_tokens=50_000,
            output_tokens=10_000,
            reasoning_tokens=4_000,
        ),
    )

    events = rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    # 300,000 input tokens is over 272K, so input-side rates ×2 and output ×1.5:
    #  50,000 uncached × $0.20/M  = $0.0100
    # 200,000 cached   × $0.02/M  = $0.0040
    #  50,000 written  × $0.25/M  = $0.0125
    #  10,000 output   × $0.75/M  = $0.0075
    #                         total $0.0340
    assert events[-1]["payload"]["usage"]["cost_usd"] == pytest.approx(0.034)


def test_a_request_of_exactly_272k_input_tokens_bills_list_rates(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello", usage=Usage(input_tokens=272_000, output_tokens=1_000))

    events = rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    # 272,000 × $0.10/M + 1,000 × $0.50/M = $0.0272 + $0.0005 = $0.0277
    assert events[-1]["payload"]["usage"]["cost_usd"] == pytest.approx(0.0277)


def test_each_model_call_is_recorded_with_its_task_model_tokens_and_cost(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        "Hello",
        usage=Usage(
            input_tokens=10_000,
            cached_tokens=6_000,
            cache_write_tokens=1_000,
            output_tokens=800,
            reasoning_tokens=300,
        ),
    )
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Hi")

    with closing(connect()) as db:
        [call] = model_calls(db, session_id)
    assert (call.task, call.model, call.at) == ("run", "gpt-6-luna", NOW.timestamp())
    # The same call as the first test: $0.000885.
    assert asdict(call.usage) == {
        "input_tokens": 3_000,
        "cached_tokens": 6_000,
        "cache_write_tokens": 1_000,
        "output_tokens": 800,
        "reasoning_tokens": 300,
        "cost_usd": pytest.approx(0.000885),
    }


def test_the_sessions_counters_add_up_its_calls(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(
        "Hello",
        usage=Usage(
            input_tokens=10_000,
            cached_tokens=6_000,
            cache_write_tokens=1_000,
            output_tokens=800,
            reasoning_tokens=300,
        ),
    )
    fake_openai.reply(
        "Acme renews in March.",
        usage=Usage(
            input_tokens=20_000, cached_tokens=16_000, output_tokens=400, reasoning_tokens=100
        ),
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")

    rpc.submit(session_id, "And Acme?")

    with closing(connect()) as db:
        totals = session_usage(db, session_id)
    # First call $0.000885 (as above). Second: 4,000 uncached × $0.10/M + 16,000 cached ×
    # $0.01/M + 400 output × $0.50/M = $0.000400 + $0.000160 + $0.000200 = $0.000760.
    assert asdict(totals) == {
        "input_tokens": 7_000,
        "cached_tokens": 22_000,
        "cache_write_tokens": 1_000,
        "output_tokens": 1_200,
        "reasoning_tokens": 400,
        "cost_usd": pytest.approx(0.001645),
    }


def test_a_failed_call_reports_no_usage_and_records_none(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.fail(500)
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Hi")

    assert events[-1]["payload"]["usage"] == {
        "input_tokens": 0,
        "cached_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
        "cost_usd": 0.0,
    }
    with closing(connect()) as db:
        assert model_calls(db, session_id) == []
        assert session_usage(db, session_id) == StoredUsage()


def test_a_model_without_a_list_price_stops_the_engine_from_starting(
    fake_openai: FakeOpenAI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    models = tmp_path / "models.yaml"
    models.write_text(
        "llm:\n  model: gpt-7-sol\n  apis:\n    gpt-7-sol: openai\n  effort:\n"
        "    run: high\n    compression_summary: high\n    memory_upkeep: high\n    title: none\n"
        "    rolodex: low\n    llm_wiki: low\n    vision: medium\n  compress_at_tokens: 250000\n"
    )
    monkeypatch.setattr(paths, "models_file", lambda: models)

    with pytest.raises(ValueError, match="No list price for model 'gpt-7-sol'"):
        create_app(openai=fake_openai.client())


def test_the_rollback_model_starts_and_is_billed_at_its_own_rates(
    fake_openai: FakeOpenAI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    models = tmp_path / "models.yaml"
    models.write_text(
        "llm:\n  model: gpt-5.6-luna\n  apis:\n    gpt-5.6-luna: openai\n  effort:\n"
        "    run: high\n    compression_summary: high\n    memory_upkeep: high\n    title: none\n"
        "    rolodex: low\n    llm_wiki: low\n    vision: medium\n  compress_at_tokens: 250000\n"
        "stt:\n  provider: deepgram\n  model: nova-3\n"
    )
    monkeypatch.setattr(paths, "models_file", lambda: models)
    fake_openai.reply(
        "Hello",
        usage=Usage(
            input_tokens=10_000, cached_tokens=6_000, cache_write_tokens=1_000, output_tokens=800
        ),
    )

    with (
        rep_client(create_app(openai=fake_openai.client(), clock=lambda: NOW)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        events = rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    # 3,000 × $0.20/M + 6,000 × $0.02/M + 1,000 × $0.25/M + 800 × $1.20/M
    #   = $0.000600 + $0.000120 + $0.000250 + $0.000960 = $0.001930
    assert events[-1]["payload"]["usage"]["cost_usd"] == pytest.approx(0.001930)
