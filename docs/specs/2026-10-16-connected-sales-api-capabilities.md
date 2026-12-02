# Connected sales API capabilities

`tool_search`/`tool_describe`/`tool_call` discover `SearchAppActions` and `RunAppAction` across
native Apollo, Clay, HubSpot, Salesforce, Pipedrive and Instantly plus existing enabled sales
apps. Connection setup stays native. Public catalogues include excluded metadata so refreshes
are auditable; discovery and dispatch expose only permitted sales operations.

| Provider | Pinned source | Permitted operations |
| --- | --- | --- |
| Apollo | Live connected MCP tool list, cached one hour | Sales-only policy, independent of tool annotations |
| Clay | 16 public OpenAPI operations | 16 |
| HubSpot | Latest releases from 123 public APIs, 1,495 operations | 500 |
| Pipedrive | v1/v2 OpenAPI, 371 operations | 212 |
| Instantly | v2 OpenAPI, 255 operations | 118 |
| Salesforce | 36 fixed CRM routes and org/object describes | 30 |

Sales access includes search/enrichment/verification, balance/usage, CRM record create/update,
associations, lists/tags/labels, owner selection, notes/activities/follow-up tasks, campaign
preparation, sender health, requested enrollment/launch/control, messages/replies/status,
analytics, suppression, CRM reconciliation and connected research workflows, where the provider
actually publishes the operation and the connection has access.

Excluded in search and execution, including exact reviewed calls: purchasing/top-ups/billing
changes, credentials, workspace membership/roles/security changes, DNS writes, schema/pipeline
changes, permanent deletion/merge and broad automation activation. User/team directories and
field/pipeline metadata are read-only. Removing membership/relationships preserves records.
Disabled vendors remain unavailable; a skill cannot grant access.

`sales_policy` owns classification; `sales_operations.json` carries generated native read/deny
metadata without importing integrations through the harness. App-level API/MCP transports and
native clients enforce it too. HubSpot object parameters and imports, Salesforce queries,
nested composite/graph/collection records and existing Bulk job targets obey the same boundary.
Native mutation responses are bounded and uncertain outcomes reconcile before retrying.

REST arguments nest path/query/header fields under `parameters` and payloads under `body`.
Nested required fields and arrays are validated. Hosts/authentication come from engine code or
the connected CRM. Native effects require exact action review; Stacked execution cannot
approve these automatically. Compose only reads. Durable campaign dispatch, requested account,
Stop, recipient exclusions and duplicate/outcome receipts remain enforced.

New Apollo consent requests 58 approved sales scopes from `atlas/apollo_scopes.py`, excluding
purchase, schema-write, visitor-tracker installation and agent-task scopes. Reconnect replaces
an old registration's requested scopes while retaining old clients' refresh credentials.
HubSpot keeps nine required CRM scopes and adds optional sales scopes in
`atlas/integrations/hubspot_scopes.py`; register these optional scopes on Atlas's HubSpot app
before reconnecting. Optional scopes do not guarantee a paid feature or a granted scope.
Pipedrive scopes in `PIPEDRIVE_SCOPES` must be configured in Developer Hub before reconnecting;
its consent URL cannot request them. Salesforce retains its existing API grant; Instantly and
Clay retain their connected keys. No real-account consent or vendor configuration changed here.

The user explicitly approved vendor sales write scopes that also contain deletion permission
on 2026-10-16; Atlas continues to refuse deletion and administration itself. Vendor OAuth scopes
are coarser than individual sales actions, so do not confuse the grant with Atlas's policy.
Public OpenAPI security alternatives must not be blindly unioned into OAuth requests.

`using-sales-apis` and provider guides explain selection, scope and outcomes. Retained
`campaign_*` and `prospects_*` tools preserve their existing lifecycle; direct vendor calls do
not create an Atlas campaign or Prospect list automatically. Apollo provider-owned sequences
are accessible through discovered operations; Atlas's retained campaign dispatcher has not
gained an Apollo adapter. `prospects_import` can retain observed results of completed API calls.

Run `scripts/build_sales_catalogues.py` to refresh catalogues and policy metadata; all downloads
finish before replacement and none occur at runtime. Tests use fakes, with no real sends or
purchases. Registered-app configuration, reconnect and permitted vendor smoke tests remain
rollout work. Sources: [Apollo scopes](https://mcp.apollo.io/.well-known/oauth-protected-resource),
[HubSpot optional consent](https://developers.hubspot.com/docs/guides/apps/public-apps/overview),
[Pipedrive scope setup](https://pipedrive.readme.io/docs/marketplace-scopes-and-permissions-explanations).

Adding a CRM-specific usage guide to an otherwise unchanged campaign only revises CRM recording; it does not pause or relaunch outreach. ActiveCampaign automation enrollment remains excluded along with automation activation; ordinary sequence/campaign enrollment is available where discovered.
