"""Per-page database and file stamps for `PageChanges`, cached per SQLite `data_version`."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from atlas import paths
from atlas.api.contracts.page_changes import ChangedPage

type _DbVersion = tuple[int, int]
type _FileStamp = tuple[int, int, int, int] | None
type _Digest = tuple[int, int]

# Pages whose rendered view reads the Rolodex index or pages.
ROLODEX_PAGES: frozenset[ChangedPage] = frozenset(
    {"cards", "documents", "money", "rolodex", "trail"}
)

# Pages whose rendered view reads profile settings from config.yaml.
CONFIG_PAGES: frozenset[ChangedPage] = frozenset(
    {"cards", "connections", "documents", "model", "money", "routines", "trail", "upcoming"}
)


def file_stamp(path: Path) -> _FileStamp:
    """Stat fingerprint for a watched file, or None when it cannot be stat'd."""
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)


def config_stamp() -> _FileStamp:
    """Stat fingerprint for the profile's config.yaml."""
    return file_stamp(paths.config_file())


def _digest(database: sqlite3.Connection, sql: str) -> _Digest:
    rows = database.execute(sql).fetchall()
    return len(rows), hash(tuple(rows))


def _exists(database: sqlite3.Connection, sql: str) -> bool:
    return database.execute(sql).fetchone() is not None


