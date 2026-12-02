"""A model call's limits, the same on every model API: what is reserved for it before it is sent,
how long it may wait to connect, start and keep answering, what a busy API asked of the wait
before trying again, and how a reply cut short ends."""

import asyncio
from contextlib import closing

import openai
import pytest

from atlas import config, paths
from atlas.harness.openai_transport import (
    ModelError,
    ModelRequest,
    OpenAITransport,
    OutputLimitReached,
    TextDelta,
    client_from_config,
)
from atlas.harness.pricing import price_of
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.fakes.fake_openai import FakeOpenAI, Hold, Quiet, Reasoning
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

MODELS = ["gpt-6-luna", "kimi-k3.1-pro", "deepseek-flash"]


def _request(history: list[Message] | None = None) -> ModelRequest:
    return ModelRequest(
        "Help the user.",
        history or [Message("user", "Who renews first?")],
        "high",
        1_000,
        cache_scope="chat",
    )


@pytest.mark.parametrize("model", MODELS)
def test_the_cost_reserved_before_a_call_counts_its_tokens_not_its_bytes(
    model: str, fake_openai: FakeOpenAI
) -> None:
    # 400,000 characters of words are about 100,000 tokens (four characters a token); the
    # encrypted reasoning beside them is priced by the API's own count once it answers.
    words = "Acme renews in March. " * 18_182
    reasoning = {"type": "reasoning", "id": "rs_1", "encrypted_content": "x" * 400_000}
    history = [
        Message("user", words),
        Message("assistant", "Noted.", reasoning_items=[reasoning], reasoning_model=model),
        Message("user", "Who renews first?"),
    ]
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")
    price = price_of(model)

    def cost(input_tokens: int) -> float:
        # The answer's budget plus the reasoning headroom every call is given.
        return price.bill(
            input_tokens=input_tokens,
            cached_tokens=0,
            cache_write_tokens=0,
            output_tokens=1_000 + 16_000,
            reasoning_tokens=0,
        ).cost_usd

    reserved = transport.estimated_cost(_request(history))

    assert cost(100_000) <= reserved <= cost(105_000)


def _limits(**seconds: float) -> None:
    lines = "".join(f"  {name}: {value}\n" for name, value in seconds.items())
    paths.config_file().write_text(f"execution:\n{lines}")


