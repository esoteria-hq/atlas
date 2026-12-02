-- The user's chats run on a subscription of their own instead of a model key
-- (`store.model_keys.choose_subscription`): which one, their Claude plan through Claude Code or
-- their ChatGPT plan through Codex; since when; for Claude, the sign-in token `claude setup-token`
-- gave, sealed with the Vault's key, when the user pasted one (a server where nobody can run
-- `claude` to sign in); for ChatGPT, the version of Codex the check found, which Settings names
-- when it isn't the one Atlas was proven with.
CREATE TABLE model_subscription (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL CHECK (name IN ('claude', 'chatgpt')),
    chosen_at REAL NOT NULL,
    token BLOB CHECK (token IS NULL OR name = 'claude'),
    version TEXT CHECK (version IS NULL OR name = 'chatgpt')
);
