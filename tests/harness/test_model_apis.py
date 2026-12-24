"""Each model reaches its own API with its key, and the transport asks Kimi and DeepSeek only for
what their Responses APIs take."""

import re
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from atlas import config, paths
from atlas.config import Effort
from atlas.harness.model_apis import MODEL_APIS, api_of
from atlas.harness.openai_transport import (
    ContextOverflow,
    ModelError,
    ModelNotSetUp,
    ModelReply,
    ModelRequest,
    OpenAITransport,
    ReasoningThought,
    client_from_config,
)
from atlas.harness.pricing import price_of
from atlas.harness.request_size import usable_tokens
from atlas.model_settings import Efforts
from atlas.store import runs, sessions, traces
from atlas.store.db import connect
from atlas.store.sessions import Message, ToolCall
from tests.fakes import fake_openai as fake_module
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, Usage

pytestmark = pytest.mark.anyio

KIMI = "kimi-k3.1-pro"
DEEPSEEK = "deepseek-flash"


def _request(
    effort: Effort = "high", history: list[Message] | None = None, *, summary: bool = True
) -> ModelRequest:
    return ModelRequest(
        "Help the user.",
        history or [Message("user", "Who renews first?")],
        effort,
        100,
        cache_scope="chat",
        runs_own=False,
        reasoning_summary="auto" if summary else "none",
    )


@pytest.mark.parametrize(
    "model", ["gpt-6-luna", "gpt-5.6-luna", KIMI, "kimi-k3.1-pro-highspeed", "kimi-k3", DEEPSEEK]
)
def test_every_model_atlas_can_run_on_has_an_api_a_price_and_a_budget(model: str) -> None:
    assert api_of(model) in MODEL_APIS.values()
    assert price_of(model)
    assert config.model_input_budget(model) > 32_000


def test_an_unlisted_model_needs_a_budget_from_its_route() -> None:
    model = "unlisted-local-model"
    assert usable_tokens(model, 4096, 0, budget=65_536) == 61_440
    with pytest.raises(ValueError, match="No request budget configured"):
        usable_tokens(model, 4096, 0)


