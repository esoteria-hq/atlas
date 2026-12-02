-- A meeting's touch keeps what the meeting is on any of the rep's calendars (its iCalendar UID,
-- with a repeating meeting's occurrence's first start), so the same meeting on two connected
-- calendars (Maya's Google and her Outlook both invited) is one touch: the second calendar's
-- copy finds it by this, its own key (`source_key`, per account) being another
-- (.scratch/rolodex/issues/06-meetings-from-calendars.md). NULL when the provider gave none.

ALTER TABLE touches ADD COLUMN meeting_uid TEXT;

CREATE UNIQUE INDEX touches_by_meeting_uid ON touches (meeting_uid) WHERE meeting_uid IS NOT NULL;
