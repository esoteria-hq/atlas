# Connectors and the apps table

The API connectors, the hosted catalog, native sales connections and sales-only access, Notion and Obsidian, the native connector entries, the apps table and every entry's fields, connection upgrades, Linear and Figma, public research and hosted MCP connections. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

Nine additional API connectors use verified selected-account transports and individual internal
usage guides. Messaging callbacks retain signed evidence behind opaque connection routes;
Books changes stay on Finance cards. Guides remain model-directed and hidden in the UI.
See `docs/specs/2026-10-26-nine-api-connectors.md` for supported operations and setup.

The four API connectors (Zoho CRM, Zoho Desk, Firecrawl and Mailgun) reuse shared selected-account
execution and internal model-directed guides. Regional identity is verified at setup and bound
to trusted transports; Mailgun forms are multipart. See
`docs/specs/2026-10-26-four-api-connectors.md` for scopes, setup and limitations.

The additional hosted catalog reuses independent selected MCP connection slots. Preset identity
is persisted, all new entries start off, and deployment switches are enforced for manual setup,
pending completion, discovery and execution. The internal category skill packages hold individual
service references for model-directed loading. See `docs/specs/2026-10-26-hosted-mcp-catalog.md`.

Native sales connections also implement the shared app-action client through
`connections.sales_actions`. Complete public REST catalogues and live Apollo MCP tools are
described in `docs/specs/2026-10-16-connected-sales-api-capabilities.md`; connection setup and
granted permissions stay native. New effects require exact review; Salesforce has fixed CRM
URI templates rather than a generic write gateway.

Sales-only access is enforced by `sales_policy` in discovery and dispatch, including nested
Salesforce/HubSpot arguments. Owner/team reads, sales drafts/tasks and membership removal are
allowed; administration, purchasing, credentials, schema writes and permanent deletion remain
excluded after exact review. OAuth configuration is in the provider modules; expanded grants
require registered-app setup and reconnect. See
`docs/adr/2026-10-16-sales-access-excludes-administration-and-purchases.md`.

- Notion and Obsidian are read only on demand (`docs/specs/2026-10-11-notion-and-obsidian.md`).
  No Rolodex reading, Your voice job or webhook subscribes to either. Notion's authorization identity
  shares `atlas.workspace.Workspace` with Slack; tokens with no expiry refresh after a refusal.
  On-demand long results use the existing session saved-results retention, never a corpus index.

