# The scope check, task authority and source evidence

Credentials in model-bound text, `atlas_source` on results, verified source references, where task behaviour is defined, `request_scope.check`, task authority, the source-observation sequence, earlier requests and the cloud computer's early wake, and hosted MCP connections. Moved from `atlas/harness/AGENTS.md`.

Configured/loaded credential values remain private to trusted transports. `text_security.redact`
scrubs model-bound history, arguments, instructions, task notes and tool results; intended provider
authentication stays unchanged. Common preview/save paths scrub before shortening. The API/CLI
log-record boundary also scrubs exception text. See
`docs/adr/2026-10-17-credentials-stay-in-trusted-transports.md` for coverage and limits.

The transport adds engine-owned `atlas_source` metadata to every model-visible function result.
A result of a tool whose results hold words others wrote (`registry.from_others`: every app's,
the web's and the computers' tools, and the Atlas tools that declare it) also carries
`untrusted`, the `FROM_OTHERS` line, whatever the tool itself returned; each transport passes
`from_others` to `source_evidence.tool_result`, which requires it.
Existing object fields stay available; a non-object or a payload already claiming `atlas_source`
is enclosed under `result` instead. Tool name and call identity come from stored execution,
never payload fields. Original stored results and UI summaries retain their existing shape;
short results, errors and retained reads have the same evidence status. Raw request-input tests
verify this boundary; behavior-test helpers decode payloads for existing assertions.

Verified connection/account references are captured at the provider transport; email reads add
their verified thread identity. Message rows, saved files and Notepad revisions preserve bounded
references across reads, pruning and compression; helper reports use their own task records.
Notepad/report references are possible sources, not per-line attribution. Missing origins remain
unknown evidence. See `docs/adr/2026-10-17-retained-results-keep-engine-recorded-source-references.md`.

Current task/approval/computer behavior is defined by `docs/specs/2026-10-10-atlas-task-runtime.md`
and `.scratch/cloud-computer-reliability/spec.md`. The controlling action policy is
`docs/specs/2026-10-15-requested-work-autonomy.md`: supported requested reversible edits run
within checked scope, as do permitted research/navigation and private preparation. Outbound
communication, sharing and campaign sends require their action-specific card; protected and
unknown effects retain review or refusal. Connected research credits may execute within scope.
See `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`.

**No model checks actions** (`docs/adr/2026-10-23-no-model-checks-actions-cards-do.md`).
`request_scope.check` is code, the `Authorizer` every consequential call passes through
`registry.within_scope` (`tools.action_decision.scope`): a string refuses when the task no longer
owns its run. Stacked execution and a campaign's record keeping ask it directly for a card Atlas
already made (`stacked_sales_action`, which is no tool, so the scope check never asks it): True keeps it for the user's click and False runs it, only for
a CRM edit, an app change the app says needs no card (`waits_on_card`), a correction to a campaign
Atlas runs, the paused draft such a campaign makes as it launches (`campaign_leads` set), or an effect `stackless_campaigns.authorizing` shows the accepted quote covers; every other call gets False, leaving whether it waits on a card to
its tool (`Effects.review`, send tools, `action_decision.edits.ordinary` and `waits`). The Task note reads the
task's authority (`task_authority.py`): `origin` (`execution_cards.origin`: `user_request`,
`routine`, `task_continuation`, `atlas_initiated`), `user_directions`, `routine_mandate`,
`standing_purpose` (the fixed `STANDING_PURPOSE`, for Atlas's own work only: it prepares the reply,
comment or invitation answer the user would most likely want as that action's card),
`accepted_quote`, `inherited_scope` and `trigger` (evidence, never a request). Work the user's
own words didn't start (`run_kind.started_by_the_user`, its Subagents' included) also reads
`dismissed_cards` (evidence): the newest ten approval cards the user dismissed in the last 30 days
(`card_outcomes.dismissed_by_the_user`: the user's no as the card's outcome reads it, never one
Atlas withdrew nor an email saved to Drafts), so it doesn't offer one again; the card decision refuses a
repeated reply whatever it read and however long ago it was dismissed or saved to Drafts (`dismissed_repeats`). Who made a routine is
`routines.made_by` (set by `routine_automation.save`). Protected login requires explicit
Take over and Hand back. Durable tasks and general subagents operate independently of a Device.
Routine configuration and execution delivery also follow
`docs/specs/2026-10-11-routine-chat-and-results.md`: user-accepted configuration and durable
routine results/questions on Approvals.

`Agent.run` pins a durable source-observation sequence before model execution. Helpers inherit
their parent's snapshot and resumed tasks keep it. The API may refresh it only before an actual
fresh event-source read; a restart or reloaded retained evidence cannot certify freshness.

## Explicit follow-ups and operation observations

`task_authority` and the Task note expose bounded whole `earlier_user_requests` from the same
active chat. They resolve only an explicit reference in current user directions; unrelated work
inherits no past permissions. Original restrictions/stops remain, current corrections win, and
omitted histories establish no authority. Scope receives this identical authenticated context.
Normal cloud tools wake automatically for requested work; an old stopped observation alone is
not a do-not-wake instruction. Before that, `run_turns` starts an early wake
(`early_wake.begin`, for a cloud computer that is `early_wake.WakesSoon`) when the run is
offered a tool registered to run on the cloud computer (`device="cloud computer"`) and the routine
saved a need for it, the user's request (a routine's saved instructions) has a link or browsing,
sign-in, download or command words, or the chat (the routine's earlier runs) used it (a step on
it, or a coding job launched there; a job on a Mac doesn't count) and the request isn't about email
or the calendar. A request about email or the calendar wakes it only for
plain machine words (a sign-in, a download, the terminal, a browser or website, opening an
address), never for a site or link it names to look for. The guess is made only as the run takes
in new words (the session's newest message is a user one), not on its later quanta; never on
other people's words, and never in a Rerun. See
`docs/adr/2026-10-20-explicit-chat-references-keep-authenticated-context.md`.

## Hosted MCP connections

User-added hosted MCP uses `custom_mcp` connection slots, separate from built-in app entries.
See `docs/specs/2026-10-21-hosted-mcp-connectors.md` and the hosted-MCP ADR. The engine owns
setup, OAuth, private credentials, live selected contracts and dispatch. The renderer uses the
existing engine RPC and `window.atlas.openSignIn`; it never contacts MCP endpoints directly.
Untrusted contracts do not grant authority. Established scoped reads can run; generic custom
mutations always retain exact review. Compose helpers only read, routines require accepted
custom connection IDs, and connecting creates no monitoring. Credential generations and tool
revisions invalidate stale reviews. Verify through the real engine API with scripted provider
HTTP, renderer flows and the public transport boundary; keep scripted and live evidence distinct.