@pytest.mark.parametrize("model", MODELS)
def test_the_client_waits_its_set_time_to_connect_and_between_bytes(
    model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def secret(name: str) -> str:
        return "sk-test"

    monkeypatch.setattr(config, "secret", secret)
    _limits(model_connect_seconds=7, model_idle_seconds=90)

    client = client_from_config(model)

    assert client is not None and isinstance(client.timeout, openai.Timeout)
    assert (client.timeout.connect, client.timeout.read) == (7, 90)


@pytest.mark.parametrize("model", MODELS)
async def test_a_model_that_never_starts_answering_fails_in_time_as_worth_trying_again(
    model: str, fake_openai: FakeOpenAI
) -> None:
    _limits(model_first_token_seconds=0.2)
    fake_openai.reply(Hold(), "Acme.")
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")

    with pytest.raises(ModelError) as raised:
        await asyncio.wait_for(transport.reply(_request()), timeout=HANG_GUARD)

    assert raised.value.retryable and raised.value.status is None
    assert raised.value.failure == "too_slow"
    assert str(raised.value) == "Atlas's model took too long to answer. Try again in a moment."


@pytest.mark.parametrize("model", MODELS)
async def test_a_model_that_stops_partway_fails_in_time_as_worth_trying_again(
    model: str, fake_openai: FakeOpenAI
) -> None:
    _limits(model_idle_seconds=0.2)
    fake_openai.reply("Acme renews", Hold(), " in March.")
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")
    streamed: list[str] = []

    with pytest.raises(ModelError) as raised:
        async with asyncio.timeout(HANG_GUARD):
            async for part in transport.stream(_request()):
                if isinstance(part, TextDelta):
                    streamed.append(part.text)

    assert streamed == ["Acme renews"]
    assert raised.value.retryable and raised.value.status is None
    assert raised.value.failure == "too_slow"
    assert str(raised.value) == "Atlas's model took too long to answer. Try again in a moment."


@pytest.mark.parametrize("model", MODELS)
async def test_keep_alive_lines_keep_a_call_going_once_the_model_has_begun(
    model: str, fake_openai: FakeOpenAI
) -> None:
    _limits(model_first_token_seconds=0.3, model_idle_seconds=0.3)
    fake_openai.reply("Acme", Quiet(1, keep_alive=0.05), " renews.")
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")

    reply = await asyncio.wait_for(transport.reply(_request()), timeout=HANG_GUARD)

    assert reply.text == "Acme renews."


@pytest.mark.parametrize("model", MODELS)
async def test_keep_alive_lines_never_hold_a_call_past_its_deadline_to_begin(
    model: str, fake_openai: FakeOpenAI
) -> None:
    # DeepSeek keeps a request waiting in its queue alive with `: keep-alive` comments for up to
    # 10 minutes; live 2026-11-07 a chat sat on one for 5 minutes. The wait to begin is a deadline
    # from sending, as Grok Bot's `firstTokenDeadlineMs` is.
    _limits(model_first_token_seconds=0.3, model_idle_seconds=5)
    fake_openai.reply(Quiet(2, keep_alive=0.05), "Acme renews.")
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")

    with pytest.raises(ModelError) as raised:
        await asyncio.wait_for(transport.reply(_request()), timeout=HANG_GUARD)

    assert raised.value.retryable
    assert str(raised.value) == "Atlas's model took too long to answer. Try again in a moment."


async def test_a_run_hears_the_models_events_but_not_a_keep_alive_while_it_waits_to_begin(
    fake_openai: FakeOpenAI,
) -> None:
    # A request DeepSeek keeps waiting with `: keep-alive` lines hasn't begun: a run told only of
    # events can see it stuck (control.STUCK_SECONDS), and a quiet thinker is told it thinks.
    fake_openai.reply(Quiet(0.3, keep_alive=0.05), "Acme", " renews.")
    transport = OpenAITransport(fake_openai.client(), model="deepseek-flash", profile="dana")
    heard: list[tuple[float, str]] = []
    began = asyncio.get_running_loop().time()

    def note(silence: str) -> None:
        heard.append((asyncio.get_running_loop().time() - began, silence))

    parts = [part async for part in transport.stream(_request(), heard=note)]

    assert [part.text for part in parts if isinstance(part, TextDelta)] == ["Acme", " renews."]
    # The response's opening events come at once; the six keep-alive lines after them are none.
    assert not [at for at, _ in heard if 0.03 < at < 0.2]
    assert heard[-1][1] == "idle"

    fake_openai.reply(Reasoning("enc-1", hold=Quiet(0.1)), "Acme.")
    quiet = OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana")
    heard.clear()
    _ = [part async for part in quiet.stream(_request(), heard=note)]
    assert "thinking" in [silence for _, silence in heard]


async def test_a_model_thinking_without_streaming_its_thoughts_is_not_cut_at_the_idle_limit(
    fake_openai: FakeOpenAI,
) -> None:
    # OpenAI streams no reasoning, and summaries only now and then or (refused) never: a model
    # thinking is quiet until it has thought, given its own thinking limit.
    _limits(model_first_token_seconds=0.5, model_idle_seconds=0.3, model_thinking_seconds=0.8)
    fake_openai.reply(Reasoning("enc-1", hold=Quiet(0.6)), "Acme renews in March.")
    transport = OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana")

    reply = await asyncio.wait_for(transport.reply(_request()), timeout=HANG_GUARD)

    assert reply.text == "Acme renews in March."
    assert fake_openai.read_timeouts[-1] is not None and fake_openai.read_timeouts[-1] >= 0.8


@pytest.mark.parametrize("model", ["kimi-k3.1-pro", "deepseek-flash"])
async def test_a_model_that_streams_its_thinking_and_goes_quiet_is_cut_at_the_idle_limit(
    model: str, fake_openai: FakeOpenAI
) -> None:
    _limits(model_first_token_seconds=0.5, model_idle_seconds=0.3)
    fake_openai.reply(Reasoning("enc-1", hold=Quiet(2)), "Acme renews in March.")
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")

    with pytest.raises(ModelError) as raised:
        await asyncio.wait_for(transport.reply(_request()), timeout=HANG_GUARD)

    assert raised.value.retryable


async def test_a_quiet_thought_past_its_limit_is_traced_as_stalled_thinking(
    fake_openai: FakeOpenAI,
) -> None:
    _limits(model_first_token_seconds=0.2, model_idle_seconds=0.2, model_thinking_seconds=0.4)
    fake_openai.reply(Reasoning("enc-1", hold=Quiet(3)), "Acme.")
    with closing(connect()) as database:
        transport = OpenAITransport(
            fake_openai.client(), model="gpt-6-luna", profile="dana", database=database
        )
        with pytest.raises(ModelError) as raised:
            await asyncio.wait_for(transport.reply(_request()), timeout=HANG_GUARD)
        [(status, code, said)] = database.execute(
            "SELECT status, error_code, error_message FROM trace_calls"
        ).fetchall()

    assert raised.value.retryable
    assert (status, code) == ("failed", "stalled:thinking")
    assert "OpenAI sent nothing for 0.4 s" in said


async def test_a_stalled_call_is_traced_as_failed_with_how_long_it_sent_nothing(
    fake_openai: FakeOpenAI,
) -> None:
    _limits(model_first_token_seconds=0.2)
    fake_openai.reply(Hold(), "Acme.")
    with closing(connect()) as database:
        transport = OpenAITransport(
            fake_openai.client(), model="deepseek-flash", profile="dana", database=database
        )
        with pytest.raises(ModelError):
            await asyncio.wait_for(transport.reply(_request()), timeout=HANG_GUARD)
        [(status, code, said)] = database.execute(
            "SELECT status, error_code, error_message FROM trace_calls"
        ).fetchall()

    assert (status, code) == ("failed", "stalled:first-token")
    assert "DeepSeek sent nothing" in said


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize(
    ("headers", "seconds"),
    [({"retry-after": "30"}, 30.0), ({"retry-after-ms": "1500"}, 1.5), ({}, None)],
)
async def test_a_busy_apis_asked_wait_comes_with_its_error(
    model: str, headers: dict[str, str], seconds: float | None, fake_openai: FakeOpenAI
) -> None:
    fake_openai.fail(429, message="Rate limit reached for requests", headers=headers)
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")

    with pytest.raises(ModelError) as raised:
        await transport.reply(_request())

    assert raised.value.retryable
    assert raised.value.retry_after == seconds


@pytest.mark.parametrize("model", MODELS)
async def test_a_reply_stopped_at_its_output_limit_says_so_and_is_not_retried_later(
    model: str, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Acme renews in", incomplete="max_output_tokens")
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")

    with pytest.raises(OutputLimitReached) as raised:
        await transport.reply(_request())

    assert str(raised.value) == "Atlas's reply was cut off before it finished."
    assert not raised.value.retryable


@pytest.mark.parametrize("model", MODELS)
async def test_a_stream_cut_with_no_answer_is_worth_trying_again(
    model: str, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Acme renews in", cut=True)
    transport = OpenAITransport(fake_openai.client(), model=model, profile="dana")

    with pytest.raises(ModelError) as raised:
        await transport.reply(_request())

    assert not isinstance(raised.value, OutputLimitReached)
    assert raised.value.retryable
    assert str(raised.value) == "Atlas's reply was cut off before it finished."
