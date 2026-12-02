-- First-time mail discovery survives Devices, reconnects and task publication failures.
CREATE TABLE first_discovery (
 id INTEGER PRIMARY KEY CHECK(id=1),
 excluded INTEGER NOT NULL DEFAULT 0,
 started_at REAL,
 window_after REAL,
 first_card_at REAL,
 -- When an engine first ran discovery: mail connected before it predates the feature.
 enabled_at REAL
);
INSERT INTO first_discovery(id,excluded)
SELECT 1, EXISTS(SELECT 1 FROM connections WHERE provider IN ('google','microsoft'))
 OR EXISTS(SELECT 1 FROM source_account_reviews WHERE provider IN ('google','microsoft'));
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
CREATE TABLE discovery_account_identities (
 connection_id TEXT PRIMARY KEY,
 provider TEXT NOT NULL,
 account_key TEXT NOT NULL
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
CREATE UNIQUE INDEX discovery_outcome ON discovery_findings(outcome_id) WHERE outcome_id!='';
