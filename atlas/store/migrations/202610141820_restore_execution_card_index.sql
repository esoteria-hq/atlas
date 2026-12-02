-- The preserving card rebuild also retains the existing routine lookup index.
CREATE INDEX IF NOT EXISTS execution_cards_by_routine ON execution_cards(routine_id,scheduled_at);
