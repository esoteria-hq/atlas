# A run nobody can continue ends instead of waiting

Status: accepted (2026-11-16).

A sealed run (`run_kind.RunKind.sealed`: a Rolodex reading, the tidy-up, the Coordinator's job,
financial research) shows in no list of tasks, so nobody can press the Continue or Try again that a
stuck wait asks for (`waits.need` is `stuck`: the loop guard's `stalled`, `iterations`,
`check-in`, `context`, a limit met). When its run ends on such a wait, `task_endings.finished`
ends it failed, the wait's notice as its result, where any other run is left waiting. Its
scheduler then sees an ended run and goes on by its own rules: a Rolodex reading's batch settles,
each person tried once, and the next reading starts.

Why: in run `2026-11-16-15-17-24-11287` the first-fill reading read one thread seven times, the
loop guard paused it, and two days later on the engine's clock it was still `waiting`, its seven
people still given to it and no other reading begun, while the Rolodex said it was still filling
and Needs you said nothing was stopping Atlas. Financial research had met the same fault and
works around it in its own scheduler (`financial_recovery.maintain` fails a binding whose run
waits on the user); the fault is the run waiting at all.

## Considered options

- **Time a waiting reading out in the Rolodex scheduler.** Rejected: every sealed run has the
  fault, and each scheduler would learn its own timeout.
- **Show sealed runs' stuck work on Needs you.** Rejected: a reading is Atlas's own quiet upkeep;
  the user has nothing to decide about a loop, and the next reading reads the same people anyway.
