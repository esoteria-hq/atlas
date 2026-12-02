"""A side call the API makes outside any run or job (a page suggestion, a write-up's parts, an
offer reply) reaches Esoteria's Langfuse as a trace of its own, named for its kind, the profile as
its user; one still going waits, one the engine was killed during goes once settled; Forget
everything deletes its copy, and Langfuse's copy and the profile's call go after 90 days."""

import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import paths
from atlas.harness import side_calls
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store import trace_outbox, traces
from atlas.store.db import connect
from atlas.store.sessions import Message
from atlas.store.usage import Usage
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


@pytest.fixture
def fake_langfuse(monkeypatch: pytest.MonkeyPatch) -> FakeLangfuse:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    return FakeLangfuse()


def side_call(fake_openai: FakeOpenAI, said: str = "Suggest a page for Acme") -> float:
    """One side call as the API makes it: through its transport, outside any run, its usage
    recorded under its kind. Returns when it was made."""
    fake_openai.reply("Acme's renewal page.")

    async def ask() -> None:
        with closing(connect()) as database:
            transport = OpenAITransport(
                fake_openai.client(), model="gpt-6-luna", profile="dana", database=database
            )
            asking = side_calls.Asking(transport, "low", database, datetime.now(UTC).timestamp())
            request = ModelRequest(
                "Suggest a page.", [Message("user", said)], "low", 100, cache_scope="pages"
            )
            await side_calls.ask(asking, request, "rolodex")

    asyncio.run(ask())
    with closing(connect()) as database:
        [call] = traces.side_calls(database, limit=1)
    return call.started_at


def _looks(fake_langfuse: FakeLangfuse, clock: MovableClock) -> None:
    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(connect()) as database:
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[copy]).look())


def _attributes(span: Json) -> Json:
    return {each["key"]: next(iter(each["value"].values())) for each in span["attributes"]}


def _at(seconds: float) -> MovableClock:
    return MovableClock(datetime.fromtimestamp(seconds, UTC))


