# Atlas Backend, Cloud Computer, Skills & Docs — Exhaustive Code-Verified Inventory

**Audit Date:** 2026-12-15
**Repository:** `esoteria-hq/atlas`
**Scope:** `atlas/`, `cloud_computer/`, `skills/`, `docs/` (verified directly from live Python/JSON/Markdown code — not outdated comparison docs).

---

## Executive Summary & Exact Headline Counts

| Dimension | Exact Count | Breakdown & Canonical Source |
|---|---:|---|
| **First-Class Connector Definitions** | **91** | **28** native (`atlas/native_connectors.py`: 27 tiled + `custom_mcp`) + **63** apps table (`atlas/apps.py`: **50 active** + **13 switched off** for ToS/policy) |
| **Active Connectors-Page Tiles** | **77** | 27 tiled native + 50 active apps (`atlas/api/connectors.py`). Note: 4 native finance connectors (`stripe`, `link`, `quickbooks`, `ramp`) default to `finance_switch=False` unless enabled in `config.yaml`. |
| **Hosted MCP Catalog Presets** | **214** | Across **204 unique services** & **8 categories** (`atlas/hosted_mcp_catalog.py`). All 214 enabled by default on self-hosted; only **`granola`** (`starts_on=True`) enabled by default on hosted. |
| **Local OS / Device Bridges** | **10** | `apple_notes`, `imessage`, `mac_files`, `mac_commands`, `mac_apps`, `mac_screen_control`, `mac_contacts`, `apple_mail`, `obsidian`, `mac_glances` (`atlas/devices/devices.py`). |
| **Total Named Integrations** | **314** | 27 tiled native + 63 apps table + 214 hosted MCP presets + 10 local device connectors (+ unlimited Custom HTTP/Tailscale & local `stdio` MCP servers + built-in keyless research: Hacker News, Polymarket, RSS/Atom feeds, Web Search/Fetch). |
| **Registered Agent Tools** | **309** | Across **17 namespaces** (`atlas/tools/registry.py`) and **20 named toolsets** (`atlas/tools/toolsets.py`), plus dynamic tool discovery (`GetDynamicTools`/`CallDynamicTool`) and per-app/MCP dynamic actions. |
| **Approval / Action Card Kinds** | **21** (23 wire) | **21** `CardKind`s across 5 families (`atlas/card_kinds.py`); **23** wire `CardBody` variants (`atlas/api/contracts/approval_bodies.py`, splitting `credits.app_action` and `tool.request`). |
| **Info Card Kinds** | **7** | `headline`, `product`, `shipment`, `place`, `flight`, `hotel`, `reservation` (`atlas/api/contracts/info_cards.py`). |
| **Other Special Chat Cards / Widgets** | **10+** | `SendToUser` widget (options question), `ConnectCard`, `McpAppCard` (sealed iframe), `CodingJobCard`, `ModelSetupCard`, `SecureForm`, `LoginCard` / `RequestTakeOver`, `SecretRequest`, `ResultCard`, `Canvas` / `Doc` / `VoiceMemo`. |
| **Bundled Skills** | **1,165** | Every directory in `skills/` with `SKILL.md` (`atlas/skills/catalog.py`), plus personal skills (`UpdateSkill` / `skill.save` / overlays). |
| **Subagent & Background Types** | **9 + 4** | **9** callable `SubagentType`s (`executor`, `clone`, `knowledgeWork`, `computerUse`, `userComputerUse`, `watchVideo`, `videoReview`, `listenAudio`, `proactiveResearcher`) + **4** Coordinator `BackgroundType`s (`routineRun`, `openItemCheck`, `brief`, `financial`). |
| **Coding Agents Supported** | **4 + 7 ACP** | **4** built-in (`pi` [default], `atlas`, `claude_code` [config-gated], `codex` [config-gated]) + **7** open-source ACP presets (`opencode`, `openhands`, `qwen`, `hermes`, `kimi`, `goose`, `cline`) + up to **20** user-configured ACP harnesses (`atlas/coding_agent_kinds.py`). |
| **Routine Event Sources** | **19 + 15 GH** | **19** `RoutineEventSource` values + **15** `GitHubEvent` types + **5** `RoutineWatch` kinds (`page`, `feed`, `hacker_news`, `mail`, `web`). |

---

## 1. Connectors & Integrations

**Key files:** `atlas/native_connectors.py`, `atlas/apps.py`, `atlas/apps_*.py` (17 modules), `atlas/hosted_mcp_catalog.py`, `atlas/api/connectors.py`, `atlas/api/connections.py`, `atlas/connections/`, `atlas/integrations/custom_mcp.py`, `atlas/integrations/mcp_stdio.py`, `atlas/integrations/public_address.py`, `atlas/integrations/tokens.py`, `atlas/store/permission_levels.py`, `atlas/devices/devices.py`.

### 1.1 Native Connectors (`atlas/native_connectors.py` — 28 total: 27 tiled + `custom_mcp`)

Atlas maintains 11 Connectors-page shelves in fixed order (`SHELVES`): `crm`, `find_people`, `research`, `outreach`, `automation`, `finance`, `mail_and_calendar`, `chat`, `docs`, `projects`, `code`.

| Shelf | ID | Name | Auth (`connects_by`) | Built-in Desktop OAuth | Own App Guide | Finance Default | Admin Invite | Read / Write Capabilities |
|---|---|---|---|---|---|---|---|---|
| `mail_and_calendar` | `google` | Google | `sign_in` | Yes (`127.0.0.1` loopback) | Yes | — | No | Reads Gmail, Calendar, Drive, Docs, Sheets, Slides; drafts emails & invites; raw API via `RunGoogleMethod`. |
| `mail_and_calendar` | `microsoft` | Microsoft 365 | `sign_in` | Yes (`localhost` loopback) | Yes | — | No | Reads Outlook, Calendar, OneDrive, Contacts, To Do, OneNote, Teams; drafts emails & invites; raw Graph via `RunMicrosoftMethod`. |
| `chat` | `slack` | Slack | `sign_in` | Yes (PKCE via `esoteria.ai/api/slack/return`) | Yes | — | No | Reads channels & messages; sends/edits/deletes/reacts/sets status. |
| `crm` | `hubspot` | HubSpot | `sign_in` | No | Yes | — | No | Reads contacts, companies, deals, activity; proposes record changes. |
| `crm` | `salesforce` | Salesforce | `sign_in` | No | Yes | — | No | Reads contacts, accounts, opportunities, activity; proposes record changes. |
| `crm` | `pipedrive` | Pipedrive | `sign_in_or_key` (`x-api-token`) | No | No | — | No | Reads people, orgs, deals, activity; proposes record changes. |
| `find_people` | `apollo` | Apollo | `sign_in` | No | No | — | No | Reads people, companies, contacts, credits; email lookups (spends credits). |
| `research` | `clay` | Clay | `key` (+ `function_id`, `credits_per_company`) | No | No | — | No | Runs user's Claygent research function & reads credit balance (spends credits). |
| `research` | `reddit` | Reddit | `sign_in` | No | No | — | No | Read-only public discussions (requires Reddit commercial approval). |
| `research` | `xquik` | Xquik | `key` | No | No | — | No | Read-only public X posts/threads via third-party credit provider. |
| `research` | `x_official` | X official | `key` (+ `recent`/`archive` entitlements) | No | No | — | No | Read-only public X posts, users, timelines via official bearer token. |
| `research` | `youtube` | YouTube Data API | `key` (+ Google `project` ID) | No | No | — | No | Read-only public channels, videos, playlists, comments (project quota). |
| `research` | `scrapecreators` | ScrapeCreators | `key` (+ TikTok/LinkedIn/YouTube toggles) | No | No | — | No | Read-only public TikTok, LinkedIn, YouTube transcripts (credit-bounded). |
| `outreach` | `instantly` | Instantly | `key` (+ `crm_recording` flag) | No | No | — | No | Reads campaigns, analytics, replies; drafts/launches campaigns (on approval). |
| `finance` | `stripe` | Stripe | `sign_in_or_key` (restricted key) | No | No | `False` | **Yes** | Reads customers, invoices, charges, refunds, disputes, subs, balance; drafts invoice/customer/refund/sub writes. |
| `finance` | `link` | Link (Stripe) | `sign_in` | No | No | `False` | No | Reads saved cards & agent spend limits; fills checkout purchases (US/CA, requires user Allow in Link + passkey). |
| `finance` | `quickbooks` | QuickBooks | `sign_in` | No | Yes | `False` | **Yes** | Reads customers, invoices, payments, items, reports; drafts customers/invoices & emails invoices. |
| `finance` | `xero` | Xero | `sign_in` | No | Yes | `True` | No | Reads contacts, invoices, payments, reports; drafts contacts/invoices & emails invoices. |
| `finance` | `ramp` | Ramp | `sign_in` | No | No | `False` | No | Reads transactions, reimbursements, trips, cards, funds; drafts memos, reimbursements, card lock/unlock, trips, Agent Card purchases. |
| `finance` | `brex` | Brex | `sign_in` | No | No | `True` | No | Reads expenses, cards, limits, trips, accounts; drafts memos, attendees, receipts. |
| `finance` | `mercury` | Mercury | `sign_in` | No | No | `True` | No | Read-only bank accounts, balances, transactions, cards, invoices, customers. |
| `finance` | `expensify` | Expensify | `sign_in` | No | No | `True` | No | Read-only expenses, reports, reimbursements, receipts, trips. |
| `finance` | `navan` | Navan | `sign_in` | No | No | `True` | No | Read-only trips, travel, expenses, spend by vendor/category. |
| `docs` | `figma` | Figma | `sign_in_or_key` (`X-Figma-Token`, `figd_`) | No | Yes | — | No | Reads design files/frames, exports nodes; comments & replies (no native canvas editing). |
| `docs` | `notion` | Notion | `sign_in_or_key` (`ntn_`/`secret_`) | No | Yes | — | No | Reads shared pages/blocks/databases; creates, appends, edits pages. |
| `code` | `linear` | Linear | `sign_in_or_key` (`lin_api_`, bare header) | Yes (`localhost:8700-8705` PKCE) | Yes | — | No | Reads issues, projects, comments; creates/edits issues, projects, comments. |
| `code` | `github` | GitHub | `sign_in_or_key` (`github_pat_`/`ghp_`) | Yes (RFC 8628 Device Flow `repo`, `read:org`) | No | — | No | Reads repos, PRs, issues, code, CI; creates issues/labels/PRs/comments; clones/publishes branches for coding jobs. |
| *(none)* | `custom_mcp` | Custom MCP | `sign_in` / bearer / anonymous / stdio | No | No | — | No | Untiled slot powering all Hosted MCP Catalog entries, user-added HTTP/HTTPS MCP servers, and local `stdio` MCP servers. |

### 1.2 Apps Table (`atlas/apps.py` — 63 total: 50 active, 13 switched off)

