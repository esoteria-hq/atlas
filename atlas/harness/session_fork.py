"""Fork a parent session into a cache-sharing clone Subagent session.

Copies the parent's frozen system prompt, pinned tools, tool catalog, model, prompt version, and
settled message history (including message notes and in-memory pictures) so the clone shares the
exact prompt-cache prefix and cache shard with its parent without exposing dangling tool calls."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace

from atlas.harness import sent_pictures
from atlas.store import reactions, tasks
from atlas.store.db import transaction
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from atlas.store.sessions import (
    StoredMessage,
    active_history,
    add_message,
    add_note,
    create_session,
    find_session,
    model_task_context,
)
from atlas.tools.registry import SEND_TO_USER, capability_names

CLONE_DIRECTIVE = (
    "You are a Clone Subagent forked from this conversation. Complete this assignment in the "
    "background and report back in your final message; do not call SendToUser or start further "
    "Subagents."
)
_CLONE_READONLY = "You are running readonly: change nothing; only read and report back."
_CLONE_FOLLOWUP = (
    "Follow-up for this Clone Subagent: complete this in the background and report back in your "
    "final message; do not call SendToUser or start further Subagents."
)
_WITHIN_THE_QUOTE = (
    "You may perform the assigned lookups within the parent task's accepted quote and its "
    "remaining limits. You can't accept a quote, increase its budget, buy another service or "
    "authorize sending. Return the results and any exact drafts to Atlas."
)


def clone_assignment(prompt: str, *, readonly: bool = False, quotes: Sequence[str] = ()) -> str:
    """The final user message appended to a newly forked clone session."""
    lines = [CLONE_DIRECTIVE]
    if readonly:
        lines.append(_CLONE_READONLY)
    if quotes:
        lines.extend([_WITHIN_THE_QUOTE, *quotes])
    return "\n".join(lines) + f"\n\nAssignment:\n{prompt}"


def _clone_followup(prompt: str, *, readonly: bool = False) -> str:
    """The user message appended when resuming an existing clone session."""
    lines = [_CLONE_FOLLOWUP]
    if readonly:
        lines.append(_CLONE_READONLY)
    return "\n".join(lines) + f"\n\nAssignment:\n{prompt}"


def model_for_run(
    database: sqlite3.Connection,
    session_id: str,
    subagent_type: str | None,
    fallback: str,
) -> str:
    """Keep a forked clone pinned to its parent session's model for prompt-cache parity."""
    if subagent_type == "clone" and (existing := find_session(database, session_id)) is not None:
        return existing.model
    return fallback


@dataclass(frozen=True)
class CloneOptions:
    """Parameters describing a clone subagent fork or resumption."""

    parent: tasks.Task
    child_session_id: str
    prompt: str
    readonly: bool
    resumed: bool
    now: float
    exclude_call_id: str | None
    quotes: Sequence[str] = ()


def prepare_clone(database: sqlite3.Connection, options: CloneOptions) -> str:
    """Fork `options.parent.session_id` on a fresh clone start and return assignment model_text."""
    if options.resumed:
        return _clone_followup(options.prompt, readonly=options.readonly)
    fork_session(
        database,
        parent=options.parent,
        child_session_id=options.child_session_id,
        now=options.now,
        exclude_call_id=options.exclude_call_id,
    )
    return clone_assignment(options.prompt, readonly=options.readonly, quotes=options.quotes)


def cache_scope(database: sqlite3.Connection, task: tasks.Task | None) -> str | None:
    """The prompt-cache shard key for `task`: a clone shares its root session's cache scope so
    provider prompt caches route to the same shard as its parent."""
    if task is not None and task.subagent_type == "clone" and task.parent_id is not None:
        return tasks.root(database, task).session_id
    return None


def shares_parent_transport(database: sqlite3.Connection, task: tasks.Task) -> bool:
    """Whether `task` should stay on the parent's interactive transport rather than switching to a
    dedicated background model (which would break prompt-cache sharing)."""
    return (
        task.subagent_type == "clone"
        and task.parent_id is not None
        and tasks.root(database, task).trigger in {"chat", "compose"}
    )


def _trim_excluded_call(
    messages: list[StoredMessage], exclude_call_id: str | None
) -> list[StoredMessage]:
    if exclude_call_id is None:
        return messages
    for index, stored in enumerate(messages):
        if stored.message.role == "assistant" and any(
            call.call_id == exclude_call_id for call in stored.message.tool_calls
        ):
            return messages[:index]
    return messages


