# The tool loop

Shape rules before a send, a tool that ends the run, saving before acting, waits on busy providers, the to-do reminder and the answer before a Connect card, Task to-do lists (`TodoWrite`), and the browser rules. Moved from `atlas/harness/AGENTS.md`.

Browser guidance prefers numbered page elements; visual-only controls use LocatePageTarget and
ClickPoint or DragPoint. Complete bounded paths are checked as one action;
partial/lost outcomes require reconciliation. Pixel observations go through the existing transient vision side call,
and requested scope sees their words beside live target/form evidence.

- **Shape rules before every send** (`messages.well_formed`). Every tool call gets exactly one
  result, right after it: a call a crash left unanswered is sent with a "No result" error, a
  stray result is dropped; the stored history is never changed. Unknown tools, arguments that
  aren't a JSON object and tools that raise come back to the model as error results
  (`tools.registry.dispatch`), so the loop keeps going. A call's arguments are made clean once, as
  the call arrives, before anything stores or reads them (`model_markup.json_cleaned`): a raw
  tab or line break inside their text, which DeepSeek sometimes writes, is escaped, and DeepSeek's
  DSML tags are taken out; arguments that are already clean are kept byte for byte.

- **A tool may end the run.** When a call's `ToolOutcome.ends_run` (a tool registered with
  `ends_run`, such as `AskUserQuestion`), the run ends after the round's calls with the reply's text,
  status `complete`, and no further model call; a correction waiting still keeps it going.

- **Save, then act.** The model's reply, its function calls included, is saved before any of
  them runs, and each result right after its tool ran, so a crash or resume never repeats a
  send. Tools run on the event loop, each as its own task (`tool_call.run_call`, through
  `tool_step.run_tool`), so the engine keeps serving while one waits and the run reports
  meanwhile. Two or more neighbouring calls of one step that only read safely
  (`tool_batches.batches` / `tool_effects.parallel_safe`) run at the same time, bounded by
  `tool_batches.MAX_CONCURRENCY` and keeping rate-limited external provider families sequential
  within a batch, each saving its result as it finishes (`tool_batches.together`; closing the run
  closes them all). Only a tool that declares `InARun.side_by_side` (reading a Gmail thread) goes
  beside others of its family, up to `MAX_CONCURRENCY` a batch, saved in call order
  (`side_by_side`). When Gmail is busy only the earliest asks it again, the others each waiting
  their turn, and threads are read one at a time for the next two minutes; so are those past the
  sixteenth in a minute, a third of what Gmail allows. Every other call runs alone, in call order,
  and no call crosses it (Hermes's tool batches). A stop, a restart or a pause to reconcile is
  looked for
  before each batch. At the top of each turn, before its model call, the loop also looks for an
  allowance pause that marked the run mid-turn (`task_suspension.stops_at_its_turn`) and ends
  `interrupted` there; the rest of the marked reply's tool calls still run first, and a run that
  answered with no next turn ends done, its mark cleared (`task_endings.finished`). Each call's `ToolContext` names its `tool_call_id` and the tools the session was
  offered (`offered`), so a tool never points the model at one it doesn't have.

- **Waits on busy providers are reported as they happen.** A tool that waits before trying a
  busy provider again tells its `ToolContext.waiting` (the provider as the user knows it, why in
  the user's words, the seconds) for as long as the wait lasts; the run yields `ToolWaiting`
  with the step's latest wait still going, and `ToolWaiting(call_id, None)` once none is, always
  before the step's `ToolComplete`. Closing `Run.events` or cancelling the task iterating it
  cancels the tool running.

## Task to-do lists

See `docs/specs/2026-10-11-atlas-task-todos.md`: optional durable Task-local TodoWrite progress,
revision/owner/direction fences, bounded current context and read-only shared Task panels.
Statuses are recorded claims; plans and goals are deferred. A reply that would end a run while
items are pending or in progress is kept as written (stored and shown) and the run makes one more
call, a Task note ending with `TODO_REMINDER` written before it: Hermes's stop gate with deepagents'
plan hygiene words. The answer after it ends the run whatever the list says; the first answer is
`MessageComplete.held`, whose `MEDIA:` files are published too and which stands when the last
call wrote nothing. No reminder when `AskUserQuestion` ends the run, on a stalled pause, at the
quantum's checkpoint or on its last call before it, or once Stop is asked; a correction taken
during the reminder call takes its place
(`docs/adr/2026-10-14-to-do-lists-continue-across-a-session.md`). A run that ends on a Connect card
(`AskToConnect`) whose response had no words makes one more call likewise, without tools, a
Task note ending with `ANSWER_BEFORE_THE_CARD` written before it, so the card always sits under an answer
(`docs/adr/2026-10-22-a-connect-card-is-a-row-under-the-answer.md`); not at the checkpoint, after
Stop or with a correction waiting.

## The browser in a run

Browser input consumes the model response's observation. Later browser inputs in that same
response are recorded as not run and returned for replanning; intervening reads do not certify
preplanned input. This applies through concrete deferred calls and tab switch/close too.
`browser_round.py` owns this rule; existing scope, execution, Stop and uncertainty fences remain.

Browser stagnation supplements exact-call/cycle guards with complete protected page fingerprints
before shortening. Reference numbering and action-only feedback are excluded. Counts survive
Task continuation; condition waits, status queries and navigation/history recovery remain
available. Actual page/transfer progress releases stagnation under existing repeat thresholds.
See `docs/adr/2026-10-22-browser-progress-comes-from-observed-state.md`.

`AnswerPageDialog` is browser input with exact live dialog evidence. The requested-action check
judges its observed accept/cancel effect under the same task authority; dialog text cannot
expand that authority. Within-scope ordinary confirmations need no extra user question. New
choices retain the existing decision/review route. Lost response effects enter reconciliation.

`browser_history.py` implements the opt-in `token_trials.browser_history_compaction` pilot,
off by default pending matched live completion/cost/duration/cache evidence. It follows the
session's frozen prompt version. `loop_history.py` uses conversation_notes history with its recorded notes and transient
pictures, then projects older large browser snapshots in batches of four while retaining at
least the newest two observations. Immutable originals/source references remain readable;
non-snapshot outcomes and file/uncertainty metadata survive. Pending/unknown modal, explicit
uncertainty/error and exact recorded results are preserved. General pruning reuses that outcome
projection instead of generic browser stubs; ordinary compression still retains sources.
The common web-evidence label lives in `source_evidence.py`; tools re-export it from untrusted.
Neither source evidence nor historical observations grant authority or fresh action references.
