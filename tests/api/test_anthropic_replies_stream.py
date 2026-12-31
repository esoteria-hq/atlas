"""On the user's own Anthropic key a reply shows as the model writes it: Atlas asks Anthropic for a
SendToUser's input as it is written (`eager_input_streaming`), which nobody has checked, so words
that turn out never to be sent are taken back."""

import base64
import json
import random
from collections.abc import Iterator
from typing import Any

import pytest

from atlas.harness import own_model
from tests.api.rpc import Rpc
from tests.fakes.fake_model_providers import (
    EAGER,
    FakeProviders,
    Part,
    Stopped,
    StreamError,
    Thinking,
    ToolUse,
)
from tests.fakes.fake_openai import Hold

type Json = dict[str, Any]

CLAUDE_KEY = "sk-ant-api03-the-users-own-key"
ROUTER_KEY = "sk-or-v1-the-users-own-key"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={CLAUDE_KEY, ROUTER_KEY})
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def _chat(rpc: Rpc, provider: str = "anthropic", key: str = CLAUDE_KEY) -> str:
    model = "claude-sonnet-5-5" if provider == "anthropic" else "anthropic/claude-sonnet-5.5"
    rpc.call("model_key.save", {"provider": provider, "model": model, "key": key})
    return rpc.call("session.create")["session_id"]


def _send(*chunks: str | Hold, id: str = "send-1", closed: bool = True) -> ToolUse:
    return ToolUse("SendToUser", id=id, chunks=chunks, closed=closed)


def _of(events: list[Json], kind: str) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == kind]


def _shown(events: list[Json]) -> dict[str, str]:
    """The reply's bubbles as the events leave them on screen, by the call that sent each."""
    shown: dict[str, str] = {}
    for event in events:
        payload = event["payload"]
        match event["type"]:
            case "message.sent_delta":
                call_id = payload["tool_call_id"]
                shown[call_id] = shown.get(call_id, "") + payload["text"]
            case "message.sent_retract":
                del shown[payload["tool_call_id"]]
            case "message.sent":
                shown[payload["tool_call_id"]] = payload["content"]
            case _:
                pass
    return shown


def _asked(providers: FakeProviders) -> list[list[str]]:
    """The tools each call with tools asked to stream eagerly."""
    return [
        [tool["name"] for tool in body["tools"] if tool.get(EAGER)]
        for _, body in providers.requests
        if "tools" in body
    ]


def test_a_reply_shows_while_claude_still_writes_it(rpc: Rpc, providers: FakeProviders) -> None:
    hold = Hold()
    providers.reply(
        Thinking("Acme first."),
        _send('{"content": "Checking ', hold, 'Acme now.", "end_turn": true}'),
    )
    session = _chat(rpc)
    rpc.call("prompt.submit", {"session_id": session, "text": "Check Acme"})
    hold.wait_reached()

    [part] = rpc.call("session.resume", {"session_id": session})["inflight"]["parts"]
    assert (part["tool_call_id"], part["content"]) == ("send-1", "Checking ")

    hold.release()
    events = rpc.events_until_complete(session_id=session)
    assert _shown(events) == {"send-1": "Checking Acme now."}
    assert not _of(events, "message.sent_retract")
    assert _asked(providers) == [["SendToUser"]]


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param((_send('{"content": "Half an ans'),), id="cut-short"),
        pytest.param((_send('{"content": "Whole", "end_turn": true'),), id="never-closed"),
        pytest.param((_send('{"content": "Hello", "cards": "AB12C"}'),), id="against-the-schema"),
    ],
)
def test_a_send_that_isnt_whole_is_taken_back_and_claude_told_so_it_sends_again(
    rpc: Rpc, providers: FakeProviders, broken: tuple[Part, ...]
) -> None:
    providers.reply(*broken)
    providers.reply(_send('{"content": "Whole now.", "end_turn": true}', id="send-2"))
    events = rpc.submit(_chat(rpc), "Check Acme")

    assert _shown(events) == {"send-2": "Whole now."}
    [told] = [
        block
        for turn in providers.requests[-1][1]["messages"]
        for block in turn["content"]
        if block["type"] == "tool_result"
    ]
    assert told["is_error"]


