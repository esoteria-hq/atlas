-- What let each requested action go with no card (.scratch/approvals-auto-review/issues/07), for
-- its receipt on What Atlas did and Home's Results (store.requested_actions): the user's request
-- with nothing checking it, one of their Auto Review rules (its sentence in allowed_rule), their
-- Always allow on the account's action, or Auto Review. NULL on a row kept before, and on a card
-- that waits inside an Auto Review card, whose decision is the user's.
ALTER TABLE requested_actions ADD COLUMN allowed_by TEXT
    CHECK (allowed_by IN ('asked', 'rule', 'always_allow', 'auto_review'));
ALTER TABLE requested_actions ADD COLUMN allowed_rule TEXT;
