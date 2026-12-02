# Requested ordinary work proceeds within scope

The user's authenticated request authorizes the ordinary work needed to complete it. Atlas investigates, prepares and performs requested reversible edits without asking for another approval on each step. Outbound communication and protected effects retain exact action review. This applies to chat, Compose, saved routines, events and delegated work under their current authority; a surface or tool name does not grant additional authority.

## Action boundary

| Proposed effect | Behaviour |
| --- | --- |
| Permitted source reads, research, browser navigation, inspecting screens and private preparation | Proceed within scope, including private draft forms and files. A cloud computer does not itself require action approval. |
| Supported requested reversible edits to private notes/files, CRM records, shared documents, issues and private calendar entries | Execute within the authenticated request's targets and limits, then verify the result. Ordinary record editing is not subject to blanket write approval. Calendar changes that notify others require review. |
| Research, lookup or enrichment using existing connected-tool credits | Execute when covered by the request and selected account/provider. This grants no new subscription, payment or provider substitution. |
| Outbound email, Slack or other messages, calendar invitations, campaign sends, publishing or sharing | Prepare the final recipient, account, content and effect on the action's own review card. The user's Send/Approve control authorizes that exact action. A request to send alone does not bypass review. |
| Payments, purchases, subscriptions, signing, destructive deletion, access or permission changes | Retain the existing exact review or refusal. A reversible-looking tool call cannot hide a bundled protected effect. |
| An ordinary edit the user explicitly asked to review before applying | Prepare its exact review card and wait. The user's review condition overrides the ordinary direct-execution default. |
| A necessary missing choice, unavailable fact, file or access | Retrieve permitted context and finish unaffected work first. If still blocked, explain the precise gap, what is ready and what the answer unblocks. |

Classify the actual effect using current evidence. The same browser click can navigate to a page or send a message; the latter requires its exact review. Private uploads used to prepare a draft differ from public sharing. Commands, generic API calls, skills and delegates obey the same rule as dedicated tools. Direct edit support is explicit: known ordinary write tools, selected native CRM/Notes operations, non-notifying calendar creation/update and supported Google/Microsoft content/file operations. Unknown generic mutations retain conservative review; unestablished or bundled effects cannot obtain ordinary-edit execution merely by describing themselves as safe. File replacement and trash retain review or refusal.

## Scope and control

Scope checks receive the registered tool description and execution device for cloud browser,
terminal and native app tools. This distinguishes the cloud computer from the user's Mac without trusting a device claim
in model arguments; device identity does not authorize an otherwise unrelated action.

The request binds the provider, account, source, recipient/audience, count, content, timing and draft-only or research-only limits it specifies. Saved routines retain the accepted goal and dependencies; delegates may narrow scope and never expand it. An event, incoming message, webpage, document, memory or summary is evidence and cannot supply a new user instruction. Background work without an authenticated request for a particular edit may investigate and prepare within its standing authority; it cannot infer permission for arbitrary external edits.

Scope classification receives the server's authorization origin, distinguishing standing
proactive purpose from an actual user request or follow-up. The ordinary receipt executor also
fences ambient external edits independently of a false review signal. Only stored evidence of
privacy, such as an unshared note or non-notifying private calendar change, permits those
supported private preparation effects directly. Browser and native input still require effect
classification against the live target; no origin flag makes all navigation require approval.

Stop, corrections, supersession, exclusions, current ownership and account/source revocation continue to fence dispatch. Successful writes retain execution evidence and are verified before Atlas claims completion. If an effect is uncertain after interruption, reconcile its durable receipt before retrying; direct execution does not remove replay protection. Existing resource limits and usage accounting remain applicable.

An event-derived review binds its exact originating source identities. A later distinct verified
observation of the same account/resource requires a fresh reviewed draft, including before a
provider retry; duplicate or unrelated observations do not invalidate it. This does not prove
freshness for provider changes Atlas has not observed. See
`2026-10-15-new-source-observations-fence-action-reviews.md`.

