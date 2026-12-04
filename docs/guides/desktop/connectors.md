# Connectors

The Connectors page and its catalog, API and hosted MCP connectors, signing in to a connector, the Research shelf and an MCP App card. Moved from `desktop/AGENTS.md`.

Nine additional API connectors use verified selected-account transports and individual internal
usage guides. Messaging callbacks retain signed evidence behind opaque connection routes;
Books changes stay on Finance cards. Guides remain model-directed and hidden in the UI.
See `docs/specs/2026-10-26-nine-api-connectors.md` for supported operations and setup.

The four API connectors (Zoho CRM, Zoho Desk, Firecrawl and Mailgun) reuse shared selected-account
execution and internal model-directed guides. Regional identity is verified at setup and bound
to trusted transports; Mailgun forms are multipart. See
`docs/specs/2026-10-26-four-api-connectors.md` for scopes, setup and limitations.

Connectors combines the additional hosted catalog with built-in apps under business categories. Add
an app lists and counts only what the user can connect now; an entry the engine has not offered
shows only to a search, as a minimal tile without Connect, and a section holding nothing to connect
is no section key (ESO-530). Enabled presets reuse MCP setup/management
with fixed service identity and authentication; account labels are not independently verified.
Catalog tiles show the mark and name, a line of what the app is for, wrapping to two lines beside
Connect with the whole of it on hover (the engine's `what`, from
`atlas/connector_lines.py`'s `tile_line`; a hosted preset's `about`; a Mac app's from
`api/local-connectors.ts`), and Connect in sight, no hover needed; the whole tile connects too. An
app not offered, found by a search, shows why in the same grey line (its `note`, a preset's
`problem`, else "Not switched on for this Atlas yet.") and no key. Permission details stay in setup; "Add a custom
connector" at the page's top right opens the custom MCP setup. Associated skills stay hidden. See
`docs/specs/2026-10-26-hosted-mcp-catalog.md`.