_QUERIES: dict[str, str] = {
    # Shared core tables
    "connections": "SELECT * FROM connections",
    "custom_mcp": "SELECT * FROM custom_mcp",
    "gh_repositories": "SELECT connection_id, repository_id FROM github_repositories",
    "routines": "SELECT * FROM routines",
    "open_item_checks": "SELECT routine_id FROM open_item_checks",
    "routine_stuck": "SELECT * FROM routine_stuck",
    "routine_runs": (
        "SELECT rowid, routine_id, task_id, scheduled_at, skip_reason FROM routine_runs"
    ),
    "expired_routine_runs": (
        "SELECT routine_id, task_id, ended, ended_at, words FROM expired_routine_runs"
    ),
    "meetings": "SELECT id, connection_id, event_id, chat_session_id, snapshot FROM meetings",
    "brief_meetings": "SELECT brief, meetings FROM brief_meetings",
    "briefs": (
        "SELECT id, kind, title, for_date, created_at, meeting_id, starts_at, task_id,"
        " skill_id, skill_version, body, read_at, stale, replaces, refused, meeting_title"
        " FROM briefs"
    ),
    "pre_briefs_tasks": (
        "SELECT b.id, b.meeting_id, b.body != '', b.stale, b.refused, b.created_at,"
        " t.status, t.wait_reason"
        " FROM briefs b LEFT JOIN tasks t ON t.id = b.task_id WHERE b.kind = 'pre'"
    ),
    "unpublished_brief_tasks": (
        "SELECT b.id, b.task_id, t.status, t.wait_reason, t.result"
        " FROM briefs b JOIN tasks t ON t.id = b.task_id WHERE b.body = '' AND b.stale = 0"
    ),
    "coordinator_reports": "SELECT task_id, decision FROM coordinator_reports",
    "sessions_areas": "SELECT id, area FROM sessions WHERE area IS NOT NULL",
    "page_asks": "SELECT session_id, kind, page_id FROM page_asks",
    # Model health
    "model_problem": "SELECT problem, since, cause, kind, resets_at, raised FROM model_problem",
    "model_plan": "SELECT plan FROM model_plan",
    "own_model_key": (
        "SELECT provider, model, saved_at, refused_at, refused_said, address,"
        " window_tokens, acts, sees FROM own_model_key"
    ),
    "model_subscription": (
        "SELECT name, chosen_at, token IS NOT NULL, version, atlas_sign_in, model"
        " FROM model_subscription"
    ),
    # Rolodex first fill
    "rolodex_source_fills": "SELECT source, connected_at, dones FROM rolodex_source_fills",
    "rolodex_envelope_reads": (
        "SELECT connection_id, part, connected_at, reached, back_done FROM rolodex_envelope_reads"
    ),
    "rolodex_to_read": (
        "SELECT address, last_at, read_upto, given_to, tries, tries_upto FROM rolodex_to_read"
    ),
    "rolodex_items_summary": (
        "SELECT COUNT(*), COALESCE(MAX(rowid), 0), COALESCE(SUM(from_user), 0),"
        " COALESCE(SUM(services_tab), 0) FROM rolodex_items"
    ),
    "rolodex_item_people_summary": (
        "SELECT COUNT(*), COALESCE(MAX(rowid), 0) FROM rolodex_item_people"
    ),
    "rolodex_forgotten": "SELECT kind, handles FROM rolodex_forgotten",
    "rep_aliases": "SELECT address FROM rep_aliases",
    "vault_contacts": "SELECT id, updated_at FROM vault_entries WHERE kind = 'contact'",
    # Financial / money
    "financial_outcomes": (
        "SELECT id, book, currency, amount_cents, aggregate_cents, assessment,"
        " source_session, closed FROM financial_outcomes"
    ),
    "financial_ledger": (
        "SELECT outcome_id, event_id, amount_cents, effective_at, observed_at,"
        " stage, evidence, allocation, finding, book, currency FROM financial_ledger"
    ),
    "financial_cards": (
        "SELECT card_key, card_id, kind, outcome_id, eligible, suppressed, state,"
        " revision, assessed_revision, seed, session_id, assessment, error, updated_at"
        " FROM financial_cards"
    ),
    "financial_evidence": "SELECT session_id, call_id, refs, content FROM financial_evidence",
    "card_worth": (
        "SELECT card_id, deal_id, amount_cents, currency, book, basis, how, source, said_by"
        " FROM card_worth"
    ),
    "action_reviews": "SELECT card_id, task_id FROM action_reviews",
    "execution_followups": "SELECT execution_id, task_id FROM execution_followups",
    "failed_card_dismissals": "SELECT card_id FROM failed_card_dismissals",
    "execution_attention": "SELECT * FROM execution_attention",
    "approvals": (
        "SELECT id, session_id, tool_call_id, connection_id, account, kind, payload,"
        " proposed_payload, summary, status, problem, result_id, result_link, created_at,"
        " decided_at, outcome, decided_by, revised_from, heading, content_revision,"
        " state_revision, decided_lit, proposed_run_id, area FROM approvals"
    ),
    "approvals_sessions": "SELECT COUNT(*) FROM approvals a JOIN sessions s ON s.id = a.session_id",
    "money_tasks": (
        "WITH RECURSIVE mt(id) AS ("
        " SELECT task_id FROM action_reviews"
        " UNION SELECT card_id FROM financial_cards WHERE kind = 'execution'"
        " UNION SELECT t.parent_id FROM tasks t JOIN mt ON t.id = mt.id"
        " WHERE t.parent_id IS NOT NULL)"
        " SELECT t.id, t.parent_id, t.session_id FROM mt CROSS JOIN tasks t ON t.id = mt.id"
    ),
    # Documents & canvases
    "published_files": (
        "SELECT id, task_id, session_id, reply_id, name, kind, media_type, size,"
        " digest, created_at, source_path, copy_of FROM published_files"
    ),
    "sent_files": "SELECT file_id, sent_at FROM sent_files",
    "document_reads": "SELECT file_id, read_at FROM document_reads",
    "document_summaries": "SELECT file_id, summary FROM document_summaries",
    "document_sources": "SELECT file_id, spec_json FROM document_sources",
    "document_checks": "SELECT file_id, verification FROM document_checks",
    "canvases": "SELECT id, title FROM canvases",
    "canvas_versions": "SELECT canvas_id, file_id, created_at FROM canvas_versions",
    "canvas_source_values": "SELECT canvas_id, routine_id, as_of FROM canvas_source_values",
    "docs": "SELECT id, title FROM docs",
    "doc_versions": "SELECT doc_id, version, file_id FROM doc_versions",
    "drive_files": (
        "SELECT published_file_id, provider, account, folder_id, file_id, kind,"
        " link, version, placed_at, removed_at FROM drive_files"
    ),
    "drive_file_problems": "SELECT published_file_id, problem FROM drive_file_problems",
    "doc_sessions": (
        "SELECT s.id, s.area, s.source, s.title FROM sessions s"
        " WHERE s.id IN (SELECT session_id FROM published_files WHERE copy_of IS NULL)"
    ),
    "doc_tasks": (
        "WITH RECURSIVE dt(id) AS ("
        " SELECT task_id FROM published_files WHERE copy_of IS NULL"
        " UNION SELECT t.parent_id FROM tasks t JOIN dt ON t.id = dt.id"
        " WHERE t.parent_id IS NOT NULL)"
        " SELECT t.id, t.parent_id, t.session_id FROM dt CROSS JOIN tasks t ON t.id = dt.id"
    ),
    "brief_task_steps": (
        "SELECT ts.task_id, ts.rowid, ts.name, ts.status, ts.output"
        " FROM task_steps ts WHERE ts.task_id IN (SELECT task_id FROM briefs WHERE stale = 0)"
    ),
    # Routines
    "routine_automation": "SELECT * FROM routine_automation",
    "routine_memory": "SELECT * FROM routine_memory",
    "routine_progress_rows": "SELECT task_id, quiet FROM routine_progress",
    "routine_suggestions": "SELECT id, routine_id FROM routine_suggestions",
    "campaigns": "SELECT id, revision, session_id, status, updated_at FROM campaigns",
    "campaign_tasks": "SELECT campaign_id, task_id FROM campaign_tasks",
    "routine_sessions": (
        "SELECT s.id, s.area FROM sessions s"
        " WHERE s.id IN (SELECT chat_session_id FROM routines WHERE chat_session_id IS NOT NULL)"
    ),
    "routine_tasks": (
        "SELECT t.id, t.session_id, t.parent_id, t.status, t.wait_reason, t.result,"
        " t.stop_requested, t.iterations, t.spent_usd, t.updated_at, t.superseded,"
        " t.paused_by_routine, t.description, t.subagent_type, t.trigger, t.toolset"
        " FROM tasks t WHERE t.id IN (SELECT task_id FROM routine_runs WHERE task_id IS NOT NULL)"
    ),
    "routine_task_steps": (
        "SELECT ts.task_id, ts.rowid, ts.call_id, ts.name, ts.arguments, ts.status"
        " FROM task_steps ts"
        " WHERE ts.task_id IN (SELECT task_id FROM routine_runs WHERE task_id IS NOT NULL)"
    ),
    "routine_task_todos": (
        "SELECT task_id, revision, items_json FROM task_todos"
        " WHERE task_id IN (SELECT task_id FROM routine_runs WHERE task_id IS NOT NULL)"
    ),
    # Cards
    "execution_cards": "SELECT * FROM execution_cards",
    "primary_deliveries": "SELECT task_id, session_id, message_id FROM primary_deliveries",
    "execution_answers": "SELECT * FROM execution_answers",
    "execution_input_files": (
        "SELECT f.task_id, f.question_id, f.file_id, m.message_id, m.digest, m.name, m.size"
        " FROM execution_input_files f LEFT JOIN message_files m ON m.id = f.file_id"
    ),
    "stuck_cards": "SELECT * FROM stuck_cards",
    "status_cards": "SELECT task_id FROM status_cards",
    "card_dismissals": "SELECT * FROM card_dismissals",
    "card_estimates": "SELECT * FROM card_estimates",
    "card_urgency": "SELECT task_id, reason FROM card_urgency",
    "card_useful_until": "SELECT task_id, useful_until, why FROM card_useful_until",
    "card_redrafts": "SELECT card_id, redrafted_from FROM card_redrafts",
    "card_cancellations": "SELECT * FROM card_cancellations",
    "card_expiries": "SELECT * FROM card_expiries",
    "approval_attention": "SELECT card_id, until_at FROM approval_attention",
    "auto_review_blocks": "SELECT * FROM auto_review_blocks",
    "allowed_recipient_choices": "SELECT card_id, outcome FROM allowed_recipient_choices",
    "draft_rule_choices": "SELECT card_id, outcome FROM draft_rule_choices",
    "returned_cards": "SELECT card_id, connection_id, returned_at FROM returned_cards",
    "requested_actions": (
        "SELECT action_id, allowed_by, allowed_rule, task_id FROM requested_actions"
    ),
    "permission_levels": "SELECT * FROM permission_levels",
    "checked_tries": "SELECT * FROM checked_tries",
    "spoken_approval_counts": "SELECT kind, confirmed FROM spoken_approval_counts",
    "spoken_approval_confirms": "SELECT * FROM spoken_approval_confirms",
    "secure_forms": "SELECT * FROM secure_forms",
    "reconnect_waits": "SELECT connection_id, task_id FROM reconnect_waits",
    "unread_source_positions": (
        "SELECT connection_id, product, marker FROM source_positions"
        " WHERE substr(product, 1, 7) = 'unread:'"
    ),
    "open_items": (
        "SELECT id, status, monitoring, deadline, check_origin, check_continues_task_id"
        " FROM open_items"
    ),
    "campaign_operations": "SELECT id, campaign_id, purpose, revision FROM campaign_operations",
    "campaign_operation_cards": "SELECT card_id, operation_id FROM campaign_operation_cards",
    "campaign_revisions": "SELECT campaign_id, revision, plan_json FROM campaign_revisions",
    "card_observations": (
        "SELECT o.id, o.source, o.connection_id, o.resource, o.version, o.occurred_at,"
        " o.task_id, o.origin_kind, o.context_json"
        " FROM proactive_observations o"
        " WHERE o.task_id IN (SELECT task_id FROM execution_cards)"
        " OR o.id IN (SELECT origin_id FROM execution_cards WHERE origin_id IS NOT NULL)"
    ),
    "card_app_items": (
        "SELECT a.observation_id, a.app, a.title, a.state, a.people_json, a.link, a.ref"
        " FROM app_items a"
        " WHERE a.observation_id IN ("
        "  SELECT id FROM proactive_observations"
        "  WHERE task_id IN (SELECT task_id FROM execution_cards)"
        "  OR id IN (SELECT origin_id FROM execution_cards WHERE origin_id IS NOT NULL))"
    ),
    "task_source_origins": "SELECT task_id FROM task_source_origins",
    "card_tasks": (
        "WITH RECURSIVE ct(id) AS ("
        " SELECT task_id FROM execution_cards"
        " UNION SELECT task_id FROM execution_followups"
        " UNION SELECT t.id FROM tasks t JOIN ct ON t.parent_id = ct.id)"
        " SELECT t.id, t.session_id, t.parent_id, t.status, t.wait_reason, t.result,"
        " t.stop_requested, t.iterations, t.spent_usd, t.updated_at, t.superseded,"
        " t.paused_by_routine, t.description, t.subagent_type, t.trigger, t.toolset"
        " FROM ct CROSS JOIN tasks t ON t.id = ct.id"
    ),
    "card_task_steps": (
        "SELECT ts.task_id, ts.rowid, ts.call_id, ts.name, ts.arguments, ts.status"
        " FROM task_steps ts WHERE ts.task_id IN ("
        "  SELECT task_id FROM execution_cards UNION SELECT task_id FROM execution_followups)"
    ),
    "card_task_todos": (
        "SELECT task_id, revision, items_json FROM task_todos WHERE task_id IN ("
        " SELECT task_id FROM execution_cards UNION SELECT task_id FROM execution_followups)"
    ),
    "card_messages": (
        "SELECT m.session_id, COUNT(*), MAX(m.id), SUM(m.active), SUM(m.compacted),"
        " SUM(length(m.content)),"
        " SUM(length(COALESCE(m.tool_calls, ''))),"
        " SUM(length(COALESCE(m.summary, ''))),"
        " SUM(length(COALESCE(m.display_metadata, ''))),"
        " SUM(length(COALESCE(m.chat_display_metadata, '')))"
        " FROM messages m WHERE m.session_id IN ("
        "  SELECT c.discussion_session_id FROM execution_cards c"
        "  LEFT JOIN sessions s ON s.id = c.discussion_session_id"
        "  WHERE c.discussion_session_id IS NOT NULL AND (s.source IS NULL OR s.source != 'chat'))"
        " GROUP BY m.session_id"
    ),
    "info_card_ids": "SELECT session_id, card, shown_by, shown_order FROM info_card_ids",
    "closing_word_jobs": "SELECT job_id, message_id, position FROM closing_word_jobs",
    "card_sessions": (
        "SELECT s.id, s.area, s.source, s.title FROM sessions s WHERE s.id IN ("
        " SELECT discussion_session_id FROM execution_cards"
        " WHERE discussion_session_id IS NOT NULL"
        " UNION SELECT t.session_id FROM tasks t"
        " WHERE t.id IN (SELECT task_id FROM execution_cards"
        "  UNION SELECT task_id FROM execution_followups))"
    ),
    # Trail
    "trail_seen": "SELECT id FROM trail_seen",
    "sends_not_made_again": "SELECT card_id FROM sends_not_made_again",
    "reviewed_calls": (
        "SELECT rowid, id, session_id, task_id, tool, about, url, allowed_by,"
        " allowed_rule, created_at FROM reviewed_calls"
    ),
    "calendar_creates": (
        "SELECT request_id, connection_id, params, event_id, created_at FROM calendar_creates"
    ),
    "saved_drafts": "SELECT id, session_id, account, recipients, subject, at FROM saved_drafts",
    "coding_jobs": "SELECT * FROM coding_jobs",
    "coding_job_repositories": "SELECT job_id, pr_url, opened_at FROM coding_job_repositories",
    "devices": "SELECT id, platform FROM devices",
    "github_event_receipts": (
        "SELECT rowid, id, job_id, received_at, set_aside FROM github_event_receipts"
    ),
    "rolodex_readings_trail": "SELECT task_id, day, ended, ended_at FROM rolodex_readings",
    "trail_sessions": "SELECT id, area, source, title FROM sessions",
    "trail_observations": (
        "SELECT id, source, origin_kind, context_json FROM proactive_observations"
    ),
    "trail_tasks": (
        "SELECT id, parent_id, session_id, status, result, toolset, trigger, updated_at"
        " FROM tasks WHERE trigger != 'chat' OR id IN ("
        "  SELECT task_id FROM execution_cards"
        "  UNION SELECT task_id FROM routine_runs WHERE task_id IS NOT NULL"
        "  UNION SELECT task_id FROM briefs"
        "  UNION SELECT task_id FROM published_files"
        "  UNION SELECT task_id FROM coding_jobs"
        "  UNION SELECT task_id FROM rolodex_readings"
        "  UNION SELECT task_id FROM action_reviews"
        "  UNION SELECT task_id FROM requested_actions)"
    ),
    # Chats
    "chat_sessions": "SELECT id, title, last_activity_at, area, starter, source FROM sessions",
    "chat_messages_summary": "SELECT COUNT(*), COALESCE(MAX(id), 0) FROM messages",
    "chat_comebacks": (
        "SELECT t.id, t.session_id FROM proactive_observations o"
        " JOIN tasks t ON t.id = o.task_id WHERE o.source = 'next_check' AND t.trigger = 'chat'"
    ),
    "chat_brief_tasks": "SELECT task_id FROM briefs",
}

