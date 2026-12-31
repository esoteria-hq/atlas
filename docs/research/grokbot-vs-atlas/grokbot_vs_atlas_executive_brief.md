# Grok Bot vs. Atlas — Executive Brief & Top 50 ROI Scorecard

> [!IMPORTANT]
> **100% Zero-Omission Swarm Audit Complete (December 15, 2026)**
> - **Grok Bot Changelog:** All **75 releases** (`v0.17.0`–`v1.11.3`), **1,759 / 1,759** bullets extracted and verified (`351` New, `580` Improved, `820` Fixed, `8` Removed).
> - **PR #166 (`esoteria-hq/atlas-agent`):** Full REA architecture, wire schemas, **480** connector catalog + Nov–Dec additions, **244–245** tools, **35–55** cards, **69** built-in skills, **91** templates, and all **9** chronological REA updates through Dec 15 (including **Grok Bot Apps**).
> - **Atlas Live Codebase (`repo root`):** Code-verified across `atlas/`, `desktop/`, `cloud_computer/`, `skills/`, and `docs/` (**314** named integrations, **309** tools, **1,165** skills, **21/23** Approval cards, **6** Asked cards, **7** Info cards, **21** Electron main modules, **3** native OS helpers).
> - **Unified Single-Assistant Filter:** Multi-bot fleets, team-seat/X-Premium billing, avatar marketplaces, and Bot-to-Bot loops are intentionally excluded; underlying single-user value is adapted cleanly for Atlas.

---

## Deliverable Suite (Clickable Reports)

