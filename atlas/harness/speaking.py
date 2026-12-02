"""A chat run that talks to the user only through SendToUser: the messages it sent, as events, and
nothing of what it wrote outside them, its reasoning included. Words it ends on after a model
step that sent nothing, or sent only beside calls that brought results to report, or after a
message the user sent into the run, are sent for it and its Trace marked `unsent_answer`, unless
they repeat a message it sent; a step that only kept Atlas's own records (its to-do list, its
Open items) changes neither, and a call whose card waits on the user answered as a message does
(the card is the ask: words after it are the run's own). So are a Check-in and words it still
ends on after Grok Bot's undelivered-reply reminder (`undelivered_reply`), unless they repeat or
the reminder kept them private (after a message with no work since, or while the turn's Subagents
work: Grok Bot never narrates a wait,
docs/adr/2026-11-11-a-chat-tells-every-update-and-never-narrates-a-wait.md; and in a run a
helper's report woke, reminded even when it sent nothing,
docs/adr/2026-11-16-a-woken-runs-words-reach-the-user-only-through-send-to-user.md). None of
these is sent while an approval or money card the turn raised waits on the user
(`holds_the_turn`), whatever else the turn did: the card is the whole ask. A stall notice always is
(docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md). A run that carries on
after its task's run before it was cut off (`_CUT_OFF`: it yielded, or its model call failed, or
its checkpoint couldn't be saved) starts from what the turn said, every message read back from the
stored ones since the turn's first, so it never says it again (`_Turn.so_far`); any other run
starts afresh. While it works, its Status line says what it is doing: what its last SetStatus
set, else a phrase for the kind of step it runs (a message or reaction leaves it as it is); the
run's end clears it (GLOSSARY: Status line). A Compose press shows only its result, with the
Status line from its steps while it works (`status_lined`)."""

import sqlite3
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import aclosing
from dataclasses import replace
from typing import Any, Literal

from atlas.harness.events import (
    CorrectionTaken,
    MessageComplete,
    MessageDelta,
    MessageRetract,
    MessageSent,
    Reacted,
    RunEvent,
    StatusLine,
    Thinking,
    ToolComplete,
    ToolStart,
)
from atlas.harness.undelivered_reply import even_words, for_news
from atlas.store import info_card_ids, model_holds, reactions, resumes, run_marks, runs
from atlas.store.question_steps import Question
from atlas.store.sessions import Message, active_history, tool_result
from atlas.store.tasks import Task
from atlas.tools.registry import (
    REACT_TO_MESSAGE,
    SEND_TO_USER,
    SET_STATUS,
    STATUS_PHRASES,
    SentMessage,
    StatusKind,
    as_sent,
    concrete_call,
    holds_the_turn,
    in_a_run,
    jobs_worked_on,
    keeps_records,
    on_the_cloud_computer,
    parse_arguments,
    read_sent,
    read_status,
    status_kind,
    waits_on_its_card,
    with_cards,
)

UNSENT_ANSWER = "unsent_answer"

# What a call is to the words a run ends on: Atlas talking (a send or a reaction), Atlas keeping
# its own records, whose results it never tells the user, or a call bringing back something the
# words after it may report. A message sent beside a call that reports was written before that
# call's result, so it can't be the answer the words after the call give.
type _CallKind = Literal["speaks", "keeps_records", "reports"]


def _kind_of(name: str, arguments: Mapping[str, Any]) -> _CallKind:
    """What the call is, as its tool declares (`InARun.speaks`, `InARun.keeps_records`)."""
    if in_a_run(name).speaks:
        return "speaks"
    if keeps_records(name, arguments):
        return "keeps_records"
    return "reports"


