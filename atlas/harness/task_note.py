"""The Task note: trusted bookkeeping after separately labelled reference evidence
(docs/adr/2026-10-22-the-conversation-is-written-once.md)."""

import json
import sqlite3
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import cast

from atlas.harness import coding_job_news, connector_hints
from atlas.harness.chat_instructions import connector_notes_now, references_now, routines_now
from atlas.harness.chat_prompt import REPORT as CHAT_REPORT
from atlas.harness.lessons_note import chat_report_bar, lessons_note
from atlas.harness.prompt_text import BATCH_REPORT_NOTE, TASK_NOTE_TERMS, TODO_REMINDER
from atlas.harness.rolodex_index import PAGES_ADDED, pages_added
from atlas.harness.skill_loads import skill_loads
from atlas.harness.task_context import instructions as task_instructions
from atlas.harness.teammate_prompt import teammate_context_now
from atlas.memory import continual_harness
from atlas.memory.context import (
    MEMORY_CHANGED,
    RECALLED_MEMORY,
    current_memory_context,
    holds_memory,
    recalled_memory_context,
    shown_memory,
)
from atlas.source_evidence import ContextNote, context_of
from atlas.store import rolodex_forgotten, rolodex_pages, subagent_reports, tasks
from atlas.store.sessions import JsonObject, Message
from atlas.tools.registry import (
    SEND_TO_USER,
    ToolContext,
    capability_names,
    skill_list_changes,
)

SKILLS_CHANGED = (
    "[Skills changed since this chat began; these lines replace the ones in your instructions]"
)
# Compared by package version (docs/adr/2026-10-17-skill-admission-binds-the-bytes-used.md).
RELOAD = "Changed since you loaded it in this chat (reload it with Skill before relying on it): "
HARNESS_NOTES_HEADING = "[Learned harness notes"
_HARNESS_NOTES_CLOSE = "</learned_harness_notes>"
_RELEVANT_SKILLS_OPEN = "<relevant_skills>"
_RELEVANT_SKILLS_CLOSE = "</relevant_skills>"


def _lazy_forgotten_named(database: sqlite3.Connection) -> Callable[[str], tuple[int, ...]]:
    cached: Callable[[str], tuple[int, ...]] | None = None

    def check(text: str) -> tuple[int, ...]:
        nonlocal cached
        if cached is None:
            cached = rolodex_forgotten.naming(database, _kept_rolodex_names())
        return cached(text)

    return check


def task_note(
    database: sqlite3.Connection,
    task: tasks.Task | None,
    *,
    frozen_prompt: str,
    tools: Sequence[JsonObject],
    history: Sequence[Message],
    skill_note: str,
    relevant_skills: str = "",
    closing_request: str | None,
    reminding: bool,
    as_of: datetime,
    context: ToolContext | None = None,
    reporting_wake: bool = False,
) -> ContextNote:
    """The task's current state, memory changed since the session was last told it (its frozen
    prompt, or a note in `history`), the Rolodex pages added since then, LESSONS.md after it for a
    run of Atlas's own work (`lessons_note`), the skills changed since the session began, the chat's
    Connector custom instructions and routines changed since then, then whatever the call must do
    next: the Subagents' report, the wrap-up (`closing_request`) or the To-do reminder."""
    evidence: dict[str, object] = {}
    tool_names = capability_names(tools, context.catalog.tool_catalog) if context else ()
    parts = [
        task_instructions(
            database,
            task,
            {message.tool_call_id for message in history if message.tool_call_id},
            now=as_of,
            tool_names=tool_names,
            context=context,
            evidence=evidence,
            terms_in_prompt=TASK_NOTE_TERMS in frozen_prompt,
            history=history[:-1],
        ),
    ]
    told = _told_memory(history)
    is_chat = task is not None and task.trigger == "chat" and task.toolset == "chat"
    reporting = (
        task is not None
        and bool(history)
        and (reporting_wake or history[-1].role in ("assistant", "user"))
        and subagent_reports.reporting(database, task.id)
    )
    reading, lessons = (
        lessons_note(database, task, context.run, history, as_of.date()) if context else ("", "")
    )
    if not reading and reporting and is_chat and context:
        reading = chat_report_bar(database, task, context.run)
    if reading:
        parts.append(reading)
    if fresh_skills := _dedupe_relevant_skills(relevant_skills, history[:-1]):
        parts.append(fresh_skills)
    with rolodex_pages.one_read():
        forgotten_named = _lazy_forgotten_named(database)
        mem_ctx = (
            current_memory_context(
                frozen_prompt,
                as_of=as_of,
                forgotten=rolodex_forgotten.topics_in(database, shown_memory(frozen_prompt, told)),
                told=told,
            )
            if _reads_memory(task, frozen_prompt)
            else ""
        )
        coding_news = (
            coding_job_news.in_the_chat(database, task.session_id)
            if task and context and not context.run.subagent and SEND_TO_USER in tool_names
            else ""
        )
        reference = "\n\n".join(
            part
            for part in (
                mem_ctx,
                _recalled_memory(forgotten_named, task, frozen_prompt, history, told),
                _harness_notes_context(forgotten_named, task, frozen_prompt, history, as_of),
                lessons,
                pages_added(frozen_prompt, _told(history, PAGES_ADDED)),
                skill_changes(skill_note, frozen_prompt, history),
                connector_notes_now(database, frozen_prompt, history),
                _connector_hints(database, task, history, context) if is_chat else "",
                references_now(database, frozen_prompt, history),
                _teammate_ctx(database, task, frozen_prompt, history),
                routines_now(
                    database,
                    frozen_prompt,
                    history,
                    zone=as_of.tzinfo or UTC,
                    running=task and task.id,
                ),
                coding_news,
            )
            if part
        )
    if reporting:
        parts.append(CHAT_REPORT if is_chat else BATCH_REPORT_NOTE)
    if closing_request is not None:
        parts.append(closing_request)
    elif reminding:
        parts.append(TODO_REMINDER)
    return ContextNote("\n\n".join(p.strip() for p in parts if p.strip()), evidence, reference)


