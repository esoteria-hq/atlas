-- The approval cards and published files a proactive card's own work prepared, kept with its
-- communication so the rep can open them; ids only, never a copy of a reviewed payload.
ALTER TABLE execution_cards ADD COLUMN communication_refs TEXT NOT NULL DEFAULT '{}';
