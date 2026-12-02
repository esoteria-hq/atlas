"""A video Subagent's Gemini call is traced as every model call is: under its run, the request as
sent with the video kept only as its media type, size and fingerprint, how it ended, what it
answered, its usage and cost, in `atlas trace show` and in the copy to Langfuse. A refused call
marks its run `model_error`, and its spend is held against the cap and settled."""

import asyncio
import base64
import hashlib
import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas import cost_report, paths, rerun, rerun_run
from atlas.harness import gemini_transport
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store import run_marks, runs, traces
from atlas.store.db import connect
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.trace_command_cases import atlas
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

START = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)
VIDEO = b"\x00\x00\x00\x18ftypmp42 a short demo"
SECRET = "review-key-file-example"
ANSWERED: Json = {
    "candidates": [{"content": {"parts": [{"text": "A person waves at the camera."}]}}],
    "usageMetadata": {"promptTokenCount": 1200, "candidatesTokenCount": 9},
}
# gemini-3.1-pro's list price: $2.00 in and $12.00 out per million tokens.
COST = 1200 * 2.00 / 1e6 + 9 * 12.00 / 1e6
REFUSED: Json = {
    "error": {
        "code": 400,
        "message": "Request contains an invalid argument.",
        "status": "INVALID_ARGUMENT",
    }
}


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> Callable[[int, Json], None]:
    """A fake Gemini; called with a status and a body, it answers every call so."""
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.setenv("REVIEW_API_KEY", SECRET)
    answer: list[tuple[int, Json]] = [(200, ANSWERED)]

    def respond(request: httpx.Request) -> httpx.Response:
        status, body = answer[-1]
        return httpx.Response(status, json=body)

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))
    return lambda status, body: answer.append((status, body))


def _watch_video(rpc: Rpc, fake_openai: FakeOpenAI) -> runs.Run:
    """The user sends a video and Atlas has watchVideo watch it; returns the Subagent's run."""
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "demo.mp4", VIDEO, "video/mp4", chunk=len(VIDEO))
    start = ToolCall(
        "Task",
        {
            "subagent_type": "watchVideo",
            "description": "The demo video",
            "prompt": f"Describe the attached video. The badge reads {SECRET}.",
            "file_attachments": [{"message_file_id": video}],
        },
        call_id="start",
    )
    fake_openai.reply(start, when=lambda body: not is_side_call(body))
    fake_openai.fallback_reply("It shows a person waving.", when=lambda b: not is_side_call(b))
    send(rpc, session, "What happens in this demo?", [video])
    deadline = time.monotonic() + HANG_GUARD
    while True:
        tasks = rpc.call("task.list")["tasks"]
        watched = _gemini_run()
        if watched and watched.ended_at and all(t["status"] != "running" for t in tasks):
            return watched
        assert time.monotonic() < deadline, tasks
        time.sleep(0.05)


def _gemini_run() -> runs.Run | None:
    with closing(connect()) as database:
        return next(
            (run for run in runs.recent(database) if run.model == "gemini-3.1-pro"),
            None,
        )


def _stored() -> str:
    """Everything the profile's Traces hold, as one text."""
    with closing(connect()) as database:
        rows = database.execute(
            "SELECT request || output FROM trace_calls UNION ALL SELECT text FROM trace_texts"
        ).fetchall()
    return "\n".join(row[0] for row in rows)


