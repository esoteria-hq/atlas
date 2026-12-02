"""Grok Bot's two silence reminders, read from a chat's history: which turns they cover, their
thresholds and where their count starts again."""

import json
from collections.abc import Mapping
from dataclasses import replace

from atlas.harness.silence_reminders import (
    DELEGATING_SEND_TO_USER_SILENCE,
    SEND_TO_USER_SILENCE,
    START_OF_TURN_ACK,
    due,
)
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.sessions import Message, StoredNote, ToolCall

_ids = iter(range(1, 1000))


def _asked(
    words: str = "Research Acme for me.",
    *,
    hidden: bool = False,
    from_atlas: bool = False,
    out_of_band: bool = False,
) -> Message:
    shown = DisplayMetadata(hidden=hidden, from_atlas=from_atlas, out_of_band=out_of_band)
    return Message("user", words, display_metadata=shown)


def _step(*calls: tuple[str, Mapping[str, object]]) -> list[Message]:
    """One model step making `calls`, then each call's result."""
    made = [ToolCall(f"call_{next(_ids)}", name, json.dumps(args)) for name, args in calls]
    results = [
        Message(
            "tool",
            json.dumps(
                {"sent": True, **({"turn": "ended"} if args.get("end_turn") else {})}
                if name == "SendToUser"
                else {"ok": True}
            ),
            tool_call_id=call.call_id,
            tool_name=name,
        )
        for call, (name, args) in zip(made, calls, strict=True)
    ]
    return [Message("assistant", "", tool_calls=made), *results]


def _reads(count: int) -> list[Message]:
    return [message for _ in range(count) for message in _step(("WebSearch", {"query": "Acme"}))]


def _reminded(history: list[Message], reminder: str) -> list[Message]:
    """`history` with `reminder` written on its newest tool result, as the run writes it."""
    newest = history[-1]
    return [*history[:-1], replace(newest, notes=(StoredNote(news=reminder),))]


SAID = ("SendToUser", {"content": "Looking into Acme now."})


def test_a_turn_opened_with_two_calls_and_no_send_is_told_to_acknowledge() -> None:
    assert due([_asked(), *_reads(1)], delegates=True) == ""
    assert due([_asked(), *_reads(2)], delegates=True) == START_OF_TURN_ACK
    # Two calls in one step count as two.
    two = _step(("WebSearch", {"query": "Acme"}), ("WebFetch", {"url": "https://acme.test"}))
    assert due([_asked(), *two], delegates=True) == START_OF_TURN_ACK


def test_an_acknowledgement_or_a_reaction_first_needs_no_acknowledgement_reminder() -> None:
    assert due([_asked(), *_step(SAID), *_reads(6)], delegates=True) == ""
    reacted = _step(("ReactToMessage", {"message_address": "t1u", "reaction": "👍"}))
    assert due([_asked(), *reacted, *_reads(2)], delegates=True) == ""
    # An attachment alone is not the acknowledgement.
    attached = _step(("SendToUser", {"type": "attachment", "url": "file:///data/home/a.png"}))
    assert due([_asked(), *attached, *_reads(2)], delegates=True) == START_OF_TURN_ACK


def test_more_than_six_calls_since_the_last_send_bring_one_update_reminder() -> None:
    history = [_asked(), *_step(SAID), *_reads(7)]
    assert due(history, delegates=True) == DELEGATING_SEND_TO_USER_SILENCE
    assert due(history, delegates=False) == SEND_TO_USER_SILENCE
    assert "leave end_turn off" in SEND_TO_USER_SILENCE
    assert "delegating to a subagent" in DELEGATING_SEND_TO_USER_SILENCE


def test_every_reminder_keeps_a_turn_asked_to_be_spoken_silent_until_its_memo() -> None:
    # Grok Bot's REQUESTED_VOICE_MEMO_SILENCE_CLAUSE closes each reminder.
    for reminder in (START_OF_TURN_ACK, SEND_TO_USER_SILENCE, DELEGATING_SEND_TO_USER_SILENCE):
        assert reminder.endswith("then that first SendToUser is the memo.")


def test_the_count_starts_again_from_the_reminder_and_from_each_send() -> None:
    reminded = _reminded([_asked(), *_step(SAID), *_reads(7)], DELEGATING_SEND_TO_USER_SILENCE)
    assert due(reminded, delegates=True) == ""
    assert due([*reminded, *_reads(6)], delegates=True) == ""
    assert due([*reminded, *_reads(7)], delegates=True) == DELEGATING_SEND_TO_USER_SILENCE
    update = _step(("SendToUser", {"content": "Two of five done."}))
    assert due([*reminded, *update, *_reads(3)], delegates=True) == ""


def test_an_ignored_acknowledgement_reminder_comes_again_after_two_more_calls() -> None:
    reminded = _reminded([_asked(), *_reads(2)], START_OF_TURN_ACK)
    assert due([*reminded, *_reads(1)], delegates=True) == ""
    assert due([*reminded, *_reads(2)], delegates=True) == START_OF_TURN_ACK


def test_a_message_sent_while_atlas_works_opens_a_turn_of_its_own() -> None:
    history = [_asked(), *_step(SAID), *_reads(2), _asked("Also check Globex.", out_of_band=True)]
    assert due([*history, *_reads(2)], delegates=True) == START_OF_TURN_ACK


def test_turns_nobody_opened_get_no_reminder() -> None:
    # A wake after the turn ended with a send (a Subagent's report coming back).
    ended = _step(("SendToUser", {"content": "On it.", "end_turn": True}))
    assert due([_asked(), *ended, *_reads(9)], delegates=True) == ""
    # A wake after a turn that ended on words.
    answered = [Message("assistant", "Acme is fine.")]
    assert due([_asked(), *_step(SAID), *answered, *_reads(9)], delegates=True) == ""
    # A card's hidden wake, Atlas's own words, a compaction's summary.
    for opening in (
        _asked("The user pressed Send.", hidden=True),
        _asked("A change Atlas noticed.", from_atlas=True),
        Message("user", "Summary of earlier work.", summary=True),
    ):
        assert due([opening, *_reads(9)], delegates=True) == ""
