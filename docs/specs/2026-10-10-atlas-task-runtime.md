# Atlas task runtime

Superseded where it names Projects by [One home folder on the cloud computer](../adr/2026-10-31-one-home-folder-on-the-cloud-computer.md): Projects are dropped, and every task shares one home folder.

The accepted scope and remaining acceptance criteria are in `.scratch/cloud-computer-reliability/spec.md`. Firecracker is excluded. Atlas keeps its engine on the existing server and wakes one EC2 cloud computer per user for work that needs it.

The controlling action policy is `docs/specs/2026-10-15-requested-work-autonomy.md` and
`docs/adr/2026-10-15-requests-authorize-ordinary-work.md`.

Tasks persist instructions, authenticated user authority, execution ownership, tool-step journal, waits, results, Stop intent and tracked costs. Each execution claims a new epoch. Closing a Device leaves work running; recovery only claims eligible ready or expired executions. A known completed step is retained, while a started external effect is reconciled or waits for a receipt instead of being repeated. Explicit Stop cascades through descendants and queues durable cloud revocations. Task deletion removes its conversation and task data, stops processes and retries cloud cleanup without waking it. Profile retirement fences recorded work and disables routines before retaining archived data; deletion retains the user and machine keys until the broker confirms cloud cleanup.

Chat, Compose, scheduled routines and supported authenticated event ingestion can use general
subagents without a cloud computer. Children have separate conversation contexts, narrowed tool
sets, bounded depth/concurrency and shared cost tracking. Atlas assigns each a job, the
background it needs and what to bring back; a report reaches the parent at most 12,000
characters, with the full text retained for `source_read`. Subagents work in the background:
the reply that assigns them ends normally and the chat stays free, and finished chat Subagents can wake the parent to post useful findings while siblings continue
(`docs/adr/2026-10-14-subagents-report-to-the-agent-that-assigned-them.md`). A Subagent never
raises a card or asks the user: an action needing the user's yes comes back as an exact draft the
parent turns into its own card, and its questions come back to the parent. Supported requested
ordinary edits execute under inherited scope; sends, launches and credit spends always come back
as drafts (`docs/adr/2026-10-16-subagents-draft-and-atlas-sends.md`), and Atlas's own lookups are
a Subagent's only within the paid quote its assignment names. Its assignment says where the task
came from by origin (the user's words, an accepted routine, Atlas's own look at a change) as
context, never as a new request. Only its sign-in reaches the user,
through the parent session's Take over and Hand back. A user message or Correction leaves
Subagents working; the parent stops those it makes irrelevant, and Stop still ends every one.
A batch is the Subagents one execution assigns. Chat families deliver each finished report once; other surfaces report when the whole batch has finished, and a later batch never holds it back; one that finishes while the parent waits on
the user's cards or answer is reported after the user decides them.

The user's request authorizes supported ordinary reversible changes within scope, including
notes/files, CRM, shared documents, issues and private calendar entries. A scope check reads
only authenticated user instructions and observed targets. Connected research/lookup/enrichment
credits may execute within that scope. Outbound communication, sharing, campaign sends and
protected effects require the user's yes on the applicable action-specific review card: a click,
or a spoken "approve" on an
everyday card only (`docs/adr/2026-10-13-a-spoken-approve-sends-everyday-cards-only.md`).
Typed cards and immutable tool-action cards retain
accounts, payloads, task directions and outcomes. Background work (routines, briefs, rounds,
wake-ups, Subagents) waits durably on approval; a chat or Compose turn that answered ends with
its cards waiting, each yes running its stored action without the model, unless a card's yes
carries the work on (a Sales quote's Pay and start). Stop,
supersession, corrections and uncertainty prevent replay. Provider retries recheck direction.
Private research, answers and preparation inside Atlas proceed directly. The Approvals page also
hosts routine execution results and questions as described in
`docs/specs/2026-10-11-routine-chat-and-results.md`.
Internal ordinary-edit receipts retain execution evidence without a pending UI card; explicit
review-first requests remain pending. Unknown generic effects retain conservative review.
See `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`.

Cloud tasks own independent browser profiles, displays and work/download/shared folders, bounded initially to four active browser processes. Engine concurrency defaults to eight tasks, three active children, twelve children per task and depth one. These defaults are configuration values to validate with real workloads. Files are bounded by directory descriptors, regular-file checks and immutable digest-checked sharing. Every task's browser loads the user's saved sign-ins (cookies and local storage by site) as it starts and writes its own changes back, so a site signed into in one task is signed in for every later one (docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md). Tasks on one site never wait for each other; Atlas stays off a site only while the user holds Take over on a page there. Sign-ins older task profiles held were carried into the store once, at upgrade, the newest per site winning; the explicit per-task selections and their private snapshots are gone.

Take over is an explicit persisted hold. Automation and capture drain before human input; disconnect and restart never hand control back automatically. Filled credentials, revealed credential controls, frames and shadow surfaces are checked before observation. Unsupported protected surfaces fail closed. Payment card fields count as credential fields; only the fill-and-pay route types a one-time card into them (docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md). Hand back checks protected fields before releasing the hold, then writes the task's sign-in changes to the saved sign-ins. Models never receive sign-in state.

Native computer tools open a sandboxed Linux terminal or editor, observe its task-owned display through a transient vision call and apply one input tied to a fresh observation, the execution epoch, focus and window geometry. Browser DOM comes before pictures. Screenshots are not stored in chat history. Ordinary terminal commands cannot reach connection credentials or another task's browser/display, and managed commands have stable identities, bounded output and a ten-minute maximum runtime. The computer keeps the user's clock: every engine request names the user's time zone, and each Chrome, command and native app started from then on runs in it (a Chrome already running keeps the zone it started with); an unknown zone leaves the machine's UTC.

For visual browser controls that numbered elements cannot address, `browser_observe` returns
words, viewport dimensions and a one-use ID through the transient vision side call.
`browser_click_pixel` checks the requested scope against that description and live target/form
evidence, then validates the unchanged tab/document, viewport/scroll, screenshot and task/control
epochs before input. Observations expire after thirty seconds and all driver input invalidates
them. Unsupported zoom, framed surfaces and sign-in/challenge pages fail closed; the user uses
Take over and explicit Hand back. Browser-use remains the driver with coordinate safety checks
enabled. Account write locks and LinkedIn pacing cover these clicks too.

Routines persist on the engine. Their saved instruction grants standing scope. Timed delivery uses the user's time zone wherever they are (a routine moves its next run when the user's zone moves), or the zone of a place the user named, skips nonexistent daylight-saving times, runs a repeated hour once and expires stale deliveries rather than creating a catch-up burst. Deduplicated supported event ingestion treats event payload as data, never new authority. Routine cancellation stops queued/active task families.

