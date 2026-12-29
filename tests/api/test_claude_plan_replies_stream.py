"""On the user's Claude plan a reply shows as Claude writes it, from the raw events Claude Code
passes on, and words whose call never comes are taken back."""

import json
import random
from typing import Any

import pytest

from atlas.harness.warm_chat_sessions import ClaudeSessionBridge
from tests.api.rpc import Rpc
from tests.fakes.fake_claude import Cut, FakeClaude, Step, Use
from tests.fakes.holds import Hold

type Json = dict[str, Any]

SEND = "mcp__atlas__SendToUser"
LOOKUP: Json = {"words": "Dana"}


def _send(words: str, *chunks: str | Hold, id: str = "send-1") -> Use:
    return Use(SEND, {"content": words, "end_turn": True}, id, chunks)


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


def _most_at_once(events: list[Json]) -> int:
    return max(len(_shown(events[: end + 1])) for end in range(len(events)))


def test_a_reply_shows_while_claude_still_writes_it(rpc: Rpc, fake_claude: FakeClaude) -> None:
    hold = Hold()
    fake_claude.turn(
        Step(
            "Private words.",
            _send(
                "Dana is at Acme.", '{"content": "Dana ', hold, 'is at Acme.", "end_turn": true}'
            ),
        )
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Who is Dana?"})
    hold.wait_reached()

    [part] = rpc.call("session.resume", {"session_id": session})["inflight"]["parts"]
    assert (part["tool_call_id"], part["content"]) == ("send-1", "Dana ")

    hold.release()
    events = rpc.events_until_complete(session_id=session)
    assert _shown(events) == {"send-1": "Dana is at Acme."}
    assert not _of(events, "message.sent_retract")


def test_a_web_search_of_claudes_own_shows_nothing_and_the_reply_after_it_streams(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    hold = Hold()
    fake_claude.turn(
        Step(Use("WebSearch", {"query": "acme q4"}, "search-1", ('{"query": ', '"acme q4"}'))),
        Step(_send("Acme grew.", '{"content": "Acme ', hold, 'grew.", "end_turn": true}')),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "How did Acme do?"})
    hold.wait_reached()

    [part] = rpc.call("session.resume", {"session_id": session})["inflight"]["parts"]
    assert (part["tool_call_id"], part["content"]) == ("send-1", "Acme ")

    hold.release()
    events = rpc.events_until_complete(session_id=session)
    assert fake_claude.sessions[0].options.tools == ["WebSearch"]
    assert _shown(events) == {"send-1": "Acme grew."}
    assert not _of(events, "message.sent_retract")


@pytest.mark.parametrize("told", [True, False])
def test_a_message_claude_code_begins_again_shows_once(
    rpc: Rpc, fake_claude: FakeClaude, told: bool
) -> None:
    fake_claude.turn(
        Step(Cut(SEND, "send-cut", ('{"content": "Dana is', " at"), told)),
        Step(_send("Dana is at Acme.")),
    )
    events = rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    assert _of(events, "message.sent_retract") == [{"tool_call_id": "send-cut"}]
    assert _most_at_once(events) == 1
    assert _shown(events) == {"send-1": "Dana is at Acme."}


def test_a_turn_that_ends_on_a_cut_message_leaves_nothing_on_screen(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(Step(Cut(SEND, "send-cut", ('{"content": "Dana is',), told=False)))
    events = rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    assert _of(events, "message.sent_delta") and _shown(events) == {}


def test_a_send_atlas_refuses_is_taken_back(rpc: Rpc, fake_claude: FakeClaude) -> None:
    refused = {"content": "Here is job-1a2b3c.", "coding_jobs": ["job-1a2b3c"]}
    fake_claude.turn(Step(Use(SEND, refused, "send-0")), Step(_send("No job is running.")))
    events = rpc.submit(rpc.call("session.create")["session_id"], "How is the job?")

    assert _of(events, "message.sent_retract") == [{"tool_call_id": "send-0"}]
    assert _shown(events) == {"send-1": "No job is running."}


@pytest.mark.parametrize("how", ["stop", "correction"])
def test_a_reply_the_user_cuts_short_is_taken_back(
    rpc: Rpc, fake_claude: FakeClaude, how: str
) -> None:
    hold = Hold()
    fake_claude.turn(Step(_send("Halfway there", '{"content": "Halfway ', hold, 'there"}')))
    fake_claude.turn(Step(_send("Globex first.", id="send-2")))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Check Acme"})
    hold.wait_reached()
    if how == "stop":
        rpc.call("session.interrupt", {"session_id": session})
    else:
        rpc.call("prompt.submit", {"session_id": session, "text": "Globex first"})
    events = rpc.events_until_complete(session_id=session)
    hold.release()

    assert _of(events, "message.sent_retract") == [{"tool_call_id": "send-1"}]
    assert _most_at_once(events) == 1
    assert _shown(events) == ({} if how == "stop" else {"send-2": "Globex first."})


def test_a_call_that_comes_without_claudes_id_shows_once(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def no_id(*_: object) -> Json:
        return {}

    monkeypatch.setattr(ClaudeSessionBridge, "pre_tool_use", no_id)
    fake_claude.turn(Step(_send("Dana is at Acme.")))
    events = rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    assert _of(events, "message.sent_retract") == [{"tool_call_id": "send-1"}]
    assert _most_at_once(events) == 1 and list(_shown(events).values()) == ["Dana is at Acme."]


def test_lookups_made_together_and_a_line_beside_them_keep_their_own_places(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    line = Use(SEND, {"content": "Looking."}, "send-0", ('{"content": "Look', 'ing."}'))
    fake_claude.turn(
        Step(
            Use(
                "mcp__atlas__SearchRolodex", {"words": "Dana"}, "look-1", ('{"words": "Da', 'na"}')
            ),
            Use("mcp__atlas__SearchRolodex", {"words": "Sam"}, "look-2"),
            line,
        ),
        Step(_send("Neither is saved.")),
    )
    events = rpc.submit(rpc.call("session.create")["session_id"], "Who are Dana and Sam?")

    assert _shown(events) == {"send-0": "Looking.", "send-1": "Neither is saved."}
    assert not _of(events, "message.sent_retract")
    [claude] = fake_claude.sessions
    assert set(claude.answers) >= {"look-1", "look-2", "send-0"} and claude.refused == []


def test_the_words_kept_are_the_words_written_however_they_are_split(
    rpc: Rpc, fake_claude: FakeClaude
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
    session = rpc.call("session.create")["session_id"]
    for turn in range(40):
        words = "Hi " + "".join(rng.choices(alphabet, k=rng.randint(1, 60))) + "."
        raw = json.dumps({"content": words, "end_turn": True}, ensure_ascii=rng.random() < 0.5)
        cuts = sorted(rng.sample(range(1, len(raw)), rng.randint(1, len(raw) - 1)))
        chunks = [raw[a:b] for a, b in zip([0, *cuts], [*cuts, len(raw)], strict=True)]
        fake_claude.turn(Step(_send(words, *chunks, id=f"send-{turn}")))
        events = rpc.submit(session, f"Question {turn}")

        streamed = "".join(delta["text"] for delta in _of(events, "message.sent_delta"))
        assert streamed == words, (turn, raw)
        assert _shown(events) == {f"send-{turn}": words}
