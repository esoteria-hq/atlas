# Atlas Stacked business workflows

Native sales connections now also use shared API discovery. See
`docs/specs/2026-10-16-connected-sales-api-capabilities.md` for complete pinned REST catalogues,
live Apollo tools, Salesforce CRM routes, exact native action review and current scope limits.

The user selects their connected tools and asks for business work in chat. Atlas loads relevant
business instructions, discovers actual operations and schemas, honors provider/account choices
and executes requested Stacked sales work within authenticated scope, with no Atlas dollar quote.
Atlas's own service (Stackless: Atlas lookups and Atlas mailboxes on a Sales quote) is separate,
offered only to a Profile set up for it (`.scratch/stackless/spec.md`); a step the user names their
own tool for stays Stacked.

Current action policy: `docs/specs/2026-10-15-requested-work-autonomy.md` and
`docs/adr/2026-10-15-requests-authorize-ordinary-work.md`. Connected research/preparation and
supported requested reversible edits may execute within scope; outbound messages, campaign
sends, launch/enrollment and protected effects require their action-specific review.

## Library

The wheel and server release bundle 42 curated domain packages plus 20 provider guides, four
guides to Atlas's own service (loaded only where its tools are offered) and the
existing document/brief packages. Full workflows/references load on demand, retaining personal
replacement, disabled/unavailable override refusal, bounded members and frozen session prefixes.
Each domain package has pinned provenance and applicable licenses. Only reviewed authored Atlas
references/helpers ship; importing knowledge does not install a connector or grant authority.

Skills cover sales prospecting, cold/warm/lifecycle outreach, inbox/replies, CRM, deal/account and
pipeline work; broader marketing; contract/signature preparation; financial analysis, cash and
collections/reconciliation; data; customer service; operations and vendor risk. Files, reads and
drafts remain useful when a live action connector is absent. General finance, signing, ads and
other protected actions retain their existing execution policies. The cash helper computes explicit
dated scenarios with exact arithmetic, not statistical confidence. HTML guidance requires safe
text rendering and honest online/offline dependencies.

## Connected operation discovery

API and MCP apps share SearchAppActions/RunAppAction. Search returns live or shipped schemas
and logical using-provider guide links. An optional connection selector requires an app and
filters the actual selected account; invalid or unconnected accounts return a refusal. Multiple
accounts remain explicit choices. Native Apollo/Clay/Instantly discovery links their guides.
Guides explain multiple operations, prerequisites and result interpretation; they never create
capabilities, hide denied access, change live schemas or install upstream CLI credentials.
Generic connector reads and native prospect/campaign reads check authenticated provider, account
and source restrictions before dispatch and recheck corrected authority on retries. Generic
reads supply their resolved provider/account identity to the private scope check; the native
read operations have explicit fixed-provider semantics there.

## Retained Prospect lists

prospects_import extracts only observed fields from a successful completed RunAppAction in
the same active task, or a successful retained campaign operation across later tasks. Complete
observed CSV file reads are also eligible with an explicit CSV parser; incomplete/truncated exports refuse. The caller specifies paths into the actual response, not new contact
values. Missing/incomplete arrays, uncertain/failed calls and invalid field mappings are refused.
Malformed or identity-free records remain unresolved. The configured list bound and current
exclusions apply; source, input mapping, task/call and source-native record ID are retained.
Display truncation is separate from exact source evidence: connector JSON up to four million
characters is retained by task/call in the database, including paid answers. Import never reloads
a caller-selected file or repeats a paid call. Task deletion removes that evidence.
Source-native IDs do not become Apollo IDs and imported rows do not become Rolodex people.
Legacy Apollo lists remain readable through the compatible migration. A found email without
provider verification stays unverified. No CRM is required to keep or inspect a list.

## Requested execution and receipts

Connected credit-bearing work and campaign effects prepare their exact server-created receipt.
The requested-action executor binds it to the task, then checks the exact effect/account against
authenticated user directions. Only its private scope response can supply execute_stacked=true.
Tool arguments, provider content, guides and ordinary allowed preparation cannot supply that flag.
When covered research/preparation is eligible, the existing receipt executor performs the
operation and returns its actual outcome immediately. Sending, launch/enrollment, sharing and
protected effects retain their specific action review; a request to send alone cannot supply
the card decision. Supported ordinary edits use the separate requested-work executor; unknown
generic mutations remain conservative. A denied scope is dismissed without dispatch. Compose
does not gain generic sales writes. Automatic scoped receipts keep decided_by null;
they never invent a pressed or spoken approval.

Ownership/epoch, lease, Stop, changed directions and stored account identity fence dispatch and
provider retries. Current Rolodex exclusions now join the legacy campaign filter. Direct sales email checks the combined exclusion view too. Email-only operations pause when
name-only exclusions lack resolved addresses. Generic sender
operations must expose complete recipient identities when exclusions exist; a campaign ID alone
is insufficient. Existing owned Instantly campaign, pinned-content, sender, schedule and recipient
checks remain. Targeted generic paid lookups match known identities against the combined
exclusion view, including supported camel-case fields, email arrays and Icypeas positional
rows. Targeted paid operations without checkable identities refuse when exclusions exist.
The existing operation metadata declares broad/company searches; their results are filtered
when imported rather than treating their individual identities as known before discovery. Each Clay batch filters current
kept rows immediately before starting and rechecks exclusions before retrying its start.
Uncertain effects are recorded and stop continuation for reconciliation; repeating
the same action under unchanged task authority does not spend/send again. Lists/campaign IDs
survive in immediate results, and provider acceptance is never presented as confirmed delivery.