API-only work leaves the computer asleep. Passive viewing does not indefinitely keep it awake; interactive input and bounded active commands count as use. The broker's initial idle grace is five minutes. Idle preparation rechecks activity and closes HTTP/Screen/dock admission before saving browsers (ordinary stop) or freezing their processes (opt-in hibernation); work admitted first cancels preparation. Later work is explicitly refused before dispatch and wakes/retries once. Per-Profile wake/stop serialization and persisted stop intent prevent readiness during pending shutdown, including broker/service restarts and delayed AWS state. Unanswered preparation never authorizes idle stop; the monthly ceiling keeps its separate forced-stop policy. The runtime records model usage, estimated paid-tool cost, estimated shared computer usage, outstanding reservations and separate fixed monthly infrastructure estimates. Task execution has no task or profile dollar ceiling. Legacy task_usd/profile_day_usd settings are ignored, and the socket/UI no longer offers dollar allowances. Cost reservations remain accounting records; the 90-call checkpoint quantum and cloud-computer hour/window limits remain separate. Prices are configured estimates, not AWS billing invoices. Unknown usage remains labelled uncertain. Expired computer windows release unused reservations even while the runtime meter is unchanged. Drained windows are retired; subsequent computer work must reserve again, while API-only continuation stays usable. Metering and cleanup run separately from execution heartbeats.

Internal execution costs and spending breakdowns never appear in chat, including development builds. Plain completed replies have no task diagnostics box. Useful progress, cancellation and action-specific review cards remain. Internal accounting is separate from a Stackless Sales quote accepted before Atlas-supplied paid work; a connected-tool campaign has no Atlas dollar quote. Stackless quotes and billing remain deferred in `.scratch/sales-execution/spec.md`.

Unfinished tasks checkpoint internally after 90 main model calls and fairly resume under the same identity. Checkpoints are quiet progress, never final chat answers or Compose drafts. After 500 main model calls since the user's latest direction, the quantum ends in a Check-in instead: Atlas tells the user what it has done and what is left, and the task waits on the user with Continue; a Subagent at 250 reports back to its parent and completes. Repeated tool calls follow Hermes's loop guardrails (notes, refusals past the limits, at most 50 web searches a quantum); calling a refused call again, and exhausted/context/checkpoint failures, hold for recovery. Details and call bounds: `docs/specs/2026-10-11-atlas-compaction-continuity.md` and `docs/adr/2026-10-14-long-tasks-are-guarded-as-hermes-guards-them.md`.

Chat and chat-family helpers share one practical-outcome direction: choose available work that
removes the current obstacle or reduces the user's next effort. Supported preparation belongs
to the requested outcome; unrelated opportunities do not expand its scope. Questions refine
usable independent work, and small explanations or plans can be complete without extra artifacts.
Tracking retains requested follow-through or necessary later-task state; future end dates alone
do not require it. Scheduling supports authorized unfinished work rather than substituting for
current preparation. Evidence, identity, permissions, Stop and effect verification stay intact.
See `.scratch/luna-chat-direction/spec.md` for the frozen Luna comparison.

