"""Grok Bot's undelivered-reply reminder, read from a chat's history: a turn the user opened, a
click on a chat card included, that sent a message without ending the turn and ended on words is
reminded, and so is a click's wake that ended on words with nothing sent; a run a helper's report
woke is reminded of what it wrote since, sent or not; every other ending isn't. A file sent
unfinished with no message after it is reminded with what is left, in any run of the chat's."""

import json
from collections.abc import Mapping
from dataclasses import replace

import pytest

from atlas.harness import coding_job_news, comeback_news, command_news
from atlas.harness.undelivered_reply import (
    UNDELIVERED_AFTER_MESSAGE,
    UNDELIVERED_REPLY,
    UNFINISHED_UNSAID,
    UNSENT_COMEBACK,
    UNSENT_REPORT_REPLY,
    UNSENT_WAKE_REPLY,
    due,
    reminder,
)
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.sessions import Message, StoredNote, ToolCall

_ids = iter(range(1, 1000))


def _asked(words: str = "Score my deals.", *, hidden: bool = False, atlas: bool = False) -> Message:
    shown = DisplayMetadata(hidden=hidden, from_atlas=atlas)
    return Message("user", words, display_metadata=shown)


# A click on a chat card wakes Atlas with words for the model alone, Atlas's own (`chat_wakes`).
CLICK = _asked("[The user pressed Allow on your approval card.]", hidden=True, atlas=True)


def _step(*calls: tuple[str, Mapping[str, object]], failed: bool = False) -> list[Message]:
    made = [ToolCall(f"call_{next(_ids)}", name, json.dumps(args)) for name, args in calls]
    results = [
        Message(
            "tool",
            json.dumps({"error": "no"} if failed else {"sent": True}),
            tool_call_id=call.call_id,
            tool_name=call.name,
        )
        for call in made
    ]
    return [Message("assistant", "", tool_calls=made), *results]


def _ended(words: str) -> Message:
    return Message("assistant", words)


PROGRESS = ("SendToUser", {"content": "Two of the four deals have real movement."})
LOOKUP = ("ReadRolodexFile", {"path": "companies/acme.md"})
RECORDS = ("UpdateOpenItems", {"action": "write"})
SCORES = "Globex: toss-up leaning yes. Acme: likely. Contoso and Fabrikam: no dates."
DONE = "Done: Sam Cole's page is gone from your Rolodex."


def test_words_after_a_progress_update_and_more_work_are_reminded() -> None:
    assert reminder([_asked(), *_step(PROGRESS), *_step(LOOKUP), _ended(SCORES)]) == (
        UNDELIVERED_REPLY
    )
    # Work beside the update counts too: E011 sent its teaser beside an Open items write.
    assert reminder([_asked(), *_step(PROGRESS, RECORDS), *_step(RECORDS), _ended(SCORES)]) == (
        UNDELIVERED_REPLY
    )


def test_words_straight_after_a_message_that_didnt_end_the_turn_are_reminded() -> None:
    # The F1 chat (run 72d03f1c): the correction came straight after the wrong time went out.
    correction = "Quick correction: lights out is 22:30 IST."
    assert reminder([_asked(), *_step(PROGRESS), _ended(correction)]) == UNDELIVERED_AFTER_MESSAGE
    # A to-do update or a Status line after it is bookkeeping, not work.
    todo = ("TodoWrite", {"action": "update"})
    assert reminder([_asked(), *_step(LOOKUP), *_step(PROGRESS, todo), _ended(SCORES)]) == (
        UNDELIVERED_AFTER_MESSAGE
    )


def test_a_run_a_helpers_report_woke_is_reminded_of_what_it_wrote() -> None:
    # The turn before it ended on a send, so its history alone reads as the user's turn going on.
    ended = ("SendToUser", {"content": "I'll send each as it lands.", "end_turn": True})
    lead_in = ("SendToUser", {"content": "Acme's in, pulling it together."})
    before = [_asked(), *_step(ended)]
    reported = [*_step(lead_in), *_step(LOOKUP), _ended(SCORES)]
    # Verify run 2026-11-16-10-22-33-50641: the woken run sent nothing and wrote a note.
    quiet = _ended("Nothing further to add, so I'll stay quiet.")

    assert reminder([*before, *reported], woken=reported) == UNDELIVERED_REPLY
    assert reminder([*before, quiet], woken=[quiet]) == UNSENT_REPORT_REPLY
    assert reminder([*before, *_step(LOOKUP), quiet], woken=[*_step(LOOKUP), quiet]) == (
        UNSENT_REPORT_REPLY
    )
    assert not reminder([*before, quiet])


def test_a_storyboard_sent_with_end_turn_does_not_end_the_turn() -> None:
    # As SendToUser's own `ends_turn` says: the user still has to be asked about the plan.
    plan = {"content": "Here's the plan for the deck.", "end_turn": True}
    storyboard = ToolCall("call_storyboard", "SendToUser", json.dumps(plan))
    sent = Message("tool", json.dumps({"storyboard": "deck plan"}), tool_call_id="call_storyboard")
    stepped = [Message("assistant", "", tool_calls=[storyboard]), sent]

    assert reminder([_asked(), *stepped, _ended(SCORES)]) == UNDELIVERED_AFTER_MESSAGE


