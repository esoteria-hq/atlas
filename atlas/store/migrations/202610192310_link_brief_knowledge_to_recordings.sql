-- A retained transcript keeps its exact recording lineage, without changing the retained brief.
ALTER TABLE briefs ADD COLUMN source_recording_id TEXT;
ALTER TABLE briefs ADD COLUMN transcript_superseded INTEGER NOT NULL DEFAULT 0;
UPDATE briefs SET source_recording_id=(
    SELECT min(r.id) FROM recordings r WHERE r.meeting_id=briefs.meeting_id
    AND json(r.turns)=json(briefs.transcript_json) HAVING count(*)=1
) WHERE transcript_json IS NOT NULL;
CREATE INDEX briefs_by_source_recording ON briefs(source_recording_id);