# The stamps that read the most rows, and every table each rests on. Their tables count their own
# changes (`page_table_changes`, in store/migrations), so these are read again only once one moved;
# the other stamps are read after every commit.
_COUNTED: dict[str, tuple[str, ...]] = {
    "execution_cards": ("execution_cards",),
    "routine_runs": ("routine_runs",),
    "approvals": ("approvals",),
    "financial_cards": ("financial_cards",),
    "card_tasks": ("execution_cards", "execution_followups", "tasks"),
    "card_task_steps": ("execution_cards", "execution_followups", "task_steps"),
    "card_task_todos": ("execution_cards", "execution_followups", "task_todos"),
    "card_sessions": ("execution_cards", "execution_followups", "tasks", "sessions"),
    "routine_tasks": ("routine_runs", "tasks"),
    "routine_task_steps": ("routine_runs", "task_steps"),
    "routine_task_todos": ("routine_runs", "task_todos"),
}

_EXISTS_QUERIES: dict[str, str] = {
    "glances_has_any": "SELECT 1 FROM glances LIMIT 1",
    "rolodex_first_fill_began": "SELECT 1 FROM rolodex_readings WHERE kind = 'first_fill' LIMIT 1",
}

_MONEY_KEYS: tuple[str, ...] = (
    "financial_outcomes",
    "financial_ledger",
    "financial_cards",
    "financial_evidence",
    "card_worth",
    "action_reviews",
    "execution_followups",
    "failed_card_dismissals",
    "execution_attention",
    "approvals",
    "approvals_sessions",
    "sessions_areas",
    "money_tasks",
)

