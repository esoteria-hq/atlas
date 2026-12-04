"""Copying Traces, as the engine does every few seconds: a finished run's Trace reaches the
user's Langfuse as one trace named for the user and session, with a generation per model call
and a span per tool call; while Langfuse is down, Traces wait and arrive later in order; with
no Langfuse configured nothing is sent."""

import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas import __version__, paths
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store import jobs, run_marks, runs, trace_outbox, traces
from atlas.store.db import connect
from atlas.store.sessions import Message, delete_session
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, ToolCall, Usage
from tests.trace_command_cases import chat

type Json = dict[str, Any]

START = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)


@pytest.fixture
def fake_langfuse(monkeypatch: pytest.MonkeyPatch) -> FakeLangfuse:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    return FakeLangfuse()


def _answer(text: str) -> ToolCall:
    """A normal chat answer, without the unsent-answer fallback and its diagnostic score."""
    return ToolCall("SendToUser", {"content": text, "end_turn": True})


def _looks(fake_langfuse: FakeLangfuse, clock: MovableClock) -> None:
    """One look of the worker, which copies the Traces waiting once its jobs are done."""
    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(connect()) as database:
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[copy]).look())


def _attributes(span: Json) -> Json:
    return {each["key"]: next(iter(each["value"].values())) for each in span["attributes"]}


