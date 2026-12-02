-- A brief edition Atlas refused to admit: its failure says why the brief can't be made, so it is
-- no Stuck card to try again. And the morning slot Atlas was waiting for, so a slot that passes
-- with no brief is told.
ALTER TABLE briefs ADD COLUMN refused INTEGER NOT NULL DEFAULT 0 CHECK (refused IN (0, 1));
CREATE TABLE brief_slots (
    occurrence TEXT PRIMARY KEY,
    slot TEXT NOT NULL
);
