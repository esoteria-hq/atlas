"""Auto Review for a run's tool calls: the run's reviewer (`auto_review.check`) given Grok's inputs
as the engine holds them, never as the model says them. The chat excerpt is read from the root
task's session (a Subagent's own session holds Atlas's assignment, not the user's words), with the
user's answers to question cards; for a call working the cloud computer, the earlier computer
steps of the session doing that work; for a routine, trigger or standing check save,
`write_provenance` from whether the user's own words started the work (the call's run,
`run_kind.Run`); for an update, resume or run of a saved routine, the
routine as saved and what the call changes; the user's
Auto Review rules as saved; on a routine's run, the firing routine from the task's authority
(`task_authority`, which a Rerun replays as recorded); and the skill the user invoked for
the request (a saved skill they asked to test, `teaching.test`) as its name and instructions.
The answer goes back to dispatch (`tools.auto_review_gate`) in the tools' own terms."""

import sqlite3
import uuid
from dataclasses import replace

from atlas.harness import auto_review, task_authority
from atlas.harness.auto_review import (
    Excerpt,
    FiringRoutine,
    ProposedAction,
    Reviewer,
    ReviewFailed,
    RuleSentences,
    WriteProvenance,
)
from atlas.harness.auto_review_excerpt import computer_steps
from atlas.store import comebacks, routines, runs, tasks
from atlas.store.auto_review_rules import auto_review_rules
from atlas.store.sessions import Message, active_messages, model_task_context
from atlas.tools.registry import (
    ReviewAnswer,
    ReviewedCall,
    ToolContext,
    review_failed,
    works_a_screen,
)

# The saves Grok calls automation writes, which carry where the write came from.
_ROUTINE_WRITES = frozenset({"create", "update"})


class RunReviews:
    """The model's adapter of the reviewer port (`AutoReviewer`): reviews each call a run's tools
    ask about with `reviewer` (models.yaml `llm.reviewer`, `auto_review.reviewer`)."""

    def __init__(self, database: sqlite3.Connection, reviewer: Reviewer) -> None:
        self._database = database
        self._reviewer = reviewer

    async def __call__(self, call: ReviewedCall, context: ToolContext) -> ReviewAnswer:
        review_id = uuid.uuid4().hex
        running = runs.current.get()
        outcome = await auto_review.check(
            self._reviewer,
            ProposedAction(
                call.tool,
                call.arguments,
                call.effect,
                call.account,
                call.description,
                _write_provenance(call, context),
                call.app_tool,
                call.command,
                _started_by_atlas(context),
                *_saved_routine(call, context),
            ),
            _excerpt(self._database, call, context),
            _rules(self._database),
            firing_routine=_firing_routine(context),
            review_id=review_id,
        )
        run_id = running.id if running else None
        if isinstance(outcome, ReviewFailed):
            return review_failed(outcome.why, review_id=review_id)
        return ReviewAnswer(
            blocked=outcome.decision == "BLOCK",
            failed=False,
            reason=outcome.reason,
            proposed_allow_rule=outcome.proposed_allow_rule,
            verdict={
                "decision": outcome.decision,
                "blocked_effect": outcome.blocked_effect,
                "who_sees_it": outcome.who_sees_it,
                "outbound_authorization": outcome.outbound_authorization,
                "reason": outcome.reason,
                "action_description": outcome.action_description,
                "proposed_allow_rule": outcome.proposed_allow_rule,
                "proposed_allow_rule_replaces": outcome.proposed_allow_rule_replaces,
                "applied_rules": list(outcome.applied_rules),
                "paused_by_rule": outcome.paused_by_rule,
                "send_concern": outcome.send_concern,
            },
            review_id=review_id,
            run_id=run_id,
            applied_rules=outcome.applied_rules,
        )


def _excerpt(database: sqlite3.Connection, call: ReviewedCall, context: ToolContext) -> Excerpt:
    """The root chat's excerpt; for a call working the cloud computer, with the earlier steps of
    that work, read from the session doing it (a Subagent's own, when it is one's)."""
    chat = _chat_of(context)
    messages = _as_its_root_reads(database, chat, context)
    excerpt = auto_review.excerpt_of(messages)
    if not works_a_screen(call.tool):
        return excerpt
    if context.session_id != chat:
        messages = active_messages(database, context.session_id)
    return replace(
        excerpt, computer_steps=computer_steps(messages, leaving_out=context.tool_call_id)
    )


