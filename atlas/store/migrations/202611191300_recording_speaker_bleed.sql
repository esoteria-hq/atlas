-- Whether a recording's mic heard the far end come back through the user's speakers (GLOSSARY,
-- Speaker bleed), found when it was transcribed, so the meeting's page can suggest headphones next
-- time. Not capture metadata: the Mac can't tell, only the server hears it.
ALTER TABLE recordings ADD COLUMN speaker_bleed INTEGER NOT NULL DEFAULT 0;
