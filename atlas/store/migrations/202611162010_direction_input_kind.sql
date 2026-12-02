-- Unclassified legacy directions cannot authorize a typed-only action. Older releases name
-- their INSERT columns and can keep writing safely after this additive migration.
ALTER TABLE task_authority ADD COLUMN input_kind TEXT NOT NULL DEFAULT 'spoken'
    CHECK (input_kind IN ('typed', 'spoken'));
