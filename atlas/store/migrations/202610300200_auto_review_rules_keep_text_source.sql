-- Each Auto Review rule keeps where its words came from, Grok's `text_source`, beside where the
-- user saved it (`source`): typed by the user, the reviewer's suggestion saved by Always allow, a
-- draft card's sentence for its recipients, or an "Add rule?" card from the user's chat request.
-- An edit in Settings makes the words the user's own. NULL from a release that writes none, read
-- as its source implies (store.auto_review_rules).
ALTER TABLE auto_review_rules ADD COLUMN text_source TEXT
    CHECK (text_source IN ('USER_TYPED', 'SERVER_PROPOSAL', 'RECIPIENTS_RULE', 'CHAT_REQUEST'));

UPDATE auto_review_rules SET text_source = CASE source
    WHEN 'settings' THEN 'USER_TYPED'
    WHEN 'card' THEN 'SERVER_PROPOSAL'
    WHEN 'draft_card' THEN 'RECIPIENTS_RULE'
    WHEN 'chat' THEN 'CHAT_REQUEST'
END
WHERE text_source IS NULL;