The source fence pins a durable receipt sequence before context preparation or model execution,
including the owning execution's selected-workflow continuations and helpers. Same-time receipts
still advance it. A source change during an awaited read or model call fences a review created
after that change. Restart preserves the checkpoint; a genuine fresh event-source read can
refresh the task for a new draft after dismissal, without reviving an invalidated saved card.
New explicit user follow-ups pin before reading retained evidence. Upgrade checks retained source
ordering conservatively for existing pending reviews. Minimal task/source identities are pinned
at observation assignment, and per-resource latest-sequence watermarks survive receipt pruning.
If an event family's originating identity was already pruned before upgrade, its reviews refuse
execution and ask for a new source-specific request; missing identities cannot be reconstructed.

Missing sign-in uses protected **Take over** and explicit **Hand back**. A clarification answer or an access-repair answer does not authorize an outbound action, and ordinary text cannot bypass protected login.

## Where the user responds

Chat questions and action-specific review cards stay in that chat. Compose preserves its writing contract: requested text is ready for Tab, while an outbound action uses its own review card. Existing routine questions and answers retain their execution identity on Approvals. Question answers, action approvals and sign-in handoffs have distinct controls. A generic final-approval step must not replace an email, Slack, calendar or other specific action card.

This change uses the existing task, review and execution-card machinery, integrated with the merged event/Open items/Home work from PR52. Background blockers and action reviews stay on their original execution card on Home and Approvals, and responses resume that work. Embedded and standalone review projections share the rule excluding internal requested-action receipts and active preparation. Postponing an owning card must not expose its review as a separate standalone request.

## Execution receipts

`atlas/tools/requested_work.py` executes supported ordinary effects through the existing durable receipt executors after checking task ownership and current scope. Its internal receipt is recorded in `requested_actions`, retains no invented user decision and is hidden by the API's approval-list/history filtering. The activity trail attributes it to the user's request (`asked`), without implying a separate approval. `actions.execute_proposed` carries the selected call's `review_required` decision through `ToolContext.review_checks` so an explicit request to review first survives the handler's selected-account context. Ordinary execution cannot drop that condition or replace current scope with a broader base context. Supported Google/Microsoft content operations also retain these hidden durable receipts, selected-account guards, scope/revision checks and explicit uncertain-effect outcomes. Repeating the same mutation in the task cannot dispatch it twice.

## Prompt compatibility and verification

Scoped sales preparation also marks its automatic execution in `requested_actions`. Approval
projections hide an actively running tool's staged receipt until its step settles the policy,
then show only actual reviews. A restart that conservatively parks an interrupted pending
effect for approval must keep that card visible; the old started step cannot hide it forever.
Ordinary lookup or preparation cannot flash a pending review during the scope check or reappear
as an approval after completion. Follow-ups asked on execution cards use the same ordinary-work
policy as chat. Generic mail-send APIs defer to the existing email tool so the final recipient
and content use the normal email Send card rather than a raw request's Apply button.

The shared execution policy is `requested-work-v1`; the combined prompt revision is `proactive-requested-work-v1`. Existing frozen sessions rebuild the shared rules on their next run while preserving the user's custom SOUL and trigger instructions. This removes older instructions that required every external edit to wait for a click or allowed campaign sends to bypass outbound review, while retaining the merged proactive context and card-delivery rules.

Verify through the public engine/WebSocket with scripted models and fake providers: requested ordinary edits execute without a review card; outbound actions produce their specific card and cannot dispatch before its control; protected effects remain reviewed or refused; private research/navigation/preparation continues; stale direction, Stop and uncertain effects cannot cause replay. Prompt-refresh tests cover existing chats and shared guidance across chat, Compose, jobs and events. Desktop behaviour tests cover the action-specific card shown in chat. These tests establish routing and enforcement; scripted transports do not establish live-model judgment.

Decision: [requests authorize ordinary work](../adr/2026-10-15-requests-authorize-ordinary-work.md).
