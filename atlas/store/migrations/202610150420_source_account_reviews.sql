-- Which provider accounts had their connection review, with which grants, and until when their
-- mail was covered; kept by account identity so adding a removed account again resumes coverage.
CREATE TABLE source_account_reviews (
 provider TEXT NOT NULL,
 account_key TEXT NOT NULL,
 grants TEXT NOT NULL,
 covered_at REAL NOT NULL,
 PRIMARY KEY(provider, account_key)
);
INSERT OR IGNORE INTO source_account_reviews
SELECT c.provider, c.account_key, b.grants, CAST(strftime('%s', 'now') AS REAL)
FROM source_bootstraps b JOIN connections c ON c.id = b.connection_id;
