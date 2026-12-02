-- Atlas's estimate reads as a deal's figure does: what it is for (basis), how it was worked out
-- (how) and where its numbers came from (source). `reason` keeps the arithmetic for an older
-- release, which reads only it.
ALTER TABLE card_estimates ADD COLUMN basis TEXT NOT NULL DEFAULT '';
ALTER TABLE card_estimates ADD COLUMN how TEXT NOT NULL DEFAULT '';
ALTER TABLE card_estimates ADD COLUMN source TEXT NOT NULL DEFAULT '';
UPDATE card_estimates SET how = reason;
