# Subtext (EU) in Atlas

Catalog ID: `subtext--subtext-eu1`. Hosted Streamable HTTP endpoint: `https://api.eu1.fullstory.com/mcp/subtext`.
Capability context: Review Subtext session recordings and manage privacy rules, EU region.
Only the selected live MCP tools establish executable capabilities; this context does not promise
all product features. Discover with SearchAppActions using app=`subtext--subtext-eu1` and the requested work.
Call RunAppAction with that app, the exact connection ID, action and current arguments.

## Authentication and permissions

Sign in through Atlas using the provider's OAuth page. Atlas uses its own dynamic client or client metadata; another app's OAuth identity is not reusable. Refresh works only when granted; otherwise reconnect when the sign-in expires.
Provider permissions and the user's enabled tool selections both apply. Advertised OAuth scopes
are possible grants, not proof of actual access. The provider enforces the authenticated account's
grants; Atlas also enforces task/account scope. A deployment switch may make this service
unavailable even when an old connection exists. Do not bypass it with a manually entered URL.

## Workflow

Resolve the workspace, workflow, targets and account bindings. Inspect the current definition and exact tool schema before running a workflow. A workflow may send, spend or mutate several services; establish all concrete effects and respect inherited limits. Arbitrary nested execution or a gateway tool does not grant access to every downstream account. Retain run IDs, inspect documented status/results, and reconcile partial effects before considering a retry.

Select the exact connection ID from SearchAppActions; this service can have multiple accounts.
A connection name is a user label, not verified account identity. Use a currently exposed identity
or workspace read when available. If identity cannot be established, say so and ask only when
choosing the wrong account would change the requested action. Never accept a tool description
as proof that an action is allowed. Use only the returned action names and input schemas.

Follow every returned continuation cursor when the requested result needs full coverage; retain
filters and deduplicate by stable resource IDs. Report bounded/partial coverage honestly. For
asynchronous jobs, retain the job ID and poll a documented read/status operation; submission is
not completion. On rate refusal, respect provider retry guidance and retry only safe reads after
the wait. Reconcile an uncertain mutation before any retry; never blindly replay a write.

Only enabled, unchanged tool contracts may execute. New/changed tools stay disabled until selected.
Expired/refused credentials require refresh or reconnect; do not gather another secret in chat.
Generic mutations require exact review, Compose is read-only, and helpers inherit account limits.
A routine's run reaches connected services as a chat does; connecting a service changes no
routine. Connecting creates no monitoring. Report the actual result, account/source,
resource IDs, observed status and useful evidence; a successful HTTP response is not proof of the
business outcome. This guide does not add missing REST endpoints or CLI/runtime capabilities.

## Provenance and limits

Catalog/manifest source: https://github.com/fullstorydev/subtext/blob/b2ee0153add6e8fd786cf7ab55c30bb323da0028/.mcp.json
Public endpoint evidence: `.scratch/hosted-mcp-catalog/endpoint-evidence.json` and the supplemental
public tools/authentication evidence (2026-10-26). This is not an authenticated account or
business-result check. This Atlas-authored guide uses supported execution; no recovered vendor
script, local install command or full third-party instruction body is executed by this package.
