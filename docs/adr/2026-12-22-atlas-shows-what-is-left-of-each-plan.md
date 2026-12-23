# Atlas shows what is left of each plan

Atlas said a plan had a limit only once the work had stopped at it.

## Decision

Each plan's own program is asked how much is used, and Atlas shows its figures as given.

- Claude Code answers `get_usage`, the figures of its own /usage. Codex answers
  `account/rateLimits/read`. Neither spends a turn or a token, and Atlas reads no sign-in of theirs.
- They are read when something shows them and when a reply ends, at most once a minute, and kept only
  in memory. Nothing polls.
- **What can't be read says so.** A failure is never 0%: a user would start work they can't finish.
  An old reading says when it was made, and a limit past its reset isn't shown.
- The composer's ring shows the chat's context until the plan is 80% used, then the plan, since
  running out of that stops the work. Opened, it shows every plan at any time.
- Claude calls `get_usage` experimental. An answer Atlas doesn't recognise counts as no answer.

A pasted Claude token (`claude setup-token`) can't see the plan's limits. Antigravity's `agy usage`
isn't read yet: its answer was never seen on a signed-in plan.

## Considered options

- **Keep what turns report on the way** (`RateLimitEvent`, `account/rateLimits/updated`), as an
  earlier draft did (#506). Rejected: Claude names one limit at a time, and nothing is known until a
  turn has run.
- **Call the vendors' usage endpoints.** Rejected: that takes the user's sign-in out of their program.
