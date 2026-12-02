-- Admin links (.scratch/finance-connections/spec.md, Admin link): a link the rep sends their
-- finance admin, who opens it to connect a finance app to this profile. Only the link's SHA-256 is
-- kept; it is good for seven days and connects once. A connection an admin made through one
-- records who signed in.

CREATE TABLE admin_links (
    token_sha256 TEXT PRIMARY KEY,
    -- The provider the admin connects, as the connections table names it.
    provider TEXT NOT NULL,
    -- Where the provider sends the admin's browser back: the gateway's sign-in return.
    return_address TEXT NOT NULL,
    made_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    -- When a sign-in it started connected; NULL until then.
    used_at REAL
);

-- Who signed in to make the connection through an admin link, as the provider reports them
-- (finance@acme.com); NULL for a connection the rep made.
ALTER TABLE connections ADD COLUMN connected_by TEXT;
