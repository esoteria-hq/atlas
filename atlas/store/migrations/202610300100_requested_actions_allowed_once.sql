-- A requested action can be let go by the user's Allow once earlier in the turn
-- (`allowed_once`: auto_review_blocks.allowed_this_turn), so its receipt says so rather than
-- "you asked". SQLite can't change a CHECK constraint in place, so the table is rebuilt with every
-- row and column kept and every earlier value still allowed.
CREATE TABLE requested_actions_rebuilt (
    action_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    -- What let it go with no card (store.requested_actions); NULL on a row kept before, and on a
    -- card that waits inside an Auto Review card, whose decision is the user's.
    allowed_by TEXT CHECK (
        allowed_by IN ('asked', 'rule', 'always_allow', 'auto_review', 'allowed_once')
    ),
    allowed_rule TEXT,
    UNIQUE(task_id,action_id)
);

INSERT INTO requested_actions_rebuilt (rowid, action_id, task_id, allowed_by, allowed_rule)
SELECT rowid, action_id, task_id, allowed_by, allowed_rule FROM requested_actions;

DROP TABLE requested_actions;

PRAGMA legacy_alter_table = ON;
ALTER TABLE requested_actions_rebuilt RENAME TO requested_actions;
PRAGMA legacy_alter_table = OFF;
