-- Each saved draft's version in the user's mail as Atlas left it (Gmail's message id, Outlook's
-- changeKey), so Atlas updates its draft in place only while the user hasn't changed it.
ALTER TABLE saved_drafts ADD COLUMN draft_version TEXT;
