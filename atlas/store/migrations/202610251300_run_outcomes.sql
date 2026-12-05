-- How each proactive run ended for the user: card shown, card held, card
-- refused, quiet, waiting, fenced, stopped, failed or stuck, with its reason; NULL for chat and Compose
-- runs and runs that ended before outcomes were kept (.scratch/proactivity-explained/spec.md).
ALTER TABLE runs ADD COLUMN outcome TEXT;
ALTER TABLE runs ADD COLUMN outcome_reason TEXT;