Defined across 17 data-only modules (`apps_crm.py`, `apps_find_people.py`, `apps_find_people_api.py`, `apps_research.py`, `apps_research_apis.py`, `apps_outreach.py`, `apps_automation.py`, `apps_mail_and_calendar.py`, `apps_docs.py`, `apps_projects.py`, `apps_web_apis.py`, `apps_dataverse.py`, `apps_books.py`, `apps_mail_knowledge_apis.py`, `apps_twilio.py`, `apps_whatsapp.py`, `apps_zoho.py`, `apps_launch_connectors.py`).

#### Active Apps (50)

| Shelf | Active Connectors (ID, Auth, Transport) |
|---|---|
| `crm` (8) | **Attio** (`attio`, OAuth, MCP), **Close** (`close`, OAuth, MCP), **folk** (`folk`, OAuth, MCP), **Streak** (`streak`, OAuth, MCP), **Copper** (`copper`, OAuth/Esoteria app, API), **Nutshell** (`nutshell`, API key, API), **Microsoft Dataverse** (`dataverse`, OAuth, API), **Zoho CRM** (`zoho_crm`, OAuth, API) |
| `find_people` (9) | **Hunter** (`hunter`, OAuth, MCP), **Prospeo** (`prospeo`, OAuth, MCP), **RocketReach** (`rocketreach`, OAuth, MCP), **Anymail Finder** (`anymailfinder`, OAuth, MCP), **Findymail** (`findymail`, OAuth, MCP), **SignalHire** (`signalhire`, API key bearer, MCP), **Tomba** (`tomba`, OAuth self-registered, API), **Icypeas** (`icypeas`, API key, API), **Blitz** (`blitz`, API key, API) |
| `research` (9) | **TheirStack** (`theirstack`, OAuth, MCP), **Store Leads** (`storeleads`, OAuth, MCP), **Coresignal** (`coresignal`, API key, API), **Monid** (`monid`, OAuth, API — $0 read-only allowlist), **Treg** (`treg`, OAuth, MCP), **Firecrawl** (`firecrawl`, API key, API), **Exa** (`exa`, API key, API), **Apify** (`apify`, API key, API), **Bright Data** (`bright_data`, API key, API) |
| `outreach` (5) | **Mailgun** (`mailgun`, API key, API), **AgentMail** (`agentmail`, API key, API), **Twilio** (`twilio`, API key + Account SID + Auth Token, API — SMS only), **WhatsApp Business** (`whatsapp_business`, system-user token + WABA/Phone/App Secret, API), **LinkedIn Publishing** (`linkedin_publish`, OAuth, API) |
| `automation` (4) | **n8n** (`n8n`, `address_then_sign_in`, MCP), **Okta** (`okta`, API key, API), **Gusto** (`gusto`, OAuth, MCP), **X** (`x`, OAuth, MCP) |
| `mail_and_calendar` (1) | **Calendly** (`calendly`, OAuth, MCP) |
| `docs` (6) | **Dropbox** (`dropbox`, OAuth, MCP), **Gamma** (`gamma`, OAuth, MCP), **Canva** (`canva`, OAuth, MCP), **Miro** (`miro`, OAuth, MCP), **Glean** (`glean`, API key, API), **DocuSign** (`docusign`, OAuth, MCP) |
| `projects` (7) | **Atlassian** (`atlassian`, OAuth, MCP), **Asana** (`asana`, OAuth, MCP), **monday.com** (`monday`, OAuth, MCP), **ClickUp** (`clickup`, OAuth, MCP), **Todoist** (`todoist`, OAuth, MCP), **Airtable** (`airtable`, OAuth, MCP), **Zoho Desk** (`zoho_desk`, OAuth, API) |
| `finance` (1) | **Zoho Books** (`zoho_books`, OAuth, API) |

#### Switched-Off Apps (13 — blocked in code & custom MCP host checks due to vendor ToS/policy reviews)
- **CRM (4):** `dayai` (Day.ai), `affinity` (Affinity), `activecampaign` (ActiveCampaign), `intercom` (Intercom)
- **Find People (6):** `lusha` (Lusha), `leadmagic` (LeadMagic), `dropcontact` (Dropcontact), `bouncer` (Bouncer), `fullenrich` (FullEnrich), `zerobounce` (ZeroBounce)
- **Research (1):** `explorium` (Explorium)
- **Outreach (1):** `smartlead` (Smartlead)
- **Mail & Calendar (1):** `fireflies` (Fireflies)

### 1.3 Hosted MCP Catalog (`atlas/hosted_mcp_catalog.py` — 214 presets, 204 unique services)

Auth breakdown: **204 `oauth`**, **6 `bearer`** (`smartsheet`, `render`, `sonatype-cursor-plugin`, `superagent`, `readme`, `wrike`), **4 `anonymous`** (`infobip-mcp--infobip-search`, `infobip-mcp--infobip-deep-research`, `godaddy`, `excalidraw`).
Availability: All 214 are enabled by default on **self-hosted Atlas** (unless listed in `hosted_mcp.disabled`); on **hosted Atlas**, only **`granola`** (`starts_on=True`, also carries `meeting_notes` tool declaration) starts on by default until enabled in `hosted_mcp.enabled`.

- **automation (18):** Adapter (`adapter-mind`), Artie (`artie`), Atlan (`atlan`), Composio (`composio`), DataGrout (`datagrout`), Executor (`executor`), Gumloop (`gumloop`), IFTTT (`ifttt`), Kody (`kody`), Mainframe (`mainframe`), Manufact (`manufact`), Modem (`modem`), Opsera (`opsera-devsecops`), Orthogonal (`orthogonal`), Spacefast (`spacefast`), Subtext US (`subtext--subtext`), Subtext EU (`subtext--subtext-eu1`), Zapier (`zapier`).
- **communications (25):** Ando (`ando`), Basecamp (`basecamp`), beehiiv (`beehiiv`), Bird (`bird`), Brevo (`brevo`), Buffer (`buffer`), ClickFunnels (`clickfunnels`), Customer.io (`customer-io`), Fastio (`fast-io`), Infobip messaging (`infobip-mcp--infobip-message`), Infobip search (`infobip-mcp--infobip-search`, anon), Infobip deep research (`infobip-mcp--infobip-deep-research`, anon), Infobip Observe (`infobip-mcp--infobip-observe`), Kit (`kit`), Klaviyo (`klaviyo`), Knock (`knock`), MailerLite (`mailerlite`), Migma (`migma`), Nitrosend (`nitrosend`), Plain (`plain`), postiz (`postiz`), Quo (`quo`), Resend (`resend`), Superhuman Mail (`mcp-mail`), Zernio (`zernio`).
- **data (18):** Adaption (`adaption`), Aleph (`aleph`), Amplitude (`amplitude`), Basedash (`basedash`), Braintrust (`braintrust`), ClickHouse (`clickhouse-cursor-plugin`), Fullstory (`fullstory`), Grafana Cloud (`grafana-cloud-mcp`), Hex (`hex`), Hugging Face (`huggingface-skills`), Pendo (`pendo-analytics`), PostHog (`posthog`), Postman (`postman`), prisma (`prisma`), Roboflow (`roboflow`), Semrush (`semrush`), Smartsheet (`smartsheet`, bearer), Statsig (`statsig`).
- **design (28):** 21st.dev (`21st`), Cartesia (`cartesia`), Descript (`descript`), ElevenLabs (`elevenlabs`), fal (`fal-ai`), Framer (`framer`), HeyGen (`heygen`), Higgsfield (`higgsfield`), HTML/CSS to Image (`html-css-to-image`), invideo (`invideo`), Krea (`krea`), Magic Patterns (`magic-patterns`), MagicPath (`magicpath`), Mobbin (`mobbin`), Mural (`mural`), Mux (`mux`), OpusClip (`opusclip`), Pascal (`pascal-agent-skills`), PicsArt (`picsart`), QuiverAI (`quiverai`), Refero (`refero`), Restream (`restream`), Riverside (`riverside`), Runway (`runway`), Runway Dev (`runway-api`), Slides.com (`slides`), Streamline Icons (`streamline-icons`), Wonder (`wonder`).
- **engineering (40):** Bitrise (`bitrise`), Buildkite (`buildkite`), CircleCI (`circleci`), Cisco ThousandEyes (`thousandeyes`), Clerk (`clerk`), Cloudflare (`cloudflare`), Dash Security (`dash`), DigitalOcean (`digitalocean`), Floot (`floot`), GitLab (`gitlab`), GoDaddy (`godaddy`, anon), IcePanel (`icepanel`), incident.io (`incident-io`), Jam (`jam`), LaunchDarkly feature flags (`launchdarkly--launchdarkly-feature-management`), LaunchDarkly AI Configs (`launchdarkly--launchdarkly-ai-configs`), Lightrun (`lightrun-ai`), Lovable (`lovable`), Macaly Cloud (`macaly-code`), Meticulous (`meticulous`), Mintlify (`mintlify-cursor-plugin--mintlify-admin`), Neon Postgres (`neon-postgres`), PlanetScale (`planetscale`), Railway (`railway`), Render (`render`, bearer), Replit (`replit`), Resolve AI (`resolve-ai`), Revyl (`revyl`), Scandit (`scandit-sdk`), Sentry (`sentry`), Sonatype (`sonatype-cursor-plugin`, bearer), Supabase (`supabase`), Superagent (`superagent`, bearer), TierZero (`tierzero`), Token Security (`token-security`), Tuist (`tuist`), Turso (`turso`), Upstash Redis (`upstash`), Vercel (`vercel`), WorkOS (`workos`).
- **productivity (61):** AirOps (`airops`), Allo (`allo`), Ashby (`ashby`), AthenaHQ (`athenahq`), ChatPRD (`chatprd`), Circleback (`circleback`), Cloudinary assets (`cloudinary--cloudinary-asset-mgmt`), Cloudinary settings (`cloudinary--cloudinary-env-config`), Cloudinary metadata (`cloudinary--cloudinary-smd`), Coda (`coda`), Contracko (`contracko`), Craft (`craft`), Envoy (`envoy`), Excalidraw (`excalidraw`, anon), Extend (`extend`), Falconer (`falconer`), Fathom (`fathom`), Feishu (`feishu`), Flexport (`flexport`), Freight Right (`freightright`), GitBook (`gitbook`), GitHits (`githits`), **Granola** (`granola`, `starts_on`, `meeting_notes`), Greenhouse (`greenhouse`), Guru (`guru`), Kapa (`kapa`), Lark (`lark`), Listen Labs (`listen-labs`), Mem (`mem`), Mem0 (`mem0`), Otter.ai (`otter`), Perspective AI (`perspective-ai`), Pi Security (`pi-security`), Plaud (`plaud`), Profound (`profound`), QRStuff (`qrstuff-mcp-server`), Raisely (`raisely`), Read AI (`read-ai`), ReadMe (`readme`, bearer), Readwise (`readwise`), RevenueCat (`revenuecat`), Ryze AI (`ryze-ai`), Sanity (`sanity`), SenseLab (`senselab`), Speko (`speko`), SuperMe (`superme`), TinyFish (`tinyfish`), Trello (`trello`), TubeAlfred (`tubealfred-youtube`), Typeform (`typeform`), Upwork (`upwork`), UserTesting (`usertesting`), Vertiso Memory (`vertiso-memory`), Vexo (`vexo`), Webflow (`webflow`), Windmill HR (`windmill-hr`), Wispr Flow (`wispr-flow`), Wix (`wix`), WordPress.com (`wordpress-com`), Workable (`workable`), Wrike (`wrike`, bearer).
- **research (10):** Ahrefs (`ahrefs`), Context.dev (`context-dev`), Context7 (`context7`), Daloopa (`daloopa`), S&P Global (`sp-global`), Tavily (`tavily`), You.com search (`you--you`), You.com finance (`you--you-finance`), You.com research (`you--you-research`), You.com discover (`you--you-discover`).
- **sales (14):** Amplemarket (`amplemarket`), Cello (`cello`), Clarify (`clarify`), Clearskies (`clearskies`), Crustdata (`crustdata`), Gojiberry AI (`gojiberry`), Gong (`gong`), Harmonic (`harmonic`), Juicebox (`juicebox`), Landbase (`landbase-agent-plugins`), Monaco (`agent-plugins`), Outreach (`outreach`), Simmie (`simmie`), ZoomInfo (`zoominfo`).

