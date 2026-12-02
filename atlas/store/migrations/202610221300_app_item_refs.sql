-- An app item's short reference in its app ("ESO-92", "atlas#12"), which an Atlas card's about line
-- shows beside the app's name in place of the item's whole title (2026-10-22: the title ran the
-- line off the card). Items kept before carry theirs in the title's first part; a GitHub one's
-- names its repository with its owner ("esoteria-hq/atlas#12"), which the reference leaves out.
ALTER TABLE app_items ADD COLUMN ref TEXT;
UPDATE app_items SET ref = substr(title, 1, instr(title, ' · ') - 1)
WHERE app IN ('Linear', 'GitHub') AND instr(title, ' · ') > 1;
UPDATE app_items SET ref = substr(ref, instr(ref, '/') + 1)
WHERE app = 'GitHub' AND instr(ref, '/') > 0;