def test_a_finished_runs_trace_arrives_named_for_the_rep_and_session(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    fake_openai.reply(ToolCall("UpdateMemory", remember, call_id="call-1"))
    fake_openai.reply("Saved.")
    session_id = chat(fake_openai, "Remember that I cover the Nordics")
    with closing(connect()) as database:
        [run] = runs.recent(database)

    _looks(fake_langfuse, MovableClock(START))

    [(trace_id, spans)] = fake_langfuse.traces().items()
    assert trace_id == run.id
    every = [_attributes(span) for span in spans]
    assert {(said["langfuse.user.id"], said["langfuse.session.id"]) for said in every} == {
        ("dana", session_id)
    }
    root, *rest = spans
    assert "parentSpanId" not in root and _attributes(root)["langfuse.observation.type"] == "agent"
    assert json.loads(_attributes(root)["langfuse.observation.output"]) == "Saved."
    kinds = sorted(_attributes(span)["langfuse.observation.type"] for span in rest)
    assert kinds.count("tool") == 1 and kinds.count("generation") >= 2
    [tool] = [span for span in rest if _attributes(span)["langfuse.observation.type"] == "tool"]
    assert tool["name"] == "UpdateMemory" and tool["parentSpanId"] == root["spanId"]
    generation = next(_attributes(span) for span in rest if span["name"] == "run")
    assert generation["langfuse.observation.model.name"] == "gpt-6-luna"
    assert "Remember that I cover the Nordics" in generation["langfuse.observation.input"]
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 0


def test_each_kind_of_token_is_counted_once_as_langfuse_adds_them_up(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    used = Usage(
        input_tokens=1_000,
        cached_tokens=600,
        cache_write_tokens=100,
        output_tokens=300,
        reasoning_tokens=200,
    )
    fake_openai.reply("March.", usage=used)
    chat(fake_openai, "When does Acme renew?")

    _looks(fake_langfuse, MovableClock(START))

    [spans] = fake_langfuse.traces().values()
    generation = next(_attributes(span) for span in spans if span["name"] == "run")
    assert json.loads(generation["langfuse.observation.usage_details"]) == {
        "input": 300,
        "input_cached_tokens": 600,
        "input_cache_write_tokens": 100,
        "output": 100,
        "output_reasoning_tokens": 200,
    }


def test_a_call_sends_only_the_kinds_of_token_it_used(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply("March.", usage=Usage(input_tokens=80, output_tokens=12))
    chat(fake_openai, "When does Acme renew?")

    _looks(fake_langfuse, MovableClock(START))

    [spans] = fake_langfuse.traces().values()
    generation = next(_attributes(span) for span in spans if span["name"] == "run")
    assert json.loads(generation["langfuse.observation.usage_details"]) == {
        "input": 80,
        "output": 12,
    }


COMMIT = "0123456789abcdef0123456789abcdef01234567"


def _labels(fake_langfuse: FakeLangfuse) -> set[tuple[str, str]]:
    """Each span's environment and release, as Langfuse files them."""
    return {
        (said["langfuse.environment"], said["langfuse.release"])
        for spans in fake_langfuse.traces().values()
        for said in map(_attributes, spans)
    }


def test_a_server_profiles_steps_are_production_and_name_the_release_they_ran(
    fake_openai: FakeOpenAI,
    fake_langfuse: FakeLangfuse,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    stamp = tmp_path / "RELEASE"
    stamp.write_text(COMMIT + "\n")
    monkeypatch.setattr(paths, "release_file", lambda: stamp)
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")

    _looks(fake_langfuse, MovableClock(START))

    assert _labels(fake_langfuse) == {("production", COMMIT)}


def test_a_profile_off_the_server_is_development_unless_its_config_says_otherwise(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    fake_openai.reply(_answer("April."))
    chat(fake_openai, "When does Acme renew?")
    _looks(fake_langfuse, MovableClock(START))
    assert _labels(fake_langfuse) == {("development", __version__)}

    paths.config_file().write_text(
        f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n  environment: demo\n"
    )
    fake_langfuse.exports.clear()
    chat(fake_openai, "And Globex?")
    _looks(fake_langfuse, MovableClock(START))
    assert _labels(fake_langfuse) == {("demo", __version__)}


def test_an_environment_langfuse_cannot_file_stops_the_copy_until_it_is_fixed(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse, caplog: pytest.LogCaptureFixture
) -> None:
    paths.config_file().write_text(
        f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n  environment: Langfuse Prod\n"
    )
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")

    _looks(fake_langfuse, MovableClock(START))

    assert fake_langfuse.exports == []
    assert "Langfuse Prod" in caplog.text
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 1


THOUGHT = "**Checking when Acme renews**\n\nThe contract date decides what to draft next."


def test_what_the_model_thought_is_kept_in_the_trace_and_reaches_langfuse(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(Reasoning("enc-1", summary=(THOUGHT,)), "Acme renews in March.")
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
        [call] = [call for call in traces.calls(database, run.id) if call.kind == "run"]
    assert call.output.reasoning == [THOUGHT] and not call.output.reasoning_unavailable

    _looks(fake_langfuse, MovableClock(START))

    [spans] = fake_langfuse.traces().values()
    generation = next(_attributes(span) for span in spans if span["name"] == "run")
    assert json.loads(generation["langfuse.observation.output"])["reasoning"] == [THOUGHT]


def test_a_call_made_while_openai_refuses_summaries_says_they_were_unavailable(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.fail(
        400,
        "unsupported_value",
        "Your organization must be verified to generate reasoning summaries.",
        when=lambda body: body["reasoning"].get("summary") == "auto",
    )
    fake_openai.reply("Acme renews in March.")
    chat(fake_openai, "When does Acme renew?")

    with closing(connect()) as database:
        [run] = runs.recent(database)
        answered = [
            call
            for call in traces.calls(database, run.id)
            if call.kind == "run" and call.status == "answered"
        ]
    assert [call.output.reasoning_unavailable for call in answered] == [True]


def test_while_langfuse_is_down_traces_wait_then_arrive_in_order(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    fake_openai.reply(_answer("April."))
    chat(fake_openai, "When does Acme renew?", "And Globex?")
    with closing(connect()) as database:
        second, first = runs.recent(database)
    clock = MovableClock(START)
    fake_langfuse.down = True

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 2
    fake_langfuse.down = False
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert list(fake_langfuse.traces()) == [first.id, second.id]


def test_with_no_langfuse_configured_nothing_is_sent_and_nothing_fails(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    paths.config_file().write_text("profile: dana\n")
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")

    _looks(fake_langfuse, MovableClock(START))

    assert fake_langfuse.exports == []
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 1


def test_without_langfuse_a_fallback_answer_keeps_its_trace_and_diagnostic_score(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    paths.config_file().write_text("profile: dana\n")
    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")

    _looks(fake_langfuse, MovableClock(START))

    assert fake_langfuse.exports == []
    with closing(connect()) as database:
        pending = trace_outbox.due(database, now=START.timestamp(), limit=10)
        assert sorted((item.what, item.mark or "") for item in pending) == [
            ("run", ""),
            ("score", "unsent_answer"),
        ]
        [run] = runs.recent(database)
        assert {item.run_id for item in pending} == {run.id}


def _copied_chat(fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse, clock: MovableClock) -> str:
    """A chat whose one run's Trace has reached Langfuse; returns the session's id."""
    fake_openai.reply(_answer("March."))
    session_id = chat(fake_openai, "When does Acme renew?")
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.traces()) == 1
    return session_id


def _test_item(fake_langfuse: FakeLangfuse, trace_id: str) -> None:
    fake_langfuse.datasets["renewals"][f"item-{trace_id}"] = {
        "id": f"item-{trace_id}",
        "datasetName": "renewals",
        "sourceTraceId": trace_id,
    }


def test_deleting_a_chat_deletes_its_copy_and_its_test_items_from_langfuse(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    session_id = _copied_chat(fake_openai, fake_langfuse, clock)
    [trace_id] = fake_langfuse.traces()
    _test_item(fake_langfuse, trace_id)
    with closing(connect()) as database:
        delete_session(database, session_id)

    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [trace_id]
    assert fake_langfuse.datasets["renewals"] == {}


def test_a_copy_is_deleted_from_langfuse_after_90_days_but_its_test_items_stay(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    _copied_chat(fake_openai, fake_langfuse, clock)
    [trace_id] = fake_langfuse.traces()
    _test_item(fake_langfuse, trace_id)

    clock.now = START + timedelta(days=89)
    _looks(fake_langfuse, clock)
    assert fake_langfuse.deleted == []
    clock.now = START + timedelta(days=91)
    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [trace_id]
    assert list(fake_langfuse.datasets["renewals"]) == [f"item-{trace_id}"]
    with closing(connect()) as database:
        # The Trace in the profile lasts as long as its session.
        assert runs.find(database, trace_id) is not None


def test_a_deletion_asked_while_langfuse_is_down_is_sent_when_it_is_back(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    session_id = _copied_chat(fake_openai, fake_langfuse, clock)
    [trace_id] = fake_langfuse.traces()
    with closing(connect()) as database:
        delete_session(database, session_id)
    fake_langfuse.down = True
    _looks(fake_langfuse, clock)

    fake_langfuse.down = False
    clock.now = START + timedelta(minutes=5)
    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [trace_id]


def test_forgetting_everything_deletes_every_copy_from_langfuse(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    _copied_chat(fake_openai, fake_langfuse, clock)
    [trace_id] = fake_langfuse.traces()
    with closing(connect()) as database:
        traces.forget_all(database, profile="dana", now=START.timestamp())

    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [trace_id]


def test_a_runs_marks_reach_langfuse_as_scores_a_changed_thumb_replacing_its_own(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(ToolCall("crm_lookup", {"company": "Acme"}, call_id="call-1"))
    fake_openai.reply(_answer("I couldn't look that up."))
    chat(fake_openai, "Look Acme up in the CRM")
    clock = MovableClock(START)
    with closing(connect()) as database:
        [run] = runs.recent(database)
        run_marks.mark(database, run.id, run_marks.THUMBS, 0, now=START.timestamp())

    _looks(fake_langfuse, clock)
    assert sorted((score["name"], score["value"]) for score in fake_langfuse.scores) == [
        ("thumbs", 0),
        ("tool_failure", 1),
    ]
    assert {score["traceId"] for score in fake_langfuse.scores} == {run.id}

    with closing(connect()) as database:
        run_marks.mark(database, run.id, run_marks.THUMBS, 1, now=START.timestamp())
    _looks(fake_langfuse, clock)
    assert sorted((score["name"], score["value"]) for score in fake_langfuse.scores) == [
        ("thumbs", 1),
        ("tool_failure", 1),
    ]

    with closing(connect()) as database:
        run_marks.unmark(database, run.id, run_marks.THUMBS, now=START.timestamp())
    _looks(fake_langfuse, clock)
    assert [score["name"] for score in fake_langfuse.scores] == ["tool_failure"]


def test_a_trace_langfuse_refuses_outright_is_set_aside_and_holds_up_none_behind_it(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    fake_openai.reply(_answer("April."))
    chat(fake_openai, "When does Acme renew?", "And Globex?")
    with closing(connect()) as database:
        second, first = runs.recent(database)
    fake_langfuse.refuse_next = 1

    _looks(fake_langfuse, MovableClock(START))

    assert list(fake_langfuse.traces()) == [second.id]
    with closing(connect()) as database:
        health = trace_outbox.health(database)
        assert (health.waiting, health.refused) == (0, 1)
        [refused] = trace_outbox.refused(database)
    assert refused.run_id == first.id and "a span attribute is too large" in refused.error

    with closing(connect()) as database:
        assert trace_outbox.retry(database, now=START.timestamp()) == 1
    _looks(fake_langfuse, MovableClock(START))
    assert list(fake_langfuse.traces()) == [second.id, first.id]
    with closing(connect()) as database:
        assert trace_outbox.health(database).refused == 0


def test_a_refused_item_an_admin_discards_is_gone(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    fake_langfuse.refuse_next = 1
    _looks(fake_langfuse, MovableClock(START))
    with closing(connect()) as database:
        [refused] = trace_outbox.refused(database)

        assert trace_outbox.discard(database, refused.id) == 1

        assert trace_outbox.health(database).refused == 0
        assert trace_outbox.retry(database, now=START.timestamp()) == 0


def test_a_wrong_address_keeps_traces_waiting_until_it_is_fixed(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    clock = MovableClock(START)
    fake_langfuse.answer_next = [404]

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        health = trace_outbox.health(database)
        assert (health.waiting, health.refused) == (1, 0)
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.traces()) == 1


def test_a_run_too_large_for_one_request_waits_and_is_said_to_be_too_large(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    clock = MovableClock(START)
    fake_langfuse.answer_next = [413]

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        health = trace_outbox.health(database)
    assert (health.waiting, health.too_large, health.refused) == (1, 1, 0)
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.traces()) == 1


def test_a_deletion_langfuse_refuses_is_kept_for_an_admin(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    session_id = _copied_chat(fake_openai, fake_langfuse, clock)
    with closing(connect()) as database:
        delete_session(database, session_id)
    fake_langfuse.answer_next = [400]

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        [refused] = trace_outbox.refused(database)
    assert refused.what == "delete" and fake_langfuse.deleted == []


def test_wrong_keys_keep_traces_waiting(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-wrong")
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")

    _looks(fake_langfuse, MovableClock(START))

    assert fake_langfuse.unauthorized == 1 and fake_langfuse.exports == []
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 1


def test_a_run_sent_late_goes_from_langfuse_90_days_after_it_ran(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    clock = MovableClock(datetime.fromtimestamp(run.started_at, UTC) + timedelta(days=60))
    _looks(fake_langfuse, clock)
    assert fake_langfuse.deleted == []

    clock.now = datetime.fromtimestamp(run.started_at, UTC) + timedelta(days=91)
    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [run.id]


def test_deleting_a_source_chat_also_deletes_its_experiment_trace(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    from tests.api.test_test_sets import saved_then_rerun

    fake_openai.reply(_answer("March."))
    session_id = chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_openai.reply("March, per the contract.")
    asyncio.run(saved_then_rerun(fake_langfuse, fake_openai, [run.id]))
    [experiment_id] = fake_langfuse.traces()
    with closing(connect()) as database:
        delete_session(database, session_id)

    _looks(fake_langfuse, MovableClock(datetime.now(UTC)))

    assert experiment_id in fake_langfuse.deleted
    assert fake_langfuse.datasets["renewals"] == {}


def test_experiment_trace_copies_expire_after_90_days(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    from tests.api.test_test_sets import saved_then_rerun

    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_openai.reply("March, per the contract.")
    asyncio.run(saved_then_rerun(fake_langfuse, fake_openai, [run.id]))
    [experiment_id] = fake_langfuse.traces()

    _looks(fake_langfuse, MovableClock(datetime.now(UTC) + timedelta(days=91)))

    assert experiment_id in fake_langfuse.deleted


def test_a_trace_that_cannot_be_built_waits_and_holds_up_none_behind_it(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    fake_openai.reply(_answer("April."))
    chat(fake_openai, "When does Acme renew?", "And Globex?")
    with closing(connect()) as database:
        second, first = runs.recent(database)
        # What only a fault of Atlas's own leaves: a recorded call nothing can read back.
        kept = dict(
            database.execute("SELECT id, request FROM trace_calls WHERE run_id = ?", (first.id,))
        )
        database.execute(
            "UPDATE trace_calls SET request = 'not JSON' WHERE run_id = ?", (first.id,)
        )
        database.commit()
    clock = MovableClock(START)

    _looks(fake_langfuse, clock)

    assert list(fake_langfuse.traces()) == [second.id]
    with closing(connect()) as database:
        health = trace_outbox.health(database)
        assert (health.waiting, health.refused) == (1, 0)
        for call_id, request in kept.items():
            database.execute("UPDATE trace_calls SET request = ? WHERE id = ?", (request, call_id))
        database.commit()
    # It waits for its own retry like any failure: not tried again at the very next look.
    _looks(fake_langfuse, clock)
    assert list(fake_langfuse.traces()) == [second.id]
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert list(fake_langfuse.traces()) == [second.id, first.id]


def test_an_answer_that_is_not_langfuses_keeps_traces_waiting(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    clock = MovableClock(START)
    # Some other web server at the address: a page, answered 200. Langfuse always answers JSON.
    fake_langfuse.answer_next = [200]

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        health = trace_outbox.health(database)
    assert (health.waiting, health.refused, health.maybe_missing) == (1, 0, 0)
    # It waits its turn like Langfuse being away: the very next look doesn't try again.
    _looks(fake_langfuse, clock)
    assert fake_langfuse.traces() == {}
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.traces()) == 1


def test_a_job_run_its_worker_was_killed_during_still_reaches_langfuse_once(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply("Read.")
    clock = MovableClock(START)

    async def killed_during() -> int:
        with closing(connect()) as database:
            now = START.timestamp()
            jobs.add_job(database, "reading", "reading", every_seconds=3600, next_run_at=now)
            claim = jobs.claim_due_job(database, now=now, leases={"reading": 60})
            assert claim is not None
            token = runs.job.set(runs.InJob(database, claim.run_id, claim.job_id))
            try:
                await OpenAITransport(
                    fake_openai.client(), model="gpt-6-luna", profile="dana"
                ).reply(
                    ModelRequest(
                        "Read this.",
                        [Message("user", "The mail")],
                        "low",
                        100,
                        cache_scope="reading",
                    )
                )
            finally:
                runs.job.reset(token)
            # The worker dies here: the run is never recorded as ended, nor queued. The next
            # worker takes the job once its lease is up, which ends the run it finds going.
            later = now + 3600
            assert jobs.claim_due_job(database, now=later, leases={"reading": 60}) is not None
            return claim.run_id

    job_run_id = asyncio.run(killed_during())
    clock.now = START + timedelta(hours=1)

    _looks(fake_langfuse, clock)

    assert list(fake_langfuse.traces()) == [traces.job_trace_id("dana", job_run_id)]
    # The next worker to start finds it copied and sends nothing again.
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.exports) == 1
