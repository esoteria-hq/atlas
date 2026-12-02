# The builder tells Slack when the model can't be called

When Atlas's AI model can't be called for anyone (its key missing or refused, its account out of
credit), work waits for it (`docs/adr/2026-10-25-a-model-nobody-can-call-holds-the-work.md`) and
the user reads only that it's on Atlas's side. Which key or account needs fixing was only in the
profile's log, which nobody reads day to day, so every user's work could wait for hours before
anyone knew (issue 79, developer 2026-11-04).

The engine now keeps the cause in the server's words (`ModelNotSetUp.cause`: the API and its key
or account) beside the user's words in the profile's `model_problem` row; `model.health` still
returns only the user's words. The builder, which already sweeps every Account each minute as root
and alone holds the Accounts Slack webhook with the gateway and the machine broker, reads each
running profile's row straight from its database, read-only and without migrating it
(`infra/server/profiles.py`, `model_problem`). Slack hears once per cause as it starts holding work,
with how many profiles and runs it holds, and once when no running profile's work waits on it at two
sweeps in a row. What has been told is kept in the Accounts store's `notices`, as the capacity
marks are, so a restart doesn't say it again.

## Considered options

- The profile posts to Slack itself: every profile would need the webhook, which only the gateway,
  the builder and the broker may read, and each of them would say it once per profile.
- The profile writes a marker file the builder reads: a second copy of the row's state that a crash
  between the two can leave stale.
- The builder runs `atlas` as each profile's user every minute, as profilectl does for changes: a
  Python start per profile per minute to read one row.
- The builder reads the row as root, read-only (chosen): the row stays the one source, and root
  already reads profiles' databases for the deploy's copies and the daily backups.

## Consequences

The builder reads one table of the profile's schema (`model_problem`, and `tasks` for the count),
so a migration that renames them must change `model_holds.problem` and `held`, which both sides
use. A profile not yet migrated, or busy past the read's wait, can't be read that sweep; such a
sweep starts what it can see and ends nothing. "Over" means no running profile's work waits on the
cause: the model works again, or the users stopped what was held; the message says either. A held
run trying again lets its profile's row go for a moment, which is why the end needs two sweeps.

Amended 2026-11-17: Slack is told at the first sighting, which can now be up to a minute before
the user's line (`docs/adr/2026-10-25-a-model-nobody-can-call-holds-the-work.md`).
