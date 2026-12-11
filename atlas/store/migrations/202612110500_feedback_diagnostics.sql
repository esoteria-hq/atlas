-- Optional diagnostic snapshot id kept beside a user's feedback note in feedback-diagnostics/.
ALTER TABLE feedback ADD COLUMN diagnostics_id TEXT;
