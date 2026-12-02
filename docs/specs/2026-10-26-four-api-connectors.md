# Four API connectors

Zoho CRM, Zoho Desk, Firecrawl and Mailgun use the shared apps API discovery, selected-account
access and execution paths. They add 89 curated operations: 33 CRM, 25 Desk, 15 Firecrawl and
16 Mailgun. These are supported workflow catalogs, not complete vendor API mirrors.

| Connector | Connection | Supported work |
| --- | --- | --- |
| Zoho CRM | Registered OAuth client, chosen data center | Organization/current user, modules/fields, list/get/search and create/update leads, contacts, accounts, deals, tasks and notes; Notes has list/get rather than unsupported search |
| Zoho Desk | Registered OAuth client, data center and organization ID | Current agent/organization, departments/agents, tickets, threads/comments, contact/account search and changes, email replies |
| Firecrawl | API key, verified with free credit usage | Scrape/search/map; crawl, batch scrape, extract and agent submission; job status/results/errors and credits |
| Mailgun | API key, region and verified sending domain | Domain/DNS, domain events/statistics, templates/versions, suppressions and message submission |

Each has an internal `using-<provider>` skill package and workflow reference. Discovery links
the effective usable guide; complex workflows load it through skill_view. Loading remains
model-directed and grants no tools or account access. Associated skills have no frontend UI.
The shared tools remain available on eligible chat, helper, Compose and routine surfaces,
subject to inherited tools, selected source/account restrictions and each surface's effect rules.
A routine keeps its selected sources; connecting another account does not silently add it.

## Setup and credentials

Deploy preparatory reader commit `520913030f2266b070f6eeea7492a905513bbb9f` first and establish
it as the rollback target before activating this implementation. The required two-release
order is described in `2026-10-26-api-provider-reader-compatibility.md`; putting both commits
on a branch does not itself satisfy that deployment requirement.

The Connectors page reuses existing sign-in/key, reconnect, manage and disconnect drawers.
Choice settings render as dropdowns. OAuth requires `ATLAS_ZOHO_CRM_CLIENT_ID` /
`ATLAS_ZOHO_CRM_CLIENT_SECRET`, and `ATLAS_ZOHO_DESK_CLIENT_ID` /
`ATLAS_ZOHO_DESK_CLIENT_SECRET` in the deployment's secret key file. Register Atlas's configured
callback with Zoho and enable the supported data centers with the same client secret. Until
configured, existing frontend rules hide unconnectable Zoho tiles. Firecrawl/Mailgun accept
valid user keys without an Atlas-owned OAuth client; no vendor permission claim is implied.

Zoho requests product-specific read/create/update scopes, metadata/identity reads and offline
refresh, without deletion/administration scopes. Vendor grants and account privileges still
determine which requests succeed. Comma-separated scopes and omitted refresh response fields
are retained correctly. OAuth errors inside HTTP 200 also trigger reconnect when revoked.
Removing Zoho revokes the token at its verified regional authority, then removes Atlas's copy.

Zoho token API origins must exactly match a listed region and the selected OAuth authority.
Desk verifies the current agent and selected portal using orgId on its identity reads and
subsequent calls. Mailgun validates the exact domain returned by its API and binds all catalog
domain parameters to it. Identity settings cannot be edited after verification; reconnect to
change them. No model argument can supply another API base, domain parameter or orgId header.

Firecrawl's free identity check exposes credits, not a stable account ID. It intentionally
keeps one connection; reconnecting replaces that key, as setup help explains.

## Execution and limits

Explicit JSON schemas validate nested input before dispatch. Existing catalog behavior remains
compatible. Mailgun message/template requests use real multipart encoding, including repeated
recipients; credentials stay in Authorization. SMTP passwords and known secret fields are
removed from answers. Mailgun sends and Desk replies/comments retain exact action review.

Firecrawl submission is a job acceptance, not completed research; guides follow the returned
ID with the matching status/result action. Crawl/batch pagination accepts only a nonnegative
`skip` offset from the same job's matching next URL, never a supplied URL. Positive input-field
lists exclude browser actions, custom headers, webhooks and alternate tool gateways, including
nested scrape options. Mailgun's Queued response is not delivery evidence.
Zoho record errors inside HTTP 200/207 are failures/partial results containing the successful
IDs too; Atlas does not blindly retry the batch. Shared retries, refusal handling and uncertain
write reporting remain in effect. Guides require pagination and read-back verification.

No generic HTTP gateway, CLI installation, local MCP runtime, browser session, persistent
monitor, uploads, record deletion, schema writes or account/DNS administration was added.
Mailgun Validate, account-wide routes/logs and cross-domain API reports require separate
product/account support. Firecrawl CLI-only download/parse/interact/monitor procedures are
not advertised as implemented. Upstream workflow families are mapped in the research record.

## Evidence

The local specification and verification are in `.scratch/api-connectors-four/`. Focused tests
use the public engine socket and tool registry with independent scripted vendor HTTP. They
cover setup, guides, payloads, account restrictions, repeated refresh, revocation, failures and
partial results. Built UI proof uses `verify-atlas --fixture four-apis`; it proves real
engine/frontend wiring, not real vendor accounts or live-model judgment. Live account checks
and deployment configuration remain required before claiming production acceptance.
