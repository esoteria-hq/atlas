-- The History change that put the user's figure on its deal's Rolodex page, so forgetting the
-- figure undoes that change and no other; NULL for Atlas's figure, a figure on no deal, and one
-- that changed no page.
ALTER TABLE card_worth ADD COLUMN deal_change TEXT;
