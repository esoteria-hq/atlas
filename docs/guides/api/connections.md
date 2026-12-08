# Connections and Connectors

Signing in and keys (`connection.start` and its siblings), the Connectors page, switched-off apps, API connectors, hosted MCP (presets, user-added connections, MCP App cards), GitHub repositories, Notion and Obsidian, Linear and Figma, and public research. Moved from `atlas/api/AGENTS.md`.

Nine additional API connectors use verified selected-account transports and individual internal
usage guides. Messaging callbacks retain signed evidence behind opaque connection routes;
Books changes stay on Finance cards. Guides remain model-directed and hidden in the UI.
See `docs/specs/2026-10-26-nine-api-connectors.md` for supported operations and setup.

The four API connectors (Zoho CRM, Zoho Desk, Firecrawl and Mailgun) reuse shared selected-account
execution and internal model-directed guides. Regional identity is verified at setup and bound
to trusted transports; Mailgun forms are multipart. See
`docs/specs/2026-10-26-four-api-connectors.md` for scopes, setup and limitations.

`mcp.catalog` lists shipped hosted presets, including switched-off entries, each with its
`business` category (`work_areas.hosted_category`): Connectors files the app under it and its
cards take that category's area, from the one table. `mcp.start` binds the
optional preset identity to the engine-owned URL/authentication, and `mcp.list` returns that
identity with each account. New presets start off, but one whose catalog row says `starts_on`
(Granola alone, `docs/adr/2026-11-09-granola-starts-on.md`) is on until `hosted_mcp: disabled:`
names it; setup completion and dispatch recheck the deployment switch. See
`docs/specs/2026-10-26-hosted-mcp-catalog.md`. A row's `meeting_notes` names the tools listing the
meetings the user has notes of there, first choice first, with their arguments (Granola's
`search_meetings` for the days, else `list_meetings`), which brief delivery asks to write up a
meeting Atlas didn't record (`api.meeting_notes`, `brief_delivery._Notes`).

