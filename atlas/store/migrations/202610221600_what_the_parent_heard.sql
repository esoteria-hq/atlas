-- What a Subagent's parent last heard of it (`status:wait_reason`): a change it hasn't heard while
-- it works is told once on its newest tool result, the way a card's outcome is told once
-- (docs/adr/2026-10-22-the-conversation-is-written-once.md).
ALTER TABLE tasks ADD COLUMN parent_told TEXT NOT NULL DEFAULT '';