def _skill_line_name(line: str) -> str | None:
    if not line.startswith("- "):
        return None
    name, sep, _ = line[2:].partition(":")
    return name.strip() if sep and name.strip() else None


def _shown_relevant_skills(history: Sequence[Message]) -> set[str]:
    shown: set[str] = set()
    for message in history:
        for note in message.notes:
            text = note.trusted
            cursor = 0
            while (start := text.find(_RELEVANT_SKILLS_OPEN, cursor)) != -1:
                body_start = start + len(_RELEVANT_SKILLS_OPEN)
                end = text.find(_RELEVANT_SKILLS_CLOSE, body_start)
                block = text[body_start:end] if end != -1 else text[body_start:]
                for line in block.splitlines():
                    if (name := _skill_line_name(line)) is not None:
                        shown.add(name)
                if end == -1:
                    break
                cursor = end + len(_RELEVANT_SKILLS_CLOSE)
    return shown


def _dedupe_relevant_skills(relevant_skills: str, history: Sequence[Message]) -> str:
    if not relevant_skills or _RELEVANT_SKILLS_OPEN not in relevant_skills:
        return relevant_skills
    shown = _shown_relevant_skills(history)
    if not shown:
        return relevant_skills
    kept_skill_lines = 0
    filtered: list[str] = []
    for line in relevant_skills.splitlines():
        name = _skill_line_name(line)
        if name is not None:
            if name in shown:
                continue
            kept_skill_lines += 1
        filtered.append(line)
    return "\n".join(filtered) if kept_skill_lines else ""


def _teammate_ctx(
    database: sqlite3.Connection,
    task: tasks.Task | None,
    frozen_prompt: str,
    history: Sequence[Message],
) -> str:
    if task is None or task.subagent_type is not None or task.toolset in {"direct_chat", "code"}:
        return ""
    return teammate_context_now(database, task.session_id, frozen_prompt, history)


def skill_changes(skill_note: str, frozen_prompt: str, history: Sequence[Message] = ()) -> str:
    """The skills the live catalog (`skill_note`: a header line, then its JSON) lists whose line
    the frozen prompt's Skills section doesn't hold, as `- name: what it's for` lines, the names
    of those it lists that are gone, and the skills loaded in `history` whose package version the
    catalog no longer lists, to be loaded again; "" when nothing changed."""
    if not skill_note:
        return ""
    live = _listed(skill_note.split("\n", 1)[-1])
    added, gone = skill_list_changes(live, frozen_prompt)
    _, has_versions, versions = skill_note.partition("\n[Loadable skill versions]\n")
    stale = _changed_since_loaded(_listed(versions) if has_versions else live, history)
    parts = [SKILLS_CHANGED, *added] if added or gone else []
    if gone:
        parts.append(f"No longer available: {', '.join(gone)}")
    if stale:
        parts.append(RELOAD + ", ".join(stale))
    rendered = "\n".join(parts)
    if rendered and _last_skill_changes(history[:-1]) == rendered:
        return ""
    return rendered


def _last_skill_changes(history: Sequence[Message]) -> str | None:
    for message in reversed(history):
        for note in reversed(message.notes):
            for block in reversed(context_of(note.evidence).split("\n\n")):
                if block.startswith((SKILLS_CHANGED, RELOAD)):
                    return block
    return None


def _changed_since_loaded(live: list[JsonObject], history: Sequence[Message]) -> list[str]:
    loaded = dict(skill_loads(history))
    versions = {str(skill.get("name")): skill.get("version") for skill in live}
    return [
        name for name, version in loaded.items() if name in versions and versions[name] != version
    ]


