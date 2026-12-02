"""Live probe of a model on its Model API (OpenAI, Kimi, DeepSeek) through Atlas's own transport:
the calls Atlas makes, made for real.

Run by hand with a real key, never from scripts/check or the tests; it sends only fake data, in
a throwaway ATLAS_HOME, and costs well under a dollar:

    OPENAI_API_KEY=sk-... uv run python scripts/probe_model.py --model gpt-6-luna
    MOONSHOT_API_KEY=sk-... uv run python scripts/probe_model.py --model kimi-k3.1-pro
    DEEPSEEK_API_KEY=sk-... uv run python scripts/probe_model.py --model deepseek-flash

Each check prints PASS or FAIL with what came back and the call's usage:
- a plain answer with a developer note;
- a title-sized answer at the lowest effort;
- strict JSON;
- a tool call among all of chat's real tool definitions, answered and finished with the model's
  reasoning resent;
- a wrap-up asked to call no tool;
- a turn whose tool call another model made (a chat switched mid-task), answered;
- a picture at low effort;
- a long prefix read back from the cache.

- a request over the context window is refused in words the transport reads as an overflow.

For DeepSeek it also checks:
- a call resent with an empty reasoning text is refused, which is why the transport sends a
  placeholder thought;
- the account's balance can be read.
Every DeepSeek call carries the profile's anonymous `user` id.
"""

import asyncio
import base64
import os
import struct
import sys
import tempfile
import uuid
import zlib
from collections.abc import Callable, Sequence

# Before atlas is imported: a throwaway home, so nothing touches a real profile.
os.environ["ATLAS_HOME"] = tempfile.mkdtemp(prefix="atlas-model-probe-")

import httpx
import openai

from atlas.config import Effort
from atlas.harness import responses_errors
from atlas.harness.model_apis import api_of
from atlas.harness.openai_transport import (
    ModelError,
    ModelReply,
    ModelRequest,
    OpenAITransport,
    OutputSchema,
    ReasoningThought,
    client_from_config,
)
from atlas.model_balance import balance_said
from atlas.pictures import Picture
from atlas.store.sessions import JsonObject, Message, ToolCall
from atlas.tools import registry
from atlas.tools.step_words import thought_line


def _red_square() -> str:
    """Base64 of a 128x128 red PNG: a single pixel is too small for the model to see its colour."""
    rows = b"".join(b"\x00" + bytes((220, 20, 20)) * 128 for _ in range(128))

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        return struct.pack(">I", len(data)) + kind + data + crc

    header = struct.pack(">IIBBBBB", 128, 128, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows))
    return base64.b64encode(png + chunk(b"IEND", b"")).decode()


LOOK_UP: JsonObject = {
    "type": "function",
    "name": "look_up_account",
    "description": "Look up one account in the user's CRM by its company name.",
    "parameters": {
        "type": "object",
        "properties": {"company": {"type": "string"}},
        "required": ["company"],
    },
    "strict": False,
}
FAKE_ACCOUNTS = "\n".join(
    f"Account {n:03d}: Northwind Freight {n}, {10 + n} seats, renews in month {n % 12 + 1}, "
    f"champion Dana Ruiz {n}, last touch was a pricing call about the pilot."
    for n in range(1, 121)
)


def main() -> int:
    model = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else "kimi-k3.1-pro"
    client = client_from_config(model)
    if client is None:
        key_name = api_of(model).key_name
        print(f"Set {key_name} to run this probe: it calls the real API and costs cents.")
        return 2
    transport = OpenAITransport(client, model=model, profile=f"model-probe-{uuid.uuid4().hex[:6]}")
    print(f"Probing {model} on {api_of(model).name}'s Responses API through Atlas's transport\n")
    results = asyncio.run(_checks(transport, client))
    print(f"\n{sum(results)} of {len(results)} checks passed, ${sum(SPENT):.4f} spent")
    return 0 if all(results) else 1


# Each reply's cost, at the rates in force when it was sent.
SPENT: list[float] = []


async def _checks(transport: OpenAITransport, client: openai.AsyncOpenAI) -> list[bool]:
    results = [
        await _answer_with_a_developer_note(transport),
        await _title_at_the_lowest_effort(transport),
        await _strict_json(transport),
        await _tool_loop_among_chats_tools(transport),
        await _another_models_tool_call(transport),
        await _picture(transport),
        await _cached_prefix(transport),
    ]
    results.append(await _overflow_read_as_one(transport.model, client))
    api = api_of(transport.model)
    if api.reasoning_with_calls:
        results.append(await _empty_reasoning_refused(transport.model, client))
    if api.balance_path:
        results.append(_balance(transport.model))
    return results


