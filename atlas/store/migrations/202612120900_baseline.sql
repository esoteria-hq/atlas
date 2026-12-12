-- Squashed baseline schema for Atlas (replaces 586 pre-launch migrations and drops 66 retired tables).

CREATE TABLE action_reviews (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    authority TEXT NOT NULL
);

CREATE TABLE admin_links (
    token_sha256 TEXT PRIMARY KEY,
    -- The provider the admin connects, as the connections table names it.
    provider TEXT NOT NULL,
    -- Where the provider sends the admin's browser back: the gateway's sign-in return.
    return_address TEXT NOT NULL,
    made_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    -- When a sign-in it started connected; NULL until then.
    used_at REAL
);

CREATE TABLE allowed_recipient_choices (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    handle TEXT NOT NULL,
    name TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('on_send', 'added', 'not_sent')),
    chosen_at REAL NOT NULL
);

CREATE TABLE allowed_recipients (
    -- The person's phone number or email, as the text card's one-to-one sends to them.
    handle TEXT PRIMARY KEY,
    -- Their name, as the card named the conversation.
    name TEXT NOT NULL,
    -- The text card whose Always allow added them.
    card_id TEXT,
    allowed_at REAL NOT NULL
);

CREATE TABLE ambient_decisions (
    observation_id TEXT PRIMARY KEY REFERENCES proactive_observations(id) ON DELETE CASCADE,
    decided_at REAL NOT NULL,
    woke INTEGER NOT NULL CHECK(woke IN (0,1)),
    scores_json TEXT,
    item_id TEXT,
    model TEXT NOT NULL DEFAULT ''
);

CREATE TABLE answered_requests (
    request_key TEXT PRIMARY KEY,
    method TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    outcome TEXT CHECK (outcome IN ('done', 'refused')),
    accepted_at REAL NOT NULL
);

CREATE TABLE app_items (
    observation_id TEXT PRIMARY KEY REFERENCES proactive_observations(id) ON DELETE CASCADE,
    app TEXT NOT NULL,
    title TEXT NOT NULL,
    state TEXT,
    people_json TEXT NOT NULL DEFAULT '[]',
    link TEXT
, ref TEXT);

CREATE TABLE approval_attention (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    until_at REAL NOT NULL
);

CREATE TABLE approval_decisions (
    id TEXT PRIMARY KEY,
    card_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE CASCADE,
    request TEXT NOT NULL,
    accepted_at REAL NOT NULL
, problem TEXT);

CREATE TABLE "approvals" (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    connection_id TEXT,
    account TEXT NOT NULL,
    kind TEXT NOT NULL
        CHECK (
            kind IN ('email.send', 'calendar.change', 'google.request', 'microsoft.request',
                     'slack.send', 'notes.append', 'imessage.send', 'crm.change', 'browser.send',
                     'credits.spend', 'instantly.send', 'app.launch', 'finance.write',
                     'finance.buy', 'tool.action', 'rule.change',
                     'auto_review.action', 'mac_app.use', 'screen_control.lease', 'skill.save',
                     'lessons.offer')
        ),
    payload TEXT NOT NULL,
    proposed_payload TEXT,
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'dismissed', 'sending', 'sent', 'failed', 'unknown')),
    problem TEXT,
    result_id TEXT,
    result_link TEXT,
    created_at REAL NOT NULL,
    decided_at REAL,
    reported_at REAL,
    reported_in INTEGER,
    picture TEXT,
    outcome TEXT,
    decided_by TEXT CHECK (decided_by IN ('pressed', 'spoken', 'typed')),
    revised_from TEXT,
    heading TEXT,
    content_revision INTEGER NOT NULL DEFAULT 1,
    state_revision INTEGER NOT NULL DEFAULT 1,
    decided_lit TEXT CHECK (decided_lit IN ('arrival', 'opened', 'drafted')),
    proposed_run_id TEXT REFERENCES runs(id) ON DELETE SET NULL,
    area TEXT CHECK (area IN ('make', 'sales', 'marketing', 'finance', 'operations'))
);

CREATE TABLE atlas_folders (
    provider TEXT NOT NULL,
    account TEXT NOT NULL,
    folder_id TEXT NOT NULL,
    PRIMARY KEY (provider, account)
);

CREATE TABLE attention_offers (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL UNIQUE,
    topic_key TEXT NOT NULL,
    topic_label TEXT NOT NULL DEFAULT '',
    offered_at REAL NOT NULL,
    outcome TEXT NOT NULL DEFAULT 'unanswered'
        CHECK (outcome IN ('unanswered', 'acted', 'declined')),
    resolved_at REAL,
    reason TEXT NOT NULL DEFAULT '',
    cooldown_cleared_at REAL
);

CREATE TABLE attention_suppressed_topics (
    topic_key TEXT PRIMARY KEY,
    topic_label TEXT NOT NULL DEFAULT '',
    declined_at REAL NOT NULL,
    source_task_id TEXT,
    reopened_at REAL
);

CREATE TABLE auto_review_blocks (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    -- The task whose call it blocked; a retry asking for approval matches only within it.
    task_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    -- The call's own arguments as canonical JSON (sorted keys, no card wording or retry fields).
    arguments TEXT NOT NULL,
    reason TEXT NOT NULL,
    -- The sentence Always allow saves; NULL when there is none (an Ask first rule decided it, or
    -- the review failed).
    proposed_allow_rule TEXT,
    -- What the reviewer answered, as JSON; {"decision": "REVIEW_FAILED", ...} when it gave none.
    verdict TEXT NOT NULL,
    review_failed INTEGER NOT NULL CHECK (review_failed IN (0, 1)),
    -- The review's entry among the run's traced tool calls, and that run.
    review_id TEXT NOT NULL,
    run_id TEXT,
    -- The Auto Review card a retry (or the failed review) made; NULL while there is none.
    card_id TEXT REFERENCES approvals (id) ON DELETE SET NULL,
    decision TEXT CHECK (decision IN ('allowed_once', 'always_allowed', 'denied')),
    decided_at REAL,
    -- The session's last message when the user denied it: the denial holds until a later message
    -- of theirs.
    heard_through INTEGER,
    created_at REAL NOT NULL
, allowance_used_at REAL, account TEXT, effect TEXT, site TEXT);

CREATE TABLE "auto_review_rules" (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('allow_automatically', 'ask_first')),
    -- Where the user saved it: typed in Settings, Always allow on a card, an "Add rule?" card, or
    -- a draft card's menu.
    source TEXT NOT NULL CHECK (source IN ('settings', 'card', 'chat', 'draft_card')),
    created_at REAL NOT NULL
, text_source TEXT
    CHECK (text_source IN ('USER_TYPED', 'SERVER_PROPOSAL', 'RECIPIENTS_RULE', 'CHAT_REQUEST')), conversation TEXT);

CREATE TABLE background_commands (
    command_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    command TEXT NOT NULL,
    watch TEXT,
    -- Past this, a command still unread is taken as ended with an unknown outcome.
    give_up_at REAL NOT NULL,
    watched TEXT,
    watched_told INTEGER NOT NULL DEFAULT 0,
    -- The saved receipt it ended with (JSON), once read.
    outcome TEXT,
    outcome_told INTEGER NOT NULL DEFAULT 0,
    -- The user's Stop: nothing more is read or told.
    dropped INTEGER NOT NULL DEFAULT 0,
    started_at REAL NOT NULL
);

CREATE TABLE background_model_key (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    sealed BLOB NOT NULL,
    saved_at REAL NOT NULL,
    refused_at REAL,
    refused_said TEXT,
    address TEXT,
    window_tokens INTEGER,
    acts INTEGER,
    sees INTEGER
);

CREATE TABLE brief_meetings (
    brief TEXT PRIMARY KEY CHECK (brief IN ('pre', 'post')),
    meetings TEXT NOT NULL CHECK (meetings IN ('all', 'external')),
    at REAL NOT NULL
);

CREATE TABLE brief_notes (
    id TEXT PRIMARY KEY,
    brief TEXT NOT NULL CHECK (brief IN ('morning', 'pre', 'post')),
    text TEXT NOT NULL,
    at REAL NOT NULL,
    -- The chat the user asked in; null once the user corrected it on What Atlas knows.
    session_id TEXT,
    said TEXT NOT NULL CHECK (said IN ('chat', 'corrected'))
);

CREATE TABLE brief_slots (
    occurrence TEXT PRIMARY KEY,
    slot TEXT NOT NULL
);

CREATE TABLE brief_transcript_events (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    payload TEXT NOT NULL,
    handled INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE briefs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('morning','pre','post')),
    occurrence TEXT NOT NULL,
    meeting_id TEXT REFERENCES meetings(id) ON DELETE CASCADE,
    starts_at TEXT,
    for_date TEXT NOT NULL,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    skill_id TEXT NOT NULL,
    skill_version TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    transcript_json TEXT,
    read_at REAL,
    stale INTEGER NOT NULL DEFAULT 0, replaces TEXT REFERENCES briefs (id) ON DELETE SET NULL, refused INTEGER NOT NULL DEFAULT 0 CHECK (refused IN (0, 1)), source_recording_id TEXT, transcript_superseded INTEGER NOT NULL DEFAULT 0, meeting_title TEXT,
    UNIQUE(kind, occurrence)
);

CREATE TABLE calendar_creates (
    request_id TEXT PRIMARY KEY,
    connection_id TEXT NOT NULL,
    params TEXT NOT NULL,
    event_id TEXT
, created_at REAL);

CREATE TABLE call_allowances (
    id TEXT PRIMARY KEY,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    amount REAL NOT NULL CHECK(amount>=0),
    status TEXT NOT NULL CHECK(status IN ('reserved','billed','uncertain')),
    created_at REAL NOT NULL,
    actual_usd REAL,
    settled_at REAL
, kind TEXT NOT NULL DEFAULT 'model');

CREATE TABLE campaign_bounced_addresses (
    email TEXT PRIMARY KEY,
    event_id TEXT NOT NULL REFERENCES campaign_events(id),
    observed_at REAL NOT NULL
);

CREATE TABLE campaign_controls (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id),
    revision INTEGER NOT NULL,
    connection_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('started','completed','failed','uncertain')),
    result_json TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY(campaign_id,revision)
);

CREATE TABLE campaign_crm_contacts (
    crm_account_key TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    email TEXT NOT NULL,
    operation_id TEXT NOT NULL REFERENCES campaign_operations(id),
    PRIMARY KEY(crm_account_key,email)
);

CREATE TABLE campaign_crm_events (
    event_id TEXT NOT NULL REFERENCES campaign_events(id),
    crm_account_key TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    email TEXT NOT NULL,
    operation_id TEXT,
    status TEXT NOT NULL CHECK(status IN ('completed','failed','waiting','uncertain','started')),
    problem TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL,
    PRIMARY KEY(event_id,crm_account_key,email)
);

CREATE TABLE campaign_events (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    operation_id TEXT NOT NULL REFERENCES campaign_operations(id),
    connection_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('sent','reply','delivered','bounce','optout')),
    email TEXT NOT NULL,
    sequence_step_id TEXT NOT NULL,
    thread_id TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    observed_at REAL NOT NULL,
    evidence_json TEXT NOT NULL,
    UNIQUE(campaign_id,connection_id,external_id,kind)
);

CREATE TABLE campaign_logging_retries (
    failed_operation_id TEXT PRIMARY KEY REFERENCES campaign_operations(id),
    retry_operation_id TEXT NOT NULL UNIQUE REFERENCES campaign_operations(id),
    created_at REAL NOT NULL
);

CREATE TABLE campaign_messages (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    sequence_step_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    operation_id TEXT NOT NULL REFERENCES campaign_operations(id),
    connection_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY(campaign_id,email,sequence_step_id)
);

CREATE TABLE campaign_operation_cards (
    card_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL REFERENCES campaign_operations(id) ON DELETE CASCADE
);

CREATE TABLE campaign_operations (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    input_key TEXT NOT NULL,
    revision INTEGER NOT NULL,
    task_id TEXT NOT NULL,
    call_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    arguments_json TEXT NOT NULL,
    requirements_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('started','completed','failed','uncertain','waiting')),
    result_json TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL, purpose TEXT NOT NULL DEFAULT 'execution' CHECK(purpose IN ('execution','recordkeeping','control','correction')),
    UNIQUE(campaign_id,input_key)
);

CREATE TABLE campaign_provider_history (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id),
    connection_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    leads_json TEXT NOT NULL,
    sequence_json TEXT NOT NULL,
    PRIMARY KEY(campaign_id,connection_id,external_id,revision)
);

CREATE TABLE campaign_providers (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    external_id TEXT NOT NULL,
    preparation_operation_id TEXT NOT NULL REFERENCES campaign_operations(id),
    launch_operation_id TEXT REFERENCES campaign_operations(id),
    prepared_revision INTEGER NOT NULL,
    leads_json TEXT NOT NULL,
    sequence_json TEXT NOT NULL,
    snapshot_json TEXT,
    checked_at REAL,
    PRIMARY KEY(campaign_id,connection_id,external_id)
);

