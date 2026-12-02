-- What proof says someone is to the rep, kept beside the rep's word: proof Atlas finds while the
-- rep's word stands is kept for later, and clearing the rep's word hands the relationship back to
-- the proof that still holds (.scratch/rolodex/issues/09-the-reps-word.md). The proof itself is
-- in the relationship_deal_id, _touch_id, _quote and _crm_link_id columns.

ALTER TABLE people ADD COLUMN relationship_proved TEXT CHECK (relationship_proved IN (
    'client', 'prospect', 'partner', 'investor', 'advisor', 'vendor', 'personal', 'not_needed'
));
