# Execution quanta and loop guardrails

Task costs, the execution quantum, the private checkpoint and the Check-in, provider retries and outages, loop guardrails, the web search cap, `OpenUrl`'s failure ceiling, and price, eligibility and CAPTCHA guidance. Moved from `atlas/harness/AGENTS.md`.

- **Task costs are recorded without dollar caps.** Side calls and descendants inherit the
  task's accounting scope. Reservations keep estimated/uncertain costs visible; they never
  pause work at a task or profile dollar ceiling. Stop still fences dispatch.

- **Each execution quantum** (`budget.py`, `checkpoint_call.py`) permits 90 main model calls,
  then a no-tools closing call (`closing_kind`). Usually it is a private checkpoint. Once a
  top-level task has made `check_in_calls` (500) main model calls since the user's latest
  direction (`tasks.calls_since_direction`, reset by a user message, a Correction or Continue), it
  is a Check-in: Hermes's wrap-up, streamed to the user, stored as Atlas's reply and as the
  checkpoint (`checkpoints.check_in`), and the task waits `check-in` with Continue. A Subagent at
  `subagent_calls` (250) instead reports back to its parent and completes. `checkpoints.save_and_yield` fences owner/epoch, revision,
  Stop/protected state and uncertain effects, saves a generation and requeues fairly. The wire
  ends this execution with `yielded` and empty text; recovery continues the same task without
  another user message. Checkpoint usage is separate. `task_progress` retains the loop
  guardrails' counts and delayed provider retries across restart (`task_progress.defer`): each
  wait about 5 s and doubling, jittered between half and all of it so tasks refused together
  don't return together, never shorter than the API's `retry_after` (and at most a tenth
  longer), for at most `model_api_attempts` tries (fewer where the call's route says so of a busy
  model: Gemini's two, `model_providers.BusyTries`) within `model_retry_seconds` of the first
  failure since the last successful call. Then a chat or Compose, whose user is waiting, pauses
  `provider-exhausted` with a `stuck` notification; Atlas's own work waits the outage out
  (`provider`, no card), a minute and doubling to ten, and pauses only a day after its first
  failure (live 2026-11-07 eleven cards stayed paused
  on the user after DeepSeek came back). Work on the user's own plan that met its usage limit
  waits `plan-limit` instead (`plan_limit.waits`): until the reset the plan named, up
  to a minute past it, else a minute doubling to ten, never paused (`transport.md`, the user's
  plan at its usage limit). A chat's own turn waits so too, but with no reset named, or with
  config.yaml's `at_plan_limit: ask`, until the user says
  (docs/adr/2026-12-23-a-chat-waits-out-a-limit.md). Automatic wake never clears Stop or progress evidence.

- **Loop guardrails** (`loop_guards.py`) port Hermes's tool guardrails and run in every
  run: notes appended to repeated results, refusals past `execution:` limits (recorded as the
  step's result, reading as not run), a `stalled` pause only when Atlas calls a refused call
  again (a sealed run, which no one can Continue, ends failed instead:
  `docs/adr/2026-11-16-a-run-nobody-can-continue-ends-instead-of-waiting.md`), and `web_searches_per_run` per run: a search past it is refused, never pausing, and the
  run's next call is its "searched" closing call (`budget.SEARCHED_REQUEST`, no tools), answering
  from what it found, as Hermes ends the turn at its `loop_web_search_cap`; a Subagent's answer is
  its report. Counts belong to the Task under its current
  direction (`checkpoints.revision`); honest waiting (Subagent status, AskUserQuestion, recordings,
  terminal polls, provider waits, `_poll`/`_get_result` names) is never counted. What counts as
  progress, honest waiting or a tolerated failure is each tool's own declaration
  (`registry.in_a_run`, `makes_progress`; `docs/guides/tools/tool-declaration.md`), as is what `speaking` reads
  of a call (`speaks`, `keeps_records`) and what a task waits on after a call that ended the run
  (`registry.waits_on`).
  Failed `OpenUrl` calls use a two-attempt ceiling (or a lower configured limit).
  Successful navigation reads do not reset earlier failures; genuine changes and new directions
  retain their reset. Main prompt guidance distinguishes advertised offers from catalog prices,
  keeps unknown billing/eligibility/renewal terms explicit and reuses verified research.
  A repeat-visit website challenge does not invalidate that evidence; optional gaps do not
  block delivery. Finish independent work before requesting a necessary human-only step; a
  CAPTCHA or human check is tried first and handed over only after the try failed.

A Check-in pauses tool use for its progress message; Continue resumes the same available tools
and accounts. Its closing guidance does not describe that pause as lost access without a prior
tool result establishing an actual source or permission failure.
