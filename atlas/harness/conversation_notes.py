"""What Atlas writes into the conversation, once, when the model must hear it, and never rebuilds
after the history (docs/adr/2026-10-22-the-conversation-is-written-once.md)."""

import json
import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC
from typing import TYPE_CHECKING

from atlas.harness import (
    card_answer,
    coding_job_news,
    comeback_news,
    command_news,
    disk_pressure,
    frozen_prompt,
    github_event_news,
    lessons_note,
    search_reminders,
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
from atlas.memory.context import MEMORY_CHANGED, RECALLED_MEMORY, without_forgotten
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

_TOLD_STATUSES = TASKS.group("not_going")


def history(run: "RunContext") -> list[Message]:
    """The run's next call's history: the active messages, well formed, with what was written
    into the conversation after each."""
    pictures = run.pictures
    speaks = run.speaks
    messages: list[Message] = []
    for stored in active_history(run.connection, run.session_id):
        message = _addressed(stored) if speaks else stored.message
        if pictures and (pics := pictures.get(stored.id)):
            message = replace(message, pictures=pics)
        messages.append(message)
    return well_formed(messages)


def _addressed(stored: StoredMessage) -> Message:
    message = stored.message
    shown = message.display_metadata
    if message.role != "user" or message.summary or shown.hidden or shown.from_atlas:
        return message
    sent = message.content if message.api_content is None else message.api_content
    return replace(message, api_content=reactions.addressed(stored.id, sent))


def will_write_note(run: "RunContext", *, grace: bool) -> bool:
    """Whether `write(run, grace)` will write a fresh Task note (and thus read `run.skill_note`)."""
    stored = active_history(run.connection, run.session_id)
    if not stored:
        return False
    asks = _asks(run, _closing(run, grace), stored[-1].message)
    return not run.noted or not asks <= run.asked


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
    message (`write`, with any request it makes, once): the summary may blur the record, the note is
    exact (directions, steps and receipts, cards, the to-do list) and newer than any note the recent
    tail kept."""
    stored = active_history(run.connection, run.session_id)
    if stored and not (run.noted and stored[-1].id == run.note_on):
        run.noted = False


OUTPUT_LIMIT_NOTE = (
    "Your last reply reached the output limit before it was finished, so none of it was kept: "
    "no words and no tool call. Do the same work again, with large content in parts: several "
    "smaller tool calls, or a shorter reply, each well under that limit."
)

FIRST_STEP_PACE = (
    "[Opening step: keep thinking brief on this step. For a quick 1-2 call lookup, run the tool "
    "immediately without an acknowledgement turn and answer directly once it returns. For longer "
    "work, send one short SendToUser acknowledgement alongside your first tool call. If answering "
    "directly without tools, think as thoroughly as the answer needs.]"
)


def private_request(run: "RunContext", grace: bool) -> str:
    """A request sent after the history as the developer and never stored: the output-limit note
    after a reply cut off there, or a private checkpoint's request."""
    if not grace:
        return OUTPUT_LIMIT_NOTE if run.output_limited else ""
    if run.closing != "checkpoint":
        return ""
    return _note(run, CLOSING_REQUESTS["checkpoint"]).trusted


def _closing(run: "RunContext", grace: bool) -> str | None:
    if grace:
        return None if run.closing == "checkpoint" else CLOSING_REQUESTS[run.closing]
    return run.owes_send or run.empty_retry or card_answer.request(run.answering)


def _asks(run: "RunContext", closing: str | None, newest: Message) -> set[str]:
    asks: set[str] = set()
    if closing:
        asks.add(closing)
    if run.reminding:
        asks.add(TODO_REMINDER)
    task = run.tool_context.run_state.task
    if (
        task
        and (not run.noted or newest.role in ("assistant", "user"))
        and subagent_reports.reporting(run.connection, task.id)
    ):
        asks.add(
            CHAT_REPORT if task.trigger == "chat" and task.toolset == "chat" else BATCH_REPORT_NOTE
        )
    return asks


def _note(
    run: "RunContext", closing: str | None, messages: Sequence[Message] | None = None
) -> ContextNote:
    return task_note(
        run.connection,
        run.tool_context.run_state.task,
        frozen_prompt=run.instructions,
        history=history(run) if messages is None else messages,
        skill_note=run.skill_note,
        relevant_skills=run.relevant_skills,
        closing_request=closing,
        reminding=run.reminding,
        tools=run.tools,
        as_of=run.clock().astimezone(run.zone or UTC),
        context=run.tool_context,
        reporting_wake=not run.noted,
    )


def _opens_chat_turn(
    run: "RunContext",
    after: StoredMessage,
    closing: str | None,
    messages: Sequence[Message],
) -> bool:
    if not run.speaks or run.note_on is not None or closing is not None or run.reminding:
        return False
    message = after.message
    shown = message.display_metadata
    if not (
        message.role == "user" and not message.summary and not shown.hidden and not shown.from_atlas
    ):
        return False
    return not any(FIRST_STEP_PACE in note.trusted for each in messages[:-1] for note in each.notes)


def _write_note(run: "RunContext", after: StoredMessage, closing: str | None) -> None:
    messages = history(run)
    note = _note(run, closing, messages)
    if _opens_chat_turn(run, after, closing, messages):
        note = ContextNote(
            f"{note.trusted}\n\n{FIRST_STEP_PACE}".strip(), note.task_state, note.context
        )
    with transaction(run.connection):
        settled = take_outcomes(run.connection, run.session_id, now=run.now())
        if settled:
            decided = decided_line(outcome_lines(run.connection, settled))
            note = ContextNote(
                note.trusted, note.task_state, f"{note.context}\n\n{decided}".strip()
            )
        task = run.tool_context.run_state.task
        for news, woken in _woken_news(run):
            note = ContextNote(
                f"{note.trusted}\n\n{woken}".strip(),
                note.task_state,
                "\n\n".join([note.context, *news]).strip(),
            )
        if run.disk_pressure_reminder is not None and disk_pressure.claim(
            run.connection,
            run.disk_pressure_reminder.episode_id,
            run.disk_pressure_reminder.pressure,
            now=run.now(),
        ):
            note = ContextNote(
                f"{note.trusted}\n\n{run.disk_pressure_reminder.note}".strip(),
                note.task_state,
                note.context,
            )
        run.disk_pressure_reminder = None
        if run.prefix_refreshed:
            note = ContextNote(
                f"{note.trusted}\n\n{frozen_prompt.PREFIX_REFRESHED_NOTE}".strip(),
                note.task_state,
                note.context,
            )
            run.prefix_refreshed = False
        if run.reminder and run.tool_context.run.kind.name == "code":
            note = ContextNote(
                f"{note.trusted}\n\n{run.reminder}".strip(),
                note.task_state,
                note.context,
            )
            run.reminder = ""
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
    task = run.tool_context.run_state.task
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
    with transaction(run.connection):
        settled = take_outcomes(run.connection, run.session_id, now=run.now())
        news = [decided_line(outcome_lines(run.connection, settled))] if settled else []
        news += _subagent_news(run)
        if task := run.tool_context.run_state.task:
            news += command_news.take(run.connection, task.id)
            news += coding_job_news.take(run.connection, task.id)
            news += github_event_news.take(run.connection, task.id)
        news += [note for note in (_delegate_note(run), run.reminder) if note]
        news += run.guide_reminders
        news += search_reminders.after_step(run.connection, run.session_id)
        for line in news:
            add_note(run.connection, result_id, StoredNote(news=line), now=run.now())
        told_in(run.connection, settled, result_id)


def _delegate_note(run: "RunContext") -> str:
    task = run.tool_context.run_state.task
    if (
        run.delegate_note == HANDED_OFF
        and task
        and not subagent_reports.unreported_subagents(run.connection, task.id)
    ):
        return ""
    return run.delegate_note


def _subagent_news(run: "RunContext") -> list[str]:
    parent = run.tool_context.run_state.task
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
    """The user's Forget of a line, in what sessions were shown of memory: every stored Task note's
    copy of changed memory loses the lines `forgotten` holds, the rest of the note as it was, and
    each session whose frozen prompt holds one has its prompt built again from memory as it is now,
    as a compaction builds it (`frozen_prompt.rebuilt`): its history and its run stay, a run going
    finishes its turn on the prompt it began with, and the next reads the new one."""
    rewrite_notes_holding(connection, MEMORY_CHANGED, lambda note: _without(note, forgotten))
    rewrite_notes_holding(
        connection,
        lessons_note.HEADING,
        lambda note: _without_block(note, lessons_note.HEADING, forgotten),
    )
    rewrite_notes_holding(
        connection,
        RECALLED_MEMORY,
        lambda note: _without_block(note, RECALLED_MEMORY, forgotten),
    )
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
    context = context_of(note.evidence)
    kept = without_forgotten(context, forgotten)
    if kept == context:
        return note
    state = json.loads(note.evidence)["atlas_context_evidence"]["task_state"]
    return replace(note, evidence=ContextNote(note.trusted, state, kept).evidence_text())


_RECALLED_SUFFIX = re.compile(r"\s+\([^()]*\)$")


def _line_forgotten(line: str, forgotten: Callable[[str], bool]) -> bool:
    if not line.lstrip().startswith("- "):
        return False
    body = line.lstrip()[2:]
    stripped = _RECALLED_SUFFIX.sub("", body)
    return forgotten(body) or (stripped != body and forgotten(stripped))


def _without_block(note: StoredNote, heading: str, forgotten: Callable[[str], bool]) -> StoredNote:
    context = context_of(note.evidence)
    at = context.find(heading)
    if at < 0:
        return note
    head = context[:at]
    tail = context[at:]
    parts = tail.split("\n\n", 1)
    block = parts[0]
    rest = f"\n\n{parts[1]}" if len(parts) > 1 else ""
    lines = block.splitlines()
    kept_lines = [line for line in lines if not _line_forgotten(line, forgotten)]
    if kept_lines == lines:
        return note
    has_items = any(line.lstrip().startswith("- ") for line in kept_lines)
    kept = head + "\n".join(kept_lines) + rest if has_items else (head.rstrip("\n") + rest).strip()
    state = json.loads(note.evidence)["atlas_context_evidence"]["task_state"]
    return replace(note, evidence=ContextNote(note.trusted, state, kept).evidence_text())


def _state(child: tasks.Task) -> str:
    return f"{child.status}:{child.wait_reason or ''}"


def _told(run: "RunContext", child_id: str) -> str:
    row = run.connection.execute("SELECT parent_told FROM tasks WHERE id=?", (child_id,)).fetchone()
    return str(row[0]) if row else ""