### 1.4 Local Device Bridges (`atlas/devices/devices.py` — 10 connectors)
Desktop apps connect outbound over a WebSocket device line (`atlas/devices/devices.py`, `local_folders.py`, `windows_folders.py`) and advertise switched-on connectors:
1. `apple_notes` (Apple Notes — read/create/append)
2. `imessage` (iMessage — search/read/list/attachments/send)
3. `mac_files` (Files — search/list/read/open/edit; works on macOS, Windows, and engine-local Linux via `ENGINE_DEVICE_ID`)
4. `mac_commands` (Commands — run/check/stop shell commands + coding jobs on macOS/Linux)
5. `mac_apps` (Apps — background AX/UI control of desktop apps)
6. `mac_screen_control` (Full-screen control — foreground desktop input under time-limited per-task `ScreenLeases`)
7. `mac_contacts` (Contacts — lookup)
8. `apple_mail` (Apple Mail — search/read/draft)
9. `obsidian` (Obsidian — search/read/create/append/edit vault notes)
10. `mac_glances` (Glances — ambient front-window text capture, stored on user's server; also powers "Open on N days in the past month" connector suggestions in `atlas/api/connectors.py`)

### 1.5 Custom MCP, Local `stdio` MCP, Tailscale, Token Refresh & Tool Filtering
- **Custom HTTP MCP (`atlas/integrations/custom_mcp.py`, `public_address.py`):**
  - Hosted Atlas enforces `PublicOnly` (HTTPS only, DNS-pinned `PublicTransport` to prevent DNS rebinding, blocks loopback/RFC1918/Tailscale/CGNAT/link-local/6to4/NAT64).
  - **Self-hosted Atlas** (`allow_loopback_endpoints=True`) uses `LocalOrPublic`: permits HTTP/HTTPS to **public, loopback (`127.0.0.1`/`localhost`), RFC1918 LAN, and Tailscale/CGNAT (`100.64.0.0/10`)** endpoints while still blocking link-local metadata (`169.254.0.0/16`, `fe80::/10`), multicast, and unspecified IPs.
  - Rejects credential query params (`token`, `api_key`, `bearer`, etc.) in URLs; enforces max **500 tools**, max 256-char tool names, max 20k-char descriptions, JSON Schema Draft 2020-12 validation with local-only `$ref`, max **1 MiB** total definitions, and scans definitions for leaked secrets.
  - Supports **MCP Apps** (`atlas/api/contracts/mcp_apps.py`): tool results can attach sandboxed HTML UIs rendered in a sealed iframe with strict CSP (`connect_domains`, `resource_domains`) and click-gated (`user_activated=True`) read-only tool callbacks.
- **Local `stdio` MCP (`atlas/integrations/mcp_stdio.py`):** Self-hosted only (`local_stdio_mcp`). Executes binary directly without shell (`create_subprocess_exec`), strips host env down to a safe allowlist (`_SAFE_INHERITED_ENV`, blocking `ATLAS_VAULT_KEY`/`ATLAS_HOME`), injects sealed per-connection env vars, speaks JSON-RPC 2.0 over stdin/stdout (2 MiB line cap, 20s timeout, spawns per call/list and tears down cleanly).
- **Tailscale Remote Engine Access (`atlas/connect_command.py`, `atlas/cli.py`):** `atlas connect --tailscale` detects local Tailscale IPv4 (`tailscale ip -4`) and generates a connect code for remote desktop pairing over Tailscale/LAN/SSH.
- **Token Refresh & Re-Auth UX (`atlas/integrations/tokens.py`, `atlas/api/connections.py`, `atlas/api/connection_holds.py`, `atlas/api/stuck_connections.py`):**
  - OAuth tokens and API keys are stored as 0600 JSON files inside the 0700 `credentials/` folder, sealed with **AES-256-GCM** using HKDF-derived keys from `ATLAS_VAULT_KEY`, with per-connection lock files preventing concurrent refresh races.
  - Failed/revoked tokens transition connections to `needs_reconnect` with structured `sign_out_reason`, `blocked_products`, Google Security Checkup help links on repeat revocations, and held-work tracking (`connection_holds.py` counts held cards, failed cards, and paused runs waiting on reconnect; `stuck_connections.py` proactively notifies/recovers).
  - Disconnect (`remove_connection`) attempts upstream token revocation, deletes tokens/registrations, and supports `forget=True` (Google-only) to atomically purge all read Google data.
- **Tool Filtering & Per-Action Permissions (`atlas/store/permission_levels.py`, `atlas/api/permission_level_handlers.py`):**
  - Every connected account action has: `enabled` toggle, `level` (`always_allow` | `auto_review` | `needs_approval`; default `auto_review`), and `drafts_off` boolean (default `False` — drafts shown before sending).
  - For Custom & Hosted MCP connections, discovered tools default to **disabled** (`enabled=False`) until explicitly toggled on by user click; if a server's tool schema changes on refresh (`custom_mcp.refresh`), the changed tool is automatically switched off again. Only user clicks can mutate `permission_levels` (never agent tools).

---

## 2. Tools, Action Decisions & Permissions

**Key files:** `atlas/tools/registry.py`, `atlas/tools/toolsets.py`, `atlas/tools/action_decision/`, `atlas/approvals/`, `atlas/authority.py`, `atlas/decision_models.py`, `atlas/credential_*.py`, `atlas/vault_*.py`, `atlas/store/vault.py`, `atlas/store/passkeys.py`.

### 2.1 Complete Tool Inventory (309 Registered Tools across 17 Namespaces)

| Namespace | Count | Tool Families & Capabilities |
|---|---:|---|
| `atlas` | 116 | Core chat (`SendToUser`, `ReactToMessage`, `AskUserQuestion`, `ShowInfoCards`), dynamic discovery (`GetDynamicTools`, `CallDynamicTool`), memory (`UpdateMemory`, `RecallMemory`, `ReadReferences`, `UpdateReference`, `SubmitUserFact`, `UpdateLessons`), Rolodex (`ReadRolodexIndex`, `SearchRolodex`, `ReadRolodexFile`, `UpdateRolodex`, `LeaveRolodexNote`, `SettleRolodexNote`, `ListRolodexHistory`, `ListRolodexLinks`, `FindRolodexRoutes`, `ReadRolodexUpload`), Canvas/Docs/Files (`WriteCanvas`, `EditCanvas`, `ReadCanvas`, `ListCanvases`, `SetCanvasData`, `SaveCanvasImage`, `WriteDoc`, `ReadDoc`, `ListDocs`, `WriteDocument`, `CheckDocument`, `GenerateImage`, `ShareFile`, `PublishFile`, `Read`, `WriteFile`, `EditFile`, `DeleteFile`, `SearchFiles`, `SearchPublishedFiles`, `ReadMessageFile`), Skills (`Skill`, `UpdateSkill`, `RunSkillHelper`), Subagents (`Task`, `CheckSubagent`, `MessageSubagent`, `StopSubagent`), Vault/Secrets (`ListVaultEntries`, `SaveVaultEntry`, `EditVaultEntry`, `DeleteVaultEntry`, `RequestSecret`, `RequestUserForm`, `RemapSecureFormFields`, `LeaveLoginCard`, `ReportSignedIn`), Routines/Proactive/Briefs (`UpdateRoutine`, `UpdateRoutineProgress`, `ReadRoutineSource`, `RewriteReportRoutine`, `GenerateBrief`, `ReadBrief`, `ReadBriefTranscript`, `SetBriefCategory`, `UpdateBriefNotes`, `UpdateOpenItems`, `UpdateStandingChecks`, `StartWakeUp`, `WriteRoundNote`, `PublishResultCard`, `PublishFirstDiscovery`, `ShowReport`, `DropReport`, `MarkReportStuck`), Campaigns & Sales (`LaunchCampaign`, `UpdateCampaign`, `ReadCampaign`, `RunCampaignStep`, `SendCampaignMessage`, `CheckCampaignMailbox`, `UpdateCampaignPerson`, `UpdateCampaignReply`, `CreateCampaignCrmNote`, `RecordCampaignInCrm`, `RetryCampaignCrmNote`, `SearchCampaignOutcomes`, `EditInstantlyCampaignQueue`, `FindApolloProspects`, `FindApolloEmails`, `RunClayResearch`, `SaveAppProspects`, `ReadProspectList`, `EditProspectList`), Glances/History (`SearchGlances`, `ReadGlance`, `SearchPastChats`, `ReadTranscript`, `ReadTrail`, `ReadRetainedSource`), Governance/Meta (`AskToConnect`, `GetConnectorStatus`, `SetConnectorInstructions`, `ProposeRuleChange`, `SetWritingFirst`, `GetUserVoice`, `ManagePlaybook`, `TodoWrite`, `ReadUiMap`, `ReportEnvironmentProblem`, `ListenToAudio`, `SubmitFinancialFindings`, `SearchFinancialFindings`, `DraftExternalMessage`). |
| `cloud-computer` | 47 | Browser automation (`OpenUrl`, `ReadPageElements`, `ReadPageText`, `SearchPage`, `FindPageElements`, `ListPageRegions`, `ReadPageRegion`, `ListElementOptions`, `ClickElement`, `ClickPoint`, `DragElement`, `DragPoint`, `TypeIntoElement`, `SelectOption`, `PressKey`, `ScrollPage`, `GoBack`, `MoveInHistory`, `WaitForPage`, `ManageBrowserTabs`, `AnswerPageDialog`, `AttachFileToElement`, `FetchPageFile`, `ListDownloads`, `SavePageAsPdf`, `ReadPageDiagnostics`, `LocatePageTarget`, `LookAtPage`, `RunBrowserCode`, `FillBrowserForm`, `ProposeElementClick`), desktop/screen (`Computer`, `Screenshot`, `OpenCloudComputerApp`, `RecordScreen`, `PublishScreenRecording`, `CaptureComputerAudio`, `RequestTakeOver`), terminal/files/coding (`Shell`, `AwaitShell`, `CopyToCloudComputer`, `DownloadFile`, `CodingAgent`), credential fills (`FillVaultLogin`, `FillSentValue`, `EnterSignInCode`, `UsePasswordManager`). |
| `research` | 34 | Web (`WebSearch`, `WebFetch`), Feeds (`ReadFeed`), Hacker News (`ListHackerNewsStories`, `SearchHackerNews`, `ReadHackerNewsItem`), Polymarket (`ListPolymarketEvents`, `ReadPolymarketItem`, `ReadPolymarketOrderBook`), Reddit (`SearchReddit`, `ReadRedditPost`, `ListSubredditPosts`), X official (`SearchX`, `ReadXPost`, `ReadXThread`, `ListXUserPosts`), Xquik (`SearchXquik`, `ReadXquikPost`, `ReadXquikThread`, `ListXquikUserPosts`), YouTube (`SearchYouTube`, `ReadYouTubeItem`, `ListYouTubePlaylistVideos`, `ListYouTubeComments`, `ReadYouTubeTranscript`), TikTok (`SearchTikTok`, `ReadTikTokProfile`, `ReadTikTokVideo`, `ListTikTokVideos`, `ListTikTokComments`, `ReadTikTokTranscript`), LinkedIn (`ReadLinkedInProfile`, `ReadLinkedInCompany`, `ListLinkedInCompanyPosts`). |
| `computer` | 32 | Cross-platform user computer bridge: files (`SearchComputerFiles`, `ListComputerFolder`, `OpenComputerFile`, `EditComputerFiles`, `ListChangedComputerDocuments`), commands (`RunComputerCommand`, `CheckComputerCommand`, `StopComputerCommand`), background single-app UI (`ListComputerApps`, `FindComputerApp`, `FocusComputerApp`, `WaitForComputerApp`, `ReadComputerAppState`, `LookAtComputerApp`, `ClickInComputerApp`, `DragInComputerApp`, `HoverInComputerApp`, `ScrollInComputerApp`, `TypeInComputerApp`, `PressKeyInComputerApp`, `SetComputerAppValue`, `PerformComputerAppAction`, `CheckComputerAppPermissions`), foreground full-screen (`LookAtComputerScreen`, `ClickComputerScreen`, `DragComputerScreen`, `MoveComputerScreen`, `ScrollComputerScreen`, `TypeOnComputerScreen`, `PressKeyOnComputerScreen`), meta (`ListMachines`, `FetchConnectedActivity`). |
| `mac` | 18 | iMessage (`ListIMessageConversations`, `SearchIMessages`, `ReadIMessageConversation`, `ReadIMessageActivity`, `OpenIMessageAttachment`, `SendIMessage`), Apple Mail (`SearchMacMail`, `ReadMacMail`, `DraftMacMail`), Apple Notes (`MacReadNotes`, `MacWriteNotes`), Mac Contacts (`FindMacContacts`), Obsidian (`SearchObsidian`, `ReadObsidianNote`, `CreateObsidianNote`, `AppendObsidianNote`, `EditObsidianNote`), file transfer (`CopyFromCloudComputer`). |
| `linear` | 9 | `SearchLinear`, `ReadLinearIssue`, `ReadLinearProject`, `ListLinearComments`, `CreateLinearIssue`, `EditLinearIssue`, `CreateLinearComment`, `CreateLinearProject`, `EditLinearProject`. |
| `slack` | 8 | `SearchSlack`, `ReadSlackConversation`, `FindSlackPeopleAndChannels`, `SendSlackMessage`, `EditSlackMessage`, `DeleteSlackMessage`, `ReactToSlackMessage`, `SetSlackStatus`. |
| `apps` | 7 | Generic connector bridge: `SearchAppActions`, `RunAppAction`, `EditCrmRecord`, `SearchConnectedFiles`, `ReadConnectedFile`, `UploadFile`, `ListMessagingEvents`. |
| `notion` | 7 | `SearchNotion`, `ReadNotionPage`, `ListNotionBlocks`, `FindNotionRows`, `CreateNotionPage`, `AppendNotionPage`, `EditNotionPage`. |
| `email` | 6 | `SearchEmailThreads`, `ReadEmailThread`, `SaveEmailDraft`, `SendEmail`, `FindContacts`, `ReadMeetingTranscript`. |
| `instantly` | 6 | `ListInstantlyCampaigns`, `ListInstantlyReplies`, `CreateInstantlyCampaign`, `LaunchInstantlyCampaign`, `SearchInstantlyMethods`, `RunInstantlyMethod`. |
| `figma` | 4 | `ReadFigmaFile`, `ListFigmaFileItems`, `DownloadFigmaNode`, `CreateFigmaComment`. |
| `finance` | 4 | `ListFinanceActions`, `RunFinanceRead`, `ProposeFinanceChange`, `RequestCardPurchase`. |
| `github` | 4 | `ListGitHubRepositories`, `CloneGitHubRepository`, `PublishGitHubBranch`, `CheckGitHubWrite`. |
| `calendar` | 3 | `ListCalendarEvents`, `FindFreeTime`, `EditCalendarEvent`. |
| `google` | 2 | `SearchGoogleMethods`, `RunGoogleMethod` (catalog-backed raw Google REST API). |
| `microsoft` | 2 | `SearchMicrosoftMethods`, `RunMicrosoftMethod` (catalog-backed raw MS Graph API). |

**20 Named Toolsets (`atlas/tools/toolsets.py`):** `chat` (233), `child` (238), `routine` (210), `brief` (208), `brief_discussion` (195), `discussion` (195), `proactive` (189), `wake_up` (187), `round` (182), `connection_assessment` (179), `compose` (178), `first_discovery` (177), `proactive_researcher` (38), `routine_dry_run` (38), `financial` (37), `rolodex_reading` (29), `sign_in` (24), `tidy_up` (22), `rolodex_check` (9), `coordinator` (7).

### 2.2 Shared Action Decision Pipeline & Safety Floor

Every tool call traverses a single deterministic decision path (`atlas/tools/action_decision/before_a_call.py` → `when_a_card_is_made.py` → `floor.py` → `carry_out.py`):

1. **Pre-call checks (`decide_call`):**
   - **Emergency Stop** (`store/emergency_stop.py`) — global kill switch.
   - **Context guards:** `research_authority` (financial read fence), `campaign_boundary`, `write_up_crm`, `coding_job_folders`, `unasked_money` (refuses unsolicited money/spend actions), `file_shares`.
   - **Per-account Permission Level check (`_permitted`):** Checks `permission_levels` (`off` → refused `switched_off`; prior Auto Review denial/lock → refused `denied`/`waiting`).
   - **Mac App & Full-Screen Lease gates:** `mac_app.use` card for unapproved desktop apps; `screen_control.lease` (click-only) for foreground desktop control.
   - **Duplicate / Repeat suppression:** `action_reviews.repeat`, `dismissed_repeats` (respects user dismissals & saved-to-drafts), `send_repeats` (24h dedupe).
   - **Live Evidence & Auto Review check:** Fetches live button/contract evidence and validates against `request_scope` + `authority.py` (`AuthorityChanged` ContextVar guard checked right before hitting any external system).
   - **Auto Review Gate (`auto_review_gate.py` + `atlas/harness/auto_review.py`):** An independent reviewer model evaluates actions under `auto_review` level (or blocks suspicious/out-of-scope shell/browser/API actions into an `auto_review.action` card).
2. **Hard-Coded Safety Floor (`atlas/tools/action_decision/floor.py`):** Fixed in code regardless of user settings (`always_allow` or `drafts_off` CANNOT bypass):
   - **Money, credits, purchases (`finance.buy`, `finance.write`, `credits.spend`):** Always require explicit click approval (`click_only=True`, spoken approvals never allowed); purchases via Ramp Agent Card or Link also require **WebAuthn/Passkey** verification (`atlas/store/passkeys.py`) and Link wallet Allow tap.
   - **Mass sends / attachments / private links:** Sends to `> 10` recipients (`MANY_PEOPLE = 10`), Slack `@here`/`@channel`/`@everyone`, any attachment/file, any private-file link (`docs.google.com`, `drive.google.com`, `sharepoint.com`, `dropbox.com`, `notion.so`, URL shorteners), non-iMessage SMS fallback, or campaign launches (`instantly.send`, `app.launch`, `emails_a_list`) always keep their card.
   - **Destructive / permanent / access changes:** Permanent deletes (`Effects.deletes_for_good`, Slack delete, Rolodex/Vault delete, calendar cancel, Finder/Windows permanent-delete hotkeys), file/permission sharing (`Effects.access_change`), website checkout/pay/delete/admin buttons (`_SITE_FLOOR`), and destructive CLI logins (`gh`/`glab` delete/archive/visibility/permissions, `npm unpublish/access`, inline unreadable code `python -c`/`node -e`/encoded PowerShell on user computer) are blocked or forced onto cards.
   - **Subagent isolation (`kept_from_subagents`):** Subagents can NEVER send messages, launch campaigns, spend credits/money, or show approval cards directly; their proposed cards are `Withheld` and returned to the main agent (except `computerUse` site sends that hit the floor, which escalate via `WaitsInParentChat`).

### 2.3 Vault, Keychain & Credential Handling
- **Vault (`atlas/store/vault.py`, `atlas/vault_*.py`):** Stores user contact profiles (`ContactDetails`) and website logins (`LoginDetails`, including generated passwords via `vault_passwords.py` and TOTP 2FA secrets via `vault_totp.py`). Every row is sealed whole with **AES-256-GCM** using HKDF-derived keys from `ATLAS_VAULT_KEY` (loaded from macOS login Keychain or profile key file; supports encrypted Vault backups via `vault_backup.py`).
- **Private Fill & Redaction (`atlas/credential_values.py`, `atlas/credential_privacy.py`, `atlas/credential_logging.py`, `atlas/secure_form_fields.py`):** All loaded secrets are registered in an in-memory redactor so model prompts, tool outputs, logs, and campaign plans never expose plaintext credentials. Website logins and checkout cards are filled directly inside the cloud computer via `FillVaultLogin` / `UsePasswordManager` / `browser_private_input` without the LLM ever seeing the secret values.

---

## 3. Cards & Structured Outputs (Backend)

**Key files:** `atlas/card_kinds.py`, `atlas/document_models.py`, `atlas/api/contracts/approval_bodies.py`, `info_cards.py`, `connect_cards.py`, `mcp_apps.py`, `coding_jobs.py`, `model_setup_cards.py`, `secure_forms.py`, `canvases.py`, `docs.py`, `briefs.py`, `meetings.py`, `atlas/tools/send_to_user.py`.

### 3.1 Approval & Action Cards (`atlas/card_kinds.py` — 21 `CardKind`s / 23 Wire `CardBody` Types)

| Family | `CardKind` (Wire `CardBody` kind) | Editable Fields | Click-Only? | Purpose |
|---|---|---|---|---|
| **Draft (5)** | `email.send` | `to`, `cc`, `bcc`, `subject`, `body`, `files`, `from_address` | No | Email draft (Google/Microsoft) with Save-to-Drafts & word-revision support. |
| | `calendar.change` | `title`, `start`, `end`, `attendees`, `location`, `description` | No | Calendar event create/update/cancel/respond. |
| | `slack.send` | `text`, `files` | No | Slack channel/DM message draft. |
| | `imessage.send` | `text`, `files` | No | Local Mac iMessage draft. |
| | `browser.send` | `fields` | No | Parked website form submission / send button press on cloud computer. |
| **Held Action (10 / 11 wire)** | `google.request` | — | No | Exact raw Google API request (`RunGoogleMethod`). |
| | `microsoft.request` | — | No | Exact raw Microsoft Graph request (`RunMicrosoftMethod`). |
| | `crm.change` | `stage`, `amount`, `close_date`, `next_step`, `title`, `phone`, `company`, `note` | No | HubSpot / Salesforce / Pipedrive record mutation. |
| | `notes.append` | `text` | No | Local Mac Apple Notes create/append (`MacWriteNotes`). |
| | `instantly.send` | — | No | Launch Instantly email campaign. |
| | `app.launch` | — | No | Launch third-party outreach/marketing campaign. |
| | `tool.action` (+ wire `tool.request`) | — | No | Generic held write across MCP/API/native tools (with recorded result). |
| | `auto_review.action` | — | No | Action blocked by Auto Review showing reason & override option. |
| | `mac_app.use` | — | No | Ask user permission to control a specific desktop app on their Mac. |
| | `screen_control.lease` | — | **Yes** | Per-task time-bounded foreground full-screen control grant. |
| **Payment (3 / 4 wire)** | `credits.spend` (+ wire `credits.app_action`) | `count` | **Yes** | Prospect enrichment / research / paid app action credit spend. |
| | `finance.write` | — | **Yes** | Stripe/QuickBooks/Xero/Ramp/Brex financial write (invoice, refund, memo, reimbursement, card lock). |
| | `finance.buy` | — | **Yes** | Checkout purchase via Ramp Agent Card or Stripe Link (passkey-protected). |
| **Rule (1)** | `rule.change` | — | **Yes** | Proposed add/update/remove to user's preferences/standing rules. |
| **Atlas Own (2)** | `skill.save` | — | No | Save new personal skill or update existing skill (from weekly skill review or Teach Atlas). |
| | `lessons.offer` | — | **Yes** | Offer to save learned operational lessons. |

### 3.2 Info Cards (`atlas/api/contracts/info_cards.py` — 7 Kinds)
Shown beneath chat replies via `SendToUser(cards=[...])` (up to 5 per message; backend refuses replies that restate card content!) or `ShowInfoCards`:
1. `headline` (`title`, `source`, `url`, `published_at`, `why`)
2. `product` (`name`, `price`, `seller`, `url`, `rating`, `availability`)
3. `shipment` (`item`, `carrier`, `status`, `url`, `arrival`)
4. `place` (`name`, `category`, `location`, `url`, `rating`, `price_level`, `note`)
5. `flight` (`route`, `airline`, `departure`, `url`, `arrival`, `stops`, `price`, `confirmation`)
6. `hotel` (`name`, `location`, `dates`, `url`, `price`, `rating`, `confirmation`)
7. `reservation` (`venue`, `when`, `url`, `category`, `party_size`, `location`, `confirmation`)

### 3.3 Other Structured Chat Cards, Widgets & Artifacts
- **Interactive Question Widget (`SendToUser(type="widget")`):** 1–6 options (`label`, `value`, `description`, `style: default|primary|danger`), `multiSelect`, `allowCustom`, `dismissOnMoveOn`; ends the turn until answered.
- **Connect Card (`ConnectCard`):** Inline prompt to connect a missing/reauth connector, or paste an API key directly in chat (`connect_card.save_key`).
- **MCP App Card (`McpAppCard`):** Sealed iframe displaying an MCP server's interactive HTML app (`McpAppPage`) with tool input/result and click-gated read-only callbacks.
- **Coding Job Card (`coding_jobs` on `SendToUser`):** Live card (up to 10 grouped) showing job state, branch, diff summary, PR link, and saved artifacts.
- **Model Setup Card (`model_setup_cards.py`):** Inline model/API-key configuration prompt.
- **Secure Form (`secure_forms.py` / `RequestUserForm`) & Secret Request (`RequestSecret`):** Encrypted form to collect Vault contact/login fields or one-off secrets without exposing them to chat/LLM.
- **Take-Over / Login Card (`RequestTakeOver`, `LeaveLoginCard`):** Hands cloud computer browser screen to the user for SSO/2FA/passkey/captcha/manual sign-in.
- **Result Card (`PublishResultCard`) & First Discovery Card (`PublishFirstDiscovery`):** Proactive work outputs landing in Home's Today's Output / Activity.
- **Documents & Verified Office Artifacts (`atlas/document_models.py`):**
  - Structured specs for `.docx` / `.pdf` (`Block`: `paragraph`, `heading`, `table`, `page_break`, `image`), `.xlsx` (`Sheet` with rows, cells, formula verification `expected`, charts), `.pptx` (`Slide` with layout matching, placeholders, tables, native `SlideChart` [`column`, `bar`, `line`, `pie`], cropped pictures, speaker notes, plus `storyboard=True` mode), `.html` pages, and Markdown `Doc`s.
  - Independent post-generation `Verification` (`structure`, `content`, `layout`, `calculation`, rendered preview images via LibreOffice/visual check).
- **Canvases (`atlas/tools/canvases.py`, `atlas/api/canvas_pages.py`):** Server-compiled TypeScript/React interactive dashboards/memos rendered under strict nonce CSP (`sandbox allow-scripts`, `default-src 'none'`, `webrtc 'block'`, zero outbound network) with version history, live data bindings (`SetCanvasData`), and inline data-URI images (`SaveCanvasImage`).
- **Briefs & Meeting Write-Ups (`briefs.py`, `meetings.py`):** `BriefKind` = `morning`, `pre` (pre-meeting), `post` (post-meeting write-up with structured decisions, promises [`WhosePromise`, `PromiseDoer`, `PromiseFiled`], risks [`said`|`inferred`], and thumbs-up/down verdict).

---

## 4. Proactivity, Routines, Briefs, Check-ins & Triggers

**Key files:** `atlas/proactive/`, `atlas/config_proactivity.py`, `atlas/config_briefs.py`, `atlas/attention_command.py`, `atlas/api/background_loops.py`, `atlas/api/own_work.py`, `atlas/api/source_observers.py`, `atlas/api/brief_*.py`, `atlas/api/contracts/routines.py`, `atlas/routes/`.

### 4.1 Supervised Background Loops (`atlas/api/background_loops.py`, `atlas/api/own_work.py`)
All loops run under `BackgroundLoops` supervision with exponential restart backoff (`1s` → `300s` max), loop guardrails (`15 min`), and atomic `paused()` support (used by "Forget everything"):
- `source_observers` → spawns 4 sub-loops (`atlas/api/source_observers.py`): `source_production` (polls/ingests external changes), `source_admission` (runs ambient **Decision model** classifier → wakes Atlas), `stuck_connections` (monitors broken/reauth connections), `first_discovery` (first-time onboarding discovery scan).
- `briefs` (`brief_delivery.recover`): Morning briefs (default `06:00` local) and pre-meeting briefs (`brief_pre_lead`: `15_minutes`, `30_minutes`, `60_minutes`, or `day_before` [default: day-before for first external meetings, 60m for others]) + post-meeting write-ups after recordings finish.
- `linear_events` (`linear_events.recover`), `github_routines` (polling + event wake), `routine_rewrites`, `routine_descriptions`, `financial_research`, `teaching`, `task_recovery`, `rolodex_changes`, `computer_stages`, `closed_windows`, `hand_over_expiry`, plus relay/heartbeat loops when connected to the hosted gateway.
- **Hourly Rounds (`proactivity.rounds`):** Default `every_minutes: 60`, active `08:00`–`20:00` user local time. Sweeps sources that cannot push events, checks Open Items, and spawns Wake-ups (`origin="round"` or `origin="check"` for Open Item next-checks). Note: Rounds themselves bring NO approval cards (`LeftToCheck` defers actions to an Open Item check).
- **Comebacks (`atlas/api/comebacks*`, `atlas/harness/comeback_news.py`):** Returns to a chat thread when an unfinished waiting item or follow-up comes due.

### 4.2 Ambient Event Ingestion & Webhook Routes (`atlas/routes/`, `atlas/api/*_events.py`)
The engine exposes verified push/webhook routes (and `atlas/routes/broker.py` + `atlas/gateway/shared_doors.py` multiplex shared provider doors to profiles on hosted deployments, or relay over outbound WebSocket via `relay_broker.py` for self-hosted):
- `POST /events/google/{route}` (Gmail Pub/Sub, Calendar, Drive, Chat, Meet)
- `POST /events/graph/{route}` (Microsoft Graph subscriptions: mail, calendar, drive, Teams, transcripts)
- `POST /events/slack/{route}` (Signed Slack Events API)
- `POST /events/linear/{route}` (Signed Linear webhooks)
- `POST /events/github/{route}` (GitHub App webhooks)
- `POST /events/custom/{route}` (User-configured custom webhooks)
- `POST /events/twilio/{route}` & `GET/POST /events/whatsapp_business/{route}` (Inbound SMS & WhatsApp callbacks)

**Ambient Decision Filter (`atlas/decision_models.py`):** Before waking the full LLM on noisy app events, events pass through a configurable fast classifier (`off`, `llm`, `auto`, or dedicated provider: `openai`, `anthropic`, `perplexity`, `openrouter`, `gemini`, `deepseek`, `typesafe` [TypeSafe Jev], or `local` Ollama/LM Studio). Can score `ends_item` to automatically detect when an Open Item's `done_when` condition was met.

### 4.3 Routines (`atlas/proactive/scheduler.py`, `atlas/api/contracts/routines.py`)
- **4 Trigger Kinds:**
  1. `schedule`: 5-field cron in user's timezone (or explicit timezone), optionally paired with **5 `RoutineWatch` diff checkers** (`page` [public HTTPS page], `feed` [RSS/Atom], `hacker_news` [story/topic], `mail` [mailbox + sender filter], `web` [Perplexity web monitor]) — unchanged watches finish quiet with **zero LLM calls**.
  2. `once`: One-shot scheduled run at a specific timestamp.
  3. `event`: Fires on any of **19 `RoutineEventSource`s**: `linear.issue`, `slack.thread`, `mail.changed`, `business.changed`, `declared.changed`, `device.file`, `device.imessage`, `device.note`, `device.obsidian`, `google.calendar`, `google.drive`, `google.chat`, `google.meet`, `graph.mail`, `graph.calendar`, `graph.drive`, `graph.teams`, `graph.transcripts`, `custom.webhook`.
  4. `github`: Fires on **15 `GitHubEvent`s** (`pr-opened`, `pr-pushed`, `pr-merged`, `pr-closed`, `review-requested`, `review-approved`, `review-changes-requested`, `review-commented`, `pr-comment`, `inline-review-comment`, `review-thread-resolved`, `review-thread-unresolved`, `issue-assigned`, `ci-passed`, `ci-failed`) with `pr`, `user_allowlist`, and `ci_branch` filters (single-PR routines auto-delete on merge/close).
- **Execution Semantics:** Atomic occurrence deduplication, non-overlapping runs (bursts of events **attach** to a waiting run rather than flooding the queue), persistent per-routine memory (`routine_memory`), read-only **dry runs** (`routine_dry_run` toolset), lifecycle states (`active`, `paused`, `stopped`, `completed`, `expired`), and stuck-routine recovery (`connect`, `take_over`, `try_again`, `answer`).

### 4.4 Throttling, Attention Budget, Backoff & Pause/Resume
- **Bringing level (`config_proactivity.py`):** User chooses `quiet` (3 notices/day), `balanced` (default 10 notices/day), or `eager` (20 notices/day).
- **Writing First (`SetWritingFirst`):** User-configured quiet hours (`HH:MM`–`HH:MM`, supports overnight wrap) and custom daily notification cap; outside hours, unsolicited notices queue silently (`store/notifications.py`) while rounds/checks still run.
- **Deterministic Attention Budget (`proactivity.attention` + `atlas attention` CLI):**
  - Tracks declined topics (permanently suppressed until `atlas attention reopen <topic>`).
  - Unanswered offers (`unanswered_after_hours=24`) or declined offers trigger a **7-day cooldown** (`unanswered_cooldown_days`, `declined_cooldown_days`).
  - Default `cooldown_scope: category` (throttles only that category); `strict: true` enables global cooldown, rolling 24h ceiling (`max_unsolicited_per_24h=1`), and fail-closed working-hours gate.
- **Pause/Resume:** `proactivity.enabled: false` pauses source collection, proactive wakes, and rounds while keeping watermarks/receipts so resume catches up cleanly (`catchup_days=7`, max 30).

---

## 5. Memory, Context, Prompts, Voice-of-User & Skills

**Key files:** `atlas/memory/`, `atlas/your_voice/`, `atlas/harness/`, `atlas/skills/`, `skills/` (1,165 dirs), `atlas/store/rolodex_*.py`.

### 5.1 Memory Architecture (4 Distinct Layers)
1. **Hot Memory (`USER.md` & `MEMORY.md`, `atlas/memory/layout.py`, `consolidate.py`):**
   - Two structured Markdown files (4,000-char limit each) always injected into the prompt:
     - `USER.md`: `Name`, `What to call them`, `Timezone`, `Notes`, `Context`.
     - `MEMORY.md`: `Facts`, `How you sell` (**13 structured sales ICP fields**: `what_we_sell`, `who_buys`, `titles`, `the_ask`, `proof`, `do_not_contact`, `geography_language`, `channel`, `win`, `postal_address`, `customer_words`, `objections`, `why_us`), and `Preferences` (protected `stays=True`, 2,000-char cap — never archived so rules keep binding).
   - Every fact carries provenance comments (`<!-- evidence -->`, rendered to the model as `(you said in chat, Oct 30, 2026)`).
   - **Consolidation (`consolidate.py`):** Triggers once a file exceeds 75% capacity (`3,000 chars`) and ≥ 6 lines (24h cooldown); atomically merges near-duplicate lines and moves stale non-protected lines to **Archived memory** (`archive.py`) with full undo log (`log.py`) and Forget support (`forget.py`).
   - **Security scanning (`threats.py`, `credentials.py`):** Refuses prompt-injection threats and secrets/credentials from entering memory.
   - **Editing & Recall:** Editable by user in UI ("What Atlas knows") and by agent via `UpdateMemory`, `RecallMemory` (hybrid search + embeddings via `store/search_embeddings.py`), `SearchPastChats`, `ReadTranscript`, `ReadTrail`.
2. **Rolodex (`atlas/store/rolodex_*.py`):**
   - Per-person and per-company Markdown dossiers automatically enriched from email, calendar, meetings, Slack, iMessage, Mac Files, Glances, and CSV/LinkedIn uploads. Supports search, link graphs (`ListRolodexLinks`, `FindRolodexRoutes`), full edit history/undo, deal pages, touch logs, left-out/exclusion lists (`rolodex_forgotten.py` blocks messaging excluded recipients!), and notes (`LeaveRolodexNote`/`SettleRolodexNote`).
3. **Continual Harness State & Lessons (`atlas/memory/continual_harness.py`, `lessons.py`, `daily.py`):**
   - `memories/HARNESS_STATE.json` stores learned `harness_note`, `voice_rule`, `skill_overlay`, and `skill_trigger` entries (`candidate` → `global` → `archived`) governed by a two-phase CAS `refinement_ledger` with snapshot rollback and IDF-weighted digest rendering (`<learned_harness_notes>`).
   - Daily notes (`daily.py`) and user-approved Lessons (`lessons.offer` card).
4. **Your Voice (`atlas/your_voice/learn.py` → `YOUR_VOICE.md`):**
   - Automatically mines up to 20 user-sent emails (stripping quoted replies) + up to 10 edited drafts + 10 user revision instructions (`draft_revisions`) to extract style habits (openings, sign-offs, length, tone, punctuation, phrases). Refreshes every 30 days, on new mail connection, or incrementally after ≥ 3 edits/revisions (min 6h interval), or on demand.

### 5.2 Prompts, Context Caching & Multi-Provider LLM Support
- **Frozen Prompts (`atlas/harness/frozen_prompt.py`):** System prompt and pinned tool catalog are frozen per session on turn 1 to maximize provider prompt-cache hit rates; automatically re-rendered when prompt version/model changes or after **1 hour idle** (`IDLE_PREFIX_REFRESH_SECONDS = 3600`, injecting a superseding note).
- **Prompt Sizing (`PromptSize`):** `"full"` for cloud API/subscription providers; `"slim"` for local model servers (Ollama/LM Studio) to fit smaller context windows by moving non-core tools behind `GetDynamicTools`/`CallDynamicTool`.
- **Context Compression (`atlas/harness/compression.py`, `prune.py`):** Compacts long histories while preserving continuity across turns.
- **Language Model Providers (`atlas/model_providers.py` + `claude_subscription.py` / `codex_subscription.py`):**
  - 7 API/server providers: **OpenAI** (Responses API), **Anthropic** (Messages API), **OpenRouter**, **DeepSeek**, **Kimi** (Moonshot), **Google Gemini** (`generate-content`), and **Local model server** (OpenAI-compatible).
  - Plus **BYO Claude subscription** and **BYO ChatGPT/Codex subscription** OAuth flows, plus dedicated subagent provider overrides (`model_keys.saved_subagent`), separate **Embedding** (`embedding_models.py`, `local_embeddings.py`), **Image** (`image_models.py`), **Video** (`video_models.py`), **Audio** (`audio_models.py`), and **OCR** (`ocr_models.py`) models.

### 5.3 Skills System (`skills/` & `atlas/skills/`)
- **Exact Bundled Skill Count:** **1,165** skills in `skills/` (every subfolder has `SKILL.md`, plus 1 top-level `skills/README.md`).
- **Breakdown by Category:**
  - **101** `using-*` connector/tool guides (including 8 `using-hosted-mcp-<category>` guides covering the 214 catalog presets)
  - **35** `site-*` website automation guides (`site-booking`, `site-doordash`, `site-google-flights`, `site-bestbuy`, `site-facebook-marketplace`, etc.)
  - **~700+** deep vendor workflow packs (e.g., `posthog-*` 73, `twilio-*` 57, `elevenlabs-*` 42, `zoominfo-*` 35, `vercel-*` 33, `amplitude-*` 26, `webflow-*` 22, `render-*` 21, `clerk-*` 20, `glean-*` 20, `planetscale-*` 19, `cloudflare-*` 16, `postman-*` 16, `fal-*` 15, `mailgun-*` 15, `figma-*` 14, `notion-*` 14, `ramp-*` 14, `revenuecat-*` 14, `upstash-*` 14, `atlassian-*` 13, `stripe-*` 10, `firecrawl-*` 10, `agentmail-*` 9, `runway-*` 9, `airtable-*` 8, `dataverse-*` 8, `neon-*` 8, `sentry-*` 8, `slack-*` 8, etc.)
  - **~200+** domain/errand/sales/engineering/office/artifact skills (`slides`, `docx`, `xlsx`, `pdf`, `canvas`, `app-creation`, `flight-booking`, `accommodation-booking`, `restaurant-booking`, `food-ordering`, `grocery-shopping`, `shopping`, `orders-and-returns`, `event-tickets`, `babysit-a-pull-request`, `account-research`, `campaign`, etc.)
  - **3** `playbook` skills (`playbook-account-signals`, `playbook-watchlist`, `playbook-weekly-planner`); **1** `subagent_only` skill; **35** declare `requires_tools`.
- **Learning & Saving Personal Skills (`atlas/skills/management.py`, `security.py`, `atlas/approvals/skill_suggestions.py`):**
  - **YES — fully supported!** Users and Atlas can create/update personal skills (`personal:<name>`) via `UpdateSkill`, base64 package import (`management.install` with atomic swap, version check, symlink rejection, and prompt-injection/security scanner `security.problem`), per-skill enable/disable state, **overlays** (`OVERLAYS_DIR`), **Teach Atlas** (`teaching.py` recording demonstrations on the cloud computer), and **weekly skill review** (`skill_suggestions.py` automatically saves or proposes `skill.save` cards from repeated tasks/corrections, with Undo).

---

## 6. Coding Agents, App Builder & Cloud Computer

**Key files:** `atlas/coding_agent_kinds.py`, `atlas/coding_job_results.py`, `atlas/tools/coding_agent.py`, `atlas/cloud_computer_docker.py`, `atlas/cloud_computer_smolvm.py`, `atlas/smolvm_runtime.py`, `atlas/machines/`, `atlas/builder/`, `cloud_computer/cloud_computer/`.

### 6.1 Coding Agents (`atlas/coding_agent_kinds.py`)
- **4 Built-in Drivers:**
  1. **`pi`** (`DEFAULT_AGENT`) — open-source coding agent routed through Atlas's model relay.
  2. **`atlas`** — Atlas's native coding agent loop.
  3. **`claude_code`** — Anthropic Claude Code (gated behind `config.yaml` until legal OK; supports cloud computer sign-in or user's Mac).
  4. **`codex`** — OpenAI Codex (gated behind `config.yaml` until legal OK).
- **Open-Source ACP (Agent Client Protocol) Harnesses (`acp:<slug>`):** Up to **20** user-configured ACP harnesses (strictly validated command, args, and isolated dotfolder `state_dirs`, blocking `.ssh`, `.aws`, `.docker`, `.kube`, `.git`, `.config/gh`, etc.), with **7 built-in presets**:
  - **OpenCode** (`opencode`), **OpenHands** (`openhands`), **Qwen Code** (`qwen`), **Hermes** (`hermes`), **Kimi CLI** (`kimi`), **Goose** (`goose`), **Cline** (`cline`).
- **Execution Places & Limits:** Runs on `cloud_computer` OR on the user's `macos`/`linux` desktop app (when Commands is enabled). Max **2 concurrent jobs** per machine (`MOST_RUNNING = 2`), **24-hour** max wall clock (`LONGEST_JOB`), opens GitHub PRs on completion (`PublishGitHubBranch` / `coding_job_github.py`), and isolates git credentials so coding jobs cannot silently push without Atlas's publish path.

### 6.2 Cloud Computer & Sandboxing (`cloud_computer/`, `atlas/cloud_computer_*.py`, `atlas/machines/`)
- **3 Runtime Backends:**
  1. **Hosted AWS EC2 Fleet (`atlas/machines/aws.py`, `fleet.py`, `broker.py`, `service.py`):** Per-user dedicated EC2 micro/instance managed by the machine broker, with idle hibernation/sleep, EBS persistence, and wake-on-demand.
  2. **Self-Hosted Docker (`atlas/cloud_computer_docker.py`):** `atlas cloud-computer docker` runs the exact same systemd-based cloud-computer image locally on `127.0.0.1:18790` with persistent `atlas-cloud-computer-data` volume.
  3. **Self-Hosted `smolvm` MicroVM (`atlas/cloud_computer_smolvm.py`, `atlas/smolvm_runtime.py`):** Hardware-isolated Linux microVM (`debian:13-slim`, default 30 GiB / min 20 GiB disk) running Chrome, Xvnc, openbox, bubblewrap terminal, coding jobs, and guest `nftables` **without Docker or `--privileged` containers**, plus named **VM checkpoints** (`_checkpoints_dir`).
- **Sandboxing & Persistence inside Cloud Computer (`cloud_computer/cloud_computer/`):**
  - **Persistent Disk (`storage.py`):** `/data/home` (chats, routines, coding-jobs, uploads, downloads) + kernel-capped 10 GiB `/data/projects` disk with soft (2 GiB free) / hard (512 MiB free) disk-pressure tracking.
  - **Terminal Sandbox (`terminal_sandbox.py`, `egress_policy.py`, `egress_proxy.py`):** Every `Shell` command runs inside **bubblewrap (`bwrap`)** with clean env, egress proxy policy, and strict credential isolation (commands never see browser saved sign-ins; coding jobs see only their agent's own state folder).
  - **Full Browser & Desktop Automation (`browser*.py`, `screen.py`, `page_screen*.py`, `parking.py`, `mac_route.py`):**
    - Persistent real Chrome with saved sign-ins (`sign_ins.py`), idle tab freezing & browser parking (`idle_closing.py`), visual element/pixel targeting, Playwright-style code execution (`RunBrowserCode`), PDF export, screen recording (`capture_video.py`), audio capture (`audio_capture.py`), **Web Bot Auth** HTTP message signatures (`web_bot_auth.py`), and **Mac Route** (`mac_route.py` — optionally tunnels cloud-computer browsing through the user's own Mac IP!).
    - **Parked Send & Private Fill (`browser_parked_send.py`, `private_fill.py`, `password_managers.py`, `checkout.py`):** Automatically intercepts form submissions/sends/checkouts into `browser.send` / `finance.buy` cards; fills Vault logins, TOTP, password managers, and checkout cards privately; supports interactive **Take Over** live VNC/page-screen streaming (`page_screen*.py`) and **Teaching** demonstrations (`teaching.py`).

### 6.3 App Building, Hosting, DB & Auth — What Exists vs. What Does NOT
- **Clarification on `atlas/builder/`:** `atlas/builder/` is **NOT an App Builder** — it is Esoteria's hosted **server profile & subscription lifecycle provisioner** (creating/locking/deleting hosted user profiles, Stripe plan sweeps, guest free weeks, invite rewards, disk/model health alerts).
- **What Atlas CAN build today:**
  1. **Private Canvases (`WriteCanvas`):** Interactive single-module TypeScript/React dashboards/reports/tools compiled server-side, sandboxed with zero outbound network (`default-src 'none'`), supporting static/refreshed data bindings (`SetCanvasData`) — **private to the user's Atlas**.
  2. **Private Single-File HTML Pages (`WriteDocument` `.html`):** Inline HTML/CSS/JS previewed beside chat — **cannot access internet, cannot save user data, cannot be published as public links**.
  3. **External Hosted Apps via Connectors / Coding Agents:** Can delegate full-stack app creation/deployment to third-party MCP builders (**Lovable**, **Replit**, **Vercel**, **Webflow**, **Wix**, **Framer**, **Supabase**, **Neon**, **Turso**, **Railway**, **Render**, **Clerk**, **WorkOS**) or write code via `CodingAgent` into GitHub repos.
- **What Atlas DOES NOT have today (explicitly confirmed in `skills/app-creation/SKILL.md`):**
  - ❌ **No built-in public web-app / page hosting** (`"Atlas can't do this step yet: public pages"` — no `artifact.share` public URL hosting for apps/pages).
  - ❌ **No built-in full-stack app runtime with managed per-app database, server endpoints, or end-user auth** (`"Atlas can't do this step yet: apps that save data"` — no `artifact.create_web_fullstack`).

---

## 7. Messaging Channels, Gateway, Voice & Calls

**Key files:** `atlas/gateway/`, `atlas/apps_twilio.py`, `atlas/apps_whatsapp.py`, `atlas/voice/`, `atlas/config_voice.py`, `atlas/speech_models.py`, `atlas/tts_models.py`, `atlas/audio_models.py`, `atlas/local_tts.py`, `atlas/api/voice_ws.py`, `atlas/api/voice_memos.py`, `atlas/devices/`, `atlas/machines/`.

### 7.1 Messaging Channels Matrix

| Channel | Mechanism | Read | Write / Send | Inbound Push / Events | Notes & Gaps |
|---|---|---|---|---|---|
| **Gmail / Outlook Email** | Native OAuth (`google`, `microsoft`) | Yes | Yes (draft/send) | Yes (Gmail Pub/Sub, MS Graph) | Full thread read, attachments, signatures, send-as aliases. |
| **Apple Mail** | Local Mac bridge (`apple_mail`) | Yes | Draft only (`DraftMacMail`) | Local poll | Mac-only local client integration. |
| **AgentMail / Mailgun** | Apps Table API key | Yes | Yes | Via polling/API | AgentMail limited to one inbox; no built-in "Atlas's own inbox" address yet. |
| **Slack** | Native OAuth (`slack`) | Yes | Yes (msg/edit/del/react/status) | Yes (Events API) | Full workspace/DM support. |
| **iMessage** | Local Mac bridge (`imessage`) | Yes | Yes (`SendIMessage`) | Yes (`device.imessage`) | Mac-only; 1:1 iMessage can bypass draft if `drafts_off`, SMS fallback always requires card. |
| **Microsoft Teams** | Native OAuth (`microsoft` Graph) | Yes | Via `RunMicrosoftMethod` | Yes (`graph.teams`) | Covered under Microsoft 365 connector. |
| **SMS (Twilio)** | Apps Table API key (`twilio`) | Yes | Yes (approved SMS only) | Yes (`/events/twilio/{route}`) | **US1 SMS only — NO voice calling.** |
| **WhatsApp Business** | Apps Table (`whatsapp_business`) | Yes | Yes (text & approved templates) | Yes (`/events/whatsapp_business/{route}`) | Requires dedicated Meta Business app + WABA + System User token (NOT personal WhatsApp QR bridge!). |
| **Feishu / Lark / Basecamp / Plain / Quo / Bird** | Hosted MCP Catalog (OAuth) | MCP | MCP | No push | Available via Hosted MCP Catalog. |
| **Telegram** | **NONE** | ❌ | ❌ | ❌ | Not a native, app, or hosted MCP connector (only possible via Custom MCP). |
| **Discord** | **NONE** | ❌ | ❌ | ❌ | Not a native, app, or hosted MCP connector (only possible via Custom MCP). |
| **Signal / Personal WhatsApp** | **NONE** | ❌ | ❌ | ❌ | No personal WhatsApp bridge or Signal support. |
| **Dedicated Atlas Bot Email/Phone** | **NONE** | ❌ | ❌ | ❌ | Explicitly flagged in skills (`"Atlas can't do this step yet: an inbox of Atlas's own"`). |

### 7.2 Gateway & Multi-Device / Remote Access (`atlas/gateway/`, `atlas/devices/`, `atlas/connect_command.py`)
- **`atlas/gateway/`** is Esoteria's **multi-tenant hosted reverse-proxy, identity, billing, and webhook-routing gateway** (listens behind Caddy on Unix socket; authenticates desktop bearer keys & website OpenID cookies; enforces Stripe plans & free-week invites; proxies OAuth callbacks, shared Gmail/Linear/GitHub/Slack webhook doors, model-relay calls, and WebSocket relays to per-user Atlas engine profiles).
- **Multi-Device Support (`atlas/devices/devices.py`):** Multiple desktop apps (macOS, Windows, Linux) can connect simultaneously to one Atlas engine; Atlas tracks recency (`active()`), per-device connector switches, timezone migration (`zoned()`), quiet/unreachable fallback on reads, and explicit device targeting (`device_id`) for writes and coding jobs.
- **Self-Hosted Remote Access:** Connect codes (`atlas connect --tailscale` / `--address` / `--ssh`) let desktop clients pair with a home server/Mac mini/Linux box over LAN, Tailscale, or HTTPS reverse proxy.
- **Mobile App:** No dedicated iOS/Android native app backend endpoints found beyond the hosted browser website and invite phone pages (`/invite/<code>/show`).

### 7.3 Voice, Speech, Audio & Calls (`atlas/voice/`, `atlas/api/voice_ws.py`, `atlas/api/voice_memos.py`)
- **Speech-to-Text (`speech_models.py`, `atlas/voice/`):**
  - **4 Local Pinned GGUF Models** (via `NeMo-Speech.cpp` + Silero VAD ONNX): `Parakeet v3` (25 European languages), `Parakeet v2` (English), `Nemotron English`, `Nemotron multilingual` (40+ languages).
  - **7 Cloud STT Providers** (BYO key): `deepgram`, `openai`, `groq`, `elevenlabs`, `assemblyai`, `mistral`, `gemini`.
  - **Surfaces:** `WS /voice/dictate` (global system-wide dictation hotkey) and `WS /voice/compose` (global Compose capsule voice input) streaming 16kHz mono PCM16 → partial/final transcripts; **Meeting Transcription** (`meeting_stt.py`, `local_meeting_stt.py`, acoustic `bleed.py` cancellation); **Spoken Approvals** (`spoken_approval.py`, blocked on `click_only` cards).
- **Text-to-Speech (`tts_models.py`, `local_tts.py`, `atlas/voice/speak.py`):**
  - **3 Backends:** Built-in local **Kokoro 82M ONNX** (8 US/UK voices, CPU, free/private), optional **OpenAI-compatible local TTS server** (Voicebox / Qwen3-TTS), and cloud **Deepgram Aura-2**.
  - **Surface:** Asynchronous **Voice Memos** (`SendToUser(voice_memo=True)` → `atlas/api/voice_memos.py`).
- **Audio & Video Understanding:** Dedicated `listenAudio` subagent + `ListenToAudio` tool (`audio_models.py`) and `watchVideo` / `videoReview` subagents (`video_models.py`).
- **Gaps:** ❌ **No full-duplex / real-time conversational voice mode** (no OpenAI Realtime / Gemini Live / WebRTC voice chat — `model_providers.py` explicitly excludes `realtime`, `gpt-live`, `native-audio`, `live` models). ❌ **No outbound or inbound AI phone calls** (Twilio is strictly SMS-only).

---

## 8. Subagents, Helpers, Campaigns & Long Tasks

**Key files:** `atlas/tools/subagent_types.py`, `atlas/tools/subagents.py`, `atlas/harness/delegation.py`, `atlas/campaign_types.py`, `atlas/tools/campaign_*.py`, `atlas/compose/`, `atlas/approvals/purchases.py`, `docs/what-atlas-is.md`, `docs/specs/`.

### 8.1 Subagents & Background Workers (`atlas/tools/subagent_types.py`)
Managed via `Task`, `CheckSubagent`, `MessageSubagent`, `StopSubagent`:
1. **`executor`:** Headless general workhorse (shell/files, web, connected apps, research; fresh context; optional `readonly: true`). Cannot talk to user, send messages, spend, or spawn subagents.
2. **`clone`:** Cache-sharing background fork of the current conversation (inherits full conversation history & prompt-cache prefix to avoid restating nuance; same safety boundaries as `executor`).
3. **`knowledgeWork`:** Specialist for office deliverables (`.pptx`, `.docx`, `.xlsx`, `.pdf`, `.csv`, `.html`, Canvases, Notion, drafts) with document tools and deliverable skills.
4. **`computerUse`:** Operates the cloud computer's browser & desktop (singleton per task; shares browser sign-ins; handles Take Over on login/2FA; escalates floor-protected site sends to parent chat).
5. **`userComputerUse`:** Operates desktop apps on the user's own computer (chat-only; background single-app control + optional escalated foreground full-screen lease).
6. **`watchVideo`:** Expert video analysis subagent for user-sent videos (up to 20 MB attachments; resumable for follow-up Q&A).
7. **`videoReview`:** Verifies Atlas-recorded screen demos before presenting them to the user.
8. **`listenAudio`:** Isolated read-only audio analysis/transcription for podcasts, calls, voice notes, YouTube/media URLs, or audio files.
9. **`proactiveResearcher`:** Proactive/wake-up-only bounded read-only helper (max 3 per wake, 3 tool turns + wrap-up, 2-min cap, < 300 words wrapped as untrusted data).
- **4 Coordinator Background Types:** `routineRun`, `openItemCheck`, `brief`, `financial` (not directly spawned via `Task`).
- **Known limitation:** Flat 1-level delegation — subagents cannot spawn nested subagents (`"Atlas can't do this step yet: helpers that start helpers"`).

### 8.2 Durable Tasks, Multi-Step Campaigns & Compose
- **Durable Task Runtime (`atlas/store/tasks.py`, `task_states.py`, `task_todos.py`, `waits.py`):** Lease-based task ownership (`tasks.owned`), crash recovery (`task_recovery`), structured `TodoWrite` checklists, Open Items (`UpdateOpenItems`) with scheduled next-checks, and `Waits` for long-running async work.
- **Multi-Step Outbound Sales Campaigns (`atlas/campaign_types.py`, `atlas/tools/campaign_*.py`):**
  - First-class durable state machine supporting 3 modes (`research`, `draft`, `send`) across 8 requirements (`prospecting`, `email`, `verification`, `research`, `qualification`, `draft`, `sending`, `crm`), up to 10,000 target prospects, 20-step email sequences with `delay_days`, `SendWindow` (days, hours, timezone, daily limit), prospect list management (Apollo/Clay/apps), opt-out/exclusion enforcement, reply tracking, and automatic CRM note syncing with retry.
  - Hosted-only **"Atlas's own service" (`stackless`):** Can run a campaign itself for users with nothing connected via a priced Quote card.
- **Global Compose Overlay (`atlas/compose/`):** System-wide hotkey lets users ask Atlas over any desktop app, with app/window blocklists (`blocklist.py`, `exclusions.py`) to protect sensitive contexts (password managers, private windows).

### 8.3 Commerce, Travel, Events & Bookings Support
- **Real Checkout & Payment Capability (`atlas/approvals/purchases.py`, `link_purchases.py`, `ramp_purchases.py`):**
  - Atlas **can** complete real purchases on websites via `computerUse` on the cloud computer, filling shipping/billing from the Vault and paying with either a **Ramp Agent Card** or a **Stripe Link wallet** (US/Canada), gated by a click-only `finance.buy` card + **WebAuthn/passkey** + spend-limit enforcement.
  - **Structured Info Cards** already exist for `product`, `shipment`, `place`, `flight`, `hotel`, and `reservation`, plus **35 `site-*` browser skills** and dedicated errand skills (`flight-booking`, `flight-tracking`, `accommodation-booking`, `restaurant-booking`, `restaurant-recommendations`, `food-ordering`, `grocery-shopping`, `shopping`, `orders-and-returns`, `event-tickets`, `ramp-book-flight`).
- **Gaps in Commerce/Travel/Personal Life (explicitly flagged in `skills/`):**
  - Relies on browser automation (`computerUse`) rather than native API connectors for flights/hotels/restaurants/shopping/rideshare/food delivery (no native Uber, DoorDash, OpenTable, Resy, Instacart, Amazon, FlightAware, Google Maps/routing API connectors).
  - Explicit skill-flagged gaps: **no maps & routing connector**, **no product search API**, **no unified spend log**, **no saved payment cards outside Ramp/Link**, **no health/fitness connectors** (Apple Health, Oura, Whoop, Strava), **no photo library connector**, **no Instagram/Facebook connectors**, and **no podcast feed connector**.

---

## 9. Major Capabilities vs. Major Gaps Summary

### Major Backend Strengths
1. **Huge, cleanly governed connector ecosystem:** 77 active Connectors-page tiles + 214 Hosted MCP presets + unlimited Custom HTTP/Tailscale & local `stdio` MCP + 10 local OS/device bridges, all behind per-action permission levels (`always_allow` / `auto_review` / `needs_approval` / `off`) and `drafts_off` toggles.
2. **Best-in-class safety & action-decision architecture:** Single shared decision pipeline, hard-coded non-bypassable floor (money/passkey, deletes, access changes, >10 recipients, attachments, private links), independent Auto Review model, AES-256-GCM sealed Vault/credentials, and secret redaction.
3. **Deep proactive engine:** 19 push/observed event sources + 15 GitHub events + 5 zero-LLM diff watches + hourly Rounds + morning/pre/post-meeting briefs + ambient fast Decision model filter + deterministic anti-annoyance Attention Budget & quiet hours.
4. **Full cloud computer with dual local sandboxes:** Dedicated EC2 fleet on hosted, plus **Docker** AND hardware-isolated **smolvm microVM** (with checkpoints) on self-hosted, bubblewrap terminal sandbox, persistent Chrome with Mac Route, parked sends, private Vault/checkout fills, and live Take Over.
5. **Rich coding-agent orchestration:** Built-in `pi`/`atlas`/`claude_code`/`codex` + 7 open-source ACP harnesses (up to 20 custom), running on cloud computer OR user's Mac/Linux machine with PR creation.
6. **Strong local-first voice & memory:** 4 local GGUF STT models + 7 cloud STT + local Kokoro-82M ONNX TTS + Your Voice style mining + structured consolidated Memory + Rolodex dossiers + continual harness refinement ledger + 1,165 bundled skills + personal skill saving.

### Major Backend Gaps Spotted (Code-Verified)
1. **No Built-in Full-Stack App Builder / Public App Hosting:** Canvases and `.html` documents are private, offline (`default-src 'none'`), and stateless; Atlas has no built-in per-app database, server runtime, user auth, or public link hosting (`skills/app-creation/SKILL.md` explicitly marks *"public pages"* and *"apps that save data"* as unsupported).
2. **Missing Consumer Messaging Channels & Own Identity:** No **Telegram**, **Discord**, **Signal**, or **personal WhatsApp** bridge (WhatsApp requires a full Meta Business WABA + System User token + dedicated Meta App). No built-in **"Atlas's own email inbox"** or dedicated phone number.
3. **No Real-Time Conversational Voice or Phone Calls:** Voice is limited to push-to-talk dictation/compose STT and async TTS voice memos; no full-duplex WebRTC/Realtime voice mode, and Twilio is strictly SMS-only (no AI phone calling).
4. **13 Key Connectors Switched Off for ToS + Hosted MCP Gating:** `intercom`, `dayai`, `affinity`, `activecampaign`, `fireflies`, `smartlead`, `lusha`, `zerobounce`, etc. are switched off; on hosted Atlas, 213 of 214 Hosted MCP presets start disabled (only `granola` starts on), and `stripe`/`link`/`quickbooks`/`ramp` default off in `finance_switch`.
5. **Missing Consumer/Life Connectors (flagged in `skills/`):** No maps/routing, no health/fitness connectors, no photo library, no Instagram/Facebook, no native commerce/travel/delivery APIs, no unified spend log, and no saved cards outside Ramp/Link (Link itself is US/Canada only).
6. **Connector & Orchestration Gaps Flagged in Skills:** Cannot add a new connector directly from chat (`AskToConnect` opens Connectors UI, except key-only cards); no nested subagents (`helpers that start helpers`); no mid-turn user-message injection (`messages during a turn`); incomplete deep MCP coverage for Figma/Glean/Atlassian/Google MCP bridge/Notion database properties/Dropbox shared links.