def _last_assistant_since_user(messages: Sequence[StoredMessage]) -> int:
    for index in range(len(messages) - 1, -1, -1):
        role = messages[index].message.role
        if role == "assistant":
            return index
        if role == "user":
            return -1
    return -1


def _tool_calls_settled(messages: Sequence[StoredMessage], assistant_index: int) -> bool:
    calls = messages[assistant_index].message.tool_calls
    if not calls:
        return True
    expected = {call.call_id for call in calls}
    answered = {
        stored.message.tool_call_id
        for stored in messages[assistant_index + 1 :]
        if stored.message.role == "tool" and stored.message.tool_call_id
    }
    return expected <= answered


def settled_prefix(
    history: Sequence[StoredMessage], *, exclude_call_id: str | None = None
) -> list[StoredMessage]:
    """Return the parent's settled message prefix strictly valid for every model transport:
    excludes the assistant turn containing `exclude_call_id` (the in-progress Task call) and any
    trailing unclosed tool-call turn or orphaned tool results."""
    messages = _trim_excluded_call(list(history), exclude_call_id)
    while messages:
        last_assistant = _last_assistant_since_user(messages)
        if last_assistant == -1:
            if messages[-1].message.role == "tool":
                messages.pop()
                continue
            break
        if _tool_calls_settled(messages, last_assistant):
            break
        messages = messages[:last_assistant]
    return messages


def fork_session(
    database: sqlite3.Connection,
    *,
    parent: tasks.Task,
    child_session_id: str,
    now: float,
    exclude_call_id: str | None = None,
) -> bool:
    """Create `child_session_id` as an exact prompt-cache-preserving fork of `parent.session_id`.
    Returns True when the parent session had a frozen prompt to fork; False otherwise."""
    with transaction(database):
        row = database.execute(
            "SELECT model, instructions, prompt_version, surface,"
            " system_prompt_hash, tools_hash, tool_catalog_hash"
            " FROM sessions WHERE id = ?",
            (parent.session_id,),
        ).fetchone()
        if row is None or row[4] is None:
            return False
        (
            model,
            instructions,
            prompt_version,
            surface,
            system_prompt_hash,
            tools_hash,
            tool_catalog_hash,
        ) = row
        create_session(
            database,
            child_session_id,
            source="job",
            model=model,
            now=now,
            instructions=instructions,
            surface=surface,
        )
        database.execute(
            "UPDATE sessions"
            " SET prompt_version = ?, system_prompt_hash = ?, tools_hash = ?,"
            " tool_catalog_hash = ? WHERE id = ?",
            (
                prompt_version,
                system_prompt_hash,
                tools_hash,
                tool_catalog_hash,
                child_session_id,
            ),
        )
        parent_offered = capability_names(
            frozen_tools(database, parent.session_id),
            frozen_tool_catalog(database, parent.session_id),
        )
        parent_speaks = parent.parent_id is None and SEND_TO_USER in parent_offered
        read_token = model_task_context.set(parent.id)
        try:
            parent_history = active_history(database, parent.session_id)
        finally:
            model_task_context.reset(read_token)
        settled = settled_prefix(parent_history, exclude_call_id=exclude_call_id)
        parent_pictures = sent_pictures.of(parent.session_id)
        # Store inherited messages with task_id=NULL so they stay visible to the clone task and
        # every later resumption, even while the parent task is still running.
        write_token = model_task_context.set(None)
        try:
            for stored in settled:
                message = stored.message
                shown = message.display_metadata
                if (
                    parent_speaks
                    and message.role == "user"
                    and not message.summary
                    and not shown.hidden
                    and not shown.from_atlas
                ):
                    sent = message.content if message.api_content is None else message.api_content
                    message = replace(message, api_content=reactions.addressed(stored.id, sent))
                child_message_id = add_message(
                    database, child_session_id, message, now=now, task_id=None
                )
                for note in stored.message.notes:
                    add_note(database, child_message_id, note, now=now)
                if pics := parent_pictures.get(stored.id):
                    sent_pictures.remember(child_session_id, child_message_id, pics)
        finally:
            model_task_context.reset(write_token)
    return True