def test_a_side_call_arrives_as_a_trace_of_its_own_named_for_its_kind(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    made = side_call(fake_openai)
    side_call(fake_openai, "Suggest a page for Globex")

    _looks(fake_langfuse, _at(made))

    found = fake_langfuse.traces()
    assert len(found) == 2
    for spans in found.values():
        every = [_attributes(span) for span in spans]
        assert {said["langfuse.user.id"] for said in every} == {"dana"}
        assert {said["langfuse.trace.name"] for said in every} == {"rolodex"}
        assert sorted(said["langfuse.observation.type"] for said in every) == [
            "generation",
            "span",
        ]
    assert any("Suggest a page for Globex" in str(spans) for spans in found.values())
    # Sent once: the next look finds nothing new.
    _looks(fake_langfuse, _at(made))
    assert len(fake_langfuse.exports) == 2
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 0


def test_a_side_call_still_going_waits_and_one_cut_by_a_restart_goes(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    with closing(connect()) as database:
        begun = traces.begin(database, {"input": []}, model="gpt-6-luna", now=1_790_000_000.0)
        assert begun is not None
    clock = _at(1_790_000_100.0)

    _looks(fake_langfuse, clock)
    assert fake_langfuse.exports == []

    # The engine was killed during it: its next start settles it cut.
    with closing(connect()) as database:
        traces.settle_interrupted(database)
    _looks(fake_langfuse, clock)

    [spans] = fake_langfuse.traces().values()
    statuses = [_attributes(span).get("langfuse.observation.metadata.status") for span in spans]
    assert "cut" in statuses


def test_forgetting_everything_deletes_a_side_calls_copy(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    made = side_call(fake_openai)
    _looks(fake_langfuse, _at(made))
    [trace_id] = fake_langfuse.traces()
    with closing(connect()) as database:
        traces.forget_all(database, profile="dana", now=made)

    _looks(fake_langfuse, _at(made))

    assert fake_langfuse.deleted == [trace_id]


def test_a_side_calls_copy_and_the_call_itself_go_after_90_days(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    made = side_call(fake_openai)
    _looks(fake_langfuse, _at(made))
    [trace_id] = fake_langfuse.traces()

    _looks(fake_langfuse, _at(made + 89 * 86400))
    assert fake_langfuse.deleted == []
    _looks(fake_langfuse, _at(made + 91 * 86400))

    assert fake_langfuse.deleted == [trace_id]
    with closing(connect()) as database:
        assert traces.side_calls(database) == []


def test_a_side_call_an_admin_discards_is_never_sent_again(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    made = side_call(fake_openai)
    fake_langfuse.refuse_next = 1
    _looks(fake_langfuse, _at(made))
    with closing(connect()) as database:
        assert len(trace_outbox.refused(database)) == 1
        assert trace_outbox.discard(database) == 1

    _looks(fake_langfuse, _at(made + 300))

    assert fake_langfuse.exports == []
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 0


def _recorded(said: str, *, started: float, ended: float, coding_job_id: str | None = None) -> None:
    """A side call made at `started` and answered at `ended`, its caller never naming its kind."""
    with closing(connect()) as database:
        begun = traces.begin(
            database,
            {"input": [{"role": "user", "content": said}]},
            model="gpt-6-luna",
            now=started,
            coding_job_id=coding_job_id,
        )
        traces.ended(
            begun,
            status="answered",
            output=traces.Output("Done."),
            usage=Usage(),
            first_token_at=None,
            now=ended,
        )


def _generations(export: Json) -> list[str]:
    spans = export["resourceSpans"][0]["scopeSpans"][0]["spans"]
    return [json.dumps(span) for span in spans if span.get("parentSpanId")]


START = 1_790_000_000.0


def test_a_thousand_side_calls_langfuse_refused_hold_up_no_newer_one(
    fake_langfuse: FakeLangfuse,
) -> None:
    for n in range(1000):
        _recorded(f"Old call {n}", started=START + n, ended=START + n + 1)
    with closing(connect()) as database:
        assert trace_outbox.queue_side_calls(database, now=START + 2000) == 1000
        for waiting in trace_outbox.due(database, now=START + 2000, limit=1000):
            trace_outbox.refuse(database, waiting, "Langfuse answered 400: bad", now=START + 2000)
    _recorded("The newest call", started=START + 3000, ended=START + 3001)

    _looks(fake_langfuse, _at(START + 3100))

    [spans] = fake_langfuse.traces().values()
    assert "The newest call" in json.dumps(spans)


def test_a_coding_jobs_call_answered_moments_ago_waits_for_its_kind(
    fake_langfuse: FakeLangfuse,
) -> None:
    _recorded("Find the bug", started=START, ended=START + 1, coding_job_id="job-1")
    _recorded("Fix it", started=START + 200, ended=START + 201, coding_job_id="job-1")

    _looks(fake_langfuse, _at(START + 230))
    _looks(fake_langfuse, _at(START + 400))

    first, second = fake_langfuse.exports
    [found] = _generations(first)
    assert "Find the bug" in found
    [fixed] = _generations(second)
    assert "Fix it" in fixed


def test_discarding_a_coding_jobs_refused_calls_gives_up_on_those_alone(
    fake_langfuse: FakeLangfuse,
) -> None:
    _recorded("Find the bug", started=START, ended=START + 1, coding_job_id="job-1")
    fake_langfuse.refuse_next = 1
    _looks(fake_langfuse, _at(START + 100))
    # Made after Langfuse refused the export that carried the first.
    _recorded("Fix it", started=START + 200, ended=START + 201, coding_job_id="job-1")
    with closing(connect()) as database:
        assert trace_outbox.discard(database) == 1

    _looks(fake_langfuse, _at(START + 400))
    _looks(fake_langfuse, _at(START + 500))

    [export] = fake_langfuse.exports
    [fixed] = _generations(export)
    assert "Fix it" in fixed and "Find the bug" not in json.dumps(export)
