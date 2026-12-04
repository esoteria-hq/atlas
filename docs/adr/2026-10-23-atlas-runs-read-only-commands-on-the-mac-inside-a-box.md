# Atlas runs read-only commands on the Mac inside a box

Amended by `docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md`: commands
that change the computer run too, as the user, under each computer's Execution setting; this box
stays for plain reads.

Replaced in part by `docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md`: a command
now asks first, with an "Allow this on your computer?" card, though the box still keeps it
read-only. The text below records the original decision.

In chat, Atlas can run a command on the user's Mac and read what it printed, once the user switches
Commands on for that Mac (off until they do). Every command runs inside a sealed box that macOS
enforces (`/usr/bin/sandbox-exec` with a profile Atlas.app builds per run): the command can read
what Atlas.app can read, except where passwords and sign-ins are kept (the same off-limits list as
Files; since 2026-12-04 at any depth, as Files refuses it, so a project's `.ssh` too), but it can't write outside a scratch folder made for that run and removed after it, has no
network, can't send Apple Events, and can't reach the macOS services that would change the Mac on
its behalf (opening apps and URLs, preferences, the pasteboard, launchd jobs, the Keychain). Where
the box can't be set up, nothing runs. Because the box, not a reading of the command, is what
keeps it read-only, a command runs without a card, as any other read does.

This narrows `docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md`, which said
Atlas "never runs a program or command on the rep's Mac". It came from a gap: on 2026-10-23
Claude, running on a teammate's Mac, read his WhatsApp desktop app's chats by copying
`ChatStorage.sqlite` and querying it with `sqlite3`, while Atlas, which could reach the same file
through Files, could only turn documents into words. Each app's data needed a reader of its own,
and WhatsApp never got one.

## Considered Options

- **A WhatsApp reader of its own**, like iMessage's: rejected, because it solves one app; the next
  app's data would need another.
- **A read-only SQL query over any database file Files can reach**: rejected as too narrow, since
  much of what the user asks about is settings, logs and plists, not SQLite.
- **A full shell on the Mac, with each command judged read-only or not, cards for the rest**:
  rejected. Telling for certain whether a command only reads is not possible, and Atlas often
  works with nobody watching; the box makes that judgement unnecessary.
- **Copy files to the cloud computer and query them there** (`mac_file_to_cloud_computer`, then
  `terminal`): left as it is but not the answer, since it caps files at 100 MB, misses rows still
  in a database's `-wal`, copies whole histories to a cloud machine, and needs a cloud computer.

## Consequences

- The box allows by default and denies what changes the Mac. Every service lookup is denied but
  user and group names (`com.apple.system.opendirectoryd.libinfo`) and Spotlight
  (`com.apple.metadata.mds`), so `defaults read` and `log show` don't work and `plutil` reads
  preferences instead. What it stops is proven on real macOS by
  `desktop/tests/main/mac-commands-box.test.ts`, which CI's `mac-commands` workflow runs on a Mac
  whenever the box or the off-limits list changes.
- Reading another app's data needs Full Disk Access for Atlas.app, the same grant iMessage asks
  for; the box is a child of Atlas.app, so macOS credits the grant to it.
- A run ends when its command exits or at its time limit, its process group and every process
  still descended from it stopped. A child that leaves both its group and its parent can't be
  found again, so every process in a run inherits a hard CPU-time limit of the run's seconds: it
  stays in the box with nowhere to write or send anything, and is ended if it keeps working.
- Stop on the engine stops Atlas waiting at once; the command itself ends at its time limit (at
  most two minutes), since the device line has no frame to cancel an ask.
- Apple marks `sandbox-exec` deprecated but still ships it. If a macOS release drops it, Commands
  refuses rather than running a command unboxed.
- Commands that change the Mac, and Windows, are out: changes stay with Files, Notes and iMessage.
