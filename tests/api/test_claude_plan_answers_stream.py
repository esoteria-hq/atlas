"""On the user's Claude plan the plain-text answer of a "Start a new chat" chat shows as Claude
writes it, as on a key, and what shows is always what the chat keeps."""

import random
from typing import Any

import pytest

from tests.api.rpc import Rpc
from tests.fakes.fake_claude import FakeClaude, Said, Step, Use
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.holds import Hold

type Json = dict[str, Any]

LOOK = "mcp__atlas__SearchRolodex"


def _look(who: str, id: str) -> Use:
    return Use(LOOK, {"words": who}, id)


def _direct(rpc: Rpc) -> str:
    session: str = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    return session


def _of(events: list[Json], kind: str) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == kind]


def _screen(events: list[Json]) -> list[str]:
    """The reply's parts as the events leave them on screen: its words, and "*" for a step."""
    parts: list[str] = []
    for event in events:
        payload = event["payload"]
        match event["type"]:
            case "message.delta":
                if parts and parts[-1] != "*":
                    parts[-1] += payload["text"]
                else:
                    parts.append(payload["text"])
            case "message.retract":
                assert payload["text"] and parts[-1].endswith(payload["text"]), (parts, payload)
                parts[-1] = parts[-1].removesuffix(payload["text"])
                if not parts[-1]:
                    parts.pop()
            case "tool.start" | "message.correction":
                parts.append("*")
            case _:
                pass
    return parts


def _kept(rpc: Rpc, session: str) -> list[list[str]]:
    """Each reply's parts as the chat reads them again."""
    messages = rpc.call("session.history", {"session_id": session})["messages"]
    return [
        [part["text"] if part["kind"] == "text" else "*" for part in message["parts"]]
        for message in messages
        if message["role"] == "atlas"
    ]


def test_an_answer_shows_while_claude_still_writes_it(rpc: Rpc, fake_claude: FakeClaude) -> None:
    hold = Hold()
    fake_claude.turn(Step(Said(("Dana ", hold, "is at ", "Acme."))))
    session = _direct(rpc)
    rpc.call("prompt.submit", {"session_id": session, "text": "Who is Dana?"})
    hold.wait_reached()

    [part] = rpc.call("session.resume", {"session_id": session})["inflight"]["parts"]
    assert part["text"] == "Dana "

    hold.release()
    events = rpc.events_until_complete(session_id=session)
    assert _screen(events) == ["Dana is at Acme."] == _kept(rpc, session)[0]
    assert events[-1]["payload"]["text"] == "Dana is at Acme."
    assert not _of(events, "message.retract")


def test_words_before_a_step_and_each_block_show_once_in_the_order_kept(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        Step(Said(("Let me ", "look.")), _look("Dana", "look-1"), _look("Sam", "look-2")),
        Step(Said(("Dana is saved. ",)), Said(("Sam ", "isn't."))),
    )
    session = _direct(rpc)
    events = rpc.submit(session, "Who are Dana and Sam?")

    assert _screen(events) == ["Let me look.", "*", "*", "Dana is saved. Sam isn't."]
    assert _kept(rpc, session) == [_screen(events)]
    assert not _of(events, "message.retract")
    assert set(fake_claude.sessions[0].answers) == {"look-1", "look-2"}


@pytest.mark.parametrize(
    ("before", "retracted"),
    [
        pytest.param(("Let me ", "look."), False, id="clean"),
        pytest.param(("Let me ", "look. "), True, id="trailing-space"),
    ],
)
def test_words_around_a_web_search_of_claudes_own_show_as_they_are_kept(
    rpc: Rpc, fake_claude: FakeClaude, before: tuple[str, ...], retracted: bool
) -> None:
    fake_claude.turn(
        Step(Said(before), Use("WebSearch", {"query": "acme q4"}, "search-1")),
        Step(Said(("Acme ", "grew."))),
    )
    session = _direct(rpc)
    events = rpc.submit(session, "How did Acme do?")

    assert fake_claude.sessions[0].options.tools == ["WebSearch"]
    assert _screen(events) == ["Let me look.\n\nAcme grew."] == _kept(rpc, session)[0]
    assert bool(_of(events, "message.retract")) is retracted


