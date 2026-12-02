-- A write-up whose reading into parts failed is read again a while later (a busy model, a cut
-- answer), up to a few tries; `retry_at` NULL on a failed row means it is never read again (no
-- speech, or the tries ran out). Rows that failed before this have one more try.
ALTER TABLE write_up_parts ADD COLUMN tries INTEGER NOT NULL DEFAULT 1;
ALTER TABLE write_up_parts ADD COLUMN retry_at REAL;
UPDATE write_up_parts SET retry_at = 0
WHERE state = 'failed'
  AND write_up_id IN (
    SELECT id FROM briefs
    WHERE kind = 'post' AND body != '' AND stale = 0 AND transcript_json != '[]'
  );