### Master Reports (14 Standardized Domains, 1-to-1 Aligned)
1. **[grokbot_vs_atlas_top50.md](./grokbot_vs_atlas_top50.md)** *(697 lines, 162 KB)* — **Start Here:** Strategic verdict, 7 Atlas unfair moats, 6 structural gaps, 14-domain Gap Matrix, 5 Deep-Dive Spotlights (Cards + 5 PR #166 bugs to avoid, Chat UX, Connectors count/list/behavior, Apps & Live Pages, Messaging/Voice/Meetings), full **Top 50 Highest-ROI Specs**, and 3-Horizon Execution Roadmap.
2. **[grokbot_complete_inventory.md](./grokbot_complete_inventory.md)** *(1,386 lines, 250 KB)* — Exhaustive Grok Bot feature, mini-improvement & PR #166 REA catalog across all 14 domains + verbatim appendices (all 480 connectors, 69 built-in skills, 91 templates, 245 tools, 367+ RPCs).
3. **[atlas_complete_inventory.md](./atlas_complete_inventory.md)** *(670 lines, 121 KB)* — Exhaustive code-verified Atlas backend, desktop, native OS, Canvas/Make, Cloud Computer, connector, card, and skill catalog across the same 14 domains.

### Verbatim Stage-1 Audit Archives (Raw Release-by-Release & Code Evidence)
- Grok Bot Changelogs (100% verbatim): [grokbot-changelog-dec.md](./reports/grokbot-changelog-dec.md) (`1.11.3`–`1.6.0`, 315 items) · [grokbot-changelog-nov.md](./reports/grokbot-changelog-nov.md) (`1.4.0`–`0.78.4`, 524 items) · [grokbot-changelog-early.md](./reports/grokbot-changelog-early.md) (`0.78.1`–`0.17.0`, 920 items)
- PR #166 REA Audits: [pr166-core-architecture.md](./reports/pr166-core-architecture.md) · [pr166-connectors-and-updates.md](./reports/pr166-connectors-and-updates.md)
- Atlas Live Code Audits: [atlas-backend-inventory.md](./reports/atlas-backend-inventory.md) · [atlas-desktop-inventory.md](./reports/atlas-desktop-inventory.md)

---

## Side-by-Side Metrics at a Glance

| Dimension | Grok Bot (Dec 15, 2026) | Atlas (Dec 15, 2026 — Live Code) |
|---|---|---|
| **Connectors (Named / Active Hosted)** | **485+** active (`405` MCP, `144` API, `141` CLI, `16` skills-only, `2` native + Teams/Instagram/OneNote/Android) | **314 named** — **only ~78 active by default on hosted** (`27` native + `50` apps − `4` finance off + `1` `granola` MCP; `213/214` Hosted MCP presets OFF on hosted, `13` apps ToS-off) |
| **Agent Tools** | **244** shipping / **245** dogfood (`93/96` permission ports) | **309** registered tools across 17 namespaces & 20 toolsets |
| **Chat Cards & Widgets** | **35+** core cards (**55** Dune transcript cards) incl. Publish, App Secrets, Shopping/Cart, Flights, Hotels/Maps, Dining, 96-showtime Events, Finance/Portfolio | **21/23** Approval cards (`CardFrame` + voice `dotlight` + undo grace + passkey), **6** Asked cards, **7** monochrome Info cards, **15+** chat widgets |
| **Built-In Skills** | **69** managed + `2,456` plugin skills + personal skills/rollback | **1,165** bundled skills + personal skill saving & weekly review |
| **App Building & Live Pages** | Full-stack **Next.js Apps** (Neon Postgres + RS256 Auth + Secrets/Publish cards + `CallApp`) & **Live Shareable Pages** (live viewer-scoped connector data + buttons) | Private offline React TSX **Canvas** (`default-src 'none'`, AST Point-at-a-part); **no public hosting, managed DB, or viewer auth** |
| **Voice, Phone & Meetings** | Full-duplex + screen-aware live voice, PSTN AI phone calls (`ManageVoiceAgent`), cloud meeting joiner (Meet/Zoom/Teams) + local STT | **Superior local stack:** 4 local GGUF STT + local Kokoro TTS + 12-app local meeting capture + CoreML Nemotron3 diarization; **no live voice, no phone calls, no cloud meeting joiner** |
| **Desktop & Mobile** | macOS + **native iOS & Android** (+ Health, Reminders, Photos, Home, Location, Android SMS) | **macOS + Windows + Linux + Web + self-hosting** (Compose Capsule, Glances, Permission Coach, Mac Route, `smolvm`); **no mobile app or PWA** |
| **Security & Proactivity Moats** | Passwordless `sudo` VM, LLM Auto-Review, periodic passes + `TS` Code Mode & saved model-free routine scripts | **Atlas leads:** hard-coded `floor.py`, `bwrap` no-sudo + `smolvm` microVMs, **19** native push triggers + **5** zero-LLM watches + Attention Budget |

---

## Top 50 Highest-ROI Features & Upgrades for Atlas (Clickable Scorecard)

Every row links directly to its full spec (Grok Bot evidence, verified Atlas state, single-assistant architecture design, and ROI rationale) in [grokbot_vs_atlas_top50.md](./grokbot_vs_atlas_top50.md).

### Tier 1 (#1–#15): 100x Game-Changers & Category Leaps

| Rank | Feature / Upgrade | Category | Atlas Status | Effort | ROI |
|---:|---|---|---|---|---:|
| **#1** | [Full-Stack App Builder, Managed Postgres, Built-In Auth & One-Click Hosting ("Atlas Apps")](./grokbot_vs_atlas_top50.md#L245) | Coding & Apps | Missing | `XL` | **10/10** |
| **#2** | [Live Shareable Interactive Canvases (Public URLs, Live Connector Data, Action/Routine Buttons, D3/Three.js & Maps)](./grokbot_vs_atlas_top50.md#L252) | Canvas & Pages | Partial — Upgrade | `L` | **10/10** |
| **#3** | [Real-Time Full-Duplex Conversational Voice Mode + Screen-Aware Live Voice](./grokbot_vs_atlas_top50.md#L259) | Voice & Audio | Missing | `L` | **10/10** |
| **#4** | [Native Mobile Companion App (iOS & Android) + Push Notifications + Mobile OS Device Bridges](./grokbot_vs_atlas_top50.md#L266) | Mobile & Sync | Missing | `XL` | **10/10** |
| **#5** | [Flip On & Productize Atlas's 214 Hosted MCP Presets + One-Click In-Chat Connector Install & Same-Turn Re-Auth](./grokbot_vs_atlas_top50.md#L275) | Connectors | Partial — Upgrade | `M` | **10/10** |
| **#6** | [Atlas Personal Email Inbox (`+tag` Routing) & Consumer Messaging Hub (Texting Atlas iMessage/RCS, Personal WhatsApp, Telegram, Discord)](./grokbot_vs_atlas_top50.md#L282) | Messaging & Channels | Missing | `L` | **9.8/10** |
| **#7** | [Native Zero-Shared-Vault 1Password Integration (`@1Password` Brokered Per-Login Fill)](./grokbot_vs_atlas_top50.md#L291) | Security & Connectors | Missing | `M` | **9.6/10** |
| **#8** | [AI Outbound & Inbound Phone Calls (Telephony, Live Transcript, Take Over, DNC & Personal Caller ID)](./grokbot_vs_atlas_top50.md#L298) | Voice & Calls | Missing | `L` | **9.5/10** |
| **#9** | [Power-User Chat Composer Overhaul (`@mentions`, `/` Commands, Inline Model/Reasoning Picker, Quote-Reply, Desktop Mic + Waveform)](./grokbot_vs_atlas_top50.md#L305) | Chat UX & Composer | Partial — Upgrade | `M` | **9.5/10** |
| **#10** | [In-Chat Shopping Cart, Rich Product Discovery & Agentic Commerce Suite (Shop Pay, Multi-Wallet Vault, Price/Restock Alerts, Subscriptions)](./grokbot_vs_atlas_top50.md#L317) | Commerce & Payments | Partial — Upgrade | `L` | **9.4/10** |
| **#11** | [Native High-ROI Missing Connectors Pack (Datadog, PagerDuty, AWS/Azure/BigQuery/Snowflake, Shopify, Instagram, Ads, OneNote, Teams, Plaid, Public LinkedIn)](./grokbot_vs_atlas_top50.md#L327) | Connectors | Missing | `L` | **9.3/10** |
| **#12** | [TypeScript Code Mode (`TS`) & Model-Free Saved Routine Scripts](./grokbot_vs_atlas_top50.md#L337) | Routines & Execution | Missing | `L` | **9.2/10** |
| **#13** | [Conversational Approvals (`"yes"` on Non-Floor Cards), Stacked/Paginated Draft Batches & Hardened Card Reliability](./grokbot_vs_atlas_top50.md#L344) | Cards & Approvals | Partial — Upgrade | `S` | **9.1/10** |
| **#14** | [Rich Interactive Travel, Dining, Maps & Events Cards (Maps, Flights Cancel/Change, Hotel Lightbox/Rebook, Live Dining, 96-Showtime Movies)](./grokbot_vs_atlas_top50.md#L351) | Commerce & Travel | Partial — Upgrade | `L` | **9.0/10** |
| **#15** | [Server-Authoritative Cross-Device Sync (Unread State, Pinned Chats/Library, Dock Badge & Smart Notification Lifecycle)](./grokbot_vs_atlas_top50.md#L362) | Desktop & Sync | Partial — Upgrade | `M` | **9.0/10** |

### Tier 2 (#16–#35): High-ROI Core UX, Connectors, Cards & Everyday Reliability

| Rank | Feature / Upgrade | Category | Atlas Status | Effort | ROI |
|---:|---|---|---|---|---:|
| **#16** | [Interactive Image Markup (Freehand Draw + Numbered Comment Pins)](./grokbot_vs_atlas_top50.md#L373) | Chat UX & Media | Missing | `M` | **8.9/10** |
| **#17** | [Chat Markdown Syntax Highlighting, Rich-Format Copy-Paste, Inline LaTeX Math & Supercharged Tables](./grokbot_vs_atlas_top50.md#L380) | Chat UX & Rendering | Partial — Upgrade | `S` | **8.8/10** |
| **#18** | [Cross-App Recent Message Recall into Main Chat (Slack, Notion, Teams, Email Delta Context w/ Secret Scrubbing)](./grokbot_vs_atlas_top50.md#L387) | Memory & Channels | Missing | `M` | **8.8/10** |
| **#19** | [Zero-Wake Dual File Storage (Server-Readable Agent Store + 250 MB Files / 1 GB Video / 10k Library Scale)](./grokbot_vs_atlas_top50.md#L394) | Files & Cloud Computer | Partial — Upgrade | `L` | **8.7/10** |
| **#20** | [Optional Cloud Meeting Joiner + Live Meeting Chat (`/atlas` Commands, Listen-Only External Default, `MeetingScreenShare`)](./grokbot_vs_atlas_top50.md#L401) | Meetings | Partial — Upgrade | `L` | **8.7/10** |
| **#21** | [Standing Proactive Check-In Instructions (`EditProactivityPreferences`) + Week-1 Guided Proactivity + "What's New"](./grokbot_vs_atlas_top50.md#L408) | Proactivity & Routines | Partial — Upgrade | `S` | **8.6/10** |
| **#22** | [Routine Resilience Pack (Pre-Flight Check, Anti-Block Exponential Backoff, Fault Isolation, 24h Auto-Pause, Self-Delete)](./grokbot_vs_atlas_top50.md#L415) | Routines | Partial — Upgrade | `M` | **8.6/10** |
| **#23** | [Tailscale Enterprise & Private-Network Upgrade (Multi-Account, Custom Servers, Split-DNS, PQ Audit, Custom Trusted CA)](./grokbot_vs_atlas_top50.md#L422) | Networking & Security | Partial — Upgrade | `M` | **8.5/10** |
| **#24** | [Connector Intelligence & Hygiene (Connector-Before-Browser Guard, MS Admin Consent Links, Policy Sync, Arg Auto-Repair, Regional DC)](./grokbot_vs_atlas_top50.md#L429) | Connectors | Partial — Upgrade | `M` | **8.5/10** |
| **#25** | [Universal MCP Apps on Web + Auto-Expanding Layout + Composer Pre-Fill (`ui/message`) + Helper-Bubbled Widgets](./grokbot_vs_atlas_top50.md#L436) | Cards & MCP | Partial — Upgrade | `M` | **8.5/10** |
| **#26** | [Cloud Computer & Browser Anti-Bot Hardening (Humanized Input, Cookie-Reset Reload, 30s Loop Breaker, Dynamic Disk, Safe Updates)](./grokbot_vs_atlas_top50.md#L443) | Cloud Computer & Browser | Partial — Upgrade | `M` | **8.4/10** |
| **#27** | [Auto-Review 2.0 Noise Reduction & Security Polish (Chunked Review, Blob Summary, `U+XXXX` Highlighting, Attribution, LRU Allow-List)](./grokbot_vs_atlas_top50.md#L450) | Permissions & Security | Partial — Upgrade | `M` | **8.4/10** |
| **#28** | [Office & Presentations Upgrade (In-Place Google Slides, Auto-Fixing `.pptx` QA + PDF, `.docx` Tracked Changes, 10k-Row Selectable SheetGrid)](./grokbot_vs_atlas_top50.md#L457) | Documents & Office | Partial — Upgrade | `M` | **8.4/10** |
| **#29** | [Mid-Turn Interruption, Priority Queuing, Resilient Offline Send Queue & Streaming Polish](./grokbot_vs_atlas_top50.md#L464) | Chat UX & Reliability | Partial — Upgrade | `M` | **8.3/10** |
| **#30** | [Import Memory from ChatGPT/Claude/Grok + Bounded Per-Turn Extractor + PCI/Secret Scrubbing Everywhere](./grokbot_vs_atlas_top50.md#L471) | Memory & Security | Partial — Upgrade | `S` | **8.3/10** |
| **#31** | [Interactive Video & Audio Generation in Make Studio (Remove `coming: true` + Subagent Media + HEIC & Speed Player)](./grokbot_vs_atlas_top50.md#L478) | Make & Media | Partial — Upgrade | `M` | **8.2/10** |
| **#32** | [Smart Browser-to-Connector Handoff, QR-Only Sign-In Extraction, Active-Tab Handback Sync & WebAuthn Multi-Account Picker](./grokbot_vs_atlas_top50.md#L485) | Browser & Auth | Partial — Upgrade | `S` | **8.2/10** |
| **#33** | [Deep Slack & Microsoft Teams Native Polish (Voice Memos, Presence, Video Watching, Etiquette, Teams File Downloads)](./grokbot_vs_atlas_top50.md#L492) | Messaging & Channels | Partial — Upgrade | `M` | **8.1/10** |
| **#34** | [Batch Inbox Cleanup Multi-Select Card, Gmail Signature Toggle, Outlook Bulk Ops & Fallback Search](./grokbot_vs_atlas_top50.md#L499) | Email & Productivity | Partial — Upgrade | `S` | **8.1/10** |
| **#35** | [Helper Progress Pings, Wall-Clock Wrap-Up Clocks, `verification_criteria` & Prompt-Cache Keepalive](./grokbot_vs_atlas_top50.md#L506) | Subagents & Long Tasks | Partial — Upgrade | `S` | **8.0/10** |

### Tier 3 (#36–#50): Differentiating Delighters, Privacy/Commerce & Power-User Multipliers

| Rank | Feature / Upgrade | Category | Atlas Status | Effort | ROI |
|---:|---|---|---|---|---:|
| **#36** | [Dune-Inspired Client Architecture & Reliability Engineering (Eliminate `useEffect` Races, Typed RPC Edges, State-Machine Tests)](./grokbot_vs_atlas_top50.md#L516) | Engineering & Reliability | Partial — Upgrade | `L` | **8.0/10** |
| **#37** | [Collaborative Human+Atlas Skill Editing (`scripts/`/`references/`/`assets/` Folders, Rollback & `RunEvaluationTask` A/B Tests)](./grokbot_vs_atlas_top50.md#L523) | Skills | Partial — Upgrade | `M` | **7.9/10** |
| **#38** | [Live Inline PR Status Chips, Hover Preview Cards (PRs/Links/X), Compact `[1]` Citations & `$TICKER` Pills](./grokbot_vs_atlas_top50.md#L530) | Cards & Rich UI | Missing | `S` | **7.9/10** |
| **#39** | [Point-and-Chat 2.0 (Accessibility-Tree Element Snapping, `⌘`-Multi-Pick, URL+Selection Capture & Hands-Free Voice)](./grokbot_vs_atlas_top50.md#L537) | Desktop & Ambient UX | Partial — Upgrade | `M` | **7.8/10** |
| **#40** | [Desktop Multi-Platform Parity (Windows Direct Compose/Files/Diarization/Menus; Linux Hotkeys/Dictate/Compose/Glances/`apt`/`dnf`)](./grokbot_vs_atlas_top50.md#L544) | Desktop Platforms | Partial — Upgrade | `L` | **7.8/10** |
| **#41** | [Multi-Account Switching & Desktop Craft Pack (Pop-Out Windows, Sidebar Resize, Layered `Esc`, `⌘↵`, `:emoji:`, `->`→`→`)](./grokbot_vs_atlas_top50.md#L551) | Desktop UX Polish | Partial — Upgrade | `S` | **7.7/10** |
| **#42** | [Automated Data Broker Opt-Out & Privacy Concierge Workflow](./grokbot_vs_atlas_top50.md#L558) | Privacy & Life Automation | Missing | `S` | **7.6/10** |
| **#43** | [Interactive Gift Concierge (`OfferGift` Recipient Picker Page, Delivery-Date Guard & Gift Row)](./grokbot_vs_atlas_top50.md#L565) | Commerce & Life | Missing | `M` | **7.5/10** |
| **#44** | [Finance & Portfolio Interactive Cards (`ReadFinance` / `ReadPortfolio`, 5-Filter Spending Charts & Exfiltration Guard)](./grokbot_vs_atlas_top50.md#L572) | Finance & Cards | Partial — Upgrade | `M` | **7.5/10** |
| **#45** | [Shareable Workflow & Routine Packs (Single-Assistant Adaptation of Bot Templates w/ Paused/Untrusted Safety)](./grokbot_vs_atlas_top50.md#L579) | Skills & Growth | Missing | `M` | **7.5/10** |
| **#46** | [Hidden Web Prompt-Injection Disclosure + Outbound File Secret Hard Block + `.git/` Write Guards](./grokbot_vs_atlas_top50.md#L586) | Security & DLP | Partial — Upgrade | `S` | **7.5/10** |
| **#47** | [Library Power Upgrade (Synced Pins, 7 Filter Tabs, Instant Search, Video/Link Hover Cards & Bulk `Download All`)](./grokbot_vs_atlas_top50.md#L593) | Library & Files | Partial — Upgrade | `S` | **7.4/10** |
| **#48** | [Multi-Language Internationalization (30+ Languages, Auto-Locale, RTL Layout, CJK Search & IME Safety)](./grokbot_vs_atlas_top50.md#L600) | Global & i18n | Missing | `L` | **7.4/10** |
| **#49** | [Self-Documentation Check Before Refusal + Inline Usage/Cost Review + Mermaid PNG Copy & Selective Card Copy](./grokbot_vs_atlas_top50.md#L607) | UX Polish & Delighters | Missing | `S` | **7.3/10** |
| **#50** | [Custom Local Mac/Desktop Stdio & Localhost MCP on Hosted Atlas (`desktopMcpOp`) + Live Auto-Restart & Diagnostics](./grokbot_vs_atlas_top50.md#L614) | Connectors & Power Users | Partial — Upgrade | `M` | **7.2/10** |
