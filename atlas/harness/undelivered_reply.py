"""Grok Bot's undelivered-reply step reminder, for a chat turn the user opened, by typing or by a
click on a chat card, and for a chat run a helper's report woke, whose turn is what it wrote since
it woke: when the run sent a message that didn't end the turn and then ended on plain words with
no call, it is told once that nobody saw them and makes one more call to send them or end quietly
(`createUndeliveredReplyStepReminder`, `turnEndedOnTextAfterProgress`; Atlas reminds with no work
after the message too, since a correction written straight after one is news). A click's wake
that ended on words with nothing sent is told the same way, as Grok Bot's
`hiddenClickReplyReminder` says such a turn needs a SendToUser reply, and so is a woken run that
sent nothing. A wake for news (`for_news`: a Comeback, a command's, a coding job's or GitHub's)
isn't told once it sent a message: it owes no reply, so its closing words stay its own. A
Comeback that sent nothing and ended on words is told once with Grok Bot's stay-quiet wording
(`UNSENT_COMEBACK`), since they may be its news, and only its own send reaches the user after it.
Words a turn the user opened still ends on after the other reminders are delivered for it
(`speaking`), so a result is never lost silently
(docs/adr/2026-11-07-an-undelivered-result-is-reminded-once-as-grok-bot-does.md), except where
the model judges better than a fallback: after a message with no work since, and while the turn's
Subagents still work, when the reminder also says they wake it, only a SendToUser reaches the
user (docs/adr/2026-11-11-a-chat-tells-every-update-and-never-narrates-a-wait.md). After any
reminder to a woken run too: its plain words are its own notes, as Grok Bot's are
(docs/adr/2026-11-16-a-woken-runs-words-reach-the-user-only-through-send-to-user.md)."""

import json
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import cast

from atlas.harness import coding_job_news, comeback_news, command_news, github_event_news
from atlas.store import coding_jobs, subagent_reports
from atlas.store.sessions import Message, StoredMessage, active_history
from atlas.store.tasks import Task
from atlas.tools.registry import (
    REACT_TO_MESSAGE,
    SEND_TO_USER,
    SENT_UNFINISHED,
    SET_STATUS,
    concrete_call,
    ends_turn,
    job_words_refused,
    jobs_worked_on,
    waits_on_its_card,
)

# Grok Bot's UNDELIVERED_REPLY_STEP_STAY_QUIET_REMINDER_MESSAGE
# (~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/reminders/
# undelivered-reply-step-reminder.ts:2,7-10).
UNDELIVERED_REPLY = (
    "You sent a progress update, kept working, and then wrote your result as plain assistant "
    f"text instead of a {SEND_TO_USER} call. Nobody saw that text, and a progress update does "
    f"not deliver the result. If it is your answer, send it now with {SEND_TO_USER} and "
    "end_turn: true. If it was only a note to yourself and holds nothing anyone is waiting on, "
    f"end your turn now with no text and no {SEND_TO_USER}."
)

# Grok Bot's stay-quiet wording for words written straight after a message, with no work between:
# not "kept working", and a correction named as news (the F1 chat, run 72d03f1c, 2026-11-07: the
# right race time was written after the wrong one went out, and kept private).
UNDELIVERED_AFTER_MESSAGE = (
    f"You sent a message without end_turn, then wrote more as plain assistant text instead of a "
    f"{SEND_TO_USER} call. Nobody saw that text. If it tells the user something they haven't "
    f"been told, such as a correction or your result, send it now with {SEND_TO_USER} and "
    "end_turn: true. If it only repeats what you sent or was a note to yourself, end your turn "
    f"now with no text and no {SEND_TO_USER}."
)

