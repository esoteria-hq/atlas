# Tasks

Tasks and their runs: the task runtime and action policy, costs without dollar caps, why a task waits, compaction and task continuity, and to-do lists. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

Current task/approval/computer behavior is defined by `docs/specs/2026-10-10-atlas-task-runtime.md`
and `.scratch/cloud-computer-reliability/spec.md`. The controlling action policy is
`docs/specs/2026-10-15-requested-work-autonomy.md`: supported requested reversible edits run
within checked scope, as do permitted research/navigation and private preparation. Outbound
communication, sharing and campaign sends require their action-specific card; protected and
unknown effects retain review or refusal. Connected research credits may execute within scope.
See `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`. Protected login requires explicit
Take over and Hand back. Durable tasks and general subagents operate independently of a Device.
A routine's, Atlas's own or an event's run never fills a Vault secret or shows a Secure Form: at a
sign-in saved sign-ins don't pass it leaves a login card (`store.login_cards`, one per routine and
site) and finishes the rest of its work (`docs/specs/2026-10-29-cloud-computer.md`, Routines and
logins).
Routine configuration and execution delivery also follow
`docs/specs/2026-10-11-routine-chat-and-results.md`: routines saved with no yes
(`docs/adr/2026-10-29-routines-save-without-a-yes.md`) and durable routine results/questions on
Approvals. A routine's results reach Approvals only: the chat that set it up confirms it, and
nothing of its runs comes back there
(`docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md`).

Task execution records model, paid-tool and computer costs without task/profile dollar caps;
the one dollar limit is an invited guest's Free week's Model allowance, which the builder enforces
from outside (`docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md`).
Legacy execution.task_usd and execution.profile_day_usd settings are ignored. Computer resource
limits and the checkpoint quantum remain independent (docs/adr/2026-10-11-task-execution-tracks-costs-without-dollar-caps.md).

- Why a task waits (`tasks.wait_reason`) is one of the waits `store/waits.py` declares, each
  with its kind (on the user, on a limit, on Atlas's own work) and its meaning for the user;
  writers take a `Wait`, and readers ask a kind, a meaning or a named group there instead of
  listing waits. The column has no CHECK, since older releases wrote waits no longer written;
  `tests/store/test_waits.py` holds every wait the code spells out to the declaration.

## Compaction and task continuity

Implemented behavior and per-call bounds: `docs/specs/2026-10-11-atlas-compaction-continuity.md`.
All agent surfaces share task-scoped summary coverage and retained source retrieval. A 90-call
quantum emits typed `yielded` with empty wire text, saves progress and fairly resumes the same
task, except the quantum that passes 500 main model calls since the user's latest direction: it
ends in a Check-in, `complete` with Atlas's words streamed, and the task waits `check-in` (a
Subagent at 250 reports back and completes instead). Repeats follow the loop guardrails
(`atlas/harness/loop_guards.py`). Task panels show checkpoint generations quietly; chat/meeting remain attached and Compose
keeps its listener through yields and disconnects. Compose submit carries its replay epoch/cursor;
authenticated session resume/replay can observe Compose but prompt/history editing stay chat-only.
Durable snapshots distinguish pending ready/provider retry work from final completion. Stop and
protected/uncertain state fence rewriting and requeue. Persistent stall/backoff evidence is reset
by authenticated Continue/new direction, never by scheduler ticks. Model/tool costs remain tracked.
Routine observations and staged progress/quiet delivery survive automatic checkpoint claims;
explicit Continue/new authenticated direction reconsiders quiet delivery.

## Task to-do lists

See `docs/specs/2026-10-11-atlas-task-todos.md`: optional durable Task-local TodoWrite progress,
revision/owner/direction fences, bounded current context and read-only shared Task panels.
Statuses are recorded claims. A new top-level Task continues its session's newest list, and a
run with open items gets one reminder before its final answer; the list never decides completion.
Plans and goals are deferred.
