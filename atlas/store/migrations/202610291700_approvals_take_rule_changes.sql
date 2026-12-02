-- Approval cards take "Add rule?" cards (`rule.change`): an Auto Review rule the user said in chat,
-- added, updated or removed only by their click (.scratch/approvals-auto-review/issues/06).
-- SQLite changes a CHECK only by rebuilding the table; every column and CHECK value the
-- migrations before gave it is kept, every row with its rowid, so what names a card still names
-- it, and the triggers the rebuild drops are made again as they were. The rename is the legacy
-- one: the triggers on other tables that name approvals (card versions, financial research) are
-- left as written, naming the rebuilt table once it has the name, instead of being checked
-- against a table that is gone for that moment.
CREATE TABLE approvals_rebuilt (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    -- The tool call that proposed it, so the card sits in the reply beside that step.
    tool_call_id TEXT NOT NULL,
    -- The connection it acts in, or the Device it is carried out on (NULL for a browser.send
    -- card, a sales.quote card and a rule.change card, Atlas's own), and that account's address
    -- or the Device's name when it was proposed (the site's host for a browser.send card).
    connection_id TEXT,
    account TEXT NOT NULL,
    kind TEXT NOT NULL
        CHECK (
            kind IN ('email.send', 'calendar.change', 'google.request', 'microsoft.request',
                     'slack.send', 'notes.append', 'imessage.send', 'crm.change', 'browser.send',
                     'credits.spend', 'instantly.send', 'app.launch', 'finance.write',
                     'finance.buy', 'tool.action', 'sales.quote', 'rule.change')
        ),
    -- Exactly what the card shows and what is done on Approve.
    payload TEXT NOT NULL,
    -- What Atlas proposed, kept when the user edited it before approving; NULL otherwise.
    proposed_payload TEXT,
    -- One line in plain words, such as "Email to priya@acme.com: Contract".
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'dismissed', 'sending', 'sent', 'failed', 'unknown')),
    -- Why it failed, or why Atlas can't tell whether it went, in the user's words.
    problem TEXT,
    -- The provider's id for what was done, such as the sent message's.
    result_id TEXT,
    -- Where the user can see what was done, such as the posted Slack message's link; NULL when
    -- there is none.
    result_link TEXT,
    created_at REAL NOT NULL,
    decided_at REAL,
    -- When its outcome went to the model with the session's next user message.
    reported_at REAL,
    -- The user message that outcome went with.
    reported_in INTEGER,
    -- A browser.send card's picture of the page Atlas filled: a JPEG, base64. NULL otherwise.
    picture TEXT,
    -- What an executed card did, as JSON, such as a spend's words and credits spent, what an
    -- app answered to a launch, or a settled Sales quote's receipt; NULL otherwise.
    outcome TEXT,
    -- How the user decided it: a click, or a word through Compose; NULL when nobody did.
    decided_by TEXT CHECK (decided_by IN ('pressed', 'spoken')),
    -- The version before the user's last change in words, which Undo puts back.
    revised_from TEXT,
    -- The line Atlas wrote of what it does and why, as checked.
    heading TEXT,
    content_revision INTEGER NOT NULL DEFAULT 1,
    state_revision INTEGER NOT NULL DEFAULT 1
);

INSERT INTO approvals_rebuilt
    (rowid, id, session_id, tool_call_id, connection_id, account, kind, payload,
     proposed_payload, summary, status, problem, result_id, result_link, created_at, decided_at,
     reported_at, reported_in, picture, outcome, decided_by, revised_from, heading,
     content_revision, state_revision)
SELECT rowid, id, session_id, tool_call_id, connection_id, account, kind, payload,
    proposed_payload, summary, status, problem, result_id, result_link, created_at, decided_at,
    reported_at, reported_in, picture, outcome, decided_by, revised_from, heading,
    content_revision, state_revision
FROM approvals;

DROP TABLE approvals;

PRAGMA legacy_alter_table = ON;
ALTER TABLE approvals_rebuilt RENAME TO approvals;
PRAGMA legacy_alter_table = OFF;

CREATE INDEX approvals_by_session ON approvals (session_id, tool_call_id);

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
      state='pending',session_id=NULL,attempts=0,retry_at=0;
END;

CREATE TRIGGER financial_approval_deleted AFTER DELETE ON approvals BEGIN
 DELETE FROM financial_cards WHERE kind='approval' AND card_id=OLD.id;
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
