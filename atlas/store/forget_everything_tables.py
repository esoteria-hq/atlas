"""What each table in the migrated schema holds of the user's words, and what Forget everything does
with it (`forgetting.Fate`): forgotten by a step, thinned, scrubbed to a marker, gone with the row
it hangs from, kept (and why) or holding no one's words (and why). An FTS5 table's shadow tables
follow it. A migration that adds a table adds it here, or `tests/store/test_forget_everything_
tables.py` fails; a step it names is one `forget_everything.DECLARED` holds."""

from atlas.store.forgetting import (
    THE_SESSIONS,
    Fate,
    Forgotten,
    GoesWith,
    Kept,
    NoWords,
    Scrubbed,
    Thinned,
)


def _all(fate: Fate, *tables: str) -> dict[str, Fate]:
    return dict.fromkeys(tables, fate)


_ROUTINES = Kept(
    "the user's routines and their history, which they delete themselves; a finished run's "
    "transcript goes (finished routine runs)"
)
_MEETINGS = Kept("meetings, their recordings and write-ups, and briefs: the user's own")
_FILES = Kept("the user's files, documents and pages, which they delete themselves")
_CAMPAIGNS = Kept(
    "the user's campaigns, what they sent and the replies, which they stop themselves "
    "(.scratch/forget-everything/spec.md, Decisions for the user)"
)
_LISTS = Kept("the user's prospect and company lists, which they delete themselves")
_SETTINGS = Kept("the user's settings and rules, which they change themselves")
_CONNECTIONS = Kept("the user's connections, computers and own addresses")
_CREDENTIALS = Kept("sealed sign-ins, secrets and passkeys: credentials, not what Atlas learned")
_MONEY = Kept(
    "the Atlas balance's money and what it paid for, so nothing is charged twice "
    "(docs/adr/2026-10-31-forget-everything-takes-atlass-wake-ups.md)"
)
_WHAT_ATLAS_DID = Kept(
    "receipts of what Atlas changed in the user's apps, on What Atlas did, so none is replayed "
    "(.scratch/forget-everything/spec.md, Decisions for the user)"
)
_FIRST_DISCOVERY = Kept(
    "how far first discovery got, so it doesn't read the same mail again "
    "(docs/adr/2026-10-31-forget-everything-takes-atlass-wake-ups.md)"
)
_IDS = NoWords("ids, times, counts, cursors and states")
_SESSION = GoesWith("sessions")

