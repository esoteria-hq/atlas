# Nine additional API connectors

Atlas connects Exa, Apify, Bright Data, AgentMail, Twilio SMS, WhatsApp Business, Microsoft
Dataverse, Glean and Zoho Books through their verified APIs. The
[current inventory](../../.scratch/api-connectors-next/current-inventory.md) records each route,
account binding, operation set, internal guide and deliberate exclusions. The
[implementation specification](../../.scratch/api-connectors-next/spec.md) and
[verification evidence](../../.scratch/api-connectors-next/verification.md) distinguish focused
fixture proof from real-account acceptance.

All nine use shared account discovery and execution restrictions across eligible chats, helpers,
Compose and routines. Connector guides remain internal and model-directed; the frontend shows
connection setup and account management. Existing routine sources do not expand automatically.
API catalogs expose only their declared operations. Apify is discovery/existing-results only;
Bright Data is SERP/Web Unlocker only. Neither is an arbitrary job-launching gateway.

Twilio and Meta need public callback routing plus provider-side setup after the account connects.
The key drawer shows the callback details; private secondary credentials and Meta verification
tokens are absent from connection reads and persistent page copies. Receiving is not ready merely
because an API key works, and provider acceptance is not delivery. See
[the callback boundary decision](../adr/2026-10-26-messaging-callbacks-use-fixed-connection-routing.md).

Messaging history discovery requires an eligible Twilio or WhatsApp Business connection through
the `messaging` capability. Its local evidence reads retain selected-account restrictions and
show dedicated progress words; other connected apps do not make this history tool available.

Research rates/allocations, deployment OAuth registrations and actual user/vendor permissions
remain setup requirements. No fixture claims live provider acceptance. Deploy preparatory
reader commit `fc8357e265a2fd99bd14421551d1b5e3a7bb87a8` and establish it as the rollback target before enabling this batch,
as [the compatibility procedure](2026-10-26-nine-api-reader-compatibility.md) requires.