async def _answer_with_a_developer_note(transport: OpenAITransport) -> bool:
    label = "a run-shaped call answers, heeding the developer note, and streams its reasoning"
    request = _request(
        [Message("user", "Which of my accounts renews first: Acme (May) or Globex (March)?")],
        note="Answer in one short sentence and end it with the word 'Done'.",
        reasoning_summary="auto",
    )
    reply, thoughts = await _streamed(transport, request)
    if reply is None:
        return _failed(label, thoughts)
    first = thought_line(thoughts[0]) if thoughts else ""
    print(f"   step line would show: {first!r} ({len(thoughts)} reasoning parts)")
    return _report(label, "globex" in reply.text.lower() and "done" in reply.text.lower(), reply)


async def _title_at_the_lowest_effort(transport: OpenAITransport) -> bool:
    label = "a 64-token title at the lowest effort comes back whole"
    request = ModelRequest(
        "Name this chat in 3 to 7 words. Reply with the name only.",
        [Message("user", "Follow up with Priya about Q3 pilot pricing")],
        "none",
        64,
        cache_scope="title",
    )
    return await _replied(transport, request, label, lambda text: 0 < len(text.split()) <= 10)


async def _strict_json(transport: OpenAITransport) -> bool:
    label = "strict structured output returns JSON that fits the schema"
    schema = OutputSchema(
        "kind",
        {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["work_document", "personal"]},
                "reason": {"type": ["string", "null"]},
            },
            "required": ["kind", "reason"],
            "additionalProperties": False,
        },
    )
    request = ModelRequest(
        "Sort the file the user names.",
        [Message("user", "File: ~/Documents/Acme MSA redline v3.pdf")],
        "low",
        200,
        output=schema,
        cache_scope="reading",
    )
    return await _replied(transport, request, label, lambda text: '"work_document"' in text)


async def _tool_loop_among_chats_tools(transport: OpenAITransport) -> bool:
    tools = [*registry.definitions("chat"), LOOK_UP]
    label = f"among chat's {len(tools) - 1} real tools it calls one, then answers from its result"
    asked = Message("user", "When does Acme renew? Use look_up_account.")
    first, trouble = await _streamed(transport, _request([asked], tools=tools))
    if first is None:
        return _failed(label, trouble)
    calls = [call for call in first.tool_calls if call.name == "look_up_account"]
    print(f"   it called: {[call.name for call in first.tool_calls]}")
    print(f"   reasoning items kept to resend: {len(first.reasoning_items)}")
    if not calls:
        return _report(label, False, first)
    result = Message(
        "tool",
        '{"company": "Acme", "renews": "2027-03-14", "seats": 40}',
        tool_call_id=calls[0].call_id,
        tool_name="look_up_account",
    )
    history = [asked, first.message(), result]
    second, trouble = await _streamed(transport, _request(history, tools=tools))
    if second is None:
        return _failed(label, trouble)
    answered = _report(label, "2027" in second.text or "march" in second.text.lower(), second)
    wrap_label = "a wrap-up that may call no tool (tool_choice none) answers in words"
    wrap = _request(
        [*history, second.message(), Message("user", "And how many seats?")],
        tools=tools,
        calls_allowed=False,
    )
    wrapped, trouble = await _streamed(transport, wrap)
    if wrapped is None:
        return _failed(wrap_label, trouble)
    return answered & _report(wrap_label, not wrapped.tool_calls and "40" in wrapped.text, wrapped)


async def _another_models_tool_call(transport: OpenAITransport) -> bool:
    label = "a turn whose tool call another model made (a chat switched mid-task) is answered"
    called = Message(
        "assistant",
        "",
        tool_calls=[ToolCall("luna-1", "look_up_account", '{"company": "Acme"}')],
        reasoning_items=[{"type": "reasoning", "id": "rs_luna", "encrypted_content": "enc"}],
        reasoning_model="gpt-6-luna",
    )
    history = [
        Message("user", "When does Acme renew? Use look_up_account."),
        called,
        Message(
            "tool",
            '{"company": "Acme", "renews": "2027-03-14"}',
            tool_call_id="luna-1",
            tool_name="look_up_account",
        ),
    ]
    reply, trouble = await _streamed(transport, _request(history, tools=[LOOK_UP]))
    if reply is None:
        return _failed(label, trouble)
    return _report(label, "2027" in reply.text or "march" in reply.text.lower(), reply)


async def _empty_reasoning_refused(model: str, client: openai.AsyncOpenAI) -> bool:
    label = "a call resent after an empty reasoning text is refused (why there is a placeholder)"
    try:
        await client.responses.create(
            model=model,
            max_output_tokens=200,
            reasoning={"effort": "low"},
            tools=[LOOK_UP],  # pyright: ignore[reportArgumentType] - the tool is the same JSON the SDK's TypedDict describes
            input=[
                {"type": "message", "role": "user", "content": "When does Acme renew?"},
                {
                    "type": "reasoning",
                    "id": "rs_empty",
                    "summary": [],
                    "content": [{"type": "reasoning_text", "text": ""}],
                },
                {
                    "type": "function_call",
                    "call_id": "c1",
                    "name": "look_up_account",
                    "arguments": '{"company": "Acme"}',
                },
                {"type": "function_call_output", "call_id": "c1", "output": "2027-03-14"},
            ],
        )
    except openai.BadRequestError as refused:
        print(f"PASS  {label}\n   error: {refused.message[:160]}\n")
        return True
    print(f"FAIL  {label}\n   it was accepted: the placeholder may no longer be needed\n")
    return False


