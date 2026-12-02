-- When a login card's sign-in work reported the site signed in (report_signed_in), NULL until it
-- did: only such a card leaves Approvals as signed in (atlas/store/login_cards.py).
ALTER TABLE login_cards ADD COLUMN signed_in_at REAL;
