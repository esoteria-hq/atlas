# A quiet Google account is read anyway

Status: accepted (2026-11-25). Amends "Atlas never checks an app on a timer"
(`docs/specs/2026-10-14-google-source-observation.md`, Chat and Meet;
`docs/specs/2026-10-15-proactive-coverage-and-acceptance.md`) for Gmail and Google Calendar.
Amended by [Mail nothing tells Atlas about is read every few minutes](2026-11-30-mail-nothing-tells-atlas-about-is-read-every-few-minutes.md):
mail with no push set up is read every three minutes.

## Context

Atlas read Gmail and Google Calendar only when Google's push woke a reader (`source_wakes`), once
as the engine started, and while a read had more pages. With no notice, nothing read, and with
nothing read, nothing failed. From 22 November one user's Gmail went unread for more than three
days (ESO-384). Every Gmail notice was refused (fixed by ESO-418), and a page of mail was stuck being
cut off (fixed in ESO-384). Neither showed: Gmail's health read only its watch, which stayed
current, so `source.list` said Monitoring and `stuck_connections` made no card. The
`gmail-silent` alarm counts the quietest profile on the server, so one profile's silence never
sounded it.

Google says notices can be late or dropped. Its advice is to read history anyway after a spell
with none: "fall back to periodically calling history.list after a period with no
notifications" (https://developers.google.com/workspace/gmail/api/guides/push). Calendar's push
guide gives the same advice for its sync token
(https://developers.google.com/workspace/calendar/api/guides/push).

## Decision

- **Read anyway after 15 minutes.** A Gmail or Calendar reader with a push binding
  (`callback_url`) wakes as a notice would when it has had no good read for
  `quiet_sources.READ_ANYWAY_AFTER` (900 s). It must be resting, with no wake due, no failure
  backing it off and no pages left (`quiet_sources.wake_quiet`, called by `source_observers`
  for each account it reads, so it only runs when proactivity is on). Every successful read,
  one a notice woke included, sets `last_observed_at`. So while notices flow, a reader is never
  quiet and never read twice. The read is the reader's own (`_mail` or `_resource`), under the
  same pacing, quota and authority checks. Each Gmail mailbox or calendar costs at most one
  incremental call per quarter hour.
- **An hour without a good read raises it.** A reader with no good read for
  `quiet_sources.UNREAD_AFTER` (3600 s) starts an episode, kept as a row
  `unread:<reader key>` in `source_positions` (`store.unread_sources`). A product of an account
  is unread while any of its readers is, since an account can have up to 64 calendars and one
  outage would otherwise log 65 ERRORs. As a product becomes unread, Atlas logs one ERROR naming
  it and the connection's `in_logs`. The profile's worker reports how many products are unread,
  each account's counted once (`atlas.sources_unread`, `proactive.run_metrics`), for the
  `sources-unread` alarm. The product's health reads Interrupted ("Atlas hasn't read Gmail for over
  an hour: …"), so `stuck_connections` makes the connection's Stuck card at once: the hour was
  its grace. The next good read ends the episode, which settles the card. Checking twice in one
  episode logs nothing more, and a restart keeps the episode. The card's Try again wakes every
  unread reader, so its need line ("Press Try again so Atlas reads Gmail now") holds.
- **Only what Atlas is meant to read is unread.** An episode ends when its reader is no longer
  read (a calendar the user dropped, a Gmail push binding removed), when its account needs
  reconnecting, its app is switched off or its reading isn't allowed, and, for every account,
  while proactivity is off. Ending the episode rather than leaving the alarm to filter keeps one
  meaning for a row: Atlas is meant to read this and can't. The alarm, the health and the card
  then agree, and an account that needs reconnecting keeps only its own Reconnect card.
- **Microsoft is left as it was.** When Graph drops notices, it sends a `missed` lifecycle
  notice, and `graph_events` wakes the reader for every lifecycle notice. Google has no such
  signal.
- **Drive is left as it was.** The ticket named Gmail and Calendar, and a whole-Drive change
  feed can be long. Drive can join later by adding its readers to `quiet_sources.readers`.
- **Nothing else is read on a timer.** Products with no push set up (a run on the user's own
  computer), Chat, Meet and every other app keep the old rule: Atlas reads them while it works.

## Consequences

- The `sources-unread` alarm sounds only once it is made on the server (`infra/server/README.md`,
  the run alarms). Until then, the ERROR reaches the developer through the daily health check,
  which groups the day's ERROR lines (`scripts/health/brief.md`, Errors).
- Switching proactivity off ends every episode, so the Stuck card settles; switched back on, a
  reader still failing starts a new episode, and a new ERROR, on the next pass.
- A page of mail that takes more than an hour to read across checks also starts an episode,
  because no read finishes in that hour.

## Considered options

- **Health compares `last_observed_at` itself, with no stored episode.** Simpler, but the ERROR
  would log on every pass, or again after each restart. Health would also call Gmail stuck while
  proactivity is off and nothing is meant to read it.
- **A new table for episodes.** A migration, a Forget everything entry and a finished-work entry,
  all for one row per reader. `source_positions` already keeps each reader's own rows: its
  watch, its resume point, its collector's failures.
- **Read on every Round.** The Round runs hourly through the user's day only, and starts model
  work. Fifteen minutes and the reader's own incremental call are cheaper and sooner.
