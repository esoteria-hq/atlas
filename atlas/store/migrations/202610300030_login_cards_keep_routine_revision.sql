-- A login card keeps the revision its routine had when the card was left (NULL for work no routine
-- owns), so a routine changed since the user dismissed its card leaves a new one
-- (atlas/store/login_cards.py).
ALTER TABLE login_cards ADD COLUMN routine_revision INTEGER;