async def spoken(
    events: AsyncGenerator[RunEvent],
    connection: sqlite3.Connection,
    ended_on: Callable[[], int | None],
    keep_sent: Callable[[SentMessage], None],
    now: Callable[[], float],
    session_id: str,
    task: Task | None,
) -> AsyncGenerator[RunEvent]:
    """The run's `events` as a run that talks through SendToUser reports them: no words or
    reasoning as they stream, a MessageSent after each send that worked, a StatusLine each time
    the line changes (cleared just before the ending), and an ending whose text is its last
    message. `ended_on` names the stored message its latest model call wrote, which tells one
    model step's calls from the next; `keep_sent` stores words sent for the run as sent, with the
    coding jobs whose cards they show (each job the turn worked on, `jobs_worked_on`), so a
    reopened chat shows them as the live one did. A message listing info cards is written with
    the cards it showed in the chat `session_id` (`sent_message.with_cards`). Words it ends on
    are never sent for it while an approval or money card of `task`'s turn waits on the user
    (`holds_the_turn`)."""
    async with aclosing(events) as source:
        async for event in _spoken(source, connection, ended_on, keep_sent, now, session_id, task):
            yield event


async def _spoken(
    events: AsyncGenerator[RunEvent],
    connection: sqlite3.Connection,
    ended_on: Callable[[], int | None],
    keep_sent: Callable[[SentMessage], None],
    now: Callable[[], float],
    session_id: str,
    task: Task | None,
) -> AsyncGenerator[RunEvent]:
    started: dict[str, ToolStart] = {}
    turn = _Turn.so_far(connection, session_id)
    steps = turn.steps
    status_line = _Status()
    async for event in events:
        match event:
            case MessageDelta() | MessageRetract() | Thinking():
                continue
            case ToolStart(call_id=call_id, name=name):
                started[call_id] = event
                steps.call(ended_on(), _kind_of(name, event.arguments), call_id)
                yield event
                if changed := status_line.step(call_id, name, event.arguments):
                    yield changed
                continue
            case ToolComplete(call_id=call_id, name=name, ok=ok) if name == REACT_TO_MESSAGE:
                yield event
                begun = started.get(call_id)
                message_id = reactions.message_id_of(
                    str(begun.arguments.get("message_address", "")) if begun else ""
                )
                if ok and message_id is not None:
                    yield Reacted(message_id, turn.reacted(connection, message_id))
                continue
            case ToolComplete(call_id=call_id, name=name, ok=ok) if name == SET_STATUS:
                yield event
                begun = started.get(call_id)
                if ok and begun and (changed := status_line.chosen(read_status(begun.arguments))):
                    yield changed
                continue
            case ToolComplete(call_id=call_id, name=name, ok=ok) if name == SEND_TO_USER:
                yield event
                begun = started.get(call_id)
                if ok and begun:
                    sent = _sent(connection, session_id, call_id, begun.arguments)
                    if message := turn.sent(sent):
                        yield MessageSent(call_id, message)
                continue
            case ToolComplete(call_id=call_id):
                if waits_on_its_card(connection, session_id, call_id):
                    steps.carded(call_id)
                yield event
                if changed := status_line.finished(call_id):
                    yield changed
                continue
            case CorrectionTaken():
                steps.heard()
            case MessageComplete(status="complete", text=text) if text.strip() and (
                event.stalled
                or (
                    even_words(text) not in turn.said
                    and not (task is not None and holds_the_turn(connection, task))
                    and (
                        event.checked_in
                        or event.told == "sent"
                        or (
                            steps.quiet
                            and event.told != "private"
                            and not _woken_for_news(connection, session_id)
                        )
                    )
                )
            ):
                # A stall notice is the engine's, and the user must hear each pause, even word
                # for word as one before. While a card the turn raised waits, it is the whole ask
                # and the answer on it wakes the run, so nothing else the run wrote goes out
                # (live run 2026-11-12-21-41-51-87752: a refused send about the card, then words
                # under it). A Check-in is the closing call's answer, which can't call
                # SendToUser; words written after being told they reached nobody are meant for
                # the user, unless the reminder left sending them to the model alone. A wake for
                # news may end in silence (Grok Bot's revival), so its words alone are its own.
                ended = turn.ended_on(text, jobs_worked_on(connection, session_id))
                yield MessageSent(None, ended)
                keep_sent(ended)
                _ended_unsent(now())
            case _:
                pass
        if isinstance(event, MessageComplete):
            if cleared := status_line.ended():
                yield cleared
            if event.status != "yielded":
                # A yield's text is the checkpoint its task carries on from, never shown.
                event = replace(
                    event,
                    text=turn.last.content if turn.last else "",
                    held="",
                    before_steps=False,
                )
        yield event


