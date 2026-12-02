-- The background commands still followed (atlas/store/background_commands.py `following`, read on
-- every upkeep pass): only those not dropped whose end hasn't been read, so a pass never scans the
-- commands that ended long ago.
CREATE INDEX background_commands_unended ON background_commands(started_at)
WHERE dropped = 0 AND outcome IS NULL;