# For a run a helper's report woke that sent nothing: Grok Bot's stay-quiet reminder above, its
# opening for a run that sent nothing, and its revival rule that only a SendToUser tells the user
# (GENERIC_REVIVAL_INSTRUCTION, ~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/
# runner/subagent-revival-prompt.ts:112). Untold, a woken run wrote "Nothing further to add, so
# I'll stay quiet." and the user saw it (verify runs 2026-11-11-05-58-10-22847 and
# 2026-11-16-10-22-33-50641).
UNSENT_REPORT_REPLY = (
    "A Subagent's report woke you, and you wrote plain assistant text instead of a "
    f"{SEND_TO_USER} call. Nobody saw that text. If it is your answer, or news the user is "
    f"waiting on, send it now with {SEND_TO_USER} and end_turn: true. If it was only a note to "
    "yourself and holds nothing anyone is waiting on, end your turn now with no text and no "
    f"{SEND_TO_USER}."
)

# For a click's wake that sent nothing: Grok Bot's hidden-click reply reminder ("This hidden turn
# is the user's own click on your card … it needs a reply", wake-outcomes.ts:5-11) with its
# undelivered-text nudge (UNDELIVERED_TEXT_NUDGE_BODY, ~/code/grok-re/static/sand-host/x-ce1748b/
# sand-host/sand-eval-runner.cjs:664412), less its shopping field.
UNSENT_WAKE_REPLY = (
    "This turn is the user's own click on your card, so it needs a reply, and you wrote it as "
    f"plain assistant text instead of a {SEND_TO_USER} call. Plain assistant text is NEVER shown "
    "to the user: they did NOT receive it and are still waiting. Deliver it now by actually "
    f"invoking the {SEND_TO_USER} tool, with end_turn: true. Make a real tool/function call, not "
    "text you write. Do not answer that it was already delivered: it was not, and only a real "
    f"{SEND_TO_USER} tool invocation reaches them."
)

# For a Comeback that sent nothing and ended on words: Grok Bot's stay-quiet wording above, with
# nothing sent before it (undelivered-reply-step-reminder.ts:9). A Comeback owes no reply, but
# its news written as words reached nobody (live re-drive 2026-11-16, P2 GHEN-cb1-forced: "One
# thing changed since my take, and it flips it…").
UNSENT_COMEBACK = (
    f"You wrote that as plain assistant text instead of a {SEND_TO_USER} call. Nobody saw that "
    f"text. If it is for the user, send it now with {SEND_TO_USER} and end_turn: true. If it was "
    "only a note to yourself and holds nothing anyone is waiting on, end your turn now with no "
    f"text and no {SEND_TO_USER}, and never tell the user about that note: they never saw it."
)

# Atlas's own, for a turn the user opened in a chat with coding jobs that sent nothing and ended on
# words: sent for it they would show no job card ("what did it change?" and "what files did it
# make?", answered from memory with no job word, live runs 2026-11-12-21-48-16-18994 and
# 2026-11-12-21-41-51-87752), so the run sends them itself, where SendToUser's rule on a job's
# words holds and the model judges which job they are about. What follows it says why: the words
# would be refused as written (`WOULD_BE_REFUSED`), or the turn worked on no job (`ITS_JOBS`). A
# turn that worked on a job needs neither: its words go with that job's card (`speaking`).
UNSENT_ABOUT_A_JOB = (
    f"You wrote your answer as plain assistant text instead of a {SEND_TO_USER} call, so nobody "
    f"saw it. Send it now with {SEND_TO_USER} and end_turn: true."
)
WOULD_BE_REFUSED = "As written, that send would be refused:"
ITS_JOBS = (
    "This chat has coding jobs. If your answer is about one, list it in coding_jobs so its card "
    "shows, and read it with CodingAgent get first when your answer rests on what it did or how "
    "it stands."
)

# Atlas's own, for a turn that sent a file whose checks didn't pass and then said nothing: the
# user saw only its card's "Unfinished" (PR #262's third run, 2 of 2). What is left follows it.
UNFINISHED_UNSAID = (
    f"You sent a file marked Unfinished, and the user hasn't been told what is left: its card "
    f"says only that its checks failed. Tell them now with {SEND_TO_USER}, in plain words, each "
    "thing left and what is wrong with it, and offer to fix it. What is left:"
)