def test_a_video_subagents_gemini_call_is_traced_with_its_usage_and_cost(
    fake_openai: FakeOpenAI, rpc: Rpc, gemini: Callable[[int, Json], None], isolated_home: Path
) -> None:
    run = _watch_video(rpc, fake_openai)

    with closing(connect()) as database:
        [call] = traces.calls(database, run.id)
        sent = traces.sent(database, call.id)
        billed = database.execute(
            "SELECT status, actual_usd FROM call_allowances WHERE actual_usd > 0.002"
        ).fetchall()
    assert (call.model, call.status, call.kind) == ("gemini-3.1-pro", "answered", "run")
    assert call.output.text == "A person waves at the camera."
    assert (call.usage.input_tokens, call.usage.output_tokens) == (1200, 9)
    assert call.usage.cost_usd == pytest.approx(COST)
    assert call.first_token_at is not None and call.ended_at is not None
    assert call.started_at <= call.first_token_at <= call.ended_at
    # The spend was held against the cap before the call and settled at what it cost.
    assert billed == [("billed", pytest.approx(COST))]
    # The request as sent: the video only as its media type, size and fingerprint.
    assert str(sent["instructions"]).startswith("You are Atlas running as the watchVideo Subagent")
    parts = [part for item in sent["input"] for part in item["parts"]]
    assert {
        "inline_data": {
            "media_type": "video/mp4",
            "bytes": len(VIDEO),
            "fingerprint": hashlib.sha256(VIDEO).hexdigest(),
        }
    } in parts
    assert any("Describe the attached video." in str(part.get("text")) for part in parts)
    stored = _stored()
    assert base64.b64encode(VIDEO).decode() not in stored and SECRET not in stored

    printed = atlas(isolated_home, "trace", "show", run.id)
    assert "gemini-3.1-pro" in printed and "answered" in printed
    assert f"${COST:.4f}" in printed and "1,200 in" in printed
    assert "A person waves at the camera." in printed
    assert f"[video/mp4, {len(VIDEO)} bytes" in printed


def test_a_refused_gemini_call_is_traced_failed_and_marks_its_run_model_error(
    fake_openai: FakeOpenAI, rpc: Rpc, gemini: Callable[[int, Json], None]
) -> None:
    gemini(400, REFUSED)

    run = _watch_video(rpc, fake_openai)

    with closing(connect()) as database:
        [call] = traces.calls(database, run.id)
        marks = run_marks.marks_of(database, run.id)
        held = database.execute(
            "SELECT status, actual_usd FROM call_allowances WHERE actual_usd = 0"
        ).fetchall()
    assert call.status == "failed"
    assert (call.error_status, call.error_code) == (400, "INVALID_ARGUMENT")
    assert call.error_message is not None
    assert "Request contains an invalid argument." in call.error_message
    assert marks.get("model_error") == 1
    # Gemini refused it, so it cost nothing.
    assert ("billed", 0) in held


def test_a_gemini_call_reaches_langfuse_with_its_run(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    gemini: Callable[[int, Json], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_langfuse = FakeLangfuse()
    run = _watch_video(rpc, fake_openai)

    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(connect()) as database:
        clock = MovableClock(START)
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[copy]).look())

    spans = fake_langfuse.traces()[run.id]
    [generation] = [
        attributes
        for span in spans
        if (attributes := _attributes(span))["langfuse.observation.type"] == "generation"
    ]
    assert generation["langfuse.observation.model.name"] == "gemini-3.1-pro"
    assert json.loads(generation["langfuse.observation.cost_details"]) == {
        "total": pytest.approx(COST)
    }
    assert json.loads(generation["langfuse.observation.output"])["text"] == (
        "A person waves at the camera."
    )
    sent = generation["langfuse.observation.input"]
    assert "Describe the attached video." in sent and "video/mp4" in sent
    assert base64.b64encode(VIDEO).decode() not in sent
    parameters = json.loads(generation["langfuse.observation.model.parameters"])
    assert parameters["max_output_tokens"] == _max_output_tokens(run)


# Gemini counts its thinking apart from the answer it shows (`thoughtsTokenCount` beside
# `candidatesTokenCount`) and bills both as output; its prompt count holds the cached tokens.
THOUGHTFUL: Json = {
    "candidates": [{"content": {"parts": [{"text": "A person waves at the camera."}]}}],
    "usageMetadata": {
        "promptTokenCount": 1200,
        "cachedContentTokenCount": 1000,
        "candidatesTokenCount": 9,
        "thoughtsTokenCount": 900,
        "totalTokenCount": 2109,
    },
}
# 200 uncached and 1,000 cached tokens in at $2.00 (gemini-3.1-pro's cached rate is taken at its
# input rate), 9 + 900 tokens out at $12.00, per million.
THOUGHTFUL_COST = (200 * 2.00 + 1000 * 2.00 + 909 * 12.00) / 1e6


