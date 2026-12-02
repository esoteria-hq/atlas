"""Rerun one model call: the recorded request sent again exactly, or with other instructions, and
both answers shown; nothing of the rep's is changed."""

import asyncio
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas import rerun
from atlas.integrations import openai_images
from atlas.store import paid_calls, runs, traces
from atlas.store.db import connect
from atlas.store.usage import Usage
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_openai_images import FakeImages
from tests.test_pictures import saved
from tests.trace_command_cases import chat

ASKED = ("model", "instructions", "input", "tools", "tool_choice", "reasoning", "max_output_tokens")


def _asked(body: dict[str, Any]) -> dict[str, Any]:
    return {key: body[key] for key in ASKED if key in body}


def held_counts() -> tuple[int, ...]:
    """How many runs, calls, usage rows, messages and Trace texts the profile holds."""
    with closing(connect()) as database:
        return tuple(
            database.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("runs", "trace_calls", "usage", "messages", "trace_texts")
        )


def _number(run: runs.Run, nth: int) -> int:
    """The number `atlas trace show` gives the run's `nth` own model call (its side calls, such
    as the title's, are numbered among them)."""
    with closing(connect()) as database:
        calls = traces.calls(database, run.id)
    own = [number for number, call in enumerate(calls, start=1) if call.kind == "run"]
    return own[nth - 1]


def _the_run() -> runs.Run:
    with closing(connect()) as database:
        [run] = runs.recent(database)
        return run


def test_a_call_rerun_is_sent_exactly_as_it_was_and_both_answers_are_shown(
    fake_openai: FakeOpenAI,
) -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    fake_openai.reply(ToolCall("UpdateMemory", remember, call_id="call-1"))
    fake_openai.reply("Saved.")
    chat(fake_openai, "Remember that I cover the Nordics")
    run, held = _the_run(), held_counts()
    fake_openai.reply("Saved, and noted the Nordics.")

    with closing(connect()) as database:
        again = asyncio.run(rerun.call(database, run.id, _number(run, 2), fake_openai.client()))

    assert _asked(fake_openai.requests[-1]) == _asked(fake_openai.requests[1])
    assert (again.recorded, again.now) == ("Saved.", "Saved, and noted the Nordics.")
    assert again.exact and again.kind == "run"
    assert held_counts() == held


def test_a_call_rerun_with_other_instructions_changes_only_them(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")
    run = _the_run()
    fake_openai.reply("Acme renews in March, per the contract.")

    with closing(connect()) as database:
        asyncio.run(
            rerun.call(
                database,
                run.id,
                _number(run, 1),
                fake_openai.client(),
                instructions="Cite the source.",
            )
        )

    sent, recorded = fake_openai.requests[-1], fake_openai.requests[0]
    # Only the instructions change; the session context stays the first message, as recorded.
    assert sent["instructions"] == "Cite the source."
    assert {**_asked(sent), "instructions": recorded["instructions"]} == _asked(recorded)


def test_a_call_that_carried_a_picture_says_the_picture_was_not_kept(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    photo = upload(rpc, session, "card.png", saved("PNG", (40, 30)), "image/png", 1024 * 1024)
    fake_openai.reply("A business card.")
    send(rpc, session, "Who is this?", [photo])
    run = _the_run()
    fake_openai.reply("Still a business card.")

    with closing(connect()) as database:
        again = asyncio.run(rerun.call(database, run.id, _number(run, 1), fake_openai.client()))

    assert not again.exact
    assert again.missing == ["a picture (image/png, not kept)"]
    sent = next(i for i in fake_openai.requests[-1]["input"] if i.get("role") == "user")["content"]
    assert not any(part["type"] == "input_image" for part in sent)


def test_a_call_number_the_run_does_not_have_is_refused(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")
    run = _the_run()

    with closing(connect()) as database, pytest.raises(rerun.NoSuchCall, match="call 9"):
        asyncio.run(rerun.call(database, run.id, 9, fake_openai.client()))


def test_a_call_rerun_goes_to_the_api_of_the_model_its_trace_recorded(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A Trace from before a switch to DeepSeek is sent again to OpenAI, its own model's API.
    import yaml

    from atlas import paths, rerun_command
    from atlas.harness.openai_transport import client_from_config

    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")
    run = _the_run()
    settings = yaml.safe_load(paths.models_file().read_text())
    settings["llm"]["model"] = "deepseek-flash"
    paths.models_file().write_text(yaml.safe_dump(settings))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-recorded-model")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-configured-model")
    configured = client_from_config()
    assert configured is not None

    with closing(connect()) as database:
        model = rerun.model_of(database, run.id, _number(run, 1))
    sent_to = rerun_command._client_for(model, configured)  # pyright: ignore[reportPrivateUsage] - the test checks which client the command picks
    retired = rerun_command._client_for("retired-model", configured)  # pyright: ignore[reportPrivateUsage] - the test checks which client the command picks

    assert model == "gpt-6-luna"
    assert str(configured.base_url).startswith("https://api.deepseek.com")
    assert str(sent_to.base_url).startswith("https://api.openai.com/v1")
    assert retired is configured


def _paid_call_number(run: runs.Run, kind: str) -> int:
    """The number `atlas trace show` gives the run's call of `kind`."""
    with closing(connect()) as database:
        calls = traces.calls(database, run.id)
    [number] = [number for number, call in enumerate(calls, start=1) if call.kind == kind]
    return number


def test_a_picture_call_is_not_rerun_and_says_why(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-images")
    images = FakeImages()
    monkeypatch.setattr(openai_images, "http_client", images.client)
    images.made()
    fake_openai.reply(ToolCall("GenerateImage", {"description": "A blue notebook."}))
    fake_openai.reply("Here it is.")
    chat(fake_openai, "Make me an icon for my notes app")
    run = _the_run()
    asked = len(fake_openai.requests)

    with closing(connect()) as database, pytest.raises(rerun.NotRerunnable) as refused:
        asyncio.run(
            rerun.call(database, run.id, _paid_call_number(run, "image"), fake_openai.client())
        )

    assert "a picture OpenAI made" in str(refused.value)
    assert len(fake_openai.requests) == asked and len(images.requests) == 1


def test_a_speech_call_is_not_rerun_and_says_why(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")
    run = _the_run()
    with closing(connect()) as database:
        # Speech recorded in a run, as `paid_calls` records any paid call made inside one.
        token = runs.current.set(runs.Running(database, run.id, run.session_id or ""))
        try:
            spoken = paid_calls.begin(
                database,
                kind="speech",
                provider="Deepgram",
                model="aura-2-thalia-en",
                words="84 characters as aura-2-thalia-en",
                now=run.started_at + 1,
            )
            paid_calls.answered(spoken, made="84 characters", usage=Usage(), now=run.started_at + 2)
        finally:
            runs.current.reset(token)
    asked = len(fake_openai.requests)

    with closing(connect()) as database, pytest.raises(rerun.NotRerunnable) as refused:
        asyncio.run(
            rerun.call(database, run.id, _paid_call_number(run, "speech"), fake_openai.client())
        )

    assert "speech Deepgram made" in str(refused.value)
    assert len(fake_openai.requests) == asked