_NEWS_REQUESTS = (
    command_news.WOKEN,
    coding_job_news.WOKEN,
    github_event_news.WOKEN,
    comeback_news.WOKEN,
)

# Added to either reminder above while the turn's Subagents still work: Grok Bot's "You are revived
# when it finishes" (latest-ce1748b/system-prompt.md:115). Told their words reached nobody, the
# live chats wrote "Waiting on the research run to come back." (2026-11-08 and 09).
HELPERS_WAKE_YOU = (
    "Your Subagents are still working and wake you when they finish: send only news, such as a "
    "correction or an answer, and never tell the user you are waiting on them."
)

# Grok Bot's AFTER_DELIVERY_BOOKKEEPING_TOOL_NAMES with its delivery tools: every other call is
# work whose result the words after it may report.
_NOT_WORK = frozenset({SEND_TO_USER, REACT_TO_MESSAGE, SET_STATUS, "TodoWrite"})


@dataclass(frozen=True)
class Due:
    """The reminder a run that ended on words alone gets, and whether words it ends on after it,
    or the words before it when it ends on none, stay private: true after a message with no work
    since, where an unsent note is likelier than a lost result, while the turn's Subagents work,
    where it is a waiting line, in a run a helper's report woke, whose plain words are its own
    notes, and in a Comeback, which owes no reply (`speaking`)."""

    text: str
    private: bool


def due(
    connection: sqlite3.Connection, session_id: str, task: Task | None, began_after: int | None
) -> Due | None:
    """The reminder a chat run of `task` that ends on words alone gets (`reminder`), from the
    session's active messages and the task's Subagents; None for none. `began_after` is the
    session's newest message when the run began. Every reminder to a run a helper's report woke
    is private: only its SendToUser reaches the user."""
    stored = active_history(connection, session_id)
    woken = _woken_turn(connection, task, stored, began_after)
    told = reminder(
        [each.message for each in stored],
        woken=woken,
        carded=lambda call_id: waits_on_its_card(connection, session_id, call_id),
        about_a_job=lambda words: _send_it_because(connection, session_id, words),
    )
    if not told:
        return None
    if told == UNSENT_COMEBACK:
        # Only its own send reaches the user: words it still ends on are a closing note.
        return Due(told, private=True)
    if told not in (UNDELIVERED_REPLY, UNDELIVERED_AFTER_MESSAGE, UNSENT_REPORT_REPLY):
        return Due(told, private=woken is not None)
    if task is not None and subagent_reports.unreported_subagents(connection, task.id):
        return Due(f"{told} {HELPERS_WAKE_YOU}", private=True)
    return Due(told, private=woken is not None or told == UNDELIVERED_AFTER_MESSAGE)


def _woken_turn(
    connection: sqlite3.Connection,
    task: Task | None,
    stored: Sequence[StoredMessage],
    began_after: int | None,
) -> list[Message] | None:
    """What a run a helper's report woke wrote, after `began_after`; None for any other run, and
    for one that took in the user's words, which opened a turn of theirs."""
    if task is None or not subagent_reports.reporting(connection, task.id):
        return None
    since = [each for each in stored if began_after is None or each.id >= began_after]
    if any(each.message.role == "user" and not each.message.summary for each in since):
        return None
    return [each.message for each in since if each.id != began_after]


def _send_it_because(connection: sqlite3.Connection, session_id: str, words: str) -> str | None:
    """Why words a typed turn of the chat ended on must go by the run's own SendToUser: they would
    be refused as a send (`job_words_refused`; the jobs the turn worked on count as listed, since
    words sent for it show their cards), or the chat has a coding job and the turn worked on none,
    so nothing says which job's card they need. None when they may be sent for it as they are."""
    worked = jobs_worked_on(connection, session_id)
    if refused := job_words_refused(connection, session_id, words, worked):
        return f"{WOULD_BE_REFUSED} {refused}"
    if not worked and coding_jobs.in_the_chat(connection, session_id):
        return ITS_JOBS
    return None


