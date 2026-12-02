-- Which connection and thread each saved draft answers, and its id in the user's mail, so Atlas
-- keeps one draft of its own per thread and updates it rather than saving another.
ALTER TABLE saved_drafts ADD COLUMN connection_id TEXT;
ALTER TABLE saved_drafts ADD COLUMN thread_id TEXT;
ALTER TABLE saved_drafts ADD COLUMN draft_id TEXT;
