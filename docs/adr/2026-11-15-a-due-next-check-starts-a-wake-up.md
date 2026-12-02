# A due Next check starts a Wake-up

Status: accepted (2026-11-15). Amends
[Every Open item gets its check](2026-11-11-every-open-item-gets-its-check.md): an item's check
is no longer a hidden one-off routine. Ticket 02 of `.scratch/one-inbox/spec.md`.

An Open item's Next check (`open_items.check_at`) is the one record of when Atlas looks at the
item again. Each pass of the engine (`proactive.next_check_wakes`) writes one Wake-up inbox row
for every open, followed item whose Next check has come (source `atlas.check`, version
`<item>:<check_at>`, so writing it twice writes it once) and admits it through
`event_dispatch.enqueue`, like any other row. Its Wake-up is ordinary: the `wake_up` toolset, a
first message naming the item, why it is due, its sources and live cards and what to do by whose
move it is, and a card of `origin_kind` 'check' on the item that goes straight to the user. No
Coordinator decides on it.

Why: the Next check lived twice, on the item and in a check routine (`open_item_checks`), and the
two drifted (on 2026-11-11 four items sat 39 hours past their Next check with nothing set to run
them); the Round's upkeep existed only to repair that. A check and a Wake-up did the same work
for the same item by two kinds of run, a check's card waiting for the Coordinator's "show", the
split [The round starts Wake-ups](2026-11-05-the-round-starts-wake-ups.md) removed for the Round.

## Decisions inside it

- **Authority moves to the item.** What a check routine carried is kept on the item
  (`store.next_check_authority`, columns `check_origin`, `check_continues_task_id`,
  `check_request`, `check_limits_json`, `check_ends_at`): whose work it finishes, decided by the
  first work to write the item as a routine Atlas schedules decides it; the limits every writer
  adds; and the end date of the goal it serves, which only comes nearer. `execution_cards.origin`
  reads them for a 'check' card with no routine, so a Next check on an item the user asked Atlas
  to follow keeps that request's authority and limits, and one on an item Atlas began is Atlas's
  own.
- **Retries and ends move to the item** (`store.next_checks`). A failed check sets the Next check
  again after 15 minutes, doubling, at most a day, halving toward the goal's end date. Its first
  failure shows the user no card: its retry is the next step, as a routine's run that runs again
  by itself has none (`tasks._ended_failed`). When the failure repeats (the check before it failed
  too), the item gets one stuck card with Try again, its need line saying what Atlas couldn't
  check and why, and no other while that one stays (`next_checks.failed_again`), as
  [a failing routine tells the user once](2026-10-29-a-failing-routine-tells-the-user-once.md);
  without it a check that kept failing backed off to once a day and nobody was ever told. It is
  the per-key card a failing job raises (`stuck_cards.raise_card`, key `check:<item>`): Try again
  sets the Next check to now, and the next check that ends, well or quietly, takes it away. A
  check that ends without a later Next check leaves the item waiting for news. A goal's end date passed stops
  following the item, the user told on a card, as before. The user's Stop on a check's card pauses
  its item; Resume and Bring back set the Next check to now; Dismiss ends it as a quiet check
  does. A check of the release before still in flight ends the same way. A check whose run lost
  its lease (the engine stalled past it) is neither ended nor fired again: its task goes back
  ready and the same check carries on, as any run's does (`docs/guides/harness/stop.md`).
- **A quarter of the places.** A Next check starts only while checks running or waiting for a
  place take less than a quarter of `execution.active_tasks`; the rest stay due for a later pass.
  No row is written until there is room, so a burst never fills the queue.
- **Proactivity off holds Next checks, as it holds every Wake-up.** The row is written and its
  Wake-up waits at pickup until proactivity is on again; the item's Next check stays as it was.
  A product call: the user who switched Atlas's own work off has switched its follow-ups off too,
  and nothing is lost, since the Next check still stands when it comes back on.
- **A row stands only while its Next check does.** At pickup a row whose item closed, was paused
  or stopped, or had its Next check moved by other work since is let go, saying why; the moved
  Next check gets a row of its own when it comes due.
- **A watch that ends is its item, and no routine repeats it** (`api/one_watch.py`). News about
  an item wakes Atlas on it and its Next check is its timer, so a routine on a repeating schedule
  (a watched mailbox's included) or an app's events, beside the item it serves, does the same work
  twice: live, a chat asked to watch a pull request through GitHub's mail kept its item and saved
  a routine polling the mailbox every 30 minutes, the item first or the routine first (runs
  `2026-11-15-18-21-08-71400`, `2026-11-15-19-02-32-67334`), or a two-hourly one with no end
  (`2026-11-15-19-58-14-51208`), or one waiting on GitHub's mail with no end, then an hourly one
  (`2026-11-16-06-12-59-75899`). Each was a watch by its own fields: it waited on the item's news,
  ended, or looked every hour or more often. A report is none of these: it comes at set times,
  once a day or less, and never ends. So `UpdateRoutine` refuses a routine on a schedule or an
  app's events that waits on an app's news (an event or a watched mailbox), ends (an end date or
  a "Finished when:" line) or looks more than once a day, once the run holds the item (the one
  it names, the one a check is for, or the one the run opened or changed:
  `open_item_routines.tied_item`); `UpdateOpenItems` refuses opening the item while such a
  routine the same run saved is on. Both need the watch to be about the item: named by its id,
  or its words name the item (one of its numbers, else one of its proper names). Neither test
  alone holds: refusing every repeating routine beside a held item lost a Monday pipeline
  summary, refusing one that named the item lost "send me where Acme stands every Monday" beside
  the Acme item, and refusing every watch-shaped one lost an hourly look at another deal. GitHub's events, a
  watched page, feed or Hacker News item, and a one-off look reach no item by themselves, so a
  routine for them stays: a pull request babysat through GitHub keeps its github routine.
- **The user's Stop on the work that began an item stops following it**, as stopping that work
  stopped the routines it derived (`next_checks.stopped_with`).

## What stays for a later release

A migration (`202611151400_next_checks_live_on_the_item.sql`) copies each check routine's
authority onto its item and switches every check routine off; the scheduler never runs one
again. The `open_item_checks` table, the check routines, their goals and origins, the
`openItemCheck` run kind and its prompt section, and the Coordinator's branches for a check card
stay, unused by new items, so a check run in flight finishes on them and the release before still
runs on this database. They are deleted in a later contract release. The Round's stranded-check
upkeep and `check_every_item` are gone now: the Next check needs no repair.

## Considered options

- **Keep the check routine and have it start a Wake-up.** Rejected: the timer would still live
  twice.
- **Reuse source `atlas.round` for Next checks.** Rejected: half its readers assume a round or a
  tidy-up started the row.
- **Let a Next check run while proactivity is off, as check routines did.** Rejected: it is
  Atlas's own work like any Wake-up, and the switch says Atlas starts none.

## Consequences

On a downgrade, the release before's `check_every_item` sees each item's switched-off check
routine and may start it again for an overdue item, so a check can run twice; nothing is lost. A
ready Next check behind a long run on its item waits at pickup (ticket 01's gate).
