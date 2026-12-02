# Atlas compaction and long task continuity

Chat, meeting Page asks, Compose, scheduled/manual routines, authenticated events, children and
recovered tasks use the same harness policy. Every routine occurrence keeps its own task/session.
Current authenticated task directions and corrections reach the model independently of
historical summaries, in the Task note written into the conversation when a run starts, after
the user's words a run takes in, with a request Atlas makes and after every compaction, as
the newest (`docs/adr/2026-10-22-the-conversation-is-written-once.md`). Child scope, outcomes,
recorded step status/receipts and the latest task checkpoint in each note are built from durable
state. A model summary never grants permission or overrides
Stop, supersession, Take over or reconciliation.

The 2026-10-17 Task-note ADR separates trusted authority from reference state: source passages,
reports, changed Memory and skill descriptions are labelled evidence before the final developer
guidance. Tool results carry engine-recorded source references. A forward migration retains
these beside messages and legacy retained sources; newly saved files keep immutable sidecars.
Saved identity includes provenance so distinct origins cannot overwrite each other's reference.
Pruning and compression preserve bounded references independently of generated summary prose.
Legacy data without provenance remains unknown evidence. Existing task/profile visibility applies.

## History compression

`config/models.yaml` chooses GPT-6 Luna, high compression effort and a 250,000 input-token trigger.
The input OpenAI measured for the session's last call, while its reply is unedited and no
compression came after it, decides: newly sent data is added to it, and it is never raised to a
character count (Hermes's usage anchor). Without one, the complete outgoing request is estimated
at four characters a token, including the frozen prompt, fresh task data, tool schemas, output
schema, history and image allowance. Encrypted reasoning counts nothing in that estimate: it is
ciphertext OpenAI prices by its own count, several times smaller than its length (live
2026-10-21 a chat measured at 132K estimated 262K and compressed three times in 20 minutes).
Billed reasoning output is not assumed to be ordinary text.
The trigger is an operating setting. `llm.request_budgets` separately sets a conservative total
budget for each supported model (512,000 tokens initially), minus answer and reasoning headroom.
Changing routes requires an explicit budget. These numbers are not advertised provider maxima.

Compression keeps the recent approximately 25K-token tail, allowing whole exchanges up to about
37.5K. It summarizes older visible turns with a 2K–10K-token target and 16K answer allowance.
The summarizer is also given the task Atlas is on now, its ask and the user's directions, since
the newest of them stay in the tail: the summary's Active task is that task, and the other
requests in the turns go under Earlier requests with how each ended.
Later summaries fold in the previous applicable summary. Sources are labelled by original message
ID, sampled across covered records when large, and paired with bounded exact dates, identifiers,
artifact paths and retrieval anchors. Recognizable credentials are redacted from summary sources,
output, retained source copies and tool recall. Original user messages stay intact on disk.

Coverage is stored separately for each summary. A task sees its own and earlier terminal task
history; if a newer task compacts shared originals, an older task still sees those originals until
its own applicable summary covers them. Compression preserves session/message identity and display
history. It captures summary generation, execution and authenticated direction revision before
calling the model and atomically applies only the captured coverage while that revision remains
valid. Newly arriving messages remain outside the captured rewrite.

Empty, malformed, oversized and ineffective summaries preserve originals. Summary transport
failures retry only when eligible, with persisted attempts and exponential backoff. The defaults
under `execution` are `compression_attempts: 3` and `compression_retry_seconds: 1` (also used by
internal checkpoint calls). Scheduler ticks and process restart do not reset attempts; a new
source/direction or authenticated Continue changes eligibility. A failed soft-trigger compression
can proceed only if the full request still fits. Repeated provider overflow or an indivisible
oversized instruction leaves a `context` blocker. Continue/new direction can recover it.

`compaction_attempts` stores boundary hash, trigger, model, scoped coverage count, approximate size
before/after, attempts, duration and outcome. Logs contain metadata only. Model and tool usage
remain tracked; there is no task/profile dollar ceiling.

## Retained sources and finite calls

Large model-only source context and tool outcomes are saved results of the reading task's session
(`.scratch/context-and-cache/spec.md`, One store for long results), read with `read_file` and
`search_files`. Their request copy is bounded. Before that they were retained under the task with
stable source IDs, which `read_file` still opens; `source_read`, in the sessions pinned with it, reads at most 32,000 characters or locates a phrase
at a stable original-text offset, including Unicode. Reads beyond the end return an empty completed
part at the final offset. References survive restart until normal task/session deletion. A profile uses
its own database; reads require the same task family or an earlier terminal task in the same
session. Authored instructions are never silently shortened. Saved results are read by any session
of the chat's task trees (`tasks.family_sessions`), so a parent opens what its Subagent saved and
the other way round. Older pinned prompts upgrade to `task-note-v1` on their next run; only
sessions already pinned with `source_read` keep it.

| Call path | Bound and recovery |
| --- | --- |
| Main chat/meeting/Compose/routine/event/child | Shared compression; large attached data/results retained by task; complete instruction guard |
| Compression summary | 400K-character sampled historical input, bounded per-message view and previous summary; independent transport guard |
| Memory upkeep | 40,000 characters of new messages a pass (Atlas's replies cut to 1,000 each), the rest the next hour; no tools; no foreground rewrite |
| Titles | First 1,000 characters of the user's words; bounded output; no title until one lands |
| Vision | Transient image allowance of 16,384 estimated input tokens per image; complete question and route guard; readable failure |
| Scope check | Full authenticated direction and proposed action; bounded referent context; oversized authority denies with a recoverable narrowing explanation |
| Routine interpretation | API sentence capped at 6,000 characters; finite output and complete route guard |
| Your voice | At most 20 samples of 1,500 characters; finite output and complete route guard |
| Fix box | Complete authored correction and current record; finite output and complete route guard; failure leaves record intact |
| LLM wiki | Quick look 3,000 characters; readings split at 400K UTF-8 bytes even inside a dense page; accepted part findings and page/offset cursor retained |
| Rolodex | Mail/CRM sources split at 300K bytes and grouped below 400K; stable message label/offset and quote validation; accepted multi-part reads retained before next call |

Partial mail is explicitly identified; a cut sentence cannot prove a commitment or completed action.
Document parts report the actual page and within-page offset. Legacy accepted 50-page groups
resume at the following group; new reads persist the next source page/offset. Existing ingestion spending/time
budgets, worker cursors, quote checks and provider policies remain in force. Full fixed context that
cannot fit receives the route's explicit input-size error rather than an automatic truncation of
its authority. Budget estimates are conservative approximations, not exact tokenization.

## Checkpoints, waits and scheduling

`execution.iterations` defaults to 90 main model calls per execution quantum. Unfinished work makes
an internal no-tools checkpoint call, records its usage as `task_checkpoint`, then atomically saves
body, task/direction revision, original coverage and generation. The same task becomes ready,
releases its owner/lease, resets only its quantum counter and moves behind other ready work in its
priority class. Recovery claims a fresh epoch and reconciles uncertain effects before dispatch.
Routine occurrences retain their accepted monitoring observation and staged progress/quiet outcome
across automatic checkpoints and claims. Initial source comparisons run once per occurrence; an
authenticated Continue or new direction reconsiders quiet delivery.
The scheduler scans beyond blocked session/routine candidates. Checkpoint, title, summary and
other side calls do not consume the next quantum.

Long running is no longer unbounded (`docs/adr/2026-10-14-long-tasks-are-guarded-as-hermes-guards-them.md`).
Each task counts its main model calls since the user's latest direction (a user message, a
Correction, an answer or Continue). At the end of the quantum in which a top-level task's count
reaches `execution.check_in_calls` (500), the closing call is a Check-in instead of a private
checkpoint: Hermes's wrap-up, without tools, asking Atlas to tell the user what it has found and
done, what is left and the next step. Its reply streams to the user, is stored as Atlas's reply and
as the checkpoint, and the run ends `complete`; the task waits `check-in` (needs you, a
notification, Continue; a routine's shows on Approvals). Continue or a user message resumes the same
task and restarts the count; Continue is recorded as the user's "Keep going." in the chat. A Subagent never checks in: at `execution.subagent_calls` (250)
since its assignment or its parent's latest direction, its closing call asks for a report to its
parent, which becomes its result, prefixed with the limit it stopped at, and it completes. A
failed closing call is handled as a failed checkpoint. Spending is recorded, never capped.

The typed `message.complete` status `yielded` ends an execution without completing its objective.
Its wire text is empty. Automatic child/command waits also yield quietly rather than completing
the objective. Resume reports their continuing state. Chat and meeting views stay attached, task panels show checkpoint progress,
and Compose keeps listening without presenting/inserting a checkpoint. Compose carries a replay
cursor; reconnect uses replay, and stale/restarted connections restore current durable results.
Only ordinary completion, blockers and required user input generate existing generic notices.

Temporary main-model failures (a busy or failing API, no answer, a stalled or cut stream) use
persisted delays of about five seconds, doubling, jittered and never shorter than the API's
Retry-After; once `model_api_attempts` tries are used or the next would start past
`model_retry_seconds` from the first failure, the task becomes `provider-exhausted`. Successful
main calls clear provider retry evidence. A reply stopped at its output limit is asked again at
once, once, inside the turn, never retried later unchanged.
Repeats follow Hermes's loop guardrails (`atlas/harness/loop_guards.py`,
`docs/adr/2026-10-14-long-tasks-are-guarded-as-hermes-guards-them.md`): a note from the 2nd
identical result or failure, refusal without running after the 5th, one tool failing with
different arguments noted at its 3rd failure and refused after its 8th, and repeating cycles of up
to four calls noted at the 3rd lap and refused after the 5th. Only calling a refused call again
pauses the Task as `stalled`. A call that changes something (a page written, the list updated)
starts the same-result and failure counts afresh. Call IDs, model prose and elapsed time do not
count as progress.
The counts survive checkpoint/restart. Managed command polling, child waits, protected sign-in,
recordings and steps that waited on a busy provider are excluded. Continue or relevant
authenticated new direction starts the counts afresh. Automatic command wakes never clear
Stop/evidence.

An invalid/exhausted checkpoint becomes a recoverable `checkpoint` wait. Stop during either
compression or checkpoint fences rewrite/requeue; partial ordinary progress and tracked costs
remain. Legacy iteration holds migrate to ready only when Stop/supersession/ancestor protected
waits and uncertain steps permit it. Other protected holds remain held.

## Deterministic evidence

The compaction-continuity ticket files record public API/Agent, worker and desktop regressions.
They include multiple compactions/quanta with fresh connections across all harness triggers, older
task visibility, parent outcomes, omitted source retrieval, Stop/correction races, one-slot queue
rotation, ready work after 33 busy candidates, stalled operations across restart, bounded readers
and legacy profile migration. `scripts/check` is required before marking the tickets resolved.
These fixtures use scripted peers. They do not demonstrate perfect model recall, paid model
fidelity or live deployment acceptance; those require a separately authorized evaluation.
