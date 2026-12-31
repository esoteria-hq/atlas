"""Exhaustive profile data registry for Forget everything and finished-work retention.

Every SQLite table in the migrated schema has both its Forget everything fate
(`atlas.store.forget_everything_tables.TABLES`) and its retention classification
(`TABLE_RETENTION`), and every file or folder referenced under `memories/` in `atlas/` has its
Forget action and retention classification in `MEMORY_ARTIFACTS`.
"""

from __future__ import annotations

import ast
import importlib.util
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from atlas.store import finished_work
from atlas.store.forget_everything import DECLARED
from atlas.store.forget_everything_tables import TABLES
from atlas.store.forgetting import THE_SESSIONS, Fate, Forgotten, GoesWith, Scrubbed, Step, Thinned

type RetentionKind = Literal[
    "expires_with_session",
    "expires_with_task",
    "kept_until_forgotten",
    "kept_forever",
    "ephemeral_cache",
]

type MemoryForgetAction = Literal[
    "reset_to_skeleton",
    "deleted",
    "purged_lines",
    "kept",
]


@dataclass(frozen=True)
class TableRetention:
    """Combined Forget everything fate and finished-work retention policy for one SQLite table."""

    table: str
    forget_fate: Fate
    retention: RetentionKind
    held_by_finished_work: bool


@dataclass(frozen=True)
class MemoryArtifact:
    """Forget everything action and retention policy for one artifact under `memories/`."""

    forget_action: MemoryForgetAction
    retention: RetentionKind
    owner_module: str
    why: str


def _build_table_retention(*groups: tuple[RetentionKind, str]) -> dict[str, RetentionKind]:
    built: dict[str, RetentionKind] = {}
    for kind, block in groups:
        for table in block.split():
            if table in built:
                raise ValueError(f"Duplicate table `{table}` in TABLE_RETENTION")
            built[table] = kind
    return built


MEMORY_ARTIFACTS: dict[str, MemoryArtifact] = {
    "USER.md": MemoryArtifact(
        forget_action="reset_to_skeleton",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.store",
        why=(
            "Name, timezone, notes, and context injected into prompts; Forget everything resets"
            " it to its empty layout and deletes .bak copies."
        ),
    ),
    "MEMORY.md": MemoryArtifact(
        forget_action="reset_to_skeleton",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.store",
        why=(
            "Facts, selling style, and preferences injected into prompts; Forget everything"
            " resets it to its empty layout and deletes .bak copies."
        ),
    ),
    "OPEN_ITEMS.md": MemoryArtifact(
        forget_action="reset_to_skeleton",
        retention="kept_until_forgotten",
        owner_module="atlas.store.open_items_file",
        why=(
            "Rendered view of active open items; open_items.forget_all clears the tables and"
            " rewrites the file to its empty header."
        ),
    ),
    "CLOSED_ITEMS.md": MemoryArtifact(
        forget_action="reset_to_skeleton",
        retention="kept_until_forgotten",
        owner_module="atlas.store.open_items_file",
        why=(
            "Rendered view of closed open items; open_items.forget_all clears the tables and"
            " rewrites the file to its empty header."
        ),
    ),
    "HEARTBEAT.md": MemoryArtifact(
        forget_action="reset_to_skeleton",
        retention="kept_until_forgotten",
        owner_module="atlas.store.heartbeat_file",
        why=(
            "Standing checks evaluated each round; heartbeat_file.forget resets it to its starter"
            " comment."
        ),
    ),
    "LESSONS.md": MemoryArtifact(
        forget_action="reset_to_skeleton",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.lessons",
        why=(
            "Lessons learned from card feedback; lessons.forget_all resets it to its empty"
            " template and deletes .bak copies."
        ),
    ),
    "lessons.jsonl": MemoryArtifact(
        forget_action="deleted",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.lessons",
        why="Change history for LESSONS.md; unlinked by lessons.forget_all.",
    ),
    "changes.jsonl": MemoryArtifact(
        forget_action="deleted",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.log",
        why="Change history for USER.md and MEMORY.md; unlinked by log.forget.",
    ),
    "archived.jsonl": MemoryArtifact(
        forget_action="deleted",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.archive",
        why="Lines moved out of USER.md and MEMORY.md; unlinked by archive.forget_all.",
    ),
    "daily/": MemoryArtifact(
        forget_action="deleted",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.daily",
        why="Per-day learning JSONL files; whole folder deleted by daily.forget_all.",
    ),
    "NOW.md": MemoryArtifact(
        forget_action="deleted",
        retention="ephemeral_cache",
        owner_module="atlas.memory.now_focus",
        why="Cached active focus refreshed by memory upkeep; unlinked by now_focus.forget_all.",
    ),
    "YOUR_VOICE.md": MemoryArtifact(
        forget_action="deleted",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.your_voice",
        why="Learned writing-style patterns; unlinked by your_voice.forget.",
    ),
    "YOUR_VOICE.rep.json": MemoryArtifact(  # allow-word: rep - existing filename on disk
        forget_action="deleted",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.your_voice",
        why="Explicit voice feedback kept across refreshes; unlinked by your_voice.forget.",
    ),
    "HARNESS_STATE.json": MemoryArtifact(
        forget_action="deleted",
        retention="kept_until_forgotten",
        owner_module="atlas.memory.continual_harness",
        why="Continual harness learned entries; unlinked by continual_harness.forget_all.",
    ),
    ".consolidated.json": MemoryArtifact(
        forget_action="kept",
        retention="ephemeral_cache",
        owner_module="atlas.memory.consolidate",
        why="Consolidation cooldown timestamps per memory target; holds no user words.",
    ),
}


