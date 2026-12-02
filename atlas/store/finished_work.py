"""Atlas's own finished work, kept `KEEP_DAYS` after it ended and then expired: a session Atlas
started itself (a Wake-up, a round, a Coordinator run, a Rolodex reading, a card's worth research,
any job) whose work, Subagents included, all ended that long ago, unless something still shown or
still owed reads it (`KEEPS_IT`); and each of its runs' start, which only a whole-run Rerun reads,
`START_KEEP_DAYS` after the run ended, unless it failed or was flagged. The user's chats and
Compose never expire (docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md)."""

import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.store.routines import HISTORY_RUNS
from atlas.store.run_marks import TEST_SET, THUMBS

# How long Atlas's own work is kept after it ended, its Trace with it.
KEEP_DAYS = 30
# How long the start of a run of Atlas's own work (`runs.Start`) is kept after the run ended,
# unless the run failed or was flagged (`_KEEPS_ITS_START`): only a whole-run Rerun reads it, and
# it is a second copy of messages the session keeps anyway.
START_KEEP_DAYS = 7
# The run marks that keep a run's start as long as its work: the ones a person gave (the user's
# thumbs or correction, an Admin's test set) or that say the run itself went wrong (stalled, cut
# at its length). A retried model error, one failed tool call or a stop in a run that still ended
# normally is an ordinary run.
MARKS_KEEPING_THE_START = frozenset({THUMBS, "corrected", TEST_SET, "stalled", "length"})
# The sessions Atlas starts itself; a chat or Compose is the user's.
ATLAS_SOURCES = ("job", "event", "round")


@dataclass(frozen=True)
class Holder:
    """A column naming a session or a task (`names`) that keeps the work it names while a row
    there does (and, with `where`, only while that holds)."""

    table: str
    column: str
    names: str
    why: str
    where: str = ""


def _session(table: str, column: str, why: str, where: str = "") -> Holder:
    return Holder(table, column, "session", why, where)


def _task(table: str, column: str, why: str, where: str = "") -> Holder:
    return Holder(table, column, "task", why, where)


_CARD = "a card the user can still see or act on"
_SETTLED = "settled_at IS NULL"
_DOCUMENT = "Documents and the Trail read it"
_ROUTINE = "the routine's next run reads it"
_CAMPAIGN = "a campaign the user sees runs on it"
_SKILL = "a skill the user is showing Atlas"
# A notice still to reach the user; one delivered, or past its 30 days, is history.
_UNDELIVERED = "delivered = 0 AND created_at >= :before"