TABLES: dict[str, Fate] = {
    # The user's sessions and Atlas's own runs' sessions go; what hangs from them goes with them.
    # A session kept keeps its work area, who chose it and its starter (`area`, `area_from`,
    # `starter`): names, not words.
    "sessions": Thinned(
        THE_SESSIONS,
        keeps="a brief's, a routine run's and other work's that stays, its prompt built again",
    ),
    "message_files": Thinned(
        THE_SESSIONS, keeps="a kept session's files: a session's Delete takes its own"
    ),
    "message_file_transcripts": GoesWith("message_files"),
    "chat_messages_fts": GoesWith("messages"),
    "messages_fts": GoesWith("messages"),
    "status_cards": GoesWith("execution_cards"),
    # Why a card of Atlas's own work is useful only until a moment, with its card.
    "card_useful_until": GoesWith("execution_cards"),
    "spoken_approval_confirms": GoesWith("approvals"),
    "spoken_approval_counts": NoWords("confirmed spoken approvals per kind, which never reset"),
    # What the user looked at on their Mac, and its index.
    "glances": Forgotten("glances"),
    "glances_fts": GoesWith("glances"),
    # The jobs' Glance marks stay because a Glance's `seq` is never reused.
    "memory_upkeep_glances": NoWords("how far the memory upkeep read the Glances, a `seq`"),
    "rolodex_glances_read": NoWords("how far the Rolodex reading read the Glances, a `seq`"),
    # Atlas's own finished work that expired: what outlives its session.
    "expired_sessions": NoWords("an expired session's id and what started it"),
    "tried_models": NoWords("which providers' models ran Save's try, by the provider's name"),
    "expired_routine_runs": Kept(
        "how an expired routine run of Atlas's own work ended, which What Atlas did reads, as "
        "routines and their history are kept"
    ),
    **_all(
        _SESSION,
        "action_reviews",
        "allowed_recipient_choices",
        "approval_attention",
        "approval_decisions",
        # A card's own work area (`area`) is a name, not words: it goes with the card.
        "approvals",
        "auto_review_blocks",
        "background_commands",
        "campaign_tasks",
        "coding_job_repositories",
        "coding_job_watches",
        "coding_jobs",
        "card_cancellations",
        "card_estimates",
        "card_expiries",
        "card_quiet",
        "card_redrafts",
        "card_urgency",
        "chat_question_answers",
        "chat_questions",
        "checked_tries",
        "closing_word_jobs",
        "compaction_attempts",
        "compaction_coverage",
        "computer_admissions",
        "connect_cards",
        "connector_result_sources",
        "draft_rule_choices",
        "execution_answers",
        "execution_attention",
        "execution_cards",
        "execution_followups",
        "execution_input_files",
        "failed_card_dismissals",
        "info_card_ids",
        "login_cards",
        "mcp_app_cards",
        "message_notes",
        "model_request_estimates",
        "notepad_pages",
        "notepad_reads",
        "offers",
        "passkey_challenges",
        "question_attention",
        "reconnect_waits",
        "requested_actions",
        "research_runs",
        "researches",
        "returned_cards",
        "review_first_tasks",
        "review_source_guards",
        "reviewed_calls",
        "routine_cards",
        "routine_findings",
        "routine_retries",
        "saved_login_rows",
        "screen_endings",
        "screen_hand_overs",
        "secure_forms",
        "sends_not_made_again",
        "sent_messages",
        "stuck_cards",
        "task_authority",
        "task_checkpoint_attempts",
        "task_checkpoints",
        "task_fences",
        "task_notifications",
        "task_progress",
        "task_projects",
        "task_resumes",
        "task_retries",
        "task_retry_starts",
        "task_source_origins",
        "task_source_snapshots",
        "task_sources",
        "task_step_receipts",
        "task_todos",
        "tasks",
        "thread_touches",
        "video_answers",
        "voice_memo_audio",
    ),
    # What a finished routine run read and saved (its session, task and card stay).
    "messages": Thinned(
        "finished routine runs",
        keeps="a kept session's, but a finished routine run's: a session's Delete takes its own",
    ),
    "task_steps": Thinned(
        "finished routine runs",
        keeps="a kept session's, but a finished routine run's: a session's Delete takes its own",
    ),
    "routine_run_starts": Scrubbed(
        "finished routine runs", keeps="why a run started, in Atlas's words; a run yet to begin"
    ),
    "routine_run_changes": Scrubbed(
        "finished routine runs", keeps="each change's occurrence, so it never joins twice"
    ),
    # Routine memory and staged progress.
    "routine_memory": Scrubbed("routine memory", keeps="each routine's scope"),
    "routine_progress": Forgotten("routine memory"),
    # Page asks, the user's words beside Atlas's work, who was passed over.
    "page_asks": Forgotten("page asks"),
    "write_up_verdicts": Forgotten("the user's words beside Atlas's work"),
    "brief_notes": Forgotten("the user's words beside Atlas's work"),
    "trail_seen": Forgotten("the user's words beside Atlas's work"),
    "card_worth": Thinned(
        "the user's words beside Atlas's work",
        keeps="Atlas's figure on a card that stays (each card's worth)",
    ),
    "passed_over": Forgotten("passed over"),
    # The requests the desktop sent under a request key, which never run twice.
    "answered_requests": Scrubbed(
        "answered requests",
        keeps="each key, its method and how it ended, so a request sent before is never run "
        "again: sent once more it answers that it was answered before Forget everything",
    ),
    # Rounds, first discovery, the Coordinator.
    "rounds": Scrubbed("round notes", keeps="each round, so no slot that ran is replayed"),
    "discovery_findings": Scrubbed(
        "first discovery's quotes", keeps="each finding's identity, so none is brought twice"
    ),
    "coordinator_reports": Scrubbed(
        "Coordinator reasons", keeps="decisions, questions, answers and what active work needs"
    ),
    # Open items and the observations behind them.
    **_all(
        Forgotten("open items"),
        "open_items",
        "open_item_history",
        "open_item_checks",
        "open_item_routines",
        "open_item_coverage",
        "open_item_reconciliations",
        "open_item_notes",
        "open_item_touches",
        "failed_yeses",
    ),
    "proactive_observations": Thinned(
        "observations",
        keeps="a meeting's, kept with its write-up, and one a first discovery batch names",
    ),
    "ambient_decisions": GoesWith("proactive_observations"),
    "app_items": GoesWith("proactive_observations"),
    "observation_owners": GoesWith("proactive_observations"),
    "page_suggestions": Forgotten("page suggestions"),
    "day_starters": Forgotten("day starters"),
    "guest_week": _IDS,
    "guest_asks": _IDS,
    "feedback": Kept(
        "what the user told Esoteria in Tell us, which the builder copied to Esoteria within a"
        " minute: words for Esoteria, not what Atlas learned"
    ),
    "suggestion_events": Forgotten("suggestions shown and picked"),
    "takes": Forgotten("Dictate takes"),
    # What a forgotten session asked for, which names it without a foreign key.
    "secret_requests": Thinned(
        "secret requests", keeps="a kept session's: the value never reaches this table"
    ),
    "demonstrations": Scrubbed(
        "demonstrations",
        keeps="a kept session's whole; a gone one's id, state and task, so its recording on the "
        "cloud computer is still deleted",
    ),
    "card_dismissals": Thinned(
        "dismissed cards", keeps="a dismissal of a card that stays, on What Atlas did"
    ),
    "routine_proposals": Forgotten("routine proposals"),
    "linear_event_receipts": Scrubbed(
        "handled Linear deliveries",
        keeps="each delivery's hash, so a replay is refused; one still to handle, whole",
    ),
    "github_event_receipts": Scrubbed(
        "GitHub deliveries",
        keeps="each delivery's id, so a replay is refused; news not yet told, whole",
    ),
    "messaging_events": Scrubbed(
        "messaging texts",
        keeps="each text's ids, addresses and delivery status, so a replayed webhook is refused",
    ),
    # The Rolodex, and the old Rolodex's and wiki's tables (`rolodex_carry_over.OLD_TABLES`).
    **_all(
        Forgotten("Rolodex"),
        "rolodex_forgotten",
        "rolodex_items",
        "rolodex_item_people",
        "rolodex_envelope_reads",
        "rolodex_to_read",
        "rolodex_threads_read",
        "rolodex_readings",
        "rolodex_source_fills",
        "rolodex_notes",
        "people",
        "handles",
        "labels",
        "merges",
        "companies",
        "company_domains",
        "deals",
        "deal_people",
        "touches",
        "touch_people",
        "facts",
        "commitments",
        "commitment_changes",
        "promise_source_retries",
        "crm_links",
        "crm_texts",
        "read_positions",
        "reach_set_aside",
        "ai_reads",
        "ai_read_parts",
        "rolodex_search",
        "rolodex_source_parts",
        "rolodex_unclear",
        "linkedin_files",
        "knowledge_saves",
        "knowledge_people",
        "knowledge_changes",
        "knowledge_sources",
        "knowledge_source_heads",
        "knowledge_wiki_sources",
        "llm_wiki_files",
        "llm_wiki_lines",
        "llm_wiki_log",
        "llm_wiki_merges",
        "llm_wiki_names",
        "llm_wiki_pages",
        "llm_wiki_reading",
        "llm_wiki_progress",
        "llm_wiki_consolidated_lines",
        "llm_wiki_contacts",
        "llm_wiki_contact_parts",
        "llm_wiki_matches",
        "llm_wiki_reach_aside",
        "llm_wiki_checks",
        "llm_wiki_unclear",
        "llm_wiki_search",
        "rolodex_changes",
    ),
    # Each card's worth research: the words its findings quoted and what it read.
    **_all(
        Scrubbed(
            "card's worth research",
            keeps="sources, figures, kinds, goals, reasoning and the ledger's money",
        ),
        "financial_cards",
        "financial_outcomes",
        "financial_assessments",
        "financial_overrides",
        "financial_ledger",
        "financial_evidence",
    ),
    **_all(_IDS, "financial_changes", "financial_dependencies", "financial_timing"),
    # Traces, and the upkeep's progress.
    **_all(
        Forgotten("Traces"),
        "runs",
        "run_marks",
        "run_texts",
        "trace_calls",
        "trace_call_texts",
        "trace_tool_calls",
        "trace_texts",
        "trace_copies",
        "trace_experiments",
        "desktop_beats",
    ),
    "trace_outbox": NoWords("the Traces whose copies in Langfuse are still to delete, by id"),
    "memory_upkeep_read": Forgotten("memory upkeep"),
    # Unread since the memory upkeep and the skill review became jobs, dropped once no kept release
    # reads them (.scratch/upkeep-job-rows/spec.md).
    **_all(
        NoWords("an old last check's time, unread since its job took over"),
        "memory_upkeep_checks",
        "skill_review_checks",
    ),
    # Kept: the user's own work, settings and money.
    **_all(
        _ROUTINES,
        "routines",
        "github_routine_ends",
        "routine_automation",
        "routine_controls",
        "routine_folders",
        "routine_origins",
        "routine_projects",
        "routine_rewrites",
        "routine_runs",
        "routine_stopped_by_its_run",
        "routine_stuck",
    ),
    **_all(
        _MEETINGS,
        "meetings",
        "recordings",
        "brief_transcript_events",
        "briefs",
        "write_up_parts",
        "meeting_promises",
    ),
    **_all(
        _FILES,
        "published_files",
        "sent_files",
        "file_shares",
        "docs",
        "doc_versions",
        "canvases",
        "canvas_images",
        "canvas_refreshes",
        "canvas_source_values",
        "canvas_versions",
        "document_checks",
        "document_reads",
        "document_sources",
        "document_summaries",
        "drive_files",
        "drive_file_problems",
        "made_files",
    ),
    **_all(
        _CAMPAIGNS,
        "campaigns",
        "campaign_bounced_addresses",
        "campaign_controls",
        "campaign_crm_contacts",
        "campaign_crm_events",
        "campaign_events",
        "campaign_logging_retries",
        "campaign_messages",
        "campaign_operation_cards",
        "campaign_operations",
        "campaign_provider_history",
        "campaign_providers",
        "campaign_reply_work",
        "campaign_revisions",
        "campaign_work",
        "made_campaigns",
    ),
    **_all(_LISTS, "prospect_lists", "prospect_rows", "company_lists", "company_rows"),
    **_all(
        _SETTINGS,
        "allowed_recipients",
        "auto_review_rules",
        "brief_meetings",
        "coding_agent_choices",
        "connector_instructions",
        "github_repositories",
        "mac_app_grants",
        "mac_execution",
        "permission_levels",
        "projects",
        "routine_suggestions",
        "text_sends_without_asking",
        "write_up_crm",
    ),
    **_all(
        _CONNECTIONS,
        "connections",
        "custom_mcp",
        "devices",
        "github_event_routes",
        "rep_aliases",
    ),
    **_all(
        _CREDENTIALS,
        "cloud_secrets",
        "model_subscription",
        "own_model_key",
        "passkeys",
        "vault_entries",
        "vault_key",
        "vault_new_passwords",
    ),
    **_all(
        _MONEY,
        "atlas_balance_entries",
        "atlas_data_results",
        "atlas_lookup_pauses",
        "atlas_mailbox_notices",
        "atlas_mailbox_orders",
        "atlas_mailbox_renewals",
        "atlas_mailboxes",
        "call_allowances",
        "research_charges",
        "sales_quote_lookups",
        "stackless_campaign_quotes",
        "usage",
    ),
    **_all(
        _WHAT_ATLAS_DID,
        "saved_drafts",
        "calendar_creates",
        "connector_write_intents",
        "github_work",
    ),
    **_all(
        _FIRST_DISCOVERY,
        "first_discovery",
        "discovery_accounts",
        "discovery_account_identities",
        "discovery_batches",
        "discovery_threads",
    ),
    "model_plan": Kept(
        "which Plan the gateway named for this profile, not what Atlas learned: it names it again "
        "on its next request"
    ),
    "left_out_people": Kept("who is Left out, so Atlas never writes to them"),
    "sign_in_name": Kept(
        "the name of the Account the user signs in to Atlas with, not what Atlas learned: the "
        "gateway names it again on its next request"
    ),
    "frozen_texts": Kept(
        "what a kept session resends; Agent.rebuild_prompts builds each again from what is left, "
        "and drops one no session resends"
    ),
    "task_folders": Kept(
        "the cloud computer's home folders, named once "
        "(.scratch/forget-everything/spec.md, Decisions for the user)"
    ),
    # None of the user's words.
    **_all(
        _IDS,
        "admin_links",
        "applied_migrations",
        "atlas_folders",
        "auto_review_switch",
        "brief_slots",
        "business_resource_watches",
        "card_seen",
        "computer_cost_checkpoint",
        "custom_webhook_receipts",
        "declared_resource_watches",
        "device_action_receipts",
        "device_source_bootstraps",
        "device_source_watches",
        "event_numbers",
        "gaps",
        "google_calendar_wakes",
        "google_callback_receipts",
        "graph_calendar_wakes",
        "home_move_ins",
        "job_runs",
        "jobs",
        "last_looked",
        "model_problem",
        "notices_taken",
        "open_items_cleanup",
        "opportunity_declines",
        "round_slots",
        "routine_fixed",
        "routine_schedule_dispatches",
        "session_projects",
        "source_account_reviews",
        "source_bootstraps",
        "source_observation_clock",
        "source_observation_watermarks",
        "source_positions",
        "source_wakes",
        "stopped_checks",
        "task_cleanup",
        "task_revocation_tries",
        "task_revocations",
        "watched_stuck_cards",
        "website_clocks",
        "youtube_key_projects",
        "youtube_quota_requests",
    ),
    "device_folder_items": NoWords(
        "a watched folder's files by bounded identity and fingerprint, never their names or text"
    ),
    "mcp_app_pages": NoWords("a vendor's app page, as its server serves it"),
    "public_feeds": NoWords("public pages Atlas watches"),
    "web_monitors": Kept(
        "which Perplexity monitor each kept routine's web watch drives, by ids and a hash of the "
        "watch, so its runs reuse it rather than leaving one behind"
    ),
    "coding_job_tokens": NoWords("a coding job's token digests, its job and task ids and times"),
    "owed_mac_coding_stops": NoWords(
        "a Stop owed to a coding job on the user's Mac: ids and a time"
    ),
    "mac_pull_request_reads": NoWords(
        "when a Mac coding job's pull request was read: its address, times and state"
    ),
    "rejected_notices": NoWords("a refused notice's provider, route and reason, never its content"),
}
