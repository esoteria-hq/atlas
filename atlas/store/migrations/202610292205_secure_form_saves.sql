-- A Secure Form for a login is saved to the Vault unless the user picks Use once
-- (atlas/store/secure_forms.py): what they chose ('vault' or 'once'; null for any other form) and
-- the Vault login it went into. The page's password rules, word for word, show on the card so a
-- password the user picks is one the page takes. Never a value.
ALTER TABLE secure_forms ADD COLUMN password_rules TEXT NOT NULL DEFAULT '';
ALTER TABLE secure_forms ADD COLUMN saved TEXT CHECK (saved IN ('vault', 'once'));
ALTER TABLE secure_forms ADD COLUMN vault_entry TEXT;
