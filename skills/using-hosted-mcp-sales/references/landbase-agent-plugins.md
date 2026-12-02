# Landbase in Atlas

Catalog ID: `landbase-agent-plugins`. Hosted Streamable HTTP endpoint: `https://mcp.landbase.com/mcp`.
Capability context: Build and qualify B2B prospect lists of companies and people from a plain request.
Only the selected live MCP tools establish executable capabilities; this context does not promise
all product features. Discover with SearchAppActions using app=`landbase-agent-plugins` and the requested work.
Call RunAppAction with that app, the exact connection ID, action and current arguments.

## Authentication and permissions

Sign in through Atlas using the provider's OAuth page. Atlas uses its own dynamic client or client metadata; another app's OAuth identity is not reusable. Refresh works only when granted; otherwise reconnect when the sign-in expires.
Provider permissions and the user's enabled tool selections both apply. Advertised OAuth scopes
are possible grants, not proof of actual access. The provider enforces the authenticated account's
grants; Atlas also enforces task/account scope. A deployment switch may make this service
unavailable even when an old connection exists. Do not bypass it with a manually entered URL.

## Workflow

Resolve the exact company domain and person/deal identifiers first. Separate prospect search, enrichment and CRM changes. Preserve match confidence and distinguish a missing field from a verified absence. Check duplicates before creating records. Establish credit costs before enrichment. Keep provider lists and campaigns within the requested audience; sends and enrollment remain reviewed actions.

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

Catalog/manifest source: https://github.com/landbaseapp/landbase-agent-plugins/blob/ed7146f6ac8885ff42aa967d9f2106108aec1382/.mcp.json
Public endpoint evidence: `.scratch/hosted-mcp-catalog/endpoint-evidence.json` and the supplemental
public tools/authentication evidence (2026-10-26). This is not an authenticated account or
business-result check. This Atlas-authored guide uses supported execution; no recovered vendor
script, local install command or full third-party instruction body is executed by this package.
