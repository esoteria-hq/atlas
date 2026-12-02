-- A Connect card may name the account or workspace the work needs (an already-connected app on
-- the wrong one): only a connection that reaches it answers the card. The newest connection made
-- since that doesn't is noted, so the chat says which account it was, once.
ALTER TABLE connect_cards ADD COLUMN target_account TEXT NOT NULL DEFAULT '';
ALTER TABLE connect_cards ADD COLUMN target_workspace TEXT NOT NULL DEFAULT '';
ALTER TABLE connect_cards ADD COLUMN missed_connection TEXT;