- Connections (`connection.start`, `connection.list`, `connection.remove`): `sign_ins.py` holds
  each sign-in this process started (provider, PKCE verifier) under its state, good once for 10
  minutes, and its `/oauth/callback` exchanges the code, reads whose account it is and stores
  the connection (`atlas.store.connections`: one row per provider and account key, the address,
  or for Slack and Notion the workspace and member, so the same email in two workspaces is two
  connections, or for a CRM the CRM account and the user's user there, `atlas.crm_account`) and
  its tokens (`atlas.integrations.tokens`, never the database); the connection's own Rolodex
  first fill starts on the readings' next tick (`rolodex_reading.py`), and again when it is
  connected again. The state names
  the profile (`create_app(profile=)`, from `atlas serve --profile`, which the server's unit
  sets), so the gateway can forward the return. The return address is where the user's computer
  reached the engine: Caddy's `X-Forwarded-Host` and `-Proto` behind the gateway
  (`sign_in_return.public_url`, which the gateway's client description reads too, so the two
  agree in every profile), the socket's own address in development. Apollo signs in the MCP way (`atlas.integrations.mcp_sign_in`,
  `docs/adr/2026-10-10-campaign-tools-through-their-apis-apollo-through-its-mcp.md`): Esoteria
  holds no Apollo client, so `connection.start` first registers the profile with Apollo's sign-in
  server (the MCP server's protected-resource metadata, the authorization server's, then dynamic
  registration as a public client with the return address and only the scopes Atlas's Apollo
  tools need) unless the profile has a registration for that return address, kept in
  `credentials/apollo-registration.json` across restarts; each connection's tokens name the
  client they were issued to. Apollo refusing or not answering then refuses `connection.start`
  (`CantStart`: internal error, in plain words). Who signed in is read through Apollo's MCP
  profile tool, and its account key is the Apollo team and user. Every app of the apps table
  (`atlas.apps`) that signs in through its MCP server (Attio, Close,
  folk, Streak, Day.ai, Affinity, ActiveCampaign, Hunter, Prospeo, RocketReach, Anymail Finder,
  Findymail, Lusha, LeadMagic, Dropcontact, Bouncer, TheirStack, Store Leads, Explorium, n8n,
  Calendly, Dropbox, Gamma, Canva, Miro, Atlassian, Asana, monday.com,
  ClickUp, Todoist and Airtable, with Intercom and Fireflies switched off)
  signs in the same way with no code of its own (`atlas.integrations.mcp_apps`): its
  entry's MCP
  address and scopes (Close's `mcp.write_destructive`, the only level with its updates; folk's
  and LeadMagic's `offline_access`, without which their servers give no refresh token), the
  issuer its sign-in server's metadata names when that isn't the server asked
  (`McpRoute.issuer_named`: Prospeo's, served at mcp.prospeo.io, names prod.prospeo.io; an empty
  path is the same as `/`, as Dropcontact's names `https://mcp.dropcontact.com/`; any other
  mismatch is refused),
  whether it gives a refresh token (`McpRoute.refreshes`: Anymail Finder's grants only codes, so
  Atlas registers for codes alone, keeps a sign-in without one, and marks it to reconnect, sending
  nothing, once its access runs out or is refused; revoking such a sign-in names its access
  token), its registration in
  `credentials/<app>-registration.json` (with the secret a server gives the profile's client
  though Atlas asked to be public, Day.ai's, sent as `client_secret` with every token and
  revocation request), and every consent and
  token request naming the resource the server's protected-resource metadata names when that is
  the address or a part of it (Hunter names its host, `https://mcp.hunter.io`; an empty path is
  the same as `/`, as Calendly's server at its host names itself with a closing slash), else the
  address
  (Explorium's server serves no such metadata, so its sign-in server is its own host), kept
  with the registration; an authorization server with a path (Streak's is its MCP address)
  has its metadata at the well-known address with that path after it (RFC 8414). A sign-in server
  that offers no registration but reads a client's description (a client ID metadata document,
  `client_id_metadata_document_supported`: Affinity's login.affinity.co) registers nothing: the
  profile's client there is the address of Esoteria's client description,
  `<public address>/oauth/client.json` (`atlas.client_description`), which the gateway serves
  naming `<public address>/oauth/callback`, the return address every profile on that server
  names, kept in the registration file as a registered client is and named by every consent,
  token and refresh request; a server that offers registration still registers the profile, even
  where it reads descriptions too (TheirStack's). A server that does neither (Asana's) is signed
  in to as the client Esoteria registers with the vendor (`McpRoute.client`, from the key file;
  the app is unavailable until the key file holds it), its secret sent with every token and
  revocation request and never kept in the profile. An address may carry a query its server
  needs (Atlassian's `?tools=all`, which lists every tool by name), kept on every MCP call and
  left out of discovery and the resource. An engine reached without the gateway (an http
  return address, in development) has no description, so such an app refuses `connection.start`
  (`no_client_description`) before its page opens. An app at the user's own address (n8n, on the
  Automation shelf; ActiveCampaign, switched off; `connects_by="address_then_sign_in"`,
  `docs/adr/2026-10-12-the-sign-in-page-of-an-app-at-the-reps-address-opens-at-its-host.md`) asks
  that address first: `connection.start {provider, settings: {address}}` (its connector's one
  setting asked `before_sign_in`; any other provider given settings, or the address missing, is
  refused as invalid params, `sign_ins.Refused`). The address is kept https (added when the user
  typed none), without a closing slash or, pasted whole, the path the app's MCP server is at
  (`mcp_apps.own_address`), and refused in the user's words, nothing sent, unless it is https on a
  public host with no name, password, `?` or `#` (`atlas.integrations.public_address`:
  never `localhost`, a one-label name or a private, loopback, link-local, shared or reserved
  address). Its MCP server is the address plus its entry's path (n8n's `/mcp-server/http`;
  ActiveCampaign's address is its server's whole, as its Settings, Developer page shows it), and
  every request the app's HTTP client makes, to the address or to whatever its sign-in metadata
  names, goes through `PublicOnly`, which looks each name up and refuses it (`NotPublic`, refused
  at `connection.start` in the same words) when any address it answers isn't public. Its
  registration is kept per app and address (`credentials/<app>-<digest>-registration.json`), its
  tokens carry the address (`Tokens.api_domain`) so refreshing and signing out go back there, and
  `connection.start`'s answer names the host its page is on (`sign_in_host`, null for every other
  provider; refused when that host isn't public) for the desktop to open. The connection keeps the
  address as its setting, which every call reads (`Line.settings`) and `connection.update` never
  changes; the address joins its account key, so each instance is a connection of its own, shown
  as its host. Who signed in is
  read through the tool its entry names
  (`WhoSignedIn`: Hunter's `Get-Account-Details`, folk's `folk_get_current_user`), the account key
  joined from the fields it names (Hunter's team and email, folk's workspace user id) and the
  address from its email; an app with no such read (Attio, whose `whoami` answers in TOON; Close,
  whose `org_info` answer isn't published; Streak, which publishes no tools; Day.ai and Affinity,
  whose `whoami` and `get_current_user` answers aren't published; the finders and
  research apps but Hunter, whose account reads' answers aren't published, or hold the raw API
  key, as RocketReach's does) keeps one
  connection, keyed by the empty string, that signing in again replaces, shown as "Your Hunter
  account". An app of the apps table that signs in through its own API (`apps.signs_in_through_api`)
  is a provider made from its entry too (`atlas.integrations.api_sign_ins`, who signed in read
  through its API by `atlas.integrations.api_apps`): Copper through the app Esoteria registers
  with Copper by emailing its partners (`EsoteriasApp`: `https://app.copper.com/oauth/authorize`
  with `developer/v1/all` and no PKCE, the code exchanged at `https://app.copper.com/oauth/token`
  with the client's secret in the form, a token that never runs out and no refresh token, so a
  refused one marks the connection to reconnect, no sign-out Copper publishes; its client from
  the key file's `ATLAS_COPPER_CLIENT_ID` and `ATLAS_COPPER_CLIENT_SECRET`, without which it isn't
  set up and its tile is unavailable; who signed in from `GET /users/me`, keyed by Copper's user
  id). Copper sends the user's browser back with a POST, which the gateway sends on as the GET
  every return is
  (`docs/adr/2026-10-12-a-sign-in-return-posted-back-is-sent-on-as-a-get.md`). Tomba registers
  itself the MCP way (`RegistersItself`, `mcp_sign_in` with `resource_by_default` off: its API
  names no protected resource, so no consent or token request names one) at
  `https://api.tomba.io`, asking every scope but `account`; its 15-minute tokens refresh, its
  registration is kept as an MCP app's is, signing out revokes the refresh token, and who signed
  in comes from `GET /me`, keyed by Tomba's user id.
  A finance provider reached
  through its MCP server (Ramp, Brex, Mercury, Expensify, Navan; `atlas.integrations.finance_mcp.FinanceMcp`,
  one `sign_in_definitions.finance_mcp` entry in the providers list) signs in the same way, asking for the scopes its
  catalogue's actions need (Mercury's `read` alone), and who signed in is the provider's own: Brex's
  `me` read, keyed by the user's id; Mercury's organization (`getOrganization`, keyed by its id,
  named by its legal name, no address); Expensify, which says nothing of who signed in, is the
  profile's one connection, "Your account"; Navan's OpenID Connect userinfo, keyed by its `sub`; Ramp's `me` read
  (`ramp_get_simplified_user_detail`'s first user), keyed by the user's id. Ramp registers only a
  return address it has allowlisted (the gateway's `/oauth/callback`, on Esoteria's form to Ramp),
  so it ships switched off; a return address it hasn't is refused at `connection.start`. Stripe
  (`atlas.integrations.stripe`, reached through its REST API, `finance_api.FinanceApi`) is one
  provider connected either way: an admin installs Esoteria's Stripe App (Stripe Apps OAuth at
  marketplace.stripe.com, no PKCE or scopes, the code exchanged at `/v1/oauth/token` with
  Esoteria's secret key by HTTP Basic, hour-long access refreshed with a refresh token Stripe
  renews every time, no revoke: an admin uninstalls the app in Stripe), offered only when the key
  file holds `ATLAS_STRIPE_CLIENT_ID` and `ATLAS_STRIPE_SECRET_KEY`, or anyone pastes a restricted
  key (below); either way the connection is the account `GET /v1/account` names, keyed by its
  `acct_` id, so the app and a key on one account are one connection. `Providers.signs_in(name)`
  says whether a provider's sign-in works on this server (`connection.start` refuses Stripe
  without the app as not set up); `Providers.token` hands out a Stripe connection's key when it
  holds one, else its refreshed access token. QuickBooks (`atlas.integrations.quickbooks`, a
  `FinanceApi` too) signs in with Esoteria's Intuit app (`ATLAS_QUICKBOOKS_CLIENT_ID`,
  `ATLAS_QUICKBOOKS_CLIENT_SECRET`; not offered without them): Intuit's OAuth at
  appcenter.intuit.com, no PKCE, scopes `com.intuit.quickbooks.accounting openid email profile`
  (never QuickBooks Payments'), the code exchanged by HTTP Basic, hour-long access refreshed with a
  refresh token Intuit renews, revoked at Intuit on remove. Its return carries the company's
  `realmId` beside the code, which `GET /oauth/callback` takes and `SignIns.finish` keeps with the
  tokens (`Tokens.company`) for the account lookup: who signed in is OpenID's userinfo, keyed by
  the company and the user's `sub`, and the company (its `CompanyInfo` name, and its API address,
  production's or the sandbox's when config.yaml's `finance.quickbooks.sandbox` is on) is the
  connection's `crm`, as a CRM's account is. Xero (`atlas.integrations.xero`, a `FinanceApi`)
  signs in with Esoteria's Xero app (`ATLAS_XERO_CLIENT_ID`, `ATLAS_XERO_CLIENT_SECRET`; not
  offered without them) by any user with access to an organisation (no admin link): Xero
  Identity's OAuth with PKCE (S256), the code exchanged by HTTP Basic with the verifier, scopes
  `offline_access openid profile email` and the granular accounting ones Atlas's catalogue needs,
  30-minute access refreshed with a refresh token Xero rotates, revoked at Xero on remove (which
  disconnects that sign-in's organisation). The account lookup reads OpenID's userinfo and
  `GET https://api.xero.com/connections`, keeping the organisations this sign-in made (their
  `authEventId`, the access token's `authentication_event_id`): exactly one is the connection's
  `crm` (its tenant id, sent as `xero-tenant-id`, and name), keyed by it and the user's `sub`;
  none or several are refused (`AccountRefused`), several disconnected in Xero, and the user told
  to connect again picking one, since one sign-in's rotating refresh token can't be shared by
  several connections. Link (`atlas.integrations.link`, a `FinanceApi` of two reads: `me`, the
  user and their agent spending limits as money, and `payment_methods_list`) signs in to the user's
  own wallet with Esoteria's confidential Link client (`ATLAS_LINK_CLIENT_ID`,
  `ATLAS_LINK_CLIENT_SECRET` and Esoteria's Stripe publishable key `ATLAS_LINK_PUBLISHABLE_KEY`,
  sent as the page's `key` and the token endpoint's bearer; not offered without all three): OAuth
  with PKCE at login.link.com, scopes `payment_methods.agentic userinfo:read` (a sign-in without
  payments is refused, `AccountRefused`), hour-long access refreshed with a rotating refresh
  token, revoked at Link on remove; who signed in is its `/userinfo`. Its connector says Link
  pays only for customers in the US and Canada. config.yaml's `finance.link.test` makes every
  spend request in Link's test mode. A
  Navan company on single sign-on whose admin hasn't switched MCP on is refused at Navan's page in
  words naming MCP (`navan.needs_admin`): the page and `sign_in_problem` say a Navan admin must
  switch MCP on, quote Navan's words, and give the admin's Integrations page as `admin_link`. The sign-in compares issuers without a trailing slash and keeps a query the authorize
  address already has. `connection.start` for a finance provider the profile switched off
  (`config.finance_switched_on`) is refused (invalid params) before anything is asked.
  `connection.invite` (`admin_links.py`) makes an admin link for a connector whose entry says
  `admin_invite` (Stripe, QuickBooks; the wire's `ConnectorView.admin_invite` is that and this server signing
  in to it): `<public url>/connect/<profile>.<64 hex>`, only its SHA-256 kept
  (`atlas.store.admin_links`), seven days, never logged. `GET /connect/<link>` goes without a
  user token (`auth.py`, and the gateway forwards it to the profile it names): a live link this
  profile made starts a fresh sign-in (`SignIns.start(admin_link=)`, its own 10-minute state)
  and answers 303 to the provider's page; anything else is the expired-link page. Opening a link
  doesn't use it up, so a chat app's preview can't spend it; the first sign-in from it that
  connects does (`use_admin_link`, in one transaction with the connection), and a later one gets
  the expired-link page. That connection records `connected_by`, who signed in as the provider
  reports them (the account's address); a connection the user made has none. `connections.py` lists them for Settings (a Slack connection with
  its `workspace`, a CRM's with its `crm_account`, null for the others; each with the provider's
  own id, which the Mac's Glances match with a page's address) and removes one (what was
  read from it stays in the Rolodex, its CRM links with no connection): signed out at Google or Apollo (by
  its refresh token, so nothing is refreshed), HubSpot (its refresh token deleted), Salesforce
  (its refresh token revoked, every access token with it), Pipedrive (its refresh token revoked,
  as Atlas's own client: `revoke` is given the provider's `OAuthApp`) or Slack (`auth.revoke`
  with the access token, refreshed first when its 12 hours are up: the provider entry's
  `revoke_takes_access_token`) first
  (`Providers.sign_out`), where a refusal, a refresh refused or a provider that can't be reached
  is logged and the connection goes anyway; Microsoft has no revoke a user's token can call, so only the local copy goes.
  A Google connection removed with `forget` (Disconnect's "Delete it") also deletes what Atlas
  read from the account (`store.connection_forget`: the changes it noticed, first discovery's
  threads and quotes, the passages it read, the account's meetings Atlas didn't record, the
  notices Google sent on its routes), in one transaction with the connection, so a removal
  stopped before it keeps the connection to remove again or reconnect as it was. That transaction
  keeps the connection as forgotten (`forgotten_connections`), and each of those tables refuses a
  row for it from then on, so a read under way keeps nothing; the Rolodex,
  memory, chats and cards stay, as Forget everything's to delete. Another provider's `forget` is
  refused. Switch account passes the user's Keep it or Delete it to the old account's removal. A Microsoft sign-in its company's IT must
  approve comes back refused: the page and `connection.list`'s `sign_in_problem` say so with
  the admin-consent link, and the admin's own return is thanked (`_ADMIN_GATES` in
  `sign_ins.py`: each provider's admin refusal, one entry each; Slack never sends a user back
  who asked their admin instead, so Settings says it up front). Each provider Atlas can connect
  is one entry in `atlas.integrations.providers` (its OAuth app, the key file's names for its
  client (none for Apollo, which every server has), its sign-in's consent page and code exchange, refreshing its tokens, its products,
  whose account a sign-in is, signing out): Google and Microsoft sign in and refresh by
  `atlas.integrations.oauth`, Apollo the MCP way (above), Slack its own way (`atlas.integrations.slack`: `user_scope`, no
  PKCE, the secret by HTTP Basic, the token under `authed_user`, a refresh token that works
  once), HubSpot its own (`atlas.integrations.hubspot`: every scope required, no PKCE, the secret
  in the form at `/oauth/v3/token`, 30-minute tokens; who signed in from the token's metadata,
  then the owners API for the user's owner id, kept as the connection's CRM account's user),
  Salesforce its own (`atlas.integrations.salesforce`: PKCE at login.salesforce.com, the secret in
  the form, no expiry in the token answer so a session is taken to last two hours and refreshed
  sooner when refused, a refresh token that never rotates; who signed in, their org and its
  instance from userinfo, then the org's name, which only an org with API access answers: one
  without, or a user without API access, comes back refused with Salesforce's words, "Your
  Salesforce plan doesn't let apps connect. Upload a CSV export instead.", on the page and as
  `connection.list`'s `sign_in_problem`, and nothing is stored, `oauth.AccountRefused`),
  Pipedrive its own (`atlas.integrations.pipedrive`: no PKCE and no scopes in the link, the
  secret by HTTP Basic at oauth.pipedrive.com, hour-long tokens, a refresh token it may rotate;
  every token answer says where the company's API is, `Tokens.api_domain`, where `users/me` says
  who signed in, kept as the connection's CRM account's address and the user's user id), and
  `account` is given the sign-in's whole tokens, so sign-in code never asks which.
  `Providers.token` hands out a connection's access
  token, refreshed the provider's way. `Providers(*set_up)` holds those this server has, each
  under its app's name. They come from `create_app(providers=)`: tests
  pass `tests/fakes/fake_google.py`'s, which records every request,
  `tests/fakes/fake_microsoft.py`'s, `tests/fakes/fake_slack.py`'s,
  `tests/fakes/fake_hubspot.py`'s (its CRM in `tests/fakes/hubspot_crm.py`) and
  `tests/fakes/fake_salesforce.py`'s (its org in `tests/fakes/salesforce_org.py`) and
  `tests/fakes/fake_pipedrive.py`'s (its CRM in `tests/fakes/pipedrive_crm.py`) and
  `tests/fakes/fake_apollo.py`'s (Apollo's sign-in and MCP server); left out, they
  are built from the key file (`GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`,
  `MS_OAUTH_CLIENT_ID`, `MS_OAUTH_CLIENT_SECRET`, `SLACK_OAUTH_CLIENT_ID`,
  `SLACK_OAUTH_CLIENT_SECRET`, `NOTION_OAUTH_CLIENT_ID`, `NOTION_OAUTH_CLIENT_SECRET`, `ATLAS_HUBSPOT_CLIENT_ID`, `ATLAS_HUBSPOT_CLIENT_SECRET`,
  `ATLAS_SALESFORCE_CLIENT_ID`, `ATLAS_SALESFORCE_CLIENT_SECRET`, `ATLAS_PIPEDRIVE_CLIENT_ID`,
  `ATLAS_PIPEDRIVE_CLIENT_SECRET`, `ATLAS_STRIPE_CLIENT_ID`, `ATLAS_STRIPE_SECRET_KEY`,
  `ATLAS_QUICKBOOKS_CLIENT_ID`, `ATLAS_QUICKBOOKS_CLIENT_SECRET`, `ATLAS_XERO_CLIENT_ID`,
  `ATLAS_XERO_CLIENT_SECRET`, `ATLAS_LINK_CLIENT_ID`, `ATLAS_LINK_CLIENT_SECRET`,
  `ATLAS_LINK_PUBLISHABLE_KEY`, Copper's `ATLAS_COPPER_CLIENT_ID` and
  `ATLAS_COPPER_CLIENT_SECRET`, Asana's MCP app's `ATLAS_ASANA_CLIENT_ID` and
  `ATLAS_ASANA_CLIENT_SECRET`, and Dropbox's app's `ATLAS_DROPBOX_CLIENT_ID` and
  `ATLAS_DROPBOX_CLIENT_SECRET`); any other app of the apps table needs nothing there, and tests pass
  `tests/fakes/fake_mcp_vendor.py`'s, set per app from its live metadata
  (`tests/fakes/mcp_vendors.py`: Hunter's, Attio's, Close's, folk's, Streak's, Day.ai's, which
  gives each client it registers a secret, Affinity's, which reads Atlas's client description
  from the gateway the test names; `tests/fakes/mcp_prospecting_vendors.py`: Prospeo's,
  RocketReach's, Anymail Finder's, Findymail's, Lusha's, LeadMagic's, Dropcontact's, Bouncer's,
  TheirStack's, Store Leads', Explorium's, and SignalHire's, which takes the keys a test gives it
  as its bearer; `tests/fakes/vendor_mcp_apps.py`: the nine switched on among the vendor MCP
  spec's 13, Asana's knowing Esoteria's client; `tests/fakes/mcp_own_address_vendors.py`: two users'
  n8n instances and an ActiveCampaign account, each at its own address, behind the same guard,
  its names looked up in a fake DNS where one points inside a private network;
  `tests/fakes/fake_granola.py`: Granola's hosted MCP, which registers its own clients, holding
  the user's meeting notes and transcripts as a test gives them and listing them as Granola's
  own answers do, `<meetings_data>` text with `Oct 9, 2026 1:00 PM GMT` dates), and
  `tests/fakes/fake_rest_vendor.py`'s for an app reached through its own API, serving its
  committed catalogue (`tests/fakes/rest_vendors.py`: Copper's, with Esoteria's client, and
  Tomba's). Logs
  name the provider and a Slack or Notion workspace's or CRM account's id (`Connection.in_logs`, which
  refreshes are logged by too), never a token or a code. A new provider is one entry in
  each list: that one, the wire's `Provider`, `PROVIDER_NAMES` and the connections table's
  check (a migration rebuilding the table naming every provider, as
  `202610111100_connections_take_every_provider.sql` does: the last rebuild to run decides it, so
  it names every provider of every rebuild before it, from whichever branch, as
  `202610120100_connections_take_more_apps.sql` names Linear's, Figma's and the public research
  sources' too; `tests/store/test_connections.py` keeps every row in each order they arrive in),
  its clients in `atlas.connections.reach`, and the desktop's two `Provider` records
  (Settings and the sign-in hosts); `tests/integrations/test_providers.py` and
  `tests/connections/test_reach.py` check that the engine's lists agree, given its client in
  `tests/fakes/key_file.py`. An app of the apps table that signs in through its MCP server is its
  entry there and its id in the wire's `Provider` and the desktop's two records (one signing in as
  Esoteria's client, Asana's, also its names in the key file and `tests/fakes/key_file.py`): its provider, its connector, its display name and its reach clients
  are made from the entry, and the table check names all 29 apps of the more-apps spec
  (`202610120100_connections_take_more_apps.sql`) and the 13 of the vendor MCP spec
  (`202610151300_connections_take_vendor_mcp_apps.sql`);
  `tests/test_apps.py` checks each entry against the wire, the names and the table. An app that
  signs in through its own API is the same, with its catalogue (`atlas/integrations/catalogues/`)
  and, for one signing in through Esoteria's app, its client's names in `tests/fakes/key_file.py`. A key provider
  is an entry in the providers' key list
  (`KEY_DEFINITIONS`: its app, which only names it, and its key test), the wire's
  `KeyProvider`, `PROVIDER_NAMES`, the table's check and its clients;
  `Providers.names()` (`connection.list`'s `providers`) lists sign-ins only. An app of the apps
  table connected with a key, to its API (Nutshell, Icypeas, FullEnrich, ZeroBounce, Coresignal,
  Smartlead: with its catalogue) or as the bearer on its MCP server (SignalHire), is its entry and
  its id in the wire's
  `KeyProvider`:
  its key entry (`key_definition`, testing the key through `atlas.integrations.api_keys`),
  provider, connector, display name and reach clients are made from the entry, and
  `Providers.token` hands each call its key. Tests pass `tests/fakes/fake_instantly.py`'s
  Instantly, `tests/fakes/fake_clay.py`'s Clay, `tests/fakes/fake_rest_vendor.py`'s key apps
  (`tests/fakes/rest_vendors.py`) and `tests/fakes/fake_mcp_vendor.py`'s SignalHire (taking the
  keys a test gives it) to `Providers` as they do the sign-in fakes.

- Connectors (`connector.list`, `connectors.py`): every connector this Atlas knows
  (`connectors()`), in the order the Connectors page lists them (its name, shelf, sign-in or
  key, where to find a key and its page, what Atlas reads there and may draft, and for a key
  connector the `settings` its key drawer asks: each a `ConnectorSetting` with its id, words,
  kind (`choice`, `text`, `number`), choices, default, and whether it is asked beside the key,
  `with_key` (Clay's `function_id`, the user's Atlas research function, whose help says how to
  build it, and `credits_per_company`, default "1"), or once the key is good, `after_key`
  (Instantly's `crm_recording`); for a sign-in at the user's own address, its address, asked
  `before_sign_in`), each with whether this server offers it and the user's connections to it as
  `connection.list` shows them (Nutshell's login email is a `with_key` text setting, `email`).
  One with no connection carries `why` beside its fixed `what` once the user had its signed-in
  site (`app_sites.app_of`) in front on their Mac on `WHY_AT_LEAST_DAYS` (3) different days of
  the last `WHY_WINDOW_DAYS` (30): "Open on 5 days in the past month.", under the app's name,
  counted from the Glances kept: the Mac sends a page of an app the
  user connected nothing of again, and holds back only mail and a page whose address names
  another workspace or account (`desktop/src/main/glances/app-accounts.ts`), short enough for two lines of an area page's narrow tile. `glances.app_days` counts each app's
  days in SQL over its hosts in `app_sites.APP_SITES`, with no cap; `connectors.app_days` keeps
  the count and counts again on a new user day; at once after any Glance was deleted
  (`glances.deletes`: a Forget that takes an app's Glances, Forget everything, the daily prune),
  so a why never outlives the Glances it counted; at once when Glances were kept after a count
  made with none kept (a new or freshly seeded profile); and else `RECOUNT_AFTER` (an hour) after
  the last count once more Glances were kept. `page_changes` brings that count up to date on its own
  thread before each look asks for the connectors, so the one-second look never counts on the
  event loop. A
  sign-in connector is offered when its provider is set up (its
  client ID and secret are in the key file, Copper's among them, or the user saved their own app
  with it; Apollo, needing none, always is); one that isn't is
  listed, never connectable, and the desktop shows no tile for it unless it offers an own app. A key connector is always offered. A native connector's tile is
  made from its entry (`atlas/native_connectors.py`: its name, shelf, line, reads, may draft, key
  help, settings and admin link), and each app of the apps table's from its entry as the table is
  at the call (its tile's words, key help and settings), after the native connectors on its
  shelf, both converted one way. A new native connector is its entry, its sign-in or key
  definition and clients (each layer checks it has them as it loads, naming any missing), its id
  in the wire's `Provider` or `KeyProvider` (`tests/test_native_connectors.py`) and a rebuild of
  the connections table (`tests/store/test_connections.py` names it), and on the desktop its
  sign-in hosts and hint (`Record<Provider>`). A connector taking either (`connects_by: "sign_in_or_key"`,
  Stripe, Linear, GitHub, Figma, Pipedrive, Notion) is always offered, and listed as `key` where
  the server can't sign in to it and offers no own app (`SignInOrKeyConnectorView.own_app`); its
  drawer signs in, or takes the key pasted instead (Pasted keys, below). A tile's id is a provider of the kind it connects by
  (`ConnectorView` is a union on `connects_by`: a `Provider`, a `KeyProvider`, or for either a
  `SignInOrKeyProvider`, which both lists name), so an apps-table entry whose id the list for how it
  connects lacks raises before anything is listed. Finance connectors sit on the `finance` shelf (Stripe, QuickBooks, Xero, Ramp and Brex,
  whose `may_draft` is their changes on Finance cards; Link, whose `may_draft` is purchases allowed
  in Link and that it pays only in the US and Canada; Mercury, Expensify and Navan, read-only, whose
  `may_draft` is null); one the
  profile switched off is left out of `connector.list`, and out of `connection.list`'s
  `providers`.

- Switched-off apps (`App.switched_off`, why, in the app's entry in the apps table; eleven of the
  more-apps spec's twelve, whose vendors haven't permitted apps like Atlas in writing (SignalHire
  has, 2026-10-20), and two of the vendor MCP spec's: Fireflies, whose terms need written
  consent, and Intercom, which doesn't yet let Atlas's sign-in in; Dropbox and Canva do, through
  Esoteria's apps there): built like any other app, but left out of
  `connector.list` (and of `connection.list`'s `providers`), refused by `connection.start`
  (invalid params) and `connection.add_key` (`refused`) in the same words, "Atlas can't connect
  Lusha until Lusha allows apps like Atlas to use it." (`apps.switched_off`), before anything
  reaches the app, and never reached (`atlas.connections.reach.reachable` skips them), so a
  connection the user made before the app was switched off is kept but never used, and nothing of
  the app is in `SearchAppActions` or runs through `RunAppAction`. `tests/test_apps.py` checks the
  switched-off entries are exactly those thirteen, each saying why. To switch one on, once Esoteria
  has the vendor's permission in writing (or, for Intercom, the vendor lets Atlas's
  sign-in in), one commit changes its entry:
  `switched_off` goes and a comment in its place names the permission (who gave it, how) and its
  date, and its id leaves `tests/test_apps.py`'s `_SWITCHED_OFF`; nothing else changes, its tile
  appears and its old connections are used again.

- Key connections (`connection.add_key`, `connection.update`, `connection_keys.py`): a key
  connector (the wire's `KeyProvider`: Instantly, Clay and the apps of the apps table connected
  with a key, Nutshell, Icypeas, SignalHire, FullEnrich, ZeroBounce, Coresignal and Smartlead,
  and Stripe; never `connection.start`, but for Stripe's sign-in)
  connects with
  `{connector, key, settings}`: the settings asked beside the key are checked first (one left out
  takes its default), then the provider's key entry in `atlas.integrations.providers`
  (`check_key`, given those settings) tests the key with one cheap read and says whose account it
  is (Instantly: the campaign list, then `/workspaces/current`, whose id is the account key and
  name the connection's name, its address empty; Stripe: a secret key `sk_…` refused unread,
  then `GET /v1/account`, its `acct_` id the account key, its business name the name and its email
  the address; Clay: `GET /me`, the workspace and user its
  account key, the workspace's name its name, then the research function checked without running
  it, `POST /routines/function:t_…/run-batch/upload-url`, where a 404 or any other refusal becomes
  the connection's `notice`, said on its tile, and never refuses the key; a 401 or a 403 on `/me`
  refuses it; an app of the apps table: the free read its entry names, `KeyCheck`, sent as any
  call to it is with the key and the settings given, so Nutshell's login email, its setting
  `email`, travels with the key as HTTP Basic auth's user name (Nutshell: its pipelines, the
  answer's instance id and the login together the account key, the login, lowercased, the
  address; Icypeas: its latest search, Coresignal: a free search for one job, Smartlead: its
  campaigns, the key as the `api_key` query parameter, FullEnrich: its credits, the key the
  bearer, ZeroBounce: its credits, the key as the `api_key` query parameter, SignalHire: its
  `check_balance` tool on its MCP server, the key the bearer, each one connection a new key
  replaces); a 401 or 403 is refused in the app's own words (an MCP server's, from its refusal's
  body: `ProviderError.said`), "Coresignal didn't accept
  that key (Invalid API key). Check you copied all of it, then try again.", or "Nutshell didn't
  accept that key with sam@acme.com (…). Check both, then try again.", as is an answer its entry
  says is negative for a key the app doesn't know (`KeyCheck.refused_when_negative`), "ZeroBounce
  didn't accept that key (it answered Credits -1, as it does for a key it doesn't know). Check you
  copied all of it, then try again."; the key is never logged,
  nor is a request's address holding it: `api_apps` takes it out of httpx's lines).
  Only then is the connection saved and the key kept as
  its secret (`tokens.save_key`, the 0600 file its tokens would be, so Remove forgets it). The
  answer is `{connection, refused, guesses}`: refused words with nothing stored (a wrong key, a
  plan without API access, a key without the scopes, the provider busy or not answering), or the
  connection and Atlas's guesses at the `after_key` settings, each with why (Instantly's
  `crm_recording` is "yes" when a webhook points at OutboundSync, Zapier or Make). Every
  connection carries `settings`, the answers given, by setting id; `connection.update
  {connection_id, settings}` merges answers in, refusing (invalid params) an unknown connection, a
  setting its connector doesn't ask, one asked before its sign-in (the address an app at the
  user's own address signed in at: another address is another connection) or an answer it can't
  take. Connecting the same account
  again keeps its settings, clears `needs_reconnect` and takes that connect's `notice` (null when
  nothing needs saying).

GitHub repository selection uses typed RPC contracts. The repositories selected
for a GitHub connection are all that GitHub's MCP server is reached for, through the shared app
tools (`atlas/github_sheet.py`); the GitHub tile says what Atlas reads and changes there. Projects are gone: no method, routine
or task carries one (`docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`); their
`projects` and `routine_projects` rows stay in the database, unread, until the move into the home
folder. Published output
reads use Server storage without waking EC2.

## The user's own app

On an Atlas with no client of Esoteria's for a native connector (a Self-hosted Atlas), the user
connects it through an OAuth app they register with the vendor themselves: an own app. Its connector's tile carries `own_app` when
its entry has `OwnAppSteps` and the key file holds no client for it (`Providers.own_app_steps`):
the vendor's page, the steps, the return address to register, the scopes Atlas asks for where the
vendor wants them by name (`scopes_asked`), and the saved app's client ID, never its secret.
`connector.own_app.save` keeps the client ID and secret in a 0600 file per provider
(`paths.own_app`, `integrations.own_apps`) and sets the provider up at once
(`Providers.save_own_app`), so `connection.start` works straight after; `connector.own_app.remove`
forgets it (`own_app_handlers.py`). Both are refused while an account of that provider is
connected, whose next refresh would break, and where no own app is offered. The engine sets every
saved own app up again as it starts. A sign-in through an own app returns to
`sign_in_return.own_app_return`: the engine's own address with its loopback host written
`localhost` (`http://localhost:8700/oauth/callback`), the one http host the vendors take; a page
look (`page_changes`) leaves that address out, as it never changes while the engine runs. An own
app's connector offers no admin link. GitHub, Link, QuickBooks (production keys take https only),
Pipedrive (an app goes live only with a public callback) and Reddit (API access needs Reddit's
approval) have no steps.

Google, Microsoft, Slack, Linear and GitHub also have a built-in app: Esoteria's desktop app, whose client the Mac
download's key file holds (`NativeConnector.built_in`, docs/guides/engine/config.md;
docs/adr/2026-12-04-a-self-hosted-atlas-connects-google-and-microsoft-through-esoterias-built-in-app.md).
A provider's client has one source, by precedence (`ClientSource`, `Providers.client_source`):
Esoteria's hosted app, the user's own app, the built-in app. Saving an own app takes over from the
built-in one; removing it hands back. The tile's `own_app.built_in` says the built-in app is there,
so it is `offered` with no own app saved and the drawer shows Connect alone. The return address
follows from the source (`sign_ins.return_address`): through the built-in app it is the engine's
port, with no path, on the loopback host its vendor takes (`sign_in_return.loopback_return`:
`http://127.0.0.1:8700` for Google's desktop client, `http://localhost:8700` for Microsoft's
`http://localhost` registration); the browser asks for it at the root, so the engine takes a sign-in's return at `GET /` as at
`/oauth/callback`, with no token (`auth._is_sign_in_return`). Microsoft's built-in app is a public
client: its token requests carry no secret (`oauth._client`).

While the app uses Atlas on another computer, the browser that signs in is on the user's computer,
so `connection.start` carries `relay_port`, where the desktop's sign-in relay listens there
(`desktop/src/main/sign-in-relay.ts`; docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md). Through a built-in app the return names that port in
place of the engine's (`http://127.0.0.1:<relay>`, `http://localhost:<relay>`, Slack's state ending
`.<relay>`), and the relay brings the return to the engine's root unchanged, where the state is
checked as for any other. Linear's built-in app is registered at `http://127.0.0.1:8700` and
`http://localhost:8700` through `:8705` alone (`Loopback.ports`), the ports the relay tries first
(8701 through 8705, then 8700), so a relayed start for it at any other port is refused (invalid
params) before anything is sent.
The signed Mac app offers the built-in apps' IDs it carries to a Self-hosted Atlas whenever its own
socket opens there (`connector.built_in.offer`): `integrations.built_in_apps.keep` writes each name
the engine's environment and the key file's own lines don't hold to the key file (`atlas.key_file`)
as `<name>_OFFERED`, replacing an earlier offer's line but never a line under the name itself, and
`Providers.take_built_ins` sets those connectors up at once, a rotated ID in place of the old. The engine reads
the IDs from its environment, else from the key file, as `Providers` is made and at each offer.

Linear's built-in app is a public client with PKCE, returning to `http://localhost:<port>` like
Microsoft's (`Loopback("localhost")`); its exchange, refreshes and sign-out send the client ID or
the token, never a secret (`linear.revoke`). GitHub's is an OAuth app that signs in by code, with
no return at all (`DeviceFlow`, `atlas.integrations.device_flow`;
docs/adr/2026-12-04-a-self-hosted-atlas-connects-linear-and-github-in-one-click-and-takes-keys.md):
`connection.start` answers GitHub's page as `url` and the code to type there as `device`
(`DeviceCodeView`), and the engine asks GitHub in a one-off task (`device_sign_in`), waiting as
long as GitHub says between asks, until the code is entered (the connection lands), runs out or is
refused (`sign_in_problem`, in plain words). Its state is `DeviceSignIn` (waiting, then
connected, expired or refused); a new Connect stops asking about the last code. Its token carries
`repo read:org` and never expires.

## Pasted keys

Linear, GitHub, Figma, Pipedrive and Notion take a key the user makes at the vendor in place of a
sign-in (`connection.add_key`, `KEY_DEFINITIONS`, docs/adr/2026-12-04-a-self-hosted-atlas-connects-linear-and-github-in-one-click-and-takes-keys.md).
Each entry's `pasted_key` (`PastedKey`) says what its keys start with (`lin_api_`, `github_pat_`
or `ghp_`, `figd_`, `ntn_` or `secret_`; Pipedrive's carry no mark) and how a request carries one:
Linear's alone with no `Bearer`, Figma's in `X-Figma-Token`, Pipedrive's in `x-api-token`, GitHub's
and Notion's as a Bearer. A key that doesn't start so is refused with nothing sent; the rest is
checked with the read a sign-in makes to learn whose account it is (`check_key` in each
integration), and kept only when that works. The connection is the one a sign-in makes (Linear's
organization, Notion's workspace, Pipedrive's company at its own address from `users/me`), with
the sign-in's scopes, so every tool reaches it alike; each request takes its headers from the
connection (`Line.presents`), which reads the key's presentation when the connection holds a key.
A GitHub token carries OAuth scopes, so the connection lists `/user/repos` rather than the GitHub
App's installations (`connections.github.available`). Asana's MCP server takes only tokens issued
to an MCP app, so Asana takes no key.

Slack's built-in app is a public client too, with PKCE on and token rotation off (docs/adr/2026-12-04-a-self-hosted-atlas-connects-slack-through-esoterias-built-in-app.md). Slack
takes no http return address from it, so its return address is Esoteria's https page
(`ReturnThrough`, `sign_in_return.through`), and the sign-in's state carries the engine's port
(`v1.<profile>.<random>.<port>`, `SignInReturn.port`); the page sends the browser on to
`http://127.0.0.1:<port>/` with the same query, and the engine accepts only the exact state it
handed out. Slack's page gets the S256 challenge (`slack.consent_url`), and the exchange sends the
client ID and verifier in the form with no secret and the same https address (`slack._client`).
The token comes back with no refresh token and is kept with no expiry, as a pasted one is; a
refresh token Slack does give is kept and refreshed by the client ID alone. The pasted token
below still connects beside it; the tile's `own_app` is the `token` kind with `built_in: true`.

Slack's sign-in returns only to https, so its own app is one whose token the user pastes
(`OwnAppSteps.token`, a `PastedToken`; the sign-in's `OwnToken`): its `own_app` is the `token`
kind, carrying the manifest (`slack.manifest`: Atlas's user scopes, no bot, token rotation off)
and the token's name and prefix (`User OAuth Token`, `xoxp-`). The provider is set up with no
client the first time it is asked for (`Providers.get`), and never signs in.
`connector.own_app.connect` checks a pasted token (`SignIns.connect_token`: the prefix first, then
`auth.test` and `users.info` through `slack.own_token`, refusals in the user's words) and keeps it
as a sign-in keeps a Slack connection, with no refresh token and no expiry, so it is never
refreshed; one Slack refuses later asks for a new token, as a refresh with no refresh token signs
out (`slack.refresh`). Each token is a connection; `connector.own_app.save` refuses Slack.

## Notion and Obsidian

Notion public OAuth (`integrations/notion.py`) uses Basic client authentication, rotating token
pairs and identity returned by the exchange, keyed by workspace and person. An omitted expiry
means valid until refused. Removal revokes at Notion before forgetting locally, best effort.
`contracts/obsidian.py` defines the local connection state and search/read/write device payloads;
`DEVICE_METHODS` registers them. Obsidian is offered by Mac and Windows devices. Writes name the
exact device and vault, and updates require the fingerprint returned by the read. Neither
connector joins background reading. See `docs/specs/2026-10-11-notion-and-obsidian.md`.

## Linear issue delivery

Linear and Figma join provider registries/contracts and Connectors, with Figma REST capability
copy explicitly withholding native authoring. `/events/linear/<32-hex-route>` POST is a narrow
bearer/desktop-version exception: protected profile bindings verify HMAC, signed freshness,
organization/team and gateway connection metadata before durable deduplicated receipt. API
lifespan recovers receipts, reads current issues, and rechecks accepted revision/dependencies
before scheduler admission. Event-only routine proposals have nullable next_at. Ordinary API
authentication stays enforced. Admin setup and cleanup: `docs/specs/2026-10-11-linear-and-figma.md`.

## Public research

Public research RPCs: research.sources/research.enable, research.feed_add/research.feed_list/research.feed_remove and shared costs. Contracts generate desktop types. A routine names no research tools: its run has chat's; a schedule's watched pages and feeds (`ScheduleTrigger.watches`) are compared before the model runs and keep the 15-minute research minimum unless the user asked for faster (`routine_readiness`). See docs/specs/2026-10-11-public-research-connections.md.

## Hosted MCP connections

User-added hosted MCP uses `custom_mcp` connection slots, separate from built-in app entries.
See `docs/specs/2026-10-21-hosted-mcp-connectors.md` and the hosted-MCP ADR. The engine owns
setup, OAuth, private credentials, live selected contracts and dispatch. The renderer uses the
existing engine RPC and `window.atlas.openSignIn`; it never contacts MCP endpoints directly.
Untrusted contracts do not grant authority. Established scoped reads can run; generic custom
mutations always retain exact review. Compose helpers only read, routines require accepted
custom connection IDs, and connecting creates no monitoring. Credential generations and tool
revisions invalidate stale reviews. Verify through the real engine API with scripted provider
HTTP, renderer flows and the public transport boundary; keep scripted and live evidence distinct.

MCP App cards
(`docs/adr/2026-11-02-mcp-app-cards-run-sealed-and-call-back-through-the-engine.md`): a chat's
custom MCP step whose tool names a `ui://` app keeps its page (`tools/mcp_app_cards.py`,
`store/mcp_app_cards.py`); `LiveSession` publishes it as `mcp_app.card` after the step's
tool.complete (`app_shown`), and `mcp_app.list` reads a chat's (`mcp_app_cards.py`).
`mcp_app.call_tool` is the app's own call: refused without `user_activated`, for a tool its
connection hasn't switched on or arguments its schema refuses, and unless `Agent.inspect_mcp_effect`
(`mcp_effects`, as the model's calls get) reads it as a read; a change is refused with words to ask
Atlas in the chat. One call runs a card at a time, at most `MOST_CALLS` a minute, refused before the
effect check. Its answer, the server's CallToolResult as sent (`mcp.call_tool_result`), goes to the
app alone. A card names its page (`page_id`); the page is kept once per connection, address and
content (`mcp_app_pages`), and `mcp_app.list` and `mcp_app.card` carry each page once.
