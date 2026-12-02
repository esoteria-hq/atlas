-- Discovery order complements event time when later archive pages reveal older evidence.
ALTER TABLE ai_reads ADD COLUMN problem TEXT;
ALTER TABLE ai_reads ADD COLUMN mail_seen INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ai_reads ADD COLUMN failed_mail_seen INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ai_reads ADD COLUMN failed_crm_at REAL;
ALTER TABLE ai_read_parts ADD COLUMN source_version INTEGER NOT NULL DEFAULT 0;

UPDATE ai_reads SET mail_seen = coalesce((
    SELECT max(t.rowid) FROM touches t JOIN touch_people tp ON tp.touch_id = t.id
    WHERE tp.person_id = ai_reads.person_id AND t.kind = 'email'
), 0);
UPDATE ai_reads SET failed_mail_seen = mail_seen, failed_crm_at = crm_read_to;
UPDATE ai_read_parts SET source_version = coalesce((
    SELECT max(t.rowid) FROM touches t JOIN touch_people tp ON tp.touch_id = t.id
    WHERE tp.person_id = ai_read_parts.person_id AND t.kind = 'email'
      AND t.connection_id = json_extract(ai_read_parts.source_key, '$[0]')
      AND t.thread_id = json_extract(ai_read_parts.source_key, '$[1]')
), 0) WHERE kind = 'thread';
