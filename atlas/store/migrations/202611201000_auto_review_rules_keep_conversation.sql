-- A Slack rule saved from a draft card or a Lessons offer keeps the conversation its card went to,
-- beside its words: the channel's id, or for a DM not yet opened its people's member ids. Its
-- words name the conversation by its label, which two people of one name share; the id is what
-- lets a draft of Atlas's own work go under it (action_decision.send_rules.covered). NULL for every
-- other rule and one an older release saved, which covers no Slack draft by id.
ALTER TABLE auto_review_rules ADD COLUMN conversation TEXT;
