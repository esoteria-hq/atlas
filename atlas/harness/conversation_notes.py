"""What Atlas writes into the conversation, once, when the model must hear it, and never rebuilds
after the history (docs/adr/2026-10-22-the-conversation-is-written-once.md): the Task note at a
run's start, after the user's words it takes in, with a request Atlas makes (Grok Bot's
undelivered-reply reminder among them) and right after a compaction's summary; and, on the
newest tool result while the run works, news of what the model hasn't heard: the cards the user
decided, its Subagents' changes, and its background commands' and coding jobs' news and GitHub's
of a coding job's pull request (`command_news`, `coding_job_news`, `github_event_news`), which a
woken run's Task note carries instead, as a Comeback's carries what it knows (`comeback_news`).
Also taking a line the user forgot out of what sessions were shown of memory (`forget_shown`):
their notes' copies of it and their frozen prompts."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC
from typing import TYPE_CHECKING

from atlas.harness import (
    card_answer,
    coding_job_news,
    comeback_news,
    command_news,
    frozen_prompt,
    github_event_news,
)
from atlas.harness.approval_outcomes import outcome_lines
from atlas.harness.budget import CLOSING_REQUESTS
from atlas.harness.chat_prompt import REPORT as CHAT_REPORT
from atlas.harness.delegating_prompt import HANDED_OFF
from atlas.harness.messages import well_formed
from atlas.harness.prompt_text import BATCH_REPORT_NOTE, TODO_REMINDER
from atlas.harness.rep_time import decided_line
from atlas.harness.task_context import child_blocker, worked_for
from atlas.harness.task_note import task_note
from atlas.memory.context import MEMORY_CHANGED, without_forgotten
from atlas.source_evidence import ContextNote, context_of
from atlas.store import reactions, subagent_reports, task_sources, tasks
from atlas.store.approvals import take_outcomes, told_in
from atlas.store.db import transaction
from atlas.store.frozen_prompts import freeze_system_prompt, frozen_system_prompt
from atlas.store.lifecycles import TASKS
from atlas.store.sessions import (
    Message,
    StoredMessage,
    StoredNote,
    active_history,
    add_note,
    rewrite_notes_holding,
)
from atlas.text_security import redact
from atlas.tools.registry import one_look

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

# A Subagent's change the parent hears of: it finished, or it waits.
_TOLD_STATUSES = TASKS.group("not_going")


def history(run: "RunContext") -> list[Message]:
    """The run's next call's history: the active messages, well formed, with what was written
    into the conversation after each."""
    return well_formed(
        [
            replace(
                _addressed(stored) if run.speaks else stored.message,
                pictures=run.pictures.get(stored.id, ()),
            )
            for stored in active_history(run.connection, run.session_id)
        ]
    )


def _addressed(stored: StoredMessage) -> Message:
    """A user message as a run that talks through SendToUser sends it: its address first, which
    ReactToMessage names it by (`store.reactions`); Atlas's own words for the model, a hidden wake
    or a summary have none."""
    message = stored.message
    shown = message.display_metadata
    if message.role != "user" or message.summary or shown.hidden or shown.from_atlas:
        return message
    sent = message.content if message.api_content is None else message.api_content
    return replace(message, api_content=reactions.addressed(stored.id, sent))


def write(run: "RunContext", grace: bool) -> None:
    """Before a call: the Task note after the newest message at the run's start, after the user's
    words it took in and with a request Atlas makes, each once; otherwise news on the newest
    tool result, when there is any the model hasn't heard."""
    stored = active_history(run.connection, run.session_id)
    if not stored:
        return
    newest = stored[-1]
    closing = _closing(run, grace)
    asks = _asks(run, closing, newest.message)
    if not run.noted or not asks <= run.asked:
        run.asked |= asks
        _write_note(run, newest, closing)
    elif newest.message.role == "tool":
        _tell_news(run, newest.id)


def after_summary(run: "RunContext") -> None:
    """After a compaction the next call writes the Task note as it reads then after the newest
    message (`write`, with any request it makes, once): the summary may blur the record, the
    note is exact (directions, steps and receipts, cards, the to-do list) and newer than any
    note the recent tail kept. The compaction rewrote the request, so it costs no cache. Not
    when the run's note from moments ago is the tail's newest."""
    stored = active_history(run.connection, run.session_id)
    if stored and not (run.noted and stored[-1].id == run.note_on):
        run.noted = False