def _write_provenance(call: ReviewedCall, context: ToolContext) -> WriteProvenance | None:
    """Where a routine, trigger or standing check save came from: `user` when the user's own chat
    or Compose words started the work, else `untrusted`; None for any other call or outside a
    task."""
    saves = (call.tool == "UpdateRoutine" and call.arguments.get("action") in _ROUTINE_WRITES) or (
        call.tool == "UpdateStandingChecks" and call.arguments.get("action") == "add"
    )
    if not saves or context.task is None:
        return None
    return "user" if context.run.users_words else "untrusted"


# What a routine call changes, by the field it names and the saved routine's own.
_ROUTINE_FIELDS = {
    "name": "name",
    "prompt": "prompt",
    "schedule": "schedule",
    "trigger": "trigger",
    "ends_at": "ends_at",
}
# The calls that change or start a routine already saved.
_SAVED_ROUTINE_CALLS = frozenset({"update", "resume", "run"})


def _saved_routine(
    call: ReviewedCall, context: ToolContext
) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    """For an update, resume or run now of a saved routine: the routine as saved (its name,
    instruction, trigger, whether it's on and its end), and, for an update, each field the call
    changes with its saved and new values. (None, None) for any other call, or a routine the
    engine can't find."""
    routine_id = call.arguments.get("id")
    if (
        call.tool != "UpdateRoutine"
        or call.arguments.get("action") not in _SAVED_ROUTINE_CALLS
        or not isinstance(routine_id, str)
    ):
        return None, None
    routine = routines.find(context.database, routine_id)
    if routine is None or routine.deleted:
        return None, None
    saved: dict[str, object] = {
        "name": routine.name,
        "prompt": routine.instruction,
        "schedule": routine.schedule,
        "trigger": routines.trigger(routine),
        "enabled": bool(routine.enabled),
        "ends_at": routine.ends_at,
    }
    if call.arguments.get("action") != "update":
        return saved, None
    changes: dict[str, object] = {
        field: {"saved": saved[own], "new": call.arguments[field]}
        for field, own in _ROUTINE_FIELDS.items()
        if field in call.arguments and call.arguments[field] != saved[own]
    }
    return saved, changes


def _as_its_root_reads(
    database: sqlite3.Connection, chat: str, context: ToolContext
) -> list[Message]:
    """The root chat's messages as its own task reads them. A Subagent's run reads a session's
    history as of its own task (`model_task_context`), which would hide its root's turn going
    on now, and with it the user's words that authorize the call."""
    root = tasks.root(database, context.task) if context.task else None
    token = model_task_context.set(root.id if root else None)
    try:
        return active_messages(database, chat)
    finally:
        model_task_context.reset(token)


def _started_by_atlas(context: ToolContext) -> bool:
    """Whether the call's work is Atlas's own, started from what it noticed: a Comeback's too,
    a turn of its own in the user's chat that nobody asked for, though it runs as a chat turn
    (docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""
    if context.run.atlas_own:
        return True
    root = tasks.root(context.database, context.task) if context.task else None
    return root is not None and comebacks.item_of(context.database, root.id) is not None


def _chat_of(context: ToolContext) -> str:
    """The session holding the user's words for the call: its root task's."""
    if context.task is None:
        return context.session_id
    return tasks.root(context.database, context.task).session_id


def _rules(database: sqlite3.Connection) -> RuleSentences:
    kept = auto_review_rules(database)
    return RuleSentences(
        allow_automatically=tuple(rule.text for rule in kept.allow_automatically),
        ask_first=tuple(rule.text for rule in kept.ask_first),
    )


def _firing_routine(context: ToolContext) -> FiringRoutine | None:
    """The routine whose run makes the call, as the engine admitted it; None for any other run.
    Read from the task's authority, not its run: the mandate is the authority's, and a Rerun
    restores the authority as recorded (`task_authority.replaying`)."""
    if context.task is None:
        return None
    authority = task_authority.of(context.database, context.task)
    mandate = authority.routine_mandate
    if authority.origin != "routine" or not mandate:
        return None
    return FiringRoutine(
        name=str(mandate.get("name") or ""), instruction=str(mandate.get("instruction") or "")
    )
