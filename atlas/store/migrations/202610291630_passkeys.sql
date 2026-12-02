-- Approving a purchase needs the user's passkey (.scratch/approvals-auto-review/issues/11): the
-- public key each computer registered once, and the one-time challenges an Approve is signed over.
CREATE TABLE passkeys (
    device_id TEXT PRIMARY KEY,
    -- The key as a DER SubjectPublicKeyInfo; its private half never leaves the computer.
    public_key BLOB NOT NULL,
    -- es256: a P-256 key in a Mac's Secure Enclave; rs256: a Windows Hello key.
    algorithm TEXT NOT NULL CHECK (algorithm IN ('es256', 'rs256')),
    registered_at REAL NOT NULL
);
CREATE TABLE passkey_challenges (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    card_id TEXT NOT NULL REFERENCES approvals (id) ON DELETE CASCADE,
    -- The exact bytes the passkey signs: the card, its revision, the shop, amount and payment
    -- method, and a nonce.
    challenge BLOB NOT NULL,
    expires_at REAL NOT NULL,
    taken_at REAL
);
CREATE INDEX passkey_challenges_by_card ON passkey_challenges (card_id);