async def status_lined(events: AsyncGenerator[RunEvent]) -> AsyncGenerator[RunEvent]:
    """A run that shows only its result, a Compose press: its `events` with a StatusLine each time
    the line changes, a phrase for the kind of step it runs, cleared just before
    its ending. Its steps, reasoning and streamed words reach no client (`LiveSession._shown`)."""
    status_line = _Status()
    async with aclosing(events) as source:
        async for event in source:
            if isinstance(event, MessageComplete) and (cleared := status_line.ended()):
                yield cleared
            yield event
            if isinstance(event, ToolStart) and (
                changed := status_line.step(event.call_id, event.name, event.arguments)
            ):
                yield changed
            if isinstance(event, ToolComplete) and (changed := status_line.finished(event.call_id)):
                yield changed


class _Turn:
    """What the turn said so far: its steps (`_Steps`), its last message, and the words of each
    message it sent, so words repeating one are never sent again."""

    def __init__(self) -> None:
        self.steps = _Steps()
        self.last: SentMessage | None = None
        self.said: set[str] = set()

    @classmethod
    def so_far(cls, connection: sqlite3.Connection, session_id: str) -> "_Turn":
        """The turn the run begins in: for a run that carries on after one cut off
        (`_carries_on`), the turn as its stored messages tell it, read back to the message that
        opened it, as if one run had done both; for any other, a fresh one. A run woken by a
        helper or a command that finished has its own words to say; one pressed on with Continue
        past a pause other than the model API's (a stall, too long a task) starts afresh too."""
        turn = cls()
        if not _carries_on(connection):
            return turn
        history = active_history(connection, session_id)
        opened = next(
            (at for at in range(len(history) - 1, -1, -1) if _opens(history[at].message)), None
        )
        if opened is None:
            return turn
        stored = history[opened + 1 :]
        worked = {
            each.message.tool_call_id
            for each in stored
            if each.message.role == "tool" and each.message.display_metadata.ok
        }
        for each in stored:
            message = each.message
            if message.role == "user":
                turn.steps.heard()  # a message the user sent into a run
            if message.role != "assistant":
                continue
            if message.display_metadata.sent:
                turn.ended_on(message.content)
            for call in message.tool_calls:
                name, raw = concrete_call(call.name, call.arguments)
                arguments = parse_arguments(raw) or {}
                turn.steps.call(each.id, _kind_of(name, arguments), call.call_id)
                if call.call_id not in worked:
                    continue
                if waits_on_its_card(connection, session_id, call.call_id):
                    turn.steps.carded(call.call_id)
                elif name == SEND_TO_USER:
                    turn.sent(_sent(connection, session_id, call.call_id, arguments))
                elif name == REACT_TO_MESSAGE:
                    address = str(arguments.get("message_address", ""))
                    if (message_id := reactions.message_id_of(address)) is not None:
                        turn.reacted(connection, message_id)
        return turn

    def sent(self, message: SentMessage | Question | str) -> SentMessage | None:
        """A SendToUser that worked sent `message`: it, unless it is a widget, which the question
        card shows (`questions.asked`), not a bubble, or arguments that make neither."""
        if isinstance(message, str):
            return None
        self.steps.replied = True
        if not isinstance(message, SentMessage):
            return None
        self.last = message
        self.said.add(even_words(message.content))
        return message

    def reacted(self, connection: sqlite3.Connection, message_id: int) -> str | None:
        """A ReactToMessage worked on the user's message `message_id`: its reaction now. A
        reaction added is Atlas's reply too; one taken off says nothing."""
        reaction = reactions.reaction_of(connection, message_id)
        self.steps.replied = self.steps.replied or reaction is not None
        return reaction

    def ended_on(self, text: str, jobs: tuple[str, ...] = ()) -> SentMessage:
        """The words a run ended on were sent for it, with the cards of the coding jobs `jobs`."""
        self.last = SentMessage("text", text.strip(), coding_jobs=jobs)
        self.said.add(even_words(text))
        return self.last