def reminder(
    history: Sequence[Message],
    *,
    woken: Sequence[Message] | None = None,
    carded: Callable[[str], bool] = lambda _: False,
    about_a_job: Callable[[str], str | None] = lambda _: None,
) -> str:
    """The reminder the run gets, whose newest stored message in `history` (the session's active
    messages) is its reply of words alone; "" for none. The turn is the one the user opened, a
    wake opened, or, for a run a helper's report woke, what that run wrote (`woken`, its reply
    last). In a wake for news, none, except in a Comeback that sent, reacted and carded nothing,
    `UNSENT_COMEBACK`. Otherwise, when the latest SendToUser that worked didn't end the turn,
    `UNDELIVERED_REPLY` after work beside or after it, `UNDELIVERED_AFTER_MESSAGE` with none; in
    a woken run that sent and reacted nothing, `UNSENT_REPORT_REPLY`; in a click's wake that did
    neither, `UNSENT_WAKE_REPLY`; in one the user typed that did neither, whose words would be
    sent for it, `UNSENT_ABOUT_A_JOB` when they must go by a send of its own (`about_a_job` says
    why: SendToUser's rule on a job's words, or a chat with coding jobs whose turn worked on
    none).
    None once a call since the latest send made a card that waits on the user (`carded`, by the
    call's id): the card is the ask, and words after it are the run's own. Words repeating a
    message the turn sent are no result. Before either, words or none, in any run of the chat
    (one a helper's report woke included), a file sent unfinished since the newest message to
    Atlas with no message after it: `UNFINISHED_UNSAID`, with what is left."""
    if not history or history[-1].role != "assistant" or history[-1].tool_calls:
        return ""
    if left := _unfinished_unsaid(_since_the_last_message(history[:-1])):
        return f"{UNFINISHED_UNSAID} {' '.join(left)}"
    words = even_words(history[-1].content)
    opened = (woken[:-1], None) if woken is not None else _turn(history[:-1])
    if not words or opened is None:
        return ""
    turn, opener = opened
    results = {m.tool_call_id: _arguments(m.content) for m in turn if m.role == "tool"}
    failed = {call_id for call_id, result in results.items() if "error" in result}
    # A wake for news is a turn Atlas opened itself, which owes no reply. Once it spoke (a
    # message, a reaction, a card), words after are its own: told, its closing words went out as
    # a message. A Comeback that said nothing is told once that its words reached nobody, since
    # they may be its news; another kind of news ends on them, as Grok Bot's revival does.
    if opener is not None and for_news(opener):
        told = _woken_by(opener, comeback_news.WOKEN) and not _spoke(turn, failed, carded)
        return UNSENT_COMEBACK if told else ""
    clicked = opener is not None and opener.display_metadata.hidden
    worked = reacted = False
    for message in reversed(turn):
        made = [
            (call.call_id, *concrete_call(call.name, call.arguments)) for call in message.tool_calls
        ]
        if any(call_id not in failed and carded(call_id) for call_id, _, _ in made):
            return ""
        sends = [
            (_arguments(arguments), results.get(call_id, {}))
            for call_id, name, arguments in made
            if name == SEND_TO_USER and call_id not in failed
        ]
        worked = worked or any(name not in _NOT_WORK for _, name, _ in made)
        reacted = reacted or any(
            name == REACT_TO_MESSAGE and call_id not in failed for call_id, name, _ in made
        )
        if not sends:
            continue
        if any(ends_turn(arguments, result) for arguments, result in sends):
            return ""
        said = {even_words(str(send.get("content", ""))) for send in _turn_sends(turn, failed)}
        if words in said:
            return ""
        return UNDELIVERED_REPLY if worked else UNDELIVERED_AFTER_MESSAGE
    if reacted:
        return ""
    if opener is None:
        return UNSENT_REPORT_REPLY
    if clicked:
        return UNSENT_WAKE_REPLY
    # The user's typed words: what the run ends on is sent for it (`speaking`), so it must be what
    # a send could say, with the card it needs.
    if not clicked and (why := about_a_job(history[-1].content)):
        return f"{UNSENT_ABOUT_A_JOB} {why}"
    return ""


