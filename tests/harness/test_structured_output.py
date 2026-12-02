"""The transport's request: with an output schema it asks OpenAI for JSON that fits it (strict),
and the reply's text is that JSON; an error says its HTTP status; a note goes last, as the
developer's; the cache key names the profile and the request's scope."""

import json
from dataclasses import replace

import pytest

from atlas.harness.openai_transport import ModelError, ModelRequest, OpenAITransport, OutputSchema
from atlas.store.sessions import Message
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

KIND = OutputSchema(
    "kind",
    {
        "type": "object",
        "properties": {"kind": {"type": "string", "enum": ["work_document", "personal"]}},
        "required": ["kind"],
        "additionalProperties": False,
    },
)


def _request(output: OutputSchema | None = KIND) -> ModelRequest:
    return ModelRequest(
        "Sort the file.",
        [Message("user", "File: ~/x.pdf")],
        "low",
        100,
        output=output,
        cache_scope="sorting",
    )


async def test_a_request_with_an_output_schema_asks_for_strict_json_that_fits_it(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply({"kind": "personal"})
    transport = OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana")

    reply = await transport.reply(_request())

    assert fake_openai.requests[0]["text"] == {
        "format": {"type": "json_schema", "name": "kind", "schema": KIND.schema, "strict": True}
    }
    assert json.loads(reply.text) == {"kind": "personal"}


async def test_a_request_without_one_asks_for_no_format(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Personal.")
    transport = OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana")

    await transport.reply(_request(output=None))

    assert "text" not in fake_openai.requests[0]


async def test_a_scripted_reply_off_the_schema_fails_as_strict_output_never_would(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply({"kind": "novel"})
    transport = OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana")

    # The user reads plain words; the model's own reason stays in the call's Trace.
    with pytest.raises(ModelError, match="couldn't take this request") as failed:
        await transport.reply(_request())
    assert failed.value.status == 400


async def test_a_failed_call_says_its_http_status(fake_openai: FakeOpenAI) -> None:
    fake_openai.fail(500)
    fake_openai.fail(400)
    transport = OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana")

    statuses: list[int | None] = []
    for _ in range(2):
        with pytest.raises(ModelError) as failed:
            await transport.reply(_request())
        statuses.append(failed.value.status)

    assert statuses == [500, 400]


async def test_a_note_goes_after_the_history_as_the_developers_and_the_key_names_the_scope(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Sorted.")
    transport = OpenAITransport(fake_openai.client(), model="gpt-6-luna", profile="dana")

    await transport.reply(replace(_request(None), note="Steps done: 2"))

    sent = fake_openai.requests[-1]
    assert sent["input"][-1] == {"type": "message", "role": "developer", "content": "Steps done: 2"}
    assert sent["input"][0]["role"] == "user"
    assert sent["prompt_cache_key"] == "dana:sorting"
