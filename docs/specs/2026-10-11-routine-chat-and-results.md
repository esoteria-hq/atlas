# Routine setup in chat and execution cards on Approvals

Superseded where it names Projects by [One home folder on the cloud computer](../adr/2026-10-31-one-home-folder-on-the-cloud-computer.md): Projects are dropped, and every task shares one home folder.

Current extension: [Atlas schedules routines from any work](../adr/2026-10-13-atlas-schedules-routines-from-any-work.md).
Goal-bounded automatic scheduling uses the `routine` tool with a goal in the user's chat, Compose
and card discussions, and routine_schedule on Atlas's own execution paths, and never requires a
configuration acceptance card. Future occurrence identities start hidden;
update checks explicitly report useful findings through structured progress, while requested
reports/reminders and necessary input still arrive on Approvals. Transient read failures retry
quietly before exhaustion or deadline escalation; failed reads never replace valid baselines.

Chat and the Routines page manage the same Profile-owned routines, and routines save with no yes
([Routines save without a yes](../adr/2026-10-29-routines-save-without-a-yes.md)). In chat,
Compose and a card's discussion the agent creates, reads, updates, pauses, resumes and deletes
routines with the `routine` tool, after reading the writing-routines skill in the same run; a clear
ask saves at once, and a routine Atlas only thinks would help is offered in a sentence first. Each
routine saved or changed in a conversation shows there as its Routine card, with one face: the
routine's name, its instruction as written and one line saying when it runs and its next run (a
time zone named only when the user named another place's), with Edit, Pause and Delete. There is
no proposal to confirm, by a click or by words. The Routines page's sentence box drafts with the
same skill and its Save calls the authenticated `routine.save`. A routine run's change to its own
routine alone still waits for the user's Apply on the run's card (`routine.confirm`).

The Routine cards a conversation shows persist in the engine (`routine.cards`). Unfinished page
words persist locally across closing the drawer, keyed by a digest of the configured connection so Profiles
do not share setup words or cards. No credential is stored in the draft. Neither creates an enabled Needs setup routine. Readiness
checks are bounded and non-mutating: selected account identities and cached product grants,
Projects, offered scheduled tools, enabled Device connectors and configured cloud dependencies.
Live outside permissions and future site sign-in are explicitly unverified. Background LinkedIn
remains unavailable; a routine may edit CRM records
(`docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md`). Setup errors stay in the creation surface.

Each admitted timed/manual/event occurrence persists one execution card keyed by its root task,
with a title/date and a snapshot of the accepted definition. Actionable results and questions
appear on Approvals and the Routines run list opens that exact card. Explicit monitors can retain
quiet successful checks only in history, as described in
`docs/specs/2026-10-11-routine-memory-and-monitoring.md`. Job/event sessions remain outside the
ordinary chat list. Status comes from persisted task state: working, Needs you, completed, failed
or stopped; partial results are progress, and completed results have no Approve action.

Explicit selected connection identities constrain routine provider tools, including children.
At execution/recovery the engine rechecks the admitted dependencies; lost access makes the same
card stuck, with Connect for an account that needs connecting again, else Try again. Reconnecting
a removed account does not silently replace its old identity. Try again rechecks access; Stop
remains available. Uncertain
effects reconcile before dependency repair. Protected sign-in still uses task-owned Screen,
Take over and explicit Hand back; generic answers cannot bypass sign-in or reconciliation.

Question answers address the task and question version, with all required choices/free-text
answers submitted together. Repeated/stale answers are refused. The card retains the answered questions and exact user
answers after completion and restart. Existing allowances and family
Stop/Continue controls remain. A waiting occurrence prevents the next timed occurrence and its
skip reason appears in the Routines run list. Answering does not backfill skipped slots.

Ask Atlas opens a separately admitted scoped discussion/follow-up linked to the selected result.
It is the user's own conversation: it reads the Chat instructions with the user's authority, and
the run it is about comes attached and labelled as Atlas's, with its time, how it ended and what
was cut. Discussion and its questions remain on that card, outside ordinary chat navigation.
Asking about a run does not rerun it or change the routine; an explicit request to run it again
or change it is a new request: the user's Run now runs it again, and the `routine` tool changes it. Published results survive routine/creation-chat
removal and download without waking EC2; file deletion is explicit and separate.

A routine the user asked for in a chat (saved there, or scheduled by Atlas from
their chat run) remembers that chat. When a run's card comes in front of the user with what it
found, Atlas also says it in that chat as a reply of its own, with a notification unless the card
already notifies for a yes; the card stays on Approvals, and quiet runs say nothing
(`docs/adr/2026-10-25-a-routine-reports-in-the-chat-it-was-asked-in.md`). A new routine is on
once saved; its card says whether it is on and when it runs next, read from the stored routine.

Notifications use generic private bodies and durable one-Device delivery. Routine task families
carry their execution destination; clicking opens the current card and viewing it suppresses
redundant notices. Needs you counts only unresolved human action. Chat/meeting alerts retain their
existing destinations. No cloud architecture or authorization boundary changes are introduced.

The originating stories and six implementation tickets are in
[the agreed spec](../../.scratch/routine-chat-and-results/spec.md). Public socket tests and
whole-main-window tests cover acceptance, edits, waiting/restart, selected-account sends, retained
files, discussion and alert routing. Full repository verification includes existing real Chrome
conformance; live AWS/overnight acceptance remains an independent deployment requirement.