def _turn(history: Sequence[Message]) -> tuple[Sequence[Message], Message] | None:
    """The turn's messages after the message that opened it, and that message: the user's words,
    or a hidden wake (a click on a chat card, or news); None for a turn nobody opened (Atlas's own
    words, a summary) or one an earlier reply already ended."""
    for index in range(len(history) - 1, -1, -1):
        message = history[index]
        if message.role == "user":
            shown = message.display_metadata
            # A click's wake is Atlas's own words too, for the model alone (`chat_wakes`).
            if message.summary or (shown.from_atlas and not shown.hidden):
                return None
            return history[index + 1 :], message
        if message.role == "assistant" and not message.tool_calls:
            return None
    return None


def for_news(wake: Message) -> bool:
    """Whether a hidden wake brought a background command's, a coding job's or GitHub's news, or
    is a Comeback (its Task note carries the request a run woken for news reads), not a click:
    news owes no reply, as Grok Bot's finished cloud agent owes none (`owesSubagentRevivalReply`,
    ~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/
    subagent-revival-prompt.ts, lines 64-70), so words it ends on alone are its own."""
    return wake.display_metadata.hidden and any(_woken_by(wake, woken) for woken in _NEWS_REQUESTS)


def _woken_by(wake: Message, request: str) -> bool:
    return any(request in note.trusted for note in wake.notes)


def _spoke(turn: Sequence[Message], failed: set[str | None], carded: Callable[[str], bool]) -> bool:
    """Whether a call of `turn` that worked sent a message, added a reaction or made a card that
    waits on the user."""
    return any(
        call.call_id not in failed
        and (
            concrete_call(call.name, call.arguments)[0] in (SEND_TO_USER, REACT_TO_MESSAGE)
            or carded(call.call_id)
        )
        for message in turn
        for call in message.tool_calls
    )


def _since_the_last_message(history: Sequence[Message]) -> Sequence[Message]:
    """The messages after the newest one to Atlas: the user's, or Atlas's own words on what woke
    it. A run a helper's report wakes may have none of its own, as the deck that went out
    Unfinished, unsaid, did (this round's live run)."""
    users = [index for index, message in enumerate(history) if message.role == "user"]
    return history[users[-1] + 1 :] if users else history


def _unfinished_unsaid(turn: Sequence[Message]) -> list[str]:
    """What is left of the files `turn`'s latest send of an unfinished file sent, when no text
    send worked after it; empty otherwise."""
    results = {m.tool_call_id: _arguments(m.content) for m in turn if m.role == "tool"}
    left: list[str] = []
    for message in turn:
        for call in message.tool_calls:
            name, arguments = concrete_call(call.name, call.arguments)
            result = results.get(call.call_id, {})
            if name != SEND_TO_USER or "error" in result:
                continue
            if unfinished := result.get(SENT_UNFINISHED):
                left = [str(each) for each in cast(list[object], unfinished)]
            elif _arguments(arguments).get("type", "text") == "text":
                left = []
    return left


def _turn_sends(turn: Sequence[Message], failed: set[str | None]) -> list[dict[str, object]]:
    return [
        _arguments(arguments)
        for message in turn
        for call in message.tool_calls
        for name, arguments in [concrete_call(call.name, call.arguments)]
        if name == SEND_TO_USER and call.call_id not in failed
    ]


def _arguments(arguments: str) -> dict[str, object]:
    try:
        parsed: object = json.loads(arguments or "{}")
    except ValueError:
        return {}
    return cast(dict[str, object], parsed) if isinstance(parsed, dict) else {}


def even_words(text: str) -> str:
    """`text` as a repeat of it is told: the same words, however spaced."""
    return " ".join(text.split())