# How the run before ended when its task carries on mid-turn with no new message from the user:
# it yielded (a checkpoint, a clean restart); its model call failed and the task waits on the
# model API to try it again (`task_progress.defer`), on the model to be callable for anyone
# (`model_holds`), or on the user's Try again once the API's tries ran out; or its checkpoint
# couldn't be saved and Atlas picks the work up itself (`resumes`).
_CUT_OFF: frozenset[tuple[runs.Ending | None, str | None]] = frozenset(
    {
        ("yielded", None),
        ("waiting", "provider"),
        ("waiting", "provider-exhausted"),
        ("waiting", model_holds.MODEL),
        ("waiting", resumes.LOST_PLACE),
    }
)


def _carries_on(connection: sqlite3.Connection) -> bool:
    """Whether the current run carries on after its task's run before it was cut off."""
    running = runs.current.get()
    run = runs.find(connection, running.id) if running else None
    if run is None or run.task_id is None:
        return False
    before = [each for each in runs.of_task(connection, run.task_id) if each.id != run.id]
    return bool(before) and (before[-1].ending, before[-1].detail) in _CUT_OFF


def _woken_for_news(connection: sqlite3.Connection, session_id: str) -> bool:
    """Whether the turn going on opened with a hidden wake for news (`for_news`)."""
    history = active_history(connection, session_id)
    opening = next((each.message for each in reversed(history) if _opens(each.message)), None)
    return opening is not None and for_news(opening)


def _opens(message: Message) -> bool:
    """The message opened a turn: the user's, or one written as theirs (a click's wake, Atlas's
    own words, a summary), never one they sent into a run that was working."""
    return message.role == "user" and not message.display_metadata.out_of_band


def _sent(
    connection: sqlite3.Connection, session_id: str, call_id: str, arguments: Mapping[str, Any]
) -> SentMessage | Question | str:
    """What a SendToUser call that worked sent, as its result says it showed it (`as_sent`): a
    message listing info cards is written with the cards it showed in the chat (`with_cards`)."""
    message = read_sent(dict(arguments))
    if not isinstance(message, SentMessage):
        return message
    result = tool_result(connection, session_id, call_id)
    message = as_sent(message, (parse_arguments(result) if result else None) or {})
    if message.cards:
        message = with_cards(message, info_card_ids.shown_by(connection, session_id, call_id))
    return message


