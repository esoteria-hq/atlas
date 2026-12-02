-- The words from someone's mail that show it is a product's automatic notice (a sign-up, a
-- password, a verification), as the AI reading quoted them: they are a robot, and stay one when
-- they mail again without list headers (live 2026-10-20 valentin@findymail.com's "Verify Email
-- Address" was filed as a person). NULL for everyone else.
ALTER TABLE people ADD COLUMN automatic_quote TEXT;