Durable notifications lease delivery to one Device and suppress the currently viewed session, meeting or routine execution card. Only a card that needs the user notifies (an approval, question or stuck card, `.scratch/card-system/spec.md` decision 12): once when it first needs them, again only when it needs them afresh. A notification says what the card needs ("Needs your yes", "Needs your answer", "Stuck") and the card's heading; never a result's text or a password. A finished run or a result never notifies, except what a routine the user asked for in a chat found, said in that chat with a `news` notice opening it (`docs/adr/2026-10-25-a-routine-reports-in-the-chat-it-was-asked-in.md`). While Atlas's window is in front no banner shows and the window's toast says it (Akash 2026-10-14).

Local proof includes public engine API behavior tests, desktop behavior tests, real Chrome service tests and Linux Docker conformance. A real AWS acceptance run needs a designated authorized profile/environment and remains required before a deployment claim. It must measure provisioning, first wake, idle stop, login retention, concurrent browser/native/terminal work, engine restart and overnight recovery, and compare configured estimates with observed usage.

Cloud execution leases expire after 90 seconds without renewal. The engine renews active
executions every 10 seconds; expired epochs cannot dispatch, renew or reclaim. A clean
release allows an explicit same-epoch reacquisition for an authorized artifact read. Heartbeat
batches report rejected task ids while still renewing unrelated live tasks.

Authenticated artifact reads and immutable sharing check the current task fence separately
from execution admission. Stopped tasks retain usable partial files without reclaiming their
execution lease; deleted or superseded artifacts and deleted destinations are refused.

## Meeting Page asks

A person's page and a document ask the same way through `page.ask` and `page.history`
(`{page: {kind: person | document, id}}`, `atlas/api/page_chat.py`): grounded in the person's
Rolodex record or the document's body, kept in a hidden session per page (`page_asks`), and
told through notices that open that page (`person_id`, or the document's `document_id`).

The incoming calendar Page ask shares task-aware chat admission. Clarification answers resume
one task family; protected sign-in, computer resource and reconciliation waits require their controls.
Meeting history exposes its retained session id for the task panel and its owned login Screen;
continued results remain visible without reopening the page. Generic notifications carry
a typed meeting destination, open its Chat tab, and suppress notices on focused meeting views.

`meeting.ask` acknowledges the accepted durable task before any progress events. It returns
status=streaming, session_id and task_id immediately; the page waits through cheap task reads,
while Stop and other controls use the same responsive socket. Closing the page or a request
failure does not cancel the accepted engine work.

## Published cloud results

artifact_publish stores an immutable Profile-owned result after validating task ownership,
source size and digest. artifact.list/get/read/text/delete expose retained metadata, bounded
downloads, text/Office previews and explicit removal without waking EC2. These result copies
survive chat deletion; task-private working files retain their existing cleanup behavior.
The initial published per-file limit is 50,000,000 bytes and aggregate limit 2 GiB, configured
under cloud_capabilities. Full storage preserves earlier results and refuses further growth.

## Scoped requested execution

`docs/specs/2026-10-15-requested-work-autonomy.md` defines supported ordinary execution and
outbound/protected review. Stacked preparation and connected research credits reuse task
ownership, scope checks and durable receipts as described in
`docs/specs/2026-10-13-atlas-stacked-business-workflows.md`; campaign sends and launches keep
their exact action review. Atlas dollar billing and Atlas mailboxes are Stackless's, each only on an accepted Sales quote
(`.scratch/stackless/spec.md`).


The EC2 hibernation extension is `.scratch/ec2-hibernation/spec.md` and its 2026-10-16 ADR.
Accepted machines retain quiet programs behind a root kernel fence. Required release checks,
current Task/Project authority, revocation reconciliation and fresh observations precede thaw;
private Take over stays protected. Cold/update recovery reports possible unsaved-memory loss.
Independent encrypted backups and held, journaled replacement/rollback are operator facilities;
production opt-in remains gated on designated AWS evidence, beyond local/container checks.

Background terminal commands return their durable command identity and keep running to their
requested timeout. Reading that identity returns bounded output captured so far; stopping it
retains that output. A restart or unknown executor outcome retains bounded partial output
with an explicit uncertainty explanation. A lost start/status reply or unknown start outcome pauses for reconciliation
and keeps the identity available for reading its receipt, without starting a replacement command.

Ordinary chats may ask optional refinements (`ask_user blocking=false`) while independent work continues. Required questions retain their saved-task wait. Optional answers belong to the exact current question and user direction, including after a provisional result; Stop or a newer direction invalidates them. See `docs/adr/2026-10-23-chat-questions-and-subagent-findings-do-not-block-independent-work.md`.
