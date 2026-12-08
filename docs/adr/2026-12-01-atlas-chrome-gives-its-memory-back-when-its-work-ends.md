# Atlas's Chrome gives its memory back when its work ends

Status: accepted (2026-12-01, ESO-688).

A Self-hosted Atlas browses in Atlas's Chrome on the user's own computer
(`docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md`),
with one Chrome per task, as on a cloud computer. A cloud computer keeps an idle task's Chrome for
30 minutes (`docs/adr/2026-10-29-idle-task-browsers-close-to-their-page-note.md`). On a laptop
that adds up: after a few web tasks and two quiet minutes, Atlas's Chrome held 61 processes and
about 5.5 GB, none of it given back while Atlas was idle.

## Decision

On the user's own computer (`serve --this-computer`, `idle_closing.ON_THIS_COMPUTER`):

- **A task's Chrome closes once its run lets go of the browser.** The engine releases the browser
  as every run ends (`/browser/release`), and the next idle check, within a minute, closes that
  task's Chrome. A run still going keeps it, up to 10 quiet minutes.
- **Any other Chrome closes after 10 idle minutes**, so one whose run never let go (the engine
  stopped mid-run, or a run quiet for that long) doesn't stay for good.
- **A closed Chrome's caches go with it**, at once rather than at its next start. Its profile
  stays: the sign-ins a site keeps beyond cookies and local storage (IndexedDB, for one) live
  there, and the next Chrome of the task opens the page it last showed.
- **What still waits on the user keeps the browser**: a page parked for their yes on a website card,
  a task they hold with Take over, a request under way, and a page a Secure Form waits on. A
  Secure Form's page is held from its check (`/browser/fill-private/preflight`, every field
  reachable) until its fill, the task's next run (a Dismiss resumes the run), or as long as a
  parked page waits (2 hours).

So an idle Atlas runs no Chrome at all, and the next web ask starts one, signed in where it was.
A cloud computer is unchanged.

## Considered options

- **Only shorten the idle time.** Ten minutes alone still leaves up to four Chromes for ten
  minutes after every burst of web work.
- **Close at once inside the release.** The engine waits a second at most for the release, and
  closing a Chrome (writing back its sign-ins, then waiting for it to exit) takes longer, so the
  close happens at the next idle check instead.
- **Delete the whole profile but its page note.** It frees the most disk, but signs the user out of
  every site that keeps its sign-in in IndexedDB, which the saved sign-ins don't carry.

## Consequences

- **Each web ask after a run ended starts Chrome again** and opens the task's last page afresh.
  What its form held comes back from the service's memory, never a password, a file or what a
  private fill typed; what the page's script kept outside its fields doesn't.
- **A password manager unlocked in Atlas's Chrome locks again** with its Chrome: the unlock lives
  only in Chrome's memory, so the user unlocks it again on most web asks, where before it lasted 30
  idle minutes.
- **A Dismissed Secure Form whose run doesn't browse again** keeps its Chrome up to the 2 hours:
  the Dismiss reaches only the engine.
- **A run that waits more than 10 minutes between two browser steps** finds its Chrome closed, and
  its next step reopens the last page.
- **Task profiles stay on disk**, without their caches, one per task that browsed.