- Connectors (`app/connectors/`), in the rail's account menu, whose Connectors item counts the apps
  that need the user, a custom connector's too, less those whose card Needs you already shows
  (R70; its name still counts every one), laid out as ESO-429 designed it, top to bottom (`ConnectorsPage.tsx`): the title with "Add a
  custom connector" (`CustomMcp.tsx`'s `AddCustomConnector`) at its right and the line under it
  (both counts, always, in the number Connected's heading shows: "3 connected. Nothing needs
  you." or "3 connected, and 1 needs you.", `countsLine`; "Start with your email" after it while
  nothing reads, "Nothing is connected yet." first when nothing is; the count is
  `connector-words.ts`'s `connectedCount`, lost apps and custom connections among it, and a lost
  custom connection, `customLost`, needs the user like a lost app); a banner for each app or
  custom connection that stopped working (`LostBanners.tsx`: "Slack stopped working. Atlas can't
  read … until you reconnect it.", with Reconnect, Fix, or a Mac app's Open settings, Reopen
  Atlas and Check again; a custom connection's Reconnect sets it up again; the first banner's key
  is in ink, and saying its word presses it); Connected (`ConnectedList.tsx`), one card per
  connection, a custom MCP connection's too, in one three-column grid the arrows walk (its mark,
  name, "Reading" after an ink dot or "Needs reconnecting" in red with a red edge, Undo while a
  disconnect waits, and Manage in sight; what its tile used to say is the card's description);
  and Add an app (`AddAnApp.tsx`), its search at the heading's right and a row of section keys
  always in sight, the shared `Tabs` with `look="keys"` (arrows, Home and End): All, then each
  business category with something to add and its count (`connector-categories.ts` sets their
  order), the one shown in ink. All shows every section under its heading; one section shows its
  apps under its heading alone; a search finds apps across every section, under their headings,
  with All marked (a section picked then ends the search), and an app it finds already connected
  is pointed to with Show, which brings its card in Connected into view and focus. If custom
  connections can't be read, the page says so under Connected, or in its place. Execution
  shelves and internal skill packages are independent of these labels. A link naming a kind or a
  legacy shelf opens Add an app on that section. See
  `docs/specs/2026-10-26-connector-business-categories.md`. A connector with no logo wears its
  name's first letter on the same grey square (`ConnectorMark`). Other
  ways in (`OtherWaysIn.tsx`: a CSV export from any CRM, LinkedIn's connections file, each read
  once, and only the files this Atlas takes, `waysIn`). A CSV goes to the engine whole, as its
  text (`api/csv-upload.ts`: `rolodex.upload_csv`, up to 1 MB, refused before it goes when
  larger; a file the engine won't read comes back as its words), and `drop-words.ts` says what
  landed: the people, companies and deals added or brought up to date, and the rows that got
  nothing, why and which. LinkedIn's file (`api/linkedin-upload.ts`: `rolodex.upload_linkedin`,
  with the last file read from `rolodex.linkedin_file` under its box) is the zip LinkedIn sends,
  its Connections.csv taken out in the window (`lib/zip.ts`), or that file dropped itself; a file
  of more than 1,000 connections goes in parts, each with the header and `continues`
  (`docs/adr/2026-10-13-linkedins-file-travels-in-parts.md`), what each landed added up: the
  connections added, already in the Rolodex, at a company it knew, moved, and the rows skipped.
  Connected leads with what needs the user; its Reconnect is on its banner. Each
  Connect opens the consent drawer (`ConsentSheet.tsx`: what Atlas reads, may draft and never
  does, then a sign-in in the browser through `signInTo`, with what it asks before the sign-in
  typed first (an app at the user's own address, n8n or ActiveCampaign: that address, the
  connection's own filled in on Reconnect, the button held until it is typed, the engine's
  refusal said in the drawer with the address still there; see Signing in to a connector), or a
  key checked by `connectWithKey`:
  the key and what its connector asks beside it, each with its help under it (Clay's research
  function and how to build it, its credits per company filled in; Nutshell's login email, which
  travels with its key; Icypeas and Coresignal ask the key alone), the engine's `key_help` words and a button
  opening its page through `window.atlas.links.open`, the engine's refused words in the drawer,
  then once the key is good what the connector asks next (`ConnectorAsks.tsx`, Instantly's CRM
  question, picked beforehand from Atlas's guess with why) saved by `saveAnswers`; a connector
  that takes either, `sign_in_or_key` (Stripe: Esoteria's app, or a restricted key), shows its
  sign-in with the key under it, "Or paste a Stripe key", and is a key alone where the engine says
  `key`; one the engine marks `admin_invite` (Stripe and QuickBooks, where only an admin connects) offers
  "Send to your admin" under its sign-in: `inviteAdmin` (`connection.invite`) gives the admin link,
  shown with Copy link and until when it works once; a connection made through it says "Connected
  by finance@acme.com" as its tile's line and in Manage);
  Manage (`ManageSheet.tsx`, a side panel: a head with the logo, name, status and the account it
  reads; then its groups, What Atlas can do, Monitoring, its questions, Repositories and Account;
  and a foot with Switch account, Add another account or Change how it connects, and a red
  Disconnect) says as whom it reads (and the products the user allowed there), asks
  those questions again to change an answer, changes a key connector's key or adds another account
  of a sign-in one (the page shows each app once; see Signing in to a connector), offers the only
  mailbox Switch account, lists the account's actions (`ConnectorActions.tsx`
  through `api/permission-levels.ts`: each row a toggle and a level picker, Always allow,
  Auto-review or Needs approval, a row that only reads its toggle alone, Drafts off on a row that
  makes drafts; a custom MCP server's Manage, `CustomMcpManage.tsx`, has these rows in place of
  its tool checkboxes, a tool switched on naming the revision shown, and wears the same panel
  (`manage-panel.tsx`'s `ManagePanel` and `ConfirmDisconnect`): its status with how many tools are
  on, the server's reason when it is lost, Refresh tools beside its actions (shown while they load
  and when they can't be read, which it says), In chats (Show its views in Atlas), Account (its
  name, renamed in place, the panel staying open under the new name, its address, sign-in and what Atlas does with it on its own), and
  Reconnect, Add another account and a red Disconnect, whose confirm removes it at once, Keep it
  connected waiting while it goes), and disconnects any connection, the only mailbox too, after a confirm
  (the only mailbox's says Atlas can't look for work in the inbox or calendar until an email is
  connected again). A disconnect waits thirty seconds with Undo in the window (`store/connectors.ts`, which also lists the files handed in) before it
  reaches Atlas. Which tools
  exist, and how each connects, is the engine's (`connector.list`), in every build:
  `api/engine-connectors.ts` serves the connectors' sources from the main window's engine
  client, turning the list into tiles (`api/connectors.ts`'s view model): a connector with no
  connection is one tile to add, shown only when this server offers it (`offered`; the user is
  never offered an app that can't connect), and each of the user's
  connections is a Connected tile of its own (`connector` names its connector; two to one app
  are told apart by as whom they read). Connect and Reconnect run `connection.start`, open the
  page through `window.atlas.openSignIn` and watch `connection.list` (every 3 s and when the window
  gets focus) until the connection lands or the sign-in comes back unconnected; a key is `connection.add_key` (`{refused}` or
  `{connected, account, guesses, notice}`; a connection's `notice`, such as a Clay research
  function Clay couldn't find, is said in the toast and is its tile's line) and an answer
  `connection.update`; Remove is
  `connection.remove`. An app of the engine's apps table (Attio, Close, folk, Streak and Copper on
  Sales; Hunter, Prospeo, RocketReach, Anymail Finder, Findymail and Tomba also on Sales;
  TheirStack and Store Leads on Sales; n8n on Automation; Calendly on Communication;
  Gamma and Miro on Design and media; Atlassian, Asana, monday.com, ClickUp, Todoist and
  Airtable on Productivity) is a tile like
  any other: the page needs only its sign-in words and host (Signing in to a connector). A vendor
  wears its vendor's logo (`connector-logos.ts`, data, looked up by its id or the vendor that id is a product of: `zoho_crm` wears Zoho's), an app on this Mac the set's glyph for what it is (Mail's envelope), else its name's first letter, and says what it is for in a line of its own (the engine's `what`, old Atlas's row line), never its Reads again. A link with a tool's id opens its drawer
  (Manage, once connected); the health line's Reconnect is one. The Calendar's "Connect one" and a
  built-in routine waiting on a tool lead here. Add an app opens on All, or on the section a link
  names (`connector-categories.ts` defines the category order). Engine shelves remain
  execution metadata; a connected app's Manage panel links to where its work lands (`OPENS`: the
  Rolodex, the Calendar, Finance cards on Approvals). The user's one connected mailbox (Google or Microsoft)
  is `spine`: Manage switches its account (`switchAccount`: a sign-in beside it, then the old connection
  removed) and adds another, and disconnects it as any app, as the connect drawer's "You can
  disconnect any time" promises; its confirm adds that until an email is connected again Atlas
  can't look for work in the inbox or calendar. Nothing sits above the tabs: what Atlas reaches
  without a sign-in or key is tiles too (`api/local-connectors.ts`, old Atlas's Mac bridges),
  each with the Manage panel every connector wears (`LocalManage.tsx`; an app on this Mac's
  is `MacManage.tsx`): its head, What Atlas can do, its own settings in their group (Browsing's
  switch, Obsidian's Vault, the feeds' Your feeds) and What Atlas reads. This Mac's iMessage (Communication),
  Apple Notes and Files (Productivity), the Obsidian vault (Productivity), and public research's
  sources and feeds (Research). Connect opens the panel, which turns one on (a Mac app; a
  source), chooses the vault, or adds a feed; Manage turns it off, changes the vault, removes a
  feed, or disconnects the vault in red behind the shared confirm. A Mac app macOS keeps out, or a vault out of reach, needs the user on Connected with Fix
  (`fixLabel`), and this computer's never wait for Atlas to answer (`worksOffline`).

## Signing in to a connector

A sign-in connector's Connect, Reconnect and Manage's Add another account (`ConsentSheet.tsx`'s
`SignIn`, through `api/engine-connectors.ts`'s `signInTo`) ask the engine for the consent page
(`connection.start`) and open it in the user's browser through `window.atlas.openSignIn`, which main
refuses for any page but a provider's sign-in host (`src/main/sign-in.ts`: accounts.google.com,
login.microsoftonline.com, slack.com, api.notion.com, app.hubspot.com, login.salesforce.com,
oauth.pipedrive.com, github.com, Apollo's mcp.apollo.io and app.apollo.io, as its metadata's
authorize address may be either, Brex's accounts-api.brex.com, Mercury's mcp.mercury.com,
Expensify's www.expensify.com, Navan's login.navan.com, Ramp's mcp.ramp.com, Stripe's
marketplace.stripe.com, Link's login.link.com, QuickBooks' appcenter.intuit.com and Xero's
login.xero.com), and each app of the engine's apps table that signs in at the host
its sign-in server's metadata names as its authorize address: Hunter's hunter.io, Attio's
app.attio.com, Close's app.close.com, folk's app.folk.app, Streak's api.streak.com, Day.ai's
day.ai, Affinity's login.affinity.co, Prospeo's prod.prospeo.io, RocketReach's rocketreach.co,
Anymail Finder's api.anymailfinder.com, Findymail's app.findymail.com, Lusha's auth.lusha.com,
LeadMagic's clerk.leadmagic.io, Dropcontact's mcp.dropcontact.com, Bouncer's api.usebouncer.com,
TheirStack's api.theirstack.com, Store Leads' storeleads.app, Explorium's mcp-v2.explorium.ai,
its MCP host, as its server names no other, Calendly's calendly.com, Gamma's auth.gamma.app,
Miro's mcp.miro.com, Atlassian's auth.atlassian.com, Asana's app.asana.com, monday.com's
auth.monday.com, ClickUp's mcp.clickup.com, Todoist's todoist.com, Airtable's airtable.com,
Dropbox's www.dropbox.com, Canva's www.canva.com, and, switched off, Intercom's
mcp.intercom.com and Fireflies' api.fireflies.ai; and each that
signs in through its own API at its consent page's host: Copper's app.copper.com, Tomba's
app.tomba.io). An app at the
user's own address (n8n, ActiveCampaign: `"own_address"` in the list) has no fixed host: its drawer
asks the address first (the connector's setting asked `before_sign_in`, sent as
`connection.start`'s `settings`), the engine refuses one that isn't https on a public host, and
its answer names the host the page is on (`sign_in_host`), which the renderer passes on
(`openSignIn(url, {provider, host})`); main opens the page only for such an app, on exactly that
host, a host that could be public and whose every address, as main looks it up, is public
(`opensAsSignIn`; `docs/adr/2026-10-12-the-sign-in-page-of-an-app-at-the-reps-address-opens-at-its-host.md`).
Each provider is one entry in `SIGN_INS`, a
`Record<Provider, …>` in `engine-connectors.ts`: what to do on its page, said while the user signs
in there (Google's warning that it hasn't verified Atlas yet); what to know before it opens (Slack's
note that a company may make the user ask their admin, after which they connect again; Brex's that
an admin turns on Brex in AI assistants first; Navan's that a company on single sign-on needs its
admin to switch MCP on; Ramp's that a Ramp admin may limit who connects Ramp MCP; Xero's that
Atlas connects one organisation at a time; Link's that it pays only for customers in the US and
Canada); and whether
its page has products to tick. So a provider the contract gains doesn't typecheck until it has its
words. The drawer watches `connection.list` until a new or changed connection of that provider
lands, or the engine reports a `sign_in_problem` for it (`SignInNotConnected`): it stops waiting
and the tiles are read again. The connectors' read takes that problem from `connection.list`
beside `connector.list`, until the next sign-in starts: the Add an app tile says it in place of its
line, and its consent and Manage drawers show it (`SignInProblemNote`) with the IT admin's link to
copy when Microsoft says the company must approve Atlas first (a Salesforce org whose plan has no
API access says to upload a CSV export instead). A sign-in the engine wouldn't start
is a toast saying why.

The page shows each app once. A connection's tile says the products the user allowed there
("Gmail · Calendar", or "No products allowed.") for a provider whose page has them to tick; a
Slack or Notion connection's Manage names its workspace, its address and the user there, and a
CRM's (HubSpot's, Salesforce's, Pipedrive's) its CRM account and the user there; a GitHub
connection's Manage picks the repositories Atlas may use (`app/settings/GitHubRepositories.tsx`); one that needs
reconnecting says why in its drawer, in the engine's words. A second account of the same app (two
Gmails, two Slack workspaces) is added from Manage's Add another account, the same sign-in
(signing in again as the same account changes what Atlas may use there), and lands as a tile of
its own.

