# Grok Bot Exhaustive Audit: Connectors, Marketplace/Skills, Changelog Traces, and Chronological REA Updates (Oct 27 – Dec 15, 2026)

**Source repository:** `esoteria-hq/atlas-agent` PR #166 (`grokbot-architecture/`)
**Audit scope:** Complete read-only audit of `connectors/`, all 9 `updates-2026-*` passes (`2026-11-09` through `2026-12-15`), `changelog/` traces (`selected-features.md`, `trace-A.md`..`trace-D.md`), `marketplace/`, `skills/`, and `official-docs/`.
**Evidence labels (inherited from PR #166 REA):** **Seen** = verified in shipped code, wire schema, or live run; **Said** = docs, changelog, or bot statement only; **Inferred** = deduced from code/env signatures; **Unknown** = server-side or not in shipped bundles.

---

## Executive Summary & Headline Metrics

| Dimension | Exact Metric / Finding |
|---|---|
| **Connector Catalog Total (Oct 27 snapshot)** | **480 total entries** (`478` public marketplace plugins from `DashboardService/ListMarketplacePlugins` — `477` unique names due to duplicate `Customer.io` [IDs `56809971` MCP-only & `56366542` MCP+skills] — plus **2 native Grok Bot backend integrations**: `1Password` and `Email`) |
| **Connector Mechanisms (480 total)** | **405** use MCP (`361` remote, `49` local stdio, `5` both); **144** direct API in skills; **141** own CLI; **16** Skills-only; **9** Nothing declared; **2** Native backend. **233** verified publishers (`247` unverified). **37** require setup variables (`${VAR}`). |
| **Remote MCP Hosting Split** | **359** vendor-hosted; **11** Cursor REST-to-MCP bridge (`api.cursor.com`); **5** Grok gateway (`connectors-gateway.grok.com` / `grok.com`, e.g., Finance, X); **3** aggregator gateways (Composio, Zapier, etc.) |
| **Post-Oct 27 Connector Additions/Changes (through Dec 15)** | Added: **Microsoft Teams** (catalog & M365 suite), **Instagram** (standalone, Mac 1.6.0), **OneNote** (11 REST tools + M365 bundle, dogfood Dec 15), **Android SMS** (`AndroidReadMessages`/`SendMessage`), **Google Home** (Android build, unreleased), **Health Connect** (Android), **Local Mac stdio/localhost MCP** (`desktopMcpOp`, gated off). Removed: **built-in Mac Obsidian connector** (`MacReadObsidian`/`WriteObsidian`, Mac 1.4.0; marketplace plugin stays). QuickBooks dropped Privacy Mode prerequisite (1.4.0). |
| **Tool Registry Growth (Oct 27 → Dec 15)** | `160` (0.77.0) → `172` (`ce1748b`, 214 IDs) → `190` (Nov 9, `00b0aa1`) → `198` (Nov 13, `656edf6`) → `210` (Nov 19, `0c58e4e`) → `223` (Dec 1, `7554f10`) → `227` / `228` dogfood (Dec 3, `02ae337`/`52f5bff`) → `239` / `244` dogfood (Dec 12, `f998b54`/`9975a0d`) → **`244` shipping / `245` dogfood** (Dec 15, `f8eb480`/`f0c72f8`, adding `MeetingScreenShare`). Tool permission ports grew to **93** (`96` dogfood) across **284–289** mapped tools. | <!-- allow-word: glossary -->
| **Marketplace Bot Templates** | **90** public listings in `all-listings.json` across **10** categories (`54` "From Grok Bot Team"); **91** unpacked template dirs in `marketplace/bots/` (adds `video-director`), `raw-templates/`, and `CREATORS.md`. Contains **460** template skills (across 77 bots) and **148** template routines (across 67 bots). |
| **Skills Ecosystem** | **56** built-in managed skills (Oct 27) → **69** (Nov 13–19, adding 13 including `microsoft-teams`, `shopping-connectors`, 10+ site playbooks); **4+** server-served skills (`canvas`, `meetings`, `unblock-research`, `vault`, plus `app-ui-map`, `proactive-routines`, `shopping-deals`, `bot-learning`); **2,456** marketplace plugin `SKILL.md` files (+ **12,172** supporting files = **15,358** files total in `plugin-skills-part1/2.zip`); up to **200** plugin skills per bot (raised from 24); **100-skill user library cap removed** (Nov 19); **personal per-bot skills** with `scripts/`/`references/`/`assets/` folders & version rollback (Dec 15). |
| **Major Nov–Dec Architectural Additions** | Server-run **Proactivity & Check-ins** (with read-only parallel researchers + standing preferences doc), **Texting your Bot** (iMessage/RCS + messaging cards + polls + pay-by-text), **Team Bots & Shared Infrastructure** (Owner/Manager/Collaborator roles, delegated logins, learnings review queue, Slack/Teams apps, poster/team-account routines, SCIM/Okta bot passkeys), **Meetings** (Recall.ai server host + Mac local STT `sand_pitman_local` + `LookAtScreen` + dogfood `MeetingScreenShare`), **Commerce & Travel** (Shopping cards/cart/virtual try-on, auto-approve anchored to product card price, routine one-time purchasing up to $3,000, `FlightSearch`/`FlightBook`/`FlightBookings`/`FlightCancel`/`FlightChange`, Hotels, Car Rentals, Restaurants `ReserveTable`, Events/Tickets, `OfferGift`), **TypeScript Code Mode (`TS`) & Saved Model-Free Routine Scripts**, **Per-Model Prompt Segments** (prompt rewrite adopted in 113+ pairs), **Task Threads** (`SendToThread` folded into `SendToUser` `task:<key>`), **Pages with Live Viewer-Scoped Connector Data & Buttons** (`sand_page_config`), **Point and Chat** (screen-element picker + menu-bar nudge + hands-free voice), **xAI Hosted Voice Agents** (`ManageVoiceAgent`, 22 actions), **Android Default Assistant & Device Tools**, and **Grok Bot Apps** (Dec 14–15: delegated to Grok Build Cloud Agents, Origin repos, Next.js 16.2, `add-app-identity` RS256 `x-cursor-identity-v2` proxy gate, `cursor-app.json` Neon Postgres + local PGlite, Vercel/Lambda hosting [inferred], `request-app-secrets`/`bind-app-secrets`, 4 deterministic checks + AI security review, `CallApp`, `x-cursor-app-token`). |

---

## 1. Grok Bot Connectors Architecture & Complete Inventory

### 1.1 Exact Counts & Mechanism Breakdown (`connectors/` + PR #158 `inventory.json`)

Built Oct 27, 2026 from `POST https://api2.cursor.sh/aiserver.v1.DashboardService/ListMarketplacePlugins` (`{"excludeCloudAgentPlugins":true}`, unauthenticated), returning **478 public marketplace records**, plus **2 native Grok Bot backend integrations** (`1Password` and `Email`) = **480 total entries** (`479` unique names; `Customer.io` appears twice: `56809971` MCP-only and `56366542` MCP+skills).

#### High-Level Totals
- **Any MCP:** **405** connectors (**361** remote, **49** local stdio, **5** hybrid remote + local)
- **Any direct API usage in skills:** **144**
- **Any product-specific CLI in skills:** **141**
- **Skills only (instructions):** **16** (`Agent Compatibility`, `CLI for Agents`, `Continual Learning`, `Corridor`, `Create Plugin`, `Docs Canvas`, `Forge`, `Glean Developer Docs`, `GSAP`, `Impeccable`, `Orchestrate`, `PR Review Canvas`, `Redis`, `ScyllaDB`, `Tailscale`, `Thermos`)
- **Nothing declared (directory/CLI/hook placeholders):** **9** (`Langfuse Observability`, `Merge`, `Vibe Prospecting`, `WhatsApp Business`, `Workday`, `Zenity`, `Zoho Books`, `Zoho CRM`, `Zoho Desk`)
- **Native Grok Bot backend integrations:** **2** (`1Password (native Grok Bot integration)`, `Email (native Grok Bot integration)`)
- **Publisher verification:** **233** verified (`True`), **247** unverified
- **Catalog Kind split:** `MCP + skills` (**253**), `MCP` (**153**), `Skills only` (**63**), `No MCP or skills declared` (**9**), `Native Grok Bot integration` (**2**)

#### Exact 17-Row Mechanism Breakdown (`connector-mechanisms.json`)
| Mechanism | Count |
|---|---:|
| `MCP (remote)` | 256 |
| `MCP (remote) + API + CLI` | 63 |
| `API + CLI` | 24 |
| `MCP (remote) + API` | 23 |
| `Skills only (instructions)` | 16 |
| `MCP (local)` | 15 |
| `MCP (remote) + CLI` | 14 |
| `MCP (local) + API + CLI` | 14 |
| `CLI` | 14 |
| `API` | 10 |
| `Nothing declared` | 9 |
| `MCP (local) + CLI` | 8 |
| `MCP (local) + API` | 7 |
| `MCP (remote) + MCP (local) + CLI` | 2 |
| `MCP (remote) + MCP (local) + API + CLI` | 2 |
| `Native (Grok Bot backend)` | 2 |
| `MCP (remote) + MCP (local) + API` | 1 |
| **Total** | **480** |

#### Remote MCP Hosting, Transports & Local Launchers
- **468 parsed MCP server manifests** across the 406 MCP-declaring public records (`392` remote MCP, `64` local stdio MCP, `11` Cursor-hosted MCP bridge, `1` MCP configuration).
- **Remote host breakdown (`connectors/README.md`):**
  - **Vendor's own MCP server:** **359**
  - **Cursor REST-to-MCP bridge (`api.cursor.com`):** **11** (`Google Docs`, `Google Drive`, `Google Sheets`, `Google Slides`, `Link`, `OneDrive`, `Outlook`, `Outlook Calendar`, `Power BI`, `SharePoint`, `Teams`)
  - **Grok gateway (`connectors-gateway.grok.com` / first-party Grok):** **5** (catalog manifest names `Finance` at `connectors-gateway.grok.com`; first-party Grok-served connectors also include `X`, `X Ads`, `X Money`, `xpublic`, `Grok Voice`)
  - **Aggregator gateways (Composio / Smithery / Pipedream / Zapier):** **3** (catalog includes `Composio` at `connect.composio.dev`, `Zapier` at `mcp.zapier.com`)
- **Remote transports declared:** `http` (**231** in `connectors/README.md`; `259` raw manifest entries), `streamable-http` (**29**), `sse` (**1**), `remote` (**1**), not explicitly set (**116** / `114`).
- **Local stdio launch commands:** `npx` (**32**), `uvx` (**18**), `node` (**3**), `1password-mcp` (**1**), `docker` (**1**), `toolbox` (**1**), `dart` (**1**), `encore` (**1**).
- **Auth metadata in manifests (`inventory.json`):** `37` entries declare custom `variables` (API keys/domains/client IDs/secrets: `1inch`, `Braintrust`, `Brevo`, `Bright Data`, `Capital.com`, `Celigo`, `Checkmarx`, `Coder`, `Coralogix`, `Databricks Genie One`, `Datadog`, `Docusign`, `GitHub`, `Golf Intelligence by Stracka`, `Gong`, `Google Cloud BigQuery`, `HubSpot`, `Hunter`, `JFrog`, `Mailgun`, `Observe by Snowflake`, `PagerDuty`, `Paper`, `ReadMe`, `Salesforce`, `Salesforce (Headless 360, Beta)`, `Similarweb`, `Smartsheet`, `Stable`, `Tines 3B`, `Transcend Rails Agent Controls`, `Vanta`, `WhatsApp Business`, `Workday`, `Wrike`, `Xero`, `Zoom`); `37` servers declare custom `header_names`; `28` declare `auth_keys`; `9` declare explicit `declared_scopes`; `2` declare `oauth_declared: true` (most remote MCP servers negotiate OAuth 2.1 + PKCE + DCR/CIMD dynamically on connect rather than in static `mcp.json`).

#### Curated Categories (`curatedCategoryKeys`, multi-label across 478 public records)
| Curated Category | Count | Curated Category | Count |
|---|---:|---|---:|
| `PRODUCTIVITY` | 63 | `DOCUMENTS_AND_FILES` | 7 |
| `INFRASTRUCTURE` | 47 | `RESEARCH` | 6 |
| `DATA_ANALYTICS` | 41 | `FEATURED` | 6 |
| `PAYMENTS` | 29 | `MARKETING` | 4 |
| `AGENT_ORCHESTRATION` | 23 | `FINANCE_AND_LEGAL` | 3 |
| `INBOX_AND_COLLABORATION` | 22 | `SCHEDULING` | 3 |
| `SALES` | 20 | `CANVAS` | 2 |
| `DESIGN` | 17 | `CUSTOMER_SUPPORT` | 2 |
| *(No curated category assigned)* | **206** | | |

#### Availability & Special Constraints
- **`minClientVersions.sand = "never"`:** Marketplace `1Password` plugin (`768`) is blocked on Grok Bot because Grok Bot uses its own **native 1Password integration** (service account vault or brokered OAuth integration in 1Password 8.12.42+).
- **`teamAdminInstallBlockReason`:** `SharePoint` is restricted to Team/Enterprise accounts (`PLUGIN_TEAM_ADMIN_INSTALL_BLOCK_REASON_SHAREPOINT_TEAM_ONLY`).
- **`minClientVersions.sand` version floors (13):** `Google Docs/Sheets/Slides`, `OneDrive`, `Outlook`, `Outlook Calendar`, `Power BI`, `SharePoint`, `Teams` (`0.30.0`); `Finance`, `Gopuff`, `Tailscale` (`0.49.0`); `X Money` (`0.52.0`).
- **Built-in SCM connectors:** GitHub, GitLab, Bitbucket, Azure DevOps, and Origin use native SCM integration (`RequestScmConnect`, superseding the public marketplace GitHub PAT manifest).

### 1.2 Connector Mechanics, Capabilities & Auth Protocols (Code-Verified through Dec 15)

1. **MCP Protocol Stack (`docs/grok-bot/mcp.md`, Dec 1):**
   - **Transports:** Streamable HTTP (default for remote, static published egress IPs at `cursor.com/docs/ips.json`), legacy HTTP+SSE fallback, stdio (runs on the Bot's cloud computer — shared across all of a user's Bots; interactive MCP Apps require remote HTTP). Local Mac stdio/localhost HTTP MCP (`desktopMcpOp` in `local-exec-daemon`) is built in Mac 1.11.1+ (`grok_bot_mcp_desktop_stdio`, off by default, up to 16 servers / 256 tools, no OAuth — static headers only, per-load and per-call approval).
   - **Auth:** OAuth 2.1 + PKCE + refresh tokens (pre-registered Client ID/Secret or Dynamic Client Registration), Client ID Metadata Document (CIMD), static Bearer/custom headers, `${VAR}` plugin variables, multi-org & multi-account slots, and **Connector Suites** (`GOOGLE_WORKSPACE` = Gmail + Calendar + Drive/Docs/Sheets/Slides; `MICROSOFT_365` = Outlook + Calendar + OneDrive + Teams + dogfood OneNote, with Work/School vs Personal account chooser).
   - **SSO Connectors (Mac 1.2.0+):** `McpServerInfo.grok_sso_sign_in` opens org SSO directly with no separate approval page; Entra AADSTS error classifier (40 codes) distinguishes work vs personal tenants and explains org admin-consent blocks.
   - **Data Center Picker:** Connectors like Zoho CRM prompt for regional data center (`CheckHttpMcpStatusRequest.data_center`) before OAuth.
   - **Private CA & Tailscale Private MCP:** `AddMcpServer` accepts PEM `tls.caBundle` (up to 2 certs, 128 KiB) and private Tailscale hosts (`100.64/10`, `fd7a:115c:a1e0:`, `*.ts.net`, short names), each requiring a human-only approval card (showing CA CN & SHA-256).
   - **MCP Primitives:** `tools/list`, `tools/call` (with `structuredContent`, `outputSchema`, `readOnlyHint`, `_meta.ui.visibility: ["app"]`), `resources/read` for `ui://` MCP Apps (up to 8 MiB HTML, 256 KB tool args/results), `elicitation/create` (confirm/form cards + URL mode). `prompts/*`, `sampling/*`, and `resources/subscribe` are not exposed.
   - **Interactive MCP Apps (`ui://` & OpenAI Apps SDK):** Sandboxed iframe (`allow-scripts`, no `unsafe-eval`, strict CSP for public `https://`/`wss://` only), auto-sizing (no 800 px cap), `window.openai` + `openai/outputTemplate` shim, `ui/message` (prefills composer only after real click), `ui/open-link`, app-initiated `tools/call` (reads without click, writes require recent user click), gated by server host allowlist (`grok_bot_mcp_app_hosts`, default `["setup.shopify.com"]`). Helper-drawn MCP Apps land in the parent chat.
   - **Telemetry & Debugging:** `_meta` injects `gen_ai.conversation.id` (64-char) and `gen_ai.tool.call.id`; Enterprise OpenTelemetry Action Recording; Developer mode (`grok_bot_developer_mode`) shows MCP call logs and failure reasons.

2. **Discovery, Enforcement & Reliability (`updates-2026-11-13/areas/09-connector-reach/`):**
   - **Pre-turn Plugin Search:** Before the first model step (1 s budget), BM25 + alias matching (`twitter`→`x`, `jira`→`atlassian`, `gcal`, `o365`) + 98-site URL map injects up to 3 uninstalled/signed-out named apps into a reminder with exact `InstallPlugin`/`AuthenticateMcpServer` calls.
   - **Connector-Before-Browser Guard (`connectorBeforeBrowser`):** First `computerUse` dispatch to a site with a connected/available connector is refused once per turn; second dispatch succeeds.
   - **Companion Suggestions ("Pairs with"):** Empty `SearchPlugins` suggests up to 3 apps (Gmail↔Calendar, Drive→Gmail, Outlook↔Calendar, or provider top apps) as a single question widget.
   - **Argument Repair & Host-Filled Args:** Lenient JSON parsing, key spelling/case/plural normalization, enum case fixing, scalar→array coercion, stated boolean defaults; missing required fields return the 4,000-char schema; Stripe auto-fills `stripe_context`/`livemode` and Atlassian auto-fills `cloudId`.
   - **Stdio Failure Recovery & Hints:** Captures 8 KB redacted stderr tail, classifies errors (`spawn_enoent`, `spawn_permissions`, `exited`, `stdout_noise`, `handshake_timeout`, `mcp_remote_upstream`), auto-restarts exited servers once (`SAND_MCP_RESTART: "1"`).
   - **Timeouts:** Mac MCP client uses 120 s idle timeout (reset on progress) and 60 min max total timeout (`mcp_reconnect_config`).
   - **Permissions & Always-Ask Floors:** 4-level per-tool picker (`Always allow`, `Auto-review` [stored as absence of rule], `Needs approval`, `Blocked`) + read/write group defaults + team admin allowlist/denylist/write-approval overrides + **hardcoded forced-ask floors** for **Tailscale manage tools**, **Tesla**, **Uber**, **Google Analytics deletes**, **WhatsApp Business sends**, and **Ashby changes**.

3. **Native Device Bridges & Browser-Relay (Non-Catalog Integrations):**
   - **Cloud Computer (Box) Browser-Relay:** Playwright MCP inside a per-user Debian 13 Firecracker microVM (`1920×1200` per-Bot screen via window router port `1339` / noVNC `6080` & `6081`), `sand-web-bot-auth` (server-signed HTTP signatures), `sand-ua-governor` + `sand-locale-consistency` (IP/TZ/language alignment), `sand-cookie-persist`/`session-sync`, optional **Route egress through this desktop** (WebSocket tunnel `8790`/`8791`, blocks private/VPN IPs), and **Tailscale** (`box-tailnet-chrome` in RAM-only `~/tailnet`, owner-only turns).
   - **Mac Local Bridges (`local-exec-daemon`, `always`/`ask`/`never` per machine + team command allowlist/blocklist):** Shell/Read/Write/AwaitShell, `MacReadCalendar`/`WriteCalendar`, `MacReadContacts`, `MacReadReminders`/`WriteReminders`, `MacReadNotes`, `MacReadMail` + Mail send (with Bcc), `MacReadPhotos`, `SendIMessage` / `PostToGroupChat` / `ReadGroupChat`, `computer_executor` (up to 30 accessibility presses, refuses send/buy/delete labels), `sand-meeting-recorder` (macOS 14.2+ Apple silicon local STT), `sand-webauthn-signer` (hardware security key with multi-account picker), `sand_window_capture` (Point and Chat). *(Built-in `MacReadObsidian`/`MacWriteObsidian` removed in Mac 1.4.0.)*
   - **Mobile Device Bridges (iOS 18+ / Android 9+, 3-min budget, 5-min permission wait, max 16 held):** `MobileReadCalendar`/`WriteCalendar`, `MobileReadContacts`, `MobileSetAlarm`, `MobileReadPhotos`/`WritePhotos`, `DeviceGetLocation`, `IOSReadHealth` (~31 metrics, asks only for needed sheets), `IOSReadHome`/`ControlHome`, `IOSReadReminders`/`WriteReminders` (with geofence arrive/leave), `IOSManageAlarms`, `AndroidReadHealth` (Health Connect: HR, resting HR, sleep, steps), `AndroidReadMessages`/`AndroidSendMessage` (requires Default Assistant; Play 1.31.0 manifest lacks SMS perms), `GoogleHomeAccess` (Android, unreleased), plus virtual Android emulator on the box (`AndroidControlDevice`, `AndroidSecureFill` verified by Digital Asset Links).

---

## 2. Chronological REA Updates Audit (`updates-2026-11-09` through `updates-2026-12-15`)

### 2.1 `updates-2026-11-09` (Mac 0.79.2/0.79.3, Server `00b0aa1` / dogfood `437606e`, Cursor 3.29.9)
- **Proactivity becomes real and server-run (`proactivity.md`):**
  - Primary Bot receives periodic server background passes (`GROK_BOT_PROACTIVITY_SUBAGENT` / routing tag `sand-proactivity-wake`, untrusted trigger `"platform"`).
  - Reads live: Google Calendar, Gmail, Cloud Agents, Drive recent, Origin, Pages, memory open todos/promises, other bots' activity (`ReadAgentActivity`), and user rules.
  - Sorts candidates into **Act | Ask | Send | Discard**, returning suggested wording + evidence or "Discard all, stay quiet" as a `BackgroundTaskCompletion` ("Automation: Periodic proactive work"). Uses `WakeParent` for immediate interruption or holds for the user's next message (correcting `PROACTIVITY.md`: silent/discarded passes do reach the bot).
  - Adds **Onboarding Drips** (`GrokBotOnboardingDripStep` / `Route` by apps, roles, plans) and **Calendar Meeting Join Prompts** (`WatchGrokBotCalendarEvents` → `JOIN_NOW | DISMISS | ALWAYS_JOIN_SERIES`).
- **Texting your Bot (`platform.md`, `chat.md`):**
  - Link phone via QR code / `IssueGrokBotMessagingLinkCode` over **iMessage or RCS** (group texts included).
  - Introduces **`GrokBotMessagingCard`** (`APPROVAL`, `CHOICE`, `FORM`, `PAGE`, `PAYMENT` across 8 subtypes, answerable via iMessage app extension or plain text reply), plus `SendPoll` (2–12 options) and `PayTextedOrder`. Oversized files auto-save to Google Drive/OneDrive and text a private link.
- **18 New Tools (172 → 190 names, 214 → 232 IDs):**
  - Travel: `HotelSearch`, `HotelDetails`, `CarRentalSearch`, `CarRentalDetails`, `ArrangeFlights`.
  - Tracked Tasks (Cursor Projects board, keys `GB-12`, auto-transitioning `In Progress`/`For Review`/`Done` on subagent/PR merge): `ListTrackedTasks`, `CreateTrackedTasks`, `UpdateTrackedTasks`, `DeleteTrackedTasks`.
  - Effort & Hygiene: `SetEffort` (hidden tool switching server-named effort levels from next user turn; `outputEffort` wire msg), `ReportOutcome` (routine run outcome `done | nothing_to_do | failed` + reason), `DeclineConnectionNotice`.
  - Texting & Calls: `SendPoll`, `PayTextedOrder`, `SharePhoneCallContext`.
  - Bot Resources: `ShowBotResources`, `ListBotResources`, `RemoveBotResource`.
- **Tasks Flip & Always-Background Subagents (`chat.md`, `background.md`):**
  - Tasks drop side threads; all task messages stay in main chat tagged `task_id`, and bots default to creating a task for any non-trivial work (correcting `LONG-TASKS.md`).
  - `Task` forces `subagentsAlwaysRunInBackground: true`. Executor helpers can receive Anthropic's `anthropic.advisor_20260301` tool (implying Claude-backed executors) and prompt-cache keepalive (every 4.5 min).
- **Commerce, Travel, Cards & Browser:**
  - New card kinds: `hotels`, `hotel_detail`, `car_rentals`, `car_rental_detail`, `car_rental_locations`, `car_rental_location`; X posts/DMs use draft cards; Shopping cart RPCs, **Virtual Try-On** (`GenerateGrokBotTryOnImage` from user selfie), and **Pages calling connectors** (`RunCanvasConnectorAction`).
  - Cloud computer browser: character-by-character human typing + mouse moves (`playwright-human-input.ts`), Cloudflare trace locale consistency (`sand-locale-consistency.mjs`), drops fake Intel GPU WebGL spoof, flushes home folder on hibernate (`anyrun-hibernate-hook`), and **inactive computer retention deletion** (30–365 days, only user messages reset clock).
  - **`orbitd` solved:** Browser session capture daemon recording trajectories (BLAKE3 artifacts) *only* when `sand_orbit` is on AND privacy mode allows training (`USAGE_CODEBASE_TRAINING_ALLOWED`).
  - **Permissions & Memory:** New **Read-only Bot** mode (`read_only_mode`), **Queued bulk approval cards** (24 h TTL, `queueSmartModeApproval`), unattended approval expiry updated from 10 min → **30 min** (`SAND_AUTO_REVIEW_APPROVAL_TTL_MS`), memory extraction defaults to dedicated alias `sand-memory-extraction`, `audience: "shared"` for invited bots, per-bot skills (`scope: "bot"`), and 62 built-in bot use cases (adding `Gift Concierge`). <!-- allow-word: glossary -->

### 2.2 `updates-2026-11-13` (Mac 1.0.1, Server `656edf6` / dogfood `d83a709`, Cursor 3.29.15)
- **v1.0.1 is primarily a Team Bots & Meetings feature switch-on** (almost all code already shipped dark in 0.79.3/00b0aa1). Also conducts a full 825-line changelog audit (`v0.17.0–v1.0.1`) across 10 deep-dive areas (`01-turn` through `10-pages-app`) and a 3,650-module REA diff (`rea-full/`).
- **Team Bots & Roles (`client/`, `server/`, `team-deep/`):**
  - Roles computed from `viewer_is_owner` / `viewer_can_manage`: **Owner** (publish, shared memories, delete), **Manager** (setup, Slack/Teams, share, analytics, review learnings, shared connectors), **Collaborator** (chat).
  - **Delegated Credentials ("Allow Shared Logins"):** Owner/Manager shares their personal OAuth login; acts as asker first, falling back to delegator if asker lacks a login (`AttachGrokBotAgentDelegatedCredential`, team admin switch `GrokBotDelegatedAuthControls`).
  - **Review Learnings Queue:** Non-manager team memory/skill writes wait in `ListReviewItems`/`ResolveReviewItem` (shown to model meanwhile as untrusted "Unreviewed team notes", 4,000-char budget, never acted on alone).
  - **Team Bot Vault:** Bot-owned vault logins separate from personal Vault/1Password.
  - **Team Admin Controls:** `GrokBotTeamBotSharing` (`ALLOWED | ADMINS_ONLY | DISABLED`), `McpPolicyBlockedReason` (`Disabled by team admin` UI), SCIM directory & IdP (`GrokBotIdpConnection` ID-JAG), ROI preview, `team_approved` mark.
  - **Group Rooms Correction:** 20 card kinds (approvals, drafts, secrets, payments, consent) are **dropped in group rooms** (correcting `CARDS.md:56`).
- **Meetings End-to-End (`server/` §1 & §13, `live-results/live-meeting.md`):**
  - Server meeting host (`sand_pitman`, `recall_bot_id` points to Recall.ai) joins Google Meet, Zoom, Microsoft Teams (up to 3 h).
  - Separate **`meetingRequest` subagent** answers in meeting chat (`RespondInMeeting`), gated by a **chat reviewer** (`SubmitReview`, "Assume outsiders are present") + Jev trigger classifier; running notes summarized in <500-word windows; post-meeting summary written to a Page via `meetings` skill.
  - **New Local Mac Recording (`sand_pitman_local`):** macOS 14.2+ Apple silicon records system audio + mic (`sand-meeting-recorder`) and streams to **xAI STT with diarization** (`StartGrokBotLocalPitman`).
  - Microsoft Teams channel setup (`SetUpMicrosoftTeams`) adds org-level `team_readiness` hold and `ready_to_add` states.
- **8 New Tools (190 → 198 names):**
  - **`TS` (TypeScript Code Mode):** Embedded realm (`ts-agent-runtime` + `ts-agent-sdk` typed connector modules for Gmail, Calendar, Drive, Linear, Notion, Slack, Teams, Outlook, Atlassian, Datadog, Supabase, Shopify, Robinhood, X…) for automation runs (`tsAgentAutomations`; dogfood adds `tsAgentMainTurns`). Approval-needing calls pause and re-run the cell on approval.
  - **`UpdateVoiceSettings`:** 28 voices, speed `0.5x–2.0x` (0.1 steps; live-tested to 1.3x), language; new card-based Voice UI with live speed-drag preview.
  - **`MacReadPhotos`**, **`PhoneCall`** (list outbound calls), **`PostToGroupChat` / `ReadGroupChat`** (iMessage group hosted by owner), **`SendOrderUpdate` / `SendShoppingProducts`** (commerce cards split out of `SendToUser` behind `commerceSplit`).
- **Other Notable Additions:**
  - Prompt architecture: new `your_setup` section, `sharedPromptPrefixFirst` & `promptVolatilityOrder` caching experiments, lean automation prompt, frozen prompt `grok-bot-2026-11-10`; Auto Review drops severity-scoped variant back to one unified classifier.
  - Box reliability: 64 KiB streamed S3 PUTs with retries (fixes 250 MB file replies), bot-wall detectors (Kasada, Shopify, antibot), checkout recovery, mojibake checks.
  - Instant Page & stage file comments (`grok_bot_canvas_instant_comments`, `grok_bot_stage_comment_mode`); Quick Chat (`spotlight` preload bridge); nightly per-bot **Outcomes** and **Updates** (dream output).
  - **Built-in skills grew 54/56 → 69:** Added `microsoft-teams`, `shopping-connectors`, `subscription-management`, `usage-review`, `team-bot-links`, and 10 site playbooks (Air Canada, Alaska, American, Delta, Frontier, JetBlue, Booking.com, Marriott, Redfin, Zillow).

### 2.3 `updates-2026-11-16` (Mac 1.1.0, Server `6c92fae` / dogfood `0ecf2cc`) — "Bots Take Initiative"
- **Initiative = Two New Powers on the Existing Proactive Check:**
  1. **Read-Only Research Subagents:** On a research wake, the proactive check gets a specialized `Task` tool (Auto Review launch check skipped) to spawn up to **3 read-only researchers** (2 min, 8 steps, 3-reply parallel read plan across 11 connectors: Gmail, Calendar, Outlook, Slack, Teams, Drive, Docs, Sheets, Notion, Linear, GitHub). Reports are capped at 300 words (`## Facts` / `## Couldn't check`, no verdict), truncated at 12,000 chars, tag-scrubbed, and fenced as untrusted data.
  2. **Proactive Event Routines (later restricted on Nov 19):** Promoted from dogfood to latest; allowed the proactive check to save event-triggered routines (Slack, GitHub, Origin, Linear, Sentry, PagerDuty, Teams, email, webhook, Gmail "any new email", or polled `event_source`) checked by Auto Review classifier with no approval card, and trusted once saved.
- **`WakeParent` Upgrade:** Now takes a structured `reason` (message to deliver, decision needed, blocked, contact another bot, other) and can conclude the run with its outcome.
- **New `proactive-routines` built-in skill ID** (withheld from main chat).
- **Mac 1.1.0 Client:** Adds dark screens for nightly dream outputs (**Outcomes** and **Updates**), routine run history, Gmail/event-filter triggers, and **Factories** (all gated off live).

### 2.4 `updates-2026-11-19` (Mac 1.2.0 / 1.2.3, Server `0c58e4e` / dogfood `3329461`)
- **All 69 Managed Skills Captured Verbatim (`live/skills-all/`):** Every skill hash-matched against `/home/box/agent-data/managed-skills/cache.json` (`site-playbooks-allegiant` added, `team-bot-links` removed). Confirmed `flight-booking` tripled (12 KB → 35 KB), `shopping` grew (36 KB → 56 KB) with Gifts and Price Check Before Paying, and `purchases` tripled (14.5 KB → 45.5 KB).
- **Travel & Commerce (`travel/README.md`, `SHOPPING.md`):**
  - **Flights:** `FlightSearch` fans out up to 4 searches (base + 3 variants) in 12 s (+6 s/extra leg multi-city), merges bookable provider (inferred Duffel) + Google Flights SERP, supports **relaxed filters** (drops time → stops → airline in order and notifies user), per-row warnings (red-eye, long layover, airport/cabin mismatch), and gated `flightReturnPairs` (up to 48 pairs).
  - **In-chat Flight Booking (`FlightBook`, dogfood-only):** Two-call flow (check eligibility → collect passport/DOB/gender/contact → emit Link order card & end turn; falls back silently to airline-site browser checkout if ineligible). Flight receipt gains cancellation refunds including up to 9 **airline credit codes**. <!-- allow-word: glossary -->
  - **Hotels:** Booking starts immediately in same turn on hotel's own site; expired cards re-search within 150 m by name; search failures fall back to WebSearch; dogfood adds user-currency estimates ("about £…"). In-chat hotel `quote` port is plumbed but unwired.
  - **Car Rentals (Changed):** Bot now books them on the rental company's own site (12-company table, passes extras by ID, keeps corporate codes out of promo boxes).
  - **Shopping & Finance:** New `ViewCart`, `UpdateCart`, `shopping-deals` skill, X Money in-app approval, order tracking stepping up from daily to hourly; dogfood adds **Finance/Spending cards** and **`ReadPortfolio`** (taking over Robinhood, Coinbase, Alpaca, Finance).
- **13 New Latest Tools + 4 Dogfood Tools (1 removed: `UpdateFactory`):**
  - Latest: `HandOffToOwnerBot`, `ListGroupBots`, `RemoveGroupBot`, `ListMyChannels`, `ListRoutineRuns`, `UpdateReference` (bot background links/docs, replacing `UpdateFactory`), `CallerId` (with `place_phone_call` `from: my_number|temporary`), `AndroidSecureFill` (Digital Asset Links verified), `MobileReadPhotos`, `MobileWritePhotos`, `computer_executor` (fast Mac accessibility step model, up to 30 presses), `ViewCart`, `UpdateCart`.
  - Dogfood: `EditOwnMicrosoftTeamsMessage`, `computer_batch` (Cursor shared), `FlightBook`, `ReadPortfolio`. Dogfood `IOSReadHealth` expands 5 → ~31 metrics.
- **Key Architectural & Policy Shifts (`agent/`, `permissions-app/`):**
  - **Reversal on Proactive Routines:** Proactive check can **no longer create routines** — only `switch` an existing scheduled routine onto an event trigger.
  - **Routine Scripts (dogfood):** `TS` calls with `save: true` run model-free on future fires with a report-only prompt; `deliverTo: []` mutes without pausing; routine runs lose `SendToAgent`.
  - **4-Type Memory Split Rolled Out:** `world` (people/orgs), `user_profile`, `behavior` (standing instructions), `workstream` (projects) + `travel_preference`; background memory saver now leaves work rules to skills (`bot-learning`); 100-skill user library cap removed; skill revision/revert RPCs added.
  - **Context & Subagents:** Tool-output trimming always on (`14k/4k/2k`), host-served spilled reads (`#bytes=`, `#find=`), `computerUse` splits planning from `desktop_executor`; `subagentSendToUser` added in latest then parked in dogfood.
  - **Auto Review & Permissions:** Per-tool 4-level picker rolled out (`sand_permissions_panel: true`); large/binary `TS` writes decided by path + size + SHA-256 + 500-char preview (text read whole up to 64 KB, up from 16 KB); polled `event_source` calls Auto-Reviewed once at save time (`auto_review_allowed`); Google Analytics deletes join Tesla/Uber forced-ask floor (dogfood).
  - **Browser Anti-Bot Arms Race (off by default):** Cloudflare Turnstile solver (`MAX_CLOUDFLARE_SOLVE_CLICKS = 2`, plus `cleared_by_service`), daily **Castle stealth self-check** (9 probes), dogfood Bézier mouse/log-normal typing (`sand-browser-humanize.mjs`), 45-s new-tab retry on Akamai checkout soft refusals (Best Buy, Delta, Marriott, etc.), and **SCIM Bot-Owned Passkey Signer** (`SignGrokBotScimPasskeyAssertion`).
  - **Mac 1.2.0 / 1.2.3:** Command approval cards display invisible/odd Unicode chars as `U+XXXX` pills and enforce strict one-shot `Allow once`; prompt deep links block suspicious Unicode/dangerous patterns and confirm before inserting; no-network CSP for HTML previews (`sand-html-preview`); SSO connector cards; `sand_group_chats_read_only` signals group chats winding down.

### 2.5 `updates-2026-11-20` (Server `2bb5e41` / dogfood `e27388d`) — Team Bots in Slack & Poster Routines
- **New "Runs as the Poster" Slack Routines (`runsAsPoster` / `grok_bot_runs_as_poster`):**
  - Team Bot Slack-listener routines (Owner/Manager created, Slack triggers only, no external `deliverTo`) execute as **whoever posted the triggering Slack message** (or the team's shared account) and reply in that message's thread. Settles the 13 Nov unknown for UI's *"Who can use this routine? Only me / Everyone with access"* (`SetGrokBotAgentRoutineForTeam`).
- **Unlinked / Script / Webhook Posts:** Senders without a linked Cursor account arrive as `<automation_external_input>` (untrusted suggestion, no authority to send); can only use Bot's own `${VAR}` or delegated credentials. Whether Slack listeners fire on bot/webhook posts remains server-side Unknown; direct **webhook routines** (`{type: "webhook"}`) are the verified script trigger path.
- **Slack Workspace Access (new default-on org setting):** Team Bot shared with the whole org now answers any full Slack member without linking (linking still required for DMs; guests & Slack Connect remain blocked).
- **Dogfood `e27388d` preview:** Thread-scoped Slack listeners (`threadTs`), `also_send_to_channel` thread broadcasts, Slack forward tool, `TestRoutineFilter`, and 50-word Slack reply cap.

### 2.6 `updates-2026-12-01` (Mac 1.3.0 / dogfood 1.4.0-pre.71, Server `7554f10` / dogfood `c09b6e5`)
- **Per-Model Prompt Segments & Legacy Steering (`server/`):**
  - New `runner/prompt-segments/` selects prompt text by `model`, `model_party`, `gate`, and `experiment_arm`, pinned per compaction epoch.
  - Per-step nagging reminders (`send_to_user_silence`, `start_of_turn_ack`, `undelivered_reply`, `reaction_text`, `user_reply`) restricted to third-party models + Grok 4.5/4.5-beta (`legacy-steering-models.ts`).
  - First-step effort cap names 5 specific served models: `claude-opus-5-5`, `grok-4.5`, `grok-4.5-beta`, `gemini-4-neon`, `gemini-4-hydrogen`.
  - **502-Pair Plain-Language Prompt Rewrite (`promptRewrite`, off):** 178 system prompt paragraphs, 204 tool texts (17% shorter), 120 situational reminders.
  - **1-Hour Prompt Cache Re-render:** After 60 min idle, prefix re-renders and supersedes prior `<instructions_update>` blocks.
  - **Unconditional Prompt Rules:** Mandatory `unblock-research` skill before giving up; unconditional dead-link checking; repo work *offers* a Project instead of auto-starting one; Slack capped at ~50 plain-prose words.
- **Free Plan With No Cloud Computer (Unlisted):** `freeTier` flag, `SandFreeTierStatus` (`weekly_cap_cents`), SuperGrok upsell ("SuperGrok gives you a computer of your own", checkout blocked).
- **18 New Tools (223 total; removed `MacReadObsidian`/`MacWriteObsidian`):**
  - `ListRoutines`, `TestRoutineFilter`, `OfferAutomationPurchase`, `ReadFinance`, `ReadPortfolio`, `SendReservation`, `ReserveTable`, `SendTicket`, `SendEvents`, `FlightBook` (now in latest), `ManageXAccount`, `SearchSlackUsers`, `CheckSlackPresence`, `ForwardSlackMessage`, `AskOwnerToShareConnector`, `AndroidReadHealth`, etc.
  - Slack-listener routines gain `runsAsTeamAccount` option; `TS` gains `bot/decision` `decide()`.
  - Executors always fork parent context; skill reads skip output trimming; Anthropic native browser toolset (`helios_cua_browser_use`) built but off.
  - Always-ask floors expanded to Google Analytics deletes, WhatsApp Business sends, and Ashby changes; git control files (`.gitconfig`, `.gitmodules`, `*.git/`) require approval on truncated writes.
- **Mac 1.3.0 Client (105 changelog lines; 14 verified live):**
  - **External Approval Card** for Shop Pay ("Approve in Shop") and Link ("Confirm in Link").
  - **Auto-Approve Anchored to Product Card Price:** Rejects orders over shown price (+tax/shipping) or at a different store (`no_price`, `over_price`, `other_store`).
  - **Per-Routine One-Purchase Permission (`OfferAutomationPurchase`):** "Let this routine buy" dialog (price cap up to $3,000, recipient, saved address; buys once with default card and pauses).
  - **Suggested Routine Card** with safety-review reason (`cant_undo`, `security_settings`, `shares_data`, `sends_or_spends`, correcting `ROUTINES.md`).
  - **Tasks Page Rebuilt** (All / Archived / Ideas tabs, filters, tags, PR pills), **Vault** (Needs an update, Manage addresses), **Finance & Portfolio stages**, **Bcc on email drafts**, **Plugin Zip Upload** (`plugin-zip-archive.cjs`, up to 5,000 files / 64 MB, off), **Developer Mode** & **Dictation** (gated off), app-wide sentence case (~240 strings), **new `docs.grok.com/grok-bot/mcp` page**, and sign-in migrated to `accounts.spacexsi.com`.

### 2.7 `updates-2026-12-03` (Mac 1.4.0 / 1.5.0 / 1.6.0, Server `02ae337` / dogfood `52f5bff`)
- **Mac 1.4.0 (30 Nov) Ships 1 Dec Dogfood + Three New Surfaces:**
  - **Pages Consent & Link Guard:** Asks before a Page reads live connector data, makes changes, or runs routines (all 7 combinations); warns before opening page links (correcting `ARCHITECTURE.md`).
  - **Routine Buying Refined** ("Buys once on {when}. Permission ends {ends}", "Renew purchase permission"), **Trusted Group Chats** (connector sharing pauses if a new person joins), **Screen Element Picking**, **Tickets/Events**, **Customer View** (internal persona switcher), **Routines Manager screen**, **Team Tailnet Connect**, **Voice-Call Host Window** (`preload-voice-host.cjs`, 18 methods), **Braze Push SDK** (off), and **built-in Mac Obsidian connector removed**.
- **Mac 1.5.0 (Unannounced intermediate) & 1.6.0 (1 Dec):**
  - **Quick Chat renamed to "Point and Chat"** everywhere (`spotlight.*` IPC retained), with real spring-animated element picker & sidebar card.
  - **Apps Preview & Publish Guardrails:** Preview builds ("Generate preview", "Preview build failed", preview build limits), publish refusals ("Disabled by Cursor", default-branch check), reverses "publish without asking" → *"Run {appName} so I can preview it, then propose publishing it again"*.
  - **Managed-Mac Privacy Pane:** "Device Control and Data Access" (requires Mac admin credentials alongside Screen Recording).
  - **Instagram** separated as its own connector; Page feedback (Good/Bad page); Group chats closing date (`sand_group_chats_sunset_notice`); Account merge progress UX.
- **Server `02ae337` & Dogfood `52f5bff`:**
  - **Task Threads as User Channel:** Added `SendToThread` & `ReadThread` (folded into `SendToUser` 9 days later!); subagents write directly to the task thread instead of only via `WakeParent`.
  - **Managed Flight Bookings:** Added **`FlightBookings`** (lists live/stored in-chat bookings, PNR, e-tickets, refunds) and **`FlightCancel`** (live refund quote + Cancel booking card; never cancels silently).
  - **89-Port Capability Bus (`tool-required-ports.ts`):** Every tool declares required ports (`email`, `flights`, `threadSends`, `tsAgents`, etc.) instead of ad-hoc gates.
  - **`TS` Code Mode HTTP Fetch:** `bot/http` (`httpFetch` GET/HEAD only, 512 KB cap, 100 calls/run, strips auth/cookie headers) + script linting + judging-only saved scripts; event triggers drop `every` polling interval.
  - **Site Navigation & Anti-Bot Layer:** Added 11 bot-wall detectors (ByteDance, Ticketmaster, Xiaohongshu, Shopee, JD, Qrator, Galaxus, Fastly, SiteGround, Baxia, F5-ASM).
  - **Dogfood `52f5bff`:** Full **no-computer plan prompt** (`computerUnavailableOnPlan`), **`verification_criteria`** contract on executor `Task` launches, **`PlacesCard`** tool (max 10 places, 4 cards/turn), and memory surface visibility reporting.

### 2.8 `updates-2026-12-12` (Mac 1.7.0 → 1.11.1, Server `f998b54` / dogfood `9975a0d`, Android 1.31.0)
- **Major Server Tools Update (`server-tools/`): 14 New Latest Tools + 5 New Dogfood Tools (239 → 244)**
  - **Latest (`f998b54`):**
    1. `SetPurchaseAutoApprove` (`{enabled: boolean}` — owner private chat only, requires typed yes to exact question, never a card tap)
    2. `FlightChange` (two-call flight modification: search options → card tap executes change)
    3. `OfferGift` (recipient picks from 2–6 `ProductSearch` items on a published page with USD cap; `SubmitGiftAnswer`, gate `giftOffer`)
    4. `SendQuestion` (structured 1–8 questions, 1–6 options each, `multiSelect`, `allowCustom`, `dismissOnMoveOn`, `reply_to`, `task_id`)
    5. `HangUpPhoneCall` (ends inbound call on iMessage/RCS/WhatsApp turn; auto-ends at 10 min)
    6. `JoinSlackChannel` (`channel`, only when asked)
    7. `ListPasskeyLogins` (lists sites where Bot holds its own passkey, e.g., `acme.okta.com`)
    8. `LookAtScreen` (reads a live meeting's shared-screen text, omitting credentials)
    9. `OfferMessagingSetup` (`imessage`: `setup | add_number | unlink | status`)
    10. `AndroidReadMessages` (`list_threads | read_messages | search`, limit ≤50; requires Default Assistant)
    11. `AndroidSendMessage` (E.164/short code, ≤1600 chars; always asks)
    12. `PlacesCard` (promoted from Dec 3 dogfood)
    13. `ReportEventListings` (subagent reports event listings to parent)
    14. `RunEvaluationTask` (runs helper with `skillOverlay` up to 24 candidate skill edits, 3–500 steps / 1–50 min, cannot override Cursor-managed skills)
  - **Dogfood (`9975a0d`, promoted to latest on Dec 15):**
    1. `CallApp` (calls published private/team app hosts `apps.grok.bot` / `apps.cursorusercontent.com` as the user with single-use credentials; mutating HTTP methods require approval card)
    2. `LeaveSlackChannel` (leaves as Bot's own Slack account on verified teammate ask)
    3. **`ManageVoiceAgent`** (22 actions: `list_voices`, `generate_agent`, `create/list/get/update/delete_agent`, `create/list/get/update/delete_tool` [`end_call`, `transfer_call`, `transfer_to_agent`, `api_request`, `web_search`, `x_search`, `search_knowledge`], `create/list/get/update/delete_guardrail` [`block | redirect | escalate | warn`], `list/provision/attach/release_phone_number`, `get_transcript` — builds xAI-hosted inbound phone agents; going live binds cryptographic fingerprint of instructions/tools/guardrails on approval card)
    4. `ReadGroupHistory` (`before` cursor)
    5. `ReadPurchaseAutoApprove` (read-only status check)
  - **`SendToThread` Retired:** Folded into `SendToUser` with `channel: "task:<key>"`; cards gain `task_id`. Ports expand `89 → 93` (`96` dogfood) across `284` (`289` dogfood) tools with a formal **tool traits table** (`159` mutating, `106` read-only, `19` local_box + flags like `privateHistory`, `credentialSurface`, `ownerDevice`).
  - **~181 New Server RPCs:** Do Not Call (`CheckGrokBotOutboundCall`), Page Access Requests, **Projects & Activity Inbox** (`RunProjectProactiveHookNow`, `PROJECT_MESSAGE`/`PROJECT_THREAD`), Agent Update Cadence (`OFF | DAILY | WEEKLY`), Tailscale exit nodes & company CA, Inference Hook audit (`ReportTeamHookRuntimeEvent`), Private Inference org lock, Suggested Replies/Products, Bot Ownership Transfer (dogfood), Private Worker Pools & Customer-Hosted Computers.
- **Server Prompts & Proactivity (`server-prompts/`):**
  - **Check-in Standing Preferences:** Single free-text document replaced whole via `EditProactivityPreferences`, read by every check-in, editable *only* on owner-driven main-chat turns (one-time asks explicitly kept out). Check-ins cannot show cards or approve event sources, and save owner learnings to `user_profile`. Dogfood adds cross-agent check-ins.
  - **Helper Time Clocks:** `wallClockWrapUp` ("This task is about to reach its time limit…") and `turnBudgetClock` (starts at 3 min, repeats every 5 min, wrap-up at 85% / last 5 min); pushes back on premature `Blocker: time_budget`.
  - **Prompt Rewrite Concluded:** `promptRewrite` gate & 6 pair files deleted; **113 of 477** pairs adopted the plainer rewrite permanently.
  - **New Assistant-Focused Compaction Prompt:** Structured around *Standing User Rules & Preferences*, *Agreed Decisions*, *Exact Facts/IDs*, and *Recent Dated State* ("latest wins").
  - **Cursor → Grok Build Rebrand:** 60 prompt literals updated; second 54 KB Auto-review classifier added for Grok Build (`project_permissions.auto_run`); `cursor-agent` card replaced by links.
  - **Routines & Dining:** Pre-save connector check; routines needing Mac/phone apps auto-pause and explain why; gated `grok_bot_bot_owned_routines`, `grok_bot_routine_mentions`, `groupChatAutomations`; routine runs can propose edits to the bot's own routines/skills; **26 new dining booking-site notes** (Tock, TheFork, TableCheck, Tabelog, CatchTable, OMAKASE, Toast Tables, etc.) + shared Dining booking rules.
  - **Auto-Review Media Blobs:** Binary payloads replaced by `[base64 binary omitted: format, size, SHA-256]`; WriteFile decodes UTF-16/Win-1252 and recognizes safe binary formats (image, PDF, ZIP).
- **Mac Client 1.7.0 → 1.11.1 (`client/`):**
  - **Point and Chat (Live On):** Menu-bar nudge window (`preload-spotlight-menubar-nudge.cjs`), hands-free voice call on open, multi-pick with `⌘`, `Tab` to switch Bots, exclusive global hotkey + non-activating window in `sand_window_capture.node`. Sends picked accessibility tree + PNG crop.
  - **Settings v2 (Live On):** 6-page modal (Account, General, Bot, Permissions, Vault, Usage); Your Computer section (Trusted CA, local egress, local execution, Tailscale sign-out).
  - **Local Mac MCP (`desktopMcpOp`, off):** Runs stdio or localhost HTTP MCP servers directly on the Mac.
  - **Generic `wireCall` IPC Bridge:** Single allowlisted bridge replacing individual IPC methods across **123 Cursor routes** (+ 2 `box:` routes; host allowlist has 126/129 routes).
  - **Pages Live Data (`sand_page_config`, Live On):** 120 calls/hr, 1,000/opening, 3/s burst 10, 128 KB/read, 5 pending asks max, `"simple"` permission ask UI ("Is it ok for this Page to use {connector}?").
  - **Security Key Account Picker** (`sand-webauthn-signer` `select-account`); Hidden Bots drag-to-hide; Windows local CUA catalog (`sand_enable_local_cua_windows`, off); Dictation settings moved into main preload (1,000-term dictionary, 200 snippets, per-app tone, off); Skill Diff Cards (`grok_bot_skill_diff_cards`, off); STL 3D preview (`sand_desktop_stl_preview`); Library Orders UI (off); Projects & Tasks page & Meeting Accounts (`sand_pitman_v2`) built and off.
- **First Mobile Reverse Engineering: Android 1.31.0 (`phone/`):**
  - React Native (Expo) + Hermes v98 bytecode (`49.3 MB`, 134,607 strings, 5,723 English catalog entries, 607 switches, 326 RPCs) + OTA updates from `api2.cursor.sh/updates/sand-mobile/api/manifest`.
  - **Default Assistant & SMS:** Registers `GrokBotVoiceInteractionService` / `ASSIST`; full SMS read/send + draft card UI built in JS/Kotlin, **but Play 1.31.0 manifest declares zero SMS permissions** (likely awaiting Play policy approval).
  - **Phone-Only Features:** Health Connect (`READ_HEART_RATE`, `READ_RESTING_HEART_RATE`, `READ_SLEEP`, `READ_STEPS`), unreleased **Google Home SDK** (`homegraph` mapped behind `IOSReadHome`/`ControlHome`), Android home-screen widget (`GrokBotStatusWidgetProvider`), geofenced location reminders, phone-only `### Searching` voice prompt section (anti-guessing + `work_overheard`/`work_landed` rules), Play/App Store credit packs (+30% markup), and Play Integrity trial attestation.
  - **Bytecode Device Tool Limits:** 3-min tool budget (`180,000 ms`), 5-min permission wait (`300,000 ms`), max 16 held calls.

### 2.9 `updates-2026-12-15` (Mac 1.11.2 / 1.11.3, Server `f8eb480` / dogfood `f0c72f8`, Grok Build 3.34.23) — **Apps Launch Deep Dive**

#### A. Complete End-to-End Architecture of Grok Bot Apps (Build, Host, Database, Identity, Secrets, Security, Calling)
1. **Delegation Model (Grok Bot → Grok Build Cloud Agent):**
   - Grok Bot does **not** build apps on its own Firecracker computer. When a user asks for an app, the Bot calls `CloudAgent` with `action: "launch"`, `new_repo: true`, and a 3-part brief (*what it does*, *constraints*, *"Done when"*), instructing the agent to use `add-app-identity` and forbidding home-made logins.
   - The server appends *"This request starts a new project: create its repository with `cursor-cloud-create-repo` before you write code."*
   - The Grok Build Cloud Agent creates an **Origin** repository, scaffolds a **Next.js 16.2 + shadcn** app (`npx shadcn@latest init -d`, `next dev -H 127.0.0.1`, `Sec-Fetch-Site` CSRF check instead of `Origin` vs `Host` because of the hosting reverse proxy), builds & tests it locally (live probe: 182 steps, ~20 min), and returns a screenshot + preview.
   - Mac 1.11.3 shipped **zero new App code** (all 55 `AppPublishService` RPCs, Publish card, App Secrets card, Preview tray, and Library Apps section were already in 1.11.1 — the Dec 14 launch was a server rollout via `grok_bot_apps`).
2. **Hosting & URLs (Inferred: Vercel on AWS Lambda + Neon Postgres):**
   - Hosted apps serve at `https://<slug>.<apex>/` where `<slug>` is 1–52 `[a-z0-9-]` chars and `<apex>` is **`apps.grok.bot`** or **`apps.cursorusercontent.com`**; preview hosts use `<16 base32 chars>--preview`.
   - Docs state each team/user gets an isolated dedicated hosting account.
   - **Three independent code signals point to Vercel + Neon Postgres (Inferred):**
     1. Reserved secret prefixes forbidden to agents: `CURSOR_`, `VERCEL`, `AWS_`, `LAMBDA_`, `NOW_`, `DATABASE_URL`, `POSTGRES_`, `PG`, `NEON_` (plus browser prefixes `NEXT_PUBLIC_`, `VITE_`, etc., and `_HANDLER`, `NODE_EXTRA_CA_CERTS`).
     2. Generated `cursor/identity.js` checks `CURSOR_APP_ID` or `VERCEL` to detect deployed mode.
     3. Migration script reads `DATABASE_URL_UNPOOLED` (Neon's Vercel integration variable).
3. **Database Provisioning & Preview Isolation:**
   - Declared by a single file: **`cursor-app.json` = `{"database": "postgres"}`**.
   - At publish, Grok Build auto-provisions Postgres and injects `DATABASE_URL` and `DATABASE_URL_UNPOOLED`. Build runs `next build && node scripts/migrate.mjs` (taking a Postgres advisory lock on `DATABASE_URL_UNPOOLED` to apply `migrations/*.sql`).
   - Locally (on the build machine), `src/lib/db.ts` falls back transparently to **PGlite** (WebAssembly Postgres in `.pglite/` or memory).
   - **Preview & Production share one database**, separated by a **`stage`** column (`"production"` vs `"preview"`) surfaced by `identity.stage`.
4. **Built-in Viewer Identity & Sign-In Gate (`add-app-identity`):**
   - One `cursor-cloud` MCP tool call (`add-app-identity`, 233 ms in live test) generates `cursor/identity.js` (v4, *"Do not edit: publish-app keeps it current"*) and `cursor/identity.dev.js` (mock *"Dev Viewer"* locally).
   - **Reverse-Proxy Auth Architecture:** Unauthenticated visitors redirect to `<website>/api/apps-gate/authorize?apex=…&slug=…&return_to=…&login=cursor|grok`; desktop calls `CreateAppsGateTicket` (10 s timeout) and opens `https://<slug>.<apex>/__cursor/callback?ticket=…`.
   - On every authenticated request, the proxy injects **`x-cursor-identity-v2`**, an **RS256-only JWT** (60 s clock tolerance) with issuer `https://api.cursor.com/apps/identity` (`CURSOR_APP_IDENTITY_ISSUER`), audience `CURSOR_APP_ID`, and JWKS fetched from `<issuer>/keys` (cached, 5 s timeout, max 1 refetch/min per unknown `kid`).
   - Token identifies either a **person** (`userId`, `email`, `name`, `teamId`, `teamRole: admin|member`) or a **service API key** (`kind: "key"`, `ownerUserId`/`ownerTeamId`, `teamRole: "service"`). Apps call `requireIdentity(request)` (returns viewer or `401`) and never touch passwords or session cookies.
   - `CloudAgent get` (`f8eb480`) now reads `AppPublishService.ListApps` and tells the Bot *"Cursor asks each visitor to sign in before the app loads, so the app needs no login, password or passphrase of its own"* (fixing 1.11.2's passphrase issue).
5. **App Secrets (`request-app-secrets`, `bind-app-secrets`, `list-available-secrets`):**
   - New `f8eb480` Bot rule: Bots must **never** ask for app keys in chat, `secret-request`, or Vault; keys go exclusively through the Cloud Agent's **Secrets card** (`request-app-secrets`, up to 32 secrets matching `^[A-Z_][A-Z0-9_]*$`).
   - Values are injected as `process.env.NAME` on next publish and never shown to the agent.
   - Scopes: *this app*, *all team apps*, or *all your apps* (`WidenAppSecretScope` widens an existing secret to a new app). Public apps cannot use team secrets.
6. **Publishing, Checks, AI Security Review & Access Controls:**
   - Cloud Agent calls `publish-app` (`ProposePublish`) with `preview_url` → renders `publish-approval` card in chat (Bot calls `CloudAgent publish_app` only as fallback behind `grok_bot_publish_confirm_card` + `grok_bot_cloud_agent_publish_app`).
   - User clicks **Publish** (`ConfirmPublishProposal` with `via: "grok_bot"`) → server executes `CREATING_REPO → PROVISIONING → BUILDING → ASSIGNING_URL → READY|FAILED`.
   - **4 Always-On Deterministic Checks:** (1) block secrets in files, (2) block credential/key files, (3) exclude `.env` files, (4) strip source maps.
   - **AI Security Review (`PublishReview`):** Returns `REVIEWING | PASSED | WARNINGS | BLOCKED | FAILED` + structured findings; supports versioned team custom review instructions (`TeamAppsReviewRules`) and admin override workflow (`DashboardAppReviewOverride`; malicious code, hardcoded secrets, and exposed credentials are non-overridable).
   - **39 Refusal Reasons** (`credentials_in_files`, `review_blocked`, `public_not_allowed`, `database_needs_confirmation`, `usage_limit`, `agent_archived`, etc.) and **14 Auto-Publish Hold Reasons** (`adds_database`, `access_change`, `default_branch`, `publish_in_flight`, `removes_live_changes`, hourly/daily caps, etc.).
   - **Visibility & Roles:** *People you invite* (private), *Team*, *Everyone in your organization* (`open_to_organization`), or *Public* (off by default on Teams/Enterprise). Roles: `Viewer` (open private app) vs `Editor` (open & republish from agents; read-only dashboard without secrets/access controls). Enterprise data retention unpublishes inactive apps after 60–365 days (30-day warning; database & secrets unrecoverable).
   - **Automated Access & `CallApp`:** Promoted from dogfood to latest `f8eb480`. Bots call private/team apps via `CallApp` (single-use credential, approval card for mutating HTTP methods); external scripts/CI authenticate via `x-cursor-app-token: $CURSOR_API_KEY` header. New host route `RevealGeneratedAppSecret` exists for protected public-app passwords (not yet wired in Mac 1.11.3).

#### B. Other Dec 15 (`f8eb480` / `f0c72f8` / Mac 1.11.2–1.11.3) Server, Client & Docs Updates
- **Latest `f8eb480` = Dec 12 Dogfood Promoted + 228 Fresh Texts:**
  - All 5 Dec 12 dogfood tools (`CallApp`, `LeaveSlackChannel`, `ManageVoiceAgent`, `ReadGroupHistory`, `ReadPurchaseAutoApprove`) promoted to shipping (`239 → 244` tools).
  - Promoted behaviors: own-number outbound calls without approval card, texted-yes/👍 order payment, repository-connected auto-resume, 96 movie showings cap, check-in rule, model fallback on subagent resume.
  - Fresh in `f8eb480`: X Money 3DS card challenges, `ProductSearch` price & currency filters, duplicate-order guards, Team Bot Vault secrets overriding personal secrets in Shell, shared Outlook mailboxes, `FlightBook` loyalty/KTN/redress numbers, video caption guidance (`generateVideoCaptionGuidance`), Mac & Windows local CUA (`localCuaWindowsBackground`), personal Bot skill folders (`scripts/`, `references/`, `assets/`) + 17 new skill-source/file/rollback/ownership-transfer RPCs.
  - Six `loginHandoff*` gates and `cloudAgentDurableWatch` graduated to always-on.
- **Dogfood `f0c72f8` New Capabilities:**
  - **`OneNote` Connector:** 11 REST tools (`create_notebook`, `create_page`, `create_section`, `get_me`, `get_next_page`, `get_page_content`, `list_notebooks`, `list_pages`, `list_section_groups`, `list_sections`, `update_page_content`), added to Microsoft 365 bundle and `onenote.com` map.
  - **`MeetingScreenShare` Tool:** Shares the Bot computer's live display into an interactive meeting (`start | stop | status`); owner/trusted teammate only; blocks password managers, sign-ins, cards, passkeys, and Secure Forms while sharing; auto-stops on meeting end/time limit.
  - Reaction notifications waking Team Bots; recognizing other Grok Bots in meetings (`<someone>'s Bot`).
- **Mac 1.11.3 Delta:** Only 3 new UI strings (referral credits offer: `$25` cap, `$10` email / `$15` paid, `grok_bot_referral_credits` off), plus "Track package"/"Track on {carrier}". Seven live switches flipped ON on Dec 15: `grok_bot_messaging`, `grok_bot_private_bot_own_skills`, `grok_bot_vault_env_secrets`, `sand_desktop_stl_preview`, `desktop_hybrid_tls_key_exchange`, `grok_bot_microsoft_work_account_default_desktop`, `sand_microsoft_admin_approval_help`.
- **Outlook Trigger Discrepancy:** `outlookTrigger` is in builds since `f998b54` (gated off, personal bots only, must be sole trigger), but its prompt rule states *"It can take up to an hour to wake on new mail"* (contradicting 1.11.3 changelog's *"as soon as the message arrives"*).
- **Dec 15 Official Docs Overhaul (`docs/DOCS-DIFF.md`, 70 pages):**
  - Rebranded Cursor → Grok Build / SpaceXSI; replaced monolithic security/FAQ with **6 dedicated `security/*` pages**: TLS 1.2+ & AES-256, **Enterprise Customer-Managed Keys (AWS KMS)**, **SOC 2 Type 1** + ISO 27001/42001, **Dedicated Egress IPs** on request, **48-hour automated member-offboarding data deletion**, up-to-daily OS image rebuilds blocking exploited CVEs, setup files (20/team, 256 MB each, `SETUP_FILE_<NAME>_URL`/`_SHA256`), setup scripts running as `root` when sudo is off, full **Audit Log** (~30 event names) and **Action Recording** OpenTelemetry schema (`cursor.grok_bot.*`, `server` vs `client` provenance, 8 KiB shell / 32 KiB message caps).
  - Phone calls expanded to **US, Canada, and UK**. New `apps`, `pages`, and `make-and-share-a-page` (Save as PDF, `Cmd/Ctrl+Shift+C` comment shortcut, delete from Library).

---

## 3. PR #166 `changelog/` Code Traces (`selected-features.md`, `trace-A`..`trace-D`)

PR #166's `changelog/` folder selected **93 foundational Grok Bot desktop features** from `v0.17.0` through `v0.75.5` (explicitly excluding mobile, Slack/Teams, X tagging, Team Bots, and cosmetics at that stage) and traced each one into the unpacked v0.75.8 desktop bundle, wire schema, live Statsig configs, and probes:

| Trace | Features | Core Code-Verified Internals Traced |
|---|---|---|
| **`trace-A.md`** | A01–A29 (17 traced) | **Primary Bot & Reply Loop:** Single server-stored `main_agent_id` (`SetGrokBotMainAgent`/`SetPrimaryBot`); `GrokBotChangelog` announcement schema (`NEXT_WORKING_WINDOW`, `MORNING`); `SendToUser`-only speaking & Reply-first acks (2.8–7.4 s); priority client lanes (`person` vs `background`); per-message `clientNonce` dedupe (`ACCEPTED_TEMPORAL`/`DUPLICATE`). **Status & Notifications:** `GrokBotAgentLiveState` activity verb→phrase pools (800 ms hold, animated avatar in 1:1, `"Digging around"` for search); main-process decider `C2`/`VP` fires silent `agent-done` toast on every `lastMessageId` change (256-ID dedupe, 5 s throttle, 140-char preview, focus/read suppression) and critical `agent-needs-input` (`"{name} is waiting for you"`). **Bot-to-Bot & Voice:** `SendGrokBotAgentMessage` (batch-delivered when busy, admin `grok_bot_bot_messaging_controls`), `CreateAgent` + `ListSections`, server-harness realtime voice agent (`search_conversations` across `this-chat`/`earlier`/`everything`, calls logged under `voice-calls/`, `send_task` → `voice:<call>` handoff survives hang-up), `SearchBotTemplates` + `Verified` publisher badge. |
| **`trace-B.md`** | B01–B34 (34 traced) | **Memory:** Server-side versioned `GrokBotAgentDefinitionMemoryShard` (`profile`, `journal`, `shared_profile`, `shared_journal`, 500-char fact cap), shared across a bot's sessions (`MAIN`/`DM`/`GROUP`); `DeleteGrokBotAgent` server erase (shared box files persist). **Skills & Routines:** Fingerprinted server skill cache (`PublishGrokBotUserSkillsSnapshot`), 200 plugin skill cap (up from 24), 22 `site-playbooks-*` with Dispatch snippets for `computerUse`, phased `slides`/`slides-executor` subagent decks; isolated routine runs with own `requestId` transcript & Close Chat, literal delivery line in `automation.json`, creation-anchored `@every 5m` & ±15-min flexible `CRON_TZ` windows, 300/hr total & 200/hr per-routine limits, server **Spend Guard** nudging/pausing unread routines (`spend-guard:*`), self-deleting single-PR GitHub watches, Bearer-authenticated webhook routines (`<webhook_event>`), Linear/Sentry/PagerDuty event listeners, routine sign-in pause/resume & daily-capped `AuthenticateMcpServer` reconnect cards. **Templates, Onboarding & Approvals:** `CreateBotShareJson` (`PUBLIC`/`TEAM`) → `CreateGrokBotAgentFromTemplate` (paused untrusted routines, localized greeting), `ensureDefaultMainAgent` + `JOB_ROLE` onboarding, `isKickstartRequested` intro turn; server-side **Auto Review** (`ResolveGrokBotAutoReviewApproval` `APPROVED`/`DENIED`/`ALWAYS`, `cautionNote`: `cant_undo`/`security_settings`/`shares_data`, `proposedRule` savable even after expiry); cascading `InterruptGrokBotAgentRun` stop, `CloudAgent` Projects (`project: true`), stream/hang timeouts, `PROVIDER_CONTENT_BLOCKED`, server model aliases (`sand-default`, `sand-automation`, `sand-cua`), and `pendingAuthWatches` auto-resume after OAuth. |
| **`trace-C.md`** | C01–C30 (29 traced) | **Cloud Computer & Networking:** `EnsureSandBox {supports_asleep_box}` (`ABSENT`/`HIBERNATED`/`STARTING`/`RUNNING`), fixed pod ports (exec `1337`, terminal `1338`, noVNC `6080`, window router `1339` + fork noVNC `6081` for 1920×1200 per-Bot screens, host gateway `1340`, egress tunnel `8790`/`8791`), 30-min/5-min idle park, `GrokBotBoxIntent` pre-thaw, `WatchSandBoxMigration` live pod updates, `disk_pressure` (`NONE`/`SOFT`/`HARD`), timezone sync, and local egress WebSocket tunnel refusing private/VPN IPs. **Write-Only Secrets & Local Mac:** `RequestUserForm` preflighted against live DOM refs (`SubmitGrokBotUserForm`, write-only receipts), server **Vault** (`LOGIN`/`CARD`/`CONTACT`, native `sand-card-text-recognition` OCR), 1Password (service account + brokered OAuth), chat-pasted password handling, OTP auto-reading from Gmail/Outlook/Bot inbox; Mac `SandMachine` `always`/`ask`/`never` policy (`WatchGrokBotUserComputerRequests`), `detached` background Mac shells + `AwaitShell`. **Email, Connectors, Money, Pages & Media:** Native Bot inbox (`CheckEmailInboxAvailability`/`ClaimEmailInbox`, `+tag` routing, `DraftExternalMessage` vs `SendEmail` with `unsolicited: true` one-click unsubscribe), `mcp-app` sandboxed iframes, `InstallPlugin` host-authored connect cards, `McpError`/`McpRecovery` schema repair & `retry_after_ms`, `RaiseGrokBotVirtualCard` + WebAuthn passkey ceremony (Stripe Link / Shop Pay), Plaid Finance connector instructions, **Pages** (compiled React `.canvas.tsx` + `data_json` + `canvasSelection` click-to-edit), `GenerateVideo`/`GenerateImage` in subagents, markdown `[1](url)` citation chips & `$TICKER` pills, and `RequestScmConnect` (GitHub/GitLab/Bitbucket/Azure DevOps). |
| **`trace-D.md`** | D01–D12 (12 traced) | **Turn Engine & State:** Optimistic local transcript insert via `clientNonce` + 2,000 ms progress-bar delay + `GetGrokBotSendStatus` durability check; `InterruptGrokBotAgentRun` + `stale_after_ms` watchdog; reverse-walk stale widget dismissal (`widgetSkipped: true`); collapsed expiry lines naming bot/connector; `EndGrokBotBoxHandoff` (`BUTTON`/`VIEWER_CLOSED`/`DISMISSED`) waking resume workflow; server-hosted connectors surviving box sleep; `GetMcpTools`/`GetDynamicTools` runtime schema discovery; 120 s idle / 60 min max MCP timeout (`mcp_reconnect_config`); race-safe per-tool permission toggle with `keep_disabled_tools: true`; `ReportGrokBotClientPresence` non-waking switch/focus intents; `sand_attachments_via_server` chunked attachment reads while box sleeps; and `x-cursor-timezone` header live schedule updates. |

---

## 4. Marketplace, Skills & Official Docs Architecture

### 4.1 Marketplace Bot Templates (`marketplace/`)
- **Counts:** **90** public listings in `marketplace/all-listings.json` across **10** declared categories (`From Grok Bot Team` 54, `Marketing` 11, `Personal` 9, `Engineering` 4, `Product` 4, `Sales` 3, `Design` 2, `Operations` 1, uncategorized 2; plus `Recruiting & People` and `Customer Success` category tabs). `marketplace/bots/`, `marketplace/raw-templates/`, and `CREATORS.md` hold **91** unpacked templates (adding `video-director` / "Director Bot" by Xi Yan, absent from `all-listings.json`).
- **Anatomy of a Grok Bot Template (`marketplace/bots/<slug>/`):**
  1. `bot.json` — `listing` metadata (`slug`, `name`, `description`, `defaultAvatar {shape, color}`, `category`/`categories`, `shareId`, `creator {name, profilePhotoUrl, handles}`), `profile` (`name`, `title`, `description`, avatar), and `plugins[]` (referenced by `pluginId`, e.g., `674` Slack).
  2. `memory.md` — Seeded `profile.md` / `log/` facts (no secrets, no `[episode]`/`[note]` lines).
  3. `routines/` — Pre-packaged `automation.json` definitions (**148 routines** across **67 of 91** bots). On import, every routine starts **`enabled: false` (paused) and `provenance: untrusted`**.
  4. `skills/` — Bundled template skills carrying `{name, description, content}` (**460 skills** across **77 of 91** bots; no supporting scripts/assets).
- **Sharing & Import Mechanics:**
  - User clicks *Share → Create template* → hidden prompt invokes `export-bot-template` skill → strips PII/secrets, writes a getting-started skill, packs with `CreateBotShareJson` (`PUBLIC` or `TEAM`, team admin configurable: `Public` / `Team only` / `Off`), returns share URL.
  - Importing calls `CreateGrokBotAgentFromTemplate` with app `language`; server runs a quiet conversational setup turn (`setup.isConversationalSetup`) and greets in the user's language. Deleting a source Bot deletes its published template.
  - Bots discover templates via `SearchBotTemplates` and emit `bot-template-share` cards; official Grok Bot Team templates carry a **Verified** publisher badge.

### 4.2 Skills Architecture (`skills/` + Nov–Dec Evolution)
Grok Bot organizes reusable instructions into **six distinct skill layers**:

| Layer | Count / Cap | Storage & Loading | Supporting Files & Permissions |
|---|---:|---|---|
| **1. Built-in Managed Skills** | **56** (Oct 27) → **69** (Nov 19) | `/home/box/sand-data/managed-skills/skills/<id>/SKILL.md` + `cache.json` (later `/home/box/agent-data/managed-skills/`) | `SKILL.md` only. Covers domain workflows (`flight-booking`, `shopping`, `purchases`, `routines`, `slides`, `code-changes`, `sign-in`, `microsoft-teams`, `shopping-connectors`, etc.) and **32+ `site-playbooks-*`** containing copy-paste Dispatch snippets for `computerUse` subagents (which cannot read skills directly). |
| **2. Server-Served Platform Skills** | **4** captured (`canvas`, `meetings`, `unblock-research`, `vault`) + **4+** code-named (`app-ui-map`, `proactive-routines`, `shopping-deals`, `bot-learning`) | Never written to box disk; loaded exclusively via `Skill` tool | Dynamically shaped by server to the bot's active tools (e.g., `meetings` changes when meeting tools are absent). `canvas` includes `sdk/reference.md` + ~30 `.d.ts` files. |
| **3. Marketplace Plugin Skills** | **2,456** `SKILL.md` across 478 plugins (account-wide; **200/bot cap**, up from 24) | `/home/box/sand-data/plugins/cache/cursor-public/<plugin>/<commit>/` | **12,172 supporting files** for 1,188 skills (`8,622` references, `610` scripts, `507` assets, `454` evals, `866` code files across Python/sh/JS/TS/PS1; total **15,358** files in `plugin-skills-part1/2.zip`). Read-only to bots. Immediately readable on disk after `InstallPlugin` (no longer strictly waiting for next turn); searchable mid-turn via `Skill` tool. |
| **4. User's Workflow Library** | **Uncapped** (100-skill cap removed Nov 19) | `/home/box/sand-data/workflows/<id>/SKILL.md` + server store | Shared across all of the user's personal Bots; supports version history & rollback (`ListGrokBotSkillRevisions`, `RevertGrokBotSkill`). |
| **5. Per-Bot & Team Bot Skills** | Per-Bot (`scope: "bot"`) / Team-wide | Stored on Bot definition (`GrokBotAgentDefinitionSkill`) + Agent Store | Rolled out for personal Bots Dec 15 (`grok_bot_private_bot_own_skills: true`); supports folder layout (`scripts/`, `references/`, `assets/`), linked skill sources, `RunEvaluationTask` A/B skill testing (up to 24 overlay files), and `grok_bot_skill_diff_cards` (gated off). On Team Bots, non-manager skill edits enter the **Review Learnings** queue. |
| **6. Marketplace Template Skills** | **460** across 91 bots | Copied into bot on template import | `name`, `description`, `content` only. |

- **Prompt Budget & Discovery Mechanics:**
  - The system prompt carries a snapshot catalog of `(name, description, path)`. Over budget, descriptions truncate at sentence/clause boundaries (`PROTECTED_SKILL_WEIGHTS`: `canvas` and `purchases` protected longest; `site-playbooks-*` trimmed first; protected skills capped at half budget in Dec dogfood).
  - Reading a `SKILL.md` skips the `14k/4k/2k` tool-output trimmer (Nov 24 / 1.3.0) so the bot never loses the middle of long playbooks (e.g., 56 KB `shopping`).
  - `Skill` tool supports keyword search (returning top 10 matches across all sources) so newly installed plugin skills are reachable immediately before prompt compaction refreshes the catalog snapshot.

### 4.3 Official Docs Evolution (`official-docs/` → `updates-2026-12-15/docs/pages/`)
- Expanded from **26 files** (Oct 27, `docs.x.ai/grok-bot`) → **52** (Nov 9) → **58** (Nov 13) → **69** (Dec 3) → **70 pages** (Dec 15, `docs.grok.com`, covering both `grok-bot/*` [45 pages] and `build/*` [25 pages]).
- Rebranded Cursor → **Grok Build** and Anysphere/xAI operator wording → **SpaceXSI** (while keeping `*.cursor.sh`, `*.cursorvm.com`, `cursor.grok_bot.*` telemetry, and `x-cursor-*` headers).
- Key doc pages added Nov–Dec: `grok-bot/apps`, `grok-bot/mcp`, `grok-bot/pages`, `grok-bot/make-and-share-a-page`, `grok-bot/routine-triggers`, `grok-bot/create-a-team-bot`, `grok-bot/initiative`, `grok-bot/meetings`, `grok-bot/microsoft-teams`, `grok-bot/okta-fastpass`, `grok-bot/vault`, and the 6-page `grok-bot/security/*` suite (`approvals-and-auto-review`, `bot-computers`, `data-and-privacy`, `logging-and-audit`, `network-and-connectivity`, `recommended-configuration`).

---

## Appendix A: Complete Catalog of All 480 Grok Bot Connectors (Oct 27 Baseline)

Joined directly from `connectors/connector-mechanisms.json` (480 rows) and `imported/pr-158/grokbot-connectors/inventory.json` (categories, setup variables, availability flags). Plus post-Oct 27 additions documented in Section 1.2 & Section 2: **Microsoft Teams** (catalog), **Instagram** (standalone), **OneNote** (dogfood Dec 15), **Android SMS** / **Health Connect** / **Google Home** (Android 1.31.0), **Local Mac MCP** (`desktopMcpOp`), and removal of built-in Mac **Obsidian** (1.4.0).

| # | ID | Connector | Mechanism | Curated Categories | MCP Host / Local Command | Own CLI / API Hosts | Skills | Verified | Special Notes / Setup Vars |
|---:|---|---|---|---|---|---|---:|:---:|---|
| 1 | `32922580` | 1inch | MCP (remote) + API + CLI | PAYMENTS | http api.1inch.com | CLI: supergateway | 9 |  | Vars: ONEINCH_API_KEY |
| 2 | `768` | 1Password | MCP (local) | — | stdio 1password-mcp | — | 1 | ✓ | sand=never (use native) |
| 3 | `74436408` | 21st.dev | MCP (remote) | — | not explicitly set 21st.dev | — | 1 |  | — |
| 4 | `59964755` | Aave | MCP (remote) | PAYMENTS | http mcp.aave.com | — | 5 |  | — |
| 5 | `68811927` | ActiveCampaign | MCP (remote) | — | streamable-http mcp.app-us1.com | — | 6 |  | — |
| 6 | `70141458` | Adapter | MCP (remote) | AGENT_ORCHESTRATION | not explicitly set api.adapter.com | — | 1 |  | — |
| 7 | `74429772` | Adaption | MCP (remote) | DATA_ANALYTICS | not explicitly set api.prod.adaptionlabs.ai | — | 3 |  | — |
| 8 | `21002971` | Adobe Developer App Builder | API + CLI | PRODUCTIVITY | — | CLI: aio; builder; adobe; API: platform.adobe.io | 6 |  | — |
| 9 | `66672239` | Adspirer | MCP (remote) | SALES | http mcp.adspirer.com | — | 14 | ✓ | — |
| 10 | `80227356` | Adspirer Retail Ads | MCP (remote) | DATA_ANALYTICS | http mcp.adspirer.com | — | 11 | ✓ | — |
| 11 | `74406821` | Adspirer Search Ads | MCP (remote) | RESEARCH | http mcp.adspirer.com | — | 16 | ✓ | — |
| 12 | `3644` | Agent Compatibility | Skills only (instructions) | — | — | — | 1 | ✓ | — |
| 13 | `48668144` | AgentMail | MCP (remote) + API + CLI | INBOX_AND_COLLABORATION | http mcp.agentmail.to | CLI: agentmail | 9 |  | — |
| 14 | `56809965` | Ahrefs | MCP (remote) | RESEARCH | http api.ahrefs.com | — | 0 | ✓ | — |
| 15 | `9345` | Aikido | MCP (local) | — | stdio npx @aikidosec/mcp@1.0.23 | — | 3 |  | — |
| 16 | `78063307` | AirOps | MCP (remote) | — | http app.airops.com | — | 0 |  | — |
| 17 | `22025095` | Airtable | MCP (remote) + API + CLI | PRODUCTIVITY | http mcp.airtable.com | CLI: airtable-mcp | 8 |  | — |
| 18 | `52586766` | Airwallex | MCP (remote) + CLI | PAYMENTS | http mcp.airwallex.com; http mcp.sandbox.airwallex.com | CLI: airwallex | 5 |  | — |
| 19 | `52586767` | Airwallex Developer | MCP (remote) + API | PAYMENTS | http mcp.sandbox.airwallex.com | API: api-demo.airwallex.com | 6 |  | — |
| 20 | `51597430` | Aleph | MCP (remote) | — | http mcp.getaleph.com | — | 0 |  | — |
| 21 | `59961146` | Algolia Productivity | MCP (remote) | — | not explicitly set mcp.algolia.com | — | 0 |  | — |
| 22 | `71839858` | Allo | MCP (remote) | — | not explicitly set mcp.withallo.com | — | 6 |  | — |
| 23 | `76239168` | Alpaca Broker API | MCP (remote) | PAYMENTS | not explicitly set broker-api.alpaca.markets; not explicitly set broker-api.sandbox.alpaca.markets | — | 0 |  | — |
| 24 | `76239169` | Alpaca Trading API | MCP (remote) | PAYMENTS | not explicitly set api.alpaca.markets; not explicitly set paper-api.alpaca.markets | — | 0 |  | — |
| 25 | `3315` | Amazon Location Service | MCP (local) + API | INFRASTRUCTURE | stdio uvx mcp-proxy-for-aws@latest | — | 1 | ✓ | — |
| 26 | `39669369` | AMD | API + CLI | — | — | CLI: lemonade; API: api.github.com | 5 |  | — |
| 27 | `53338791` | Amplemarket | MCP (remote) | SALES | http mcp.amplemarket.com | — | 0 | ✓ | — |
| 28 | `786` | Amplitude | MCP (remote) | DATA_ANALYTICS | http mcp.amplitude.com | — | 26 | ✓ | — |
| 29 | `59967207` | Ando | MCP (remote) | INBOX_AND_COLLABORATION | streamable-http mcp.ando.so | — | 1 |  | — |
| 30 | `3167` | Antimetal | MCP (remote) + API | DATA_ANALYTICS | not explicitly set mcp.antimetal.com | — | 3 | ✓ | — |
| 31 | `60747522` | Antom | MCP (remote) + API + CLI | — | not explicitly set mcp.antom.com | CLI: antom; API: mdn.alipayobjects.com | 2 |  | — |
| 32 | `32913266` | Apify | MCP (remote) + API + CLI | DATA_ANALYTICS | not explicitly set mcp.apify.com | CLI: apify; API: api.apify.com | 5 |  | — |
| 33 | `32704904` | Apollo.io | MCP (remote) | SALES | http mcp.apollo.io | — | 4 |  | — |
| 34 | `4902` | Appwrite | MCP (local) + API + CLI | INFRASTRUCTURE | stdio npx mcp-remote; stdio uvx mcp-server-appwrite | CLI: appwrite; API: appwrite.io | 10 | ✓ | — |
| 35 | `23114788` | Arize | API + CLI | AGENT_ORCHESTRATION | — | CLI: ax | 12 |  | — |
| 36 | `64134776` | Artie | MCP (remote) | AGENT_ORCHESTRATION | http mcp.artie.com | — | 3 |  | — |
| 37 | `49104326` | Ashby | MCP (remote) | — | http mcp.ashbyhq.com | — | 0 | ✓ | — |
| 38 | `4450` | Astronomer | API + CLI | DATA_ANALYTICS | — | CLI: af; astro; blueprint; ruff; API: airflow.apache.org | 21 | ✓ | — |
| 39 | `73481421` | athenahq | MCP (remote) | PRODUCTIVITY | not explicitly set api.athenahq.ai | — | 1 |  | — |
| 40 | `7850` | Atlan | MCP (remote) | AGENT_ORCHESTRATION | http mcp.atlan.com | — | 0 |  | — |
| 41 | `717` | Atlassian | MCP (remote) + API | PRODUCTIVITY | http mcp.atlassian.com | — | 6 | ✓ | — |
| 42 | `6391` | Atlassian Forge | MCP (remote) + API + CLI | PRODUCTIVITY | http mcp.atlassian.com; not explicitly set mcp.atlassian.com | CLI: forge | 6 | ✓ | — |
| 43 | `49981383` | Atlassian Teamwork Graph CLI | API | PRODUCTIVITY | — | API: teamwork-graph.atlassian.com | 1 | ✓ | — |
| 44 | `47472300` | AtScale | MCP (remote) | — | not explicitly set | — | 0 |  | — |
| 45 | `62459236` | Attio | MCP (remote) | — | http mcp.attio.com | — | 0 | ✓ | — |
| 46 | `4787` | Auth0 | API + CLI | — | — | CLI: auth0; cap; ionic; eas; auth0-beta; carthage; API: api.github.com; pub.dev; external-api.com | 1 | ✓ | — |
| 47 | `26098676` | AWS Agents | MCP (remote) + API + CLI | AGENT_ORCHESTRATION | http knowledge-mcp.global.api.aws | CLI: agentcore; aws; openclaw; clawhub; cdk; python3.11 | 8 | ✓ | — |
| 48 | `3318` | AWS Amplify | MCP (local) + API + CLI | INFRASTRUCTURE | stdio uvx mcp-proxy-for-aws@latest | CLI: aws; ampx | 1 | ✓ | — |
| 49 | `26098678` | AWS Core | MCP (local) + API + CLI | INFRASTRUCTURE | stdio uvx mcp-proxy-for-aws-cli==1.7.0 | CLI: aws; cdk; agentcore; asm-exec; sam; @aws-blocks/create-blocks-app; API: servicereference.us-east-1.amazonaws.com | 25 | ✓ | — |
| 50 | `26098679` | AWS Data Analytics | MCP (local) + API + CLI | DATA_ANALYTICS | stdio uvx mcp-proxy-for-aws-cli==1.7.0 | CLI: aws; awscurl | 13 | ✓ | — |
| 51 | `6198` | AWS Databases | MCP (remote) + MCP (local) + CLI | INFRASTRUCTURE | http knowledge-mcp.global.api.aws; stdio uvx awslabs.aurora-dsql-mcp-server@latest; stdio uvx awslabs.cloudwatch-mcp-server@latest | CLI: aurora-dsql-loader; psql; aws | 1 | ✓ | — |
| 52 | `650` | AWS Deployments | MCP (remote) + MCP (local) + CLI | INFRASTRUCTURE | http knowledge-mcp.global.api.aws; stdio uvx awslabs.aws-iac-mcp-server@latest; stdio uvx awslabs.aws-pricing-mcp-server@latest | CLI: aws | 3 | ✓ | — |
| 53 | `6199` | AWS SageMaker | MCP (local) + API + CLI | AGENT_ORCHESTRATION | stdio uvx mcp-proxy-for-aws@latest | CLI: aws; scontrol; nvidia-smi; sinfo; df; srun; API: 169.254.169.254 | 19 | ✓ | — |
| 54 | `3317` | AWS Serverless | MCP (local) + API + CLI | INFRASTRUCTURE | stdio uvx awslabs.aws-serverless-mcp-server@latest | CLI: aws; sam; cdk | 7 | ✓ | — |
| 55 | `6392` | Azure | MCP (local) + API + CLI | INFRASTRUCTURE | stdio npx @azure/mcp@latest | CLI: azure; azd; azcopy; azqr; prisma; API: prices.azure.com; aka.ms; graph.microsoft.com; app.region.azurecontainerapps.io; app.azurewebsites.net | 27 | ✓ | — |
| 56 | `2044` | Azure Cosmos DB | MCP (remote) | DATA_ANALYTICS | not explicitly set | — | 0 | ✓ | — |
| 57 | `74589163` | Basecamp | MCP (remote) | INBOX_AND_COLLABORATION | http mcp.basecamp.com | — | 0 |  | — |
| 58 | `55646269` | Basedash | MCP (remote) | — | http charts.basedash.com | — | 4 |  | — |
| 59 | `69591832` | beehiiv | MCP (remote) | INBOX_AND_COLLABORATION | http mcp.beehiiv.com | — | 0 | ✓ | — |
| 60 | `60856710` | Bird | MCP (remote) + API + CLI | — | streamable-http mcp.bird.com | CLI: bird; API: cli.bird.com | 2 |  | — |
| 61 | `74417829` | Bitrise | MCP (remote) | — | not explicitly set mcp.bitrise.io | — | 0 |  | — |
| 62 | `74431142` | Blackbird Concierge | MCP (remote) | — | not explicitly set concierge.api.blackbird.xyz | — | 1 |  | — |
| 63 | `1092` | Box | MCP (remote) + API + CLI | PRODUCTIVITY | streamable-http mcp.box.com | CLI: box; API: api.box.com | 5 | ✓ | — |
| 64 | `2046` | Braintrust | MCP (remote) | DATA_ANALYTICS | not explicitly set api.braintrust.dev | — | 0 | ✓ | Vars: BRAINTRUST_API_KEY |
| 65 | `56809966` | Brevo | MCP (remote) | MARKETING | http mcp.brevo.com | — | 0 | ✓ | Vars: BREVO_MCP_TOKEN |
| 66 | `56809967` | Brex | MCP (remote) | PAYMENTS | http api.brex.com | — | 0 | ✓ | — |
| 67 | `4793` | Bright Data | MCP (local) + API | DATA_ANALYTICS | stdio npx @brightdata/mcp | API: api.brightdata.com; www.google.com | 6 |  | Vars: BRIGHT_DATA_API_TOKEN, BRIGHT_DATA_BROWSER_ZONE, BRIGHT_DATA_UNLOCKER_ZONE |
| 68 | `72150872` | Bright Security | MCP (remote) + CLI | — | http ${env:BRIGHT_HOSTNAME} | CLI: bright | 6 |  | — |
| 69 | `47477538` | Browser Use | MCP (local) + CLI | — | stdio uvx 3.12 | CLI: browser-use | 1 |  | — |
| 70 | `675` | Browserbase | CLI | AGENT_ORCHESTRATION | — | CLI: browse | 1 | ✓ | — |
| 71 | `66639982` | Browserless | MCP (remote) | INFRASTRUCTURE | http mcp.browserless.io | — | 0 |  | — |
| 72 | `546` | Browserstack | MCP (local) | INFRASTRUCTURE | stdio npx @browserstack/mcp-server@latest | — | 3 | ✓ | — |
| 73 | `69591833` | Buffer | MCP (remote) | — | http mcp.buffer.com | — | 0 | ✓ | — |
| 74 | `2507579` | Buildkite | MCP (remote) + API + CLI | — | not explicitly set mcp.buildkite.com | CLI: bk; buildkite-agent; buildkite; API: api.buildkite.com; graphql.buildkite.com | 6 |  | — |
| 75 | `74890828` | BulkPublish | MCP (local) + API | MARKETING | stdio npx @bulkpublish/mcp-server@1.33.2 | — | 7 |  | — |
| 76 | `56809968` | Calendly | MCP (remote) | INBOX_AND_COLLABORATION | http mcp.calendly.com | — | 0 | ✓ | — |
| 77 | `32197178` | Canva | MCP (remote) | PRODUCTIVITY, DESIGN | http mcp.canva.com | — | 6 |  | — |
| 78 | `52959543` | Capital.com | MCP (local) | PAYMENTS | stdio docker run | — | 0 |  | Vars: CAP_ENV, CAP_API_KEY, CAP_DRY_RUN, CAP_IDENTIFIER, CAP_WS_ENABLED… |
| 79 | `55887870` | Cartesia | MCP (remote) + API + CLI | — | streamable-http mcp.cartesia.ai | CLI: cartesia; API: api.cartesia.ai; cartesia.sh | 2 | ✓ | — |
| 80 | `56634535` | Catalyst by Zoho | MCP (remote) + API + CLI | — | streamable-http catalystbyzoho.zohomcp.${CATALYST_MCP_TLD} | CLI: catalyst; API: project-xxx.catalystserverless.com; console.catalyst.zoho.com; www.zohoapis.com | 16 |  | — |
| 81 | `79272227` | Celigo | MCP (remote) + API + CLI | — | not explicitly set ${CELIGO_API_HOST:-api.integrator.io} | CLI: celigo; API: api.integrator.io | 30 |  | Vars: CELIGO_API_HOST |
| 82 | `60856333` | Cello | MCP (remote) | — | http mcp.cello.so | — | 3 |  | — |
| 83 | `9294` | Chainguard | MCP (remote) + API + CLI | — | http apk.cgr.dev; http cgr.dev; http console-api.enforce.dev; http versions.cgr.dev | CLI: chainctl; API: dl.enforce.dev | 9 | ✓ | — |
| 84 | `3983` | Chargebee | API | PAYMENTS | — | — | 1 | ✓ | — |
| 85 | `14371557` | ChatPRD | MCP (remote) | PRODUCTIVITY | not explicitly set app.chatprd.ai | — | 4 |  | — |
| 86 | `45990366` | Checkmarx | MCP (remote) | — | not explicitly set ${CXONE_BASE_URL} | — | 0 |  | Vars: CXONE_BASE_URL, CXONE_TENANT_ID |
| 87 | `21020287` | Chrome Devtools for Agents | MCP (local) + CLI | — | stdio npx chrome-devtools-mcp@1.2.0 | CLI: chrome-devtools; memlab | 6 |  | — |
| 88 | `2804` | Circle | MCP (remote) + API | PAYMENTS | not explicitly set api.circle.com | API: foundry.paradigm.xyz | 9 | ✓ | — |
| 89 | `49339687` | Circleback | MCP (remote) | — | http circleback.ai | — | 0 | ✓ | — |
| 90 | `50433623` | CircleCI | MCP (remote) | — | not explicitly set mcp.circleci.com | — | 0 |  | — |
| 91 | `2049` | Cisco ThousandEyes | MCP (remote) | — | http api.thousandeyes.com | — | 0 | ✓ | — |
| 92 | `70598720` | Clarify | MCP (remote) | SALES | streamable-http api.clarify.ai | — | 0 |  | — |
| 93 | `49110469` | Clay | MCP (remote) | SALES | http api.clay.com | — | 0 | ✓ | — |
| 94 | `74411551` | Clearskies | MCP (remote) | SALES | streamable-http mcp.clearskies.cc | — | 3 |  | — |
| 95 | `710` | Clerk | MCP (remote) + API + CLI | INFRASTRUCTURE | http mcp.clerk.dev | CLI: clerk; API: api.clerk.com | 20 | ✓ | — |
| 96 | `3845` | CLI for Agents | Skills only (instructions) | — | — | — | 1 | ✓ | — |
| 97 | `71291346` | ClickFunnels | MCP (remote) + API | — | http agents.myclickfunnels.com | — | 20 |  | — |
| 98 | `729` | ClickHouse | MCP (remote) + API + CLI | DATA_ANALYTICS | http mcp.clickhouse.cloud | CLI: clickhousectl; API: clickhouse.com | 7 | ✓ | — |
| 99 | `5069` | ClickUp | MCP (remote) | PRODUCTIVITY | http mcp.clickup.com | — | 3 | ✓ | — |
| 100 | `407` | Cloudflare | MCP (remote) + API + CLI | INFRASTRUCTURE | http mcp.cloudflare.com | CLI: wrangler; workerd; cloudflare; cf-terraforming; API: api.cloudflare.com; challenges.cloudflare.com; rtc.live.cloudflare.com; rtc.live; developers.cloudflare.com | 16 | ✓ | — |
| 101 | `3793` | Cloudinary | MCP (remote) + API | — | not explicitly set analysis.mcp.cloudinary.com; not explicitly set asset-management.mcp.cloudinary.com; not explicitly set environment-config.mcp.cloudinary.com; not explicitly set mediaflows.mcp.cloudinary.com; not explicitly set structured-metadata.mcp.cloudinary.com | API: res.cloudinary.com | 2 | ✓ | — |
| 102 | `4457` | CockroachDB | MCP (remote) + MCP (local) + API + CLI | INFRASTRUCTURE | http 127.0.0.1:5000; http cockroachlabs.cloud; stdio toolbox tools.yaml | CLI: ccloud; cockroach; molt; replicator; API: cockroachlabs.cloud; checkip.amazonaws.com; binaries.cockroachdb.com | 32 | ✓ | — |
| 103 | `56809969` | Coda | MCP (remote) | DOCUMENTS_AND_FILES | http docs.superhuman.com | — | 0 | ✓ | — |
| 104 | `66825228` | Coder | MCP (remote) + API + CLI | — | not explicitly set | CLI: coder; nohup; API: coder.com; host.docker.internal:7080 | 4 |  | Vars: CODER_URL |
| 105 | `41762204` | CodeRabbit | API + CLI | — | — | CLI: coderabbit; API: cli.coderabbit.ai | 2 |  | — |
| 106 | `68516158` | Coinbase | MCP (remote) | — | http agents.coinbase.com | — | 0 | ✓ | — |
| 107 | `32661537` | Composio | MCP (remote) | AGENT_ORCHESTRATION | not explicitly set connect.composio.dev | — | 2 |  | — |
| 108 | `680` | Compound Engineering | API + CLI | AGENT_ORCHESTRATION | — | CLI: agent-browser; the; spiral; API: www.proofeditor.ai | 36 | ✓ | — |
| 109 | `26119850` | Confidence by Spotify | MCP (remote) + API + CLI | DATA_ANALYTICS | http mcp.confidence.dev | CLI: bq; API: onboarding.confidence.dev; flags.confidence.dev; iam.confidence.dev; konfidens.eu.auth0.com | 11 |  | — |
| 110 | `53497710` | Context.dev | MCP (remote) + API | RESEARCH | not explicitly set mcp.context.dev | — | 11 | ✓ | — |
| 111 | `73501007` | Context7 | MCP (remote) | — | http mcp.context7.com | — | 1 | ✓ | — |
| 112 | `701` | Continual Learning | Skills only (instructions) | — | — | — | 1 | ✓ | — |
| 113 | `71395258` | Contracko | MCP (remote) | — | http app.contracko.com | — | 4 |  | — |
| 114 | `233` | Convex | MCP (local) | INFRASTRUCTURE | stdio npx convex@latest | — | 0 | ✓ | — |
| 115 | `20988446` | Coralogix | MCP (remote) + API | INFRASTRUCTURE | not explicitly set api.${CORALOGIX_DOMAIN} | — | 2 |  | Vars: CORALOGIX_DOMAIN |
| 116 | `10038` | Corridor | Skills only (instructions) | — | — | — | 1 |  | — |
| 117 | `56809970` | Craft | MCP (remote) | DOCUMENTS_AND_FILES | http mcp.craft.do | — | 0 | ✓ | — |
| 118 | `648` | Create Plugin | Skills only (instructions) | AGENT_ORCHESTRATION | — | — | 2 | ✓ | — |
| 119 | `53576511` | CrowdStrike Falcon Foundry | API + CLI | — | — | CLI: foundry; yq | 12 |  | — |
| 120 | `57280658` | CrowdStrike Falcon Fusion | API | — | — | API: sslbl.abuse.ch | 7 |  | — |
| 121 | `60860738` | Crustdata | MCP (remote) + API | SALES | http install.crustdata.com | API: api.crustdata.com | 9 |  | — |
| 122 | `7975` | Cursor SDK | API | — | — | — | 1 | ✓ | — |
| 123 | `677` | Cursor Team Kit | CLI | — | — | CLI: tmux | 18 | ✓ | — |
| 124 | `56809971` | Customer.io | MCP (remote) | INBOX_AND_COLLABORATION | http mcp.customer.io | — | 0 | ✓ | — |
| 125 | `56366542` | Customer.io | MCP (remote) | DATA_ANALYTICS, SALES | not explicitly set mcp.customer.io | — | 5 |  | — |
| 126 | `44949530` | D&B Commercial Graph | MCP (remote) | — | not explicitly set plus.dnb.com | — | 0 |  | — |
| 127 | `26111414` | D&B Risk Analytics | MCP (remote) | — | not explicitly set agents.riskanalytics.dnb.com | — | 1 |  | — |
| 128 | `6643` | Dagster | API + CLI | DATA_ANALYTICS | — | CLI: dg; create-dagster | 1 | ✓ | — |
| 129 | `63408929` | Daloopa | MCP (remote) | — | http mcp.daloopa.com | — | 0 | ✓ | — |
| 130 | `63834585` | Dart and Flutter | MCP (local) + CLI | — | stdio dart mcp-server | CLI: dart; flutter; nm | 24 |  | — |
| 131 | `60857816` | Dash Security | MCP (remote) | — | http mcp.dash.security | — | 5 |  | — |
| 132 | `26723531` | Databricks | API + CLI | — | — | CLI: databricks; @databricks/appkit; buf; API: api.github.com | 10 | ✓ | — |
| 133 | `78536901` | Databricks Genie One | MCP (remote) | — | http ${DATABRICKS_HOST} | — | 0 | ✓ | Vars: CLIENT_ID, CLIENT_SECRET, DATABRICKS_HOST |
| 134 | `1411` | Datadog | MCP (remote) | INFRASTRUCTURE | not explicitly set ${DD_MCP_DOMAIN:-not-setup} | — | 4 | ✓ | Vars: DD_API_KEY, DD_MCP_DOMAIN, DD_MCP_TOOLSETS, DD_APPLICATION_KEY |
| 135 | `74428038` | DataGrout | MCP (remote) | — | http gateway.datagrout.ai | — | 1 |  | — |
| 136 | `7624` | DataRobot | API + CLI | AGENT_ORCHESTRATION | — | CLI: dr; task; datarobot; glab; gpg; API: cli.datarobot.com; 127.0.0.1:4096; taskfile.dev; www.datarobot.com | 14 |  | — |
| 137 | `3795` | dbt Labs | CLI | DATA_ANALYTICS | — | CLI: dbt; mf | 9 | ✓ | — |
| 138 | `72409296` | Deriv | MCP (remote) + API | PAYMENTS | http mcp-api-v2.deriv.com | API: api.derivws.com | 8 |  | — |
| 139 | `63853950` | Descript | MCP (remote) | PRODUCTIVITY | streamable-http api.descript.com | — | 3 |  | — |
| 140 | `79762613` | DigitalOcean | MCP (remote) | INFRASTRUCTURE | streamable-http mcp.digitalocean.com | — | 11 |  | — |
| 141 | `71289756` | Docker | API + CLI | INFRASTRUCTURE | — | CLI: sbx; docker; ssh-add; API: 127.0.0.1:9090 | 11 |  | — |
| 142 | `6306` | Docs Canvas | Skills only (instructions) | CANVAS | — | — | 1 | ✓ | — |
| 143 | `49339688` | Docusign | MCP (remote) | FINANCE_AND_LEGAL | http mcp.docusign.com | — | 0 | ✓ | Vars: CLIENT_ID, CLIENT_SECRET |
| 144 | `53761261` | Dropbox | MCP (remote) | — | http mcp.dropbox.com | — | 6 |  | — |
| 145 | `51244788` | Dynatrace | MCP (remote) + API + CLI | — | not explicitly set | CLI: dtctl; instrumentDynatrace; API: curl.se | 30 | ✓ | — |
| 146 | `4331` | Elastic | MCP (remote) + API + CLI | DATA_ANALYTICS | not explicitly set www.elastic.co | CLI: system | 26 | ✓ | — |
| 147 | `56235003` | ElevenLabs | MCP (remote) + API + CLI | — | not explicitly set api.us.elevenlabs.io | CLI: elevenlabs; API: api.elevenlabs.io | 42 |  | — |
| 148 | `3780` | Encore | MCP (local) + API + CLI | INFRASTRUCTURE | stdio encore mcp | CLI: encore; API: encore.dev | 21 | ✓ | — |
| 149 | `760` | Endor Labs Agent Kit | MCP (local) + CLI | — | stdio npx endorctl | CLI: endor | 12 | ✓ | — |
| 150 | `73064679` | Envoy | MCP (remote) | — | streamable-http mcp.envoy.com | — | 0 |  | — |
| 151 | `68516159` | etoro | MCP (remote) | — | http mcp.public-api.etoro.com | — | 0 | ✓ | — |
| 152 | `55648770` | EULER for Partner Managers | MCP (remote) | — | not explicitly set mcp.eulerapp.com | — | 4 |  | — |
| 153 | `55648771` | EULER for Partners | MCP (remote) | — | not explicitly set mcp.eulerapp.com | — | 5 |  | — |
| 154 | `5636` | Exa | MCP (remote) | DATA_ANALYTICS | not explicitly set mcp.exa.ai | — | 3 | ✓ | — |
| 155 | `63408930` | Excalidraw | MCP (remote) | — | http mcp.excalidraw.com | — | 0 | ✓ | — |
| 156 | `56284038` | Executor | MCP (remote) | — | not explicitly set executor.sh | — | 1 |  | — |
| 157 | `68002823` | Extend | MCP (remote) + API + CLI | — | streamable-http mcp.extend.ai | CLI: extend; API: api.extend.ai; extend.ai | 2 |  | — |
| 158 | `78546892` | fal | MCP (remote) | DESIGN | not explicitly set mcp.fal.ai | — | 15 |  | — |
| 159 | `48899256` | Falconer | MCP (remote) | — | not explicitly set falconer.com | — | 0 |  | — |
| 160 | `74396516` | Fastio | MCP (remote) + API + CLI | INBOX_AND_COLLABORATION | streamable-http mcp.fast.io | CLI: fastio; API: api.fast.io | 1 |  | — |
| 161 | `56809972` | Fathom | MCP (remote) | PRODUCTIVITY | http api.fathom.ai | — | 0 | ✓ | — |
| 162 | `78563958` | Feishu | MCP (remote) | — | http mcp.feishu.cn | — | 0 | ✓ | — |
| 163 | `657` | Figma | MCP (remote) + CLI | PRODUCTIVITY, DESIGN | http mcp.figma.com | CLI: figma | 14 | ✓ | — |
| 164 | `63408931` | Finance | MCP (remote) | — | http connectors-gateway.grok.com | — | 0 | ✓ | Grok gateway; minSand=0.49.0 |
| 165 | `3777` | Firebase | MCP (local) + API + CLI | INFRASTRUCTURE | stdio npx firebase-tools@latest | CLI: firebase-tools; firebase; flutterfire | 11 | ✓ | — |
| 166 | `789` | Firecrawl | API + CLI | DATA_ANALYTICS | — | CLI: firecrawl; firecrawl-cli | 10 | ✓ | — |
| 167 | `56809973` | Fireflies | MCP (remote) | PRODUCTIVITY, INBOX_AND_COLLABORATION | http api.fireflies.ai | — | 0 | ✓ | — |
| 168 | `1410` | Firetiger | MCP (remote) | AGENT_ORCHESTRATION | http api.cloud.firetiger.com | — | 6 | ✓ | — |
| 169 | `70330838` | Flexport | MCP (remote) | — | http mcp.flexport.com | — | 0 |  | — |
| 170 | `71286482` | Floot | MCP (remote) | INFRASTRUCTURE | not explicitly set mcp.floot.com | — | 0 |  | — |
| 171 | `32632546` | Forge | Skills only (instructions) | — | — | — | 6 | ✓ | — |
| 172 | `78581468` | Framer | MCP (remote) | DESIGN | http mcp.framer.com | — | 0 | ✓ | — |
| 173 | `74434629` | Freight Right | MCP (remote) | — | streamable-http mcp.freightright.com | — | 5 |  | — |
| 174 | `74895179` | Fullenrich | MCP (remote) | SALES | streamable-http mcp.fullenrich.com | — | 9 |  | — |
| 175 | `68859981` | Fullstory | MCP (remote) | DATA_ANALYTICS | http api.fullstory.com | — | 3 |  | — |
| 176 | `63354503` | Gamma | MCP (remote) | — | http mcp.gamma.app | — | 0 | ✓ | — |
| 177 | `39789426` | GitBook | MCP (remote) + API + CLI | PRODUCTIVITY | not explicitly set mcp.gitbook.com | CLI: git; gitbook; API: api.evolve.com; api.test.evolve.com | 6 |  | — |
| 178 | `47475084` | GitHits | MCP (remote) + CLI | — | http mcp.githits.com | CLI: githits; cursor-agent | 4 |  | — |
| 179 | `48677658` | GitHub | MCP (remote) | — | http api.githubcopilot.com | — | 0 | ✓ | Vars: GITHUB_PERSONAL_ACCESS_TOKEN |
| 180 | `1220` | GitLab | MCP (remote) | PRODUCTIVITY | http gitlab.com | — | 1 | ✓ | — |
| 181 | `734` | Glean | MCP (local) | PRODUCTIVITY, DOCUMENTS_AND_FILES | stdio node ${CLAUDE_PLUGIN_ROOT}/mcp/start.mjs | — | 19 | ✓ | — |
| 182 | `58732520` | Glean Developer Docs | Skills only (instructions) | PRODUCTIVITY | — | — | 1 | ✓ | — |
| 183 | `45893410` | Gmail | MCP (remote) | FEATURED, INBOX_AND_COLLABORATION | http gmailmcp.googleapis.com | — | 0 | ✓ | — |
| 184 | `56809974` | GoDaddy | MCP (remote) | INFRASTRUCTURE | http api.godaddy.com | — | 0 | ✓ | — |
| 185 | `62120239` | Gojiberry AI | MCP (remote) | — | http mcp.gojiberry.ai | — | 0 |  | — |
| 186 | `63467641` | Golf Intelligence by Stracka | MCP (remote) | — | http mcp.golfintelligence.com | — | 1 |  | Vars: GI_CLIENT_ID, GI_ACTIVE_TOKEN |
| 187 | `47725204` | Gong | MCP (remote) | SALES | not explicitly set mcp.gong.io | — | 0 | ✓ | Vars: CLIENT_ID, CLIENT_SECRET |
| 188 | `45893411` | Google Calendar | MCP (remote) | FEATURED, SCHEDULING | http calendarmcp.googleapis.com | — | 0 | ✓ | — |
| 189 | `64745995` | Google Cloud BigQuery | MCP (remote) | — | http bigquery.googleapis.com | — | 0 | ✓ | Vars: CLIENT_ID, CLIENT_SECRET |
| 190 | `45893412` | Google Docs | MCP (remote) | DOCUMENTS_AND_FILES | http api.cursor.com | — | 1 | ✓ | Cursor bridge; minSand=0.30.0 |
| 191 | `45893413` | Google Drive | MCP (remote) | FEATURED | http api.cursor.com | — | 1 | ✓ | Cursor bridge |
| 192 | `45893414` | Google Sheets | MCP (remote) | — | http api.cursor.com | — | 1 | ✓ | Cursor bridge; minSand=0.30.0 |
| 193 | `45893415` | Google Slides | MCP (remote) | DESIGN | http api.cursor.com | — | 1 | ✓ | Cursor bridge; minSand=0.30.0 |
| 194 | `77083001` | Gopuff | MCP (remote) | — | http mcp.gopuff.com | — | 0 | ✓ | minSand=0.49.0 |
| 195 | `146017` | Grafana Cloud | MCP (remote) | DATA_ANALYTICS | http mcp.grafana.com | — | 1 | ✓ | — |
| 196 | `736` | Grafana Labs | CLI | DATA_ANALYTICS | — | CLI: grafana-assistant; assistant | 1 | ✓ | — |
| 197 | `5609` | Granola | MCP (remote) | FEATURED, PRODUCTIVITY, SALES | not explicitly set mcp.granola.ai | — | 3 | ✓ | — |
| 198 | `70729788` | Greenhouse | MCP (remote) | — | http mcp.us.greenhouse.io | — | 0 | ✓ | — |
| 199 | `62459237` | Grok Voice | API | — | — | API: api.x.ai | 4 | ✓ | — |
| 200 | `72531781` | GrowthBook | API | DATA_ANALYTICS | — | — | 4 |  | — |
| 201 | `7194` | GSAP | Skills only (instructions) | PRODUCTIVITY | — | — | 8 |  | — |
| 202 | `58735216` | Gumloop | MCP (remote) | — | http mcp.gumloop.com | — | 1 |  | — |
| 203 | `56809975` | Guru | MCP (remote) | PRODUCTIVITY | http mcp.api.getguru.com | — | 0 | ✓ | — |
| 204 | `76659962` | Gusto | MCP (remote) | — | http mcp.api.gusto.com | — | 0 | ✓ | — |
| 205 | `62309982` | Harmonic | MCP (remote) | — | not explicitly set mcp.api.harmonic.ai | — | 0 |  | — |
| 206 | `8006` | Harness | MCP (remote) + API | PRODUCTIVITY | not explicitly set mcp.harness.io | — | 30 |  | — |
| 207 | `76634231` | Heptabase | MCP (remote) | PRODUCTIVITY | http api.heptabase.com | — | 1 |  | — |
| 208 | `50420288` | here.now | API | — | — | API: here.now | 1 |  | — |
| 209 | `651` | Hex | MCP (remote) + API + CLI | DATA_ANALYTICS | http app.hex.tech | CLI: hex; API: hex.tech | 3 | ✓ | — |
| 210 | `14372196` | HeyGen | MCP (remote) + API + CLI | — | http mcp.heygen.com | CLI: heygen; API: api.heygen.com | 3 |  | — |
| 211 | `5420454` | Higgsfield | MCP (remote) | — | http mcp.higgsfield.ai | — | 0 |  | — |
| 212 | `75156801` | HighLevel | MCP (remote) | — | http services.leadconnectorhq.com | — | 0 | ✓ | — |
| 213 | `53543399` | Hostinger | MCP (local) + API | — | stdio npx hostinger-agency-hosting-mcp; stdio npx hostinger-billing-mcp; stdio npx hostinger-dns-mcp; stdio npx hostinger-domains-mcp; stdio npx hostinger-ecommerce-mcp; stdio npx hostinger-hosting-mcp; stdio npx hostinger-reach-mcp; stdio npx hostinger-vps-mcp; stdio npx hostinger-wordpress-mcp | API: api.ipify.org; hpanel.hostinger.com, | 7 |  | — |
| 214 | `66353838` | HTML/CSS to Image | MCP (remote) | — | http mcp.hcti.io | — | 2 |  | — |
| 215 | `49339689` | HubSpot | MCP (remote) | SALES | http mcp.hubspot.com | — | 0 | ✓ | Vars: CLIENT_ID, CLIENT_SECRET |
| 216 | `735` | Hugging Face | MCP (remote) + API + CLI | DATA_ANALYTICS | http huggingface.co | CLI: trackio; hf; trl; llama-cli; gradio; llama-server; API: huggingface.co; datasets-server.huggingface.co; hf.co | 18 | ✓ | — |
| 217 | `62459238` | Hunter | MCP (remote) | — | http mcp.hunter.io | — | 0 | ✓ | Vars: HUNTER_API_KEY |
| 218 | `12838857` | IcePanel | MCP (remote) | PRODUCTIVITY | not explicitly set mcp.icepanel.io | — | 0 |  | — |
| 219 | `68852239` | IFTTT | MCP (remote) | — | http ifttt.com | — | 2 |  | — |
| 220 | `73000484` | Impeccable | Skills only (instructions) | DESIGN | — | — | 1 |  | — |
| 221 | `59966080` | incident.io | MCP (remote) | INFRASTRUCTURE | http mcp.incident.io | — | 9 | ✓ | — |
| 222 | `63835155` | Infobip | MCP (remote) | INBOX_AND_COLLABORATION | http mcp.infobip.com | — | 0 |  | — |
| 223 | `57102943` | Inkbox | MCP (remote) | INBOX_AND_COLLABORATION | http inkbox.ai | — | 0 |  | — |
| 224 | `49339690` | Intercom | MCP (remote) | CUSTOMER_SUPPORT | http mcp.intercom.com | — | 0 | ✓ | — |
| 225 | `72566244` | invideo | MCP (remote) | — | http mcp.invideo.io | — | 0 |  | — |
| 226 | `66347861` | Jam | MCP (remote) + API + CLI | PRODUCTIVITY | not explicitly set mcp.jam.dev | CLI: jam; API: native.jam.dev | 2 |  | — |
| 227 | `1291` | JFrog | MCP (remote) + API + CLI | INFRASTRUCTURE | not explicitly set ${JFROG_PLATFORM_URL} | CLI: jf; jfrog; API: releases.jfrog.io | 7 | ✓ | Vars: JFROG_PLATFORM_URL |
| 228 | `56809976` | Jotform | MCP (remote) | PRODUCTIVITY | http mcp.jotform.com | — | 0 | ✓ | — |
| 229 | `52606141` | Juicebox | MCP (remote) | PRODUCTIVITY | http mcp.juicebox.ai | — | 0 | ✓ | — |
| 230 | `72304972` | Kapa | MCP (remote) | — | http mcp.kapa.ai | — | 22 |  | — |
| 231 | `73049045` | Kit | MCP (remote) | — | not explicitly set app.kit.com | — | 0 |  | — |
| 232 | `56809977` | Klaviyo | MCP (remote) | MARKETING | http mcp.klaviyo.com | — | 0 | ✓ | — |
| 233 | `60302089` | Knock | MCP (remote) + API + CLI | — | streamable-http mcp.knock.app | CLI: knock | 7 |  | — |
| 234 | `56286216` | Kody | MCP (remote) | — | not explicitly set kody.codes | — | 0 |  | — |
| 235 | `73008608` | Kong Konnect | MCP (remote) + API + CLI | — | http global.mcp.konghq.com | CLI: kongctl | 21 |  | — |
| 236 | `26159727` | Kraken | MCP (local) + API + CLI | PAYMENTS | stdio kraken mcp | CLI: kraken | 59 |  | — |
| 237 | `70800059` | Krea | MCP (remote) + API | DESIGN | not explicitly set api.krea.ai | API: api.elevenlabs.io | 3 |  | — |
| 238 | `78555650` | Landbase | MCP (remote) | SALES | http mcp.landbase.com | — | 0 |  | — |
| 239 | `738` | Langfuse | API + CLI | AGENT_ORCHESTRATION | — | CLI: langfuse; langfuse-cli; API: langfuse.com | 2 | ✓ | — |
| 240 | `72136269` | Langfuse Observability | Nothing declared | — | — | — | 0 | ✓ | — |
| 241 | `78563959` | Lark | MCP (remote) | — | http mcp.larksuite.com | — | 0 | ✓ | — |
| 242 | `800` | LaunchDarkly | MCP (remote) + API | PRODUCTIVITY | http mcp.launchdarkly.com | API: app.launchdarkly.com | 14 | ✓ | — |
| 243 | `68828758` | Lightrun | MCP (remote) | INFRASTRUCTURE | not explicitly set app.lightrun.com | — | 5 |  | — |
| 244 | `512` | Linear | MCP (remote) | PRODUCTIVITY | streamable-http mcp.linear.app | — | 0 | ✓ | — |
| 245 | `47709840` | Link | MCP (remote) | PAYMENTS, FINANCE_AND_LEGAL | not explicitly set api.cursor.com | — | 2 | ✓ | Cursor bridge |
| 246 | `57763987` | Linq | MCP (local) + API + CLI | — | stdio npx @linqapp/sdk-mcp@latest | CLI: linq | 4 |  | — |
| 247 | `70331341` | Liquid | MCP (remote) | — | streamable-http coinvest-computer.liquid.trade | — | 1 |  | — |
| 248 | `66341987` | Listen Labs | MCP (remote) | PRODUCTIVITY | streamable-http mcp.listenlabs.ai | — | 1 |  | — |
| 249 | `26115160` | Lovable | MCP (remote) | — | http mcp.lovable.dev | — | 4 |  | — |
| 250 | `41756884` | Lucid | MCP (remote) | — | not explicitly set mcp.lucid.app | — | 1 |  | — |
| 251 | `66823866` | Macaly Cloud | MCP (remote) | — | http www.macaly.com | — | 1 |  | — |
| 252 | `33865099` | Magic Patterns | MCP (remote) | — | not explicitly set mcp.magicpatterns.com | — | 6 |  | — |
| 253 | `21951242` | MagicPath | MCP (remote) | PRODUCTIVITY | streamable-http api.magicpath.ai | — | 1 |  | — |
| 254 | `56809978` | MailerLite | MCP (remote) | MARKETING | http mcp.mailerlite.com | — | 0 | ✓ | — |
| 255 | `53566285` | Mailgun | MCP (local) | INBOX_AND_COLLABORATION | stdio npx @mailgun/mcp-server@2.1.2 | — | 15 |  | Vars: MAILGUN_API_KEY |
| 256 | `21022343` | Mainframe | MCP (remote) | — | not explicitly set mcp.mainframe.app | — | 1 |  | — |
| 257 | `72532351` | Make | MCP (remote) | PRODUCTIVITY | http mcp.make.com | — | 4 |  | — |
| 258 | `52964995` | Manufact | MCP (remote) + API + CLI | — | not explicitly set docs.mcp-use.com; not explicitly set mcp.manufact.com | CLI: mcp-use; create-mcp-use-app; auth0; auth; API: api.weatherapi.com; api.weather.com; api.workos.com; api.github.com | 1 |  | — |
| 259 | `71291168` | Mastercard Developers | MCP (remote) | — | not explicitly set developer.mcp.mastercard.com | — | 1 |  | — |
| 260 | `56809979` | Mem | MCP (remote) | PRODUCTIVITY | http mcp.mem.ai | — | 0 | ✓ | — |
| 261 | `5648` | Mem0 | MCP (remote) + API | — | http mcp.mem0.ai | API: api.mem0.ai | 16 |  | — |
| 262 | `56809980` | Mercury | MCP (remote) | PAYMENTS | http mcp.mercury.com | — | 4 |  | — |
| 263 | `9461` | Merge | Nothing declared | AGENT_ORCHESTRATION | — | — | 0 | ✓ | — |
| 264 | `47679354` | Meta Reality Labs | MCP (local) + API + CLI | — | stdio npx metavr | CLI: metavr; android; vercel; winget; sdkmanager; @iwsdk/create; API: dl.google.com; www.oculus.com | 29 | ✓ | — |
| 265 | `74404732` | MetaMask Agent Wallet | CLI | PAYMENTS | — | CLI: mm; agentic | 1 |  | — |
| 266 | `47739056` | Meticulous | MCP (remote) + CLI | — | http app.meticulous.ai | CLI: meticulous | 7 |  | — |
| 267 | `26156871` | Microsoft Dataverse | CLI | — | — | CLI: pac; dataverse | 8 |  | — |
| 268 | `65888866` | Migma | MCP (remote) + API + CLI | INBOX_AND_COLLABORATION | not explicitly set migma.ai | CLI: migma; API: api.migma.ai | 3 |  | — |
| 269 | `25808295` | Mintlify | MCP (remote) + API + CLI | PRODUCTIVITY | http mcp.mintlify.com; http mintlify.com | CLI: mint; mintlify | 1 |  | — |
| 270 | `2911` | Miro | MCP (remote) | PRODUCTIVITY | not explicitly set mcp.miro.com | — | 1 | ✓ | — |
| 271 | `11976` | Mixpanel | MCP (local) + API | DATA_ANALYTICS | stdio npx mcp-remote | API: api.mixpanel.com | 4 |  | — |
| 272 | `52632771` | Mobbin | MCP (remote) | DESIGN | not explicitly set api.mobbin.com | — | 0 |  | — |
| 273 | `66676653` | Modem | MCP (remote) | — | not explicitly set mcp.modem.dev | — | 0 |  | — |
| 274 | `6398877` | Modern Web Guidance | API + CLI | — | — | CLI: modern-web-guidance; API: api.openweathermap.org; www.googleapis.com; accounts.google.com; en.wikipedia.org | 2 |  | — |
| 275 | `60854710` | Monaco | MCP (remote) | SALES | http mcp.monaco.com | — | 0 |  | — |
| 276 | `21010834` | Monday.com | MCP (remote) | PRODUCTIVITY | http mcp.monday.com | — | 7 | ✓ | — |
| 277 | `3277` | MongoDB | MCP (local) + API + CLI | INFRASTRUCTURE | stdio npx mongodb-mcp-server@<3 | CLI: atlas | 8 | ✓ | — |
| 278 | `47235838` | MongoDB Atlas | API + CLI | — | — | CLI: atlas | 7 | ✓ | — |
| 279 | `63373743` | Monid | MCP (remote) + API + CLI | DATA_ANALYTICS | streamable-http mcp.monid.ai | CLI: monid | 1 |  | — |
| 280 | `13750661` | Monk.io | MCP (remote) + API + CLI | INFRASTRUCTURE | http 127.0.0.1:7419 | CLI: monk; API: 127.0.0.1:7419 | 1 |  | — |
| 281 | `74573182` | Motion | MCP (remote) | PRODUCTIVITY | not explicitly set mcp.motion.dev | — | 1 |  | — |
| 282 | `72150064` | Mural | MCP (remote) | DESIGN | streamable-http mcp-canvas.mural.co | — | 0 |  | — |
| 283 | `74417070` | Mux | MCP (remote) + CLI | — | not explicitly set mcp.mux.com | CLI: mux | 8 |  | — |
| 284 | `73065872` | n8n | MCP (remote) | AGENT_ORCHESTRATION | http | — | 0 |  | — |
| 285 | `68822953` | Natural | MCP (remote) | PAYMENTS | http mcp.natural.com | — | 0 |  | — |
| 286 | `50103284` | Navan | MCP (remote) | — | http mcp.navan.com | — | 0 | ✓ | — |
| 287 | `669` | Neon Postgres | MCP (remote) + API + CLI | INFRASTRUCTURE | http mcp.neon.tech | CLI: neon; drizzle-kit; mastra; neon-env; API: neon.com | 8 | ✓ | — |
| 288 | `20992516` | Netlify | API + CLI | INFRASTRUCTURE | — | CLI: netlify; pg_dump | 13 |  | — |
| 289 | `68824395` | ngrok | API + CLI | — | — | CLI: ngrok; API: api.ngrok.com; bin.equinox.io | 9 |  | — |
| 290 | `66400682` | Nitrosend | MCP (remote) | INBOX_AND_COLLABORATION | not explicitly set api.nitrosend.com | — | 0 |  | — |
| 291 | `404` | Notion | MCP (remote) | FEATURED, PRODUCTIVITY, DOCUMENTS_AND_FILES | http mcp.notion.com | — | 14 | ✓ | — |
| 292 | `43019816` | Nvidia Skills | CLI | — | — | CLI: skills | 1 |  | — |
| 293 | `41749318` | Observe by Snowflake | MCP (remote) + API + CLI | DATA_ANALYTICS | http ${OBSERVE_BASE_URL} | CLI: observe; filter; observe-agent; eksctl; API: api.github.com; search.maven.org | 16 | ✓ | Vars: OBSERVE_BASE_URL |
| 294 | `63841619` | Omneky | MCP (remote) | — | http mcp.omneky.com | — | 14 |  | — |
| 295 | `2729` | Omni Analytics | API + CLI | DATA_ANALYTICS | — | CLI: omni | 9 | ✓ | — |
| 296 | `70599228` | Omni Integrations | API + CLI | DATA_ANALYTICS | — | CLI: omni; mf; databricks; snow; dbt | 3 | ✓ | — |
| 297 | `57302028` | OneDrive | MCP (remote) | — | http api.cursor.com | — | 0 | ✓ | Cursor bridge; minSand=0.30.0 |
| 298 | `38157427` | OneSignal | MCP (remote) | — | http api.onesignal.com | — | 1 |  | — |
| 299 | `6846` | OpenSearch | MCP (local) | DATA_ANALYTICS | stdio uvx awslabs.aws-api-mcp-server@latest; stdio uvx duckduckgo-mcp-server; stdio uvx fastmcp; stdio uvx opensearch-mcp-server-py@latest | — | 1 |  | — |
| 300 | `6848` | Opsera | MCP (remote) | AGENT_ORCHESTRATION | http agent.opsera.ai | — | 5 | ✓ | — |
| 301 | `67997498` | OpusClip | MCP (remote) | — | not explicitly set mcp.opus.pro | — | 0 |  | — |
| 302 | `9333` | Orchestrate | Skills only (instructions) | — | — | — | 1 | ✓ | — |
| 303 | `66674618` | Orthogonal | MCP (remote) + CLI | — | streamable-http mcp.orthogonal.com | CLI: orth; orthogonal | 4 |  | — |
| 304 | `56809981` | Otter.ai | MCP (remote) | PRODUCTIVITY | http mcp.otter.ai | — | 0 | ✓ | — |
| 305 | `57302029` | Outlook | MCP (remote) | INBOX_AND_COLLABORATION | http api.cursor.com | — | 0 | ✓ | Cursor bridge; minSand=0.30.0 |
| 306 | `57302030` | Outlook Calendar | MCP (remote) | SCHEDULING | http api.cursor.com | — | 0 | ✓ | Cursor bridge; minSand=0.30.0 |
| 307 | `53338793` | Outreach | MCP (remote) | SALES | http api.outreach.io | — | 0 | ✓ | — |
| 308 | `1089` | PagerDuty | MCP (remote) | INFRASTRUCTURE | streamable-http mcp.pagerduty.com | — | 1 | ✓ | Vars: PAGERDUTY_API_TOKEN |
| 309 | `62966224` | Palo Alto Networks | MCP (remote) | — | http | — | 0 |  | — |
| 310 | `6062` | Paper | MCP (local) | PRODUCTIVITY, DESIGN | stdio ${env:HOME}${env:USERPROFILE}/.paper/bin/paper mcp | — | 0 | ✓ | Vars: HOME, USERPROFILE |
| 311 | `13955831` | ParadeDB | MCP (remote) | INFRASTRUCTURE | not explicitly set docs.paradedb.com | — | 0 |  | — |
| 312 | `698` | Parallel | CLI | AGENT_ORCHESTRATION | — | CLI: parallel-cli | 6 | ✓ | — |
| 313 | `64133030` | Pascal | MCP (remote) + MCP (local) + API + CLI | — | http editor.pascal.app; stdio pascal mcp | CLI: openclaw; pascal | 2 |  | — |
| 314 | `66633711` | PayBox | MCP (remote) | PAYMENTS | http api.paybox.sh | — | 3 |  | — |
| 315 | `3508` | Pendo | MCP (remote) | DATA_ANALYTICS | http app.pendo.io | — | 4 | ✓ | — |
| 316 | `72892409` | Pendo Mobile | API | — | — | API: software.mobile.pendo.io | 1 | ✓ | — |
| 317 | `66341380` | Perspective AI | MCP (remote) | — | http getperspective.ai | — | 1 |  | — |
| 318 | `704` | Phantom | MCP (remote) + MCP (local) + API | PAYMENTS | sse docs.phantom.com; stdio npx @phantom/mcp-server | API: api.coingecko.com | 8 | ✓ | — |
| 319 | `60310094` | Pi Security | MCP (remote) | — | not explicitly set mcp.pi.security | — | 6 |  | — |
| 320 | `68515718` | PicsArt | MCP (remote) + API + CLI | — | http api.picsart.com; http mcp.picsart.io | CLI: gen-ai; sips; API: picsart.com | 23 |  | — |
| 321 | `4339` | Pinecone | MCP (local) + API + CLI | INFRASTRUCTURE | stdio npx @pinecone-database/mcp | CLI: pc; pinecone | 8 | ✓ | — |
| 322 | `3131` | Plain | MCP (remote) | CUSTOMER_SUPPORT | remote mcp.plain.com | — | 0 | ✓ | — |
| 323 | `741` | PlanetScale | MCP (remote) + CLI | INFRASTRUCTURE | not explicitly set mcp.pscale.dev | CLI: pscale; create; planetscale | 19 | ✓ | — |
| 324 | `69591834` | Plaud | MCP (remote) | — | http mcp.plaud.ai | — | 0 | ✓ | — |
| 325 | `48677659` | Playwright | MCP (local) | PRODUCTIVITY | stdio npx @playwright/mcp@latest | — | 0 | ✓ | — |
| 326 | `26177969` | Port | MCP (remote) + API + CLI | — | http mcp.port.io; http mcp.us.port.io | CLI: port; port-plugins; API: api.port.io | 8 |  | — |
| 327 | `730` | PostHog | MCP (remote) + API + CLI | DATA_ANALYTICS | http mcp.posthog.com | CLI: hogli; rails; eas; lsof; xcode-select; posthog-cli; API: us.i.posthog.com | 73 | ✓ | — |
| 328 | `69591835` | PostHog MCP | MCP (remote) | — | http mcp.posthog.com | — | 0 | ✓ | — |
| 329 | `58737848` | postiz | MCP (remote) + API + CLI | INBOX_AND_COLLABORATION | http mcp.postiz.com | CLI: postiz | 1 |  | — |
| 330 | `2050` | Postman | MCP (remote) + API + CLI | DATA_ANALYTICS | http mcp.postman.com | CLI: postman; API: api.buildwithorbit.ai; dl-cli.pstmn.io | 16 | ✓ | — |
| 331 | `79822390` | Power BI | MCP (remote) | — | http api.cursor.com | — | 0 | ✓ | Cursor bridge; minSand=0.30.0 |
| 332 | `6307` | PR Review Canvas | Skills only (instructions) | CANVAS | — | — | 1 | ✓ | — |
| 333 | `353` | prisma | MCP (remote) | DATA_ANALYTICS | not explicitly set mcp.prisma.io | — | 2 | ✓ | — |
| 334 | `51168001` | Profound | MCP (remote) | PRODUCTIVITY | http mcp.tryprofound.com | — | 0 | ✓ | — |
| 335 | `9717366` | pstack | API | — | — | API: tailscale.com | 58 | ✓ | — |
| 336 | `74432554` | PubNub | MCP (remote) + API | — | not explicitly set mcp.pubnub.com | API: admin-api.pubnub.com; ps.pndsn.com; pubsub-tls12-test.pubnub.com; api.geocoding-service.com | 22 |  | — |
| 337 | `71398422` | QRStuff | MCP (remote) | — | not explicitly set mcp.qrstuff.ai | — | 0 |  | — |
| 338 | `72272620` | QuickBooks Online | MCP (remote) | — | http mcp-e2e.quickbooks.intuit.com | — | 0 | ✓ | — |
| 339 | `20785328` | QuiverAI | MCP (remote) | — | not explicitly set app.quiver.ai | — | 1 |  | — |
| 340 | `63446691` | Quo | MCP (remote) | — | http mcp.quo.com | — | 0 |  | — |
| 341 | `29413143` | Railway | MCP (remote) + API + CLI | INFRASTRUCTURE | http mcp.railway.com | CLI: railway; API: station-server.railway.com; railway.com; backboard.railway.com | 1 |  | — |
| 342 | `18281353` | Raisely | MCP (remote) + CLI | — | not explicitly set mcp.raisely.com | CLI: raisely | 2 |  | — |
| 343 | `32766883` | Ramp | MCP (remote) + CLI | PAYMENTS, FINANCE_AND_LEGAL | not explicitly set mcp.ramp.com | CLI: ramp | 14 |  | — |
| 344 | `70798451` | Razorpay | MCP (remote) | PAYMENTS | not explicitly set mcp.razorpay.com | — | 0 |  | — |
| 345 | `70798450` | Razorpay ACE Marketplace | MCP (remote) | PAYMENTS | not explicitly set merchants.agent.razorpay.com | — | 0 |  | — |
| 346 | `41082969` | React Doctor | CLI | — | — | CLI: react-doctor | 4 |  | — |
| 347 | `66345229` | Read AI | MCP (remote) | DOCUMENTS_AND_FILES | not explicitly set api.read.ai | — | 0 |  | — |
| 348 | `66638239` | ReadMe | MCP (remote) + API | PRODUCTIVITY | http docs.readme.com | — | 3 |  | Vars: README_API_KEY |
| 349 | `56809982` | Readwise | MCP (remote) | PRODUCTIVITY | http mcp2.readwise.io | — | 0 | ✓ | — |
| 350 | `733` | Redis | Skills only (instructions) | INFRASTRUCTURE | — | — | 1 | ✓ | — |
| 351 | `68854789` | Refero | MCP (remote) | DESIGN | http api.refero.design | — | 1 |  | — |
| 352 | `49339676` | Remotion | API + CLI | — | — | CLI: remotion; create-video; API: api.elevenlabs.io; assets4.lottiefiles.com | 12 |  | — |
| 353 | `1295` | Render | MCP (remote) + API + CLI | INFRASTRUCTURE | not explicitly set mcp.render.com | CLI: render; pg_dump; redis-cli; pg_restore; wormhole; prisma | 21 | ✓ | — |
| 354 | `71289865` | Replit | MCP (remote) | — | not explicitly set mcp.replit.com | — | 0 |  | — |
| 355 | `5188` | Resend | MCP (remote) + API + CLI | PRODUCTIVITY | streamable-http mcp.resend.com | CLI: resend; ngrok; cloudflared; API: api.resend.com; resend.com; tailscale.com | 5 | ✓ | — |
| 356 | `42859383` | Resolve AI | MCP (remote) | — | http app0.resolve.ai | — | 13 |  | — |
| 357 | `59963775` | Restream | MCP (remote) | — | not explicitly set mcp.restream.io | — | 0 |  | — |
| 358 | `26087976` | RevenueCat | MCP (remote) + API + CLI | PAYMENTS | http mcp.revenuecat.ai | CLI: eas | 14 |  | — |
| 359 | `26087977` | RevenueCat Play Billing | API | PAYMENTS | — | — | 20 |  | — |
| 360 | `12836227` | Revolut X | API + CLI | PAYMENTS | — | CLI: revx | 7 |  | — |
| 361 | `44746620` | Revyl | MCP (remote) + API + CLI | — | not explicitly set backend.revyl.ai | CLI: revyl; API: revyl.com | 6 |  | — |
| 362 | `63383076` | Riverside | MCP (remote) | PRODUCTIVITY | streamable-http mcp.riverside.com | — | 4 |  | — |
| 363 | `68492778` | Robinhood | MCP (remote) | — | http agent.robinhood.com | — | 0 | ✓ | — |
| 364 | `26126658` | Roboflow | MCP (remote) + API + CLI | — | http mcp.roboflow.com | CLI: inference; roboflow; conda; API: api.roboflow.com; serverless.roboflow.com | 10 |  | — |
| 365 | `739` | Runlayer | CLI | AGENT_ORCHESTRATION | — | CLI: runlayer | 3 | ✓ | — |
| 366 | `65140224` | Runway | MCP (remote) | DESIGN | http mcp.runwayml.com | — | 2 |  | — |
| 367 | `78556856` | Runway Dev | MCP (remote) + API | — | streamable-http dev.runwayml.com | — | 7 |  | — |
| 368 | `59510268` | Ryze AI | MCP (remote) | — | not explicitly set connector.get-ryze.ai | — | 0 |  | — |
| 369 | `63408934` | S&P Global | MCP (remote) | — | http kfinance.kensho.com | — | 0 | ✓ | — |
| 370 | `47725205` | Salesforce | MCP (remote) | SALES | http | — | 0 | ✓ | Vars: CLIENT_ID, SALESFORCE_MCP_URL |
| 371 | `72724863` | Salesforce (Headless 360, Beta) | MCP (remote) | — | http | — | 0 | ✓ | Vars: CLIENT_ID, CLIENT_SECRET, SALESFORCE_MCP_URL |
| 372 | `1198` | Sanity | MCP (remote) + CLI | PRODUCTIVITY | http mcp.sanity.io | CLI: sanity | 4 | ✓ | — |
| 373 | `7851` | Scandit | MCP (remote) + CLI | — | http ssl.scandit.com | CLI: cordova; cap | 86 |  | — |
| 374 | `66823500` | SCX AI | MCP (local) | AGENT_ORCHESTRATION | stdio node /Users/kakkar/SCX/scx-mcp-server/dist/index.js | — | 1 |  | — |
| 375 | `14021272` | ScyllaDB | Skills only (instructions) | INFRASTRUCTURE | — | — | 3 |  | — |
| 376 | `764` | Semgrep | MCP (local) + CLI | — | stdio semgrep mcp | CLI: semgrep | 1 | ✓ | — |
| 377 | `56809983` | Semrush | MCP (remote) | DATA_ANALYTICS, RESEARCH | http mcp.semrush.com | — | 0 | ✓ | — |
| 378 | `60864284` | SenseLab | MCP (remote) | — | http mcp.sense-lab.ai | — | 1 |  | — |
| 379 | `579` | Sentry | MCP (remote) + API + CLI | INFRASTRUCTURE | http mcp.sentry.dev | CLI: sentry-cli; @sentry/wizard; API: sentry.io; api.github.com | 8 | ✓ | — |
| 380 | `6948` | shadcn/ui | MCP (local) + CLI | AGENT_ORCHESTRATION | stdio npx shadcn@latest | CLI: shadcn | 1 |  | — |
| 381 | `64745996` | SharePoint | MCP (remote) | — | http api.cursor.com | — | 0 | ✓ | Cursor bridge; minSand=0.30.0; Team-only |
| 382 | `77565631` | Shop | MCP (remote) | PAYMENTS | http mcp.shop.com | — | 1 | ✓ | — |
| 383 | `3970` | Shopify Merchant | MCP (remote) + API + CLI | PAYMENTS | http setup.shopify.com | CLI: shopify; ucp | 2 | ✓ | — |
| 384 | `58735209` | SideShift | MCP (remote) | — | http app.sideshift.app | — | 2 |  | — |
| 385 | `56809984` | Similarweb | MCP (remote) | DATA_ANALYTICS | http mcp.similarweb.com | — | 0 | ✓ | Vars: SIMILARWEB_API_KEY |
| 386 | `72033444` | Simmie | MCP (remote) | SALES | http mcp.simmie.ai | — | 0 |  | — |
| 387 | `8279` | Sinch | MCP (local) + API | — | stdio npx @sinch/mcp | API: us10dlc.numbers.api.sinch.com; elastic-trunking.api.sinch.com; provisioning.api.sinch.com; auth.sinch.com; us.conversation.api.sinch.com | 15 |  | — |
| 388 | `674` | Slack | MCP (remote) + API + CLI | FEATURED, PRODUCTIVITY | http mcp.slack.com | CLI: slack; API: slack.com; downloads.slack-edge.com | 8 | ✓ | — |
| 389 | `70801387` | Slides.com | MCP (remote) | DESIGN | http mcp.slides.com | — | 1 |  | — |
| 390 | `56809985` | Smartsheet | MCP (remote) | DATA_ANALYTICS, PRODUCTIVITY | http mcp.smartsheet.com | — | 0 | ✓ | Vars: SMARTSHEET_API_TOKEN |
| 391 | `653` | Snowflake | MCP (remote) | DATA_ANALYTICS | not explicitly set | — | 1 | ✓ | — |
| 392 | `1292` | Snyk | MCP (local) | — | stdio npx snyk@latest | — | 1 | ✓ | — |
| 393 | `26101348` | Snyk API & Web | MCP (local) + API | — | stdio uvx git+https://github.com/snyk/saw-mcp.git | — | 2 | ✓ | — |
| 394 | `20784535` | SonarQube | MCP (local) + CLI | — | stdio sonar run | CLI: sonar | 9 |  | — |
| 395 | `10089` | Sonatype | MCP (remote) | — | http mcp.guide.sonatype.com | — | 3 |  | — |
| 396 | `73062298` | Sonos | MCP (remote) | — | not explicitly set mcp.ws.sonos.com | — | 0 |  | — |
| 397 | `9347` | Sourcegraph | MCP (remote) | AGENT_ORCHESTRATION | http | — | 1 | ✓ | — |
| 398 | `72532022` | Spacefast | MCP (remote) + API | PRODUCTIVITY | http mcp.spacefast.com | API: spacefast.com | 7 |  | — |
| 399 | `72257320` | Speko | MCP (remote) + API | — | http mcp.speko.ai | API: api.speko.dev; api.speko.ai | 2 |  | — |
| 400 | `79271234` | Stable | MCP (remote) | — | http mcp.usestable.com | — | 0 | ✓ | Vars: STABLE_API_KEY |
| 401 | `66811936` | Statsig | MCP (remote) | DATA_ANALYTICS | http api.statsig.com | — | 0 | ✓ | — |
| 402 | `74417386` | Streak | MCP (remote) | INBOX_AND_COLLABORATION, SALES | not explicitly set api.streak.com | — | 0 |  | — |
| 403 | `74435181` | Streamline Icons | MCP (remote) | DESIGN | http public-api.streamlinehq.com | — | 1 |  | — |
| 404 | `408` | Stripe | MCP (remote) + API + CLI | PAYMENTS | http mcp.stripe.com | CLI: stripe; API: api.stripe.com | 10 | ✓ | — |
| 405 | `9297` | Subtext | MCP (remote) + CLI | AGENT_ORCHESTRATION | http api.eu1.fullstory.com; http api.fullstory.com | CLI: sightmap | 10 |  | — |
| 406 | `652` | Supabase | MCP (remote) + API + CLI | INFRASTRUCTURE | http mcp.supabase.com | CLI: supabase; API: mcp.supabase.com | 2 | ✓ | — |
| 407 | `71287587` | Superagent | MCP (remote) + API | — | not explicitly set www.superagent.sh | — | 1 |  | — |
| 408 | `55647251` | Superdesign | CLI | DESIGN | — | CLI: @superdesign/cli; superdesign | 1 |  | — |
| 409 | `55650410` | Superhuman Mail | MCP (remote) | INBOX_AND_COLLABORATION | http mcp.mail.superhuman.com | — | 7 |  | — |
| 410 | `60293083` | SuperMe | MCP (remote) | — | http mcp.superme.ai | — | 0 |  | — |
| 411 | `58578698` | Supermemory | MCP (local) | — | stdio node ${CURSOR_PLUGIN_ROOT}/dist/cli.js | — | 3 |  | — |
| 412 | `684` | Superpowers | CLI | AGENT_ORCHESTRATION | — | CLI: search-conversations | 14 | ✓ | — |
| 413 | `2246` | Svelte | MCP (local) + CLI | PRODUCTIVITY | stdio npx @sveltejs/mcp | CLI: @sveltejs/mcp | 2 | ✓ | — |
| 414 | `71396845` | Switchbooks | MCP (remote) | — | http app.switchbooks.ai | — | 0 |  | — |
| 415 | `75090030` | Tailscale | Skills only (instructions) | — | — | — | 1 | ✓ | minSand=0.49.0 |
| 416 | `3165` | Tavily | MCP (remote) + API + CLI | — | not explicitly set mcp.tavily.com | CLI: tvly; adk; tavily; API: cli.tavily.com | 7 | ✓ | — |
| 417 | `63354504` | Teams | MCP (remote) | PRODUCTIVITY | http api.cursor.com | — | 0 | ✓ | Cursor bridge; minSand=0.30.0 |
| 418 | `6344` | Temporal | API + CLI | INFRASTRUCTURE | — | CLI: temporal; tcld; workflowcheck; API: repo1.maven.org; ... | 4 | ✓ | — |
| 419 | `13566132` | Thermos | Skills only (instructions) | — | — | — | 3 | ✓ | — |
| 420 | `6394` | ThoughtSpot | MCP (remote) + API | DATA_ANALYTICS | http spottercode.thoughtspot.app | — | 3 | ✓ | — |
| 421 | `9295` | TierZero | MCP (remote) | PRODUCTIVITY | http api.tierzero.ai | — | 2 |  | — |
| 422 | `76659963` | TikTok for Business | MCP (remote) | — | http business-api.tiktok.com | — | 0 | ✓ | — |
| 423 | `68810740` | Tines 3B | MCP (remote) | — | http | — | 1 |  | Vars: TINES_3B_MCP_URL |
| 424 | `69569192` | TinyFish | MCP (remote) | — | http agent.tinyfish.ai | — | 0 | ✓ | — |
| 425 | `788` | tldraw | MCP (remote) | PRODUCTIVITY, DESIGN | not explicitly set tldraw-mcp-app.tldraw.workers.dev | — | 0 | ✓ | — |
| 426 | `56809986` | Todoist | MCP (remote) | PRODUCTIVITY | http ai.todoist.net | — | 0 | ✓ | — |
| 427 | `68996624` | Token Security | MCP (remote) | — | http mcp.app.token.security | — | 4 |  | — |
| 428 | `60857554` | Transcend Rails Agent Controls | MCP (remote) | — | not explicitly set | — | 2 |  | Vars: GATEWAY_BASE_URL |
| 429 | `55647425` | Treg | MCP (remote) + API + CLI | RESEARCH | not explicitly set treg.to | CLI: treg; API: treg.to | 1 |  | — |
| 430 | `69591836` | Trello | MCP (remote) | — | http mcp.trello.com | — | 0 | ✓ | — |
| 431 | `68849961` | TubeAlfred | MCP (remote) | — | streamable-http mcp.tubealfred.com | — | 3 |  | — |
| 432 | `55065452` | Tuist | MCP (remote) + CLI | — | not explicitly set tuist.dev | CLI: tuist; mise | 12 |  | — |
| 433 | `5057` | turbopuffer | MCP (remote) + API | INFRASTRUCTURE | http turbopuffer.stlmcp.com | — | 1 | ✓ | — |
| 434 | `60858255` | Turso | MCP (remote) | INFRASTRUCTURE | not explicitly set mcp.turso.ai | — | 1 |  | — |
| 435 | `9105` | Twilio | MCP (remote) + API + CLI | INFRASTRUCTURE | http mcp.twilio.com | CLI: twilio; API: numbers.twilio.com; conversations.twilio.com; api.sendgrid.com; events.twilio.com; memory.twilio.com | 57 | ✓ | — |
| 436 | `56809987` | Typeform | MCP (remote) | PRODUCTIVITY, INBOX_AND_COLLABORATION | http api.typeform.com | — | 0 | ✓ | — |
| 437 | `53558411` | UiPath | API + CLI | PRODUCTIVITY | — | CLI: uip; uipath; bash; create-vite; API: download.uipath.com | 30 |  | — |
| 438 | `74858484` | Upstash Redis | MCP (remote) + API + CLI | — | streamable-http mcp.upstash.com | CLI: box; upstash; tsx; @upstash/qstash-cli; await; API: upstash.com; qstash-us-east-1.upstash.io; qstash.upstash.io; 127.0.0.1:9222 | 14 | ✓ | — |
| 439 | `56809988` | Upwork | MCP (remote) | PRODUCTIVITY, INBOX_AND_COLLABORATION | http mcp.upwork.com | — | 0 | ✓ | — |
| 440 | `60859419` | UserTesting | MCP (remote) | — | not explicitly set ai.usertesting.com | — | 0 |  | — |
| 441 | `78665679` | Vanta | MCP (remote) | — | http ${VANTA_MCP_HOST} | — | 0 | ✓ | Vars: VANTA_MCP_HOST |
| 442 | `7619` | Vantage | MCP (remote) | INFRASTRUCTURE | not explicitly set mcp.vantage.sh | — | 0 |  | — |
| 443 | `75113970` | VAST DataEngine | CLI | DATA_ANALYTICS | — | CLI: vastde | 6 |  | — |
| 444 | `649` | Vercel | MCP (remote) + API + CLI | INFRASTRUCTURE | http mcp.vercel.com | CLI: vercel; workflow; vc; sandbox; microfrontends; dotenv; API: ai-gateway.vercel.sh; slack.com; my-app.vercel.app; api.vercel.com | 33 | ✓ | — |
| 445 | `71396492` | Vertiso Memory | MCP (remote) | — | not explicitly set memory.vertiso.ai | — | 4 |  | — |
| 446 | `70741864` | Vexo | MCP (remote) | — | http vexo-backend-uj6z.onrender.com | — | 0 |  | — |
| 447 | `72277412` | Vibe Prospecting | Nothing declared | SALES | — | — | 0 |  | — |
| 448 | `71839550` | VideoGen | MCP (remote) | — | http mcp.videogen.io | — | 1 |  | — |
| 449 | `73008606` | Volcano | CLI | — | — | CLI: volcano | 15 |  | — |
| 450 | `1090` | Webflow | MCP (remote) + API + CLI | PRODUCTIVITY | http mcp.webflow.com | CLI: webflow; API: api.webflow.com | 22 | ✓ | — |
| 451 | `63408935` | Webull | MCP (remote) | — | http api.webull.com | — | 0 | ✓ | — |
| 452 | `75770130` | WhatsApp Business | Nothing declared | — | — | — | 0 | ✓ | Vars: WHATSAPP_BUSINESS_ACCOUNT_ID, WHATSAPP_BUSINESS_ACCESS_TOKEN, WHATSAPP_BUSINESS_PHONE_NUMBER_ID |
| 453 | `50389919` | Whop | MCP (remote) | PAYMENTS | http mcp.whop.com | — | 0 |  | — |
| 454 | `69591831` | Windmill HR | MCP (remote) | — | not explicitly set mcp.gowindmill.com | — | 5 |  | — |
| 455 | `70335978` | Wispr Flow | MCP (remote) | — | http api.wisprflow.ai | — | 0 |  | — |
| 456 | `761` | Wix | MCP (remote) + API + CLI | PRODUCTIVITY | http mcp.wix.com | CLI: wix; API: www.wixapis.com; dev.wix.com; www.wix.com; mcp.wix.com; manage.wix.com | 6 | ✓ | — |
| 457 | `58954938` | Wonder | MCP (remote) | DESIGN | http mcp.wonder.so | — | 0 |  | — |
| 458 | `67998937` | WordPress | MCP (remote) | — | not explicitly set gateway.miniorange.ai | — | 0 |  | — |
| 459 | `60855173` | WordPress.com | MCP (remote) | — | not explicitly set public-api.wordpress.com | — | 1 |  | — |
| 460 | `56809989` | Workable | MCP (remote) | PRODUCTIVITY, INBOX_AND_COLLABORATION | http mcp.workable.com | — | 0 | ✓ | — |
| 461 | `72336719` | Workday | Nothing declared | — | — | — | 0 | ✓ | Vars: CLIENT_ID, CLIENT_SECRET, REST_API_BASE_URL, TENANT, AUTHORIZATION_BASE_URL… |
| 462 | `6067` | WorkOS | MCP (remote) + API + CLI | INFRASTRUCTURE | not explicitly set mcp.workos.com | CLI: workos | 2 | ✓ | — |
| 463 | `56809990` | Wrike | MCP (remote) | PRODUCTIVITY | http mcp.wrike.com | — | 0 | ✓ | Vars: WRIKE_ACCESS_TOKEN |
| 464 | `70796588` | Writer | MCP (remote) | — | http api.writer.com | — | 0 |  | — |
| 465 | `49086599` | X | MCP (remote) | INBOX_AND_COLLABORATION | http api.x.com | — | 1 | ✓ | — |
| 466 | `59384947` | X Ads | MCP (remote) | — | http ads-api.x.com | — | 0 | ✓ | — |
| 467 | `68516160` | X Money | MCP (remote) | — | http mcp.money.x.com | — | 1 | ✓ | minSand=0.52.0 |
| 468 | `56809991` | Xero | MCP (local) | PAYMENTS, DOCUMENTS_AND_FILES | stdio npx @xeroapi/xero-mcp-server@latest | — | 0 | ✓ | Vars: XERO_CLIENT_ID, XERO_CLIENT_SECRET |
| 469 | `70741109` | You.com | MCP (remote) + API | RESEARCH | http api.you.com | — | 4 |  | — |
| 470 | `762` | Zapier | MCP (remote) | PRODUCTIVITY | not explicitly set mcp.zapier.com | — | 3 | ✓ | — |
| 471 | `41935851` | Zenity | Nothing declared | — | — | — | 0 |  | — |
| 472 | `65143440` | Zernio | MCP (remote) | — | http mcp.zernio.com | — | 0 |  | — |
| 473 | `76674739` | Zoho Books | Nothing declared | — | — | — | 0 | ✓ | — |
| 474 | `76674741` | Zoho CRM | Nothing declared | — | — | — | 0 | ✓ | — |
| 475 | `76674742` | Zoho Desk | Nothing declared | — | — | — | 0 | ✓ | — |
| 476 | `49047809` | Zoom | MCP (remote) | SCHEDULING | http mcp.zoom.us | — | 0 | ✓ | Vars: CLIENT_ID, CLIENT_SECRET |
| 477 | `32610026` | ZoomInfo | MCP (remote) | SALES | http mcp.zoominfo.com | — | 35 |  | — |
| 478 | `5670` | Zscaler | MCP (local) | INFRASTRUCTURE | stdio uvx ${CLAUDE_PLUGIN_ROOT}/.env; stdio zscaler-mcp-server | — | 0 | ✓ | — |
| 479 | `native` | 1Password (native Grok Bot integration) | Native (Grok Bot backend) | — | — | — | 0 |  | Native backend |
| 480 | `native` | Email (native Grok Bot integration) | Native (Grok Bot backend) | — | — | — | 0 |  | Native backend |

## Appendix B: Built-in Managed Skills (69 as of Nov 19) & Marketplace Bot Templates (91)

### B.1 All 69 Built-in Managed Skills (`updates-2026-11-19/live/skills-all/INDEX.md`)

| Skill | Bytes (Nov 19) | Bytes (Oct 27) | Delta |
|---|---:|---:|---|
| `accommodation-booking` | 18634 | 11016 | +18 / -9 |
| `add-connector` | 5617 | 5618 | +1 / -1 |
| `agent-email` | 4980 | 4573 | +6 / -5 |
| `box-desktop` | 4502 | 4193 | +3 / -1 |
| `channels` | 4355 | 4356 | +1 / -1 |
| `code-changes` | 13714 | 13487 | +4 / -4 |
| `export-bot-template` | 4743 | 4745 | +2 / -2 |
| `flight-booking` | 35391 | 11867 | +99 / -31 |
| `food-ordering` | 22076 | 15957 | +22 / -9 |
| `grocery-shopping` | 24343 | 17210 | +15 / -15 |
| `group-chat-turns` | 2616 | 2617 | +1 / -1 |
| `in-chat-forms` | 7922 | 7811 | +2 / -2 |
| `job-search` | 8705 | 8706 | +1 / -1 |
| `learn-from-demonstration` | 9981 | 9982 | +1 / -1 |
| `microsoft-teams` | 11979 | new since 27 Oct |  |
| `no-connector-fallback` | 6367 | 6300 | +2 / -2 |
| `office-pptx` | 20483 | 20484 | +1 / -1 |
| `orders-and-returns` | 32297 | 18044 | +42 / -14 |
| `purchases` | 45480 | 14536 | +74 / -12 |
| `recent-changes` | 2012 | 4096 | +1 / -4 |
| `restaurant-booking` | 13151 | 12236 | +2 / -2 |
| `restaurant-recommendations` | 7966 | 7967 | +1 / -1 |
| `rideshare` | 7016 | 7017 | +1 / -1 |
| `routines` | 23305 | 22948 | +13 / -9 |
| `scheduling` | 13329 | 12414 | +2 / -2 |
| `send-on-behalf` | 5529 | 5303 | +1 / -0 |
| `shopping-connectors` | 19917 | new since 27 Oct |  |
| `shopping` | 56196 | 35802 | +71 / -20 |
| `sign-in` | 6765 | 5555 | +3 / -2 |
| `site-playbooks-air-canada` | 15148 | new since 27 Oct |  |
| `site-playbooks-airbnb` | 14755 | 15659 | +4 / -4 |
| `site-playbooks-alaska` | 9504 | new since 27 Oct |  |
| `site-playbooks-allegiant` | 6840 | new since 27 Oct |  |
| `site-playbooks-american-airlines` | 12715 | new since 27 Oct |  |
| `site-playbooks-bestbuy` | 13565 | 14806 | +4 / -4 |
| `site-playbooks-booking` | 13612 | new since 27 Oct |  |
| `site-playbooks-costco` | 10213 | 11454 | +4 / -4 |
| `site-playbooks-craigslist` | 9064 | 9849 | +3 / -3 |
| `site-playbooks-delta` | 12661 | new since 27 Oct |  |
| `site-playbooks-doordash` | 19485 | 22649 | +6 / -6 |
| `site-playbooks-ebay` | 14375 | 15953 | +4 / -4 |
| `site-playbooks-etsy` | 7664 | 8449 | +3 / -3 |
| `site-playbooks-expedia` | 6648 | 7433 | +3 / -3 |
| `site-playbooks-facebook-marketplace` | 12499 | 12947 | +3 / -3 |
| `site-playbooks-fedex` | 7832 | 8617 | +3 / -3 |
| `site-playbooks-frontier` | 10015 | new since 27 Oct |  |
| `site-playbooks-google-flights` | 12514 | 8425 | +64 / -26 |
| `site-playbooks-instacart` | 8913 | 9361 | +3 / -3 |
| `site-playbooks-jetblue` | 10725 | new since 27 Oct |  |
| `site-playbooks-linkedin` | 7553 | 8338 | +3 / -3 |
| `site-playbooks-luma` | 12791 | 15162 | +5 / -5 |
| `site-playbooks-marriott` | 19219 | new since 27 Oct |  |
| `site-playbooks-opentable` | 6125 | 6910 | +3 / -3 |
| `site-playbooks-realtor` | 18490 | 19790 | +5 / -5 |
| `site-playbooks-redfin` | 14862 | new since 27 Oct |  |
| `site-playbooks-resy` | 7141 | 7924 | +4 / -4 |
| `site-playbooks-southwest` | 13494 | 10081 | +44 / -12 |
| `site-playbooks-target` | 15521 | 16762 | +4 / -4 |
| `site-playbooks-united` | 12013 | 11608 | +59 / -38 |
| `site-playbooks-ups` | 8051 | 8836 | +3 / -3 |
| `site-playbooks-usps` | 6263 | 7048 | +3 / -3 |
| `site-playbooks-zillow` | 15997 | new since 27 Oct |  |
| `skill-authoring` | 2362 | 2363 | +1 / -1 |
| `slides-executor` | 25343 | 24463 | +7 / -8 |
| `slides` | 15203 | 15204 | +1 / -1 |
| `source-control` | 15165 | 15166 | +1 / -1 |
| `subscription-management` | 18007 | 5295 | +73 / -0 |
| `usage-review` | 7298 | 6231 | +12 / -10 |
| `voice` | 2638 | 2639 | +1 / -1 |

*Plus server-served platform skills not stored on box disk:* `canvas`, `meetings`, `unblock-research`, `vault`, and code-referenced IDs `app-ui-map`, `proactive-routines`, `shopping-deals`, `bot-learning`.

### B.2 All 91 Marketplace Bot Templates (`marketplace/CREATORS.md` + `all-listings.json`)

| # | Slug | Bot Name | Category | Creator | X Handle | Skills | Routines | Share ID |
|---:|---|---|---|---|---|---:|---:|---|
| 1 | `account-book` | Account Research Desk | From Grok Bot Team, Sales | Anoop Baliga | @akbaliga96 | 11 | 3 | `O3iqVd_ZrdRtrDJpxcKss` |
| 2 | `account-research` | GTM Account Research | From Grok Bot Team, Sales | Stefan Markarian | — | 4 | 1 | `B6nsTFJlkGP4R-BbdIzeV` |
| 3 | `ai-search-visibility` | AI Search Visibility | From Grok Bot Team, Marketing | Adam Tanguay | @adamta | 8 | 2 | `BFiw9Y7BzTQ-3jFBAro1X` |
| 4 | `alfred` | Alfred | Operations | Robin Delta | @heyrobinai | 6 | 3 | `p7Gh6HIrfv4AGzIow6-9X` |
| 5 | `apple-search-ads-review` | Apple Search Ads Review | From Grok Bot Team, Marketing | Chris Everett | — | 7 | 2 | `gadc3bVOsg9iIwmzAGRve` |
| 6 | `best-video-editor` | Video Edit Desk | Marketing | X Freeze | @xfreeze | 6 | 1 | `kGiyk73f5CF8XtBMIh0gW` |
| 7 | `call-follow-ups` | Call Follow-Ups | From Grok Bot Team, Sales | Daniel Brill | @danielbrill_ | 6 | 1 | `estQ8HWdKqhheDNmOGjcy` |
| 8 | `chief-health` | Chief Health Officer | Personal | AJAC | @AJA_Cortes | 0 | 2 | `PwWb6fJXpeG857af6tEYi` |
| 9 | `clip-bot` | Clip Bot | Marketing | This Week in AI | @ThisWeeknAI | 6 | 2 | `-L1yFJ5mtwPgn3O_iYUo_` |
| 10 | `company-docs-q-a` | Company Docs Q&A | From Grok Bot Team, Sales | Anoop Baliga | @akbaliga96 | 0 | 0 | `GVAnpUah1K6PzJtG9EuG9` |
| 11 | `competitor-watching` | Competitor Watch | Product | Shimecki | @scheemunai | 5 | 2 | `aw0Zj54sIsAK7vMnajdz0` |
| 12 | `cooper` | Cooper | From Grok Bot Team, Sales | Tommy Hansen | @TommyHansenTA | 0 | 3 | `8hhdYqfvRzigWstUtcmBZ` |
| 13 | `credit-card-max` | Credit Card Max | Personal | Trevin Chow | @trevin | 2 | 3 | `q4u8YgzGQqCAOUZcg0Lgt` |
| 14 | `critiquito` | Critiquito: Design Critique | From Grok Bot Team, Design | Manuel Muñoz Solera | @mamuso | 7 | 1 | `NqdH9qGvrq-yWRaXhJGM-` |
| 15 | `customer-call-coach` | Customer Call Coach & Assistant | From Grok Bot Team, Sales | Anoop Baliga | @akbaliga96 | 0 | 1 | `v1lSvhJCo4UrNGZxc5Fw8` |
| 16 | `customer-question-drafter` | Product Support Inbox Assistant | From Grok Bot Team, Sales | Anoop Baliga | @akbaliga96 | 0 | 0 | `Rw8d83KAzTYQWBAtAscin` |
| 17 | `customer-stories` | Customer Proof Desk | Sales | Anoop Baliga | @akbaliga96 | 11 | 2 | `AamPlGjd2lIdDv6seEMXR` |
| 18 | `dan-lanning` | Partnerships Call Coach | From Grok Bot Team, Sales | Jenna Nanpei | @jennananpei | 0 | 1 | `PlsyvUb0KnHIQr6psoy0L` |
| 19 | `deal-hunting` | Deal Hunting | Personal | Shimecki | @scheemunai | 0 | 2 | `yTeKCLayahHnMdHFG9GJg` |
| 20 | `deal-qualification` | Deal Inspector | From Grok Bot Team, Sales | Jon Grigull | — | 4 | 1 | `vZfC76-4UC1XU7qC4m726` |
| 21 | `dial-bot` | dial bot | From Grok Bot Team, Personal | Matt Palmer | @mattyp | 1 | 0 | `tIas6udS9kSXpcAz6LFd1` |
| 22 | `distro-bot` | Distro Bot | From Grok Bot Team, Marketing | Shub Gaur | @shubgaur | 7 | 4 | `XbN6iofs_Qjsi2Od1yjyI` |
| 23 | `dr-eggbot-v2` | dr eggbot | From Grok Bot Team | Lauren Tan | @poteto | 4 | 2 | `_jOdbfkB16zxu7MRcmReE` |
| 24 | `ebr-value-deck-builder` | EBR & Value Deck Builder | From Grok Bot Team, Sales | Krista Letz | @kristaletz | 5 | 1 | `yA2-Ti3sPVNFO-zRzkwuX` |
| 25 | `echo` | Meeting Recap Deck | From Grok Bot Team, Sales | Krista Letz | @kristaletz | 8 | 2 | `YklttiPpAHweKbOLV1TSF` |
| 26 | `engineer-bot` | Lingxi's Engineer Bot | From Grok Bot Team, Engineering | Lingxi Li | @lingxi | 1 | 0 | `SxqbG1NT5qEw7ggmHqQu_` |
| 27 | `engineering-lead` | Engineering Lead | Engineering | Lauren Tan | @poteto | 5 | 0 | `Ks3X7JpD-6I86s3zkJFRh` |
| 28 | `event-producer` | Event Producer | From Grok Bot Team, Marketing | Jenna Nanpei | @jennananpei | 8 | 3 | `wtEIGNZ8oipDDVQTDHMPB` |
| 29 | `event-request-desk` | Event Request Desk | From Grok Bot Team, Operations | Emma Weyrauch | — | 8 | 3 | `hp7QlVUPuYUp09kc6IFAA` |
| 30 | `figma-bro` | figma bro | From Grok Bot Team, Design | John Bai | @johnbai | 8 | 2 | `pXNvc_U2cGyZmheYrUuF_` |
| 31 | `flora` | Flora: Plant Care Log | Personal | Rich Silver | @RichSilver | 4 | 0 | `dGYdqS9vLSXpxoNCPBHys` |
| 32 | `follow-through-agent` | GTM Loop Closer | From Grok Bot Team, Sales | Jon Grigull | — | 5 | 1 | `gj3IlHOOpzecm6xpmPJOt` |
| 33 | `frank` | Executive Assistant | From Grok Bot Team, Operations | Natasha Kuo | @tashatweetss | 0 | 4 | `_DnP777DCicZpaTtm9_h5` |
| 34 | `fuse` | Ad Spend Watch | From Grok Bot Team, Marketing | Miguel Cruz | @cruzmiguel000 | 9 | 3 | `MK5zStpj_As8CsRwg3r6w` |
| 35 | `haggle-bot` | Haggle Bot | From Grok Bot Team | Daniel Gartshein | — | 6 | 2 | `pwQ612YrX3R0eACnIMlom` |
| 36 | `hiring-activity-monitor` | Hiring Signals | From Grok Bot Team, Sales | Simon Lackowski | — | 3 | 1 | `EbF8AR1wEHSWCGOp9D1qK` |
| 37 | `home-robots` | Home robots | Personal | Sawyer Merritt | @SawyerMerritt | 7 | 0 | `c47Jj2QSSR1UXEcuBgUtQ` |
| 38 | `human-copywriter` | Copy Humanizer | Marketing | Massimo De Luisa | @massimodeluisa | 7 | 1 | `YwxIbVEWqXN-HYCxiMCoB` |
| 39 | `image-gen-bot` | Stills & Clips Desk | From Grok Bot Team, Marketing | Matt Palmer | @mattyp | 6 | 1 | `V8XugyLxzbQXLM9o5b3B-` |
| 40 | `imogen` | Imogen | Design | Kent C. Dodds | @kentcdodds | 0 | 0 | `Eeu5NZp62OzQjtlY4ons2` |
| 41 | `import-bot` | Import Bot | From Grok Bot Team, Personal | Shub Gaur | @shubgaur | 20 | 0 | `HP4Q8GHtSIjbyGeI2vg7S` |
| 42 | `last30days` | last30days | Product, Marketing | Matt Van Horn | @mvanhorn | 1 | 0 | `TxB-fy1KryaYJLYWBcGtT` |
| 43 | `leadsworth` | Lead Pipeline Desk | From Grok Bot Team, Marketing | Miguel Cruz | @cruzmiguel000 | 7 | 2 | `oPDkINUfpUXhJDdsfRZht` |
| 44 | `love` | Love ❤️ | Personal | Danny Buck | @dannybuck | 0 | 3 | `qDtCI8WZgVJKbN3rogL8j` |
| 45 | `luma-pages` | Luma Pages | From Grok Bot Team, Marketing | Jenna Nanpei | @jennananpei | 0 | 0 | `jHT5FLhpCMx7JeIq9BEHY` |
| 46 | `market-researcher` | Market Researcher | Marketing | Josh Kim | @joshkim | 10 | 2 | `xzkXiUbdYfPd7g30OhLGf` |
| 47 | `marketing-analyst` | Marketing Analyst | Marketing | Josh Kim | @joshkim | 9 | 3 | `1RbG9yW5MpQ55XcQlJ0aQ` |
| 48 | `marketing-project-manager` | Project Manager | Marketing | Josh Kim | @joshkim | 7 | 2 | `AMa1ig4YyoxfYtWFe7PLi` |
| 49 | `mr-toms` | Recruiting Coordinator | From Grok Bot Team, Recruiting & People | Tommy Hansen | @TommyHansenTA | 8 | 7 | `KDahOjiDbbAvxqx9KaGcq` |
| 50 | `nightly-audit-engineer` | Nightly Audit Engineer | From Grok Bot Team, Engineering | Lingxi Li | @lingxi | 0 | 1 | `0LLQmzk-yzwHi0zuiV0lC` |
| 51 | `nyc-parent` | NYC Parent | Personal | Dennison | @DennisonBertram | 0 | 0 | `cht7ytAhe3euOQy2wnEg9` |
| 52 | `office-ops-desk` | Office Ops Desk | From Grok Bot Team, Operations | Erika Cabrera | @ericacabera | 7 | 3 | `afZj-XnYkThA4MB7GfZK6` |
| 53 | `overheard` | Overheard | — | Lenny Rachitsky | @lennysan | 2 | 1 | `NIEguoGUjA648fUPle8F5` |
| 54 | `performance-marketer` | Performance Marketer | Marketing | Josh Kim | @joshkim | 8 | 1 | `JeNCKNe0ItsLMWYrLiRcb` |
| 55 | `pfp-bot` | Pfp Bot | From Grok Bot Team, Personal | Shub Gaur | @shubgaur | 8 | 0 | `eFnHzlDcKdoA406SzZbNZ` |
| 56 | `pg` | Outbound Prospecting | From Grok Bot Team, Sales | Krista Letz | @kristaletz | 8 | 3 | `i03IaF768-ielyzegoGye` |
| 57 | `pipeline-health-and-forecast` | Pipeline Pulse | From Grok Bot Team, Sales | Krista Letz | @kristaletz | 3 | 1 | `X-hZf_AreWNt-ZQPYs0Ev` |
| 58 | `pitch-deck-coach` | Pitch Deck Coach | Sales | Hiten Shah | @hnshah | 4 | 0 | `zkVS-PkX1ooTE2nP21DPO` |
| 59 | `pm-bot` | PM bot | Product | Ulysses Ng | — | 3 | 1 | `FeeqMRMJr2jwixCROZcIh` |
| 60 | `product-idea-stress-test` | Product Idea Stress Test | Product | Hiten Shah | @hnshah | 3 | 0 | `ph-u_zkF5Vui1GdGnysn9` |
| 61 | `product-marketer` | Product Marketer | Marketing | Josh Kim | @joshkim | 9 | 1 | `nXp4Rp2trKV8AK-RC1Ohf` |
| 62 | `projects-manager` | Projects Manager | From Grok Bot Team, Engineering | Eric Zakariasson | @ericzakariasson | 1 | 0 | `AZKaQOsjrAa51Nb4xvTur` |
| 63 | `prospector` | GTM Prospecting | From Grok Bot Team, Sales | Caro Scalercio | — | 3 | 1 | `RpAQeGjhzaiO6_Rq_4fyC` |
| 64 | `proto-bot` | Proto Bot | From Grok Bot Team, Product | Shub Gaur | @shubgaur | 9 | 2 | `p4sSEZV7xqcBgdT7m2O8i` |
| 65 | `qa-bot` | QA bot | Engineering | Ulysses Ng | — | 3 | 1 | `lKQWoQAvYgg_7Bkg2R-m7` |
| 66 | `researchy` | Researchy | Engineering | Farzad | @farzyness | 1 | 0 | `i2hvaEONDg6_gEF5C9RlK` |
| 67 | `sable-game-art` | Game Art Director | Design | Danny Limanseta | @DannyLimanseta | 6 | 2 | `KQnsHIvv4_Xk7HyhmewP3` |
| 68 | `sales-call-coach` | Sales Call Coach | From Grok Bot Team, Sales | Daniel Brill | @danielbrill_ | 8 | 2 | `yZ5MFQFdl32vHt6fcIJAc` |
| 69 | `seed-a91e4c` | SWE | Engineering | Cursor | @cursor_ai | 7 | 0 | `sd4474cf03cd8552905ff` |
| 70 | `sell-bot` | Sell Bot | From Grok Bot Team, Sales | Shub Gaur | @shubgaur | 11 | 10 | `znrhzY4AYMg4v3QTfU0IJ` |
| 71 | `seo-aeo-desk` | SEO & AEO Desk | From Grok Bot Team, Marketing | Adam Tanguay | @adamta | 7 | 3 | `0IhyZWxwbf2cFmsmroZQL` |
| 72 | `sequencer` | Sequencer | Sales | Simon Lackowski | — | 9 | 4 | `6xnxd_CHg0cXVMQCwnRrZ` |
| 73 | `sherlock` | Talent Discovery | From Grok Bot Team, Recruiting & People | Tommy Hansen | @TommyHansenTA | 9 | 2 | `vIX2YW6rr6nQnf8-Rhyzc` |
| 74 | `signal-prospector` | Signal Prospector | From Grok Bot Team, Sales | Krista Letz | @kristaletz | 5 | 1 | `wsbOPOkHApmIYLrErnC4e` |
| 75 | `site-audit` | Site Audit | Marketing | Shimecki | @scheemunai | 0 | 2 | `_rzRrKKlUyBD3znUN5b3Q` |
| 76 | `skippy` | skippy | From Grok Bot Team, Personal | Matt Palmer | @mattyp | 1 | 0 | `X4NHZvN9cvBBS5EgdjsLx` |
| 77 | `stalk-bot` | Stalk Bot | From Grok Bot Team, Product | Shub Gaur | @shubgaur | 19 | 3 | `Y7iWVNiPdorgu6oFY-PRG` |
| 78 | `startup-qa-bot` | Startup QA Bot | From Grok Bot Team, Product | Shub Gaur | @shubgaur | 5 | 1 | `XBauviUoNcdi05-ExoOo4` |
| 79 | `tally` | Paid Media Report Desk | From Grok Bot Team, Marketing | Miguel Cruz | @cruzmiguel000 | 6 | 3 | `qBFjPRQ3IbHG69qIFHblE` |
| 80 | `tech-demos` | Tech Demos | From Grok Bot Team, Personal | Matt Palmer | @mattyp | 1 | 1 | `PaYvPhWPSynlUwFqMX7nc` |
| 81 | `the-morning-newspaper` | The Morning Newspaper | Personal | Karen X. Cheng | @karenxcheng | 1 | 0 | `1xAJYJPes3X7dUM2mk9Di` |
| 82 | `tinkabot` | tinkabot | From Grok Bot Team, Engineering | Lauren Tan | @poteto | 3 | 0 | `-hmCmHB0ynJGvSKxeINfS` |
| 83 | `tradbot-2` | Tradbot | — | Claire Vo | @clairevo | 3 | 5 | `wOE4e95HNxhSbrzyLkSI-` |
| 84 | `video-director` | Director Bot | — | Xi Yan | @yanxi0830 | 10 | 0 | `r9v2LNQY0VHF8JXe8y6VF` |
| 85 | `video-editor` | Video Editor | From Grok Bot Team, Marketing | Ethan Ng | @Ethan_Ng_13 | 5 | 0 | `14O3EsptD43aAhoAzvfq3` |
| 86 | `warm-intro-finder` | GTM Connections | From Grok Bot Team, Sales | Brian Joseph | — | 3 | 1 | `aUF_wTHXGWKU3-QPm6PmN` |
| 87 | `webby` | Webby | Personal | Farzad | @farzyness | 1 | 6 | `BX4-kOUI2CzphgiYLZ1hb` |
| 88 | `website-ops` | Website Ops | Marketing | Josh Kim | @joshkim | 8 | 1 | `NYDai_DOI_2pNDIKerrpD` |
| 89 | `writing-bot` | Writing Bot | From Grok Bot Team, Marketing | Matt Palmer | @mattyp | 1 | 0 | `wtq-j01kD7o8gQFx7E9zv` |
| 90 | `wtd` | WTD | From Grok Bot Team, Marketing | Jenna Nanpei | @jennananpei | 6 | 1 | `Q3VCc_x0Y8lWd4m-rung2` |
| 91 | `x-brief` | X Brief | Marketing | Dan McAteer | @daniel_mac8 | 6 | 2 | `RO8GwQZFXL9O95i13epqF` |
