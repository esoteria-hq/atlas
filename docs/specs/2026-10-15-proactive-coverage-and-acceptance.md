# Proactive coverage and acceptance

Superseded in part on 2026-10-17 (`.scratch/proactivity-wiring/spec.md`): only Gmail, Google
Calendar and Drive, Outlook, OneDrive/SharePoint, Teams, Slack and Linear tell Atlas of a change,
set up for every user as they connect; every other app, the Mac, Google Chat and Meet tell Atlas
nothing, and nothing is checked on a timer. Rows below that describe bounded checks, selected
resources or scoped watches no longer apply. Since 2026-11-25 Gmail and Google Calendar are read
anyway after 15 minutes with no notice
(`docs/adr/2026-11-25-a-quiet-google-account-is-read-anyway.md`), and since 2026-11-30 mail
with no push set up every three minutes
(`docs/adr/2026-11-30-mail-nothing-tells-atlas-about-is-read-every-few-minutes.md`).

This record separates implementation from deployment proof. A focused fixture pass means the actual public engine/socket/callback path works with scripted model and provider data. It does not establish live provider subscriptions, live model judgment, production server isolation or overnight lease recovery. No provider in this record is live-verified by this implementation session.

`source.list` is the runtime authority for a particular profile: catalogue transport describes what a provider supports, while connection/product health says what is currently installed and covered. Connected does not mean monitoring. Unavailable and no-independent-stream entries are deliberate honest outcomes, not omitted tickets. Open items remain a private working document, and all useful proactive results/questions/uploads use Home/Approvals cards. Work Atlas starts itself (an unowned event, a connection assessment or an Open item's check) investigates and prepares on its own: reading permitted sources, researching public pages with WebSearch and WebFetch, saving a private draft and writing its own files need no card. Browser driving belongs to computerUse; a Connection assessment cannot delegate and keeps only the read-only page and Screen tools (`docs/adr/2026-10-30-atlas-coordinates-and-delegates-past-two-rounds.md`). An external commitment (a send, a submitted form, a business-record change, a payment, a launch) never executes as a Stacked action: it prepares the exact review card and waits for the user's decision, and the send goes once on that click (`tests/api/test_proactive_permission.py`); only user-requested work keeps scoped Stacked execution. The review card sits inside its owning execution card on Home and Approvals (`ExecutionCard.reviews`), not again in the stack, and a wait on it surfaces that card even when it started hidden and notifies it once across Devices (`tests/api/test_proactive_notifications.py`).

## Every connected provider and Device

| Source | Implemented observation path | Required setup / deliberate gap | Live verification |
|---|---|---|---|
| google | Gmail authenticated push + incremental fallback; selected Calendar/Drive native channels; Chat/Meet selected bounded checks | Topic/service identity, native channels, product grants and exact selected resources | Unrun |
| microsoft | Outlook/Calendar/selected drive/Teams basic push + independent recovery; selected transcript checks | Delegated product/resource grants, callback registration and current subscription proof | Unrun |
| slack | App-wide signed push + rotating scoped conversation recovery | App events/history scopes, workspace/channels, shared gateway secret and profile binding | Unrun |
| notion | Selected page/file/comment bounded comparisons | Exact verified resource watch and current read grants; native push not installed | Unrun |
| linear | Signed issue push with current team/workspace binding | Signing secret, fixed profile route, exact selected issue scope | Unrun |
| figma | Selected page/file/comment bounded comparisons | Exact verified resource watch and current read grants; native push not installed | Unrun |
| hubspot | Independent bounded CRM object checks | Current object-read grants; account baseline; native webhook/CDC subscriptions not installed | Unrun |
| salesforce | Independent bounded CRM object checks | Current object-read grants; account baseline; native webhook/CDC subscriptions not installed | Unrun |
| pipedrive | Independent bounded CRM object checks | Current object-read grants; account baseline; native webhook/CDC subscriptions not installed | Unrun |
| github | Selected repository issue/PR/comment/review comparisons | Current repository picker and object-read permission; native push not installed | Unrun |
| apollo | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| instantly | Existing owned campaign send/reply lifecycle receipts | Current campaign/account/scope and canonical existing campaign checks | Unrun |
| clay | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| scrapecreators | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| youtube | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| x_official | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| xquik | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| reddit | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| attio | No independent stream: on-demand data only | Only an explicitly selected resource can be checked after its read capability and permissions are verified. | Unrun |
| close | Declared exact free reads: close.lead | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| folk | Declared exact free reads: folk.person | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| streak | No independent stream: on-demand data only | Only an explicitly selected resource can be checked after its read capability and permissions are verified. | Unrun |
| dayai | No independent stream: on-demand data only | Only an explicitly selected resource can be checked after its read capability and permissions are verified. | Unrun |
| affinity | Declared exact free reads: affinity.person | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| activecampaign | Declared exact free reads: activecampaign.deal | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| copper | Declared exact free reads: copper.opportunity | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| nutshell | Declared exact free reads: nutshell.lead | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| hunter | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| prospeo | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| rocketreach | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| anymailfinder | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| findymail | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| lusha | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| leadmagic | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| dropcontact | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| bouncer | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| signalhire | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| tomba | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| icypeas | Declared exact free reads: icypeas.search | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| fullenrich | Declared exact free reads: fullenrich.enrichment | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| zerobounce | No independent stream; synchronous result stays with originating task | An async observer requires a declared free read with an exact owned launch receipt | Unrun |
| theirstack | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| storeleads | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| explorium | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| coresignal | Existing authorized selected-target monitors and completed-result lifecycle | Existing target/routine quotas, reviewed product access; no new paid monitor | Unrun |
| smartlead | Unavailable: provider remains switched off | No fake pass enables provider support | Unrun |
| n8n | Declared exact free reads: n8n.execution | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| stripe | Bounded invoice/payment/accounting changes + exact current record verification | Current connected company/account read access; native finance webhook not installed | Unrun |
| link | Existing authorized purchase lifecycle receipt | Current Link account + originating approved purchase; no second poller | Unrun |
| ramp | Declared exact free reads: ramp.transaction | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| brex | Declared exact free reads: brex.expense | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| mercury | Declared exact free reads: mercury.account, mercury.transaction | Verified discovered operation/schema, exact resource and grants; async results also require originating authorized job proof | Unrun |
| expensify | No independent stream: on-demand data only | Only an explicitly selected resource can be checked after its read capability and permissions are verified. | Unrun |
| navan | No independent stream: on-demand data only | Only an explicitly selected resource can be checked after its read capability and permissions are verified. | Unrun |
| quickbooks | Bounded invoice/payment/accounting changes + exact current record verification | Current connected company/account read access; native finance webhook not installed | Unrun |
| xero | Bounded invoice/payment/accounting changes + exact current record verification | Current connected company/account read access; native finance webhook not installed | Unrun |
| apple_notes | Selected current resource checks over authenticated Device; Files reuse native change feed | Awake permitted Device, connector enabled, verified exact resource/vault/file scope | Unrun |
| imessage | Selected current resource checks over authenticated Device; Files reuse native change feed | Awake permitted Device, connector enabled, verified exact resource/vault/file scope | Unrun |
| mac_files | Selected current resource checks over authenticated Device; Files reuse native change feed | Awake permitted Device, connector enabled, verified exact resource/vault/file scope | Unrun |
| obsidian | Selected current resource checks over authenticated Device; Files reuse native change feed | Awake permitted Device, connector enabled, verified exact resource/vault/file scope | Unrun |

## Product scope within Google and Microsoft

| Product | Installed implementation | Limits |
|---|---|---|
| Gmail | Authenticated Pub/Sub watch, renewal, independent history and bounded Inbox/Sent fallback | Topic/IAM/audience/service identity and signed current account grants required; expired history explicitly bounded |
| Google Calendar | Selected calendars, native channels, independent paged sync, current cancellation/start reads and approaching timers | No tenant-wide calendars; approaching does not prove held meeting |
| Google Drive | Exact selected files with per-file native channels and independent paged cursor | Another file's changes cannot advance or poison this file's receipt |
| Google Chat | Paged selected space/message comparison | Workspace Events push not installed; inaccessible/deleted historical messages may be incomplete |
| Google Meet | Selected meeting-space conference/transcript readiness checks | No recording-wide subscription or assumed transcript; content requires actual transcript grants |
| Google Contacts, Tasks, Forms | On-demand existing readers | No independent event stream installed |
| Outlook | Basic Graph push/lifecycle, renewal and independent delta; frozen bounded paged catch-up across restart | Current Mail.Read/refresh grants; missing/expired history stays explicit |
| Microsoft Calendar | Basic event push/recovery and current meeting due checks | Selected user-visible scope; cancellation/absence does not fulfil an outcome |
| OneDrive/SharePoint | Selected supported drive root basic subscriptions/delta and exact current file reads | Selected accessible drive only, no arbitrary site/list/tenant mirror |
| Teams | Selected chat/channel basic push and paged checks with exact OData identity normalization | Delegated visible messages only; rich encrypted/tenant-wide subscriptions unavailable |
| Teams meeting transcripts | Paged exact selected meeting transcript readiness/current content reads | Actual grant and meeting visibility needed; no assumed transcript or complete history |
| Microsoft Contacts, To Do, OneNote, Meetings | Existing on-demand readers | No independent event stream installed |

## End-of-day reconciliation coverage

The daily 8pm pass that pre-read each outcome's sources is removed (`.scratch/proactive-rounds/`). Rounds now go over every Open item and the connected apps hourly through the user's day and judge what to read, so a reply, send or payment handled outside Atlas reaches Open items there (story 76); the day's last round closes the day, and the round tick restarts any item check left overdue (`api/rounds.py`, `tests/api/test_rounds_close_the_day.py`). Sources a pass could not read are no longer kept (story 77 is not covered); the `open_item_coverage` table sits unused.

## Shared behavior proof

Public callback/socket/clock fixtures exercise direct Atlas admission with no Jev, actual current source context before private Open items, goal stages and finish conditions, scoped reads across permitted sources, genuine expected replies, and independent completion. Document updates keep one goal through its stages; completion cancels its wake. Ordinary model text stays private, and useful qualitative Grow/Save/Answer cards never manufacture realized earnings. A card shows every review card its own work prepared, computed by the engine from each card's bound task (`reviews`), and links only the files its own work prepared (`prepared_files`; `tests/api/test_proactive_references.py`); one card goes from question to answer to review to completion on the same id across a restart, with stale answers and repeat decisions refused (`tests/api/test_proactive_card_recovery.py`), and an event on a source an outcome the user paused or stopped cites names that outcome before Atlas starts, so it is not restarted (`tests/api/test_event_routines_paused.py`).

Routine/webhook fixtures verify frozen first-receipt ownership, compatible same-goal reuse, conflict decisions on one card, fresh scoped admission after the exact answer, Pause/edit/Stop/delete fences, replay, secret rotation, finite schema validation and repair of expired ephemeral evidence. Whole-window tests cover Home/Approvals results, versioned questions, card-owned file upload/resume, review cards decided inside their owning card and shown once, a routine's blocker on Home while a routine with nothing for the user stays off it (`desktop/tests/renderer/routine-executions.test.tsx`), attention controls, event-only routine cadence and transient webhook setup secrets.

Recovery fixtures separately exercise restart, paging, renewal/expiry, lost delivery catch-up, revoked connection/resource/Device scope, queue saturation, stale and uncertain external effects, quiet unchanged handling and source-evidenced card identity. Exact successful Atlas send receipts annotate echoes without dropping independent user changes. Research/campaign/paid-job lifecycle events reuse existing authorization, quotas and receipts rather than launching new spend or a second poller.

## Repository and app acceptance

All 42 software tickets and their local/rebased acceptance artifacts are implemented. Repository gates and final batched CI are recorded below; live provider/model/overnight prerequisites remain explicit.


## Final checkpoint repairs

The two-axis checkpoint compared `eb91b1fa...000f03a9` after the final independent batches. Its five distinct actionable findings were repaired with focused public regression cases:

- A removed completion-owner Task fences its paid-result watch and changes source health to needs-setup; checking cannot create another paid launch.
- Campaign/revision identities survive receipt truncation and 24-hour ephemeral-body expiry. Fresh exact campaign/conversation reads precede historical receipt text, and a reply continues its original card.
- Conflicting workflows use unique labels bound to captured identities and bounded question pages. Navigation makes no model call; stale answers are refused. The renderer refreshes the question version even when the clock is unchanged.
- Judgment scoring resolves the normal tool-call bridge through the canonical tool registry, preventing false passes/failures in document and communication labels.
- Offline Device retries stop at the durable retry limit and ask for access readiness once on the owning card. Restore reads current context; Stop fences the continuation.

Whole-window checks also repaired the proactive question heading and file-picker spacing. Product health now reports no independent stream for Google Contacts/Tasks/Forms and Microsoft Contacts/To Do/OneNote; Meet and Microsoft transcript capability are explicit. The `source.list` catalogue says the same: those products and Microsoft Meetings are `on_demand` with no events, and the Google and Microsoft provider reasons name them as read on demand only (`tests/api/test_proactive_sources.py`). These are fixture and renderer proofs, not live account coverage.

## Built application evidence

[The retained app acceptance report](../../.scratch/proactive-productivity/ticket42-app-acceptance.md) records the actual built Electron run `2026-10-14-18-53-53-48933`, signed callback, real migrated API/socket, cross-source reads, private document stages, required native file upload, original-card resume and independently evidenced completion. Its 26 evidence entries are retained under `.verify/2026-10-14-18-53-53-48933/evidence/`. The model and providers were scripted. No email/payment/send or live-provider registration was performed. The run's owned processes and temporary profile were cleaned up.

The document-owned future check is the continuation proof; it is intentionally absent from the Routines list. A generic separately visible automatic routine was not driven in this app run. Existing automatic-routine and event-workflow public/whole-window tests cover that separate behavior. The two visual copy/layout findings were fixed afterward and covered by the affected renderer checks.

## External acceptance prerequisites

- Gmail push requires the configured Google project Pub/Sub topic, publisher IAM, current mailbox watch, service identity/audience and fixed callback/profile binding. Native Calendar/Drive channels require the selected resource grants, current channel secrets and HTTPS registration. Chat/Meet currently use declared bounded checks, with actual space/conference/transcript permission.
- Graph basic subscriptions require a reachable registered HTTPS endpoint, current client-state binding, product-specific delegated permissions and refresh token. Teams/transcripts require supported selected chat/channel/meeting scope; transcript content may additionally require the tenant's application access policy. Rich encrypted and tenant-wide delivery are not installed.
- Slack requires app event/history permissions, installation in the selected workspace/conversations, the shared gateway signing secret and fixed profile route. Linear requires its signing secret, bound workspace/team and selected issue visibility.
- Bounded business/declared watches require their documented current read grant, exact selected resource and verified free operation/schema. Async enrichment completion additionally requires a retained originating authorized launch. Absent capability remains no-independent-stream or unavailable; the observer does not buy a new monitor.
- Device proof with a real Mac requires the correct connected Device, enabled connector, selected resource and macOS permission (including the applicable Notes/iMessage/files permission). Sleeping, disconnected or revoked Devices cannot read; the fixture cases validate durable handling without claiming hardware access.
- A production Linux/systemd server is required for `infra/server/conformance/run.py`; a Mac fixture is not that proof. Real subscription renewal and missed-delivery/overnight recovery need registered test accounts and an actual elapsed soak. A live model judgment run needs an API key and independent review of the labelled cases in `evals/proactivity/`; the retained pending manifest remains explicit. This session has no live model key or registered test-provider setup.

No unrun external gate is represented as a live pass. Deployment and real external sends/payments remain outside this implementation session.


## Rebased application and native contract

A fresh built-app run after integration onto `29fcb97baf57f04a7b8ccbbacfa9f68f5974e396`, `2026-10-14-19-48-50-59418`, confirmed native file upload and result continuation on original card `fbdc15b58d38499e94b6b39f0f3d00ee` through main's shared held-answer behavior. The corrected question heading and file spacing are visible on the captured actual window. Home and Approvals retain the same result, no normal chat was created, and the actual tool trace contains no errors. The scripted provenance and cleanup are in the linked app report.

The unchanged Mac helper built successfully in release mode (79.41 seconds). Its 25 contract/CLI conformance cases passed with only the throwaway Atlas foreground. Permission denials and `no_window` are accepted named outcomes, not granted-permission or hardware capture proof. Linux/systemd conformance has now passed in isolated CI. Windows native code is unchanged and its hardware/platform acceptance was not run here; no real text insertion, paste or microphone capture was performed here.

A contained integration repair also preserves the actual prior trigger on main's unified routine edit card and inherits accepted event requirements before schedule validation. Its public API pair passed (2 cases, 2.11 seconds), and the whole-window event/chat proposal gate passed (12 cases, 29.15 seconds). Earlier affected card/voice checks passed 25 cases (10.96 seconds). The final static/delta verification follows the complete repository run; no extra full suite or full review was started for these repairs.


## Repository gate evidence

The earlier integrated verification was based on `29fcb97baf57f04a7b8ccbbacfa9f68f5974e396`; the latest-main integration is recorded below. The implementation checkpoint and contained repair rechecks found no remaining concrete defect. Final integration discovered and repaired the inherited event-edit preview, fixture synchronization and copy/format issues described above.

- Fresh full Python CI: **3,945 passed**, three shards of 1,315 on the integrated engine/contract code ([CI run](https://github.com/esoteria-hq/atlas-agent/actions/runs/38629779625)). The local broad run recorded 3,942 passes and two failures: one shared phase deadline, and one old in-process contract snapshot after regeneration. The current fresh public source/contract/edit delta passed 15 cases in 24.65 seconds.
- Python format/lint/types/docs and all 20 import boundaries passed locally and in CI. Generated contract validation is part of the fresh passing Python gates; preserving migrations and public gateway tests are included in the broad suite.
- Cloud-computer format/lint/types/boundaries and real-Chrome tests: **222 passed** in CI, 281.34 seconds.
- Real Linux/systemd profile isolation, a successful second release, failed-release rollback and three-release retention: **passed** ([server run](https://github.com/esoteria-hq/atlas-agent/actions/runs/38629779614)). This is disposable CI server proof, not a production deployment.
- Local desktop types and full lint passed. Its broad run recorded 3,149 passes and two contained failures: a fixture assumed two hours ago was still today, and a signing-secret label used a forbidden em dash. A controlled wall clock preserves the test's intended day boundary; production filtering was unchanged. The repaired trail gate passed 8 cases and the copy/event/trail gate passed 1,519 cases. The actual preview build passed.
- Rebased actual built Electron and Mac helper proof is recorded above: 25 contract cases passed with named permission denials; no private-app capture, real insertion, provider effect or live model call.

The final batched update contains only the documented fixture/copy/format and acceptance cleanup after those outcomes. [PR52's current checks](https://github.com/esoteria-hq/atlas-agent/pull/52/checks) are the authority for the final repository run on that complete tree. A prior failed or in-progress check is not represented as a current green check. All real-provider/model/overnight limitations remain in the external prerequisite section.


## Latest-main integration

The fully passing final tree `f85b6885` was based on main `29fcb97b`. Main advanced while its CI ran;
GitHub reported the resulting overlap with background-subagent guidance. The branch was rebased
onto `45a5167a78678370743130ec78e9e33e82ff6346`, retaining both features and a new shared prompt
revision. The earlier seven green gates are retained proof for the feature code, and PR52's newest
checks validate the latest-main integration. CI desktop runs explicitly skip7 platform cases;
3,144 pass, whereas the corresponding Mac local suite exercised all3,151 cases. No platform skip
is reported as a granted permission or live hardware result.


Latest-main Python static checks passed, including all20 import boundaries. The focused card,
notification, helper-report, routine recovery and shared-prompt gate passed **58 cases in38.04s**.
Two fixtures now use main's `job`/`bring_back` helper assignments and completed private reports:
Atlas asks the user on the original parent card, and helpers are never offered `ask_user`.
The contained source/revision/privacy integration inspection found no concrete runtime regression;
no additional full review was started. The third actual Electron smoke passed against this engine,
including native pricing upload and same-card Grow result with no chat or tool errors; its exact
provenance and cleanup are retained in the ticket42 report. The newest PR checks remain the final
repository gate on the rebased tree.