def test_a_gemini_call_that_thought_is_billed_for_its_thinking_and_copied_with_whole_buckets(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    gemini: Callable[[int, Json], None],
    monkeypatch: pytest.MonkeyPatch,
    isolated_home: Path,
) -> None:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_langfuse = FakeLangfuse()
    gemini(200, THOUGHTFUL)

    run = _watch_video(rpc, fake_openai)

    with closing(connect()) as database:
        [call] = traces.calls(database, run.id)
        report = cost_report.report(database, days=1, now=run.started_at + 60)
        asyncio.run(
            Worker(
                database,
                Providers(),
                MovableClock(START),
                kinds={},
                after_look=[trace_copy.copier(http=fake_langfuse.client)],
            ).look()
        )
    # The cached tokens come off the prompt count once; the thinking is output.
    assert (call.usage.input_tokens, call.usage.cached_tokens) == (200, 1000)
    assert (call.usage.output_tokens, call.usage.reasoning_tokens) == (909, 900)
    assert call.usage.cost_usd == pytest.approx(THOUGHTFUL_COST)
    assert f"${THOUGHTFUL_COST:.4f}" in atlas(isolated_home, "trace", "show", run.id)
    # `atlas cost` puts the 900 thinking tokens' $0.0108 on reasoning (the run's other calls
    # thought nothing), never more than the call's output cost.
    [reasoning] = [line for line in report if "output: reasoning" in line]
    assert reasoning.split()[-3] == f"{900 * 12.00 / 1e6:.5f}"
    [generation] = [
        attributes
        for span in fake_langfuse.traces()[run.id]
        if (attributes := _attributes(span))["langfuse.observation.type"] == "generation"
    ]
    buckets = json.loads(generation["langfuse.observation.usage_details"])
    assert buckets == {
        "input": 200,
        "input_cached_tokens": 1000,
        "output": 9,
        "output_reasoning_tokens": 900,
    }
    assert sum(buckets.values()) == THOUGHTFUL["usageMetadata"]["totalTokenCount"]


def test_a_single_call_rerun_of_a_gemini_call_refuses_saying_why(
    fake_openai: FakeOpenAI, rpc: Rpc, gemini: Callable[[int, Json], None]
) -> None:
    run = _watch_video(rpc, fake_openai)

    with closing(connect()) as database, pytest.raises(rerun.NotRerunnable) as refused:
        asyncio.run(rerun.call(database, run.id, 1, fake_openai.client()))

    assert "Gemini" in str(refused.value)


def _max_output_tokens(run: runs.Run) -> int:
    with closing(connect()) as database:
        [call] = traces.calls(database, run.id)
        return int(traces.sent(database, call.id)["generationConfig"]["maxOutputTokens"])


def _attributes(span: Json) -> Json:
    return {each["key"]: next(iter(each["value"].values())) for each in span["attributes"]}


def test_a_whole_rerun_of_a_run_with_a_gemini_call_reads_its_trace(
    fake_openai: FakeOpenAI, rpc: Rpc, gemini: Callable[[int, Json], None], tmp_path: Path
) -> None:
    run = _watch_video(rpc, fake_openai)

    with closing(connect()) as database:
        again = asyncio.run(
            rerun_run.whole(database, run.id, fake_openai.client(), home=tmp_path / "rerun")
        )

    assert (again.recorded_answer, again.answer, again.ending) == (
        "A person waves at the camera.",
        "A person waves at the camera.",
        "complete",
    )
    # The Rerun's own Gemini call is traced in its copy, so its cost is counted.
    assert again.cost_usd == pytest.approx(COST)
