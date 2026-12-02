-- Approval cards take Sales quotes (`sales.quote`): Atlas's own paid work, which the rep accepts
-- with Pay and start (.scratch/stackless/spec.md). SQLite changes a CHECK only by rebuilding the
-- table; every column and CHECK value the migrations before gave it is kept, and every row with
-- its rowid, so what names a card (action_reviews, requested_actions, researches, offers)
-- still names it.
CREATE TABLE approvals_rebuilt (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    -- The tool call that proposed it, so the card sits in the reply beside that step.
    tool_call_id TEXT NOT NULL,
    -- The connection it acts in, or the Device it is carried out on (NULL for a browser.send
    -- card and a sales.quote card, Atlas's own service), and that account's address or the
    -- Device's name when it was proposed (the site's host for a browser.send card).
    connection_id TEXT,
    account TEXT NOT NULL,
    kind TEXT NOT NULL
        CHECK (
            kind IN ('email.send', 'calendar.change', 'google.request', 'microsoft.request',
                     'slack.send', 'notes.append', 'imessage.send', 'crm.change', 'browser.send',
                     'credits.spend', 'instantly.send', 'app.launch', 'finance.write',
                     'finance.buy', 'tool.action', 'sales.quote')
        ),
    -- Exactly what the card shows and what is done on Approve.
    payload TEXT NOT NULL,
    -- What Atlas proposed, kept when the rep edited it before approving; NULL otherwise.
    proposed_payload TEXT,
    -- One line in plain words, such as "Email to priya@acme.com: Contract".
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'dismissed', 'sending', 'sent', 'failed', 'unknown')),
    -- Why it failed, or why Atlas can't tell whether it went, in the rep's words.
    problem TEXT,
    -- The provider's id for what was done, such as the sent message's.
    result_id TEXT,
    -- Where the rep can see what was done, such as the posted Slack message's link; NULL when
    -- there is none.
    result_link TEXT,
    created_at REAL NOT NULL,
    decided_at REAL,
    -- When its outcome went to the model with the session's next rep message.
    reported_at REAL,
    -- The rep message that outcome went with.
    reported_in INTEGER,
    -- A browser.send card's picture of the page Atlas filled: a JPEG, base64. NULL otherwise.
    picture TEXT,
    -- What an executed card did, as JSON, such as a spend's words and credits spent, what an
    -- app answered to a launch, or a settled Sales quote's receipt; NULL otherwise.
    outcome TEXT,
    -- How the rep decided it: a click, or a word through Compose; NULL when nobody did.
    decided_by TEXT CHECK (decided_by IN ('pressed', 'spoken')),
    -- The version before the rep's last change in words, which Undo puts back.
    revised_from TEXT,
    -- The line Atlas wrote of what it does and why, as checked.
    heading TEXT
);

INSERT INTO approvals_rebuilt
    (rowid, id, session_id, tool_call_id, connection_id, account, kind, payload,
     proposed_payload, summary, status, problem, result_id, result_link, created_at, decided_at,
     reported_at, reported_in, picture, outcome, decided_by, revised_from, heading)
SELECT rowid, id, session_id, tool_call_id, connection_id, account, kind, payload,
    proposed_payload, summary, status, problem, result_id, result_link, created_at, decided_at,
    reported_at, reported_in, picture, outcome, decided_by, revised_from, heading
FROM approvals;

DROP TABLE approvals;

ALTER TABLE approvals_rebuilt RENAME TO approvals;

CREATE INDEX approvals_by_session ON approvals (session_id, tool_call_id);