TABLE_RETENTION: dict[str, RetentionKind] = _build_table_retention(
    (
        "expires_with_session",
        """
        allowed_recipient_choices approval_attention approval_decisions approvals
        auto_review_blocks card_cancellations card_expiries card_redrafts checked_tries
        ai_answers code_program_sessions code_session_grants code_sessions
        code_turn_checkpoints connect_cards draft_rule_choices
        failed_card_dismissals
        info_card_ids kept_on_stop_cards mcp_app_cards memory_upkeep_read message_file_transcripts
        message_files messages model_setup_cards notepad_pages offers passkey_challenges
        research_runs researches returned_cards review_source_guards reviewed_calls
        routine_cards run_marks run_texts runs screen_endings screen_hand_overs
        sends_not_made_again sessions shopping_cart_items spoken_approval_confirms
        tasks trace_call_texts
        trace_calls trace_tool_calls voice_memo_audio
        """,
    ),
    (
        "expires_with_task",
        """
        action_reviews background_commands campaign_tasks card_estimates card_quiet
        card_urgency card_useful_until chat_question_answers chat_questions
        closing_word_jobs coding_job_repositories coding_job_tokens coding_job_watches
        coding_jobs compaction_attempts compaction_coverage computer_admissions
        connector_result_sources execution_answers execution_attention execution_cards
        execution_followups execution_input_files login_cards mac_shell_jobs
        message_notes model_request_estimates notepad_reads onepassword_login_requests
        primary_deliveries
        question_attention reconnect_waits requested_actions routine_progress routine_retries
        routine_run_changes routine_run_starts saved_login_rows secret_requests
        secure_forms sent_messages status_cards stuck_cards task_authority
        task_checkpoint_attempts task_checkpoints task_fences task_notifications
        plan_limit_waits task_progress task_resumes task_retries task_retry_starts
        task_source_origins task_source_snapshots task_sources task_step_receipts
        task_steps task_todos teammate_code_runs
        thread_touches video_answers
        """,
    ),
    (
        "kept_until_forgotten",
        """
        ambient_decisions app_items attention_offers attention_suppressed_topics
        attribution_events brief_notes card_deal_changes card_dismissals card_worth
        coordinator_reports day_starters demonstrations desktop_beats draft_revisions
        environment_problems failed_yeses financial_assessments financial_cards
        financial_evidence financial_ledger financial_outcomes financial_overrides
        glances harness_entry_outcomes model_subscription observation_owners subscription_backup
        open_item_attempts open_item_checks open_item_coverage open_item_history
        open_item_notes open_item_reconciliations open_item_routines open_item_steps
        open_item_touches open_item_watch_health open_items page_asks page_suggestions
        passed_over proactive_observations refinement_ledger rolodex_envelope_reads
        rolodex_forgotten rolodex_item_people rolodex_items rolodex_notes
        rolodex_readings rolodex_source_fills rolodex_threads_read rolodex_to_read
        routine_proposals suggestion_events takes teammate_memories teammate_outcome_cards
        teammate_outcome_readings teammate_outcomes teammates
        trace_copies trace_experiments
        trace_texts trail_seen user_references write_up_verdicts
        """,
    ),
    (
        "kept_forever",
        """
        admin_links allowed_recipients answered_requests applied_migrations atlas_folders
        auto_review_rules background_model_key brief_meetings brief_slots
        brief_transcript_events briefs calendar_creates call_allowances
        campaign_bounced_addresses campaign_controls campaign_crm_contacts
        campaign_crm_events campaign_events campaign_logging_retries campaign_messages
        campaign_operation_cards campaign_operations campaign_provider_history
        campaign_providers campaign_reply_work campaign_revisions campaign_work campaigns
        canvas_images canvas_live_consents canvas_refreshes canvas_source_values
        canvas_versions canvases card_seen cloud_secrets coding_agent_choices
        commerce_deliveries commerce_spend_log commerce_watches
        computer_cost_checkpoint connections connector_instructions
        connector_write_intents custom_mcp custom_webhook_receipts
        declared_resource_watches device_action_receipts device_source_bootstraps
        device_source_watches devices discovery_account_identities discovery_accounts
        discovery_batches discovery_findings discovery_threads disk_pressure_reminders
        doc_versions docs document_checks document_reads document_sources
        document_summaries drive_file_problems drive_files emergency_stop event_numbers
        expired_routine_runs expired_sessions feedback file_shares financial_changes
        financial_dependencies financial_timing first_discovery forgotten_connections
        gaps github_event_receipts github_event_routes github_repositories
        github_routine_ends github_work glance_bridge_cursor
        google_calendar_wakes google_callback_receipts
        graph_calendar_wakes guest_asks guest_week home_move_ins job_runs jobs
        last_looked left_out_people linear_event_receipts mac_app_grants mac_execution
        mac_pull_request_reads made_campaigns made_files meeting_promises meeting_visuals meetings
        memory_upkeep_glances messaging_events model_effort model_plan model_problem
        subscription_cooldown subscription_paid_fallback
        notices_taken open_items_cleanup opportunity_declines owed_mac_coding_stops
        own_model_key passkeys permission_levels playbook_adoptions projects
        prospect_lists prospect_rows published_files reconnect_alert_deliveries
        recordings rejected_notices rep_aliases research_charges rolodex_glances_read
        round_slots rounds routine_automation routine_controls routine_fixed
        routine_folders routine_memory routine_origins routine_projects routine_rewrites
        routine_runs routine_schedule_dispatches routine_source_health
        routine_stopped_by_its_run routine_stuck routine_suggestions routine_watch_cursors
        routines saved_drafts sent_files session_seen_cursors
        sign_in_flows sign_in_name source_account_reviews source_bootstraps
        source_observation_clock source_observation_watermarks source_positions
        source_wakes spoken_approval_counts stopped_checks subagent_model
        sync_preferences tailscale_accounts task_cleanup task_folders task_revocation_tries
        task_revocations text_sends_without_asking trace_outbox tried_models trusted_ca_certs
        usage user_pins
        vault_entries vault_key vault_new_passwords
        watched_stuck_cards web_monitors website_clocks write_up_crm write_up_parts
        youtube_key_projects youtube_quota_requests
        """,
    ),
    (
        "ephemeral_cache",
        """
        chat_messages_fts frozen_texts glances_fts mcp_app_pages message_embeddings
        messages_fts open_item_embeddings public_feeds rolodex_embeddings
        skill_embeddings
        """,
    ),
)