# Each row keeps the work it names only while the user can still see or act on it: a card waiting
# or decided where the Trail shows it, never one that was never shown, delivered, settled or
# answered. A Holder's `where` may name `:before`, the moment `KEEP_DAYS` ago.
KEEPS_IT: tuple[Holder, ...] = (
    # Waiting on Needs you, sent or failed on the Trail, or dismissed where the Trail lists it to
    # bring back; a draft dismissed by Atlas (superseded, expired) is listed nowhere.
    _session(
        "approvals",
        "session_id",
        _CARD,
        "status != 'dismissed' OR id IN (SELECT card_id FROM card_dismissals)",
    ),
    _session("connect_cards", "session_id", _CARD, _SETTLED),
    _session("mcp_app_cards", "session_id", "an app's page shown in the user's chat"),
    _session("routine_cards", "session_id", "a routine card in the user's chat"),
    _session("secure_forms", "session_id", _CARD, _SETTLED),
    _session("secret_requests", "session_id", _CARD, _SETTLED),
    _session("offers", "session_id", "an offer of times the guests can still take", "ended = 0"),
    _session("task_notifications", "session_id", "a notice still to reach the user", _UNDELIVERED),
    _session("reviewed_calls", "session_id", "What Atlas did's receipt of what it let go"),
    _session("saved_drafts", "session_id", "What Atlas did's row for a draft it saved"),
    _session("published_files", "session_id", _DOCUMENT),
    _session("page_asks", "session_id", "the user's own ask box on a page"),
    _session("meetings", "chat_session_id", "the user's own ask box on a meeting"),
    _session("execution_cards", "discussion_session_id", "the user's talk about a card"),
    _session("brief_notes", "session_id", "the user's note on a brief"),
    _session("routines", "chat_session_id", "the chat a routine reports to"),
    _session(
        "routine_proposals",
        "session_id",
        "a routine Atlas proposed, still to be decided",
        "state = 'pending'",
    ),
    _session("campaigns", "session_id", _CAMPAIGN),
    _session("demonstrations", "session_id", _SKILL),
    _session("demonstrations", "test_session_id", _SKILL),
    _session("vault_new_passwords", "session_id", "a new password still to be kept"),
    _session(
        "financial_cards", "session_id", "a card's worth research at work", "state='researching'"
    ),
    # On Home or Needs you now, or once shown (set aside, dismissed, or a Result on the Trail), or
    # still due to be shown; one never shown and not due was dropped, and nobody sees it.
    _task(
        "execution_cards",
        "task_id",
        _CARD,
        "visible = 1 OR shown_at IS NOT NULL OR deliver_at >= :before",
    ),
    _task("stuck_cards", "task_id", _CARD),
    _task("stuck_cards", "stuck_task_id", _CARD),
    _task("login_cards", "task_id", _CARD, "signed_in_at IS NULL"),
    _task("chat_questions", "task_id", _CARD, "answered = 0"),
    _task("secure_forms", "task_id", _CARD, _SETTLED),
    _task("secret_requests", "task_id", _CARD, _SETTLED),
    _task("connect_cards", "task_id", _CARD, _SETTLED),
    _task("requested_actions", "task_id", "a Result in Home's Today's output and on the Trail"),
    _task("action_reviews", "task_id", "a Result in Home's Today's output and on the Trail"),
    _task("task_notifications", "task_id", "a notice still to reach the user", _UNDELIVERED),
    _task(
        "task_notifications",
        "settlement_task_id",
        "a notice still to reach the user",
        _UNDELIVERED,
    ),
    _task("routine_findings", "task_id", "a routine's finding still to be told", "told_at IS NULL"),
    _task("briefs", "task_id", _DOCUMENT),
    _task("published_files", "task_id", _DOCUMENT),
    # The runs a routine's history lists; an older quiet one goes, its row keeping how it ended
    # (`outlive`), so What Atlas did still lists it.
    _task(
        "routine_runs",
        "task_id",
        "a routine's history lists it",
        "task_id IN (SELECT task_id FROM (SELECT task_id, row_number() OVER (PARTITION BY"
        f" routine_id ORDER BY scheduled_at DESC, rowid DESC) AS newest FROM routine_runs"
        f" WHERE task_id IS NOT NULL) WHERE newest <= {HISTORY_RUNS})",
    ),
    _task("routine_memory", "previous_task_id", _ROUTINE),
    _task("routine_origins", "creator_task_id", _ROUTINE),
    _task("routine_origins", "owner_task_id", _ROUTINE),
    _task("routines", "continues_task_id", _ROUTINE),
    _task("declared_resource_watches", "owner_task_id", "a watch its work still owns"),
    _task(
        "open_items",
        "origin_task_id",
        "an open Open item and its card's worth read where it began",
        "status = 'open'",
    ),
    _task(
        "open_items",
        "check_continues_task_id",
        "an open Open item's Next check finishes the request this work was",
        "status = 'open'",
    ),
    _task("meeting_promises", "task_id", "a meeting's promise, filed once as this work"),
    _task(
        "coordinator_reports", "task_id", "a report the Coordinator still owes", "decision IS NULL"
    ),
    _task("campaigns", "origin_task_id", _CAMPAIGN),
    _task("campaign_tasks", "task_id", _CAMPAIGN),
    _task("campaign_work", "task_id", _CAMPAIGN),
    _task("campaign_operations", "task_id", _CAMPAIGN),
    _task("campaign_reply_work", "task_id", _CAMPAIGN),
    _task("campaign_revisions", "task_id", _CAMPAIGN),
    _task("demonstrations", "task_id", _SKILL),
    _task("demonstrations", "test_task_id", _SKILL),
)

