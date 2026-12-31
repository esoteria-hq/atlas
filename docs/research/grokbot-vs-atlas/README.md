# Grok Bot vs. Atlas Research & Top 50 Roadmap Handoff

Read-only research archive comparing every Grok Bot release changelog (`v0.17.0`–`v1.11.3`, 75 releases, 1,759 items) and `esoteria-hq/atlas-agent` PR #166 (`grokbot-architecture/`) against the live Atlas codebase (`esoteria-hq/atlas`).

This directory is kept on an intentionally unmerged [Draft PR #462](https://github.com/esoteria-hq/atlas/pull/462) (`docs/grokbot-vs-atlas-research`) so any future session can pick up the remaining items in the Top 10 and Top 50 directly from the repo.

## Document Index

### Core Synthesis Reports
- [Executive Brief & Top 50 Scorecard](./grokbot_vs_atlas_executive_brief.md)
- [Top 50 Highest-ROI Specs & Gap Matrix](./grokbot_vs_atlas_top50.md)
- [Grok Bot Complete Inventory (All 14 Domains + Appendices)](./grokbot_complete_inventory.md)
- [Atlas Complete Codebase Inventory (All 14 Domains)](./atlas_complete_inventory.md)
- [Raw Grok Bot Release Changelogs (`v0.17.0`–`v1.11.3`)](./grokbot_raw_changelog.txt)

### Stage-1 Verbatim Audit Archives
- [December 2026 Changelogs (`v1.6.0`–`v1.11.3`)](./reports/grokbot-changelog-dec.md)
- [November 2026 Changelogs (`v0.78.4`–`v1.4.0`)](./reports/grokbot-changelog-nov.md)
- [Early Changelogs (`v0.17.0`–`v0.78.1`)](./reports/grokbot-changelog-early.md)
- [PR #166 Core Architecture & Wire Contracts](./reports/pr166-core-architecture.md)
- [PR #166 Connectors, Skills, Templates & Updates](./reports/pr166-connectors-and-updates.md)
- [Atlas Backend, Cloud Computer & Skills Inventory](./reports/atlas-backend-inventory.md)
- [Atlas Desktop, Web, Canvas & Native Inventory](./reports/atlas-desktop-inventory.md)

## Top 10 Roadmap Status

| Rank | Feature / Upgrade | Category | Status in Session | Branch / PR |
|---:|---|---|---|---|
| **#1** | [Full-Stack App Builder, Managed Postgres, Built-In Auth & One-Click Hosting ("Atlas Apps")](./grokbot_vs_atlas_top50.md#L245) | Coding & Apps | Remaining (`XL`, `10/10`) | Not started |
| **#2** | [Live Shareable Interactive Canvases (Public URLs, Live Connector Data, Action/Routine Buttons, D3/Three.js & Maps)](./grokbot_vs_atlas_top50.md#L252) | Canvas & Pages | Merged to `main` | [PR #465](https://github.com/esoteria-hq/atlas/pull/465) (`1bf26b28d936d20d3675a243ff4210aa07e4df71`, `feat/live-shareable-canvases`) |
| **#3** | [Real-Time Full-Duplex Conversational Voice Mode + Screen-Aware Live Voice](./grokbot_vs_atlas_top50.md#L259) | Voice & Audio | Remaining (`L`, `10/10`) | Not started |
| **#4** | [Native Mobile Companion App (iOS & Android) + Push Notifications + Mobile OS Device Bridges](./grokbot_vs_atlas_top50.md#L266) | Mobile & Sync | Remaining (`XL`, `10/10`) | Not started |
| **#5** | [Flip On & Productize Atlas's 214 Hosted MCP Presets + One-Click In-Chat Connector Install & Same-Turn Re-Auth](./grokbot_vs_atlas_top50.md#L275) | Connectors | Merged to `main` | [PR #463](https://github.com/esoteria-hq/atlas/pull/463) (`354cd52dff118685f02e68c78fe6521842990283`, `feat/hosted-mcp-connect-cards-reconnect`) |
| **#6** | [Atlas Personal Email Inbox (`+tag` Routing) & Consumer Messaging Hub](./grokbot_vs_atlas_top50.md#L282) | Messaging & Channels | Remaining (`L`, `9.8/10`) | Not started |
| **#7** | [Native Zero-Shared-Vault 1Password Integration (`@1Password` Brokered Per-Login Fill)](./grokbot_vs_atlas_top50.md#L291) | Security & Connectors | Merged to `main` | [PR #466](https://github.com/esoteria-hq/atlas/pull/466) (`10d9f9700618aa8774bb701b1e3349e4a3808c8a`, `feat/native-onepassword-brokered-fill`) |
| **#8** | [AI Outbound & Inbound Phone Calls (Telephony, Live Transcript, Take Over, DNC & Personal Caller ID)](./grokbot_vs_atlas_top50.md#L298) | Voice & Calls | Remaining (`L`, `9.5/10`) | Not started |
| **#9** | [Power-User Chat Composer Overhaul (`@mentions` & Quote-Reply)](./grokbot_vs_atlas_top50.md#L305) | Chat UX & Composer | Merged to `main` | [PR #464](https://github.com/esoteria-hq/atlas/pull/464) (`2e061b5c7510b6a5b1aabebdda6b36382f90f3f9`, `feat/composer-mentions-quote-reply`) |
| **#10** | [In-Chat Shopping Cart, Rich Product Discovery & Agentic Commerce Suite](./grokbot_vs_atlas_top50.md#L317) | Commerce & Payments | Merged to `main` | [PR #468](https://github.com/esoteria-hq/atlas/pull/468) (`4e6f7354fd61703fe998303203bf25321febd5e6`, `feat/agentic-commerce-suite`) |

## Remaining Roadmap Candidates (#11–#50)

All remaining 40 high-ROI specifications (Tier 1 `#11`–`#15`, Tier 2 `#16`–`#35`, and Tier 3 `#36`–`#50`) are documented with Grok Bot evidence, Atlas baseline state, single-assistant architecture notes, and ROI scores in [`grokbot_vs_atlas_top50.md`](./grokbot_vs_atlas_top50.md).

## How to Pick Up Next Items in Another Session

1. Pick an unstarted item from the Top 10 table above (`#1`, `#3`, `#4`, `#6`, `#8`) or Tier 1–3 (`#11`–`#50`) in [`grokbot_vs_atlas_top50.md`](./grokbot_vs_atlas_top50.md).
2. Cross-check exact Grok Bot behavior and edge-case bugs to avoid in [`grokbot_complete_inventory.md`](./grokbot_complete_inventory.md) and [`reports/`](./reports/).
3. Cross-check Atlas baseline files and hooks in [`atlas_complete_inventory.md`](./atlas_complete_inventory.md) before reading source files in `atlas/`, `desktop/`, `cloud_computer/`, or `skills/`.
