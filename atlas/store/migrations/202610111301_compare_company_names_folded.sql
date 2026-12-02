-- A company's name as the Rolodex compares words (folded: on one line, case aside in any alphabet,
-- so "Großhandel AG" is "GROSSHANDEL AG"), kept beside it by the store, which folds it in Python
-- whenever a name is written (`store.rolodex_companies`): finding a company by name is one exact
-- lookup on this index, whatever the letters. Names stored before are folded here as SQLite
-- lowercases (ASCII letters only); each is folded fully the next time it is written.

ALTER TABLE companies ADD COLUMN folded_name TEXT;

UPDATE companies SET folded_name = lower(trim(name));

CREATE INDEX companies_by_folded_name ON companies (folded_name);

DROP INDEX companies_by_name;
