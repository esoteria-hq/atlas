# A chat's next message carries on in its Chrome

Status: accepted (2026-12-07).

A Self-hosted Atlas browses in Atlas's Chrome, one Chrome per task
(`docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md`), and
each message the user sends after the chat's last one finished is a task of its own. So after the
user took over, typed into a form and handed back, "now submit it" started on a blank page: in runs
`2026-12-07-16-05-20-4123523` and `2026-12-07-16-07-33-4137457` Atlas answered that the browser
only had a single blank tab.

## Decision

- **A chat's message browses in the Chrome its previous message used.** Whenever Atlas has a
  browser (`browsing_place.where_atlas_browses() != "none"`, so both Atlas's Chrome and a cloud
  computer), `tasks.browser_owner` gives a chat's top-level task the
  owner of the session's previous top-level task, when that one finished and its owner completed.
  So every message of a chat names one task, the oldest of the run of messages that carried on,
  and the service keeps one Chrome for the chat: its tabs, the page in front and what a form holds.
  A computerUse Subagent follows its parent along the same chain.
- **Each message browses the Chrome above every message before it.** A message claims the owner's
  lease at the sum of the epochs of the chain's messages up to it, its own last; the owner's own
  run claims at its own epoch as before. Earlier messages have finished, so their epochs no longer
  move, and a message's epoch is at least 1 once it runs, so each claim is higher than any earlier
  message's, and rises again when the message itself resumes. The service refuses a claim at an
  epoch that was stopped, or whose lease ran out without a release (the engine restarted, or the
  service's quiesce), so one shared epoch would leave the chat unable to browse for good. The
  epoch is computed from the stored chain on each call, never written to the owner's row, which
  task authority, replay and wake recovery still read as its own run's. A chain whose sum would
  pass the wire's highest epoch (2^31 - 1, so the service's `authority * 2**32 + fence` holds)
  starts a new Chrome instead.
- **A stopped or failed owner ends the chain.** Stop fences its lease and wake recovery marks it
  stopped, so the next message starts a Chrome of its own. Stopping a later message also stops the
  owner's lease at that message's epoch, sent at once and queued with the message's own Stop, so
  its browser work in flight there is fenced. The owner's task stays completed, so the chain
  carries on past the stopped message, and the next one claims above it.
- **Everything that works in a task's browser asks the owner.** Browser tool requests, the run's
  release, Screen open, Show Atlas's browser (the watch-only window of
  `docs/adr/2026-12-08-showing-atlass-browser-lets-the-user-watch.md`), Take over and Hand back,
  website-send cards, a Secure Form's fill and its
  Do it on the Screen, a saved login's fill after Allow, and a checkout's card fill.
- **Cloud upkeep renews the owner of each running task**, at the epoch the message last claimed
  it. A claim lasts 90 seconds, so a message working in an owner's Chrome would otherwise lose it
  during a long Take over.
- **Hand back on the owner carries the message on.** Each computer update names the owner, so the
  Screen hands it back; a Hand back naming it resumes the chat's newest message when that one
  browses there and waits on the user.
- **Both Atlas's Chrome and a cloud computer.** Any chat that has a browser carries on in the same
  Chrome across messages; when `where_atlas_browses()` is `"none"`, no chaining runs. The store
  reads the place itself (`browsing_place` sits below it in the import layers), so no caller passes
  it in.

## Considered options

- **Key the service's browsers by chat instead of task.** Leases, Stop, Delete, recordings and
  Screen tickets all key on the task; a second key would touch every route and the desktop.
- **Raise the owner's stored epoch as each message starts browsing.** Task authority, replay, wake
  recovery and the Stop queue read a task's stored epoch as its own run's, and a completed task
  would change under them; a write would also have to race the message's own claim.
- **Resume the previous task instead of beginning one.** It would change how every place Atlas runs
  turns a message into a task (corrections, epochs, cards, costs) for a browser concern.
- **Open the last page in the new message's Chrome.** Its profile already does that; it loses what
  a form held, which is what the user asked Atlas to carry on with.

## Consequences

- Two chats still never share a Chrome, and a chat runs one message at a time.
- Stopping a message that carries on sends the service's Stop (site holds ended, recordings
  stopped) to the owner too. The owner's Chrome stays open until its idle close, as after a release.
- The chain is read on every call: one query over the chat's message tasks' ids, statuses and epochs.
- A task's Chrome still closes about a minute after its run lets go
  (`docs/adr/2026-12-01-atlas-chrome-gives-its-memory-back-when-its-work-ends.md`), or after 10 idle
  minutes while the Screen watches it. When it has closed, the next message's Chrome reopens the
  last page on the saved sign-ins with what its form held, never a password or a field holding a
  value a private fill typed, in any form the service's answers hide it.
