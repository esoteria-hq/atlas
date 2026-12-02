-- How many rows a research covered were dropped before Clay was asked, as people the rep left out
-- since its card was proposed (.scratch/campaign-connectors/spec.md, Prospect lists), so the
-- outcome says so even when an engine started again finishes it.

ALTER TABLE researches ADD COLUMN left_out INTEGER NOT NULL DEFAULT 0;