- The native connectors (`atlas/native_connectors.py`, `.scratch/connector-entries/spec.md`) are
  Atlas's own, one `NativeConnector` each, data in a leaf every layer reads (import-linter;
  `docs/adr/2026-11-05-a-native-connector-is-one-entry-every-layer-reads.md`): its id, the name the
  user knows it by, its tile, how it connects, the key file's names for Esoteria's client, its
  finance switch and admin link, the steps for registering the user's own app with the vendor
  where Esoteria's client isn't set up (`OwnAppSteps`, each vendor's in `atlas/own_app_steps.py`,
  `docs/guides/api/connections.md`, The user's own app), the key file's names for Esoteria's built-in desktop app and how
  its return comes back (`BuiltInApp`: a `Loopback` host for Google's and Microsoft's, with the
  one port it is registered at for Linear's, Esoteria's https page to `ReturnThrough` for Slack's), and `SHELVES`, the Connectors page's shelves in order, which
  orders every list of connectors (`in_page_order`): the page's tiles, and the sign-ins Settings
  and onboarding offer (`Providers.names()`). The store's `PROVIDER_NAMES` (the natives', then
  the apps'), the tiles and lines, `FINANCE_SWITCHES` and the providers set up from the key file come from them; each layer's own
  behaviour for one (its sign-in in `integrations.providers`, its clients in `connections.reach`)
  is checked against them as it loads (`check_against`). A finance app's integration is named
  once, in `integrations/finance_apps.py`, which its clients (`connections.finance.clients`), an
  MCP one's sign-in and Custom MCP's switched-off refusal read.

- The apps table (`atlas/apps.py`, `.scratch/more-apps/spec.md`) is data and imports nothing of
  Atlas but its own parts, so the providers, the connectors, the tools and the store's
  `PROVIDER_NAMES` all read it: what an entry holds is `atlas/apps_entry.py`, the entries live by
  shelf in `apps_crm.py`, `apps_find_people.py` (its finders reached through their own APIs in
  `apps_find_people_api.py`, after those reached through their MCP servers), `apps_research.py`,
  `apps_outreach.py`, `apps_automation.py`, and, for the 13 reached through their vendors' own
  MCP servers (`.scratch/vendor-mcp-apps/spec.md`), `apps_mail_and_calendar.py`, `apps_docs.py`
  and `apps_projects.py` (Intercom joins `apps_crm.py`; a new app joins its shelf's), and `APPS` is
  the one table they make, with its lookups. GitHub's entry (`atlas/github_sheet.py`: its MCP
  server, `McpRoute.headers` for its toolsets, `only_listed`, `seen_by_others`) is not in the
  table: it rides the native GitHub connection, beside the native sales apps. One entry per CRM, prospecting, scheduling, document or project app beyond Atlas's own connectors (shelf, MCP or API route, how
  the user connects it, tile words, key help, the read testing a pasted key (`KeyCheck`) and
  settings, switched off and why, the who-is-signed-in read, and the sheet: never, the words
  whose actions it never offers whatever they are called (`never_words`: Lusha's webhooks,
  Smartlead's warm-up), free
  reads, free changes, credit actions (credits per item, the
  argument holding the items (a dot path into an object argument, Icypeas's `pagination.size`),
  how many items a charge covers, whether it charges only on a
  result, the arguments that make an item costlier and what it costs then (a dot path into an
  object argument, Explorium's `filters.business_intent_topics`), or what each item costs by what
  it asks for (`asked_for`, an `AskedFor`: the list in each item and each thing's price,
  FullEnrich's contacts by their `enrich_fields`), or the cost in the
  app's words where no one figure says it, and the balance read of the credits it spends where
  they aren't the app's), launch actions (the argument naming the campaign,
  those holding the people it adds, what the app calls what it launches, and for one adding
  people the free read of the campaign's status, `CampaignStatus`: its action, the argument it
  takes the campaign by, where its answer holds the status and the statuses that send nothing,
  Smartlead's draft, paused, stopped and archived), the balance read (where
  its answer holds the credits left, or the allowance and what was used; or, for an app with no
  free read, `BalanceInAnswers`, where each of its answers holds them, Coresignal's header), caps (an action's argument holding how many results it returns, or a dot path into
  one, and the most) and the argument its actions that spend credits take saying the user agreed
  to spend (`confirms_spending`: SignalHire's `spend_credits_confirmed`, never passed on from a
  call Atlas makes, set only by the durable credit receipt executor after scoped authorization
  or the applicable cost-card Approve), and the arguments Atlas never sends to any of its actions
  (`never_arguments`: Gamma's `sharingOptions`, which email a deck to whoever they name), and
  whether its terms ask that background reads be the user's choice (`reached_when_asked`:
  Canva's), which
  `atlas.tools.app_rules` reads for
  the apps' shared pair of tools and their cost and launch cards). Look an app up
  with `app_named`, which reads the table as it is at the call. An app at the user's own address
  (n8n, ActiveCampaign: `connects_by="address_then_sign_in"`) asks that address in its one setting
  asked before its sign-in (`address_asked`), and its MCP route's address is the path its server
  is at there, or empty where the user gives the server's whole address. An app reached through its
  own API (`ApiRoute`: Copper, Tomba, Nutshell, Icypeas, FullEnrich, ZeroBounce, Coresignal,
  Smartlead) names its base
  and the only hosts a call may go to, how the user signs in there (`EsoteriasApp`: the vendor's pages, scopes
  and the key file's names for the client Esoteria registers, Copper's; `RegistersItself`: the
  vendor's authorization server and scopes, where each profile registers itself, Tomba's;
  `signs_in_through_api`) or none for an app the user connects with a key (`connects_with_key`),
  how a call carries the user's token or key (`auth`: `bearer`, FullEnrich's key too;
  `authorization`, the key as the whole header, Icypeas's; `apikey`, Coresignal's; `api_key`, the
  key as the `api_key` query parameter, Smartlead's and ZeroBounce's, which `api_apps` takes out
  of every line httpx logs, or in the JSON body of a method whose catalogue entry says
  `key_in_body`, ZeroBounce's batch check; `basic`, with the
  user's login from the setting `login` names, Nutshell's `email`), the headers every call sends,
  the answer headers passed on as
  fields (`answer_headers`, Coresignal's credits left and next page) and the answer's fields never
  passed on (`withheld`: Smartlead's mailbox passwords and tokens); its catalogue is
  `atlas/integrations/catalogues/<app id>.json` (a method may name body fields it always sends,
  `sends`: Smartlead's start, pause and stop are one path), which `tests/test_apps.py` checks
  holds every action its entry names, a launch's status read among them, and never runs a delete. An app
  taking a key says where to find it (`key_help`) and names a free read that tests it
  (`key_check`: its action, arguments and the answer's fields telling accounts apart, Nutshell's
  instance, and the field an app makes negative for a key it doesn't know, answering as though
  it took it, `refused_when_negative`: ZeroBounce's `Credits` of -1), which the table test
  checks, with the login a Basic key travels with asked beside the key. An app taking a key may be reached through its MCP server instead (`McpRoute` with
  `connects_by="key"`: SignalHire's), its key the bearer there, tested by a free tool and its
  tools listed and called as any MCP app's. An app switched off is never
  offered, connected or reached; `switched_off(id)` gives the words refusing it (how to switch one
  on: `docs/guides/api/connections.md`, Switched-off apps). The connections table already
  admits all 29 apps of the spec (`202610120100_connections_take_more_apps.sql`, every earlier
  provider and column kept), and the 13 of the vendor MCP spec
  (`202610151300_connections_take_vendor_mcp_apps.sql`, every earlier provider and column, the
  admin link's `connected_by` among them, kept), so an app of either spec needs no migration.
  An app whose MCP server registers no clients and reads no descriptions (Asana's), or only the
  clients it trusts (Dropbox's), names the key file's names for the client Esoteria registers with
  the vendor (`McpRoute.client`): until the key file holds both, its tile is unavailable; its
  sign-in uses that client, never registering, and sends the secret from the key file with each
  token and revocation request, never keeping it in the profile (`mcp_sign_in.McpServer.client`).
  An entry may ask its consent page more than OAuth's own (`McpRoute.consent_asks`: Dropbox's
  `token_access_type=offline`, without which it gives no refresh token), and sign out by the
  access token as bearer with no form where its revocation endpoint takes that
  (`McpRoute.revokes_by_bearer`: Dropbox's RPC; the token is refreshed first when it has run
  out).

- Connection upgrades preserve workspace and CRM metadata in either feature’s arrival order.
  Two new migrations snapshot accounts before the immutable Notion rebuild and restore them
  afterward; all three run as one declared atomic batch, so a failure exposes no placeholders
  and records no applied names. Legacy partial upgrades resume from their existing snapshot.
  Other connections see the pre-upgrade or completed schema, never placeholders. Decision:
  `docs/adr/2026-10-11-provider-rebuilds-preserve-every-provider.md`.

## Linear and Figma

Linear, GitHub, Figma, Pipedrive and Notion connect by a sign-in or a key the user pastes; how a
vendor takes its key is data on its entry (`NativeConnector.pasted_key`), and requests take their
headers from the connection (`Line.presents`), so an integration's request functions take the
headers (`auth`) rather than a token (`docs/guides/api/connections.md`, Pasted keys).

Linear GraphQL and Figma REST are on-demand providers, with leaf transports under integrations,
connection clients and explicit tools; neither is in a Rolodex reading's toolset. Durable write intents
reconcile uncertain Linear mutations; Figma comment ambiguity refuses a repeat. Native MCP
authoring is unavailable pending Atlas client approval. API startup recovers durable signed
Linear event receipts under accepted routine revisions, including event-only routines. Setup:
`docs/specs/2026-10-11-linear-and-figma.md`. Linear's words are never the user's, as GitHub's
aren't: a routine's run a receipt started (occurrence `linear:<receipt>`) and an ambient Wake-up
(`linear.issue`, in `OUTSIDE_MESSAGES`) have each routine change held on its Allow or Deny card.

## Public research

Public research adapters use integrations.research_http for bounded, guarded fixed-host reads. New paid requests reserve provider units and dollars through store.research_charges; YouTube reserves stable project quota through store.youtube_quota. Feed fetching runs only on cloud_computer, through the typed /feeds/read operation. See docs/specs/2026-10-11-public-research-connections.md.

## Hosted MCP connections

User-added hosted MCP uses `custom_mcp` connection slots, separate from built-in app entries.
See `docs/specs/2026-10-21-hosted-mcp-connectors.md` and the hosted-MCP ADR. The engine owns
setup, OAuth, private credentials, live selected contracts and dispatch. The renderer uses the
existing engine RPC and `window.atlas.openSignIn`; it never contacts MCP endpoints directly.
Untrusted contracts do not grant authority. Established scoped reads can run; generic custom
mutations always retain exact review. Compose helpers only read, routines require accepted
custom connection IDs, and connecting creates no monitoring or automatic round products. The source catalogue explicitly
describes custom MCP as on demand. Credential generations and tool
revisions invalidate stale reviews. Verify through the real engine API with scripted provider
HTTP, renderer flows and the public transport boundary; keep scripted and live evidence distinct.

## Connection need words

`store.stuck_needs.need` stays pure; the API supplies the action phrases for a connection's own
Connect card. Held-count selection and exact connection identity are described in
`docs/guides/api/source-observation.md`.