Linear and Figma sign-in hosts are `linear.app` and `www.figma.com`; their Connectors tiles use
Code and Documents. Figma consent/capability copy keeps native editing unavailable pending
Atlas MCP approval. Event-only routine proposals display the issue-change trigger when next_at
is null. Contracts remain generated; the renderer uses the existing bridge.

On an Atlas with no app of Esoteria's for a provider (a Self-hosted Atlas), a tile whose
connector carries `own_app` shows even while not offered, and its drawer asks for the user's own
app before any Connect (`app/connectors/OwnAppSetup.tsx`): the provider's steps, Open its page,
the return address and scopes each with Copy, and the client ID and a masked secret with Save
(`saveOwnApp`, a refusal said in the drawer with what was typed still there). Once saved, the
drawer says which app the sign-in goes through, with Change (`removeOwnApp`) while nothing is
connected, then the usual Connect; Google's hint then speaks of the user's own app, never of
Atlas being unverified (`OWN_APP_SIGN_INS` in `api/engine-connectors.ts`). Where the own app is
the `token` kind (Slack, whose sign-in can't come back to an Atlas on the user's computer), the
drawer gives the steps, Open its page, the manifest with Copy and Download (to Downloads,
`window.atlas.files`), and a masked field for the token with Connect (`connectOwnApp`,
`app/connectors/OwnAppTokenSetup.tsx`); it asks for a token every time, as each is a connection.
Where the Mac download's built-in app signs in (`ownApp.builtIn` with no client ID saved,
`signsInBuiltIn`), the drawer shows Connect at once with the usual words about Atlas's app, and the
own app's setup sits folded under "Use your own Google app instead" (`OwnAppInstead`, Microsoft
likewise); once one is saved there, the drawer shows it as above, and Change hands back to the
built-in app. Slack's token setup folds the same way (`OwnAppTokenInstead`), opening with the one
line that an app of the user's own reads channel history faster, as Slack lets Atlas's app read
15 messages a minute; its submit is named "Connect with your token" there, beside the drawer's
Connect.

