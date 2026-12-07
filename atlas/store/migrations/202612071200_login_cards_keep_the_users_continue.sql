-- When the user last pressed Continue on a login card, which tells its sign-in work they are there
-- to sign in (`tools.users_chat.user_is_there`); NULL until they do.
ALTER TABLE login_cards ADD COLUMN continued_at REAL;