CREATE TABLE campaign_reply_work (
    event_id TEXT PRIMARY KEY REFERENCES campaign_events(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    quote TEXT NOT NULL,
    reason TEXT NOT NULL,
    draft_json TEXT,
    voice_key TEXT NOT NULL,
    task_id TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE campaign_revisions (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    plan_json TEXT NOT NULL,
    skills_json TEXT NOT NULL,
    direction_json TEXT NOT NULL,
    task_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY(campaign_id,revision)
);

CREATE TABLE campaign_tasks (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    PRIMARY KEY(campaign_id,task_id)
);

CREATE TABLE campaign_work (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL,
    requirement TEXT NOT NULL CHECK(requirement IN ('qualification','draft')),
    input_key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    task_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY(campaign_id,person_id,requirement,input_key)
);

CREATE TABLE campaigns (
    id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL CHECK(revision > 0),
    status TEXT NOT NULL CHECK(status IN ('draft','running','paused','stopped','completed')),
    origin_task_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE canvas_images (
    canvas_id TEXT NOT NULL REFERENCES canvases(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    media_type TEXT NOT NULL,
    content BLOB NOT NULL,
    digest TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (canvas_id, name)
);

CREATE TABLE canvas_live_consents (
    canvas_id TEXT PRIMARY KEY REFERENCES canvases(id) ON DELETE CASCADE,
    sources_digest TEXT NOT NULL,
    approved_at REAL NOT NULL
);

CREATE TABLE canvas_refreshes (
    canvas_id TEXT PRIMARY KEY REFERENCES canvases(id) ON DELETE CASCADE,
    at REAL NOT NULL
);

CREATE TABLE canvas_source_values (
    canvas_id TEXT NOT NULL REFERENCES canvases(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL,
    value TEXT NOT NULL,
    as_of REAL NOT NULL,
    error TEXT,
    -- The source's declaration the value was kept for (`canvas_sources.declaration`); a new
    -- version that changes it draws its snapshot until the source is read or set again.
    declared TEXT NOT NULL,
    PRIMARY KEY (canvas_id, source_id)
);

CREATE TABLE canvas_versions (
    canvas_id TEXT NOT NULL REFERENCES canvases(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    source TEXT NOT NULL,
    module TEXT NOT NULL,
    file_id TEXT NOT NULL UNIQUE REFERENCES published_files(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    PRIMARY KEY (canvas_id, version)
);

CREATE TABLE canvases (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    draft TEXT,
    draft_errors TEXT
, feedback TEXT, feedback_version INTEGER, feedback_at REAL);

CREATE TABLE card_cancellations (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    cancelled_at REAL NOT NULL
);

CREATE TABLE card_deal_changes (
    deal_id TEXT NOT NULL,
    change TEXT NOT NULL,
    said TEXT NOT NULL,
    PRIMARY KEY (deal_id, change)
);

CREATE TABLE card_dismissals (
    card_id TEXT PRIMARY KEY,
    card TEXT NOT NULL CHECK (card IN ('atlas', 'approval')),
    heading TEXT NOT NULL,
    dismissed_at REAL NOT NULL,
    -- The Atlas card whose Dismiss took this approval card with it; null when it was dismissed
    -- on its own.
    with_card TEXT
, withdrawn_reason TEXT, reason TEXT
    CHECK (reason IS NULL OR reason IN ('not_useful', 'already_handled', 'wrong_time', 'stop_bringing')));

CREATE TABLE card_estimates (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    currency TEXT NOT NULL,
    reason TEXT NOT NULL
, basis TEXT NOT NULL DEFAULT '', how TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '');

CREATE TABLE card_expiries (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    expired_at REAL NOT NULL
, waited REAL);

CREATE TABLE card_quiet (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    at REAL NOT NULL
);

CREATE TABLE card_redrafts (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    redrafted_from TEXT NOT NULL
);

CREATE TABLE card_seen (
    card_id TEXT NOT NULL,
    card TEXT NOT NULL CHECK (card IN ('atlas', 'approval')),
    seen_at REAL NOT NULL,
    PRIMARY KEY (card_id, card)
);

CREATE TABLE card_urgency (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    at REAL NOT NULL
);

CREATE TABLE card_useful_until (
    task_id TEXT PRIMARY KEY REFERENCES execution_cards(task_id) ON DELETE CASCADE,
    useful_until REAL NOT NULL,
    why TEXT NOT NULL
);

CREATE TABLE "card_worth" (
    card_id TEXT NOT NULL,
    said_by TEXT NOT NULL CHECK (said_by IN ('atlas', 'rep')),
    deal_id TEXT,
    amount_cents INTEGER NOT NULL,
    -- ISO 4217, such as USD.
    currency TEXT NOT NULL,
    book TEXT NOT NULL CHECK (book IN ('grow', 'save')),
    basis TEXT NOT NULL,
    how TEXT NOT NULL,
    source TEXT,
    set_at REAL NOT NULL,
    PRIMARY KEY (card_id, said_by)
);

CREATE VIRTUAL TABLE chat_messages_fts USING fts5(content);

CREATE TABLE chat_question_answers (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    question_id TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    questions TEXT NOT NULL,
    answers TEXT NOT NULL,
    answered_at REAL NOT NULL,
    PRIMARY KEY(task_id, question_id)
);

CREATE TABLE chat_questions (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    call_id TEXT NOT NULL,
    direction_id INTEGER NOT NULL,
    arguments TEXT NOT NULL,
    answered INTEGER NOT NULL DEFAULT 0 CHECK(answered IN (0,1))
);

CREATE TABLE checked_tries (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    tried_at REAL NOT NULL,
    ended_at REAL,
    asks_user INTEGER NOT NULL DEFAULT 0 CHECK (asks_user IN (0, 1)),
    before_try TEXT
, refused INTEGER NOT NULL DEFAULT 0 CHECK (refused IN (0, 1)));

CREATE TABLE closing_word_jobs (
    message_id INTEGER NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    job_id TEXT NOT NULL,
    PRIMARY KEY (message_id, position)
);

CREATE TABLE cloud_secrets (
    name TEXT PRIMARY KEY,
    sealed BLOB NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE "coding_agent_choices" (
    agent TEXT PRIMARY KEY CHECK (length(agent) > 0 AND agent != 'atlas'),
    place TEXT CHECK (place IN ('cloud_computer', 'mac')),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    chosen_at REAL NOT NULL
);

CREATE TABLE coding_job_repositories (
    job_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    repository_id INTEGER NOT NULL,
    full_name TEXT NOT NULL,
    base_branch TEXT NOT NULL,
    base_commit TEXT,
    draft INTEGER NOT NULL DEFAULT 0,
    -- The Work branch's commit on GitHub as the server last pushed it.
    pushed TEXT,
    pr_number INTEGER,
    pr_url TEXT,
    made_at REAL NOT NULL
, opened_at REAL, pr_state TEXT);

CREATE TABLE coding_job_tokens (
    token_sha256 TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    revoked_at REAL
, expires_at REAL);

CREATE TABLE coding_job_watches (
    job_id TEXT NOT NULL REFERENCES coding_jobs(job_id) ON DELETE CASCADE,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    adopted INTEGER NOT NULL DEFAULT 0,
    told_runs INTEGER NOT NULL DEFAULT 0,
    since REAL NOT NULL,
    PRIMARY KEY (job_id, session_id)
);

CREATE TABLE coding_jobs (
    job_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    agent TEXT NOT NULL,
    place TEXT NOT NULL,
    repo TEXT NOT NULL,
    title TEXT NOT NULL,
    work_branch TEXT,
    -- Past this, a job still unread is taken as ended with an unknown outcome.
    give_up_at REAL NOT NULL,
    -- The receipt it ended with (JSON), once read.
    outcome TEXT,
    outcome_told INTEGER NOT NULL DEFAULT 0,
    -- The user's Stop: nothing more is read or told.
    dropped INTEGER NOT NULL DEFAULT 0,
    started_at REAL NOT NULL
, tool_call_id TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'starting', device_id TEXT, stop_sent INTEGER NOT NULL DEFAULT 0, pr_checked TEXT, archived_at REAL, deleted_at REAL, changes TEXT, model TEXT, secret_names TEXT, runs INTEGER NOT NULL DEFAULT 1, run_by TEXT, unattended_runs INTEGER NOT NULL DEFAULT 0, runs_as TEXT, stopped_on_card INTEGER NOT NULL DEFAULT 0, folder TEXT, ended_at REAL);

CREATE TABLE "compaction_attempts" (
    boundary TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL DEFAULT 0,
    outcome TEXT NOT NULL
        CHECK (outcome IN ('started', 'failed', 'summarized', 'applied', 'stale', 'rejected',
                           'pruned', 'tidied')),
    model TEXT NOT NULL,
    before_tokens INTEGER NOT NULL,
    after_tokens INTEGER,
    updated_at REAL NOT NULL,
    trigger TEXT NOT NULL DEFAULT 'threshold',
    coverage_count INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE compaction_coverage (
    summary_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    PRIMARY KEY (summary_id, message_id)
);

CREATE TABLE computer_admissions(key TEXT PRIMARY KEY, task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
 reservation_id TEXT NOT NULL REFERENCES call_allowances(id), expires_at REAL NOT NULL, used_at REAL NOT NULL);

CREATE TABLE computer_cost_checkpoint(machine_id TEXT PRIMARY KEY, seconds REAL NOT NULL, observed_at REAL NOT NULL);

CREATE TABLE connect_cards (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    -- A provider id, such as hubspot.
    connector TEXT NOT NULL,
    -- Atlas's words for what it needs it for.
    why TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'connected', 'not_now')),
    asked_at REAL NOT NULL,
    settled_at REAL, target_account TEXT NOT NULL DEFAULT '', target_workspace TEXT NOT NULL DEFAULT '', missed_connection TEXT, task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL, instruction_revision TEXT, server_url TEXT NOT NULL DEFAULT '', connection_id TEXT REFERENCES connections(id) ON DELETE SET NULL,
    UNIQUE (session_id, tool_call_id)
);

CREATE TABLE "connections" (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (
        provider IN ('google', 'microsoft', 'slack', 'notion', 'hubspot', 'salesforce', 'pipedrive',
                     'github', 'apollo', 'instantly', 'clay', 'linear', 'figma', 'scrapecreators',
                     'youtube', 'x_official', 'xquik', 'reddit',
                     'attio', 'close', 'folk', 'streak', 'dayai', 'affinity', 'activecampaign',
                     'copper', 'nutshell', 'hunter', 'prospeo', 'rocketreach', 'anymailfinder',
                     'findymail', 'lusha', 'leadmagic', 'dropcontact', 'bouncer', 'signalhire',
                     'tomba', 'icypeas', 'blitz', 'fullenrich', 'zerobounce', 'theirstack', 'storeleads',
                     'explorium', 'coresignal', 'monid', 'treg', 'smartlead', 'n8n',
                     'stripe', 'link', 'ramp', 'brex', 'mercury', 'expensify', 'navan',
                     'quickbooks', 'xero',
                     'atlassian', 'asana', 'monday', 'clickup', 'todoist', 'airtable',
                     'calendly', 'fireflies', 'intercom', 'dropbox', 'gamma', 'canva', 'miro', 'custom_mcp', 'firecrawl', 'mailgun', 'zoho_crm', 'zoho_desk', 'exa', 'apify', 'bright_data', 'agentmail', 'twilio', 'whatsapp_business', 'dataverse', 'glean', 'zoho_books',
                     'okta', 'gusto', 'docusign', 'x', 'linkedin_publish')
    ),
    address TEXT NOT NULL,
    account_key TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    scopes TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'connected' CHECK (state IN ('connected', 'needs_reconnect')),
    problem TEXT,
    connected_at REAL NOT NULL,
    workspace_id TEXT,
    workspace_name TEXT,
    workspace_address TEXT,
    crm_account_id TEXT,
    crm_account_name TEXT,
    crm_account_address TEXT,
    crm_user TEXT,
    settings TEXT NOT NULL DEFAULT '{}',
    notice TEXT,
    connected_by TEXT,
    atlas_supplied INTEGER NOT NULL DEFAULT 0 CHECK (atlas_supplied IN (0, 1)), sign_out_reason TEXT, signed_out_at REAL, last_revoked_at REAL, repeat_explained_at REAL, blocked_scopes TEXT NOT NULL DEFAULT '',
    UNIQUE (provider, account_key)
);

CREATE TABLE connector_instructions (
    connector TEXT PRIMARY KEY,
    instructions TEXT NOT NULL CHECK (instructions <> ''),
    saved_at REAL NOT NULL
);

CREATE TABLE connector_result_sources (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    call_id TEXT NOT NULL,
    answer TEXT NOT NULL,
    PRIMARY KEY (task_id, call_id)
);

CREATE TABLE connector_write_intents (
    connection_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    payload TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    result TEXT,
    PRIMARY KEY (connection_id, request_id)
);

CREATE TABLE coordinator_reports (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('done', 'stuck', 'failed', 'answered')),
    reported_at REAL NOT NULL,
    claimed_by TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    number INTEGER,
    decision TEXT CHECK (decision IN ('show', 'drop', 'stuck')),
    reason TEXT NOT NULL DEFAULT '',
    decided_at REAL,
    -- A stuck report's blocker and its one fix (or its question), as the run reported them, and
    -- the user's answer once they gave it.
    stuck_reason TEXT,
    stuck_fix TEXT CHECK (stuck_fix IN ('connect', 'take_over', 'try_again', 'answer')),
    connector TEXT,
    question TEXT,
    answer TEXT
);

CREATE TABLE custom_mcp (
 connection_id TEXT PRIMARY KEY REFERENCES connections(id) ON DELETE CASCADE,
 url TEXT NOT NULL,
 auth TEXT NOT NULL CHECK (auth IN ('anonymous','bearer','oauth')),
 registration TEXT NOT NULL DEFAULT '',
 generation INTEGER NOT NULL DEFAULT 1,
 revision INTEGER NOT NULL DEFAULT 1,
 tools TEXT NOT NULL DEFAULT '[]',
 checked_at REAL NOT NULL
, preset_id TEXT, transport TEXT NOT NULL DEFAULT 'http' CHECK (transport IN ('http', 'stdio')), command TEXT NOT NULL DEFAULT '', args TEXT NOT NULL DEFAULT '[]', env_keys TEXT NOT NULL DEFAULT '[]');

CREATE TABLE "custom_webhook_receipts" (
 route TEXT NOT NULL,
 delivery_id TEXT NOT NULL,
 generation INTEGER NOT NULL,
 received_at REAL NOT NULL,
 PRIMARY KEY(route,generation,delivery_id)
);

CREATE TABLE day_starters (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    -- YYYY-MM-DD on the user's clock; '' while none was written.
    day TEXT NOT NULL DEFAULT '',
    user_key TEXT NOT NULL DEFAULT '',
    -- A hash of the suggestions picked lately and the starters ignored, as the call read them.
    history_key TEXT NOT NULL DEFAULT '',
    -- JSON list of the day's facts, as the call read them.
    facts TEXT NOT NULL DEFAULT '[]',
    -- JSON {"from_day": [{icon, words, line, rests_on}], "to_try": [{icon, label, starts}]}.
    starters TEXT NOT NULL DEFAULT '{}',
    written_at REAL,
    preparing_at REAL,
    failed_at REAL
);

CREATE TABLE declared_resource_watches (
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    capability TEXT NOT NULL,
    resource TEXT NOT NULL,
    revision TEXT NOT NULL,
    grants TEXT NOT NULL,
    owner_task_id TEXT,
    owner_call_id TEXT,
    proof_json TEXT NOT NULL,
    PRIMARY KEY(connection_id,capability,resource)
);

CREATE TABLE "demonstrations" (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    epoch INTEGER NOT NULL,
    goal TEXT NOT NULL,
    state TEXT NOT NULL
        CHECK (state IN ('recording', 'captured', 'learning', 'cancelled', 'failed',
                         'generating', 'draft', 'saving', 'saved')),
    started_at REAL NOT NULL,
    deadline REAL NOT NULL,
    detail TEXT,
    partial INTEGER NOT NULL DEFAULT 0,
    evidence TEXT NOT NULL DEFAULT '{}',
    draft TEXT NOT NULL DEFAULT '',
    save_intent TEXT NOT NULL DEFAULT '{}',
    proposal_id TEXT,
    proposal_version TEXT,
    proposal_content TEXT,
    saved_skill_id TEXT,
    saved_version TEXT,
    cleanup_pending INTEGER NOT NULL DEFAULT 0,
    test_task_id TEXT,
    test_session_id TEXT
);

CREATE TABLE desktop_beats (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    at REAL NOT NULL,
    session_id TEXT,
    detail TEXT NOT NULL
);

CREATE TABLE device_action_receipts (
 id TEXT PRIMARY KEY,
 device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
 connector TEXT NOT NULL,
 resource TEXT NOT NULL,
 kind TEXT NOT NULL,
 fingerprint TEXT,
 vault_id TEXT,
 tool_call_id TEXT NOT NULL,
 task_id TEXT,
 happened_at REAL NOT NULL
);

CREATE TABLE device_source_bootstraps (
 device_id TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
 connectors_json TEXT NOT NULL,
 revision INTEGER NOT NULL,
 scope_key TEXT NOT NULL
);

CREATE TABLE device_source_watches (
 id TEXT PRIMARY KEY,
 device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
 connector TEXT NOT NULL,
 resource TEXT NOT NULL,
 enabled INTEGER NOT NULL CHECK(enabled IN(0,1)),
 revision INTEGER NOT NULL,
 scope_key TEXT NOT NULL,
 version TEXT,
 native_fingerprint TEXT,
 vault_id TEXT,
 next_at REAL NOT NULL,
 last_observed_at REAL,
 problem TEXT,
 cursor TEXT,
 window_json TEXT, covered_until REAL,
 UNIQUE(device_id,connector,resource)
);

CREATE TABLE "devices" (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    platform TEXT NOT NULL CHECK (platform IN ('macos', 'windows', 'linux')),
    connectors TEXT NOT NULL DEFAULT '[]',
    last_seen REAL NOT NULL,
    timezone TEXT,
    timezone_since REAL,
    signed_in_as TEXT,
    mac_route INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE discovery_account_identities (
 connection_id TEXT PRIMARY KEY,
 provider TEXT NOT NULL,
 account_key TEXT NOT NULL
);

CREATE TABLE discovery_accounts (
 connection_id TEXT PRIMARY KEY,
 provider TEXT NOT NULL,
 account_key TEXT NOT NULL,
 grants TEXT NOT NULL,
 cursor TEXT,
 complete INTEGER NOT NULL DEFAULT 0,
 checked INTEGER NOT NULL DEFAULT 0,
 problem TEXT,
 retry_at REAL NOT NULL DEFAULT 0,
 -- This account's own usable-access time: its 30-day window ends here.
 window_before REAL NOT NULL
);

CREATE TABLE discovery_batches (
 observation_id TEXT PRIMARY KEY REFERENCES proactive_observations(id),
 task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
 connection_id TEXT NOT NULL,
 threads_json TEXT NOT NULL,
 settled INTEGER NOT NULL DEFAULT 0,
 attempts INTEGER NOT NULL DEFAULT 0,
 retry_at REAL NOT NULL DEFAULT 0
);

CREATE TABLE discovery_findings (
 identity TEXT PRIMARY KEY,
 task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
 connection_id TEXT NOT NULL,
 thread_id TEXT NOT NULL,
 message_id TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('request','promise','stalled')),
 quote TEXT NOT NULL,
 published_at REAL NOT NULL,
 seen_at REAL,
 message_key TEXT NOT NULL,
 outcome_id TEXT NOT NULL DEFAULT '',
 UNIQUE(task_id)
);

CREATE TABLE discovery_threads (
 connection_id TEXT NOT NULL REFERENCES discovery_accounts(connection_id),
 thread_id TEXT NOT NULL,
 received REAL NOT NULL,
 message_id TEXT NOT NULL,
 checked INTEGER NOT NULL DEFAULT 0,
 read_signature TEXT NOT NULL DEFAULT '',
 problem TEXT,
 retry_at REAL NOT NULL DEFAULT 0,
 attempts INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(connection_id,thread_id)
);

CREATE TABLE disk_pressure_reminders (
    episode_id TEXT PRIMARY KEY,
    pressure TEXT NOT NULL,
    reminded_at REAL NOT NULL
);

CREATE TABLE doc_versions (
    doc_id TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    body TEXT NOT NULL,
    by TEXT NOT NULL CHECK (by IN ('atlas', 'user')),
    file_id TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY (doc_id, version)
);

CREATE TABLE docs (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE document_checks (
    file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    verification TEXT NOT NULL,
    preview_digest TEXT
);

CREATE TABLE document_reads (
    file_id TEXT PRIMARY KEY,
    read_at REAL NOT NULL
);

CREATE TABLE document_sources (
    file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    spec_json TEXT NOT NULL
);

CREATE TABLE document_summaries (
    file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    summary TEXT NOT NULL
);

CREATE TABLE draft_rule_choices (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    rule TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('on_send', 'added', 'not_sent', 'not_saved')),
    chosen_at REAL NOT NULL
);

CREATE TABLE drive_file_problems (
    published_file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    problem TEXT NOT NULL CHECK(
        problem IN ('needs_reconnect', 'not_connected', 'too_big', 'refused', 'folder_shared')
    ),
    noted_at REAL NOT NULL
);

CREATE TABLE drive_files (
    published_file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK(provider IN ('google', 'microsoft')),
    account TEXT NOT NULL,
    file_id TEXT NOT NULL,
    folder_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(
        kind IN ('google_sheet', 'google_doc', 'google_slides', 'excel', 'word', 'powerpoint')
    ),
    link TEXT NOT NULL,
    placed_at REAL NOT NULL
, removed_at REAL, version TEXT NOT NULL DEFAULT '');

CREATE TABLE emergency_stop (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    active INTEGER NOT NULL DEFAULT 0 CHECK (active IN (0, 1)),
    reason TEXT NOT NULL DEFAULT '',
    engaged_at REAL,
    engaged_by TEXT NOT NULL DEFAULT '',
    released_at REAL
);

CREATE TABLE environment_problems (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    task_id TEXT,
    toolset TEXT NOT NULL,
    category TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    summary TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    first_reported_at REAL NOT NULL,
    last_reported_at REAL NOT NULL,
    occurrences INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE event_numbers (
    session_id TEXT PRIMARY KEY,
    epoch TEXT NOT NULL,
    reserved_through INTEGER NOT NULL,
    closed_at INTEGER
);

CREATE TABLE execution_answers (
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 question_id TEXT NOT NULL,
 questions_json TEXT NOT NULL,
 answer TEXT NOT NULL,
 answered_at REAL NOT NULL,
 PRIMARY KEY(task_id, question_id)
);

CREATE TABLE execution_attention (
 task_id TEXT PRIMARY KEY REFERENCES execution_cards(task_id) ON DELETE CASCADE,
 until_at REAL,
 declined INTEGER NOT NULL DEFAULT 0,
 intent TEXT NOT NULL DEFAULT 'result',
 optional_opportunity INTEGER NOT NULL DEFAULT 0,
 opportunity_key TEXT NOT NULL DEFAULT '',
 evidence_signature TEXT NOT NULL DEFAULT ''
, evidence_json TEXT NOT NULL DEFAULT '[]');

CREATE TABLE "execution_cards" (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 routine_id TEXT REFERENCES routines(id),
 title TEXT NOT NULL,
 scheduled_at REAL NOT NULL,
 discussion_session_id TEXT,
 definition_json TEXT NOT NULL DEFAULT '{}',
 memory_scope TEXT NOT NULL DEFAULT '',
 visible INTEGER NOT NULL DEFAULT 0 CHECK (visible IN (0,1)),
 deliver_at REAL,
 delivery_paused INTEGER NOT NULL DEFAULT 0 CHECK (delivery_paused IN (0,1)),
 origin_kind TEXT NOT NULL DEFAULT 'routine'
  CHECK (origin_kind IN ('routine','event','connection','check','follow','rep')),
 origin_id TEXT NOT NULL DEFAULT '',
 category TEXT NOT NULL DEFAULT 'answer' CHECK (category IN ('grow','save','answer')),
 category_reason TEXT NOT NULL DEFAULT '',
 communication TEXT,
 communication_refs TEXT NOT NULL DEFAULT '{}',
 shown_at REAL
, your_move TEXT NOT NULL DEFAULT '', open_item_id TEXT REFERENCES open_items(id) ON DELETE SET NULL);

CREATE TABLE execution_followups (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 execution_id TEXT NOT NULL REFERENCES execution_cards(task_id) ON DELETE CASCADE
);

CREATE TABLE execution_input_files (
 file_id TEXT PRIMARY KEY REFERENCES message_files(id) ON DELETE CASCADE,
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 question_id TEXT NOT NULL
);

CREATE TABLE expired_routine_runs (
    task_id TEXT PRIMARY KEY,
    routine_id TEXT NOT NULL,
    ended TEXT NOT NULL,
    ended_at REAL NOT NULL,
    words TEXT NOT NULL DEFAULT ''
);

CREATE TABLE expired_sessions (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    expired_at REAL NOT NULL
);

CREATE TABLE failed_card_dismissals (
 card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
 dismissed_at REAL NOT NULL
);

CREATE TABLE failed_yeses (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    approved_at REAL NOT NULL,
    failed_at REAL NOT NULL,
    why TEXT NOT NULL,
    retry TEXT NOT NULL
        CHECK(retry IN ('none','due','going','went','failed_again','unknown','not_tried')),
    retry_at REAL,
    retried_at REAL
);

CREATE TABLE feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    words TEXT NOT NULL,
    said_at REAL NOT NULL
, diagnostics_id TEXT);

CREATE TABLE file_shares (
    id TEXT PRIMARY KEY,
    file_id TEXT REFERENCES published_files(id) ON DELETE CASCADE,
    canvas_id TEXT REFERENCES canvases(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('people', 'link')),
    people TEXT NOT NULL DEFAULT '[]',
    token TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    expires_at REAL,
    revoked_at REAL,
    CHECK ((file_id IS NULL) <> (canvas_id IS NULL)),
    CHECK (kind = 'people' OR expires_at IS NOT NULL)
);

CREATE TABLE financial_assessments (
 card_key TEXT NOT NULL, revision INTEGER NOT NULL, assessment TEXT NOT NULL, created_at REAL NOT NULL, session_id TEXT, outcome_id TEXT,
 PRIMARY KEY(card_key,revision)
);

CREATE TABLE "financial_cards" (
    card_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('approval','execution')),
    card_id TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    seed TEXT NOT NULL,
    eligible INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending', 'retry', 'researching', 'assessed', 'ignored', 'stopped',
                         'blocked')),
    session_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    retry_at REAL NOT NULL DEFAULT 0,
    error TEXT,
    assessment TEXT,
    assessed_revision INTEGER,
    outcome_id TEXT,
    updated_at REAL NOT NULL DEFAULT 0,
    suppressed INTEGER NOT NULL DEFAULT 0,
    observation_cursor INTEGER NOT NULL DEFAULT 0,
    basis_versions TEXT NOT NULL DEFAULT '{}',
    profile_fingerprint TEXT
);

CREATE TABLE financial_changes (id INTEGER PRIMARY KEY AUTOINCREMENT, card_key TEXT NOT NULL);

CREATE TABLE financial_dependencies (
 card_key TEXT NOT NULL, connection_id TEXT NOT NULL, resource TEXT NOT NULL,
 observed_at REAL NOT NULL,
 PRIMARY KEY(card_key,connection_id,resource)
);

CREATE TABLE financial_evidence (
 session_id TEXT NOT NULL, call_id TEXT NOT NULL, content TEXT NOT NULL, observed_at REAL NOT NULL, refs TEXT NOT NULL DEFAULT '[]',
 PRIMARY KEY(session_id,call_id)
);

CREATE TABLE financial_ledger (
    outcome_id TEXT NOT NULL REFERENCES financial_outcomes(id),
    event_id TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    effective_at REAL,
    observed_at REAL NOT NULL,
    stage TEXT NOT NULL,
    book TEXT NOT NULL,
    currency TEXT NOT NULL,
    evidence TEXT NOT NULL, allocation TEXT NOT NULL DEFAULT '', finding TEXT NOT NULL DEFAULT '{}', proof_key TEXT, session_id TEXT,
    PRIMARY KEY(outcome_id,event_id)
);

CREATE TABLE financial_outcomes (
    id TEXT PRIMARY KEY,
    identity TEXT NOT NULL,
    assessment TEXT NOT NULL,
    amount_cents INTEGER,
    aggregate_cents INTEGER,
    currency TEXT,
    book TEXT NOT NULL CHECK(book IN ('grow','save','answer')),
    revision INTEGER NOT NULL DEFAULT 1,
    updated_at REAL NOT NULL
, closed INTEGER NOT NULL DEFAULT 0, source_session TEXT);

CREATE TABLE financial_overrides (
 outcome_id TEXT PRIMARY KEY REFERENCES financial_outcomes(id), original TEXT NOT NULL, created_at REAL NOT NULL
, amount_json TEXT);

CREATE TABLE financial_timing (
 outcome_id TEXT NOT NULL, event_id TEXT NOT NULL, effective_at REAL,
 PRIMARY KEY(outcome_id,event_id),
 FOREIGN KEY(outcome_id,event_id) REFERENCES financial_ledger(outcome_id,event_id)
);

CREATE TABLE first_discovery (
 id INTEGER PRIMARY KEY CHECK(id=1),
 excluded INTEGER NOT NULL DEFAULT 0,
 started_at REAL,
 window_after REAL,
 first_card_at REAL,
 -- When an engine first ran discovery: mail connected before it predates the feature.
 enabled_at REAL
);

CREATE TABLE forgotten_connections (id TEXT PRIMARY KEY);

CREATE TABLE frozen_texts (
    hash TEXT PRIMARY KEY,
    text TEXT NOT NULL
);

CREATE TABLE gaps (
    id INTEGER PRIMARY KEY,
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    source TEXT NOT NULL,
    resource TEXT NOT NULL,
    from_at REAL NOT NULL,
    to_at REAL NOT NULL,
    cause TEXT NOT NULL,
    recovered TEXT NOT NULL CHECK (recovered IN ('yes', 'partly', 'no')),
    recorded_at REAL NOT NULL
);

CREATE TABLE "github_event_receipts" (
    id TEXT PRIMARY KEY,
    connection_id TEXT REFERENCES connections(id) ON DELETE CASCADE,
    delivery_id TEXT NOT NULL UNIQUE,
    event TEXT NOT NULL,
    action TEXT NOT NULL DEFAULT '',
    repository_id INTEGER,
    full_name TEXT NOT NULL,
    pull_request INTEGER,
    head_sha TEXT,
    payload TEXT NOT NULL,
    received_at REAL NOT NULL,
    job_id TEXT,
    news TEXT,
    tell_task_id TEXT,
    told INTEGER NOT NULL DEFAULT 0,
    routines_at REAL,
    set_aside TEXT
);

CREATE TABLE github_event_routes (
    connection_id TEXT PRIMARY KEY REFERENCES connections(id) ON DELETE CASCADE,
    route TEXT NOT NULL UNIQUE,
    -- The installation ids the route broker confirmed, a JSON list of strings.
    installations TEXT NOT NULL,
    user_id TEXT NOT NULL,
    routed_at REAL NOT NULL
);

CREATE TABLE github_repositories (connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE, repository_id INTEGER NOT NULL, PRIMARY KEY(connection_id,repository_id));

CREATE TABLE github_routine_ends (
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    delivery_id TEXT NOT NULL,
    ended_at REAL NOT NULL,
    PRIMARY KEY (routine_id, delivery_id)
);

CREATE TABLE github_work (id TEXT PRIMARY KEY, body TEXT NOT NULL);

CREATE TABLE glances (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    device_id TEXT NOT NULL,
    taken_at REAL NOT NULL,
    day TEXT NOT NULL,
    app TEXT NOT NULL,
    bundle_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT,
    text TEXT NOT NULL,
    kept_at REAL NOT NULL
);

CREATE VIRTUAL TABLE glances_fts USING fts5(
    title,
    url,
    text,
    content = 'glances',
    content_rowid = 'seq'
);

CREATE TABLE google_calendar_wakes (
 connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
 route TEXT NOT NULL,
 calendar_id TEXT NOT NULL,
 event_id TEXT NOT NULL,
 starts_at REAL NOT NULL,
 source_version TEXT NOT NULL,
 emitted INTEGER NOT NULL DEFAULT 0 CHECK(emitted IN (0,1)),
 PRIMARY KEY(connection_id,route,calendar_id,event_id)
);

CREATE TABLE google_callback_receipts (
 route TEXT NOT NULL,
 delivery_id TEXT NOT NULL,
 received_at REAL NOT NULL,
 PRIMARY KEY(route, delivery_id)
);

CREATE TABLE graph_calendar_wakes (
 connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
 route TEXT NOT NULL,
 resource TEXT NOT NULL,
 starts_at REAL NOT NULL,
 source_version TEXT NOT NULL,
 emitted INTEGER NOT NULL DEFAULT 0 CHECK(emitted IN (0,1)),
 PRIMARY KEY(connection_id,route,resource)
);

CREATE TABLE guest_asks (
    day INTEGER PRIMARY KEY CHECK (day IN (2, 6)),
    session_id TEXT REFERENCES sessions (id) ON DELETE SET NULL,
    asked_at REAL NOT NULL
);

CREATE TABLE guest_week (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    started_at REAL NOT NULL,
    paid_at REAL
);

CREATE TABLE home_move_ins (
    computer TEXT PRIMARY KEY,
    acknowledged_at REAL NOT NULL
, project_folders TEXT NOT NULL DEFAULT '[]', moved_tasks TEXT NOT NULL DEFAULT '[]');

CREATE TABLE info_card_ids (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    -- Five characters from 0-9A-Z, unique in its chat.
    id TEXT NOT NULL,
    -- The call whose result gave the id: the id lasts the turn that call was in.
    call_id TEXT NOT NULL,
    -- The card as the wire carries it (atlas/api/contracts/info_cards.py), JSON.
    card TEXT NOT NULL,
    registered_at REAL NOT NULL,
    -- The SendToUser call that showed it, and where it stood in that call's list; null until shown.
    shown_by TEXT,
    shown_order INTEGER,
    PRIMARY KEY (session_id, id)
);

CREATE TABLE job_runs (
    id INTEGER PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
    started_at REAL NOT NULL,
    finished_at REAL,
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'ok', 'failed', 'cut_off')),
    -- What the run did, in counts: a JSON object such as {"people": 12}.
    summary TEXT NOT NULL DEFAULT '{}',
    error TEXT
);

CREATE TABLE jobs (
    -- A built-in job's id is its kind, so a migration can name it.
    id TEXT PRIMARY KEY,
    -- What the job runs, such as 'rolodex.read'. A worker leaves alone a kind it doesn't know (a
    -- release rolled back to, older than the migration that added the job).
    kind TEXT NOT NULL,
    every_seconds REAL NOT NULL CHECK (every_seconds > 0),
    -- Moved on when a worker claims the job, before it runs, so a run is never repeated.
    next_run_at REAL NOT NULL,
    -- Until when a worker holds the job; NULL while none does.
    lease_until REAL,
    -- How its last run ended; NULL until it has run.
    last_status TEXT CHECK (last_status IN ('ok', 'failed', 'cut_off')),
    -- Failed or cut-off runs in a row; each one waits longer before the next try.
    failure_streak INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);

