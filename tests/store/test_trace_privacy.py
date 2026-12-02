"""Trace metadata and exports scrub credentials before they are retained or copied."""

import base64
import hashlib
import json
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.proactive.trace_spans import Labels, run_spans
from atlas.store import desktop_beats, runs, sessions, trace_texts, traces
from atlas.store.db import connect
from atlas.store.usage import Usage

PASSWORD = "review-password-example"
KEY_VALUE = "review-key-file-example"
DETAIL = f"password={PASSWORD}; echo {KEY_VALUE}; Acme renews in March."


@pytest.fixture
def private_trace(monkeypatch: pytest.MonkeyPatch) -> Iterator[runs.Running]:
    monkeypatch.setenv("REVIEW_API_KEY", KEY_VALUE)
    with closing(connect()) as database:
        sessions.create_session(database, "privacy", source="chat", model="gpt-6-luna", now=1)
        message = sessions.add_message(database, "privacy", sessions.Message("user", DETAIL), now=1)
        yield runs.begin(
            database,
            session_id="privacy",
            task_id=None,
            trigger="chat",
            toolset="chat",
            surface="chat",
            prompt_version=None,
            model="gpt-6-luna",
            now=1,
            start=runs.Start(message, [], {}),
        )


def _assert_private(text: str) -> None:
    assert PASSWORD not in text and KEY_VALUE not in text
    assert "Acme renews in March." in text


def test_a_runs_failure_detail_is_scrubbed_before_it_is_stored(
    private_trace: runs.Running,
) -> None:
    with closing(connect()) as database:
        runs.end(database, private_trace.id, ending="crashed", detail=DETAIL, usage=Usage(), now=2)
        run = runs.find(database, private_trace.id)
        assert run is not None and run.detail is not None
        _assert_private(run.detail)


def test_a_traced_tools_summary_is_scrubbed_before_it_is_stored(
    private_trace: runs.Running,
) -> None:
    token = runs.current.set(private_trace)
    try:
        with closing(connect()) as database:
            traces.tool_called(
                database,
                call_id="private-tool",
                name="Read",
                arguments="{}",
                output="{}",
                ok=False,
                summary=DETAIL,
                started_at=1,
                now=2,
            )
            [tool] = traces.tool_calls(database, private_trace.id)
            _assert_private(tool.summary)
    finally:
        runs.current.reset(token)


def test_a_desktop_errors_detail_is_scrubbed_before_it_is_stored(
    private_trace: runs.Running,
) -> None:
    with closing(connect()) as database:
        desktop_beats.keep(database, [desktop_beats.Beat("desktop.error", 1, None, DETAIL)])
        [beat] = desktop_beats.since(database, 0)
        _assert_private(beat.detail)


def test_a_langfuse_root_input_is_scrubbed_even_when_the_stored_message_is_not(
    private_trace: runs.Running,
) -> None:
    with closing(connect()) as database:
        run = runs.find(database, private_trace.id)
        assert run is not None
        copied = json.dumps(
            run_spans(database, run, profile="dana", labels=Labels("development", "test"))
        )
        _assert_private(copied)


def test_tool_definitions_are_scrubbed_before_their_trace_is_stored(
    private_trace: runs.Running,
) -> None:
    with closing(connect()) as database:
        begun = traces.begin(
            database,
            {
                "tools": [
                    {
                        "type": "function",
                        "name": "private",
                        "description": DETAIL,
                        "parameters": {
                            "type": "object",
                            "properties": {"password": {"type": "string"}},
                        },
                    }
                ]
            },
            model="gpt-6-luna",
            now=1,
        )
        assert begun is not None
        sent = traces.sent(database, begun.id)
        _assert_private(json.dumps(sent))
        assert sent["tools"][0]["parameters"]["properties"]["password"] == {"type": "string"}


def test_configured_secrets_are_scrubbed_through_nested_json_escaping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = 'quoted-review-value"\\opaque'
    monkeypatch.setenv("REVIEW_QUOTED_SECRET", secret)
    with closing(connect()) as database:
        kept = trace_texts.Keeper(database).text(
            json.dumps({"ordinary": json.dumps({"note": secret})})
        )
        stored = trace_texts.text_of(database, kept[trace_texts.REF])
        assert json.loads(json.loads(stored)["ordinary"])["note"] == "[REDACTED]"


def test_a_newly_known_credential_invalidates_cached_trace_redaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "review-rotation-value-opaque-20261017"
    with closing(connect()) as database:
        before = trace_texts.Keeper(database).text(secret)
        assert trace_texts.text_of(database, before[trace_texts.REF]) == secret
        monkeypatch.setenv("REVIEW_ROTATED_SECRET", secret)
        after = trace_texts.Keeper(database).text(secret)
        assert trace_texts.text_of(database, after[trace_texts.REF]) == "[REDACTED]"


def test_a_text_kept_again_in_another_profiles_database_is_scrubbed_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    # Each new profile (and each test) has its own database: the same system prompt and tools,
    # scrubbed again for each, were a tenth of a chat turn in the engine's tests (2026-10-30).
    monkeypatch.setenv("REVIEW_API_KEY", KEY_VALUE)
    scrubs: list[str] = []
    redact = trace_texts.redact

    def counted(text: str) -> str:
        scrubs.append(text)
        return redact(text)

    monkeypatch.setattr(trace_texts, "redact", counted)
    with closing(connect()) as database:
        first = trace_texts.Keeper(database).text(DETAIL)
        stored = trace_texts.text_of(database, first[trace_texts.REF])
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path_factory.mktemp("another-profile")))
    with closing(connect()) as database:
        again = trace_texts.Keeper(database).text(DETAIL)
        assert trace_texts.text_of(database, again[trace_texts.REF]) == stored

    assert again == first
    assert len(scrubs) == 1
    _assert_private(stored)


def test_what_the_model_thought_is_scrubbed_before_it_is_stored(
    private_trace: runs.Running,
) -> None:
    token = runs.current.set(private_trace)
    try:
        with closing(connect()) as database:
            begun = traces.begin(None, {"model": "gpt-6-luna"}, model="gpt-6-luna", now=1)
            traces.ended(
                begun,
                status="answered",
                output=traces.Output(text="Done.", reasoning=[DETAIL]),
                usage=Usage(),
                first_token_at=None,
                now=2,
            )
            [call] = traces.calls(database, private_trace.id)
    finally:
        runs.current.reset(token)
    [thought] = call.output.reasoning
    _assert_private(thought)


def test_a_gemini_calls_video_is_kept_only_as_its_fingerprint_and_its_words_scrubbed(
    private_trace: runs.Running,
) -> None:
    video = b"\x00\x00\x00\x18ftypmp42 a private demo"
    encoded = base64.b64encode(video).decode()
    with closing(connect()) as database:
        begun = traces.begin(
            database,
            {
                "model": "gemini-3.1-pro",
                "input": [
                    {
                        "role": "user",
                        "parts": [
                            {"text": DETAIL},
                            {"inline_data": {"mime_type": "video/mp4", "data": encoded}},
                        ],
                    }
                ],
            },
            model="gemini-3.1-pro",
            now=1,
        )
        assert begun is not None
        sent = traces.sent(database, begun.id)
        stored = "\n".join(
            text for (text,) in database.execute("SELECT text FROM trace_texts").fetchall()
        )
    [words, kept] = sent["input"][0]["parts"]
    _assert_private(words["text"])
    assert kept == {
        "inline_data": {
            "media_type": "video/mp4",
            "bytes": len(video),
            "fingerprint": hashlib.sha256(video).hexdigest(),
        }
    }
    assert encoded not in stored
