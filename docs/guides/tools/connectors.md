# Connectors

How tools reach the user's connections: connector guides and custom instructions, the provider clients behind `atlas.connections` and their limits, credentials in results, Google and Microsoft methods, Notion, Obsidian, Linear, Figma, connector status and custom MCP connectors. Moved from `atlas/tools/AGENTS.md`.

`SetConnectorInstructions` (`connector_instructions.py`, Grok Bot's SetMcpInstructions) saves or,
with an empty string, clears the user's standing note for one connector (`server_id`: an app's
provider id, or a custom connector's connection id) in `store.connector_instructions`, kept apart
from any one account. Only work the user's own words started (`memory_writes` "full") may call
it, and no Subagent has it. The chat prompt's Connector custom instructions list the notes of
connected connectors; one saved mid-chat reaches the next turn in the Task note.

The current API/MCP wiring audit is `.scratch/connector-wiring-audit/`: 69 current built-in
tiles, 13 legacy-disabled definitions and 216 hosted routes across 206 services. Every native
definition now has an internal guide, including explicitly disabled legacy guides. Loading one
does not activate a provider. Sales guides retain exact send/launch review and scoped research
credit behavior. See `docs/specs/2026-10-26-current-connector-guidance.md` for execution limits.

Nine additional API connectors use verified selected-account transports and individual internal
usage guides. Messaging callbacks retain signed evidence behind opaque connection routes;
Books changes stay on Finance cards. Guides remain model-directed and hidden in the UI.
See `docs/specs/2026-10-26-nine-api-connectors.md` for supported operations and setup.

The four API connectors (Zoho CRM, Zoho Desk, Firecrawl and Mailgun) reuse shared selected-account
execution and internal model-directed guides. Regional identity is verified at setup and bound
to trusted transports; Mailgun forms are multipart. See
`docs/specs/2026-10-26-four-api-connectors.md` for scopes, setup and limitations.

Hosted catalog discovery links an individual `usage_guide: {name, file_path}` reference when its
effective category package/member can be loaded. It uses selected custom-MCP account slots and
rechecks deployment availability in discovery and dispatch. See
`docs/specs/2026-10-26-hosted-mcp-catalog.md`; guides grant no extra actions or account scope.

Connector guide loading remains model-directed. The Skills instructions in `instruction_parts`
call for matching enabled provider guides and relevant workflow references before complex work,
while simple reads may use their tool contracts and loaded instructions are reused. Discovery
returns guide names; no runtime loader injects full guides or grants capabilities. The same
answer (`discovery_tools.call_guides`, exported as `registry.call_guides`: the lookup's
`usage_guides`, only the named app's for a call naming one, none for SearchAppActions naming no
app) is what the harness's Guide reminder names after a call that worked. The focused
model-behavior comparison lives in `evals/connector_guides/`.

Every built-in connector has an internal using-provider guide, with shared rules in
`using-connected-apps` and on-demand task references. Native discovery, app search,
Google/Microsoft method search and finance discovery link effective usable guides through
`tools.skill_guides`; disabled, invalid, missing-tool or ambiguous packages are not suggested.
Guide selection grants no execution authority and adds no desktop skill UI.
Custom hosted connections participate in live availability/capability hints only inside inherited
source/account limits. See `docs/specs/2026-10-26-current-connector-guidance.md`.

Credential-bearing model results pass `text_security.redact` before persistence and transport.
Common mail/Slack/Instantly and saved-result previews scrub before clipping; the original
authenticated provider transport still receives its key. Secret-bearing URL refusals contain
neither the URL nor its payload. Known-value matching and its limits are documented in
`docs/adr/2026-10-17-credentials-stay-in-trusted-transports.md`; actual sensitive outbound effects
still require their task/account/destination enforcement.

- Tools for the user's connections never call a provider's client themselves: email, calendars,
  files and people go through `atlas.connections` (`mail`, `calendar`, `files`, `contacts`),
  and Slack through `slack_searches` (search), `slack_finds` (people, channels),
  `slack_conversations` (one conversation, a page at a time), `slack_files`, `slack_sends`
  (a `slack.send` card's payload, and posting it) and `slack_shares` (sharing the files a card
  names, fetched through `file_sources`), with names
  looked up per call by `slack_directory`; none of them asks which provider an account is: each
  connection carries its provider's clients (`Reach.clients`, the `Clients` of
  `connections/clients.py`; `Reach.slack()` for Slack's), chosen once in `reachable` from
  one entry per provider (`connections/google.py`, `connections/microsoft.py`,
  `connections/slack.py`, `connections/apollo.py`, `connections/instantly.py`,
  `connections/clay.py`, and `connections/apps.py` for every app of the apps table). Instantly's do
  only "instantly" (`Reach.instantly()`: `request(line, method, path, *, params, body)`, one
  call to its API v2 under `https://api.instantly.ai/api/v2` with the user's key, through
  `atlas.integrations.instantly.request`, which waits its turn under Instantly's limits, 100
  requests a second and 6,000 a minute per workspace, and listing emails (`GET /emails`) 20 a
  minute on top (`OWN_LIMITS`), one `Pace` per key for the process). A
  key never refreshes: `Providers.token` hands out the stored key, and Instantly's 401 or 403
  is `needs_reconnect` at once (no retry), marking the connection with Instantly's words; its
  429 is `rate_limited` with Retry-After, 402 (a plan without it) `not_allowed`. Clay's do only
  "clay" (`Reach.clay()`: `request(line, method, path, *, params, body)`, one call to its public
  API under `https://api.clay.com/public/v0` with the user's key as `clay-api-key`, through
  `atlas.integrations.clay.request`; `clay.routine_path(function_id)` is where the user's research
  function runs, from the connection's `function_id` setting). Only Clay's 401, or a 403 on
  `/me`, is `needs_reconnect`; any other 403 (the balance for a member without billing access, a
  function a role can't run) is `not_allowed` in Clay's words and the connection stays connected;
  404 `not_found`, 429 `rate_limited` with Retry-After. Apollo's do only "apollo" (`Reach.apollo()`:
  `call(line, tool, arguments)` with an `ApolloTool`, Atlas's own name for one of Apollo's MCP
  tools; `atlas.integrations.apollo.TOOLS` maps each to the server's tool and is the allow-list:
  any other name is refused as `not_allowed` before a request is made). A 401 from Apollo's MCP
  server is a refused token, refreshed once like any other. A finance provider's do only
  "finance" (`Reach.finance()`, the `Finance` protocol: `catalogue`, and `read`, `change` and
  `current`, each `(line, action, arguments)` with Atlas's action name; `current` runs the
  change's `guard` read). Each provider's catalogue (`atlas.integrations.finance_catalogue`:
  `Catalogue` of `FinanceAction`s, each its name, read or change, arguments' JSON schema,
  description, server tool or endpoint, `server_arguments`, `answer` (the server's answer as the
  action reads it: Ramp's one card or reimbursement out of a list), `guard`, `card` words (a format over
  its arguments and the record's words), `shown` (what its Finance card shows from its arguments
  and the guard's answer: a `Shown` of the record in words, labelled lines, the money involved and
  warnings), `holds` (the guard's fields that must be unchanged at Approve) and `scopes`)
  is the allow-list: an action off it, or of the other kind, is `not_allowed` before a request.
  MCP providers are a `FinanceMcp` (`integrations/finance_mcp.py`) with their clients from
  `connections.finance.mcp_clients`; API providers (Stripe, QuickBooks, Xero) a
  `FinanceApi` (`integrations/finance_api.py`: an action's `call` "METHOD /path/{id}" filled from
  its arguments, `steps` for one taking several requests, the provider's own `send`, `money` and
  `limits`) with theirs from `connections.finance.api_clients`, every request waiting its turn
  under the provider's limits (`Line.keep_within`, by endpoint) and, where the provider caps them
  (`FinanceApi.at_once`: Xero's five an organisation), no more in flight at once
  (`Line.at_once`, `Providers.at_once` per connection across runs), given which account it is in
  when the connection says (`Request.at`, `FinanceApi.at` of the line's `crm`: QuickBooks'
  company address, Xero's organisation's tenant id), and
  every request of a change given a key made from the Finance card's id
  (`Finance.change(..., once=card.id)`; Stripe's and Xero's `Idempotency-Key`, QuickBooks'
  `requestid`, `atlas-<card id>-<its place in the call>`), so a request sent again after a busy answer is done
  once. A change's `guard_arguments` give its guard its own arguments
  (a payment link's prices) and its `made` the outcome's words (the payment link's address); answers come back with amounts as `money.money`
  (`{amount_minor, currency, display}`: `money.in_minor_units` for Brex's `{amount, currency}`,
  `money.in_major_units` for Mercury's whole dollars, `money.beside_currency` for Stripe's minor
  units beside each object's own currency (¥120,000 has no decimals), `money.from_major` for Ramp's and QuickBooks' decimal amounts (each in its record's `CurrencyRef`,
  a report's money columns in its header's currency; QuickBooks' changes hold the guard's
  `SyncToken`, so a record changed since stops the card), Xero's decimal amounts (each in its
  record's `CurrencyCode`, a payment's its invoice's; a contact's balances and a report's amount
  cells in the organisation's base currency, read first; Xero's changes hold the guard's
  `UpdatedDateUTC`; a 429 for its daily allowance is not retried), Ramp's answers
  also lose what Ramp adds for its own agents; Ramp's Agent Card credential tool is never an
  action: only a Ramp purchase's Approve calls it, `RequestCardPurchase` in `docs/guides/tools/money.md`). A catalogue with no change (Mercury's,
  Expensify's, Navan's until a user-level change is confirmed) is read-only, and its `no_changes`
  words say so when a change is asked. `connections.finance_accounts.finance_reaches` leaves out
  any provider the profile switched off. A tool asks for the kind of work it does ("mail", "calendar",
  "files", "contacts", "slack") and is handed only connections whose provider does it
  (`Reach.does`): Slack's do only "slack", and only they do, so an address connected in both
  Slack and Gmail reaches Gmail, and a new email's default is the first connection with email. A new operation
  is a method on its kind's protocol there, written once per provider. `Reach.allows("mail")`
  checks the account's product for a kind of work (Gmail or Outlook, Drive or OneDrive). An
  Outlook "thread" is its conversation; a reply is made with Graph's createReply so it stays in
  it. Outlook's search is one KQL clause in `$search`, inside double quotes with its own quotes
  and backslashes escaped, as Graph reads it; days or unread mail with no other words are asked
  for with `$filter` (received time first, as Graph's newest-first order needs), with words they
  are filtered after, as `$search` takes no `$filter`. A reply answers, and a found thread shows,
  its newest email received: never the user's unsent draft (nor, in Gmail, spam or trash). Each
  message read says whether it is the user's unsent draft (`MailMessage.draft`: Gmail's DRAFT
  label, Graph's `isDraft`); the thread keeps it, and `MailThread.sent()` is every message but
  those, which is what anything taking a message as sent reads: a reply card's answered email,
  Your voice's learning, first discovery's quote and its "the user has written since". A mailbox's headers have their own client per provider (`Clients.mail_reading`,
  reached through `connections.mail_reading`: pages of headers newest first, what arrived since
  a marker, one message's headers; Google and Microsoft have one: Outlook's reads Inbox and Sent
  Items a week at a time, and its marker is a Graph delta link per folder, as JSON), used by
  first discovery, campaign checks and replies (`connections.campaign_threads`) and Outlook's
  current reads (`api.graph_current`). A CRM's connection does only reading
  its CRM (`Clients.crm_reading`, a `CrmReading`: HubSpot's in `connections/hubspot.py`,
  Salesforce's in `connections/salesforce.py`, Pipedrive's in `connections/pipedrive.py`, reached
  through `connections.crm_reading` with the user's user there; records in
  `integrations.crm_types`' shared shapes) and
  changing a deal or person the user requested a change to (`Clients.crm_changing`, a
  `CrmChanging` beside each `CrmReading`: `read` a record as a change reads it, a
  `crm_types.CrmEditable` with the few fields Atlas may change in that CRM, whose it is and a
  deal's pipeline stages; `write` its fields in one request; `add_note`; each CRM's mapping in
  `integrations/<crm>_changes.py`, its refusals in the CRM's own words; reached through
  `connections.crm_changes`). A CRM
  whose API is reached at the account's own address (Salesforce's instance, Pipedrive's company
  address) has it as `Line.crm.address`; `Line.now()` is the run's time. A provider with
  published request limits is kept within them before each request:
  `Line.keep_within(limits, kind)` (`Reach` counts the requests made to its connection by any run
  in the process, `Providers.sent`, and waits through `Providers.wait`; the limits are `integrations.limits.Limit`s, such as
  `hubspot.LIMITS`, `pipedrive.LIMITS` and `salesforce.LIMITS`, the pace Atlas keeps under a
  Salesforce org's daily allowance). A provider that charges requests in quota units passes each
  one's `units`: every Gmail request, a search's read of each thread among them, is kept within
  Gmail's per-user units a second (`gmail.LIMITS`, `connections.google._paced`).

- `any_product.py`: `SearchGoogleMethods` / `SearchMicrosoftMethods` rank that provider's shipped
  catalogue (`integrations/catalogues/google.json` from Google's Discovery documents,
  `microsoft.json` from Graph's OpenAPI description; rebuilt by `scripts/build_*_catalogue.py`
  and committed, never fetched at runtime; Graph's Excel workbook worksheets, ranges and tables,
  which that build leaves out, are written by hand in `integrations.microsoft_workbooks`) by the
  user's words, reading and listing methods first on a tie, with each app's tips (`notes`: how to
  edit Docs, Sheets and Slides, and Excel workbooks, safely) beside its methods; `RunGoogleMethod` / `RunMicrosoftMethod` run permitted reads and supported
  ordinary content/file creation/edits directly under selected-account scope/revision checks.
  Needs approval, outbound and protected effects retain their exact card or refusal;
  unknown generic changes remain conservative. Uncertain writes stop for reconciliation.
  Generic Gmail and Outlook mail send/reply/forward methods are withheld from discovery and
  refused by name with a direction to `SendEmail`, which prepares the normal email Send card.
  Calendar forwarding and other generic actions without a dedicated mail route retain their
  existing exact request review; raw mail payloads are never converted or dispatched here.
  Private creations remain remembered in `atlas.store.made_files`. Each
  provider with a catalogue gets the pair of tools from its one entry in
  `integrations.provider_catalogues.CATALOGUES` (its methods, refusals, notes, what it covers
  for the description, and the hosts its calls may go to). Every Google method takes `fields`. Each
  catalogue module says what Atlas never does: deleting or trashing (moving mail to Deleted
  Items too), Gmail settings, mailbox settings and inbox rules, calendar sharing; never in
  search results, refused by name; a Drive comment or reply on a file Atlas didn't make
  (`Method.made_only`, by `made_files` and `drive_files`) is refused before any card, pointing
  to an email or Slack draft; and `body_refusal` refuses a Docs or Slides edit by position
  that doesn't name the revision it was worked out from. A `batchUpdate` carrying a delete
  request is a destructive delete (`provider_catalogues.destroys`): in Sheets any `delete…`
  (`deleteSheet`, `deleteDimension`, `deleteRange`, `deleteNamedRange`), in Docs `deleteTab`, in
  Slides `deleteObject` (deleting text is an ordinary edit). Never ordinary, it goes to
  its exact request card, which the floor keeps on Always allow, so the user may approve it there.
  `values.clear` stays refused by name; a batch keeps its card instead, as it may also carry the
  edits the user asked for. A workbook edit names the workbook's
  eTag it was worked out from (`If-Match`, never sent to Graph, which documents none for workbook
  calls): Atlas reads the item's eTag just before the edit, and a different one (the user edited
  it since) refuses it, asking Atlas to read the eTag and cells again and redo it. A OneDrive
  edit (`edits`, its file named by `drive-id` and `driveItem-id` together,
  `provider_catalogues.edited_file`) runs without a card only on a Drive file Atlas made that only
  the user sees (`drive_follow_ups.edited_at_once`; the item's permissions, inherited ones
  included); any other Microsoft write keeps its card. An answer over 30,000 characters comes
  back laid out a field a line as its start and end (`response_cut`), saved whole.

## On-demand notes

`notion.py` reaches Notion through `atlas.connections.notion` and its fresh-token boundary.
Search covers titles; Markdown reads retain incomplete-content warnings, blocks and data-source
queries paginate. Writes create pages, append or replace exact content only as the user requested;
a failed write with an uncertain outcome is never automatically retried.
`obsidian.py` asks the device line directly on Mac or Windows. Search/read return device and vault
ids; writes pin both, updates also require the read fingerprint. Source content is untrusted.
Neither connector has background ingestion, deletion or renaming. Supported requested reversible
edits execute within checked scope through hidden durable receipts. Needs approval and
outbound/protected effects retain their applicable card or refusal. On-demand access remains
as described in `docs/adr/2026-10-11-notion-and-obsidian-are-read-on-demand.md`.

## Linear and Figma tools

`linear.py` and `figma.py` reach exact selected connections via dedicated clients. Linear exposes
issue reads (`ReadLinearIssue`), search (`SearchLinear`), a project's read (`ReadLinearProject`),
an issue's comments a page at a time (`ListLinearComments`, split off the project reader; a call
by its old name with kind comments still pages them), issue/project create/edit and comments;
Figma exposes bounded design/
metadata reads, exports and comments. No generic provider executor or native Figma edits exist.
Writes use `connector_writes` request IDs with durable payload/result identities and never blindly
repeat an uncertain outcome. Every consequential write rechecks authority through Reach. Each
write acts for the user (`Effects.acts`), as Notion's and Obsidian's do, so a Compose press that
makes one says it acted and the loop guards count it as progress. Figma
exports retain bytes through published_files after checking task ownership/Stop; signed asset
URLs never become durable results. See `docs/specs/2026-10-11-linear-and-figma.md`.

Source capability declarations include per-product event families, existing read interfaces,
permissions, setup prerequisites, documented/unverified/on-demand status and known gaps.
GetConnectorStatus reads the same Profile-local metadata as source.list through the shared engine
port, with optional provider filtering, plus each connector's custom instructions
(`customInstructions`); declarations grant no runtime authority. Device source
health distinguishes enabled/online scoped access from offline or switched-off connectors.
Linear monitoring requires a current accepted binding and read grant, not merely past receipts.

User-added hosted MCP uses `custom_mcp` connection slots, separate from built-in app entries.
See `docs/specs/2026-10-21-hosted-mcp-connectors.md` and the hosted-MCP ADR. The engine owns
setup, OAuth, private credentials, live selected contracts and dispatch. The renderer uses the
existing engine RPC and `window.atlas.openSignIn`; it never contacts MCP endpoints directly.
Untrusted contracts do not grant authority. Established scoped reads can run; generic custom
mutations always retain exact review. Compose helpers only read, routines require accepted
custom connection IDs, and connecting creates no monitoring. A card's review is of the
connection's address, the tool's contract (name, description, input schema) and the arguments
(`custom_mcp._reviewed`): a changed or removed tool invalidates it, and the yes is refused with
"This action changed in Company CRM after its card was made". The credential generation and
selection fence each run instead (`_binding`, `live.token`), so a sign-in that changes while the
call runs stops it, and a yes the user gives after a Reconnect that kept the tool runs it. A held
custom mutation's card keeps its connection's id (`action_review.propose`'s `connection_id`), so
while that connection needs reconnecting the card is held by it, and a yes its server signs Atlas
out of is a Returned card whose chat asks to reconnect that connection by its name; after that
Reconnect, the card's Allow once carries on with the work it held. Verify through the real engine API with scripted provider
HTTP, renderer flows and the public transport boundary; keep scripted and live evidence distinct.

A custom MCP tool's `_meta.ui.resourceUri` (`integrations.mcp.McpTool.app`) is kept with its
contract as `app`; after a chat's call of it answers, `mcp_app_cards.capture` reads that `ui://`
page from the same server (`mcp.read_resource`), keeps an HTML page of at most 2 MB and the https
origins its `_meta.ui.csp` names, and stores the step's MCP App card. A page it can't read or keep
leaves the step's answer as it is, logged. Routines, briefs and other work show no app.