CREATE TABLE kept_on_stop_cards (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE
);

CREATE TABLE last_looked (
    connection_id TEXT NOT NULL,
    product TEXT NOT NULL,
    looked_by TEXT NOT NULL CHECK (looked_by IN ('round', 'wake_up')),
    looked_at REAL NOT NULL,
    PRIMARY KEY (connection_id, product, looked_by)
);

CREATE TABLE left_out_people (
    id INTEGER PRIMARY KEY,
    -- Lowercase; empty when only the name and company are known.
    email TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    left_out_at REAL NOT NULL
);

CREATE TABLE linear_event_receipts (
    id TEXT PRIMARY KEY,
    route TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    routine_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    delivery_id TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    payload TEXT NOT NULL,
    received_at REAL NOT NULL,
    handled INTEGER NOT NULL DEFAULT 0,
    problem TEXT,
    retry_at REAL NOT NULL DEFAULT 0, handled_reason TEXT,
    UNIQUE (route, delivery_id),
    UNIQUE (route, payload_hash)
);

CREATE TABLE login_cards (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    routine TEXT NOT NULL,
    origin TEXT NOT NULL,
    address TEXT NOT NULL,
    left_at REAL NOT NULL
, routine_revision INTEGER, signed_in_at REAL, continued_at REAL);

CREATE TABLE mac_app_grants (
    bundle_id TEXT PRIMARY KEY,
    app TEXT NOT NULL,
    -- The card whose Always allow granted it.
    card_id TEXT,
    granted_at REAL NOT NULL
);

CREATE TABLE mac_execution (
    device_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL CHECK (mode IN ('ask', 'always', 'never')),
    changed_at REAL NOT NULL
);