_PAGE_KEYS: dict[ChangedPage, tuple[str, ...]] = {
    "model": ("model_problem", "model_plan", "own_model_key", "model_subscription"),
    "upcoming": (
        "routines",
        "open_item_checks",
        "routine_stuck",
        "meetings",
        "brief_meetings",
        "pre_briefs_tasks",
    ),
    "connections": ("connections", "custom_mcp", "gh_repositories", "glances_has_any"),
    "rolodex": (
        "connections",
        "custom_mcp",
        "rolodex_first_fill_began",
        "rolodex_source_fills",
        "rolodex_envelope_reads",
        "rolodex_to_read",
        "rolodex_items_summary",
        "rolodex_item_people_summary",
        "rolodex_forgotten",
        "rep_aliases",
        "vault_contacts",
    ),
    "money": _MONEY_KEYS,
    "documents": (
        "briefs",
        "unpublished_brief_tasks",
        "coordinator_reports",
        "published_files",
        "sent_files",
        "document_reads",
        "document_summaries",
        "document_sources",
        "canvases",
        "canvas_versions",
        "docs",
        "doc_versions",
        "drive_files",
        "execution_cards",
        "primary_deliveries",
        "execution_followups",
        "routine_runs",
        "routines",
        "meetings",
        "page_asks",
        "sessions_areas",
        "doc_sessions",
        "doc_tasks",
        "brief_task_steps",
    ),
    "routines": (
        "routines",
        "open_item_checks",
        "routine_stuck",
        "routine_automation",
        "routine_memory",
        "routine_progress_rows",
        "routine_runs",
        "expired_routine_runs",
        "routine_suggestions",
        "canvases",
        "canvas_versions",
        "canvas_source_values",
        "briefs",
        "execution_cards",
        "published_files",
        "campaigns",
        "campaign_tasks",
        "routine_sessions",
        "routine_tasks",
        "routine_task_steps",
        "routine_task_todos",
        *_MONEY_KEYS,
    ),
    "cards": (
        "execution_cards",
        "primary_deliveries",
        "execution_answers",
        "execution_input_files",
        "stuck_cards",
        "status_cards",
        "card_dismissals",
        "card_estimates",
        "card_urgency",
        "card_useful_until",
        "card_redrafts",
        "card_cancellations",
        "card_expiries",
        "approval_attention",
        "auto_review_blocks",
        "allowed_recipient_choices",
        "draft_rule_choices",
        "returned_cards",
        "requested_actions",
        "permission_levels",
        "checked_tries",
        "spoken_approval_counts",
        "spoken_approval_confirms",
        "secure_forms",
        "connections",
        "custom_mcp",
        "reconnect_waits",
        "unread_source_positions",
        "open_items",
        "routines",
        "routine_runs",
        "briefs",
        "meetings",
        "coordinator_reports",
        "published_files",
        "document_checks",
        "document_sources",
        "drive_files",
        "drive_file_problems",
        "campaigns",
        "campaign_tasks",
        "campaign_operations",
        "campaign_operation_cards",
        "campaign_revisions",
        "card_observations",
        "card_app_items",
        "task_source_origins",
        "card_tasks",
        "card_task_steps",
        "card_task_todos",
        "card_messages",
        "info_card_ids",
        "closing_word_jobs",
        "card_sessions",
        "page_asks",
        *_MONEY_KEYS,
    ),
    "trail": (
        "trail_seen",
        "sends_not_made_again",
        "requested_actions",
        "reviewed_calls",
        "calendar_creates",
        "saved_drafts",
        "coding_jobs",
        "coding_job_repositories",
        "devices",
        "github_event_receipts",
        "rolodex_readings_trail",
        "briefs",
        "published_files",
        "sent_files",
        "document_sources",
        "execution_cards",
        "routines",
        "routine_runs",
        "expired_routine_runs",
        "meetings",
        "page_asks",
        "trail_sessions",
        "trail_observations",
        "trail_tasks",
        "connections",
        "custom_mcp",
        "permission_levels",
        "auto_review_blocks",
        "approval_attention",
        "allowed_recipient_choices",
        "draft_rule_choices",
        "returned_cards",
        "card_redrafts",
        "card_cancellations",
        "card_expiries",
        "checked_tries",
        "spoken_approval_counts",
        "spoken_approval_confirms",
        "drive_files",
        "drive_file_problems",
        "document_checks",
        *_MONEY_KEYS,
    ),
    "chats": (
        "chat_sessions",
        "chat_messages_summary",
        "chat_comebacks",
        "chat_brief_tasks",
        "meetings",
        "page_asks",
        "action_reviews",
        "approvals",
    ),
}


