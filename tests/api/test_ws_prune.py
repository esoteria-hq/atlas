"""Compression prunes before it summarizes (.scratch/context-and-cache/spec.md, Compression and
context size): old tool results become one line and where they are saved, and a repeat becomes a
stub, without a model call; when that is enough, nothing is summarized. One model response's
tool results together stay under 200,000 characters."""

import re
from contextlib import closing

import pytest

from atlas.integrations.tavily import KEY_NAME
from atlas.store import sessions
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_ws_compression import PAST_THE_THRESHOLD
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.fakes.side_calls import is_compression_call


@pytest.fixture(autouse=True)
def key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The server holds a Tavily key, so chat offers WebFetch."""
    monkeypatch.setenv(KEY_NAME, KEY)


def _report(name: str, lines: int) -> str:
    return "\n".join(f"{name} line {n}: revenue grew in region {n}." for n in range(lines))


def test_old_results_become_lines_and_nothing_is_summarized_when_that_is_enough(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    urls = [f"https://acme.com/report-{n}" for n in range(12)]
    for url in urls:
        fake_tavily.page(url, _report(url, 1_000))
    for n, url in enumerate(urls):
        fake_openai.reply(
            ToolCall("WebFetch", {"urls": [url], "max_chars": 50_000}, call_id=f"read-{n}")
        )
    fake_openai.reply(
        ToolCall("WebFetch", {"urls": [urls[0]], "max_chars": 50_000}, call_id="read-again")
    )
    fake_openai.reply("Read all eight.")
    fake_openai.reply("Noted.", usage=PAST_THE_THRESHOLD)
    fake_openai.reply("Region 3 grew most.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Read these eight reports")
    rpc.submit(session_id, "Thanks")

    rpc.submit(session_id, "Which region grew most?")

    assert not any(is_compression_call(body) for body in fake_openai.side_requests)
    outputs = {
        item["call_id"]: item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    }
    shortened = [
        output
        for output in outputs.values()
        if re.fullmatch(r"WebFetch returned [\d,]+ characters \(saved as saved/\S+\.txt\)", output)
    ]
    assert len(shortened) >= 6
    with closing(connect()) as database:
        kept = [
            message.content
            for message in sessions.display_history(database, session_id)
            if message.role == "tool"
        ]
    assert any("report-1 line 900" in content for content in kept)


def test_one_responses_results_stay_under_two_hundred_thousand_characters(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    urls = [f"https://acme.com/long-{n}" for n in range(16)]
    for url in urls:
        fake_tavily.page(url, _report(url, 900))
    fake_openai.reply(
        *(
            ToolCall(
                "WebFetch", {"urls": urls[n : n + 2], "max_chars": 32_000}, call_id=f"pair-{n}"
            )
            for n in range(0, 16, 2)
        )
    )
    fake_openai.reply("Read them.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Read these sixteen reports")

    outputs = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    assert len(outputs) == 8
    assert sum(len(output) for output in outputs) < 200_000
    assert any(output.startswith("[Saved result") for output in outputs)


def test_a_result_the_same_as_a_later_one_becomes_a_stub_naming_that_call() -> None:
    from atlas.harness.prune import pruned
    from atlas.store.sessions import Message, StoredMessage

    page = "Acme pricing: Team $40, Enterprise $1,200. " * 20

    def result(message_id: int, call_id: str, text: str) -> StoredMessage:
        return StoredMessage(
            message_id, Message("tool", text, tool_call_id=call_id, tool_name="WebFetch")
        )

    shorter = pruned(
        "s1",
        [result(1, "first", page), result(2, "short", "ok")],
        [result(3, "again", page)],
        now=1.0,
    )

    assert shorter == [(1, "Same output as the later call again.")]


def test_pages_read_count_toward_the_turns_two_hundred_thousand_characters(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas.store import saved_results

    session_id = rpc.call("session.create")["session_id"]
    fake_openai.reply("Ready.")
    rpc.submit(session_id, "Get ready to read")
    saved = saved_results.save(session_id, "big export", ("x" * 990 + "\n") * 300, now=1.0)
    path = f"saved/{saved.name}.txt"
    fake_openai.reply(
        *(
            ToolCall("Read", {"path": path, "offset": 1 + 32 * n}, call_id=f"page-{n}")
            for n in range(8)
        )
    )
    fake_openai.reply("Read.")

    rpc.submit(session_id, "Read it page by page")

    outputs = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    assert len(outputs) == 8 and len(outputs[0]) > 30_000
    assert sum(len(output) for output in outputs) < 200_000
