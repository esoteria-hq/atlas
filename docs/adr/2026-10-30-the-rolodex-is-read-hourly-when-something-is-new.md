# The Rolodex is read hourly when something is new; Slack and the lint stay once a day

The Rolodex's reading ran once a night at `rolodex.reading_time` (21:00), so an email at 10:15 reached
the person's page that night, and Atlas used yesterday's page all day. It now runs at the top of
each hour on the user's clock, but only when something is new up to that hour: someone waiting to
be read had mail or meetings kept since the last hourly reading began (`rolodex_to_read.kept_at`,
set only by what is caught up after the read back, and only when their newest item got newer), or
a Rolodex note was left since the last reading of any kind began. An hour with neither makes no
model call. Every reading but the first fill's still spends from the one daily limit (`daily_usd`,
$5): once it is spent, readings stop until the user's next day, so the cost ceiling is unchanged.
While the first fill's next reading may start, it is handed the new people and notes itself, and
no hourly reading starts for them. The stored kind stays `nightly`: the table's CHECK names it,
and a rename would rebuild the table for a word.

The first hourly reading at or after the reading time is the day's. This supersedes the "then
each night" of `2026-10-24-the-rolodex-reads-a-fixed-list-of-sources.md` for mail, calendar, the
CRM and iMessage, and keeps Slack once a day, as that ADR allows. Its reasons were about reading
Slack's history back and keeping copies, which an hourly read of what is new wouldn't break, but
a Slack app outside the Marketplace reads `conversations.history` about once a minute, and
reading every channel each hour would spend that limit, which the user's chats with Atlas share,
on messages the next day's reading reads anyway. The day's reading reads Slack from the last
day's reading on, never before the day it was connected, and lints; an hour's reading leaves both
to it.

Code can't see a CRM change (only HubSpot, Pipedrive and Salesforce have a reading client, and
none tells Atlas of a change) or a Slack message for every profile. So while a CRM or Slack is
connected, the day's reading runs even when nothing else is new, and each hourly reading that
runs reads the CRM for what changed since the last one. Watching the CRMs with a reading client
for changes, so a CRM change alone starts an hour's reading, is left for later.

## Considered options

- **A reading at most once an hour, whenever something new comes.** Rejected: a 10:15 email would
  start one at 10:16 and a 10:25 one wait till 11:00; the top of the hour is easier to reason
  about and to test.
- **Every hour, with or without anything new.** Rejected: 24 readings a day that find nothing
  would each cost a model call, and the lint with it.
- **Slack hourly too.** Rejected for its rate limit (above).