# Sent once, with the call after a reply that reached its output limit (`OutputLimitReached`):
# none of that reply was kept, and the same request would stop at the same place.
OUTPUT_LIMIT_NOTE = (
    "Your last reply reached the output limit before it was finished, so none of it was kept: "
    "no words and no tool call. Do the same work again, with large content in parts: several "
    "smaller tool calls, or a shorter reply, each well under that limit."
)


def private_request(run: "RunContext", grace: bool) -> str:
    """A request sent after the history as the developer and never stored: the output-limit note
    after a reply cut off there, or a private checkpoint's request. Its reply isn't stored either,
    so no later call holds a request it left unanswered."""
    if not grace:
        return OUTPUT_LIMIT_NOTE if run.output_limited else ""
    if run.closing != "checkpoint":
        return ""
    return _note(run, CLOSING_REQUESTS["checkpoint"]).trusted


def _closing(run: "RunContext", grace: bool) -> str | None:
    if grace:
        return None if run.closing == "checkpoint" else CLOSING_REQUESTS[run.closing]
    return run.owes_send or card_answer.request(run.answering)


def _asks(run: "RunContext", closing: str | None, newest: Message) -> set[str]:
    """The requests this call's note would carry: the wrap-up (a Check-in, a Subagent's limit),
    the answer before a card, the To-do reminder, the Subagents' report."""
    asks: set[str] = set()
    if closing:
        asks.add(closing)
    if run.reminding:
        asks.add(TODO_REMINDER)
    task = run.tool_context.task
    if (
        task
        and newest.role in ("assistant", "user")
        and subagent_reports.reporting(run.connection, task.id)
    ):
        asks.add(
            CHAT_REPORT if task.trigger == "chat" and task.toolset == "chat" else BATCH_REPORT_NOTE
        )
    return asks


def _note(run: "RunContext", closing: str | None) -> ContextNote:
    return task_note(
        run.connection,
        run.tool_context.task,
        frozen_prompt=run.instructions,
        history=history(run),
        skill_note=run.skill_note,
        closing_request=closing,
        reminding=run.reminding,
        tools=run.tools,
        as_of=run.clock().astimezone(run.zone or UTC),
        context=run.tool_context,
    )


def _write_note(run: "RunContext", after: StoredMessage, closing: str | None) -> None:
    """The Task note as it reads now, after `after`, with what became of the cards the user
    decided that the model hasn't heard in its evidence. It states the cards and Subagents as
    they stand, so they count as heard."""
    note = _note(run, closing)
    with transaction(run.connection):
        settled = take_outcomes(run.connection, run.session_id, now=run.now())
        if settled:
            decided = decided_line(outcome_lines(run.connection, settled))
            note = ContextNote(
                note.trusted, note.task_state, f"{note.context}\n\n{decided}".strip()
            )
        task = run.tool_context.task
        for news, woken in _woken_news(run):
            note = ContextNote(
                f"{note.trusted}\n\n{woken}".strip(),
                note.task_state,
                "\n\n".join([note.context, *news]).strip(),
            )
        evidence = note.evidence_text() if note.task_state or note.context else ""
        add_note(
            run.connection,
            after.id,
            StoredNote(evidence=evidence, trusted=note.trusted),
            now=run.now(),
        )
        told_in(run.connection, settled, after.id)
        if task:
            run.connection.execute(
                "UPDATE tasks SET parent_told=status||':'||COALESCE(wait_reason,'') "
                "WHERE parent_id=? AND superseded=0",
                (task.id,),
            )
    run.noted = True
    run.note_on = after.id


def _woken_news(run: "RunContext") -> list[tuple[list[str], str]]:
    """The background commands', coding jobs' and GitHub's news the run hasn't been told, and a
    Comeback's facts, each with the request a run woken to hear it reads, now counted as told."""
    task = run.tool_context.task
    if task is None:
        return []
    told = [
        (command_news.take(run.connection, task.id), command_news.WOKEN),
        (coding_job_news.take(run.connection, task.id), coding_job_news.WOKEN),
        (github_event_news.take(run.connection, task.id), github_event_news.WOKEN),
        (
            comeback_news.take(run.connection, task.id, now=run.now(), zone=run.zone),
            comeback_news.WOKEN,
        ),
    ]
    return [(news, woken) for news, woken in told if news]


