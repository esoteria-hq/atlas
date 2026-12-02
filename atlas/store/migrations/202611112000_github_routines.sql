-- GitHub events start routines (.scratch/coding-agents/issues/12-github-routines-and-babysit-this-pull-request.md):
-- each kept delivery is looked at once for the routines whose github trigger it matches, when
-- `routines_at` is set (`api.github_routines`). Deliveries kept before had no such routine.
ALTER TABLE github_event_receipts ADD COLUMN routines_at REAL;
UPDATE github_event_receipts SET routines_at = received_at;
CREATE INDEX github_event_receipts_for_routines ON github_event_receipts(received_at)
    WHERE routines_at IS NULL;

-- Each routine on one pull request that delivery's merge or close ended, once: a routine the user
-- restores afterwards stays.
CREATE TABLE github_routine_ends (
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    delivery_id TEXT NOT NULL,
    ended_at REAL NOT NULL,
    PRIMARY KEY (routine_id, delivery_id)
);