CREATE TABLE mac_pull_request_reads (
    job_id TEXT PRIMARY KEY REFERENCES coding_jobs(job_id) ON DELETE CASCADE,
    pr_url TEXT NOT NULL,
    asked_at REAL NOT NULL,
    read_at REAL,
    pr_state TEXT,
    gone INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE mac_shell_jobs (
    job_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    stopped INTEGER NOT NULL DEFAULT 0 CHECK (stopped IN (0, 1)),
    stop_sent INTEGER NOT NULL DEFAULT 0 CHECK (stop_sent IN (0, 1)),
    started_at REAL NOT NULL
);

CREATE TABLE made_campaigns (
    connection_id TEXT NOT NULL REFERENCES connections (id) ON DELETE CASCADE,
    campaign_id TEXT NOT NULL,
    name TEXT NOT NULL,
    -- The prospect list it was made for; NULL once that list is gone.
    list_id TEXT REFERENCES prospect_lists (id) ON DELETE SET NULL,
    made_at REAL NOT NULL,
    PRIMARY KEY (connection_id, campaign_id)
);

CREATE TABLE made_files (
    connection_id TEXT NOT NULL,
    file_id TEXT NOT NULL,
    made_at REAL NOT NULL,
    PRIMARY KEY (connection_id, file_id)
);

CREATE TABLE mcp_app_cards (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    server TEXT NOT NULL,
    tool TEXT NOT NULL,
    page_id TEXT NOT NULL REFERENCES mcp_app_pages (id),
    -- JSON: the arguments the tool was called with, and its CallToolResult as the server sent it.
    tool_input TEXT NOT NULL,
    tool_result TEXT NOT NULL,
    created_at REAL NOT NULL,
    UNIQUE (session_id, tool_call_id)
);

CREATE TABLE mcp_app_pages (
    id TEXT PRIMARY KEY,
    connection_id TEXT NOT NULL,
    uri TEXT NOT NULL,
    -- sha256 of the page and the origins it declared: the same app served again is this row.
    digest TEXT NOT NULL,
    html TEXT NOT NULL,
    -- JSON lists of https origins the app declared (its `_meta.ui.csp`).
    connect_domains TEXT NOT NULL DEFAULT '[]',
    resource_domains TEXT NOT NULL DEFAULT '[]',
    UNIQUE (connection_id, uri, digest)
);

CREATE TABLE "meeting_promises" (
    write_up_id TEXT NOT NULL REFERENCES briefs (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    meeting_id TEXT NOT NULL REFERENCES meetings (id) ON DELETE CASCADE,
    whose TEXT NOT NULL CHECK (whose IN ('user', 'theirs', 'unclear')),
    -- Who the other side of it is, as the write-up names them.
    who TEXT NOT NULL DEFAULT '',
    task TEXT NOT NULL,
    quote TEXT NOT NULL,
    -- A condition or hedge as said ("if legal signs off"); NULL for a firm promise.
    condition TEXT,
    -- As said: a YYYY-MM-DD day, or the words ("next week").
    due TEXT,
    doer TEXT CHECK (doer IN ('atlas', 'you')),
    needs TEXT,
    commitment_id TEXT,
    task_id TEXT REFERENCES tasks (id) ON DELETE SET NULL,
    PRIMARY KEY (write_up_id, position)
);

CREATE TABLE meetings (
    id TEXT PRIMARY KEY,
    connection_id TEXT,
    calendar_id TEXT,
    event_id TEXT,
    snapshot TEXT NOT NULL,
    chat_session_id TEXT UNIQUE REFERENCES sessions(id) ON DELETE SET NULL, account TEXT,
    UNIQUE(connection_id, calendar_id, event_id)
);

CREATE TABLE memory_upkeep_glances (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    read_to INTEGER NOT NULL,
    read_at REAL NOT NULL
);

CREATE TABLE memory_upkeep_read (
    session_id TEXT PRIMARY KEY REFERENCES sessions (id) ON DELETE CASCADE,
    -- The last message of the session the upkeep has learned from.
    read_to INTEGER NOT NULL,
    read_at REAL NOT NULL
);

CREATE TABLE message_embeddings (
    model_id TEXT NOT NULL,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (model_id, message_id)
);

CREATE TABLE message_file_transcripts (
    file_id TEXT PRIMARY KEY REFERENCES message_files(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    seconds REAL NOT NULL,
    speakers INTEGER NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE message_files (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    media_type TEXT NOT NULL,
    size INTEGER NOT NULL,
    received INTEGER NOT NULL DEFAULT 0,
    digest TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE message_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    note TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
    content TEXT NOT NULL,
    -- The exact text sent to the model instead of content, when it differs.
    api_content TEXT,
    -- Assistant: JSON [{"call_id", "name", "arguments"}].
    tool_calls TEXT,
    -- Tool: the call this result answers.
    tool_call_id TEXT,
    tool_name TEXT,
    -- Assistant: JSON list of the model's encrypted reasoning items, resent before its text.
    reasoning_items TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    compacted INTEGER NOT NULL DEFAULT 0,
    -- JSON object of display hints, e.g. {"interrupted": true}.
    display_metadata TEXT,
    created_at REAL NOT NULL
, summary INTEGER NOT NULL DEFAULT 0, reasoning_model TEXT, task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE, source_refs TEXT, chat_display_metadata TEXT);

CREATE VIRTUAL TABLE messages_fts USING fts5(
    content,
    tool_name,
    tool_calls,
    title,
    content = 'messages_fts_src',
    content_rowid = 'id'
);

CREATE TABLE messaging_events (
    id INTEGER PRIMARY KEY,
    connection_id TEXT NOT NULL,
    provider TEXT NOT NULL CHECK (provider IN ('twilio', 'whatsapp_business')),
    event_key TEXT NOT NULL,
    message_id TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound', 'status')),
    status TEXT NOT NULL,
    from_address TEXT NOT NULL,
    to_address TEXT NOT NULL,
    account_sid TEXT NOT NULL DEFAULT '',
    provider_time REAL,
    received_at REAL NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    num_media INTEGER NOT NULL DEFAULT 0 CHECK (num_media >= 0),
    UNIQUE(connection_id, event_key)
);

CREATE TABLE model_effort (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    effort TEXT NOT NULL CHECK (effort IN ('low', 'medium', 'high', 'max')),
    updated_at REAL NOT NULL
);

CREATE TABLE model_plan (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    plan TEXT NOT NULL
);

CREATE TABLE model_problem (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    problem TEXT NOT NULL,
    since REAL NOT NULL,
    tried_at REAL NOT NULL
, cause TEXT, raised INTEGER NOT NULL DEFAULT 0, kind TEXT, resets_at REAL);

CREATE TABLE model_request_estimates (
    message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL
);

CREATE TABLE model_setup_cards (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    capability TEXT NOT NULL CHECK (capability IN ('image', 'video', 'audio')),
    why TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'configured', 'not_now')),
    asked_at REAL NOT NULL,
    settled_at REAL,
    configured_label TEXT NOT NULL DEFAULT '',
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    instruction_revision TEXT,
    UNIQUE (session_id, tool_call_id)
);

CREATE TABLE model_subscription (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL CHECK (name IN ('claude', 'chatgpt')),
    chosen_at REAL NOT NULL,
    token BLOB CHECK (token IS NULL OR name = 'claude'),
    version TEXT CHECK (version IS NULL OR name = 'chatgpt')
, atlas_sign_in INTEGER NOT NULL DEFAULT 0, model TEXT);

CREATE TABLE notepad_pages (
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    text TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    updated_at REAL NOT NULL, source_refs TEXT,
    PRIMARY KEY (session_id, name)
);

CREATE TABLE notepad_reads (
    task_id TEXT NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    revision INTEGER NOT NULL,
    PRIMARY KEY (task_id, name)
);

CREATE TABLE notices_taken (
    provider TEXT PRIMARY KEY,
    last_at REAL NOT NULL,
    total INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE observation_owners (
 observation_id TEXT PRIMARY KEY REFERENCES proactive_observations(id) ON DELETE CASCADE,
 owners_json TEXT NOT NULL,
 decision_task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL
);

CREATE TABLE offers (
    id TEXT PRIMARY KEY,
    -- The hidden session holding the offer's cards: the email, then the booking.
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    card_id TEXT NOT NULL REFERENCES approvals (id) ON DELETE CASCADE,
    guests TEXT NOT NULL,
    -- [{"start": ISO, "end": ISO}], two or three, soonest first.
    blocks TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    -- The email's thread once it was sent and found; NULL until then.
    thread_id TEXT,
    -- The provider's ids of the replies already read for a pick.
    seen TEXT NOT NULL DEFAULT '[]',
    booking_card_id TEXT REFERENCES approvals (id) ON DELETE SET NULL,
    -- Why Atlas stopped following it; NULL while it follows the thread.
    ended TEXT CHECK (ended IN ('picked', 'expired', 'not_sent'))
, unread_since REAL, decides_for_group TEXT);

CREATE TABLE open_item_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('progressed', 'no_progress', 'blocked', 'failed')),
    evidence TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);

CREATE TABLE open_item_checks (
 item_id TEXT PRIMARY KEY REFERENCES open_items(id),
 routine_id TEXT NOT NULL UNIQUE REFERENCES routines(id),
 item_revision INTEGER NOT NULL
, set_by_task TEXT, waiting_reason TEXT, waiting_since REAL);

CREATE TABLE open_item_coverage (
 item_id TEXT NOT NULL,
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 problem TEXT NOT NULL,
 since REAL NOT NULL,
 checked_at REAL NOT NULL,
 PRIMARY KEY (item_id, source, connection_id, resource)
);

CREATE TABLE open_item_embeddings (
    item_id TEXT PRIMARY KEY REFERENCES open_items(id) ON DELETE CASCADE,
    text_hash TEXT NOT NULL,
    model TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    vector BLOB NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE open_item_history (
 item_id TEXT NOT NULL REFERENCES open_items(id),
 revision INTEGER NOT NULL,
 at REAL NOT NULL,
 evidence TEXT NOT NULL,
 snapshot_json TEXT NOT NULL,
 task_id TEXT,
 PRIMARY KEY(item_id,revision)
);

CREATE TABLE open_item_notes (
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('asked','told')),
    key TEXT NOT NULL,
    at REAL NOT NULL,
    line TEXT NOT NULL, answer TEXT, not_responded INTEGER NOT NULL DEFAULT 0
    CHECK(not_responded IN (0,1)), unanswered_at REAL, card_kind TEXT,
    PRIMARY KEY(item_id, kind, key)
);

CREATE TABLE open_item_reconciliations (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 item_id TEXT NOT NULL,
 read_at REAL NOT NULL,
 partial INTEGER NOT NULL CHECK (partial IN (0, 1))
);

CREATE TABLE open_item_routines (
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    stopped_with TEXT CHECK (stopped_with IN ('fulfilled','dropped','not_applicable')),
    stopped_revision INTEGER,
    stopped_at REAL,
    PRIMARY KEY (item_id, routine_id)
);

CREATE TABLE open_item_steps (
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    step_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'done', 'blocked')),
    note TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL,
    PRIMARY KEY (item_id, step_id)
);

CREATE TABLE open_item_touches (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, item_id)
);

CREATE TABLE open_item_watch_health (
    item_id TEXT PRIMARY KEY REFERENCES open_items(id) ON DELETE CASCADE,
    checks_without_progress INTEGER NOT NULL DEFAULT 0,
    last_progress_at REAL,
    last_checked_at REAL,
    escalated_at REAL,
    escalation_reason TEXT NOT NULL DEFAULT ''
);

CREATE TABLE "open_items" (
 id TEXT PRIMARY KEY,
 goal_key TEXT NOT NULL,
 text TEXT NOT NULL,
 done_when TEXT NOT NULL,
 next TEXT NOT NULL,
 waiting_on TEXT NOT NULL CHECK (waiting_on IN ('user','them','atlas','none')),
 check_at REAL,
 people_json TEXT NOT NULL DEFAULT '[]',
 status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','fulfilled','dropped','not_applicable')),
 monitoring TEXT NOT NULL DEFAULT 'active' CHECK (monitoring IN ('active','paused','stopped')),
 inactive_reason TEXT NOT NULL DEFAULT '',
 revision INTEGER NOT NULL DEFAULT 1,
 created_at REAL NOT NULL,
 updated_at REAL NOT NULL,
 origin_task_id TEXT,
 sources_json TEXT NOT NULL DEFAULT '[]',
 deadline REAL,
 check_reason TEXT NOT NULL DEFAULT ''
, notes TEXT NOT NULL DEFAULT '', check_origin TEXT, check_continues_task_id TEXT, check_request TEXT, check_limits_json TEXT, check_ends_at REAL, round_work INTEGER NOT NULL DEFAULT 0, taken_by_the_user INTEGER NOT NULL DEFAULT 0);

CREATE TABLE open_items_cleanup (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    task_id TEXT,
    started_at REAL NOT NULL,
    reported INTEGER NOT NULL DEFAULT 0 CHECK (reported IN (0, 1))
);

CREATE TABLE opportunity_declines (
 opportunity_key TEXT PRIMARY KEY,
 evidence_signature TEXT NOT NULL,
 declined_at REAL NOT NULL
);

CREATE TABLE owed_mac_coding_stops (
    job_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    give_up_at REAL NOT NULL
);

CREATE TABLE own_model_key (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    sealed BLOB NOT NULL,
    saved_at REAL NOT NULL,
    refused_at REAL,
    refused_said TEXT
, address TEXT, window_tokens INTEGER, acts INTEGER, sees INTEGER);

CREATE TABLE "page_asks" (
    kind TEXT NOT NULL CHECK (kind IN ('person', 'document', 'rolodex')),
    page_id TEXT NOT NULL,
    session_id TEXT NOT NULL UNIQUE REFERENCES sessions(id) ON DELETE CASCADE,
    PRIMARY KEY (kind, page_id)
);

CREATE TABLE page_suggestions (
    key TEXT PRIMARY KEY,
    -- JSON list of {icon, label, ask}; empty when Atlas found nothing worth asking.
    asks TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE passed_over (
    id INTEGER PRIMARY KEY,
    -- NULL for a source of no connection (a custom webhook's routine).
    connection_id TEXT REFERENCES connections(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    -- The kind of item: mail, a Slack thread, a Linear issue, an event, a file…
    source TEXT NOT NULL,
    item_id TEXT NOT NULL,
    -- Its thread, channel, calendar, drive or issue; '' when none.
    container TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    happened_at REAL NOT NULL,
    reason TEXT NOT NULL,
    recorded_at REAL NOT NULL,
    UNIQUE (connection_id, source, item_id, reason)
);

CREATE TABLE passkey_challenges (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    card_id TEXT NOT NULL REFERENCES approvals (id) ON DELETE CASCADE,
    -- The exact bytes the passkey signs: the card, its revision, the shop, amount and payment
    -- method, and a nonce.
    challenge BLOB NOT NULL,
    expires_at REAL NOT NULL,
    taken_at REAL
);

CREATE TABLE passkeys (
    device_id TEXT PRIMARY KEY,
    -- The key as a DER SubjectPublicKeyInfo; its private half never leaves the computer.
    public_key BLOB NOT NULL,
    -- es256: a P-256 key in a Mac's Secure Enclave; rs256: a Windows Hello key.
    algorithm TEXT NOT NULL CHECK (algorithm IN ('es256', 'rs256')),
    registered_at REAL NOT NULL
);

CREATE TABLE permission_levels (
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    level TEXT NOT NULL CHECK (level IN ('always_allow', 'auto_review', 'needs_approval')),
    -- Drafts off, on an action that makes drafts: its sends skip the draft card.
    drafts_off INTEGER NOT NULL CHECK (drafts_off IN (0, 1)),
    changed_at REAL NOT NULL,
    PRIMARY KEY (connection_id, action)
);

CREATE TABLE playbook_adoptions (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    playbook_id TEXT NOT NULL,
    preferences_json TEXT NOT NULL DEFAULT '{}',
    state_json TEXT NOT NULL DEFAULT '{}',
    adopted_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE proactive_observations (
 id TEXT PRIMARY KEY,
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 version TEXT NOT NULL,
 occurred_at REAL NOT NULL,
 received_at REAL NOT NULL,
 context_json TEXT NOT NULL,
 task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL, origin_kind TEXT NOT NULL DEFAULT 'event', admitted INTEGER NOT NULL DEFAULT 1 CHECK (admitted IN (0,1)), held_owners TEXT, context_kept INTEGER NOT NULL DEFAULT 1 CHECK (context_kept IN (0,1)), sequence INTEGER NOT NULL DEFAULT 0, closed_reason TEXT, waiting_reason TEXT, waiting_since REAL, stage TEXT NOT NULL DEFAULT 'admitted'
    CHECK (stage IN ('pending', 'waiting', 'held', 'admitted', 'cancelled')),
 UNIQUE(source,connection_id,resource,version)
);

CREATE TABLE projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at REAL NOT NULL
);

CREATE TABLE "prospect_lists" (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    ask TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL CHECK (length(source) BETWEEN 1 AND 80),
    search TEXT NOT NULL DEFAULT '{}',
    session_id TEXT REFERENCES sessions (id) ON DELETE SET NULL,
    tool_call_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);

CREATE TABLE prospect_rows (
    list_id TEXT NOT NULL REFERENCES prospect_lists (id) ON DELETE CASCADE,
    row INTEGER NOT NULL,
    name TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    -- The company's web address, as a domain.
    website TEXT NOT NULL DEFAULT '',
    place TEXT NOT NULL DEFAULT '',
    linkedin TEXT NOT NULL DEFAULT '',
    apollo_id TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    -- The app's word on the email ('verified', 'unavailable', ...).
    email_status TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    -- What research answered about the row, why, and where the answer came from.
    research_answer TEXT,
    research_why TEXT,
    research_source TEXT,
    kept INTEGER NOT NULL DEFAULT 1 CHECK (kept IN (0, 1)),
    crm_link TEXT, research_question TEXT, provider_record_id TEXT NOT NULL DEFAULT '', phone_status TEXT NOT NULL DEFAULT '', research_at REAL,
    PRIMARY KEY (list_id, row)
);

CREATE TABLE public_feeds (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    observed_at TEXT,
    etag TEXT,
    last_modified TEXT,
    snapshot TEXT
);

CREATE TABLE published_files (
    id TEXT PRIMARY KEY, task_id TEXT NOT NULL, session_id TEXT NOT NULL,
    reply_id INTEGER, name TEXT NOT NULL, kind TEXT NOT NULL, media_type TEXT NOT NULL,
    size INTEGER NOT NULL CHECK(size>=0), digest TEXT NOT NULL, created_at REAL NOT NULL
, source_path TEXT, copy_of TEXT);

CREATE TABLE question_attention (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 until_at REAL NOT NULL
, question_id TEXT);

CREATE TABLE reconnect_waits (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    PRIMARY KEY (task_id, connection_id)
);

CREATE TABLE recordings (
    id TEXT PRIMARY KEY,
    meeting_id TEXT NOT NULL REFERENCES meetings(id),
    metadata TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending', 'transcribing', 'ready', 'failed')),
    problem TEXT,
    turns TEXT NOT NULL DEFAULT '[]'
, speaker_bleed INTEGER NOT NULL DEFAULT 0);

CREATE TABLE rejected_notices (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    route TEXT NOT NULL,
    reason TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    status INTEGER NOT NULL,
    received_at REAL NOT NULL
);

CREATE TABLE rep_aliases (
    connection_id TEXT NOT NULL REFERENCES connections (id) ON DELETE CASCADE,
    address TEXT NOT NULL,
    PRIMARY KEY (connection_id, address)
);

CREATE TABLE "requested_actions" (
    action_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    -- What let it go with no card (store.requested_actions); NULL on a row kept before, and on a
    -- card that waits inside an Auto Review card, whose decision is the user's.
    allowed_by TEXT CHECK (
        allowed_by IN ('asked', 'rule', 'always_allow', 'auto_review', 'allowed_once')
    ),
    allowed_rule TEXT, shown_at REAL,
    UNIQUE(task_id,action_id)
);

CREATE TABLE research_charges (
    reservation_id TEXT PRIMARY KEY REFERENCES call_allowances(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    unit_bound INTEGER NOT NULL CHECK(unit_bound > 0),
    provider_units INTEGER CHECK(provider_units >= 0),
    unit_usd REAL NOT NULL CHECK(unit_usd > 0),
    rate_date TEXT NOT NULL,
    evidence TEXT
, run_id TEXT);

CREATE TABLE research_runs (
    approval_id TEXT NOT NULL REFERENCES researches (approval_id) ON DELETE CASCADE,
    -- Its place among the research's runs, from 1.
    part INTEGER NOT NULL,
    -- The companies it researches, as JSON: [{"item", "name", "domain", "rows": [n, ...]}].
    companies TEXT NOT NULL,
    -- waiting: not started; starting: asked Clay to start it, no answer yet; running: Clay gave
    -- its id; done: its results are on the rows; refused: Clay refused to start it; unknown: a
    -- start whose answer was lost, or a run Atlas stopped checking; not_run: never started.
    status TEXT NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'starting', 'running', 'done', 'refused', 'unknown',
                          'not_run')),
    run_id TEXT,
    started_at REAL,
    -- Once done: how many of its companies were answered, and how many Clay couldn't research.
    answered INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    -- Clay's words for a refused start or a failed company, or why it is unknown.
    problem TEXT,
    PRIMARY KEY (approval_id, part)
);

CREATE TABLE researches (
    approval_id TEXT PRIMARY KEY REFERENCES approvals (id) ON DELETE CASCADE,
    list_id TEXT NOT NULL,
    question TEXT NOT NULL,
    function_id TEXT NOT NULL,
    balance_before REAL,
    started_at REAL NOT NULL
, left_out INTEGER NOT NULL DEFAULT 0);

CREATE TABLE returned_cards (
 card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
 connection_id TEXT NOT NULL,
 returned_at REAL NOT NULL
);

CREATE TABLE review_source_guards (
 card_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE CASCADE,
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 invalidated INTEGER NOT NULL DEFAULT 0 CHECK(invalidated IN (0,1)),
 PRIMARY KEY(card_id,source,connection_id,resource)
);

CREATE TABLE reviewed_calls (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    task_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    -- What it was about in the call's own words: the routine's or skill's name, the Subagent's
    -- job; NULL for an action on the cloud computer.
    about TEXT,
    -- The page an action on the cloud computer left the browser on; NULL otherwise.
    url TEXT,
    -- Auto Review with no rule, one of the user's Allow automatically rules (its sentence in
    -- allowed_rule), the user's Allow on this call's own Auto Review card, or their Allow once on
    -- a call of its kind earlier in the turn.
    allowed_by TEXT NOT NULL CHECK (allowed_by IN ('auto_review', 'rule', 'yes', 'allowed_once')),
    allowed_rule TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE rolodex_embeddings (
    model_id TEXT NOT NULL,
    page_path TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (model_id, page_path)
);

CREATE TABLE rolodex_envelope_reads (
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    part TEXT NOT NULL CHECK (part IN ('mail', 'calendar')),
    -- When the connection this read is for was made: connected again, its gap is read again.
    connected_at REAL NOT NULL,
    reads_back_to REAL NOT NULL,
    -- The oldest time read back to so far, and where the next page of the read back starts.
    reached REAL,
    cursor TEXT,
    back_done INTEGER NOT NULL DEFAULT 0,
    -- When what is new was last read, once the read back is done.
    looked_at REAL NOT NULL DEFAULT 0,
    problem TEXT,
    PRIMARY KEY (connection_id, part)
);

CREATE TABLE "rolodex_forgotten" (
    id INTEGER PRIMARY KEY,
    names TEXT NOT NULL DEFAULT '[]',
    handles TEXT NOT NULL DEFAULT '[]',
    forgotten_at REAL NOT NULL,
    kind TEXT NOT NULL DEFAULT 'person'
        CHECK (kind IN ('person', 'company', 'group', 'deal', 'topic_page', 'words', 'topic'))
);

CREATE TABLE rolodex_glances_read (
    one INTEGER PRIMARY KEY CHECK (one = 1),
    read_to INTEGER NOT NULL
);

CREATE TABLE rolodex_item_people (
    connection_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    item_id TEXT NOT NULL,
    address TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL CHECK (role IN ('from', 'to', 'cc', 'bcc', 'organizer', 'attendee')), response TEXT NOT NULL DEFAULT ''
    CHECK (response IN ('', 'accepted', 'tentative', 'declined', 'needsAction')),
    PRIMARY KEY (connection_id, kind, item_id, address),
    FOREIGN KEY (connection_id, kind, item_id)
        REFERENCES rolodex_items (connection_id, kind, item_id) ON DELETE CASCADE
);

CREATE TABLE rolodex_items (
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('email', 'meeting')),
    -- The provider's id for the message, or for the meeting's occurrence.
    item_id TEXT NOT NULL,
    -- An email's thread; a meeting's series (its iCalendar UID), or its own id.
    thread TEXT NOT NULL,
    at REAL NOT NULL,
    subject TEXT NOT NULL,
    -- An email's sender, a meeting's organizer; and whether that is the user.
    sender TEXT NOT NULL DEFAULT '',
    from_user INTEGER NOT NULL DEFAULT 0, services_tab INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (connection_id, kind, item_id)
);

CREATE TABLE rolodex_notes (
    id TEXT PRIMARY KEY,
    -- Whom it is about: a page's path, or a name when Atlas found no page.
    about TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('person', 'company', 'group')),
    claim TEXT NOT NULL,
    -- The exact words the claim came from, and where they were (an email, a message, a chat).
    words TEXT NOT NULL,
    source TEXT NOT NULL,
    -- Who left it: a run the user's own words started, the memory upkeep from the user's words,
    -- or a run someone else's message started.
    left_by TEXT NOT NULL CHECK (left_by IN ('users_run', 'upkeep', 'outside_run')),
    session_id TEXT,
    task_id TEXT,
    left_at REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'applied', 'rejected')),
    -- The reading's reason, the reading's task and when it settled the note.
    why TEXT,
    settled_by TEXT,
    settled_at REAL
);

