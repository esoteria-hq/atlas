-- Pending standalone cards prepared directly by a chat reply that the user kept when pressing Stop
-- mid-reply (`session.interrupt`), so the user can still approve or discard them while explicit
-- `task.stop`, superseded work, subagent cards and revoked browser cards stay blocked.
CREATE TABLE kept_on_stop_cards (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE
);