class _Steps:
    """Whether the words a run ends on are sent for it, decided per model step: a step whose calls
    sent a message or a widget or added a reaction, and found nothing new, leaves the run having
    replied, so words after it would only repeat it; a step whose calls sent none, one whose
    other calls brought results to report (a holding line beside a lookup), or a message the
    user sent into the run, leaves it quiet, so words after it are delivered. A step that only
    kept Atlas's own records leaves it as it was: words after it are about that bookkeeping. A
    call whose card waits on the user replied, as a message does: the card is the ask."""

    def __init__(self) -> None:
        self._quiet = True
        # The model step whose calls are running, by the stored message that made them.
        self._step: int | None = None
        self._open = False
        # One of the open step's calls replied.
        self.replied = False
        # The open step's calls that brought a result the words after it may report.
        self._reporting: set[str] = set()
        # One of the open step's calls did more than keep Atlas's own records.
        self._counts = False

    def call(self, step: int | None, kind: _CallKind, call_id: str) -> None:
        """A call of model step `step` began: a new step closes the one before."""
        if not self._open or step != self._step:
            self._close()
            self._step, self._open = step, True
        if kind == "reports":
            self._reporting.add(call_id)
        self._counts = self._counts or kind != "keeps_records"

    def carded(self, call_id: str) -> None:
        """The call made a card that waits on the user: it answered, and brought nothing to
        report."""
        self._reporting.discard(call_id)
        self.replied = True

    def heard(self) -> None:
        """The run took a message the user sent into it: words after it answer it."""
        self._close()
        self._quiet = True

    @property
    def quiet(self) -> bool:
        """Nothing was sent since the last step that sent nothing, the user's latest message in
        the run, or the run's start."""
        return self._answered_nothing() if self._open and self._counts else self._quiet

    def _answered_nothing(self) -> bool:
        return not self.replied or bool(self._reporting)

    def _close(self) -> None:
        if self._open and self._counts:
            self._quiet = self._answered_nothing()
        self._open, self.replied, self._counts = False, False, False
        self._reporting = set()


class _Status:
    """The run's Status line: what its last SetStatus set, which stands until the next one, else a
    phrase for the kind of work its last step is (`status_line`), kept while the steps stay that
    kind and drawn in turn from the kind's phrases when they change to it; a message or reaction
    leaves it as it is, so a step never clears it. Beside it, whether a step on the cloud computer
    runs now (`on_the_cloud_computer`), whatever the line says, so a line Atlas set never hides it
    (Grok Bot lights its header from the chat's running computerUse helpers, not its status words:
    `~/code/grok-re/static/v0793/extracted/dist/renderer/assets/index.eager-app-Bpx4jnxc.js`
    app@2914148, app@2914728). Each change of either is a StatusLine to send. A message the user
    sends into the run changes nothing: only the run's end clears it."""

    def __init__(self) -> None:
        self.line: str | None = None
        self.set_by_atlas = False
        self.kind: StatusKind | None = None
        self.drawn: dict[StatusKind, int] = {}
        # The calls on the cloud computer running now, and whether the last line sent said so.
        self.on_computer: set[str] = set()
        self.said_on_computer = False

    def chosen(self, line: str | None) -> StatusLine | None:
        if line is None:
            return None
        self.set_by_atlas = True
        return self._to(line)

    def step(self, call_id: str, name: str, arguments: dict[str, Any]) -> StatusLine | None:
        """A step began: a phrase for its kind of work, unless Atlas set its own; and on the cloud
        computer while it runs, when it is a step there."""
        if on_the_cloud_computer(name, arguments):
            self.on_computer.add(call_id)
        kind = status_kind(name, arguments) or "working"
        phrases = STATUS_PHRASES[kind]
        if self.set_by_atlas or not phrases or kind == self.kind:
            return self._to(self.line)
        self.kind, drawn = kind, self.drawn.get(kind, 0)
        self.drawn[kind] = drawn + 1
        return self._to(phrases[drawn % len(phrases)])

    def finished(self, call_id: str) -> StatusLine | None:
        """A step ended: off the cloud computer once no step there runs."""
        self.on_computer.discard(call_id)
        return self._to(self.line)

    def ended(self) -> StatusLine | None:
        self.set_by_atlas, self.kind = False, None
        self.on_computer.clear()
        return self._to(None)

    def _to(self, line: str | None) -> StatusLine | None:
        on = bool(self.on_computer) and line is not None
        if line == self.line and on == self.said_on_computer:
            return None
        self.line, self.said_on_computer = line, on
        return StatusLine(line, on_cloud_computer=on)


def _ended_unsent(now: float) -> None:
    """The run ended on words it didn't send, which were sent for it: its Trace is marked, so the
    live runs tell how often Atlas forgets SendToUser."""
    if (running := runs.current.get()) is not None:
        run_marks.mark(running.database, running.id, UNSENT_ANSWER, 1, now=now)
