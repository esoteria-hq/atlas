# Routine memory and quiet monitoring

Superseded where it names Projects by [One home folder on the cloud computer](../adr/2026-10-31-one-home-folder-on-the-cloud-computer.md): Projects are dropped, and every task shares one home folder.

Amended by [A routine is four fields](../adr/2026-10-29-a-routine-is-four-fields.md): monitoring is the pages and feeds a schedule watches (`ScheduleTrigger.watches`), which keep the free comparison below; attention criteria and delivery live in the instruction, and the memory scope is the instruction and what the trigger watches.

Current extension: [Atlas schedules routines from any work](../adr/2026-10-13-atlas-schedules-routines-from-any-work.md).
Goal-bounded automatic scheduling uses routine_schedule on every agent execution path and does
not require a configuration acceptance card. The reviewed standing-configuration and completed
chat recipe flows below keep their existing semantics. Future occurrence identities start hidden;
update checks explicitly report useful findings through structured progress, while requested
reports/reminders and necessary input still arrive on Approvals. Transient read failures retry
quietly (at most twice a run, `routine_check` saying how many are used) before exhaustion or a
deadline or delivery time escalates them: the run then shows the failure. Failed reads never
replace valid baselines.

All saved routines automatically receive durable memory, whether created in chat or on the
Routines page, and whether started manually or by their schedule. Memory includes the previous
useful result, verified processed items, pending work, evidence file references and failed/stopped
attempts. Historical evidence does not grant new authority. The owning root execution alone can
read and stage progress through `routine_progress`; successful owned completion commits it.
Failures and Stop retain staged work as unfinished without replacing committed progress.
A later execution can explicitly resolve a verified failed/stopped attempt.

Memory is Profile-local and routine-specific. Instruction, selected accounts/sources/Projects or
monitoring changes establish a fresh memory scope. Renames, schedule changes and pause preserve
it. An execution admitted under an older scope cannot overwrite current memory. Compatible historical executions are adopted only when their admitted source/task scope matches;
unknown or incompatible history stays readable without becoming current memory. A run's first
message is built once, when it starts rather than when it was admitted, so queued events receive
the preceding execution's completed work, and it says when the memory it carries was shortened
(`scheduler.first_message`). Full
progress can be read in pages; routine lists and unfinished previews are bounded. Memory writes
commit in the same transaction as completion and survive engine restart.

Monitoring is explicit in both creation paths: the user reviews cadence, sources and what deserves
attention. Normal recurring deliverables continue arriving every run. A monitor may finish
quietly through a structured tool outcome, leaving history without a default Approvals card or
notification. Errors, missing setup and questions stay visible on the execution card. Published
files and recorded completed actions force reported delivery, including child-task results.

For one optional public HTTPS page, configured Tavily extraction provides a fresh metered source
check without calling the model. The first read establishes a quiet baseline; whitespace-normalized
unchanged content stays quiet. Changed content reaches the agent as Atlas's own message: what
changed between the last check and this one, with both times, the texts before and now, and
whether they were cut for length; the rules for judging it stay in the routine block and the main
instructions, never inside the page's words. Observed snapshots and handled snapshots
are separate: successful completion advances handled content, failures leave it pending for retry.
Fetch failures preserve prior snapshots and surface on Approvals. Large/unreadable pages and
private or credential-bearing URLs are refused. Broader/API monitors use authorized agent tools;
they have no promised model-free comparison. Provider webhook subscriptions remain future work.

Recovery runs source checks asynchronously while maintaining task ownership heartbeats. Stop and
ownership are checked after network reads and before dispatch. Checks respect existing allowances,
source readiness, routine lifecycle controls and source-scope isolation.

The Pydantic routine contracts expose monitoring, memory and completed-check outcomes; generated
desktop types are their sole wire source. The shared configuration card shows memory/delivery
behavior; saved routine details show useful memory, unfinished work and quiet check history.

Implementation scope and acceptance criteria: `.scratch/routine-memory-and-monitoring/spec.md`
and its five tickets. Verification uses the authenticated engine socket with fake model/provider
ports and whole-main-window desktop tests, followed by `scripts/check` after rebase.
Hermes was inspected as a pattern reference; no code was copied.

Automatic compaction checkpoints and recovery preserve the occurrence's prepared source observation,
staged processed-item progress and quiet outcome. Reverting source content while an investigation
yields cannot complete its remaining work. Explicit Continue/new direction clears the staged quiet
choice so the resumed work can determine its current delivery outcome.
