"""A model switch in models.yaml over /ws: a session's prompt is rebuilt for the new model and
reasoning another model wrote is never sent to it."""

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from atlas import config, paths
from atlas.api.app import create_app
from tests.api.memory_calls import write_entries
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, ToolCall, conversation, prompt_sent

STARTED = "Conversation started: Friday, October 09, 2026 (UTC; the user's timezone is unknown)."


class Models:
    """config/models.yaml for the next engine the test starts."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def use(self, model: str, api: str = "openai") -> None:
        self._path.write_text(
            f"llm:\n  model: {model}\n  apis:\n    {model}: {api}\n  effort:\n"
            "    run: high\n    compression_summary: high\n    memory_upkeep: high\n"
            "    title: none\n    rolodex: low\n    llm_wiki: low\n"
            "    vision: medium\n  compress_at_tokens: 250000\n"
            f"  request_budgets:\n    {model}: 512000\n"
            "stt:\n  provider: deepgram\n  model: nova-3\n"
        )


@pytest.fixture
def models(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Models]:
    path = tmp_path / "models.yaml"
    monkeypatch.setattr(paths, "models_file", lambda: path)
    yield Models(path)


@contextmanager
def _engine(fake_openai: FakeOpenAI, clock: MovableClock) -> Generator[Rpc]:
    """One run of the engine on the test's ATLAS_HOME and models.yaml, with one client socket."""
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)


def _said(item: Json) -> tuple[str, str]:
    if item["type"] == "reasoning":
        return "reasoning", item["encrypted_content"]
    return item["role"], item["content"].split("\n\n[Now:")[0]


def test_after_a_model_switch_the_session_prompt_is_rebuilt_and_keeps_its_start_date(
    fake_openai: FakeOpenAI, clock: MovableClock, models: Models, isolated_home: Path
) -> None:
    models.use("gpt-6-luna")
    fake_openai.reply(Reasoning("enc-luna-6"), "Acme renews in March.")
    with _engine(fake_openai, clock) as rpc:
        session_id = rpc.call("session.create")["session_id"]
        rpc.submit(session_id, "How is Acme doing?")
    models.use("gpt-5.6-luna")
    clock.now = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)
    fake_openai.reply("It moved to April.")
    fake_openai.reply("Globex is stalled.")

    with _engine(fake_openai, clock) as rpc:
        rpc.call("session.resume", {"session_id": session_id})
        rpc.submit(session_id, "Did it move?")
        # Rebuilt once: a memory written now reaches the next session, not this one.
        write_entries(isolated_home, "MEMORY.md", "Globex's buyer left in September.")
        rpc.submit(session_id, "And Globex?")

    first, switched, after = fake_openai.requests
    assert prompt_sent(first).split("\n\n[CURRENT TASK]")[0].count(f"\n{STARTED}\n") == 1
    # The prompt names no model, as Grok Bot's names none.
    assert "Model:" not in prompt_sent(first)
    assert switched["model"] == "gpt-5.6-luna"
    assert prompt_sent(switched).split("\n\n[CURRENT TASK]")[0].count(f"\n{STARTED}\n") == 1
    assert (
        prompt_sent(after).split("\n\n[CURRENT TASK]")[0]
        == prompt_sent(switched).split("\n\n[CURRENT TASK]")[0]
    )


def test_reasoning_goes_back_only_to_the_model_that_wrote_it(
    fake_openai: FakeOpenAI, clock: MovableClock, models: Models
) -> None:
    models.use("gpt-6-luna")
    fake_openai.reply(Reasoning("enc-luna-6"), "Acme renews in March.")
    with _engine(fake_openai, clock) as rpc:
        session_id = rpc.call("session.create")["session_id"]
        rpc.submit(session_id, "How is Acme doing?")
    models.use("gpt-5.6-luna")
    fake_openai.reply(Reasoning("enc-luna-5.6"), "It moved to April.")
    fake_openai.reply("Globex is stalled.")

    with _engine(fake_openai, clock) as rpc:
        rpc.call("session.resume", {"session_id": session_id})
        rpc.submit(session_id, "Did it move?")
        rpc.submit(session_id, "And Globex?")

    _, switched, after = fake_openai.requests
    assert [_said(item) for item in conversation(switched)] == [
        ("user", "How is Acme doing?"),
        ("assistant", "Acme renews in March."),
        ("user", "Did it move?"),
    ]
    assert [_said(item) for item in conversation(after)] == [
        ("user", "How is Acme doing?"),
        ("assistant", "Acme renews in March."),
        ("user", "Did it move?"),
        ("reasoning", "enc-luna-5.6"),
        ("assistant", "It moved to April."),
        ("user", "And Globex?"),
    ]


def test_an_engine_given_a_language_model_runs_on_it_instead_of_models_yaml(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Hello")
    model = replace(config.language_model(), model="gpt-5.6-luna")

    app = create_app(openai=fake_openai.client(), language_model=model)
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    assert fake_openai.requests[0]["model"] == "gpt-5.6-luna"


def test_a_turn_begun_on_luna_finishes_on_deepseek_after_the_switch(
    fake_openai: FakeOpenAI, clock: MovableClock, models: Models
) -> None:
    # DeepSeek refuses calls sent back without its reasoning before them; Luna's go with a
    # placeholder thought, so work in flight at the switch carries on.
    models.use("gpt-6-luna")
    fake_openai.reply(
        Reasoning("enc-luna"), ToolCall("SearchPastChats", {"query": "Acme"}, call_id="look")
    )
    fake_openai.fail(503)
    with _engine(fake_openai, clock) as rpc:
        session_id = rpc.call("session.create")["session_id"]
        yielded = rpc.submit(session_id, "When does Acme renew?")
    assert yielded[-1]["payload"]["status"] == "yielded"
    models.use("deepseek-flash", api="deepseek")
    fake_openai.reply("Acme renews on 1 December.")

    with _engine(fake_openai, clock) as rpc:
        rpc.call("session.resume", {"session_id": session_id})
        clock.now += timedelta(seconds=6)
        rpc.events_until_complete()
        [task] = rpc.call("task.list", {"session_id": session_id})["tasks"]

    assert task["status"] == "completed"
    finished = fake_openai.requests[-1]
    assert finished["model"] == "deepseek-flash"
    kinds = [item["type"] for item in finished["input"] if item["type"] != "message"]
    assert kinds == ["reasoning", "function_call", "function_call_output"]
    [placeholder] = [item for item in finished["input"] if item["type"] == "reasoning"]
    assert "encrypted_content" not in placeholder
    assert placeholder["content"][0]["text"].strip()
