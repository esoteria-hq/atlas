-- The connections whose account Atlas deleted what it read from (`store.connection_forget`), so a
-- read still under way when the delete finished keeps nothing: each table holding what Atlas read,
-- by its connection_id, refuses a row for one. A record is written with its connection's delete, so
-- an account connected again comes back under a new id.
CREATE TABLE forgotten_connections (id TEXT PRIMARY KEY);

CREATE TRIGGER discovery_batches_not_for_a_forgotten_connection BEFORE INSERT ON discovery_batches
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER discovery_findings_not_for_a_forgotten_connection BEFORE INSERT ON discovery_findings
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER discovery_threads_not_for_a_forgotten_connection BEFORE INSERT ON discovery_threads
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER discovery_account_identities_not_for_a_forgotten_connection BEFORE INSERT ON discovery_account_identities
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER discovery_accounts_not_for_a_forgotten_connection BEFORE INSERT ON discovery_accounts
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER proactive_observations_not_for_a_forgotten_connection BEFORE INSERT ON proactive_observations
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER knowledge_sources_not_for_a_forgotten_connection BEFORE INSERT ON knowledge_sources
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER task_source_origins_not_for_a_forgotten_connection BEFORE INSERT ON task_source_origins
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER source_observation_watermarks_not_for_a_forgotten_connection BEFORE INSERT ON source_observation_watermarks
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER review_source_guards_not_for_a_forgotten_connection BEFORE INSERT ON review_source_guards
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER open_item_coverage_not_for_a_forgotten_connection BEFORE INSERT ON open_item_coverage
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER thread_touches_not_for_a_forgotten_connection BEFORE INSERT ON thread_touches
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER rolodex_threads_read_not_for_a_forgotten_connection BEFORE INSERT ON rolodex_threads_read
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER last_looked_not_for_a_forgotten_connection BEFORE INSERT ON last_looked
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;

CREATE TRIGGER meetings_not_for_a_forgotten_connection BEFORE INSERT ON meetings
WHEN NEW.connection_id IN (SELECT id FROM forgotten_connections)
BEGIN SELECT RAISE(ABORT, 'Atlas deleted what it read from this connection'); END;