def _table_changes(database: sqlite3.Connection) -> dict[str, int]:
    """How many times each counting table's rows changed. A table missing one of its triggers, as
    a migration that rebuilt it leaves it, isn't counting and is left out."""
    triggers = {
        name
        for (name,) in database.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
    }
    return {
        table: changes
        for table, changes in database.execute("SELECT name, changes FROM page_table_changes")
        if triggers.issuperset(f"page_{table}_{event}" for event in ("insert", "update", "delete"))
    }


class PageStampCache:
    """Caches per-query and per-page DB stamps for one SQLite `data_version`, and the stamps in
    `_COUNTED` for as long as their tables' counts and the schema stay the same."""

    def __init__(self) -> None:
        self._version: _DbVersion | None = None
        self._parts: dict[str, object] = {}
        self._pages: dict[ChangedPage, object] = {}
        self._changes: dict[str, int] = {}
        self._schema: int | None = None
        self._counted: dict[str, tuple[tuple[int, ...], _Digest]] = {}

    def clear(self) -> None:
        self._version = None
        self._parts.clear()
        self._pages.clear()
        self._counted.clear()

    def needs_refresh(self, version: _DbVersion, pages: Sequence[ChangedPage]) -> bool:
        if self._version != version:
            return True
        return any(page in _PAGE_KEYS and page not in self._pages for page in pages)

    def refresh(
        self,
        database: sqlite3.Connection,
        version: _DbVersion,
        pages: Sequence[ChangedPage],
    ) -> None:
        if self._version != version:
            self._version = version
            self._parts.clear()
            self._pages.clear()
            self._changes = _table_changes(database)
            (schema,) = database.execute("PRAGMA schema_version").fetchone()
            if schema != self._schema:
                # A table rebuilt by another process's migration changed without counting.
                self._counted.clear()
                self._schema = schema
        for page in pages:
            if page in self._pages or page not in _PAGE_KEYS:
                continue
            self._pages[page] = tuple(self._part(database, key) for key in _PAGE_KEYS[page])

    def page_stamp(self, page: ChangedPage) -> object:
        return self._pages.get(page)

    def _part(self, database: sqlite3.Connection, key: str) -> object:
        if key not in self._parts:
            if key in _EXISTS_QUERIES:
                self._parts[key] = _exists(database, _EXISTS_QUERIES[key])
            elif key in _COUNTED:
                self._parts[key] = self._counted_digest(database, key)
            else:
                self._parts[key] = _digest(database, _QUERIES[key])
        return self._parts[key]

    def _counted_digest(self, database: sqlite3.Connection, key: str) -> _Digest:
        tables = _COUNTED[key]
        if any(table not in self._changes for table in tables):
            return _digest(database, _QUERIES[key])
        changes = tuple(self._changes[table] for table in tables)
        kept = self._counted.get(key)
        if kept is None or kept[0] != changes:
            kept = self._counted[key] = (changes, _digest(database, _QUERIES[key]))
        return kept[1]


@dataclass(frozen=True)
class ExtraStampContext:
    """Non-SQLite stamp inputs gathered once per look pass off the event loop."""

    rolodex_head: str | None
    rolodex_failed: bool
    mac_sources: tuple[bool, bool] | None
    config_state: _FileStamp
    atlas_key: bool
    trail_files: Callable[[], tuple[_FileStamp, _FileStamp]]


def extra_stamp(page: ChangedPage, context: ExtraStampContext) -> tuple[bool, object]:
    """Non-SQLite stamp components for `page`. Returns `(ok, value)`; when `ok` is False the
    page must not skip its read (e.g. Rolodex head could not be read)."""
    if page in ROLODEX_PAGES and context.rolodex_failed:
        return False, None
    parts: list[object] = []
    if page in ROLODEX_PAGES:
        parts.append(context.rolodex_head)
    if page == "rolodex":
        parts.append(context.mac_sources)
    if page in CONFIG_PAGES:
        parts.append(context.config_state)
    if page == "model":
        parts.append(context.atlas_key)
    if page == "trail":
        parts.append(context.trail_files())
    return True, tuple(parts)