CREATE TABLE "rolodex_readings" (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('first_fill', 'nightly', 'documents', 'upload', 'glances')),
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    day TEXT NOT NULL,
    started_at REAL NOT NULL,
    mac_on_line INTEGER NOT NULL DEFAULT 0,
    noted INTEGER NOT NULL DEFAULT 0,
    uploads TEXT NOT NULL DEFAULT '[]',
    owed TEXT,
    glances_to INTEGER
, ended TEXT, ended_at REAL, spent_usd REAL CHECK (spent_usd IS NULL OR spent_usd >= 0), folders TEXT, check_task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL, check_spent_usd REAL
    CHECK (check_spent_usd IS NULL OR check_spent_usd >= 0));

CREATE TABLE rolodex_source_fills (
    source TEXT PRIMARY KEY,
    connected_at REAL NOT NULL,
    dones INTEGER NOT NULL CHECK (dones > 0)
);

CREATE TABLE rolodex_threads_read (
    task_id TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    thread_id TEXT NOT NULL,
    PRIMARY KEY (task_id, connection_id, thread_id)
);

CREATE TABLE rolodex_to_read (
    address TEXT PRIMARY KEY,
    -- Their newest item, kept as the envelopes are (rolodex_envelopes), so the list is read
    -- without adding up every item.
    last_at REAL NOT NULL DEFAULT 0,
    -- Every item up to this time is read for them.
    read_upto REAL NOT NULL DEFAULT 0,
    -- What the last reading that read them all decided: a page or not kept.
    outcome TEXT CHECK (outcome IS NULL OR outcome IN ('kept', 'not_kept')),
    -- The reading they are given to now, the threads it was given for them (JSON
    -- [[connection id, thread id]]) and the newest item it was given.
    given_to TEXT,
    given TEXT NOT NULL DEFAULT '[]',
    given_upto REAL NOT NULL DEFAULT 0,
    -- How many headings log.md had then: only a `not kept` heading after them settles them.
    given_log INTEGER NOT NULL DEFAULT 0,
    -- Readings given them that didn't read them all, since `tries_upto` (their newest item then).
    tries INTEGER NOT NULL DEFAULT 0,
    tries_upto REAL NOT NULL DEFAULT 0
, kept_at REAL NOT NULL DEFAULT 0);

CREATE TABLE round_slots (
    occurrence TEXT PRIMARY KEY,
    slot_at REAL NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('skipped', 'missed')),
    reason TEXT NOT NULL,
    recorded_at REAL NOT NULL
);

CREATE TABLE rounds (
    occurrence TEXT PRIMARY KEY,
    slot_at REAL NOT NULL,
    task_id TEXT REFERENCES tasks (id) ON DELETE SET NULL,
    started_at REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    noted_at REAL
, apps_json TEXT NOT NULL DEFAULT '[]');

CREATE TABLE routine_automation (
 routine_id TEXT PRIMARY KEY REFERENCES routines(id),
 subject TEXT NOT NULL,
 reason TEXT NOT NULL,
 goal TEXT NOT NULL,
 scope_json TEXT NOT NULL,
 match_key TEXT NOT NULL,
 explicit_timing INTEGER NOT NULL DEFAULT 0 CHECK (explicit_timing IN (0,1)),
 completion_condition TEXT NOT NULL DEFAULT '',
 until_at REAL,
 unbounded INTEGER NOT NULL DEFAULT 0 CHECK (unbounded IN (0,1)),
 state TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active','paused','stopped','completed','expired'))
);

CREATE TABLE routine_cards (
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    routine_id TEXT NOT NULL REFERENCES routines (id) ON DELETE CASCADE,
    shown_at REAL NOT NULL,
    PRIMARY KEY (session_id, routine_id)
);

CREATE TABLE routine_controls (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    state TEXT NOT NULL CHECK (state IN ('paused','stopped'))
);

CREATE TABLE routine_fixed (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    fixed_at REAL NOT NULL
);

CREATE TABLE "routine_folders" (
    folder TEXT NOT NULL COLLATE NOCASE,
    routine_id TEXT NOT NULL PRIMARY KEY,
    named_at REAL NOT NULL
);

CREATE TABLE routine_memory (
 routine_id TEXT PRIMARY KEY REFERENCES routines(id),
 scope TEXT NOT NULL DEFAULT '',
 previous_result TEXT NOT NULL DEFAULT '',
 previous_task_id TEXT,
 last_success_at REAL,
 progress_json TEXT NOT NULL DEFAULT '{}'
, observed_snapshot TEXT, handled_snapshot TEXT);

CREATE TABLE routine_origins (
 routine_id TEXT NOT NULL REFERENCES routines(id),
 creator_task_id TEXT NOT NULL,
 owner_task_id TEXT NOT NULL,
 source_routine_id TEXT REFERENCES routines(id),
 dispatch_key TEXT NOT NULL UNIQUE,
 request TEXT NOT NULL,
 trigger TEXT NOT NULL,
 created_at REAL NOT NULL, active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
 PRIMARY KEY (routine_id,creator_task_id)
);

CREATE TABLE "routine_progress" (
 task_id TEXT PRIMARY KEY REFERENCES execution_cards(task_id) ON DELETE CASCADE,
 progress_json TEXT NOT NULL DEFAULT '{}',
 quiet INTEGER NOT NULL DEFAULT 0,
 observation TEXT
);

CREATE TABLE routine_projects (
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    PRIMARY KEY(routine_id, project_id)
);

CREATE TABLE "routine_proposals" (
    id TEXT PRIMARY KEY,
    session_id TEXT,
    definition TEXT NOT NULL,
    expected_revision INTEGER,
    next_at REAL,
    state TEXT NOT NULL CHECK(state IN ('pending','accepted','cancelled','superseded')),
    routine_id TEXT,
    created_at REAL NOT NULL,
    checks_json TEXT NOT NULL DEFAULT '[]'
, change TEXT NOT NULL DEFAULT 'save'
    CHECK(change IN ('save','delete')), previous TEXT);

CREATE TABLE routine_retries (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 attempts INTEGER NOT NULL,
 next_at REAL NOT NULL,
 reason TEXT NOT NULL
);

CREATE TABLE routine_rewrites (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    -- Failed tries so far; one that keeps failing stops being tried (`routine_rewrites.MOST_TRIES`).
    tries INTEGER NOT NULL DEFAULT 0 CHECK (tries >= 0),
    -- When it was settled, rewritten or kept as it was; NULL while it waits.
    finished_at REAL,
    outcome TEXT CHECK (outcome IN ('rewritten', 'kept')),
    CHECK ((finished_at IS NULL) = (outcome IS NULL))
);

CREATE TABLE routine_run_changes (
 routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
 occurrence TEXT NOT NULL,
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 what_changed TEXT NOT NULL,
 attached_at REAL NOT NULL,
 PRIMARY KEY (routine_id, occurrence)
);

CREATE TABLE routine_run_starts (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 because TEXT NOT NULL,
 what_changed TEXT,
 built_at REAL
);

CREATE TABLE routine_runs (
 routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
 task_id TEXT UNIQUE REFERENCES tasks(id) ON DELETE SET NULL,
 scheduled_at REAL NOT NULL, occurrence TEXT NOT NULL, skip_reason TEXT,
 UNIQUE(routine_id,occurrence)
);

CREATE TABLE routine_schedule_dispatches (
    dispatch_key TEXT PRIMARY KEY,
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE
);

CREATE TABLE routine_stopped_by_its_run (
 routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
 task_id TEXT NOT NULL
);

CREATE TABLE routine_stuck (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    reason TEXT NOT NULL,
    fix TEXT NOT NULL CHECK (fix IN ('connect', 'take_over', 'try_again', 'answer')),
    connector TEXT,
    question TEXT,
    stuck_at REAL NOT NULL
);

CREATE TABLE routine_suggestions (
    id TEXT PRIMARY KEY,
    dismissed_at REAL,
    routine_id TEXT
);

CREATE TABLE "routines" (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    instruction TEXT NOT NULL,
    schedule TEXT,
    timezone TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    next_at REAL,
    max_delay_seconds INTEGER NOT NULL DEFAULT 3600,
    deleted INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    requirements_json TEXT NOT NULL DEFAULT '{}',
    monitoring_json TEXT NOT NULL DEFAULT 'null',
    workflow_json TEXT NOT NULL DEFAULT 'null',
    delivery TEXT NOT NULL DEFAULT 'deliverable' CHECK(delivery IN ('updates','deliverable','reminder')),
    deliver_at REAL,
    follows_rep INTEGER NOT NULL DEFAULT 1, origin TEXT NOT NULL DEFAULT 'routine'
  CHECK (origin IN ('routine','task_continuation','atlas_initiated')), continues_task_id TEXT, chat_session_id TEXT, trigger_json TEXT NOT NULL DEFAULT '{}', ends_at REAL, converted_instruction TEXT, timing TEXT CHECK (timing IN ('exact', 'flexible')), early_minutes INTEGER CHECK (early_minutes >= 0), late_minutes INTEGER CHECK (late_minutes >= 0), description TEXT, description_tries INTEGER NOT NULL DEFAULT 0
    CHECK (description_tries >= 0), round_work INTEGER NOT NULL DEFAULT 0, muted INTEGER NOT NULL DEFAULT 0, stop_reason TEXT, stop_note TEXT,
    CHECK (schedule IS NOT NULL OR next_at IS NOT NULL OR enabled=0
        OR requirements_json LIKE '%linear.issue:%'
        OR requirements_json LIKE '%custom.webhook%'
        OR json_array_length(json_extract(requirements_json,'$.event_selectors'))>0
        OR id IN ('brief:morning','brief:pre','brief:post'))
);

CREATE TABLE run_marks (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    comment TEXT,
    PRIMARY KEY (run_id, name)
);

CREATE TABLE run_texts (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    PRIMARY KEY (run_id, fingerprint)
) WITHOUT ROWID;

CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    task_id TEXT,
    trigger TEXT NOT NULL,
    toolset TEXT NOT NULL,
    surface TEXT,
    prompt_version TEXT,
    model TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    ending TEXT CHECK (ending IN (
        'answered', 'waiting', 'stopped', 'yielded', 'failed', 'superseded', 'cancelled', 'crashed'
    )),
    -- Why it waits (the task's wait reason) or what failed, in the words the task recorded.
    detail TEXT,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0
, parent_run_id TEXT, routine_id TEXT, occurrence TEXT, start TEXT, outcome TEXT, outcome_reason TEXT);

CREATE TABLE saved_drafts (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    account TEXT NOT NULL,
    recipients TEXT NOT NULL,
    subject TEXT NOT NULL,
    at REAL NOT NULL
, connection_id TEXT, thread_id TEXT, draft_id TEXT, draft_version TEXT);

CREATE TABLE saved_login_rows (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    source TEXT NOT NULL CHECK (source IN ('vault', '1password', 'bitwarden')),
    -- The Vault login filled; null for a password manager's.
    vault_entry TEXT,
    -- The page's origin, the login's name as the user knows it, and, on an ask, the origins it
    -- was saved for (JSON) and the fill the model asked for: each field's fill reference and
    -- target (JSON), never a value.
    origin TEXT NOT NULL,
    title TEXT NOT NULL,
    saved_for TEXT NOT NULL DEFAULT '[]',
    fields TEXT NOT NULL DEFAULT '[]',
    state TEXT NOT NULL
        CHECK (state IN ('asking', 'filling', 'filled', 'failed', 'declined', 'ended')),
    reason TEXT NOT NULL DEFAULT '',
    asked_at REAL NOT NULL,
    settled_at REAL,
    UNIQUE (session_id, tool_call_id)
);

CREATE TABLE "screen_endings" (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ask TEXT NOT NULL,
    ending TEXT NOT NULL CHECK(ending IN ('done', 'skipped', 'closed', 'expired')),
    ended_at REAL NOT NULL,
    PRIMARY KEY(session_id, ask)
);

CREATE TABLE screen_hand_overs (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    holding INTEGER NOT NULL CHECK(holding IN (0, 1)),
    task_id TEXT,
    asks TEXT NOT NULL DEFAULT '[]'
, opened_at REAL NOT NULL DEFAULT 0);

CREATE TABLE "secret_requests" (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL CHECK (state IN ('waiting', 'saved', 'declined', 'ended')),
    asked_at REAL NOT NULL,
    settled_at REAL
);

CREATE TABLE secure_forms (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    -- The page's origin from the address bar, the card's title, and what was asked: each field's
    -- id, label, kind, whether it is secret, and its target on the page (JSON).
    origin TEXT NOT NULL,
    reason TEXT NOT NULL,
    fields TEXT NOT NULL,
    login INTEGER NOT NULL DEFAULT 0,
    submit_after_fill INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'waiting'
        CHECK (state IN ('waiting', 'filled', 'declined', 'on_screen', 'ended')),
    asked_at REAL NOT NULL,
    settled_at REAL,
    -- Once filled: each field's id, status and the service's words (JSON), and whether Enter was
    -- pressed after a one-field code.
    receipt TEXT,
    submitted INTEGER NOT NULL DEFAULT 0, password_rules TEXT NOT NULL DEFAULT '', saved TEXT CHECK (saved IN ('vault', 'once')), vault_entry TEXT, submission_started_at REAL,
    UNIQUE (session_id, tool_call_id)
);

CREATE TABLE sends_not_made_again (
 card_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE CASCADE,
 task_id TEXT,
 at REAL NOT NULL,
 UNIQUE(card_id, task_id)
);

CREATE TABLE sent_files (
    file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    sent_at REAL NOT NULL
);