_FTS_SHADOWS = ("_config", "_content", "_data", "_docsize", "_idx")
_MEMORY_FILE_HELPERS = frozenset(
    {
        "archived_memory_file",
        "closed_items_file",
        "heartbeat_file",
        "lessons_file",
        "lessons_log_file",
        "memory_file",
        "memory_log_file",
        "now_file",
        "open_items_file",
        "path_of",
        "state_path",
        "user_file",
        "your_voice_file",
        "your_voice_word_file",
    }
)


def table_retention() -> dict[str, TableRetention]:
    """Unified typed view of every SQLite table's Forget everything fate and retention policy."""
    held = {holder.table for holder in finished_work.KEEPS_IT}
    return {
        table: TableRetention(
            table=table,
            forget_fate=TABLES[table],
            retention=kind,
            held_by_finished_work=table in held,
        )
        for table, kind in TABLE_RETENTION.items()
        if table in TABLES
    }


def _schema_tables(database: sqlite3.Connection) -> set[str]:
    rows = database.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    fts = {name for name, sql in rows if "USING FTS5" in (sql or "").upper()}
    return {
        name
        for name, _ in rows
        if not any(name == base + shadow for base in fts for shadow in _FTS_SHADOWS)
    }


def _hangs_from(database: sqlite3.Connection, table: str, parent: str) -> bool:
    chain, reached = [table], {table}
    while chain:
        child = chain.pop()
        for row in database.execute(f'PRAGMA foreign_key_list("{child}")'):
            if row[6] == "CASCADE" and row[2] not in reached:
                reached.add(row[2])
                chain.append(row[2])
    if parent in reached:
        return True
    triggers = database.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (parent,)
    ).fetchall()
    if any(" DELETE ON " in (sql or "").upper() and table in (sql or "") for (sql,) in triggers):
        return True
    for intermediate in _cascading_children(database, parent):
        intermediate_triggers = database.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (intermediate,)
        ).fetchall()
        if any(
            " DELETE ON " in (sql or "").upper() and table in (sql or "")
            for (sql,) in intermediate_triggers
        ):
            return True
    return False