def test_words_after_a_question_widget_are_not_reminded() -> None:
    # A question ends the turn; a run Continue carries on from it has nothing undelivered.
    widget = ("SendToUser", {"type": "widget", "widget": {"prompt": "Which year?"}})
    assert not reminder([_asked(), *_step(widget), _ended("Renewal is annual.")])


def test_a_typed_turn_with_no_send_keeps_the_unsent_answer_fallback() -> None:
    assert not reminder([_asked(), *_step(LOOKUP), _ended(SCORES)])


def test_a_send_that_ended_the_turn_or_failed_is_no_progress_update() -> None:
    ended = ("SendToUser", {"content": "Here are the scores.", "end_turn": True})
    assert not reminder([_asked(), *_step(ended), *_step(LOOKUP), _ended(SCORES)])
    assert not reminder([_asked(), *_step(PROGRESS, failed=True), *_step(LOOKUP), _ended(SCORES)])


def test_words_repeating_a_message_sent_are_no_result() -> None:
    repeat = str(PROGRESS[1]["content"])
    assert not reminder([_asked(), *_step(PROGRESS, LOOKUP), _ended(f"  {repeat}\n")])


def test_a_click_on_a_chat_card_that_sent_nothing_is_reminded_to_send_its_reply() -> None:
    # L-03: Allow on a Rolodex delete woke Atlas, which wrote "Done …" as plain words.
    assert reminder([CLICK, _ended(DONE)]) == UNSENT_WAKE_REPLY
    assert reminder([CLICK, *_step(LOOKUP), _ended(DONE)]) == UNSENT_WAKE_REPLY
    # A send that failed delivered nothing.
    done = ("SendToUser", {"content": DONE, "end_turn": True})
    assert reminder([CLICK, *_step(done, failed=True), _ended(DONE)]) == UNSENT_WAKE_REPLY


def test_a_click_is_reminded_as_a_typed_turn_is_once_it_sent() -> None:
    assert reminder([CLICK, *_step(PROGRESS), *_step(LOOKUP), _ended(SCORES)]) == (
        UNDELIVERED_REPLY
    )
    assert reminder([CLICK, *_step(PROGRESS), _ended("And Acme closes Friday.")]) == (
        UNDELIVERED_AFTER_MESSAGE
    )
    ended = ("SendToUser", {"content": DONE, "end_turn": True})
    assert not reminder([CLICK, *_step(ended), _ended("Told them.")])


def _woken_for(woken: str) -> Message:
    """A hidden wake whose Task note carries `woken`, the request a run woken for news reads."""
    note = StoredNote(evidence="[News.]", trusted=f"[CURRENT TASK]\n\n{woken}")
    wake = _asked("[Atlas note, not from the user] News.", hidden=True, atlas=True)
    return replace(wake, notes=(note,))


@pytest.mark.parametrize("woken", [coding_job_news.WOKEN, command_news.WOKEN, comeback_news.WOKEN])
def test_a_wake_for_news_owes_no_reply(woken: str) -> None:
    """Grok Bot: a finished cloud agent alone owes no reply, and its revival says to stay silent
    on news that is stale or already handled (subagent-revival-prompt.ts, lines 64-70, 112). A
    job's end wakes the chat as a click does (`chat_wakes.turn_to_tell`), so its Task note's
    request tells it apart."""
    news = _woken_for(woken)

    # Once it sent a message that didn't end the turn: a Comeback sent its nudge, wrote its item,
    # ended on "I've sent the nudge…", was reminded, and its next closing words went out as a
    # message (live runs 2026-11-16, D-r2-cb1 and D-r3-cb1).
    nudge = ("SendToUser", {"content": "The Prado hold lapses at 19:30. Book it?"})
    assert not reminder([news, *_step(LOOKUP), *_step(nudge), *_step(RECORDS), _ended("Sent.")])
    assert not reminder([news, *_step(nudge), _ended("I've sent the nudge.")])


@pytest.mark.parametrize("woken", [coding_job_news.WOKEN, command_news.WOKEN])
def test_other_news_that_sent_nothing_ends_on_its_own_words(woken: str) -> None:
    news = _woken_for(woken)

    assert not reminder([news, _ended("Already told them about the footer job; staying quiet.")])
    assert not reminder([news, *_step(LOOKUP), _ended("Nothing new.")])