CREATE TABLE sent_messages (
    session_id TEXT NOT NULL,
    client_message_id TEXT NOT NULL,
    message_id INTEGER NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('streaming', 'redirected', 'steered')),
    PRIMARY KEY (session_id, client_message_id)
);

CREATE TABLE "sessions" (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL CHECK (source IN ('chat', 'compose', 'job', 'event', 'round')),
    title TEXT,
    title_source TEXT CHECK (title_source IN ('derived', 'llm', 'rep')),
    system_prompt_hash TEXT REFERENCES frozen_texts (hash),
    -- The pinned tools[] JSON array, so a session resends identical tool bytes.
    tools_hash TEXT REFERENCES frozen_texts (hash),
    model TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    end_reason TEXT,
    last_activity_at REAL NOT NULL,
    message_count INTEGER NOT NULL DEFAULT 0,
    tool_call_count INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    instructions TEXT,
    tool_catalog_hash TEXT REFERENCES frozen_texts (hash),
    prompt_version TEXT,
    surface TEXT
, title_tries INTEGER NOT NULL DEFAULT 0 CHECK (title_tries >= 0), area TEXT
    CHECK (area IN ('make', 'sales', 'marketing', 'finance', 'operations')), starter TEXT, area_from TEXT CHECK (area_from IN ('user', 'atlas')));

CREATE TABLE sign_in_flows (
    state_sha256 TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    verifier TEXT NOT NULL,
    redirect_uri TEXT NOT NULL,
    started_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    at TEXT,
    settings_json TEXT NOT NULL DEFAULT '{}',
    admin_link TEXT
);

CREATE TABLE sign_in_name (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL
);

CREATE TABLE skill_embeddings (
    model_id TEXT NOT NULL,
    skill_name TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (model_id, skill_name)
);

CREATE TABLE source_account_reviews (
 provider TEXT NOT NULL,
 account_key TEXT NOT NULL,
 grants TEXT NOT NULL,
 covered_at REAL NOT NULL,
 PRIMARY KEY(provider, account_key)
);

CREATE TABLE source_bootstraps (
 connection_id TEXT PRIMARY KEY REFERENCES connections(id) ON DELETE CASCADE,
 grants TEXT NOT NULL
);

CREATE TABLE source_observation_clock (
 id INTEGER PRIMARY KEY CHECK(id=1),
 sequence INTEGER NOT NULL
);

CREATE TABLE source_observation_watermarks (
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 sequence INTEGER NOT NULL,
 PRIMARY KEY(source,connection_id,resource)
);

CREATE TABLE source_positions (
 connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
 product TEXT NOT NULL,
 marker TEXT,
 cursor TEXT,
 next_at REAL NOT NULL DEFAULT 0,
 last_observed_at REAL,
 problem TEXT, catchup_after REAL, catchup_before REAL, catchup_marker TEXT, failures INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(connection_id,product)
);

CREATE TABLE source_wakes (
 connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
 product TEXT NOT NULL,
 generation INTEGER NOT NULL,
 acknowledged INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(connection_id,product)
);

CREATE TABLE spoken_approval_confirms (
    id TEXT PRIMARY KEY,
    card_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE CASCADE,
    content_revision INTEGER NOT NULL,
    effect TEXT NOT NULL,
    lit TEXT NOT NULL CHECK (lit IN ('arrival', 'opened', 'drafted')),
    expires_at REAL NOT NULL,
    used_at REAL
);

CREATE TABLE spoken_approval_counts (
    kind TEXT PRIMARY KEY,
    confirmed INTEGER NOT NULL CHECK (confirmed BETWEEN 0 AND 3)
);

CREATE TABLE status_cards (task_id TEXT PRIMARY KEY);

CREATE TABLE stopped_checks (
    key TEXT PRIMARY KEY,
    stopped_at REAL NOT NULL
);

CREATE TABLE stuck_cards (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    stuck_task_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    fix TEXT NOT NULL CHECK (fix IN ('connect', 'take_over', 'try_again', 'apply')),
    stuck_at REAL NOT NULL,
    -- The connector Connect opens (a provider id, such as hubspot); null for any other fix.
    connector TEXT,
    -- Whether the card's message is the words Atlas wrote for this stuck card (proactive_result
    -- it, so they never come back as a result. An engine-made stuck card leaves the card's message
    -- as it was.
    said INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE subagent_model (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    mode TEXT NOT NULL CHECK (mode IN ('subscription', 'provider')),
    subscription TEXT CHECK (subscription IN ('claude', 'chatgpt')),
    provider TEXT,
    model TEXT NOT NULL,
    sealed BLOB,
    saved_at REAL NOT NULL,
    refused_at REAL,
    refused_said TEXT,
    address TEXT,
    window_tokens INTEGER,
    acts INTEGER,
    sees INTEGER,
    effort TEXT CHECK (effort IN ('low', 'medium', 'high', 'max'))
);

CREATE TABLE suggestion_events (
    id INTEGER PRIMARY KEY,
    event TEXT NOT NULL CHECK (event IN ('shown', 'picked')),
    place_kind TEXT NOT NULL,
    place_id TEXT NOT NULL,
    label TEXT NOT NULL,
    said TEXT NOT NULL,
    -- A pick's whole ask and how it was made; NULL for a suggestion shown.
    ask TEXT,
    how TEXT CHECK (how IN ('click', 'voice')),
    day TEXT NOT NULL,
    at REAL NOT NULL
);

CREATE TABLE takes (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    app TEXT,
    text TEXT NOT NULL,
    outcome TEXT,
    audio_ms INTEGER NOT NULL,
    finish_ms INTEGER NOT NULL
);

CREATE TABLE task_authority (
    id INTEGER PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    instruction TEXT NOT NULL,
    created_at REAL NOT NULL
, input_kind TEXT NOT NULL DEFAULT 'spoken'
    CHECK (input_kind IN ('typed', 'spoken')));

CREATE TABLE task_checkpoint_attempts (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    generation INTEGER NOT NULL,
    revision TEXT NOT NULL,
    attempts INTEGER NOT NULL,
    PRIMARY KEY (task_id,generation,revision)
);

CREATE TABLE task_checkpoints (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    generation INTEGER NOT NULL,
    instruction_revision TEXT NOT NULL,
    coverage TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (task_id,generation)
);

CREATE TABLE task_cleanup (
 task_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, trigger TEXT NOT NULL,
 epoch INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, retry_at REAL NOT NULL DEFAULT 0
);

CREATE TABLE task_fences (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    why TEXT NOT NULL,
    fenced_at REAL NOT NULL
);

CREATE TABLE task_folders (
    folder TEXT PRIMARY KEY COLLATE NOCASE,
    session_id TEXT NOT NULL UNIQUE,
    named_at REAL NOT NULL
);

CREATE TABLE task_notifications (
 id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 session_id TEXT NOT NULL, kind TEXT NOT NULL, heading TEXT NOT NULL, created_at REAL NOT NULL,
 delivered INTEGER NOT NULL DEFAULT 0, device_id TEXT, lease_until REAL NOT NULL DEFAULT 0
, card_id TEXT REFERENCES approvals(id) ON DELETE CASCADE, unasked INTEGER NOT NULL DEFAULT 0, settlement_checked INTEGER NOT NULL DEFAULT 0, settlement_task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL, settlement_attempts INTEGER NOT NULL DEFAULT 0, writes_first INTEGER NOT NULL DEFAULT 0);

CREATE TABLE task_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    operation TEXT NOT NULL
, revision TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '', failed INTEGER NOT NULL DEFAULT 0, changes INTEGER NOT NULL DEFAULT 0, refused TEXT CHECK (refused IN ('call','tool')));

CREATE TABLE task_resumes (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL,
    next_at REAL NOT NULL
);

CREATE TABLE task_retries (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL,
    next_at REAL NOT NULL
);

CREATE TABLE task_retry_starts (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    failed_at REAL NOT NULL
);

CREATE TABLE task_revocation_tries (
  task_id TEXT NOT NULL,
  epoch INTEGER NOT NULL,
  tries INTEGER NOT NULL,
  retry_at REAL NOT NULL,
  PRIMARY KEY(task_id, epoch),
  FOREIGN KEY(task_id, epoch) REFERENCES task_revocations(task_id, epoch) ON DELETE CASCADE
);

CREATE TABLE task_revocations (task_id TEXT NOT NULL, epoch INTEGER NOT NULL, session_id TEXT NOT NULL, trigger TEXT NOT NULL, PRIMARY KEY(task_id,epoch));

CREATE TABLE task_source_origins (
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 sequence INTEGER NOT NULL,
 PRIMARY KEY(task_id,source,connection_id,resource)
);

CREATE TABLE task_source_snapshots (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 sequence INTEGER
);

CREATE TABLE task_sources (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at REAL NOT NULL
, source_refs TEXT);

CREATE TABLE task_step_receipts (
    task_id TEXT NOT NULL,
    call_id TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('completed','failed')),
    receipt TEXT NOT NULL,
    original_output TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY(task_id,call_id),
    FOREIGN KEY(task_id,call_id) REFERENCES task_steps(task_id,call_id) ON DELETE CASCADE
);

CREATE TABLE task_steps (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    call_id TEXT NOT NULL,
    name TEXT NOT NULL,
    arguments TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('started','completed','uncertain')),
    output TEXT,
    PRIMARY KEY(task_id,call_id)
);

CREATE TABLE task_todos (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL CHECK (revision > 0),
    items_json TEXT NOT NULL
, updated_at REAL NOT NULL DEFAULT 0);

CREATE TABLE "tasks" (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL,
    instruction TEXT NOT NULL,
    trigger TEXT NOT NULL,
    toolset TEXT NOT NULL,
    parent_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    delegation_key TEXT UNIQUE,
    status TEXT NOT NULL CHECK(status IN ('ready','running','waiting','completed','failed','stopped')),
    wait_reason TEXT,
    result TEXT NOT NULL DEFAULT '',
    stop_requested INTEGER NOT NULL DEFAULT 0,
    owner TEXT,
    epoch INTEGER NOT NULL DEFAULT 0,
    lease_until REAL NOT NULL DEFAULT 0,
    iterations INTEGER NOT NULL DEFAULT 0,
    spent_usd REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    superseded INTEGER NOT NULL DEFAULT 0,
    last_notice TEXT,
    queue_order INTEGER NOT NULL DEFAULT 0,
    paused_by_routine TEXT,
    batch INTEGER,
    reported INTEGER NOT NULL DEFAULT 0,
    reporting INTEGER NOT NULL DEFAULT 0,
    calls_since_direction INTEGER NOT NULL DEFAULT 0,
    parent_told TEXT NOT NULL DEFAULT '',
    spend_cap_usd REAL CHECK (spend_cap_usd IS NULL OR spend_cap_usd >= 0),
    subagent_type TEXT CHECK (subagent_type IN (
        'executor', 'knowledgeWork', 'computerUse', 'userComputerUse',
        'watchVideo', 'videoReview', 'listenAudio', 'clone', 'proactiveResearcher',
        'routineRun', 'openItemCheck', 'brief', 'financial'
    )),
    description TEXT NOT NULL DEFAULT '',
    readonly INTEGER NOT NULL DEFAULT 0 CHECK (readonly IN (0, 1)),
    round_work INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE text_sends_without_asking (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    turned_on_at REAL NOT NULL
);

CREATE TABLE thread_touches (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    thread TEXT NOT NULL,
    PRIMARY KEY (task_id, connection_id, thread)
);

CREATE TABLE trace_call_texts (
    call_id TEXT NOT NULL REFERENCES trace_calls(id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    PRIMARY KEY (call_id, fingerprint)
) WITHOUT ROWID;

CREATE TABLE trace_calls (
    id TEXT PRIMARY KEY,
    run_id TEXT REFERENCES runs(id) ON DELETE CASCADE,
    -- The usage kind its caller recorded it as (`store.usage.Task`); NULL until it does.
    kind TEXT,
    message_id INTEGER,
    model TEXT NOT NULL,
    request TEXT NOT NULL,
    output TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL CHECK (status IN ('going', 'answered', 'failed', 'cut')),
    error_status INTEGER,
    error_code TEXT,
    error_message TEXT,
    started_at REAL NOT NULL,
    first_token_at REAL,
    ended_at REAL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0
, job_run_id INTEGER, coding_job_id TEXT, copied_at REAL, runs_own INTEGER NOT NULL DEFAULT 0, redirected INTEGER NOT NULL DEFAULT 0);

CREATE TABLE trace_copies (
    trace_id TEXT PRIMARY KEY,
    sent_at REAL NOT NULL
, uncertain_at REAL);

CREATE TABLE trace_experiments (
    trace_id TEXT PRIMARY KEY,
    source_run_id TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE trace_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    what TEXT NOT NULL
        CHECK (what IN ('run', 'job', 'delete', 'expire', 'score', 'coding_job', 'side', 'tool')),
    run_id TEXT,
    job_run_id INTEGER,
    trace_ids TEXT,
    mark TEXT,
    queued_at REAL NOT NULL,
    next_at REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    refused_at REAL,
    -- A 'coding_job' item's coding job; a 'side' item's model call or a 'tool' item's tool call.
    coding_job_id TEXT,
    call_id TEXT,
    -- A refused 'coding_job' item: the calls (JSON ids) its refused export carried, which an
    -- Admin's discard gives up on, and no call of the job made after.
    refused_calls TEXT
);

CREATE TABLE trace_texts (
    fingerprint TEXT PRIMARY KEY,
    text TEXT NOT NULL
);

CREATE TABLE trace_tool_calls (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    call_id TEXT NOT NULL,
    name TEXT NOT NULL,
    arguments TEXT NOT NULL,
    output TEXT NOT NULL,
    ok INTEGER NOT NULL,
    -- The tool said it worked, but its result says it failed (an error inside it).
    failed_in_its_result INTEGER NOT NULL,
    summary TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL NOT NULL, ends_run INTEGER NOT NULL DEFAULT 0, copied_at REAL,
    PRIMARY KEY (run_id, call_id)
);

CREATE TABLE trail_seen (
    id TEXT PRIMARY KEY,
    seen_at REAL NOT NULL
);

CREATE TABLE tried_models (
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    runs INTEGER NOT NULL CHECK (runs IN (0, 1)),
    tried_at REAL NOT NULL,
    PRIMARY KEY (provider, model)
) WITHOUT ROWID;

CREATE TABLE "usage" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    task TEXT NOT NULL
        CHECK (task IN (
            'run', 'task_checkpoint', 'title', 'compression_summary', 'memory_review', 'your_voice', 'vision', 'request_scope', 'llm_wiki', 'rolodex',
            'routine_reading', 'app_act_reading', 'draft_revising', 'routine_filter', 'routine_rewrite', 'auto_review',
            'memory_upkeep', 'skill_review', 'write_up', 'coding_job', 'lessons_review', 'ambient_decision', 'status_line'
        )),
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    cached_tokens INTEGER NOT NULL,
    cache_write_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    reasoning_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    created_at REAL NOT NULL,
    message_id INTEGER,
    call_id TEXT
);

CREATE TABLE user_references (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('link', 'file', 'text')),
    title TEXT NOT NULL,
    url TEXT,
    content TEXT,
    note TEXT NOT NULL DEFAULT '',
    topics_json TEXT NOT NULL DEFAULT '[]',
    file_name TEXT,
    file_relpath TEXT,
    bytes INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE vault_entries (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('contact', 'login')),
    sealed BLOB NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
, signing_up_in TEXT);

CREATE TABLE vault_key (
    only INTEGER PRIMARY KEY CHECK (only = 1),
    vault_id TEXT NOT NULL,
    key_check BLOB NOT NULL
);

