-- Each decision keeps how the rep made it: `pressed` (a click) or `spoken` (a word through Compose
-- in Atlas's window); NULL for a card nobody decided by hand (Atlas withdrew it, Link's Allow
-- paid it) and for one decided before this column
-- (docs/adr/2026-10-13-a-spoken-approve-sends-everyday-cards-only.md).
ALTER TABLE approvals ADD COLUMN decided_by TEXT CHECK (decided_by IN ('pressed', 'spoken'));