def test_a_comeback_that_sent_nothing_is_reminded_once_its_words_reached_nobody() -> None:
    # Live re-drive 2026-11-16 (P2 GHEN-cb1-forced): "One thing changed since my take, and it
    # flips it…" was its final words, no SendToUser, and the news reached nobody.
    comeback = _woken_for(comeback_news.WOKEN)
    flips = "One thing changed since my take, and it flips it: take the Lofts."

    assert reminder([comeback, *_step(LOOKUP), *_step(RECORDS), _ended(flips)]) == (UNSENT_COMEBACK)
    assert reminder([comeback, _ended("Nothing new; staying quiet.")]) == UNSENT_COMEBACK
    # A card it made is its word to the user, as a message is.
    draft = ("SendEmail", {"to": "reservations@harbour.example"})
    assert not reminder([comeback, *_step(draft), _ended("Drafted it.")], carded=lambda _: True)
    # Nothing to remind when it ends on no words.
    assert not reminder([comeback, *_step(LOOKUP), _ended("")])


def test_a_comebacks_reminder_is_grok_bots_stay_quiet_wording() -> None:
    # Grok Bot's UNDELIVERED_REPLY_STEP_STAY_QUIET_REMINDER_MESSAGE, with nothing sent before it
    # (~/code/atlas-studies/grokbot/prompts/real-system-prompt/source-ce1748b/grok-bot-harness/
    # src/runner/reminders/undelivered-reply-step-reminder.ts:9).
    assert UNSENT_COMEBACK == (
        "You wrote that as plain assistant text instead of a SendToUser call. Nobody saw that "
        "text. If it is for the user, send it now with SendToUser and end_turn: true. If it was "
        "only a note to yourself and holds nothing anyone is waiting on, end your turn now with "
        "no text and no SendToUser, and never tell the user about that note: they never saw it."
    )


def test_turns_nobody_opened_are_not_reminded() -> None:
    noticed = _asked("A change Atlas noticed.", atlas=True)
    assert not reminder([noticed, *_step(PROGRESS), *_step(LOOKUP), _ended(SCORES)])
    assert not reminder([noticed, _ended(SCORES)])


def test_the_reminders_are_grok_bots_wording() -> None:
    assert UNDELIVERED_REPLY.startswith(
        "You sent a progress update, kept working, and then wrote your result as plain assistant "
        "text instead of a SendToUser call."
    )
    assert "end your turn now with no text and no SendToUser" in UNDELIVERED_REPLY
    assert "Plain assistant text is NEVER shown to the user" in UNSENT_WAKE_REPLY
    assert "actually invoking the SendToUser tool" in UNSENT_WAKE_REPLY


def _sent_unfinished() -> list[Message]:
    """An attachment sent whose checks didn't pass, as SendToUser's result says it."""
    call = ToolCall(f"call_{next(_ids)}", "SendToUser", json.dumps({"type": "attachment"}))
    result = {"sent": True, "unfinished": ["wins.pptx: Slide 1: A crowded slide."]}
    return [
        Message("assistant", "", tool_calls=[call]),
        Message("tool", json.dumps(result), tool_call_id=call.call_id, tool_name="SendToUser"),
    ]


def test_an_unfinished_file_with_nothing_said_after_it_is_reminded_with_what_is_left() -> None:
    told = reminder([_asked(), *_step(PROGRESS), *_sent_unfinished(), _ended("")])

    assert told.startswith(UNFINISHED_UNSAID)
    assert "wins.pptx: Slide 1: A crowded slide." in told


def test_an_unfinished_file_sent_after_a_helper_woke_the_chat_is_reminded() -> None:
    # The deck went out in the run the builder's report woke, after the turn's first run had
    # ended on its own words: the user saw only "Unfinished" (this round's live run).
    woke = [_asked(), *_step(PROGRESS), _ended("Building it."), *_step(LOOKUP)]

    assert reminder([*woke, *_sent_unfinished(), _ended("That's the deck.")]).startswith(
        UNFINISHED_UNSAID
    )


def test_an_unfinished_file_followed_by_a_message_is_told() -> None:
    said = ("SendToUser", {"content": "Slide 1 is crowded. Want me to split it?"})

    assert not reminder([_asked(), *_sent_unfinished(), *_step(said), _ended("")])


def test_every_reminder_to_a_run_a_helpers_report_woke_is_private() -> None:
    """The deck went out unfinished in the run its builder's report woke, which ended on words:
    told what is left, only its SendToUser reaches the user, not words it still ends on."""
    from contextlib import closing

    from atlas.store import sessions, subagent_reports, tasks
    from atlas.store.db import connect
    from tests.store.work_origins import NOW, asked, subagent

    with closing(connect()) as database:
        chat = asked(database, "Make me the wins deck")
        builder = subagent(database, chat, "Build the wins deck")
        assert tasks.finish(database, chat, "waiting", now=NOW, wait_reason="children")
        assert tasks.finish(database, builder, "completed", now=NOW, result="wins.pptx")
        subagent_reports.wake_parents(database, now=NOW + 1)
        began_after = sessions.add_message(
            database, chat.session_id, _ended("Building it."), now=NOW
        )
        for message in [*_sent_unfinished(), _ended("That's the deck.")]:
            sessions.add_message(database, chat.session_id, message, now=NOW + 2)

        told = due(database, chat.session_id, tasks.find(database, chat.id), began_after)

    assert told is not None and told.text.startswith(UNFINISHED_UNSAID)
    assert told.private
