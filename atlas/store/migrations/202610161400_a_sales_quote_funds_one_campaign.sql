-- A paid Sales quote funds the one campaign Atlas planned on it (atlas/store/stackless_campaigns.py):
-- the first campaign planned in its task family once it was paid, never a second one, even in the
-- same task, once that one is spoken for or the quote settled. A campaign planned before this
-- table keeps the quote it was funded by: each accepted quote that sends funds the first campaign
-- planned in its task family since it was proposed.
CREATE TABLE stackless_campaign_quotes (
    campaign_id TEXT PRIMARY KEY REFERENCES campaigns (id) ON DELETE CASCADE,
    quote_id TEXT NOT NULL UNIQUE
);
WITH RECURSIVE family (id, root) AS (
    SELECT id, id FROM tasks WHERE parent_id IS NULL
    UNION ALL
    SELECT tasks.id, family.root FROM tasks JOIN family ON tasks.parent_id = family.id
),
quotes (quote_id, root, proposed_at) AS (
    SELECT a.id, family.root, a.created_at
    FROM approvals a
    JOIN action_reviews r ON r.card_id = a.id
    JOIN family ON family.id = r.task_id
    WHERE a.kind = 'sales.quote' AND a.status = 'sent'
        AND json_extract(a.payload, '$.sending') IS NOT NULL
)
INSERT OR IGNORE INTO stackless_campaign_quotes (campaign_id, quote_id)
SELECT first_campaign, quote_id FROM (
    SELECT quotes.quote_id, quotes.proposed_at, (
        SELECT c.id FROM campaigns c JOIN family ON family.id = c.origin_task_id
        WHERE family.root = quotes.root AND c.created_at >= quotes.proposed_at
        ORDER BY c.created_at, c.rowid LIMIT 1
    ) AS first_campaign
    FROM quotes
)
WHERE first_campaign IS NOT NULL
ORDER BY proposed_at;
