# Declared free reads and existing lifecycle observation

Status: retired 2026-10-17. Atlas no longer checks apps on a timer, and nothing selects these
resources any more (`.scratch/proactivity-wiring/spec.md`); kept for the record of what was built.

Tickets 33–37 keep provider capability separate from installed observation. `declared.capabilities`
returns a typed per-provider table, optionally filtered by provider or exact connection. It
covers all remaining finance/MCP, CRM, prospecting, automation and research apps. Disabled
providers are unavailable; synchronous lookup sources remain on-demand. Connecting an app does
not imply it supplies a universal push stream.

`declared.watch` selects one exact current free resource. Finance reads use the existing verified
read catalogue and current granted scopes. MCP/API apps must expose the declared free action and
matching current input schema; credit-bearing and mutating actions are refused. The setup read
must return the exact selected native ID. Watches retain their exact connection/grants/revision,
can be disabled, and have independent durable positions, quiet baselines and bounded incremental
comparisons (four due resources per connection per pass, at the configured check interval).
Connection removal cascades selections/positions; queued work checks current authority, revision
and Stop before every request/retry and after awaits. Changes are distinct durable
`declared.changed` observations, admitted directly to Atlas. Current source context is reread
before related private Open items; useful results and missing-access questions use the same card.

Implemented exact declared reads:

| Family | Current exact read |
|---|---|
| Mercury | account and transaction |
| Brex | expense |
| Ramp | transaction |
| Close, Folk, Affinity | lead/person |
| ActiveCampaign, Copper, Nutshell | deal/opportunity/lead |
| Icypeas | existing single search item |
| FullEnrich | existing enrichment job |
| n8n | existing workflow execution, bound to workflow and instance |

Expensify, Navan, Attio, Streak and other sources without a verified declared exact read remain
on-demand rather than guessed generic list watchers. Day AI and Smartlead remain disabled in
production. No native push registration is installed by this bridge. A missing current action,
schema, grant or native ID fails visibly; role-limited reads and incomplete history stay explicit.
Tokens, credential fields, account/routing numbers and payment credentials are removed from
model-facing declared context; balances and transaction evidence remain available.

Asynchronous selections additionally require the actual successful originating task/call,
matching source connection (or exact sent approval), authorized launch action, and returned native
job ID. Short approved responses come from the matched card's retained JSON; large responses use
existing retained connector evidence. Icypeas/FullEnrich result reads never repeat a paid launch.
n8n uses `workflow:execution` identity; the originating run arguments must match that workflow and
the current execution must confirm both IDs. Its execution data is bounded to 100 items; missing
fields and returned email values are not verification. Stopped or superseded originating work
cannot keep polling.

Link reuses existing owned purchase lifecycle receipts. No second purchase poller runs. Context
contains only whitelisted receipt/status fields; authorization, payment and fulfilment are distinct.
Instantly reuses canonical owned campaign receipts recorded by existing reconciliation. Exact Atlas
sent receipts are echoes, while reply/delivery/bounce/opt-out receipts enter Atlas once. Dispatch
rereads the current exact campaign and reply (up to ten 100-row pages), checking account, recipient,
historical sending account, current revision and Stop. The latest 100 retained receipts are covered;
older receipts and missing current conversation coverage are explicit gaps. A reply grants no
new outreach authority and sequence completion does not finish all pending outcomes. No second
campaign sending engine or automatic callback registration is added. Campaign identity/revision survive
both oversized snapshot truncation and day-old context expiry. Shared immutable references are
retained while message bodies expire; only message.thread_id remains. Refreshed current
conversation/campaign context comes before the historical receipt in the bounded model evidence,
so a large original reply cannot hide a current update. A card answer after 25 hours still rereads
the same authenticated current conversation and completes on the original card when authority and
campaign revision remain valid. Smartlead capability is
unavailable until its existing production switch and verified read path are enabled.

Research reuses the existing selected URL/feed/Hacker News comparison and owning routine. Current
fetched snapshots precede private outcome reasoning in the same task/card. Quiet baseline and
unchanged reads do not call a model. Observed state remains separate from handled success, so
failure/retry/Stop cannot silently consume a change. Existing selected targets, allowances,
provider quota and safety requirements are retained; no remote paid monitor or second task is
created. Clay, ScrapeCreators, YouTube, X official, Xquik, Reddit, TheirStack, Store Leads,
Explorium and Coresignal have honest on-demand capability where no exact installed event source
exists. Existing asynchronous research responses stay with their authorized originating task.

Primary references checked: [Icypeas exact search-item results](https://api-doc.icypeas.com/fetch-results/search-item/),
[n8n execution tool reference](https://docs.n8n.io/connect/connect-to-n8n-mcp-server/mcp-server-tools-reference/),
[FullEnrich API documentation](https://docs.fullenrich.com/),
[Mercury MCP documentation](https://docs.mercury.com/docs/connecting-mercury-mcp),
[Folk MCP](https://help.folk.app/en/articles/16760382-mcp-connect-folk-to-other-mcps),
[Close MCP](https://developer.close.com/mcp/tools).
Public fixture coverage includes current Mercury transaction/Folk stage→useful card, exact owned
Icypeas completion without second spend, Link denial without purchase repetition or credentials,
canonical Instantly reply→current conversation→card, n8n run ownership and instance isolation,
and selected research baseline/change/same-card behavior. Live provider registration and
production soak remain external acceptance, not fixture claims.
