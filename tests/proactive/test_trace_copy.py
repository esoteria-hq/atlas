"""The identity, spans, usage and marks of traces copied to Langfuse."""

import json
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas import __version__, paths
from atlas.store import run_marks, runs, trace_outbox, traces
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, ToolCall, Usage
from tests.proactive.trace_copy_cases import START
from tests.proactive.trace_copy_cases import answer as _answer
from tests.proactive.trace_copy_cases import fake_langfuse as fake_langfuse
from tests.proactive.trace_copy_cases import looks as _looks
from tests.trace_command_cases import chat

type Json = dict[str, Any]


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
