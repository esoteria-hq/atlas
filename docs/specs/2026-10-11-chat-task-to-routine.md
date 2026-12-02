# Turn completed chat work into a routine

Superseded where it names Projects by [One home folder on the cloud computer](../adr/2026-10-31-one-home-folder-on-the-cloud-computer.md): Projects are dropped, and every task shares one home folder.

Superseded in part by [A routine is four fields](../adr/2026-10-29-a-routine-is-four-fields.md): a routine has no recipe, requirements or delivery kind. Completed work is still read as evidence (`routine_source`); what to gather fresh and how to present it go into the instruction, and a run says itself whether it is quiet.

Current extension: [Atlas schedules routines from any work](../adr/2026-10-13-atlas-schedules-routines-from-any-work.md).
Goal-bounded automatic scheduling uses routine_schedule on every agent execution path and does
not require a configuration acceptance card. The reviewed standing-configuration and completed
chat recipe flows below keep their existing semantics. Future occurrence identities start hidden;
update checks explicitly report useful findings through structured progress, while requested
reports/reminders and necessary input still arrive on Approvals. Transient read failures retry
quietly before exhaustion or deadline escalation; failed reads never replace valid baselines.

The user can ask “make this report every Friday” in the original chat. Atlas reads completed
work there, asks for unclear timing, fresh inputs or output expectations, and shows the ordinary
routine confirmation card. Acceptance saves it on Routines; future results, files and questions
arrive on Approvals, and what its runs find is also told in that chat
(`docs/adr/2026-10-25-a-routine-reports-in-the-chat-it-was-asked-in.md`). This adds point 9; event subscriptions and expanded execution policies remain
outside this change.

## Source evidence

`routine_source` is a root-chat read tool behind the existing routine-control port. It lists up to
20 eligible completed root ordinary-chat tasks in the same Profile/chat. A sole candidate may be
read automatically; several return choices without selecting one. An explicit id must identify
retained completed work in this chat, excluding children, superseded, active, stopped and failed
tasks. The tool cannot confirm or create routines.

Selected evidence includes the original requests (up to four, 2,000 characters each), result
(12,000 characters), up to 32 completed family tool steps with success/error outcomes and bounded
account/workspace/connection/provider/Project hints, selected Project ids, and up to four retained
file previews (4,000 characters each, files up to 8 MB). Candidate labels are bounded to 1,000
characters. Raw tool arguments/outputs are not copied. Preview failures are reported rather than
blocking the read. Failed malformed calls retain their outcome without parsing unsafe arguments.
All historical content is untrusted evidence and conveys no standing authority.

## Accepted recipe

`RoutineWorkflow` carries a source task id, server-filled original request snapshot, explicit
nonblank fresh-input instructions and output format. New proposals require the original chat and
a retained eligible source. Confirmation rechecks source binding; supplied origin descriptions
cannot replace the actual request. Existing scheduled readiness checks examine recipe instructions
as well as the base instruction, and accepted dependencies still control provider/Project reach.

Atlas derives a reusable instruction rather than one-off dates, facts or captured steps. It uses
`ask_user` in the creation chat for unresolved cadence, source access, changing-vs-fixed inputs or
output choices. A routine keeps the user's time zone unless they named another place's time; a
one-off's time is given as local and the engine makes it a moment. The confirmation card displays the origin request, fresh inputs, format,
standing sources/actions, cadence/timezone and next occurrence. There is no model confirmation
tool. Ephemeral chat files do not become standing input access; select Projects/connected sources
or clarify missing inputs. The Routines page remains another creation/editing surface.

## Persistence and execution

Proposal JSON and `routines.workflow_json` persist the recipe. Generated TypeScript exposes the
same Pydantic contract. Shared proposal cards and saved routine details show identical recipe
facts. Page/chat edits preserve metadata when omitted. Accepted origin snapshots survive deletion
of the original chat, while new conversions still need retained work.

Scheduler admission combines the base instruction with accepted fresh-input/output instructions
in task authority and model context. It does not copy the old task result or origin request into
future execution context or seed routine memory from that task. Each run reads current inputs
through its authorized tools and uses ordinary scoped memory and execution cards. Admitted
definition snapshots remain unchanged after edits. Material recipe changes reset memory; title
and schedule changes preserve it. Pause/resume/delete/restore and restart use existing behavior.

Decision: `docs/adr/2026-10-11-routines-reuse-completed-work-as-recipes.md`.

## Verification

Public authenticated socket regressions cover source selection/isolation/eligibility, verified
account evidence, chat clarification, bounded previews, confirmation, fresh dispatch, recipe edits,
source removal, scheduled restart and unsupported dependencies. Whole-main-window regression
covers reviewed recipe facts, acceptance and saved detail display. Run `scripts/check` after
rebasing on `origin/main`. Work spec/tickets: `.scratch/chat-task-to-routine/`.