# Every other column naming a session, task or run: the work's own record, which goes with it
# (its messages, steps, runs and Trace, by cascade or by the session's delete), or a reference that
# copes once the work is gone (set NULL, or read only while the work is recent). Kept beside
# `KEEPS_IT`, so a new table must say which it is.
GOES_WITH_IT = frozenset(
    {
        "atlas_data_results.session_id",
        "approvals.proposed_run_id",
        "routine_stuck.task_id",
        "watched_stuck_cards.task_id",
        "status_cards.task_id",
        "routine_findings.session_id",
        "knowledge_saves.session_id",
        "atlas_mailbox_notices.session_id",
        "atlas_mailbox_notices.task_id",
        "auto_review_blocks.session_id",
        "auto_review_blocks.task_id",
        "auto_review_blocks.run_id",
        "background_commands.task_id",
        "call_allowances.task_id",
        "coding_job_repositories.task_id",
        "coding_job_watches.session_id",
        "coding_job_tokens.task_id",
        "coding_jobs.task_id",
        "card_estimates.task_id",
        "card_quiet.task_id",
        "card_urgency.task_id",
        "card_useful_until.task_id",
        "chat_question_answers.task_id",
        "chat_question_answers.session_id",
        "compaction_attempts.session_id",
        "compaction_attempts.task_id",
        "company_lists.session_id",
        "computer_admissions.task_id",
        "connector_result_sources.task_id",
        "coordinator_reports.claimed_by",
        "desktop_beats.session_id",
        "guest_asks.session_id",
        "device_action_receipts.task_id",
        "discovery_batches.task_id",
        "discovery_findings.task_id",
        "event_numbers.session_id",
        "execution_answers.task_id",
        "execution_attention.task_id",
        "execution_followups.task_id",
        "open_item_touches.task_id",
        "thread_touches.task_id",
        "execution_input_files.task_id",
        "financial_assessments.session_id",
        "financial_evidence.session_id",
        "financial_ledger.session_id",
        "github_event_receipts.tell_task_id",
        "info_card_ids.session_id",
        "knowledge_sources.session_id",
        "memory_upkeep_read.session_id",
        "message_files.session_id",
        "messages.session_id",
        "messages.task_id",
        "notepad_pages.session_id",
        "notepad_reads.task_id",
        "observation_owners.decision_task_id",
        "open_item_history.task_id",
        "open_item_reconciliations.task_id",
        "open_items_cleanup.task_id",
        "proactive_observations.task_id",
        "prospect_lists.session_id",
        "question_attention.task_id",
        "reconnect_waits.task_id",
        "research_charges.run_id",
        "research_runs.run_id",
        "review_first_tasks.task_id",
        "reviewed_calls.task_id",
        "rolodex_notes.session_id",
        "rolodex_notes.task_id",
        "rolodex_readings.task_id",
        "rolodex_readings.check_task_id",
        "rolodex_threads_read.task_id",
        "rounds.task_id",
        "routine_progress.task_id",
        "expired_routine_runs.task_id",
        "routine_retries.task_id",
        "routine_run_changes.task_id",
        "routine_run_starts.task_id",
        "routine_stopped_by_its_run.task_id",
        "run_marks.run_id",
        "run_texts.run_id",
        "runs.session_id",
        "runs.task_id",
        "runs.parent_run_id",
        "saved_login_rows.session_id",
        "saved_login_rows.task_id",
        "screen_endings.session_id",
        "screen_hand_overs.session_id",
        "screen_hand_overs.task_id",
        "sends_not_made_again.task_id",
        "sent_messages.session_id",
        "session_projects.session_id",
        "task_authority.task_id",
        "task_checkpoint_attempts.task_id",
        "task_checkpoints.task_id",
        "task_cleanup.task_id",
        "task_cleanup.session_id",
        "task_fences.task_id",
        "task_folders.session_id",
        "task_progress.task_id",
        "task_projects.task_id",
        "task_resumes.task_id",
        "task_retries.task_id",
        "task_retry_starts.task_id",
        "task_revocations.task_id",
        "task_revocations.session_id",
        "task_revocation_tries.task_id",
        "task_source_origins.task_id",
        "task_source_snapshots.task_id",
        "task_sources.task_id",
        "task_step_receipts.task_id",
        "task_steps.task_id",
        "task_todos.task_id",
        "tasks.session_id",
        "tasks.parent_id",
        "trace_calls.run_id",
        "trace_calls.job_run_id",
        "trace_experiments.source_run_id",
        "trace_outbox.run_id",
        "trace_outbox.job_run_id",
        "trace_tool_calls.run_id",
        "usage.session_id",
        "video_answers.task_id",
        "voice_memo_audio.session_id",
        "youtube_quota_requests.task_id",
    }
)