async def _overflow_read_as_one(model: str, client: openai.AsyncOpenAI) -> bool:
    label = "a request over the context window is refused in words read as an overflow"
    try:
        await client.responses.create(
            model=model,
            max_output_tokens=100,
            reasoning={"effort": "none"},
            input="lorem ipsum dolor sit amet " * 230_000,
        )
    except openai.APIStatusError as refused:
        detail = responses_errors._detail(refused).lower()  # pyright: ignore[reportPrivateUsage] - the probe checks the transport's own reading of a refusal
        read = any(words in detail for words in responses_errors._INPUT_TOO_LONG)  # pyright: ignore[reportPrivateUsage] - the probe checks the transport's own reading of a refusal
        print(f"{'PASS' if read else 'FAIL'}  {label}\n   error: {detail[:160]}\n")
        return read
    print(f"FAIL  {label}\n   it was accepted\n")
    return False


def _balance(model: str) -> bool:
    label = "the account's balance can be read"
    api = api_of(model)
    with httpx.Client(timeout=15) as client:
        said = balance_said(api, os.environ.get(api.key_name), None, client)
    passed = said.startswith(f"{api.name} account: ")
    print(f"{'PASS' if passed else 'FAIL'}  {label}\n   {said.strip()}\n")
    return passed


async def _picture(transport: OpenAITransport) -> bool:
    label = "a picture beside the words is seen at low effort (a red square)"
    request = ModelRequest(
        "Say what colour the picture is, in one word.",
        [Message("user", "What colour is this?")],
        "low",
        50,
        picture=Picture("image/png", _red_square()),
        cache_scope="vision",
    )
    return await _replied(transport, request, label, lambda text: "red" in text.lower())


async def _cached_prefix(transport: OpenAITransport) -> bool:
    label = "a long prompt sent twice is read from the cache the second time"
    instructions = f"Probe {uuid.uuid4()}. Reference notes for a sales team:\n{FAKE_ACCOUNTS}"
    replies: list[ModelReply] = []
    for question in ("Who is account 7's champion?", "Who is account 9's champion?"):
        request = ModelRequest(
            instructions, [Message("user", question)], "low", 50, cache_scope="cache-check"
        )
        try:
            replies.append(await transport.reply(request))
        except ModelError as error:
            return _failed(label, error)
        await asyncio.sleep(2)
    print(f"   first call: cache write {replies[0].usage.cache_write_tokens} tokens")
    return _report(label, replies[1].usage.cached_tokens > 0, replies[1])


def _request(
    history: list[Message],
    *,
    tools: Sequence[JsonObject] = (),
    note: str = "",
    reasoning_summary: str = "none",
    calls_allowed: bool = True,
    effort: Effort = "high",
) -> ModelRequest:
    return ModelRequest(
        "You are Atlas, a sales assistant. Use the tools you are given when asked.",
        history,
        effort,
        400,
        tools=tools,
        cache_scope="run",
        note=note,
        reasoning_summary="auto" if reasoning_summary == "auto" else "none",
        calls_allowed=calls_allowed,
    )


async def _streamed(
    transport: OpenAITransport, request: ModelRequest
) -> tuple[ModelReply | None, list[str]]:
    """The reply and the reasoning parts streamed before it; (None, [error]) when it failed."""
    thoughts: list[str] = []
    try:
        async for part in transport.stream(request):
            if isinstance(part, ReasoningThought):
                thoughts.append(part.text)
            elif isinstance(part, ModelReply):
                return part, thoughts
    except ModelError as error:
        return None, [str(error)]
    return None, ["the stream ended without a reply"]


async def _replied(
    transport: OpenAITransport, request: ModelRequest, label: str, fits: Callable[[str], bool]
) -> bool:
    try:
        reply = await transport.reply(request)
    except ModelError as error:
        return _failed(label, error)
    return _report(label, fits(reply.text), reply)


def _report(label: str, passed: bool, reply: ModelReply) -> bool:
    usage = reply.usage
    SPENT.append(usage.cost_usd)
    print(f"{'PASS' if passed else 'FAIL'}  {label}")
    print(f"   text: {reply.text.strip()[:300]!r}")
    print(
        f"   usage: input {usage.input_tokens}, cached {usage.cached_tokens}, cache write "
        f"{usage.cache_write_tokens}, output {usage.output_tokens} (reasoning "
        f"{usage.reasoning_tokens}), ${usage.cost_usd:.4f}\n"
    )
    return passed


def _failed(label: str, error: object) -> bool:
    print(f"FAIL  {label}\n   error: {error}\n")
    return False


if __name__ == "__main__":
    raise SystemExit(main())
