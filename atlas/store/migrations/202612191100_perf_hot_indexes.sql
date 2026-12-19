CREATE INDEX IF NOT EXISTS approvals_status_created_at
    ON approvals (status, created_at);

CREATE INDEX IF NOT EXISTS approvals_status_decided_at
    ON approvals (status, decided_at);

CREATE INDEX IF NOT EXISTS approvals_decided_at
    ON approvals (decided_at);

CREATE INDEX IF NOT EXISTS execution_followups_execution
    ON execution_followups (execution_id);

CREATE INDEX IF NOT EXISTS messages_created_at
    ON messages (created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS task_notifications_delivered_lease
    ON task_notifications (delivered, lease_until);

CREATE INDEX IF NOT EXISTS task_notifications_settlement_checked
    ON task_notifications (settlement_checked);

CREATE INDEX IF NOT EXISTS financial_cards_outcome
    ON financial_cards (outcome_id, card_key)
    WHERE outcome_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS financial_cards_state_retry
    ON financial_cards (state, retry_at);

CREATE INDEX IF NOT EXISTS auto_review_blocks_card
    ON auto_review_blocks (card_id)
    WHERE card_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS open_item_notes_item_kind_at
    ON open_item_notes (item_id, kind, at, key);
