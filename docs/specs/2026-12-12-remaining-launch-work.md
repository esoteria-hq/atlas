# Remaining public launch work

Status: draft · 2026-12-12

This spec tracks the remaining launch-video capabilities and UI surfaces from the 72-asset audit after shipping Slice 1 (5s Click-to-Send Undo, `Sent on your yes` receipts, dollar-sorted `Needs you` and `Ready for your yes` approval bar, and `Settings -> Skills`) and the five launch connectors (Okta, Gusto, DocuSign, X MCP, and LinkedIn Publishing).

Sidebar IA changes in `Rail.tsx` are intentionally omitted per product direction.

## 1. Campaigns and Outreach

### Engine
- Add `campaign.pause` and `campaign.resume` write RPCs with typed contracts and regenerated desktop contract types.
- Add `campaign.metrics` returning 7-day daily sent, replied, and bounce series from `campaign_events`.
- Add `campaign.domain_health` checking connected sending accounts and domains, read-only DNS TXT checks for SPF/DKIM/DMARC, Instantly warmup status when connected, and bounce rate from `campaign_bounces` and `campaign_events`.

### Desktop
- Build the `Sales / Campaigns` view with a multi-sequence campaign table (`People`, `Sent`, `Replied`, `Reply %`, inline Pause/Resume), a Deliverability and Domain Health card (health percentage, warmed inboxes, SPF/DKIM/DMARC status, bounce rate), a 7-day Sequence Reply Rate chart, and expanded Source Lists.
- Build the `Needs you: Outbound Batch` card (`Signal -> Personalized Line Diff` comparing generic template vs signal-grounded draft, `Review all N`, and `Send N drafts` over `approval.decide_all` with 5s Undo).

## 2. Work Board Dashboards

### Finance
- Overview: capital allocation donut chart, KPI cards with sparklines and sync timestamps, 30-day inflows vs outflows bar, and `Under way` workflow cards with tool-chain pills.
- `Finance / Runway`: interactive 13-week cashflow and runway chart wired to the existing cash-forecast script.
- `Finance / Audit`: side-by-side receipt vs invoice diff card (`Ramp` vs `QuickBooks`) with match indicators and `Inspect` / `Send` / `Undo`.

### Sales
- 4-stage weighted pipeline funnel (`Leads -> Qualified -> Proposal -> Closing`), deal mix donut, and 8-week pipeline velocity chart.
- `Under way` background agent cards with tool-chain pills and progress counters, plus compact deal cards with 4-segment stage progress bars.
- `Sales / Signal Drawer`: causal pill chain (`Live Account Signal -> Stage brief -> Needs you -> Sent`), drafted note preview, `Edit note`, `Send`, and `5s Undo`.

### Operations
- `Under way` parallel pipeline grid (`Ramp -> Okta -> DocuSign`, `PDF -> Legal -> Draft`) and enriched vendor cards showing idle-seat and obligation badges.
- `Operations / SaaS Audit`: KPI cards (`Contracts audited`, `Idle seats > 60d`, `Reclaimable annual spend`), horizontal vendor waste bar chart powered by Okta and Ramp, and staged reclaim row.
- `Operations / Contract Review`: auto-renew countdown card with side-by-side incoming vendor clause vs Atlas counter-draft diff, stakeholder sign-off pills, and bundled multi-action approval card.

### Marketing
- `Marketing / Calendar`: 5-day multi-channel campaign calendar strip, channel attribution donut (`LinkedIn`, `X`, `Newsletter`), and 2x2 asset preview cards.
- `Marketing / Price Watch`: competitor pricing matrix with shift alerts and automated counter-brief card.
- `Marketing / Going out`: inline `Look & Approve` drawer showing copy and visual preview side-by-side with `Edit draft` and `Approve` -> `Scheduled` + `Undo`.

## 3. Make Studio Upgrades
- `"Your look"` brand-kit extractor: enter a domain, extract palette hex codes, typeface, and light/dark lockups, and enforce them across Make outputs.
- Multi-artifact project view (`Make / <Project>`): coordinated site, interactive app, deck, and 6-slide LinkedIn PDF carousel side-by-side from one prompt.
- Hosted web publishing (`*.atlas.site` / `*.atlas.app`) behind a `Preview` + `Publish` approval gate.

## 4. Meetings, Rolodex, Routines, Capsule, and Settings Polish
- **Option + Space Capsule:** floating approval cards with `Grow` / `Save` pills, voice `"Send"`, collapsed `5s Undo` receipts, and proactive popovers over active apps.
- **Calendar and Meetings:** embedded attendee pre-call dossier (`You owe 1 thing`), live native macOS recording waveform with inline semantic milestone pins, live commitments extraction card, and floating recording pill.
- **Rolodex and Local Folders:** 2-column rich dossiers, horizontal 4-node relationship timeline, inline follow-up `Send` + `5s Undo`, and one-click `Open in Finder` for local Markdown folders.
- **Routines:** top voice-first creation bar, visual 4-step `Routine DAG` (`Weekly | Daily | On Trigger`), per-routine monthly `$ Grow / $ Save` ROI metric from `routine_money`, and staged outputs list.
- **Engineering and Settings:** worktree PR cards with circular CI test rings; `Settings -> Models` `$0 markup` / local AI polish and switch confirmation toast.
