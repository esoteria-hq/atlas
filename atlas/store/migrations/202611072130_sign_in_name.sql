-- The name of the Account the user signed in to Atlas with, as the gateway last named it
-- (atlas/store/sign_in_name.py, docs/adr/2026-11-07-the-gateway-names-the-account-to-its-profile.md):
-- Atlas's name for the user until they type their own. No row without a gateway, or before its
-- first request. A table of its own, which the release before never reads.
CREATE TABLE sign_in_name (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL
);