## Retained campaign execution

Campaign plans retain requirements, exclusions, count, exact accounts/routes, sequence, schedule,
sending window and effective skill versions. Revisions use compare-and-swap; changing a personal
methodology requires refreshing affected unsent preparation. Current source data determines progress,
not a model saying a step completed. Sourced qualification is labeled Atlas judgment. Each
person/sequence draft is stored separately; changing wording never re-sends an accepted step.
Draft-only defaults omit contact lookup and verification unless the deliverable needs them.

campaign_step retains exact selected preparation receipts and all composite returned fields. Native
paid rows and generic paid identities are checked against current campaign count/exclusions.
Unknown targeted IDs are not proof of eligibility. Direct effect calls in an attached campaign task
must use its retained dispatcher. Generic connected workflows outside this standardized lifecycle
still use current API/MCP discovery and guarded operations; an unsupported provider adapter is
reported as unavailable rather than pretending every connected brand implements campaign tracking.

Mailbox sends use current personalized drafts, the selected sender, schedule/window/daily limit,
confirmed prior thread and elapsed follow-up gap. Recipient/step slots survive chat deletion and
block replay of pending/unknown work. Instantly campaigns create paused owned queues with current
person-specific variables, read back exact settings/content, and activate once under current scope.
Mailbox/provider route changes after any send intent cannot replay touches.

Authenticated polling retains exact sent/reply/bounce/opt-out identities with deduplication and
bounded pagination. Acceptance, provider queue slots, confirmed sends and delivery remain distinct;
unsupported delivery evidence remains unknown. Replies stop owned mailbox follow-ups. Instantly
reply-stop/roster drift pauses its exact owned queue; bounces invalidate that address for subsequent
sends without falsely labeling an opt-out. Provider history preserves late reply evidence after
recipient corrections. Current APIs expose no model-callable event injection.

Pause/Stop fences the plan revision and derived campaign goals. The Task Stop button also fences
its displayed campaigns and records an exact provider pause; unavailable/unknown control stays a
visible blocker. Already accepted mail is history. A campaign with nothing left to send or
prepare is completed (Instantly reports its owned campaign completed, or every selected person
has each step sent or has replied, bounced or opted out), and its task no longer offers Stop;
replies and CRM activity are still recorded, and new outreach in its plan reopens it. Provider corrections pause first, update current
lead variables in place, remove only owned excluded/suppressed queue entries, and add only new
eligible identities with separate durable intents. They do not recreate lost leads or reorder
accepted sequence steps. Correction intents are revision-specific; unresolved earlier writes block
new corrections. Confirmed additions retain ownership even if a later settings update fails.
Current resume/launch validates corrected provider content again.

Campaign sends and checks reconcile actual activity into the selected HubSpot, Salesforce or
Pipedrive CRM within current requested record-keeping scope. A send plan selects the sole admitted
native CRM by default; multiple available accounts require a choice, crm_sync=false disables it,
and a sender already configured for external CRM recording prevents a second automatic recorder.
An explicit CRM selection remains possible. Resolve exact email identities before creating missing
contacts from observed/current facts; original leads and actual reply senders remain distinct.
Each CRM account/email contact intent and event/person activity receipt is durable within the
profile. CRM-only plan edits do not pause or relaunch outreach. Failures remain visible as pending
CRM updates in the Task panel without changing the successful send or repeating it. Current checks
can reconcile an uncertain creation through a fresh exact read; unknown writes never replay.
Explicit retry_failed retries confirmed failed record-keeping only, preserving original receipts.
Without a CRM, local outcomes remain available. Other CRMs need their actual discovered operations;
no native lifecycle adapter is implied. Do not infer deal stages, delivery or consent from a send. Reply
triage quotes actual retained messages, and private response drafts grant no further sending.
Current personal workflow versions determine draft freshness, including after campaign Stop.
The original campaign lead and actual reply sender remain separate: drafts and sender-specific
opt-outs use one validated actual sender; missing/ambiguous sender identity requires clarification.
Existing briefs consume permitted retained sales evidence with provider/date and exact event/thread
source references; actual provider links are included when available, never fabricated. Personal
full replacements/source exclusions remain authoritative.

## Routines and rollout verification

The automatic routine implementation from codex/atlas-self-scheduling is merged. Sales skills reuse
routine_schedule, routine_progress and routine_check: infer useful finite checks inside an existing
goal, intersect account/tools/authority, remain quiet when semantic evidence is unchanged, and end
on completion/deadline/Stop. No separate campaign scheduler exists.

The primary acceptance seam remains authenticated chat/WebSocket RPC with real engine/stores and
provider protocol fakes, plus the real Task panel. Cases cover source imports, per-step drafts,
revision/account fences, paid selection, actual event correlation/pagination, provider pause/resume,
in-place corrections, duplicate sends, failed logging retries, supplied CSVs, personal methodologies,
brief source policy, and automatic finite quiet checks. Local CI is separate from controlled
live-model/provider conformance. Real sending recipients/accounts and accepted user-credit budgets
have not been supplied for that rollout pilot. General external provider capability stays limited
to inspected verified operations. Stackless quotes, billing, funded lookups and Atlas mailboxes are
specified in `.scratch/stackless/spec.md`.

The complete Atlas-supplied data capability catalogue is specified separately in
`.scratch/blitz-capabilities/spec.md`: all pinned Blitz operations are discoverable as
`atlas_data_*` tools, with additional paid jobs/enrichment quote steps, free utilities and
retained full-result reads. `skills/using-atlas-lookups/SKILL.md` owns operation selection.