def _cascading_children(database: sqlite3.Connection, root: str) -> set[str]:
    children: set[str] = set()
    for (name,) in database.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ):
        for row in database.execute(f'PRAGMA foreign_key_list("{name}")'):
            if row[6] == "CASCADE" and row[2] == root:
                children.add(name)
    return children


def _check_finished_work_columns(database: sqlite3.Connection) -> list[str]:
    named: set[str] = set()
    tables = [
        row[0]
        for row in database.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
            " AND name NOT LIKE 'sqlite_%'"
            " AND name NOT LIKE '%!_fts%' ESCAPE '!'"
        )
    ]
    for table in tables:
        pointing = {
            fk[3]
            for fk in database.execute(f'PRAGMA foreign_key_list("{table}")')
            if fk[2] in ("sessions", "tasks", "runs")
        }
        for column in database.execute(f'PRAGMA table_info("{table}")'):
            col_name = column[1]
            if col_name in pointing or col_name.endswith(("session_id", "task_id", "run_id")):
                named.add(f"{table}.{col_name}")

    keeps = {f"{holder.table}.{holder.column}" for holder in finished_work.KEEPS_IT}
    declared = keeps | finished_work.GOES_WITH_IT
    return [
        *(
            f"atlas/store/finished_work.py: column `{overlap}` is in both KEEPS_IT and"
            " GOES_WITH_IT; keep it in only one"
            for overlap in sorted(keeps & finished_work.GOES_WITH_IT)
        ),
        *(
            f"atlas/store/finished_work.py: column `{missing}` references a session, task, or run"
            " without a finished-work declaration; add it to KEEPS_IT or GOES_WITH_IT"
            for missing in sorted(named - declared)
        ),
        *(
            f"atlas/store/finished_work.py: stale column `{stale}` is no longer in the schema;"
            " remove it"
            for stale in sorted(declared - named)
        ),
    ]


def _check_fates(database: sqlite3.Connection, fates: Mapping[str, Fate]) -> list[str]:
    problems: list[str] = []
    declared_steps = {each.name for each in DECLARED if isinstance(each, Step)} | {THE_SESSIONS}
    for table, fate in sorted(fates.items()):
        if isinstance(fate, Forgotten | Thinned | Scrubbed) and fate.by not in declared_steps:
            problems.append(
                f"atlas/store/forget_everything_tables.py: table `{table}` names undeclared"
                f" Forget step `{fate.by}`"
            )
        if isinstance(fate, GoesWith) and not _hangs_from(database, table, fate.parent):
            problems.append(
                f"atlas/store/forget_everything_tables.py: table `{table}` declares"
                f" GoesWith({fate.parent!r}) but has no CASCADE foreign key or DELETE trigger"
                f" from `{fate.parent}`"
            )
    return problems


def _check_expiry_cascades(
    database: sqlite3.Connection,
    retention: Mapping[str, RetentionKind],
    schema: set[str],
) -> list[str]:
    problems: list[str] = []
    for table, kind in sorted(retention.items()):
        if table not in schema:
            continue
        if kind == "expires_with_task" and not _hangs_from(database, table, "tasks"):
            problems.append(
                f"atlas/store/profile_data_registry.py: table `{table}` is marked"
                " `expires_with_task` but does not cascade or trigger-delete from `tasks`"
            )
        if (
            kind == "expires_with_session"
            and table not in ("sessions", "message_files")
            and not _hangs_from(database, table, "sessions")
            and not _hangs_from(database, table, "message_files")
        ):
            problems.append(
                f"atlas/store/profile_data_registry.py: table `{table}` is marked"
                " `expires_with_session` but does not cascade from `sessions` or `message_files`"
            )
    return problems