## Public research

Each source is a tile on the Research shelf (`api/local-connectors.ts`): Turn on and Turn off in
its Manage panel (`LocalManage.tsx`), a locked tile for one this Atlas hasn't switched on, its reason in
the panel; the RSS and Atom feeds tile adds and removes named feeds. The fake engine serves public
research only after `servePublicResearch()`. A routine's sheet names the pages it watches. Costs separate research units from model bills. Reddit sign-in hosts are allowlisted. See docs/specs/2026-10-11-public-research-connections.md.

## Starting with email

Connectors recommends starting with email only when Google or Microsoft can be connected.
Other mail-and-calendar shelf apps, including Calendly, do not establish mailbox access.

## Hosted MCP connections

User-added hosted MCP uses `custom_mcp` connection slots, separate from built-in app entries.
See `docs/specs/2026-10-21-hosted-mcp-connectors.md` and the hosted-MCP ADR. The engine owns
setup, OAuth, private credentials, live selected contracts and dispatch. The renderer uses the
existing engine RPC and `window.atlas.openSignIn`; it never contacts MCP endpoints directly.
Untrusted contracts do not grant authority. Established scoped reads can run; generic custom
mutations always retain exact review. Compose helpers only read, routines require accepted
custom connection IDs, and connecting creates no monitoring. A changed or removed tool
invalidates a card's review; a Reconnect that kept the tool doesn't, and a sign-in that changes
while a call runs stops it. Verify through the real engine API with scripted provider
HTTP, renderer flows and the public transport boundary; keep scripted and live evidence distinct.

An MCP App card (`app/cards/McpAppCard.tsx`, under the reply beside Connect cards, an asked card
from `mcp_app.list` kept live by `mcp_app.card`, with the page it shows) shows the app in a frame sandboxed
`allow-scripts allow-pointer-lock` with no referrer, on the sealed page main serves with
`window.atlas.pages.serveApp` (`main/sealed-pages.ts`: the sealed policy opened to exactly the
https origins the app declared; main checks them again, and keeps app pages apart from its other
sealed pages, on an address of their content so one app's cards share it: a page waiting for a
frame stays until each frame has loaded it, or five minutes, and the newest 64 loaded stay for a
frame that reloads). `app/cards/mcp-app-host.ts` answers its frame alone:
`ui/initialize` (inline, the app's theme), the tool's input and its CallToolResult unchanged
once it is ready, a height up to 800 px, and a link (`window.atlas.links.open`) or a tool call
(`mcp_app.call_tool`) only right after the user's click in it (the window activated with the frame
focused, as Canvas replies are read). A card's calls run one at a time, `MOST_CALLS_PER_CLICK` per
click: the click is spent until its activation runs out and another click activates the window. The website's `serveApp` refuses, and its card says
apps show in Atlas on the computer.