CREATE TABLE vault_new_passwords (
    entry_id TEXT NOT NULL REFERENCES vault_entries (id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    sealed BLOB NOT NULL,
    held_at REAL NOT NULL,
    PRIMARY KEY (entry_id, session_id)
);

CREATE TABLE "video_answers" (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    file_id TEXT NOT NULL REFERENCES message_files(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    answer TEXT,
    asked_at REAL NOT NULL,
    PRIMARY KEY (task_id, file_id)
);

CREATE TABLE voice_memo_audio (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    segment INTEGER NOT NULL CHECK(segment >= 0),
    voice TEXT NOT NULL,
    audio BLOB NOT NULL,
    made_at REAL NOT NULL,
    PRIMARY KEY(session_id, tool_call_id, segment, voice)
);

CREATE TABLE watched_stuck_cards (
    key TEXT PRIMARY KEY,
    since REAL NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL
);

CREATE TABLE web_monitors (
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    watch TEXT NOT NULL,
    monitor_id TEXT NOT NULL,
    PRIMARY KEY (routine_id, watch)
);

CREATE TABLE website_clocks (
    device_id TEXT PRIMARY KEY,
    timezone TEXT NOT NULL,
    since REAL NOT NULL
);

CREATE TABLE write_up_crm (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    updates INTEGER NOT NULL CHECK (updates IN (0, 1)),
    at REAL NOT NULL
);

CREATE TABLE write_up_parts (
    write_up_id TEXT PRIMARY KEY REFERENCES briefs (id) ON DELETE CASCADE,
    state TEXT NOT NULL CHECK (state IN ('ready', 'failed')),
    summary TEXT NOT NULL DEFAULT '',
    -- JSON lists of strings: what was decided, what could go wrong.
    decisions TEXT NOT NULL DEFAULT '[]',
    risks TEXT NOT NULL DEFAULT '[]',
    -- JSON list of {section, line}: what the transcript doesn't back, taken out.
    unbacked TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL
, moments TEXT, asks TEXT, tries INTEGER NOT NULL DEFAULT 1, retry_at REAL);

CREATE TABLE write_up_verdicts (
    write_up_id TEXT PRIMARY KEY REFERENCES briefs (id) ON DELETE CASCADE,
    verdict TEXT NOT NULL CHECK (verdict IN ('up', 'down')),
    note TEXT,
    at REAL NOT NULL
);

CREATE TABLE youtube_key_projects (fingerprint TEXT PRIMARY KEY, project TEXT NOT NULL);

CREATE TABLE youtube_quota_requests (
    id TEXT PRIMARY KEY,
    project TEXT NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    quota_day TEXT NOT NULL,
    bucket TEXT NOT NULL CHECK(bucket IN ('search','other')),
    units INTEGER NOT NULL CHECK(units > 0)
);

CREATE VIEW chat_messages_search_src AS
WITH sources AS (
    SELECT m.*,
        (SELECT call.value FROM messages AS assistant, json_each(assistant.tool_calls) AS call
         WHERE assistant.session_id = m.session_id AND assistant.id < m.id
           AND assistant.role = 'assistant'
           AND json_extract(assistant.chat_display_metadata, '$.private') = 1
           AND json_extract(call.value, '$.call_id') = m.tool_call_id
         ORDER BY assistant.id DESC LIMIT 1) AS private_call
    FROM messages AS m
), sends AS (
    SELECT *, CASE
        WHEN json_extract(private_call, '$.name') = 'SendToUser'
            THEN json_extract(private_call, '$.arguments')
        WHEN json_extract(private_call, '$.name') IN ('CallDynamicTool', 'tool_call')
             AND json_valid(json_extract(private_call, '$.arguments')) THEN
            CASE WHEN coalesce(
                json_extract(json_extract(private_call, '$.arguments'), '$.toolName'),
                json_extract(json_extract(private_call, '$.arguments'), '$.name')
            ) = 'SendToUser'
                THEN json_extract(json_extract(private_call, '$.arguments'), '$.arguments')
            END
        END AS send_arguments
    FROM sources
)
SELECT id,
    CASE
        WHEN json_extract(display_metadata, '$.hidden') = 1 THEN ''
        WHEN role = 'assistant' AND json_extract(chat_display_metadata, '$.private') = 1
            THEN CASE WHEN json_extract(chat_display_metadata, '$.sent') = 1
                      THEN content ELSE '' END
        WHEN role = 'tool' AND private_call IS NOT NULL THEN
            CASE WHEN json_extract(display_metadata, '$.ok') = 1
                      AND json_valid(send_arguments)
                 THEN CASE WHEN coalesce(json_extract(send_arguments, '$.type'), 'text')
                            IN ('text', 'attachment')
                           THEN coalesce(json_extract(send_arguments, '$.content'), '')
                           ELSE '' END
                 ELSE '' END
        WHEN role = 'tool' THEN substr(content, 1, 8192)
        ELSE content
    END AS content
FROM sends;

CREATE VIEW financial_followed AS
SELECT f.card_key FROM financial_cards f
WHERE f.state NOT IN ('stopped','ignored','blocked')
AND CASE f.kind
  WHEN 'approval' THEN EXISTS (SELECT 1 FROM approvals a WHERE a.id=f.card_id AND a.status='pending')
  ELSE NOT EXISTS (SELECT 1 FROM status_cards s WHERE s.task_id=f.card_id)
   AND NOT EXISTS (SELECT 1 FROM execution_attention x WHERE x.task_id=f.card_id AND x.declined=1)
END;

CREATE VIEW messages_fts_src AS
    SELECT m.id,
           CASE WHEN m.role = 'tool' THEN substr(m.content, 1, 8192) ELSE m.content END AS content,
           m.tool_name,
           m.tool_calls,
           (SELECT s.title FROM sessions s WHERE s.id = m.session_id) AS title
    FROM messages m;

CREATE INDEX action_reviews_task ON action_reviews(task_id);

CREATE INDEX ambient_decisions_at ON ambient_decisions(decided_at);

CREATE INDEX answered_requests_by_time ON answered_requests (accepted_at);

CREATE INDEX approvals_by_session ON approvals (session_id, tool_call_id);

CREATE INDEX auto_review_blocks_by_call ON auto_review_blocks (task_id, tool);

CREATE INDEX auto_review_blocks_denied ON auto_review_blocks (session_id, tool)
    WHERE decision = 'denied';

CREATE INDEX automatic_routine_matches ON routine_automation(match_key);

CREATE INDEX background_commands_by_task ON background_commands(task_id);

CREATE INDEX background_commands_unended ON background_commands(started_at)
WHERE dropped = 0 AND outcome IS NULL;

CREATE INDEX brief_notes_by_brief ON brief_notes (brief, at);

CREATE INDEX briefs_by_source_recording ON briefs(source_recording_id);

CREATE INDEX briefs_by_task ON briefs(task_id);

CREATE INDEX briefs_meeting ON briefs(meeting_id, created_at);

CREATE INDEX campaign_operations_call ON campaign_operations(task_id,call_id);

CREATE INDEX card_seen_by_time ON card_seen (seen_at);

CREATE INDEX chat_question_answers_by_session ON chat_question_answers(session_id);

CREATE INDEX coding_job_repositories_by_task ON coding_job_repositories(task_id);

CREATE INDEX coding_job_tokens_by_job ON coding_job_tokens (job_id);

CREATE INDEX coding_job_tokens_by_task ON coding_job_tokens (task_id);

CREATE INDEX coding_jobs_by_task ON coding_jobs(task_id);

CREATE INDEX coding_jobs_unended ON coding_jobs(started_at) WHERE dropped = 0 AND outcome IS NULL;

CREATE INDEX coordinator_reports_waiting ON coordinator_reports(decision, claimed_by);

CREATE INDEX demonstrations_session ON demonstrations(session_id, started_at);

CREATE INDEX derived_routines_by_creator ON routine_origins(creator_task_id);

CREATE INDEX derived_routines_by_parent ON routine_origins(source_routine_id);

CREATE INDEX desktop_beats_by_session ON desktop_beats(session_id, at);

CREATE INDEX desktop_beats_by_time ON desktop_beats(at);

CREATE INDEX device_action_source ON device_action_receipts(device_id,connector,resource);

CREATE UNIQUE INDEX discovery_outcome ON discovery_findings(outcome_id) WHERE outcome_id!='';

CREATE INDEX doc_versions_file ON doc_versions(file_id) WHERE file_id IS NOT NULL;

CREATE INDEX environment_problems_by_fingerprint
    ON environment_problems (fingerprint, last_reported_at DESC);

CREATE INDEX environment_problems_by_reported
    ON environment_problems (first_reported_at DESC);

CREATE INDEX execution_cards_by_open_item ON execution_cards(open_item_id)
WHERE open_item_id IS NOT NULL;

CREATE INDEX execution_cards_by_routine ON execution_cards(routine_id,scheduled_at);

CREATE INDEX failed_yeses_due ON failed_yeses(retry_at) WHERE retry = 'due';

CREATE INDEX file_shares_of_canvas ON file_shares(canvas_id);

CREATE INDEX file_shares_of_file ON file_shares(file_id);

CREATE UNIQUE INDEX financial_ledger_proof ON financial_ledger(outcome_id,proof_key);

CREATE INDEX gaps_by_time ON gaps(recorded_at);

CREATE INDEX github_event_receipts_by_pull_request
    ON github_event_receipts(repository_id, pull_request);

CREATE INDEX github_event_receipts_for_routines ON github_event_receipts(received_at)
    WHERE routines_at IS NULL;

CREATE INDEX github_event_receipts_untold ON github_event_receipts(told, job_id)
    WHERE news IS NOT NULL;

CREATE INDEX glances_by_day ON glances (day, taken_at);

CREATE INDEX idx_attention_offers_offered_at ON attention_offers(offered_at);

CREATE INDEX idx_attention_offers_outcome_at ON attention_offers(outcome, offered_at);

CREATE INDEX idx_attention_offers_topic ON attention_offers(topic_key);

CREATE INDEX idx_attention_suppressed_active ON attention_suppressed_topics(reopened_at);

CREATE INDEX idx_model_setup_cards_session ON model_setup_cards(session_id, asked_at);

CREATE INDEX idx_model_setup_cards_waiting ON model_setup_cards(state, capability);

CREATE INDEX idx_playbook_adoptions_playbook_id ON playbook_adoptions(playbook_id);

CREATE INDEX idx_sign_in_flows_expires_at ON sign_in_flows (expires_at);

CREATE INDEX info_card_ids_shown ON info_card_ids(session_id, shown_by);

CREATE INDEX job_runs_by_job ON job_runs (job_id, started_at);

CREATE INDEX login_cards_by_site ON login_cards(routine, origin, left_at);

CREATE INDEX mac_shell_jobs_session ON mac_shell_jobs(session_id);

CREATE INDEX mac_shell_jobs_task ON mac_shell_jobs(task_id);

CREATE INDEX mcp_app_cards_page ON mcp_app_cards (page_id);

CREATE INDEX meeting_promises_by_meeting ON meeting_promises (meeting_id);

CREATE INDEX meetings_by_account_event ON meetings (account, calendar_id, event_id);

CREATE INDEX message_embeddings_by_message
    ON message_embeddings (message_id);

CREATE INDEX message_files_by_message ON message_files(message_id);

CREATE INDEX message_files_by_session ON message_files(session_id);

CREATE INDEX message_notes_by_message ON message_notes (message_id, id);

CREATE INDEX messages_by_session ON messages (session_id, active, id);

CREATE INDEX messages_task ON messages(task_id);

CREATE INDEX messaging_events_inbound ON messaging_events(connection_id, direction, from_address, provider_time);

CREATE INDEX messaging_events_message ON messaging_events(connection_id, message_id, id);

CREATE INDEX messaging_events_recent ON messaging_events(connection_id, received_at DESC, id DESC);

CREATE INDEX offers_open ON offers (ended, created_at);

CREATE UNIQUE INDEX one_active_matching_routine ON routine_automation(match_key) WHERE state='active';

CREATE INDEX open_item_attempts_by_item
    ON open_item_attempts (item_id, created_at DESC, id DESC);

CREATE INDEX open_item_routines_by_routine ON open_item_routines(routine_id);

CREATE INDEX open_item_steps_by_item
    ON open_item_steps (item_id, position);

CREATE INDEX open_item_touches_by_item ON open_item_touches(item_id);

CREATE INDEX open_items_due ON open_items(status,monitoring,check_at);

CREATE INDEX open_items_goal ON open_items(goal_key);

CREATE UNIQUE INDEX open_items_open_goal ON open_items(goal_key) WHERE status='open';

CREATE INDEX page_suggestions_by_age ON page_suggestions (created_at);

CREATE INDEX passed_over_by_time ON passed_over(recorded_at);

CREATE INDEX passkey_challenges_by_card ON passkey_challenges (card_id);

CREATE INDEX proactive_observations_admitted ON proactive_observations(received_at)
 WHERE admitted=1;

CREATE INDEX proactive_observations_handled ON proactive_observations(received_at)
 WHERE stage IN ('admitted','cancelled');

CREATE INDEX proactive_observations_handled_kept ON proactive_observations(received_at)
 WHERE stage IN ('admitted','cancelled') AND context_kept=1;

CREATE INDEX proactive_observations_kept ON proactive_observations(received_at)
 WHERE admitted=1 AND context_kept=1;

CREATE INDEX proactive_observations_pending ON proactive_observations(connection_id,received_at,id)
 WHERE admitted=0;

CREATE INDEX proactive_observations_source_sequence
 ON proactive_observations(source,connection_id,resource,sequence);

CREATE INDEX proactive_observations_task ON proactive_observations(task_id);

CREATE INDEX proactive_observations_unadmitted ON proactive_observations(connection_id,received_at,id)
 WHERE stage IN ('pending','waiting','held');

CREATE INDEX published_files_copy_of ON published_files(copy_of);

CREATE INDEX published_files_session ON published_files(session_id, created_at);

CREATE INDEX recordings_by_meeting ON recordings(meeting_id);

CREATE INDEX rejected_notices_by_time ON rejected_notices(received_at);

CREATE INDEX research_charges_by_run ON research_charges(run_id);

CREATE INDEX review_source_guards_resource
 ON review_source_guards(source,connection_id,resource);

CREATE INDEX reviewed_calls_by_task ON reviewed_calls (task_id, created_at);

CREATE INDEX rolodex_item_people_by_address ON rolodex_item_people (address);

CREATE INDEX rolodex_items_by_thread ON rolodex_items (connection_id, kind, thread);

CREATE INDEX rolodex_notes_pending ON rolodex_notes (status, left_at);

CREATE INDEX rolodex_readings_by_kind ON rolodex_readings (kind, day);

CREATE INDEX round_slots_by_slot ON round_slots(slot_at);

CREATE INDEX rounds_by_slot ON rounds (slot_at);

CREATE INDEX rounds_by_task ON rounds (task_id);

CREATE UNIQUE INDEX routine_folders_generated ON routine_folders (folder)
WHERE instr(folder, '/') > 0;

CREATE INDEX routine_run_changes_by_task ON routine_run_changes(task_id);

CREATE INDEX run_texts_by_text ON run_texts(fingerprint);

CREATE INDEX runs_by_session ON runs(session_id, started_at);

CREATE INDEX runs_by_start ON runs(started_at);

CREATE INDEX runs_by_task ON runs(task_id);

CREATE INDEX saved_login_rows_by_session ON saved_login_rows(session_id);

CREATE INDEX secret_requests_by_task ON secret_requests(task_id);

CREATE INDEX secret_requests_session ON secret_requests(session_id, asked_at);

CREATE INDEX secure_forms_by_task ON secure_forms(task_id);

CREATE INDEX sent_messages_by_message ON sent_messages (message_id);

CREATE INDEX sessions_by_activity ON sessions (source, last_activity_at);

CREATE INDEX spoken_approval_confirms_card ON spoken_approval_confirms(card_id, content_revision);

CREATE INDEX suggestion_events_by_age ON suggestion_events (at);

CREATE INDEX suggestion_events_by_place ON suggestion_events (place_kind, place_id, said);

CREATE INDEX takes_started_at ON takes (started_at);

CREATE INDEX task_authority_task ON task_authority(task_id,id);

CREATE INDEX task_progress_by_direction ON task_progress(task_id,revision,id);

CREATE INDEX task_progress_by_task ON task_progress(task_id,id);

CREATE INDEX tasks_parent ON tasks(parent_id);

CREATE INDEX tasks_ready ON tasks(status,lease_until);

CREATE INDEX tasks_session ON tasks(session_id,created_at);

CREATE INDEX thread_touches_by_thread ON thread_touches(connection_id, thread);

CREATE INDEX trace_call_texts_by_text ON trace_call_texts(fingerprint);

CREATE INDEX trace_calls_by_coding_job ON trace_calls(coding_job_id)
    WHERE coding_job_id IS NOT NULL;

CREATE INDEX trace_calls_by_job_run ON trace_calls(job_run_id) WHERE job_run_id IS NOT NULL;

CREATE INDEX trace_calls_by_run ON trace_calls(run_id, started_at);

CREATE INDEX trace_calls_side_uncopied ON trace_calls(run_id, job_run_id, copied_at, started_at)
    WHERE run_id IS NULL AND job_run_id IS NULL AND copied_at IS NULL;

CREATE INDEX trace_copies_by_age ON trace_copies(sent_at);

CREATE INDEX trace_experiments_by_source ON trace_experiments(source_run_id);

CREATE INDEX trace_outbox_due ON trace_outbox(next_at, id);

CREATE UNIQUE INDEX trace_outbox_once_per_coding_job ON trace_outbox(coding_job_id)
    WHERE what = 'coding_job';

CREATE UNIQUE INDEX trace_outbox_once_per_job_run ON trace_outbox(job_run_id) WHERE what = 'job';

CREATE UNIQUE INDEX trace_outbox_once_per_run ON trace_outbox(run_id) WHERE what = 'run';

CREATE UNIQUE INDEX trace_outbox_once_per_side_call ON trace_outbox(call_id) WHERE what = 'side';

CREATE UNIQUE INDEX trace_outbox_once_per_tool_call ON trace_outbox(run_id, call_id)
    WHERE what = 'tool';

CREATE INDEX trace_tool_calls_presses_uncopied ON trace_tool_calls(run_id)
    WHERE copied_at IS NULL AND call_id LIKE 'card:%';

CREATE INDEX usage_by_session ON usage (session_id, id);

CREATE INDEX usage_by_task ON usage (task, created_at);

CREATE INDEX user_messages_by_time ON messages(session_id, created_at) WHERE role = 'user';

CREATE INDEX video_answers_by_file ON video_answers(file_id, asked_at);

CREATE INDEX write_up_verdicts_by_time ON write_up_verdicts (at);

CREATE TRIGGER approval_attention_card_version_delete AFTER DELETE ON approval_attention
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=OLD.card_id;
END;

CREATE TRIGGER approval_attention_card_version_insert AFTER INSERT ON approval_attention
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER approval_attention_card_version_update AFTER UPDATE ON approval_attention
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER approval_versions AFTER UPDATE ON approvals
WHEN NEW.state_revision = OLD.state_revision
BEGIN
    UPDATE approvals SET
        state_revision = OLD.state_revision + 1,
        content_revision = OLD.content_revision + CASE
            WHEN NEW.payload IS NOT OLD.payload OR NEW.connection_id IS NOT OLD.connection_id
                OR NEW.account IS NOT OLD.account OR NEW.kind IS NOT OLD.kind
            THEN 1 ELSE 0 END,
        reported_at = CASE WHEN NEW.status IN ('sent','failed','unknown','dismissed')
            AND (NEW.status IS NOT OLD.status OR NEW.outcome IS NOT OLD.outcome
                OR NEW.problem IS NOT OLD.problem OR NEW.result_id IS NOT OLD.result_id)
            THEN NULL ELSE NEW.reported_at END,
        reported_in = CASE WHEN NEW.status IN ('sent','failed','unknown','dismissed')
            AND (NEW.status IS NOT OLD.status OR NEW.outcome IS NOT OLD.outcome
                OR NEW.problem IS NOT OLD.problem OR NEW.result_id IS NOT OLD.result_id)
            THEN NULL ELSE NEW.reported_in END
    WHERE id = NEW.id;
END;

CREATE TRIGGER chat_messages_fts_calls_update AFTER UPDATE OF tool_calls ON messages
WHEN old.tool_calls IS NOT new.tool_calls BEGIN
    DELETE FROM chat_messages_fts;
    INSERT INTO chat_messages_fts (rowid, content) SELECT id, content FROM chat_messages_search_src;
END;

CREATE TRIGGER chat_messages_fts_delete AFTER DELETE ON messages BEGIN
    DELETE FROM chat_messages_fts WHERE rowid = old.id;
END;

CREATE TRIGGER chat_messages_fts_insert AFTER INSERT ON messages BEGIN
    INSERT INTO chat_messages_fts (rowid, content)
        SELECT id, content FROM chat_messages_search_src WHERE id = new.id;
END;

CREATE TRIGGER chat_messages_fts_update
AFTER UPDATE OF content, tool_calls, role, display_metadata, chat_display_metadata, tool_call_id
ON messages BEGIN
    DELETE FROM chat_messages_fts WHERE rowid = old.id;
    INSERT INTO chat_messages_fts (rowid, content)
        SELECT id, content FROM chat_messages_search_src WHERE id = new.id;
END;

CREATE TRIGGER checked_tries_card_version_delete AFTER DELETE ON checked_tries
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=OLD.card_id;
END;

CREATE TRIGGER checked_tries_card_version_insert AFTER INSERT ON checked_tries
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER checked_tries_card_version_update AFTER UPDATE ON checked_tries
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER discovery_account_identities_not_for_a_forgotten_connection BEFORE INSERT ON discovery_account_identities
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER discovery_accounts_not_for_a_forgotten_connection BEFORE INSERT ON discovery_accounts
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER discovery_batches_not_for_a_forgotten_connection BEFORE INSERT ON discovery_batches
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER discovery_findings_not_for_a_forgotten_connection BEFORE INSERT ON discovery_findings
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER discovery_threads_not_for_a_forgotten_connection BEFORE INSERT ON discovery_threads
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER failed_card_dismissals_card_version_delete AFTER DELETE ON failed_card_dismissals
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=OLD.card_id;
END;

CREATE TRIGGER failed_card_dismissals_card_version_insert AFTER INSERT ON failed_card_dismissals
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER failed_card_dismissals_card_version_update AFTER UPDATE ON failed_card_dismissals
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER financial_approval_deleted AFTER DELETE ON approvals BEGIN
 DELETE FROM financial_cards WHERE kind='approval' AND card_id=OLD.id;
END;

CREATE TRIGGER financial_approval_insert AFTER INSERT ON approvals BEGIN
    INSERT INTO financial_cards(card_key,kind,card_id,seed)
    VALUES('approval:'||NEW.id,'approval',NEW.id,
      json_object('summary',NEW.summary,'kind',NEW.kind,'payload',json(NEW.payload)));
END;

CREATE TRIGGER financial_approval_update AFTER UPDATE OF payload,summary ON approvals
WHEN NEW.summary IS NOT OLD.summary OR
 EXISTS (SELECT fullkey,atom,type FROM json_tree(NEW.payload)
         EXCEPT SELECT fullkey,atom,type FROM json_tree(OLD.payload)) OR
 EXISTS (SELECT fullkey,atom,type FROM json_tree(OLD.payload)
         EXCEPT SELECT fullkey,atom,type FROM json_tree(NEW.payload)) BEGIN
    INSERT INTO financial_cards(card_key,kind,card_id,seed)
    VALUES('approval:'||NEW.id,'approval',NEW.id,
      json_object('summary',NEW.summary,'kind',NEW.kind,'payload',json(NEW.payload)))
    ON CONFLICT(card_key) DO UPDATE SET revision=revision+1,seed=excluded.seed,
      state='pending',session_id=NULL,attempts=0,retry_at=0
    WHERE financial_cards.card_key IN (SELECT card_key FROM financial_followed);
END;

CREATE TRIGGER financial_changed AFTER UPDATE OF state ON financial_cards BEGIN
 INSERT INTO financial_changes(card_key) VALUES(NEW.card_key);
END;

CREATE TRIGGER financial_execution_authored
AFTER UPDATE OF title,communication,category_reason,communication_refs,your_move ON execution_cards
WHEN NEW.communication IS NOT NULL AND length(trim(NEW.communication))>0
AND (NEW.title IS NOT OLD.title OR NEW.communication IS NOT OLD.communication
     OR NEW.category_reason IS NOT OLD.category_reason OR NEW.communication_refs IS NOT OLD.communication_refs
     OR NEW.your_move IS NOT OLD.your_move)
AND NOT EXISTS (SELECT 1 FROM status_cards WHERE task_id=NEW.task_id) BEGIN
    INSERT INTO financial_cards(card_key,kind,card_id,seed,eligible)
    VALUES('execution:'||NEW.task_id,'execution',NEW.task_id,
      json_object('title',NEW.title,'text',NEW.communication,'your_move',NEW.your_move,
                  'reason',NEW.category_reason),
      CASE WHEN NEW.routine_id LIKE 'brief:%' THEN 0 ELSE 1 END)
    ON CONFLICT(card_key) DO UPDATE SET revision=revision+1,seed=excluded.seed,
      eligible=excluded.eligible,state='pending',session_id=NULL,attempts=0,retry_at=0
    WHERE financial_cards.card_key IN (SELECT card_key FROM financial_followed);
END;

CREATE TRIGGER financial_execution_deleted AFTER DELETE ON execution_cards BEGIN
 DELETE FROM financial_cards WHERE kind='execution' AND card_id=OLD.task_id;
END;

CREATE TRIGGER financial_execution_insert AFTER INSERT ON execution_cards
WHEN NEW.communication IS NOT NULL AND length(trim(NEW.communication))>0
AND NOT EXISTS (SELECT 1 FROM status_cards WHERE task_id=NEW.task_id) BEGIN
 INSERT INTO financial_cards(card_key,kind,card_id,seed,eligible)
 VALUES('execution:'||NEW.task_id,'execution',NEW.task_id,
 json_object('title',NEW.title,'text',NEW.communication,'reason',NEW.category_reason),
 CASE WHEN NEW.routine_id LIKE 'brief:%' THEN 0 ELSE 1 END);
END;

CREATE TRIGGER financial_source_changed AFTER UPDATE OF task_id ON proactive_observations
WHEN OLD.task_id IS NULL AND NEW.task_id IS NOT NULL AND NEW.closed_reason IS NULL
AND NEW.source NOT IN ('atlas.check','atlas.round') BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE card_key IN (SELECT card_key FROM financial_dependencies
   WHERE connection_id=NEW.connection_id AND (resource='*' OR resource=NEW.resource OR resource=json_extract(NEW.context_json,'$.message.thread_id') OR NEW.source='connection.ready') AND observed_at<=NEW.received_at)
 AND (
   card_key IN (SELECT card_key FROM financial_followed)
   OR (
     kind='approval'
     AND state NOT IN ('stopped','ignored','blocked')
     AND EXISTS (SELECT 1 FROM approvals a WHERE a.id=financial_cards.card_id AND a.status='sent')
     AND NOT EXISTS (SELECT 1 FROM action_reviews r WHERE r.card_id=financial_cards.card_id)
     AND EXISTS (
       SELECT 1 FROM financial_outcomes o
       WHERE o.id=financial_cards.outcome_id AND o.closed=0 AND o.book IN ('grow','save')
     )
   )
 );
END;

CREATE TRIGGER financial_source_direction AFTER INSERT ON task_authority BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE ((kind='execution' AND card_id=NEW.task_id) OR
 (kind='approval' AND card_id IN (SELECT a.id FROM approvals a JOIN tasks t ON t.session_id=a.session_id WHERE t.id=NEW.task_id)))
 AND card_key IN (SELECT card_key FROM financial_followed);
END;

CREATE TRIGGER financial_user_legacy_figure AFTER INSERT ON card_worth
WHEN NEW.said_by='rep' BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE kind='approval' AND card_id=NEW.card_id
 AND card_key IN (SELECT card_key FROM financial_followed);
END;

CREATE TRIGGER glances_fts_delete AFTER DELETE ON glances BEGIN
    INSERT INTO glances_fts (glances_fts, rowid, title, url, text)
    VALUES ('delete', old.seq, old.title, old.url, old.text);
END;

CREATE TRIGGER glances_fts_insert AFTER INSERT ON glances BEGIN
    INSERT INTO glances_fts (rowid, title, url, text)
    VALUES (new.seq, new.title, new.url, new.text);
END;

CREATE TRIGGER last_looked_not_for_a_forgotten_connection BEFORE INSERT ON last_looked
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER meetings_not_for_a_forgotten_connection BEFORE INSERT ON meetings
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER messages_fts_delete AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls, title)
    VALUES (
        'delete',
        old.id,
        CASE WHEN old.role = 'tool' THEN substr(old.content, 1, 8192) ELSE old.content END,
        old.tool_name,
        old.tool_calls,
        (SELECT title FROM sessions WHERE id = old.session_id)
    );
END;

CREATE TRIGGER messages_fts_insert AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls, title)
    VALUES (
        new.id,
        CASE WHEN new.role = 'tool' THEN substr(new.content, 1, 8192) ELSE new.content END,
        new.tool_name,
        new.tool_calls,
        (SELECT title FROM sessions WHERE id = new.session_id)
    );
