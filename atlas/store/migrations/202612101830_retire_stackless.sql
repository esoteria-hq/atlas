-- Retire Stackless (sales.quote approvals, Atlas balance, Atlas mailboxes, lookup/data tables,
-- and hidden atlas_supplied connections). Existing profiles upgrade cleanly with every other row,
-- index and trigger preserved.

DROP TABLE IF EXISTS stackless_campaign_quotes;
DROP TABLE IF EXISTS atlas_mailbox_renewals;
DROP TABLE IF EXISTS atlas_mailbox_notices;
DROP TABLE IF EXISTS atlas_mailboxes;
DROP TABLE IF EXISTS atlas_mailbox_orders;
DROP TABLE IF EXISTS atlas_lookup_pauses;
DROP TABLE IF EXISTS sales_quote_lookups;
DROP TABLE IF EXISTS atlas_data_results;
DROP TABLE IF EXISTS atlas_balance_entries;
DROP TABLE IF EXISTS company_rows;
DROP TABLE IF EXISTS company_lists;

DELETE FROM connections WHERE atlas_supplied = 1;
DELETE FROM approvals WHERE kind = 'sales.quote';

CREATE TABLE approvals_rebuilt (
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

INSERT INTO approvals_rebuilt (
    rowid, id, session_id, tool_call_id, connection_id, account, kind, payload,
    proposed_payload, summary, status, problem, result_id, result_link, created_at, decided_at,
    reported_at, reported_in, picture, outcome, decided_by, revised_from, heading,
    content_revision, state_revision, decided_lit, proposed_run_id, area
)
SELECT
    rowid, id, session_id, tool_call_id, connection_id, account, kind, payload,
    proposed_payload, summary, status, problem, result_id, result_link, created_at, decided_at,
    reported_at, reported_in, picture, outcome, decided_by, revised_from, heading,
    content_revision, state_revision, decided_lit, proposed_run_id, area
FROM approvals;

DROP TABLE approvals;

PRAGMA legacy_alter_table = ON;
ALTER TABLE approvals_rebuilt RENAME TO approvals;
PRAGMA legacy_alter_table = OFF;

CREATE INDEX approvals_by_session ON approvals (session_id, tool_call_id);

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