def test_stop_mid_stream_after_a_web_search_keeps_the_paragraph_break(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    hold = Hold()
    fake_claude.turn(
        Step(Said(("Let me ", "look.")), Use("WebSearch", {"query": "acme q4"}, "search-1")),
        Step(Said(("Acme ", hold, "grew."))),
    )
    session = _direct(rpc)
    rpc.call("prompt.submit", {"session_id": session, "text": "How did Acme do?"})
    hold.wait_reached()
    rpc.call("session.interrupt", {"session_id": session})
    events = rpc.events_until_complete(session_id=session)
    hold.release()

    assert not _of(events, "message.retract")
    assert _screen(events) == ["Let me look.\n\nAcme "] == _kept(rpc, session)[0]
    assert events[-1]["payload"]["text"] == "Let me look.\n\nAcme "


def test_a_message_claude_code_begins_again_shows_once(rpc: Rpc, fake_claude: FakeClaude) -> None:
    fake_claude.turn(Step(Said(("Dana is", " at"), cut=True)), Step(Said(("Dana ", "left."))))
    session = _direct(rpc)
    events = rpc.submit(session, "Who is Dana?")

    assert _of(events, "message.retract") == [{"text": "Dana is at"}]
    assert _screen(events) == ["Dana left."] == _kept(rpc, session)[0]


def test_a_block_that_comes_different_from_what_was_streamed_replaces_it(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    def other(_: object) -> str:
        return "Dana left."

    monkeypatch.setattr("tests.fakes.fake_claude._whole", other)
    fake_claude.turn(Step(Said(("Dana is ", "here."))))
    session = _direct(rpc)

    assert _screen(rpc.submit(session, "Who is Dana?")) == ["Dana left."] == _kept(rpc, session)[0]


def _on_the_key(rpc: Rpc, openai: FakeOpenAI, hold: Hold, after: str) -> None:
    openai.reply("Halfway ", hold, "there.")
    openai.reply(after)


def _on_the_plan(claude: FakeClaude, hold: Hold, after: str) -> None:
    claude.turn(Step(Said(("Halfway ", hold, "there."))))
    claude.turn(Step(Said((after,))))


@pytest.mark.parametrize("how", ["stop", "correction"])
@pytest.mark.parametrize("on", ["key", "plan"])
def test_what_the_user_cut_short_stays_as_it_showed_on_a_key_and_a_plan_alike(
    rpc: Rpc, fake_openai: FakeOpenAI, request: pytest.FixtureRequest, how: str, on: str
) -> None:
    hold = Hold()
    if on == "plan":
        _on_the_plan(request.getfixturevalue("fake_claude"), hold, "Globex first.")
    else:
        _on_the_key(rpc, fake_openai, hold, "Globex first.")
    session = _direct(rpc)
    rpc.call("prompt.submit", {"session_id": session, "text": "Check Acme"})
    hold.wait_reached()
    if how == "stop":
        rpc.call("session.interrupt", {"session_id": session})
    else:
        rpc.call("prompt.submit", {"session_id": session, "text": "Globex first"})
    events = rpc.events_until_complete(session_id=session)
    hold.release()

    assert not _of(events, "message.retract")
    ended = events[-1]["payload"]
    kept = [part for reply in _kept(rpc, session) for part in reply]
    if how == "stop":
        assert _screen(events) == ["Halfway "] == kept
        assert (ended["status"], ended["text"]) == ("interrupted", "Halfway ")
    else:
        assert _screen(events) == ["Halfway ", "*", "Globex first."]
        assert [part for part in kept if part != "*"] == ["Halfway ", "Globex first."]
        assert (ended["status"], ended["text"]) == ("complete", "Globex first.")


def test_the_next_message_after_a_stop_reads_the_words_the_user_saw(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    hold = Hold()
    _on_the_plan(fake_claude, hold, "Going on.")
    session = _direct(rpc)
    rpc.call("prompt.submit", {"session_id": session, "text": "Check Acme"})
    hold.wait_reached()
    rpc.call("session.interrupt", {"session_id": session})
    rpc.events_until_complete(session_id=session)
    hold.release()

    rpc.submit(session, "Go on")
    assert "Halfway " in fake_claude.sessions[-1].prompt


def test_a_chat_that_talks_through_send_to_user_never_shows_its_plain_words(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    send = Use("mcp__atlas__SendToUser", {"content": "Hello.", "end_turn": True}, "send-1")
    fake_claude.turn(Step(Said(("Private ", "words.")), send))
    events = rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    assert not _of(events, "message.delta")


def test_only_a_chat_the_user_opened_asks_for_the_words_as_written(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(Step("Hello."))
    rpc.submit(_direct(rpc), "Hi")

    [chat] = fake_claude.sessions
    assert chat.options.include_partial_messages
    assert not any(call.options.include_partial_messages for call in fake_claude.calls)


def test_what_shows_is_what_is_kept_however_claude_writes_it(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    rng = random.Random(645)
    alphabet = ["a", " ", "\n", "é", "中", "😀", "👩‍👩‍👧", "\u2028", "**", "`", "<", "\\"]
    session = _direct(rpc)

    def said(*, cut: bool = False) -> Said:
        words = "x" + "".join(rng.choices(alphabet, k=rng.randint(1, 40))) + "."
        at = sorted(rng.sample(range(1, len(words)), rng.randint(1, len(words) - 1)))
        ends = zip([0, *at], [*at, len(words)], strict=True)
        return Said(tuple(words[a:b] for a, b in ends), cut)

    for turn in range(40):
        steps: list[Step] = []
        for step in range(rng.randint(0, 2)):
            if rng.random() < 0.3:
                steps.append(Step(said(cut=True)))
            ids = [f"{turn}-{step}-{n}" for n in range(rng.randint(1, 2))]
            looks = [_look(f"person {id}", id) for id in ids]
            steps.append(Step(*[said() for _ in range(rng.randint(0, 2))], *looks))
        if rng.random() < 0.3:
            steps.append(Step(said(cut=True)))
        final = [said() for _ in range(rng.randint(1, 3))]
        fake_claude.turn(*steps, Step(*final))
        events = rpc.submit(session, f"Question {turn}")

        words = "".join(chunk for each in final for chunk in each.chunks if isinstance(chunk, str))
        assert events[-1]["payload"]["text"] == words
        assert _screen(events)[-1] == words
        assert _screen(events) == _kept(rpc, session)[-1], turn