END;

CREATE TRIGGER messages_fts_session_delete BEFORE DELETE ON sessions
WHEN old.title IS NOT NULL
BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls, title)
    SELECT 'delete',
           id,
           CASE WHEN role = 'tool' THEN substr(content, 1, 8192) ELSE content END,
           tool_name,
           tool_calls,
           old.title
    FROM messages WHERE session_id = old.id;
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls, title)
    SELECT id,
           CASE WHEN role = 'tool' THEN substr(content, 1, 8192) ELSE content END,
           tool_name,
           tool_calls,
           NULL
    FROM messages WHERE session_id = old.id;
END;

CREATE TRIGGER messages_fts_title AFTER UPDATE OF title ON sessions
WHEN old.title IS NOT new.title
BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls, title)
    SELECT 'delete',
           id,
           CASE WHEN role = 'tool' THEN substr(content, 1, 8192) ELSE content END,
           tool_name,
           tool_calls,
           old.title
    FROM messages WHERE session_id = old.id;
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls, title)
    SELECT id,
           CASE WHEN role = 'tool' THEN substr(content, 1, 8192) ELSE content END,
           tool_name,
           tool_calls,
           new.title
    FROM messages WHERE session_id = new.id;
END;

CREATE TRIGGER messages_fts_update AFTER UPDATE OF content, tool_name, tool_calls, role, session_id
ON messages
WHEN old.content IS NOT new.content
    OR old.tool_name IS NOT new.tool_name
    OR old.tool_calls IS NOT new.tool_calls
    OR old.role IS NOT new.role
    OR old.session_id IS NOT new.session_id
BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls, title)
    VALUES (
        'delete',
        old.id,
        CASE WHEN old.role = 'tool' THEN substr(old.content, 1, 8192) ELSE old.content END,
        old.tool_name,
        old.tool_calls,
        (SELECT title FROM sessions WHERE id = old.session_id)
    );
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls, title)
    VALUES (
        new.id,
        CASE WHEN new.role = 'tool' THEN substr(new.content, 1, 8192) ELSE new.content END,
        new.tool_name,
        new.tool_calls,
        (SELECT title FROM sessions WHERE id = new.session_id)
    );
END;

CREATE TRIGGER open_item_coverage_not_for_a_forgotten_connection BEFORE INSERT ON open_item_coverage
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER proactive_observations_not_for_a_forgotten_connection BEFORE INSERT ON proactive_observations
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER proactive_observations_sequence AFTER INSERT ON proactive_observations BEGIN
 UPDATE source_observation_clock SET sequence=sequence+1 WHERE id=1;
 UPDATE proactive_observations
 SET sequence=(SELECT sequence FROM source_observation_clock WHERE id=1) WHERE id=NEW.id;
 INSERT INTO source_observation_watermarks VALUES
 (NEW.source,NEW.connection_id,NEW.resource,(SELECT sequence FROM source_observation_clock))
 ON CONFLICT(source,connection_id,resource) DO UPDATE SET sequence=excluded.sequence;
 INSERT INTO task_source_origins
 SELECT task_id,source,connection_id,resource,sequence FROM proactive_observations
 WHERE id=NEW.id AND task_id IS NOT NULL
 ON CONFLICT(task_id,source,connection_id,resource)
 DO UPDATE SET sequence=MAX(sequence,excluded.sequence);
END;

CREATE TRIGGER proactive_observations_source_owner AFTER UPDATE OF task_id
 ON proactive_observations WHEN NEW.task_id IS NOT NULL BEGIN
 INSERT INTO task_source_origins VALUES
 (NEW.task_id,NEW.source,NEW.connection_id,NEW.resource,NEW.sequence)
 ON CONFLICT(task_id,source,connection_id,resource)
 DO UPDATE SET sequence=MAX(sequence,excluded.sequence);
END;

CREATE TRIGGER review_source_guards_not_for_a_forgotten_connection BEFORE INSERT ON review_source_guards
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER rolodex_threads_read_not_for_a_forgotten_connection BEFORE INSERT ON rolodex_threads_read
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER source_observation_watermarks_not_for_a_forgotten_connection BEFORE INSERT ON source_observation_watermarks
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER status_card_deleted AFTER DELETE ON execution_cards BEGIN
 DELETE FROM status_cards WHERE task_id=OLD.task_id;
END;

CREATE TRIGGER task_source_origins_not_for_a_forgotten_connection BEFORE INSERT ON task_source_origins
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER thread_touches_not_for_a_forgotten_connection BEFORE INSERT ON thread_touches
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER wake_up_stage_followed
AFTER UPDATE OF admitted, closed_reason, waiting_reason, held_owners ON proactive_observations
WHEN NEW.stage IS OLD.stage AND NEW.stage IS NOT CASE
    WHEN NEW.admitted = 1 AND NEW.task_id IS NULL AND NEW.closed_reason IS NOT NULL
        THEN 'cancelled'
    WHEN NEW.admitted = 1 THEN 'admitted'
    WHEN NEW.held_owners IS NOT NULL THEN 'held'
    WHEN NEW.waiting_reason IS NOT NULL THEN 'waiting'
    ELSE 'pending'
END BEGIN
 UPDATE proactive_observations SET stage = CASE
     WHEN NEW.admitted = 1 AND NEW.task_id IS NULL AND NEW.closed_reason IS NOT NULL
         THEN 'cancelled'
     WHEN NEW.admitted = 1 THEN 'admitted'
     WHEN NEW.held_owners IS NOT NULL THEN 'held'
     WHEN NEW.waiting_reason IS NOT NULL THEN 'waiting'
     ELSE 'pending'
 END WHERE id = NEW.id;
END;

CREATE TRIGGER wake_up_stage_kept AFTER INSERT ON proactive_observations
WHEN NEW.stage IS NOT CASE
    WHEN NEW.admitted = 1 AND NEW.task_id IS NULL AND NEW.closed_reason IS NOT NULL
        THEN 'cancelled'
    WHEN NEW.admitted = 1 THEN 'admitted'
    WHEN NEW.held_owners IS NOT NULL THEN 'held'
    WHEN NEW.waiting_reason IS NOT NULL THEN 'waiting'
    ELSE 'pending'
END BEGIN
 UPDATE proactive_observations SET stage = CASE
     WHEN NEW.admitted = 1 AND NEW.task_id IS NULL AND NEW.closed_reason IS NOT NULL
         THEN 'cancelled'
     WHEN NEW.admitted = 1 THEN 'admitted'
     WHEN NEW.held_owners IS NOT NULL THEN 'held'
     WHEN NEW.waiting_reason IS NOT NULL THEN 'waiting'
     ELSE 'pending'
 END WHERE id = NEW.id;
END;

-- Initial singleton rows and built-in job schedules.
INSERT INTO "emergency_stop" ("id", "active", "reason", "engaged_at", "engaged_by", "released_at") VALUES (1, 0, '', NULL, '', NULL);
INSERT INTO "first_discovery" ("id", "excluded", "started_at", "window_after", "first_card_at", "enabled_at") VALUES (1, 0, NULL, NULL, NULL, NULL);
INSERT INTO "jobs" ("id", "kind", "every_seconds", "next_run_at", "lease_until", "last_status", "failure_streak", "last_error") VALUES ('rolodex.read', 'rolodex.read', 900.0, 0.0, NULL, NULL, 0, NULL);
INSERT INTO "jobs" ("id", "kind", "every_seconds", "next_run_at", "lease_until", "last_status", "failure_streak", "last_error") VALUES ('link.purchases', 'link.purchases', 5.0, 253402300799.0, NULL, NULL, 0, NULL);
INSERT INTO "jobs" ("id", "kind", "every_seconds", "next_run_at", "lease_until", "last_status", "failure_streak", "last_error") VALUES ('calendar.offers', 'calendar.offers', 900.0, 253402300799.0, NULL, NULL, 0, NULL);
INSERT INTO "jobs" ("id", "kind", "every_seconds", "next_run_at", "lease_until", "last_status", "failure_streak", "last_error") VALUES ('knowledge.save', 'knowledge.save', 5.0, 253402300799.0, NULL, NULL, 0, NULL);
INSERT INTO "jobs" ("id", "kind", "every_seconds", "next_run_at", "lease_until", "last_status", "failure_streak", "last_error") VALUES ('memory.upkeep', 'memory.upkeep', 3600.0, 0.0, NULL, NULL, 0, NULL);
INSERT INTO "jobs" ("id", "kind", "every_seconds", "next_run_at", "lease_until", "last_status", "failure_streak", "last_error") VALUES ('skill.review', 'skill.review', 604800.0, 0.0, NULL, NULL, 0, NULL);
INSERT INTO "jobs" ("id", "kind", "every_seconds", "next_run_at", "lease_until", "last_status", "failure_streak", "last_error") VALUES ('lessons.review', 'lessons.review', 604800.0, 0.0, NULL, NULL, 0, NULL);
INSERT INTO "source_observation_clock" ("id", "sequence") VALUES (1, 0);
