-- A meeting names the calendar account it came from: the provider and the connection's account
-- key, spelled as `store.meetings.calendar_account` does. So the same account removed and
-- connected again, a new connection, keeps its meetings and their briefs (ESO-333). Meetings
-- whose connection is already gone keep none.
ALTER TABLE meetings ADD COLUMN account TEXT;
UPDATE meetings SET account = (
    SELECT c.provider || ':' || c.account_key FROM connections c WHERE c.id = meetings.connection_id
)
WHERE connection_id IS NOT NULL;
CREATE INDEX meetings_by_account_event ON meetings (account, calendar_id, event_id);
