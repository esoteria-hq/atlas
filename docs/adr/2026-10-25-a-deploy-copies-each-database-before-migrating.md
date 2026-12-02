# A deploy copies each database before migrating it, and profiles are backed up daily

Status: accepted (2026-10-25).

A deploy migrated every profile's database in place, then restarted. Over fifty of the migrations
rebuild a table (`RENAME TO`) and one drops a column, so a release once deployed couldn't be
rolled back safely: the release put back ran on a schema it never knew, and a migration failing
halfway left part of it applied. Nothing backed up a profile either; the README's daily EBS
snapshot was never set up by anything in the repository.

Now, before migrating a profile, a deploy copies its database beside itself
(`atlas.db.pre-<release>`) with SQLite's backup API, which reads a consistent snapshot while the
engine keeps writing, and checks the copy whole. A migration that fails stops that profile and
puts its copy back, and the deploy stops. Any failed deploy puts back every copy it took before
putting the previous release back, so the release put back runs on its own schema. The engines
keep running while their profile migrates and until the restart (up to a minute since the graceful
stop), so for those moments the running release still meets the new schema, as before; migrations
expanding before they contract is what keeps that safe. The writes the failed release's engines
made in those minutes are lost; that is the price of never putting old code back on a new
schema. A later `rollback --restore-databases` does the same for the
release one step back, losing everything written since it went live, so it is a choice the
admin makes, not the default. The copy a deploy takes and the live release's are kept, so a
deploy that fails leaves the live release able to roll back. Any older copy goes once the new one
is taken, or first when it is what leaves no room (2026-11-05, when a full disk refused every
copy); the live release's copy never goes to make room, so the new copy is refused instead, which
is safe because nothing migrates without it. Keeping only the newest copy was tried and undone: a
deploy that copied and then failed had already dropped the live release's copy (CI's server
workflow, 2026-11-05).

Separately, `atlas-profile-backups.timer` backs up every profile daily (database, config,
SOUL.md, memories and the Rolodex; never credentials), checks each, keeps seven on the server
and, when `/etc/atlas/backups.json` names a bucket, uploads each to S3 encrypted with KMS and
keeps two on the server, S3 holding the history. The
conformance checks restore the newest backup into a scratch folder and check it, in CI and
whenever an admin runs them; a deploy's own smoke check leaves that out, so a bad backup on disk
never rolls a deploy back (and with it the databases).

## Considered options

- **EBS snapshots of the server's disk:** whole-disk and crash-consistent, but a restore replaces
  every profile at once, needs AWS to do, and nothing in the repository makes them.
- **A plain file copy before migrating:** torn while the engine writes to its WAL.
- **Stopping every profile for the copy and migration:** consistent without the backup API, but
  every user waits on the slowest profile's copy.
- **Copies and daily backups by root on the server, S3 when configured (chosen).**

## Consequences

Each copy needs the database's size free on the server's disk; a copy that would leave less than
15% of the disk free is refused, which stops the deploy before anything migrates. Migrations
should still expand before they contract (CODING_STANDARDS.md), so the copy is a safety net,
not the plan.
