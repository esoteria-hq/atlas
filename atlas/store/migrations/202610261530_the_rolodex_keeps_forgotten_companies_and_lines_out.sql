-- What else the user said to forget from the Rolodex keeps the same mark as a forgotten person
-- (atlas/store/rolodex_forgotten.py): a company page (its names, and its domains in `handles`),
-- and a line that is no handle alone (its words, the one entry of `names`), so no write brings
-- them back until the user's own word does. Marks made before are people.
ALTER TABLE rolodex_forgotten ADD COLUMN kind TEXT NOT NULL DEFAULT 'person'
    CHECK (kind IN ('person', 'company', 'words'));