def verify_tables(
    database: sqlite3.Connection,
    *,
    retention: Mapping[str, RetentionKind] = TABLE_RETENTION,
    fates: Mapping[str, Fate] = TABLES,
) -> list[str]:
    """Verify every migrated SQLite table has both a Forget fate and a retention policy."""
    schema = _schema_tables(database)
    return [
        *(
            f"atlas/store/forget_everything_tables.py: unregistered table `{table}`;"
            " declare its Forget everything fate in TABLES"
            for table in sorted(schema - set(fates))
        ),
        *(
            f"atlas/store/forget_everything_tables.py: stale table `{table}` is no longer in the"
            " migrated schema; remove it from TABLES"
            for table in sorted(set(fates) - schema)
        ),
        *(
            f"atlas/store/profile_data_registry.py: unregistered table `{table}`;"
            " declare its RetentionKind in TABLE_RETENTION"
            for table in sorted(schema - set(retention))
        ),
        *(
            f"atlas/store/profile_data_registry.py: stale table `{table}` is no longer in the"
            " migrated schema; remove it from TABLE_RETENTION"
            for table in sorted(set(retention) - schema)
        ),
        *_check_fates(database, {t: f for t, f in fates.items() if t in schema}),
        *_check_expiry_cascades(database, retention, schema),
        *_check_finished_work_columns(database),
    ]


def _str_literal(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _is_memories_base(node: ast.AST) -> bool:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _str_literal(node.right) == "memories"
    if isinstance(node, ast.Call):
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        return name == "memories_dir"
    if isinstance(node, ast.Name) and node.id == "memories":
        return True
    return isinstance(node, ast.Attribute) and node.attr == "memories"


def _is_memory_file_helper_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
    return name in _MEMORY_FILE_HELPERS


def _call_artifact(node: ast.Call, fn_name: str) -> str | None:
    if not isinstance(node.func, ast.Attribute) or not node.args:
        return None
    if node.func.attr == "joinpath" and _is_memories_base(node.func.value):
        return _str_literal(node.args[0])
    if (
        node.func.attr == "with_name"
        and not fn_name.endswith("_lock")
        and _is_memory_file_helper_call(node.func.value)
    ):
        return _str_literal(node.args[0])
    return None


def _artifacts_in_source(source: str) -> list[tuple[str, int]]:
    """Every literal artifact name constructed under `memories/` in a Python source file."""
    found: list[tuple[str, int]] = []

    def walk(node: ast.AST, fn_name: str) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            fn_name = node.name
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            right = _str_literal(node.right)
            if right is not None and _is_memories_base(node.left):
                found.append((right, node.lineno))
        elif isinstance(node, ast.Call) and (target := _call_artifact(node, fn_name)) is not None:
            found.append((target, node.lineno))
        for child in ast.iter_child_nodes(node):
            walk(child, fn_name)

    walk(ast.parse(source), "")
    return found


def _discovered_memory_artifacts(root: Path) -> dict[str, list[tuple[str, int]]]:
    atlas_dir = root / "atlas"
    if not atlas_dir.is_dir():
        return {}
    discovered: dict[str, list[tuple[str, int]]] = {}
    for path in sorted(atlas_dir.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if rel == "atlas/store/profile_data_registry.py":
            continue
        source = path.read_text(encoding="utf-8", errors="ignore")
        if "memories" not in source and "with_name" not in source:
            continue
        try:
            hits = _artifacts_in_source(source)
        except SyntaxError:
            continue
        for name, lineno in hits:
            discovered.setdefault(name.rstrip("/"), []).append((rel, lineno))
    return discovered


def verify_memory_artifacts(
    root: Path,
    *,
    registry: Mapping[str, MemoryArtifact] = MEMORY_ARTIFACTS,
) -> list[str]:
    """Verify every `memories/*` artifact referenced under `root/atlas/` is registered."""
    discovered = _discovered_memory_artifacts(root)
    registered_by_norm = {key.rstrip("/"): key for key in registry}
    return [
        *(
            f"{discovered[norm_name][0][0]}:{discovered[norm_name][0][1]}:"
            f" unregistered `memories/{norm_name}` artifact;"
            " add it to MEMORY_ARTIFACTS in atlas/store/profile_data_registry.py and wire its"
            " Forget everything cleanup"
            for norm_name in sorted(set(discovered) - set(registered_by_norm))
        ),
        *(
            f"atlas/store/profile_data_registry.py: stale MEMORY_ARTIFACTS entry"
            f" `{registered_by_norm[norm_name]}` is no longer referenced under atlas/; remove it"
            for norm_name in sorted(set(registered_by_norm) - set(discovered))
        ),
        *(
            f"atlas/store/profile_data_registry.py: MEMORY_ARTIFACTS[{key!r}] names missing"
            f" owner_module `{artifact.owner_module}`"
            for key, artifact in sorted(registry.items())
            if importlib.util.find_spec(artifact.owner_module) is None
        ),
    ]