@pytest.mark.parametrize(("model", "size"), [("gpt-6-luna", 250_000), (DEEPSEEK, 600_000)])
def test_each_model_compresses_at_its_own_size_or_the_default(
    model: str, size: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    models = tmp_path / "models.yaml"
    models.write_text(
        f"llm:\n  model: {model}\n  effort:\n    run: high\n    compression_summary: high\n"
        "    memory_upkeep: high\n    title: none\n    rolodex: low\n    vision: medium\n"
        f"  compress_at_tokens:\n    default: 250000\n    {DEEPSEEK}: 600000\n"
    )
    monkeypatch.setattr(paths, "models_file", lambda: models)
    assert config.language_model().compress_at_tokens == size


@pytest.mark.parametrize(
    ("model", "vision", "run"), [("gpt-6-luna", "medium", "high"), (DEEPSEEK, "low", "high")]
)
def test_a_model_takes_its_own_efforts_over_the_default_ones(
    model: str, vision: str, run: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    models = tmp_path / "models.yaml"
    models.write_text(
        f"llm:\n  model: {model}\n  effort:\n    run: high\n    compression_summary: high\n"
        "    memory_upkeep: high\n    title: none\n    rolodex: low\n    vision: medium\n"
        f"    models:\n      {DEEPSEEK}:\n        vision: low\n"
        "  compress_at_tokens: 250000\n"
    )
    monkeypatch.setattr(paths, "models_file", lambda: models)

    efforts = config.language_model().effort

    assert (efforts.vision, efforts.run, efforts.title) == (vision, run, "none")


def test_the_shipped_deepseek_efforts_are_lunas_but_pictures_at_low(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, shipped_models: Path
) -> None:
    shipped = shipped_models.read_text()
    models = tmp_path / "shipped.yaml"
    efforts: dict[str, Efforts] = {}
    for model in ("gpt-6-luna", DEEPSEEK):
        models.write_text(shipped.replace("  model: ", f"  model: {model} #", 1))
        monkeypatch.setattr(paths, "models_file", lambda: models)
        efforts[model] = config.language_model().effort
        monkeypatch.undo()

    assert (
        efforts[DEEPSEEK].vision,
        efforts[DEEPSEEK].background_run,
        efforts[DEEPSEEK].subagent_run,
    ) == ("low", "low", "low")
    assert (
        replace(efforts[DEEPSEEK], vision="medium", background_run="medium", subagent_run="medium")
        == efforts["gpt-6-luna"]
    )


def test_a_model_no_api_serves_cannot_be_run() -> None:
    with pytest.raises(ValueError, match="No API configured for model 'gpt-9'"):
        api_of("gpt-9")


@pytest.mark.parametrize(
    ("model", "key_name", "address"),
    [
        ("gpt-6-luna", "OPENAI_API_KEY", "https://api.openai.com/v1/"),
        (KIMI, "MOONSHOT_API_KEY", "https://api.moonshot.ai/v1/"),
        (DEEPSEEK, "DEEPSEEK_API_KEY", "https://api.deepseek.com"),
    ],
)
def test_the_client_goes_to_the_models_api_with_its_key(
    model: str, key_name: str, address: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(key_name, "sk-test")

    client = client_from_config(model)

    assert client is not None
    assert (client.api_key, str(client.base_url)) == ("sk-test", address)


def test_without_its_apis_key_there_is_no_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    monkeypatch.delenv("MOONSHOT_API_KEY", raising=False)

    assert client_from_config(KIMI) is None


async def test_without_a_client_a_kimi_call_logs_kimis_missing_key_and_tells_the_user_plainly(
    caplog: pytest.LogCaptureFixture,
) -> None:
    transport = OpenAITransport(None, model=KIMI, profile="dana")

    with pytest.raises(ModelError, match="Atlas's model isn't set up on its server yet"):
        await transport.reply(_request())
    assert "MOONSHOT_API_KEY is missing for Kimi" in caplog.text


async def test_a_missing_key_is_named_for_the_server_and_never_in_the_users_words() -> None:
    transport = OpenAITransport(None, model=KIMI, profile="dana")

    with pytest.raises(ModelNotSetUp) as raised:
        await transport.reply(_request())

    assert raised.value.cause == "Kimi's key MOONSHOT_API_KEY is missing on the server"
    assert "MOONSHOT_API_KEY" not in str(raised.value)


@pytest.mark.parametrize(
    ("status", "cause"),
    [
        (401, "DeepSeek refused the server's key DEEPSEEK_API_KEY"),
        (402, "DeepSeek's account (key DEEPSEEK_API_KEY) is out of credit"),
    ],
)
async def test_a_refused_key_or_an_empty_account_is_named_for_the_server(
    status: int, cause: str, fake_openai: FakeOpenAI
) -> None:
    fake_openai.fail(status, message="Insufficient Balance")
    transport = OpenAITransport(fake_openai.client(), model=DEEPSEEK, profile="dana")

    with pytest.raises(ModelNotSetUp) as raised:
        await transport.reply(_request())

    assert raised.value.cause == cause
    assert "DEEPSEEK_API_KEY" not in str(raised.value)


@pytest.mark.parametrize(
    ("effort", "sent"),
    [("none", "low"), ("low", "low"), ("medium", "high"), ("high", "high"), ("xhigh", "max")],
)
async def test_kimi_is_asked_for_its_own_effort_and_no_encrypted_reasoning_or_summaries(
    effort: Effort, sent: str, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Acme.")
    transport = OpenAITransport(fake_openai.client(), model=KIMI, profile="dana")

    await transport.reply(_request(effort))

    body = fake_openai.requests[0]
    assert body["model"] == KIMI
    assert body["reasoning"] == {"effort": sent}
    assert "include" not in body
    assert body["prompt_cache_key"] == "dana:chat"


async def test_openai_is_still_asked_for_encrypted_reasoning_and_summaries(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Acme.")
    transport = OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana")

    await transport.reply(_request("medium"))

    body = fake_openai.requests[0]
    assert body["reasoning"] == {"effort": "medium", "summary": "auto"}
    assert body["include"] == ["reasoning.encrypted_content"]


async def test_a_kimi_call_that_may_call_no_tool_is_sent_without_tools(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("40 seats.")
    fake_openai.reply("40 seats.")
    tool = {"type": "function", "name": "look_up_account", "parameters": {"type": "object"}}
    wrap_up = replace(_request(), tools=[tool], calls_allowed=False)

    await OpenAITransport(fake_openai.client(), model=KIMI, profile="dana").reply(wrap_up)
    await OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana").reply(wrap_up)

    kimi, openai = fake_openai.requests
    assert ("tools" in kimi, "tool_choice" in kimi) == (False, False)
    assert (openai["tools"], openai["tool_choice"]) == ([tool], "none")


async def test_kimis_reasoning_text_is_resent_whole_with_the_reply_it_came_with(
    fake_openai: FakeOpenAI,
) -> None:
    thought = "Acme renews in March, before Globex."
    fake_openai.reply(Reasoning("", summary=(thought,), plain=True), "Acme.")
    fake_openai.reply("Then Globex.")
    transport = OpenAITransport(fake_openai.client(), model=KIMI, profile="dana")
    asked = Message("user", "Who renews first?")

    first = await transport.reply(_request(summary=False, history=[asked]))
    await transport.reply(_request(history=[asked, first.message(), Message("user", "And next?")]))

    resent = [item for item in fake_openai.requests[1]["input"] if item["type"] == "reasoning"]
    assert [item["summary"] for item in resent] == [[{"type": "summary_text", "text": thought}]]
    assert "encrypted_content" not in resent[0]


async def test_openais_encrypted_reasoning_is_resent_without_its_summary(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(Reasoning("enc-1", summary=("**Checking renewals**",)), "Acme.")
    fake_openai.reply("Then Globex.")
    transport = OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana")
    asked = Message("user", "Who renews first?")

    first = await transport.reply(_request(history=[asked]))
    await transport.reply(_request(history=[asked, first.message(), Message("user", "And next?")]))

    resent = [item for item in fake_openai.requests[1]["input"] if item["type"] == "reasoning"]
    assert [(item["encrypted_content"], item["summary"]) for item in resent] == [("enc-1", [])]


async def test_kimis_input_too_long_error_is_a_context_overflow(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.fail(400, message="Input token length too long")
    transport = OpenAITransport(fake_openai.client(), model=KIMI, profile="dana")

    with pytest.raises(ContextOverflow, match="too long for Atlas to take in") as overflow:
        await transport.reply(_request())
    assert overflow.value.status == 400


async def test_deepseek_is_asked_for_its_own_effort_and_no_thinking_at_effort_none() -> None:
    fake = FakeOpenAI()
    fake.reply("Acme.")
    fake.reply("Acme.")
    transport = OpenAITransport(fake.client(), model=DEEPSEEK, profile="dana")

    await transport.reply(_request("none"))
    await transport.reply(_request("medium"))

    assert [body["reasoning"] for body in fake.requests] == [
        {"effort": "none"},
        {"effort": "high"},
    ]
    assert "include" not in fake.requests[1]


async def test_deepseeks_reasoning_text_streams_to_the_step_line_and_is_resent_whole(
    fake_openai: FakeOpenAI,
) -> None:
    thought = "Acme renews in March, before Globex."
    fake_openai.reply(Reasoning("", summary=(thought,), as_text=True), "Acme.")
    fake_openai.reply("Then Globex.")
    transport = OpenAITransport(fake_openai.client(), model=DEEPSEEK, profile="dana")
    asked = Message("user", "Who renews first?")

    parts = [part async for part in transport.stream(_request(summary=False, history=[asked]))]
    first = parts[-1]
    assert isinstance(first, ModelReply)
    await transport.reply(_request(history=[asked, first.message(), Message("user", "And next?")]))

    resent = [item for item in fake_openai.requests[1]["input"] if item["type"] == "reasoning"]
    assert [part.text for part in parts if isinstance(part, ReasoningThought)] == [thought]
    assert [item["content"] for item in resent] == [[{"type": "reasoning_text", "text": thought}]]


async def test_deepseeks_reasoning_text_is_kept_in_the_calls_trace(fake_openai: FakeOpenAI) -> None:
    thought = "Acme renews in March, before Globex."
    fake_openai.reply(Reasoning("", summary=(thought,), as_text=True), "Acme.")
    transport = OpenAITransport(fake_openai.client(), model=DEEPSEEK, profile="dana")
    with closing(connect()) as database:
        sessions.create_session(database, "thinking", source="chat", model=DEEPSEEK, now=1)
        message = sessions.add_message(database, "thinking", Message("user", "Who first?"), now=1)
        running = runs.begin(
            database,
            session_id="thinking",
            task_id=None,
            trigger="chat",
            toolset="chat",
            surface="chat",
            prompt_version=None,
            model=DEEPSEEK,
            now=1,
            start=runs.Start(message, [], {}),
        )
        token = runs.current.set(running)
        try:
            await transport.reply(_request(summary=False))
        finally:
            runs.current.reset(token)

        [call] = traces.calls(database, running.id)
    assert call.output.reasoning == [thought] and not call.output.reasoning_unavailable


def _tool_turn(reasoning_model: str | None) -> list[Message]:
    called = Message(
        "assistant",
        "",
        tool_calls=[ToolCall("call-1", "look_up_account", '{"name": "Acme"}')],
        reasoning_items=(
            [{"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "enc-1"}]
            if reasoning_model
            else []
        ),
        reasoning_model=reasoning_model,
    )
    looked_up = Message("tool", "Acme renews on 1 December.", tool_call_id="call-1")
    looked_up = replace(looked_up, tool_name="look_up_account")
    return [Message("user", "When does Acme renew?"), called, looked_up]


@pytest.mark.parametrize("earlier", ["gpt-6-luna", None])
async def test_deepseek_is_sent_a_placeholder_thought_before_calls_another_model_made(
    earlier: str | None, fake_openai: FakeOpenAI
) -> None:
    # DeepSeek refuses a call without its reasoning text, or with an empty one, with a 400.
    fake_openai.reply("1 December.")
    transport = OpenAITransport(fake_openai.client(), model=DEEPSEEK, profile="dana")

    await transport.reply(_request(history=_tool_turn(earlier)))

    sent = fake_openai.requests[0]["input"]
    kinds = [item["type"] for item in sent]
    assert kinds == ["message", "reasoning", "function_call", "function_call_output"]
    [text] = [part["text"] for part in sent[1]["content"]]
    assert text.strip()
    assert "encrypted_content" not in sent[1]


@pytest.mark.parametrize("model", ["gpt-6-luna", KIMI])
async def test_other_apis_are_sent_another_models_calls_without_a_placeholder(
    model: str, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("1 December.")
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")

    await transport.reply(_request(history=_tool_turn(DEEPSEEK)))

    kinds = [item["type"] for item in fake_openai.requests[0]["input"]]
    assert kinds == ["message", "function_call", "function_call_output"]


@pytest.mark.parametrize(
    ("created", "cost"),
    [
        # A Tuesday at 02:00 UTC is DeepSeek's peak; a Saturday at 02:00 is off-peak, half.
        (datetime(2026, 10, 27, 2, tzinfo=UTC), 0.30 + 0.006 + 1.20),
        (datetime(2026, 10, 31, 2, tzinfo=UTC), (0.30 + 0.006 + 1.20) / 2),
    ],
)
async def test_a_deepseek_call_costs_what_deepseek_charges_when_it_took_the_call(
    created: datetime, cost: float, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fake_module, "time", SimpleNamespace(time=created.timestamp))
    fake_openai.reply(
        "Acme.",
        usage=Usage(
            input_tokens=2_000_000,
            cached_tokens=1_000_000,
            cache_write_tokens=0,
            output_tokens=1_000_000,
        ),
    )
    transport = OpenAITransport(fake_openai.client(), model=DEEPSEEK, profile="dana")

    reply = await transport.reply(_request())

    assert reply.usage.cost_usd == pytest.approx(cost)


async def test_deepseek_is_told_a_stable_anonymous_id_for_each_profile(
    fake_openai: FakeOpenAI,
) -> None:
    # DeepSeek keeps each `user` id's prompt cache and scheduling apart.
    for _ in range(3):
        fake_openai.reply("Acme.")
    for profile in ("dana", "dana", "sam"):
        await OpenAITransport(fake_openai.client(), model=DEEPSEEK, profile=profile).reply(
            _request()
        )

    dana, again, sam = (body["user"] for body in fake_openai.requests)
    assert dana == again != sam
    assert re.fullmatch(r"[a-zA-Z0-9_-]{1,512}", dana)
    assert "dana" not in dana and "sam" not in sam


@pytest.mark.parametrize("model", ["gpt-6-luna", KIMI])
async def test_other_apis_are_told_no_user_id(model: str, fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Acme.")

    await OpenAITransport(fake_openai.client(), model=model, profile="dana").reply(_request())

    assert "user" not in fake_openai.requests[0]


async def test_an_api_out_of_credit_says_so_plainly_is_not_retried_and_is_logged(
    fake_openai: FakeOpenAI, caplog: pytest.LogCaptureFixture
) -> None:
    # DeepSeek's answer to an empty balance.
    fake_openai.fail(402, message="Insufficient Balance")
    transport = OpenAITransport(fake_openai.client(), model=DEEPSEEK, profile="dana")

    with pytest.raises(ModelError) as raised:
        await transport.reply(_request())

    assert str(raised.value) == (
        "Atlas's AI service is out of credit. That's on our side, not something you did."
    )
    assert raised.value.retryable is False
    [logged] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert "DeepSeek" in logged.getMessage() and "DEEPSEEK_API_KEY" in logged.getMessage()


async def test_deepseeks_maximum_context_length_error_is_a_context_overflow(
    fake_openai: FakeOpenAI,
) -> None:
    # DeepSeek's own words, as scripts/probe_model.py read them.
    said = (
        "This model's maximum context length is 1048576 tokens. However, you requested 1380105 "
        "tokens (1380005 in the messages, 100 in the completion)."
    )
    fake_openai.fail(400, message=said)
    transport = OpenAITransport(fake_openai.client(), model=DEEPSEEK, profile="dana")

    with pytest.raises(ContextOverflow, match="too long for Atlas to take in") as overflow:
        await transport.reply(_request())
    assert overflow.value.status == 400