def _held(names: str) -> str:
    return " UNION ".join(
        f"SELECT {holder.column} FROM {holder.table} WHERE {holder.column} IS NOT NULL"
        + (f" AND {holder.where}" if holder.where else "")
        for holder in KEEPS_IT
        if holder.names == names
    )


_ATLAS = ",".join(f"'{source}'" for source in ATLAS_SOURCES)
_FINISHED = ",".join(f"'{status}'" for status in TASKS.group("finished"))

# Each task with the session of its family's root task: a Subagent's work is its root's.
_FAMILY = (
    "family(root_session, id, session_id) AS ("
    "SELECT session_id, id, session_id FROM tasks WHERE parent_id IS NULL UNION ALL "
    "SELECT f.root_session, t.id, t.session_id FROM tasks t JOIN family f ON t.parent_id = f.id)"
)
# The root sessions whose work (any task of the family) isn't finished, was touched since, is the
# user's or is still read; and every session that is part of another's family.
_KEPT = (
    "kept(id) AS ("
    "SELECT f.root_session FROM family f JOIN tasks t ON t.id = f.id"
    " JOIN sessions s ON s.id = f.session_id"
    f" WHERE t.status NOT IN ({_FINISHED}) OR t.updated_at >= :before"
    f" OR s.source NOT IN ({_ATLAS}) OR s.last_activity_at >= :before"
    " OR f.id IN held_task OR f.session_id IN held_session"
    " UNION SELECT f.root_session FROM family f JOIN runs r ON r.session_id = f.session_id"
    " WHERE coalesce(r.ended_at, r.started_at) >= :before"
    " UNION SELECT session_id FROM family WHERE session_id != root_session"
    " UNION SELECT session_id FROM runs WHERE coalesce(ended_at, started_at) >= :before)"
)


# The sessions of Atlas's own work: started by Atlas, and not a Subagent's assigned by the user's
# chat or Compose (a Subagent's session is a job's, whoever assigned it).
_ATLAS_OWN = (
    f"atlas_own(id) AS (SELECT id FROM sessions WHERE source IN ({_ATLAS}) EXCEPT"
    " SELECT f.session_id FROM family f JOIN sessions root ON root.id = f.root_session"
    f" WHERE root.source NOT IN ({_ATLAS}))"
)
# A run whose start stays as long as its work: one that failed or crashed, came out failed or
# stuck, carries a mark of `MARKS_KEEPING_THE_START`, or was Rerun for a test set.
_KEEPING_MARKS = ",".join(f"'{name}'" for name in sorted(MARKS_KEEPING_THE_START))
_KEEPS_ITS_START = (
    "r.ending IN ('failed', 'crashed') OR coalesce(r.outcome, '') IN ('failed', 'stuck')"
    " OR EXISTS (SELECT 1 FROM run_marks m WHERE m.run_id = r.id"
    f" AND m.name IN ({_KEEPING_MARKS}))"
    " OR EXISTS (SELECT 1 FROM trace_experiments e WHERE e.source_run_id = r.id)"
)


def starts_due(database: sqlite3.Connection, *, now: float, limit: int) -> list[str]:
    """The runs of Atlas's own work, Subagents' included, that ended more than `START_KEEP_DAYS`
    before `now` and still hold their start, oldest first, at most `limit`. Never one that failed
    or was flagged (`_KEEPS_ITS_START`), nor one with no recorded end: theirs go with the work."""
    rows = database.execute(
        f"WITH RECURSIVE {_FAMILY}, {_ATLAS_OWN}"
        " SELECT r.id FROM runs r WHERE r.start IS NOT NULL AND r.ending IS NOT NULL"
        f" AND r.ended_at < :before AND r.session_id IN atlas_own AND NOT ({_KEEPS_ITS_START})"
        " ORDER BY r.ended_at, r.id LIMIT :limit",
        {"before": now - START_KEEP_DAYS * 86400, "limit": limit},
    ).fetchall()
    return [row[0] for row in rows]