@pytest.mark.parametrize(
    "ending",
    [
        pytest.param((StreamError("overloaded_error"),), id="connection-lost"),
        pytest.param((Stopped("max_tokens"),), id="out-of-room"),
        pytest.param((Stopped("refusal"),), id="declined"),
        pytest.param((Stopped("end_turn"),), id="not-stopped-to-call"),
        pytest.param((_send('{"content": "a\nb"}', id="send-x"),), id="unreadable"),
    ],
)
def test_words_of_a_reply_that_broke_off_never_stay_or_count_as_sent(
    rpc: Rpc, providers: FakeProviders, ending: tuple[Part, ...]
) -> None:
    hold = Hold()
    providers.reply(_send('{"content": "Half ', hold, 'said", "end_turn": true}'), *ending)
    providers.fallback = (_send('{"content": "Whole now.", "end_turn": true}', id="send-2"),)
    session = _chat(rpc)
    rpc.call("prompt.submit", {"session_id": session, "text": "Check Acme"})
    hold.wait_reached()
    hold.release()
    events = rpc.events_until_complete(session_id=session)

    assert _of(events, "message.sent_retract")[0] == {"tool_call_id": "send-1"}
    assert "send-1" not in _shown(events)
    assert "send-1" not in {sent["tool_call_id"] for sent in _of(events, "message.sent")}


def test_a_call_whose_block_never_closed_is_not_run(rpc: Rpc, providers: FakeProviders) -> None:
    providers.reply(_send('{"content": "Half"', closed=False), Stopped("tool_use"))
    providers.fallback = (_send('{"content": "Whole now.", "end_turn": true}', id="send-2"),)
    events = rpc.submit(_chat(rpc), "Check Acme")

    assert "send-1" not in _shown(events)
    assert not [start for start in _of(events, "tool.start") if start["tool_call_id"] == "send-1"]


def test_a_stop_takes_back_what_was_on_screen(rpc: Rpc, providers: FakeProviders) -> None:
    hold = Hold()
    providers.reply(_send('{"content": "Halfway ', hold, 'there"}'))
    session = _chat(rpc)
    rpc.call("prompt.submit", {"session_id": session, "text": "Status?"})
    hold.wait_reached()
    rpc.call("session.interrupt", {"session_id": session})
    events = rpc.events_until_complete(session_id=session)
    hold.release()

    assert _shown(events) == {} and _of(events, "message.sent_retract")
    assert events[-1]["payload"]["status"] == "interrupted"


def test_openrouter_is_asked_as_before(rpc: Rpc, providers: FakeProviders) -> None:
    providers.reply(_send('{"content": "Hello.", "end_turn": true}'))
    events = rpc.submit(_chat(rpc, "openrouter", ROUTER_KEY), "Hi")

    assert _shown(events) == {"send-1": "Hello."}
    assert _asked(providers) == [[]]


def test_a_reply_still_comes_when_the_field_is_refused(rpc: Rpc, providers: FakeProviders) -> None:
    providers.refuses_eager = True
    for turn in (1, 2):
        providers.reply(_send('{"content": "Hello.", "end_turn": true}', id=f"send-{turn}"))
    session = _chat(rpc)

    assert _shown(rpc.submit(session, "Hi")) == {"send-1": "Hello."}
    assert _shown(rpc.submit(session, "Hi again")) == {"send-2": "Hello."}
    # The 400 is first tried again uncompressed (`compressed_http`); after that, never asked for.
    assert _asked(providers) == [["SendToUser"], ["SendToUser"], [], []]


def test_the_words_kept_are_the_words_written_however_they_are_split(
    rpc: Rpc, providers: FakeProviders
) -> None:
    rng = random.Random(638)
    alphabet = [
        "a",
        " ",
        "\n",
        "\t",
        '"',
        "\\",
        "/",
        "é",
        "中",
        "😀",
        "👩‍👩‍👧",
        "\u2028",
        "{",
        "}",
        "\x01",
    ]
    session = _chat(rpc)
    for turn in range(40):
        words = "Hi " + "".join(rng.choices(alphabet, k=rng.randint(1, 60))) + "."
        given: Json = {"content": words, "end_turn": True}
        raw = json.dumps(given, ensure_ascii=rng.random() < 0.5)
        cuts = sorted(rng.sample(range(1, len(raw)), rng.randint(1, len(raw) - 1)))
        chunks = [raw[a:b] for a, b in zip([0, *cuts], [*cuts, len(raw)], strict=True)]
        providers.reply(_send(*chunks, id=f"send-{turn}"))
        events = rpc.submit(session, f"Question {turn}")

        streamed = "".join(delta["text"] for delta in _of(events, "message.sent_delta"))
        assert streamed == words, (turn, raw)
        assert _shown(events) == {f"send-{turn}": words}