def _tell_news(run: "RunContext", result_id: int) -> None:
    """Cards the user decided and Subagents' changes the model hasn't heard, once, on the newest
    tool result: the outboxes the user's next message and a resumed run would also empty; and the
    run's delegation nudge (`after_step.nudge`), silence reminder
    (`silence_reminders.after_step`) and guide reminders (`guide_reminders.after_step`), stored
    there so later requests still extend them."""
    with transaction(run.connection):
        settled = take_outcomes(run.connection, run.session_id, now=run.now())
        news = [decided_line(outcome_lines(run.connection, settled))] if settled else []
        news += _subagent_news(run)
        if task := run.tool_context.task:
            news += command_news.take(run.connection, task.id)
            news += coding_job_news.take(run.connection, task.id)
            news += github_event_news.take(run.connection, task.id)
        news += [note for note in (_delegate_note(run), run.reminder) if note]
        news += run.guide_reminders
        for line in news:
            add_note(run.connection, result_id, StoredNote(news=line), now=run.now())
        told_in(run.connection, settled, result_id)


def _delegate_note(run: "RunContext") -> str:
    """The run's delegation nudge, but no `HANDED_OFF` once every Subagent it started has
    reported (one finished before the run heard it started, or a Task waited for it): nothing
    is left to wake the run, so it answers from the report instead of waiting on it."""
    task = run.tool_context.task
    if (
        run.delegate_note == HANDED_OFF
        and task
        and not subagent_reports.unreported_subagents(run.connection, task.id)
    ):
        return ""
    return run.delegate_note


def _subagent_news(run: "RunContext") -> list[str]:
    """One line for each Subagent that finished or waits since its parent last heard of it,
    marked heard; a finished one's report counts as read, as when CheckSubagent reads it."""
    parent = run.tool_context.task
    if parent is None:
        return []
    changed = [
        child
        for child in tasks.children(run.connection, parent.id)
        if not child.superseded
        and child.status in _TOLD_STATUSES
        and _state(child) != _told(run, child.id)
    ]
    lines: list[str] = []
    for child in changed:
        job = redact(child.instruction)[:200]
        if child.status == "waiting":
            why = child_blocker(run.connection, child)
            lines.append(
                f"[Subagent {child.id} ({job}) waits: {child.wait_reason}"
                + (f", {why}" if why else "")
                + "]"
            )
        else:
            report = task_sources.report(
                run.connection, parent, "child result " + child.id, child.result, now=run.now()
            )
            ran = worked_for(run.connection, child, run.now())
            lines.append(
                f"[Subagent {child.id} ({job}) {child.status} after {ran} of work: {report}]"
            )
        run.connection.execute(
            "UPDATE tasks SET parent_told=? WHERE id=?", (_state(child), child.id)
        )
    subagent_reports.mark_reported(run.connection, [c.id for c in changed if c.status != "waiting"])
    return lines


def forget_shown(connection: sqlite3.Connection, forgotten: Callable[[str], bool]) -> bool:
    """The user's Forget of a line, in what sessions were shown of memory: every stored Task
    note's copy of changed memory loses the lines `forgotten` holds, the rest of the note as it
    was, and each session whose frozen prompt holds one has its prompt built again from memory as
    it is now, as a compaction builds it (`frozen_prompt.rebuilt`): its history and its run stay,
    a run going finishes its turn on the prompt it began with, and the next reads the new one.
    The chat's own messages are the user's to delete. Whether a prompt still holds such a line
    after: the store it came from couldn't be rewritten."""
    rewrite_notes_holding(connection, MEMORY_CHANGED, lambda note: _without(note, forgotten))
    frozen_for = connection.execute(
        "SELECT id, model FROM sessions WHERE system_prompt_hash IS NOT NULL"
    ).fetchall()
    still_shown = False
    with one_look():
        for session_id, model in frozen_for:
            if _shows(frozen_system_prompt(connection, session_id), forgotten):
                prompt = frozen_prompt.rebuilt(connection, session_id, model=model)
                freeze_system_prompt(connection, session_id, prompt)
                still_shown = still_shown or _shows(prompt, forgotten)
    return still_shown


def _shows(prompt: str | None, forgotten: Callable[[str], bool]) -> bool:
    return prompt is not None and without_forgotten(prompt, forgotten) != prompt


def _without(note: StoredNote, forgotten: Callable[[str], bool]) -> StoredNote:
    """`note` with the forgotten lines out of its copy of changed memory."""
    context = context_of(note.evidence)
    kept = without_forgotten(context, forgotten)
    if kept == context:
        return note
    state = json.loads(note.evidence)["atlas_context_evidence"]["task_state"]
    return replace(note, evidence=ContextNote(note.trusted, state, kept).evidence_text())


def _state(child: tasks.Task) -> str:
    return f"{child.status}:{child.wait_reason or ''}"


def _told(run: "RunContext", child_id: str) -> str:
    row = run.connection.execute("SELECT parent_told FROM tasks WHERE id=?", (child_id,)).fetchone()
    return str(row[0]) if row else ""
