ALTER TABLE connections ADD COLUMN sign_out_reason TEXT;
ALTER TABLE connections ADD COLUMN signed_out_at REAL;
ALTER TABLE connections ADD COLUMN last_revoked_at REAL;
ALTER TABLE connections ADD COLUMN repeat_explained_at REAL;
ALTER TABLE connections ADD COLUMN blocked_scopes TEXT NOT NULL DEFAULT '';
