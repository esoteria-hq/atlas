-- The memory upkeep (atlas/store/memory_upkeep.py) reads a session from the first message past its
-- progress, and a session with none from its first message. On a profile with chats before the
-- upkeep, that was every chat ever, re-read 40,000 characters an hour. Each session it hasn't begun
-- reading and nobody wrote in for a day starts at its last message now; one it has begun keeps its
-- progress, and one written in the last day is still read from its start.
INSERT OR IGNORE INTO memory_upkeep_read (session_id, read_to, read_at)
SELECT session_id, MAX(id), CAST(strftime('%s', 'now') AS REAL)
FROM messages
GROUP BY session_id
HAVING MAX(created_at) < CAST(strftime('%s', 'now') AS REAL) - 86400;
