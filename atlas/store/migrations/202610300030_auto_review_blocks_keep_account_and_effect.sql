-- Each block keeps the account its call acts in, the effect the reviewer was told it has and, for
-- a cloud computer input, the site (registrable domain) of the page it acts on, so Allow once on
-- its card lasts the turn: later calls in the same task of the same tool, account, effect and
-- site go without review until the user's next message (auto_review_blocks.allowed_this_turn).
-- NULL effect for blocks kept before, which so allow nothing more than their own call.
ALTER TABLE auto_review_blocks ADD COLUMN account TEXT;
ALTER TABLE auto_review_blocks ADD COLUMN effect TEXT;
ALTER TABLE auto_review_blocks ADD COLUMN site TEXT;