def start_went(database: sqlite3.Connection, run_id: str) -> bool:
    """Whether the run is ended work of Atlas's own that holds no start, as one whose start went
    after `START_KEEP_DAYS` does."""
    row = database.execute(
        f"WITH RECURSIVE {_FAMILY}, {_ATLAS_OWN}"
        " SELECT 1 FROM runs r WHERE r.id = ? AND r.start IS NULL AND r.ending IS NOT NULL"
        " AND r.session_id IN atlas_own",
        (run_id,),
    ).fetchone()
    return row is not None


def expired(database: sqlite3.Connection, *, now: float, limit: int) -> list[str]:
    """The sessions of Atlas's own work that ended more than `KEEP_DAYS` before `now`, oldest
    first, at most `limit`: each a family's root, whose Subagents' sessions go with it. Kept,
    however old: the user's chats and Compose and whatever their work started, work any task of
    which (a Subagent's too) is not finished or was touched since, and work a row of `KEEPS_IT`
    names."""
    rows = database.execute(
        f"WITH RECURSIVE {_FAMILY},"
        f" held_session(id) AS ({_held('session')}),"
        f" held_task(id) AS ({_held('task')}),"
        f" {_KEPT}"
        f" SELECT id FROM sessions WHERE source IN ({_ATLAS}) AND last_activity_at < :before"
        " AND id NOT IN kept AND id NOT IN held_session"
        " ORDER BY last_activity_at, id LIMIT :limit",
        {"before": now - KEEP_DAYS * 86400, "limit": limit},
    ).fetchall()
    return [row[0] for row in rows]


_ITS_FAMILY = (
    "WITH RECURSIVE family(id) AS (SELECT id FROM tasks WHERE session_id = :session"
    " UNION SELECT t.id FROM tasks t JOIN family f ON t.parent_id = f.id)"
)


def outlive(database: sqlite3.Connection, session_id: str, *, now: float) -> None:
    """Before an expired session goes, keep what outlives it: each of its family's sessions' source
    by id (`source_of_expired`); how each Rolodex reading and routine run it ran ended and when
    (a run's words and task too), which What Atlas did reads once the task is gone, and what a
    reading and its check spent, which its limit counts in all (`rolodex_readings.spent`); and, as
    Forget everything does, a card's worth research's source material emptied, its refs kept,
    since only research at work checks its own."""
    with transaction(database):
        database.execute(
            f"{_ITS_FAMILY} UPDATE rolodex_readings SET"
            " ended = (SELECT status FROM tasks WHERE id = rolodex_readings.task_id),"
            " ended_at = (SELECT updated_at FROM tasks WHERE id = rolodex_readings.task_id),"
            " spent_usd = (SELECT spent_usd FROM tasks WHERE id = rolodex_readings.task_id)"
            " WHERE task_id IN family",
            {"session": session_id},
        )
        database.execute(
            f"{_ITS_FAMILY} UPDATE rolodex_readings SET check_spent_usd ="
            " (SELECT spent_usd FROM tasks WHERE id = rolodex_readings.check_task_id)"
            " WHERE check_task_id IN family",
            {"session": session_id},
        )
        database.execute(
            f"{_ITS_FAMILY} INSERT OR IGNORE INTO expired_routine_runs"
            " (task_id, routine_id, ended, ended_at, words)"
            " SELECT r.task_id, r.routine_id, t.status, t.updated_at, substr(t.result, 1, 2000)"
            " FROM routine_runs r JOIN tasks t ON t.id = r.task_id WHERE r.task_id IN family",
            {"session": session_id},
        )
        database.execute(
            f"{_ITS_FAMILY} UPDATE financial_evidence SET content = '' WHERE content != ''"
            " AND (session_id = :session OR session_id IN"
            "  (SELECT session_id FROM tasks WHERE id IN family))",
            {"session": session_id},
        )
        database.execute(
            f"{_ITS_FAMILY} INSERT OR IGNORE INTO expired_sessions (id, source, expired_at)"
            " SELECT id, source, :now FROM sessions WHERE id = :session"
            " OR id IN (SELECT session_id FROM tasks WHERE id IN family)",
            {"session": session_id, "now": now},
        )


def source_of_expired(database: sqlite3.Connection, session_id: str) -> str | None:
    """What started a session that expired (`job`, `event`, `round`); None for any other."""
    row = database.execute(
        "SELECT source FROM expired_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    return str(row[0]) if row else None
