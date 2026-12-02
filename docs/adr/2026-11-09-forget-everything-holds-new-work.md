# Forget everything holds new work until it has finished

Status: accepted (2026-11-09). Builds on
[Forget everything is declared by the stores](2026-11-05-forget-everything-is-declared-by-the-stores.md)
and [Forget everything takes Atlas's Wake-ups](2026-10-31-forget-everything-takes-atlass-wake-ups.md).

Forget everything stops the work already running when it lists the sessions to delete. Work that
started after that, while it was still running, was never stopped, and kept what it read: a
first-discovery look admitted partway through kept a forgotten email's words in `messages`,
`messages_fts`, `trace_texts` and `chat_messages_fts`. Only the memory upkeep was held back, by an
OS lock Forget everything took for its whole run.

Two rules now hold it back, one for each way work begins.

**Every background loop of the engine stops while Forget everything runs.** Three reviews in a
row found loops that read the user's data, awaited, and wrote it into something new after the
delete steps: the apps' admission asked the Decision model about an email for seconds, Forget
everything ran start to finish meanwhile, and the admission then stored the change again and
started a Wake-up holding its words; the Rolodex's envelope reading and the pass loop's steps did
the same. Each had been guarded one at a time. Now Forget everything stops all of them at once
(`BackgroundLoops.paused`): every loop's run going is cancelled where it waits, none starts again
until Forget everything has finished, and then each starts as after a restart. A loop that read
before the delete never gets to write; one that reads after it reads what is left. Every
long-lived loop already runs under that one supervisor
(`2026-10-26-background-work-keeps-going-or-says-it-stopped.md`), and each already survives being
cancelled at any wait, since the engine stops it that way, so no loop needs a guard of its own and
a new loop is covered by being started as the supervisor requires. A test lists the engine's own
coroutines partway through Forget everything and fails on any but the stopped loops' supervisors
and the request that asked, so a loop started outside the supervisor is caught. Work a pass hands to
a task of its own (a Wake-up's source being read) stops with it and is given back ready, and Your
voice's learning going, a task of its own too, is stopped before anything is deleted. A loop that
won't stop within half a minute turns Forget everything away before it deletes anything.

**Work that starts outside a loop waits on the lock** (`store.forget_hold`): a run the Agent would
start at once (a chat, an answer on a card) is queued ready instead, with the pictures it came
with, and its chat told "Atlas will start on this once Forget everything has finished" (the job's
own read says it too, so a chat opened or answered meanwhile shows that line, not Atlas at work);
task pickup leaves ready work waiting; no job is claimed, in the engine or `atlas worker` (another
process the stop doesn't reach), and one claimed just as Forget everything began is let go at
once, due again, for a later look to claim; and Your voice's learning, which a chat or Compose
press starts, doesn't start. A message sent while an earlier one is held (or its reply's Ask it
again) stops the chat's held messages, since the new run reads them or replaces one, so each runs
once; outside Forget everything, messages queued for a free place each wait their turn as before. Nothing is dropped: the work waits as it already waits for a free place,
and starts once Forget everything lets go. Work that reads again after the forget by its own rules
(first discovery reading again a batch Forget everything cut off) does so then, never in the
middle.

The hold is still only an OS lock, in any process of the profile, let go on a crash, so nothing
of it outlasts Forget everything; what the lock file holds is never read. Work asks with the lock
shared, for an instant, so the engine and `atlas worker` asking at every pass never hold each
other back; Forget everything takes it alone, waiting a quarter second for askers. A second
Forget everything while one runs is refused, as before.

Admission is held now too: it is a loop, so a change waiting before Forget everything and being
decided on as it runs is cut off there, and goes with the other changes Forget everything deletes.
A change an app tells Atlas of while it runs (a webhook) is still received; nothing reads it until
Forget everything has finished.

## Considered options

- **Repeat the sessions' phase until no new session appears.** Rejected: work that keeps coming
  keeps it going, and work the user asked for while it ran would be deleted, not done.
- **A guard in each kind of work.** Rejected: the gap was a kind nobody had guarded, and each new
  kind would need its own. It was tried for the loops (the pass loop's cut, the envelope reading's
  count) and a review found the next unguarded loop each time.
- **The store's doors for new work take a mark and refuse once a Forget everything began since**
  (`observations.receive`, session and task creation, Wake-up admission). Rejected: every caller
  must carry a mark from before its first read, and a loop writing anywhere else (the Rolodex,
  the memory) still needs its own; stopping the loops covers every write a loop makes.
- **Wait for each loop's pass to finish, then delete.** Rejected: a pass can wait on a model or a
  site for minutes, and loops don't say where a pass begins; cancelling at the wait is what the
  engine's stop already does.
- **Only a flag in the engine's memory.** Rejected for work outside the loops: `atlas worker` is
  another process, and the lock already reached both.
- **Refuse new work while it runs.** Rejected: a chat or a routine run the user asked for would be
  lost instead of late.

## Consequences

- A loop's run is cut off by Forget everything as by a deploy: a job's run going (a Link purchase
  among them) ends cut off, its job due again at once, and never pays twice; a purchase whose chat
  Forget everything deletes goes with it, so the user checks Link's own activity for it. The apps'
  watch sets each app up again as it does when the engine starts.
- A loop that keeps something only in memory across passes loses it at every Forget everything,
  as at every restart (the envelope reading's quota timing, say).