def _listed(text: str) -> list[JsonObject]:
    try:
        listed: object = json.JSONDecoder().raw_decode(text.lstrip())[0]
    except ValueError:
        return []
    if not isinstance(listed, list):
        return []
    return [
        cast(JsonObject, skill) for skill in cast(list[object], listed) if isinstance(skill, dict)
    ]


def _told_memory(history: Sequence[Message]) -> list[str]:
    return _told(history, MEMORY_CHANGED)


def _told(history: Sequence[Message], heading: str) -> list[str]:
    contexts = (context_of(note.evidence) for message in history for note in message.notes)
    return [context for context in contexts if heading in context]


def _connector_hints(
    database: sqlite3.Connection,
    task: tasks.Task | None,
    history: Sequence[Message],
    context: ToolContext | None,
) -> str:
    if task is None or not history:
        return ""
    newest = history[-1]
    shown = newest.display_metadata
    if (
        newest.role != "user"
        or newest.summary
        or shown.hidden
        or shown.from_atlas
        or not newest.content.strip()
    ):
        return ""
    return connector_hints.hints(
        database, session_id=task.session_id, text=newest.content, context=context
    )


def _reads_memory(task: tasks.Task | None, frozen_prompt: str) -> bool:
    without = task is not None and (task.subagent_type is not None or task.toolset == "tidy_up")
    return not without or holds_memory(frozen_prompt)


def _kept_rolodex_names() -> list[str]:
    return [
        str(name)
        for page in rolodex_pages.listed()
        for name in (page.name, *cast("list[object]", page.top.get("other_names") or []))
    ]


def _recalled_memory(
    named: Callable[[str], tuple[int, ...]],
    task: tasks.Task | None,
    frozen_prompt: str,
    history: Sequence[Message],
    told: Sequence[str],
) -> str:
    if not _reads_memory(task, frozen_prompt) or not history:
        return ""
    newest = history[-1]
    shown = newest.display_metadata
    if newest.role != "user" or shown.hidden or shown.from_atlas or not newest.content.strip():
        return ""
    already = "\n".join([frozen_prompt, *told, *_told(history, RECALLED_MEMORY)])
    return recalled_memory_context(
        newest.content,
        forgotten=lambda text: bool(named(text)),
        already_shown=already,
    )


def _harness_query(task: tasks.Task | None, history: Sequence[Message]) -> str:
    for message in reversed(history):
        shown = message.display_metadata
        if (
            message.role == "user"
            and not message.summary
            and not shown.hidden
            and not shown.from_atlas
            and message.content.strip()
        ):
            return message.content.strip()
    return task.instruction.strip() if task is not None and task.instruction else ""


def _filter_forgotten_digest(
    digest: str,
    named: Callable[[str], tuple[int, ...]],
) -> str:
    raw_lines = digest.splitlines()
    if len(raw_lines) < 3:
        return digest
    header: list[str] = []
    entries: list[list[str]] = []
    footer: list[str] = []
    for line in raw_lines:
        if line == _HARNESS_NOTES_CLOSE or footer:
            footer.append(line)
        elif line.startswith("- "):
            entries.append([line])
        elif entries:
            entries[-1].append(line)
        else:
            header.append(line)
    kept_entries = ["\n".join(group) for group in entries if not named("\n".join(group))]
    if not kept_entries:
        return ""
    return "\n".join([*header, *kept_entries, *footer])


def _extract_harness_section(context: str) -> str:
    at = context.find(HARNESS_NOTES_HEADING)
    if at < 0:
        return ""
    end = context.find(_HARNESS_NOTES_CLOSE, at)
    if end < 0:
        return context[at:]
    return context[at : end + len(_HARNESS_NOTES_CLOSE)]


def _digest_entries(section: str) -> frozenset[str]:
    start = section.find("<learned_harness_notes>")
    if start < 0:
        return frozenset()
    end = section.find(_HARNESS_NOTES_CLOSE, start)
    body = section[start:end] if end >= 0 else section[start:]
    entries: list[list[str]] = []
    for line in body.splitlines():
        if line.startswith("- "):
            entries.append([line])
        elif entries:
            entries[-1].append(line)
    return frozenset("\n".join(group) for group in entries)


def _harness_notes_context(
    named: Callable[[str], tuple[int, ...]],
    task: tasks.Task | None,
    frozen_prompt: str,
    history: Sequence[Message],
    as_of: datetime,
) -> str:
    if not _reads_memory(task, frozen_prompt):
        return ""
    query = _harness_query(task, history)
    digest, fp = continual_harness.render_digest(query=query, now=as_of.timestamp())
    if not digest:
        return ""
    digest = _filter_forgotten_digest(digest, named)
    if not digest:
        return ""
    marker = f"{HARNESS_NOTES_HEADING} fp={fp[:12]}]"
    told = _told(history, HARNESS_NOTES_HEADING)
    if told:
        last = _extract_harness_section(told[-1])
        if marker in last and _digest_entries(last) == _digest_entries(digest):
            return ""
    elif digest in frozen_prompt:
        return ""
    return f"{marker}\n{digest}"
