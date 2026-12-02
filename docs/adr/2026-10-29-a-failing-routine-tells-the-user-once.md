# A failing routine tells the user once

A routine's run waiting for the user to reconnect an account has no card of its own. It waits as
`lost-access` (`store/lost_access.py`, the accounts in `reconnect_waits`), and the connection's own
stuck card is the one notice for every run waiting on that account. A later run of the same
routine joins the wait, and the recovery loop carries each run on by itself once its accounts are
connected again, or stops it once one is removed. A run that fails while its routine runs again by
itself (a schedule or an app event) ends quietly in the routine's history, with no card and no
notice. Its next run reads the failure in routine memory, each unfinished run with when it ran and
why, and is told to act on a repeat: repair the routine, pause it and say once what to reconnect,
or switch it off and say which result stops arriving. A run the model answered always ends quiet:
repairing the routine is the runs' own work. Only a failure before the model answered (a watched
page or feed unreadable in the free pre-check, a run that couldn't start) that repeats, with no
card of the routine stuck yet, is shown once as a Try again card (`store.routines.fails_quietly`),
since no run can act on it. A one-off's failure keeps its stuck
card, since no run comes after it.

Timed runs used to retry twice and then raise a stuck card every time. A routine that kept failing
put the same error card in front of the user on every run, and one lost sign-in gave every routine
reading that account its own Connect card. A card is for something the user does or decides; a
failure the next run will meet anyway is neither.

This amends `.scratch/card-system/spec.md` decision 1 for routine runs: work an Atlas card owns
still becomes stuck when it ends failed, except a routine run whose routine runs again by itself.

## Considered options

- **Keep a stuck card for every failed run.** Rejected: it shows the same failure every run,
  which is what the user asked to stop.
- **Never show a routine's failure.** Rejected: a failure that happens before any model call (a
  watched page that no longer loads) gives no run the chance to act on it, so the routine would fail
  silently forever. One card on a repeat covers that case.
