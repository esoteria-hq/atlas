-- Promises and meeting write-ups kept before proactive observation count as already observed, so
-- only changes after the upgrade start provider reads and proactive runs.
INSERT OR IGNORE INTO proactive_observations(id,source,connection_id,resource,version,
 occurred_at,received_at,context_json,origin_kind,admitted)
 SELECT lower(hex(randomblob(16))),'atlas.commitment','local',commitment_id,
 CAST(revision AS TEXT),(julianday('now')-2440587.5)*86400,(julianday('now')-2440587.5)*86400,
 '{"baseline":true}','event',1 FROM commitment_changes;
INSERT OR IGNORE INTO proactive_observations(id,source,connection_id,resource,version,
 occurred_at,received_at,context_json,origin_kind,admitted)
 SELECT lower(hex(randomblob(16))),'atlas.meeting','local',meeting_id,id,created_at,
 (julianday('now')-2440587.5)*86400,'{"baseline":true}','event',1 FROM briefs
 WHERE kind='post' AND meeting_id IS NOT NULL;
