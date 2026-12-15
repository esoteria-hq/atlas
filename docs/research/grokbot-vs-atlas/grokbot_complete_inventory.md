# Complete Grok Bot Product & Technical Inventory (Master Synthesis)

**Synthesis Date:** December 15, 2026
**Sources Synthesized (100% Zero-Omission Merge of All 5 Stage-1 Reports):**
1. `grokbot-changelog-dec.md` — 8 published releases (`v1.6.0`–`v1.11.3`, incl. 4 rolled-up point releases), **315** changelog items (Dec 1–14, 2026)
2. `grokbot-changelog-nov.md` — 11 published releases (`v0.78.4`–`v1.4.0`, incl. 8 rolled-up point releases), **524** changelog items (Nov 3–30, 2026)
3. `grokbot-changelog-early.md` — 56 published releases (`v0.17.0`–`v0.78.1`, incl. 19 rolled-up point releases), **920** changelog items (Aug 12–Oct 27, 2026)
4. `pr166-core-architecture.md` — Core architecture, Dune framework (`v1.0.1`), 35+ / 55 Dune cards, 214+2 tools, 367 `GrokBotService` RPCs, 53 live Statsig configs, Oct 27–30 code-verified internals (`ce1748b` / `d0a4baa` / `656edf6`), and Oct 27 comparison deltas
5. `pr166-connectors-and-updates.md` — Complete 480-connector catalog, 69 built-in managed skills + 2,456 marketplace plugin skills, 91 marketplace bot templates, 93 changelog traces (`trace-A`..`trace-D`), Android `1.31.0` Hermes REA, and all 9 chronological REA updates (`updates-2026-11-09` through `updates-2026-12-15`, including full **Grok Bot Apps** architecture)

**Conventions:**
- **Version evolution chains:** `[v0.65.0 → v1.4.0 → v1.11.3]` cite every release where a capability was introduced, upgraded, or hardened.
- **PR #166 Evidentiary Labels:** **Code** (host/harness bundle `ce1748b`..`f8eb480`/`f0c72f8`), **App** (desktop/Android bundles `0.75.8`..`1.11.3`, Android `1.31.0`), **Seen** (wire schema, CDP/Statsig, or live probe), **Docs** (`docs.grok.com` / `docs.x.ai`), **Inferred**, **Unknown** (server-only).
- **`[MULTI-BOT/BILLING]`:** Explicitly tags items tied to Grok Bot's multi-bot fleet architecture, Team Bots/seats/org governance, or X Premium/SuperGrok/Ultra/on-demand billing model (also consolidated in Domain 14).

---

## 1. Executive Snapshot & Exact Metrics

Grok Bot (internal codename **Sand**) is built on **Cursor's shared agent engine** (`api2.cursor.sh`, `aiserver.v1.GrokBotService`; rebranded across official docs from Cursor → **Grok Build** and Anysphere/xAI → **SpaceXSI** in Dec 2026 while retaining `*.cursor.sh`, `*.cursorvm.com`, `cursor.grok_bot.*` telemetry, and `x-cursor-*` headers). Its runtime splits across three tiers (**Code / Seen**):
1. **Server (`temporal` harness):** Durable per-bot workflows (`grokBotTurnWorkflow`) running the agent loop (5,000-step cap), prompt assembly, memory service, compaction, routines scheduler, event listeners, proactivity engine, Auto Review classifier, and transcript store. The legacy in-box loop (`host-main.cjs`) is retired (`SandBoxHarnessRetiredError`, `grok_bot_temporal_harness_rollout: {mode: "live"}`).
2. **Cloud Computer ("the box"):** One dedicated Firecracker/KVM Debian 13.7 (`trixie`) microVM per user (`8 vCPU`, `15 GiB RAM`, `128 GB` dynamic disk, shared across all of that user's bots) hosting Chrome 156, per-bot `Xvfb` `1920×1200` screens (model sees `1280×800`), Cursor exec daemon (`:1337`/`:1338`), noVNC (`:6080`/`:6081`), egress tunnel (`:8790`), FUSE-mounted `/cursor/stores/`, and `officekit-ts`.
3. **Clients (Desktop Electron/Dune on macOS/Windows/Linux + Mobile iOS/Android Expo/Hermes + Web):** Thin chat, interactive card, Page/App viewer, approval, voice/dictation, Point & Chat, and local-device bridge clients (`local-exec-daemon` on desktop; native Health/Home/Reminders/Calendar/Contacts/Photos/Location/SMS bridges on mobile).

### 1.1 Headline Quantitative Inventory

| Dimension | Exact Metric / Evolution | Evidence Source |
|---|---|---|
| **Published Releases (Aug 12 – Dec 14, 2026)** | **75** published releases (`56` Aug–Oct + `11` Nov + `8` Dec) + **31** rolled-up intermediate point builds (`19 + 8 + 4`) = **106** version numbers (`v0.17.0` → `v1.11.3`; `0.23.0`, `0.42.0`, `0.43.0`, `0.47.0` skipped) | Changelog L1–L2539 |
| **Total Changelog Bullets** | **1,759** items (**351** New, **580** Improved, **820** Fixed, **8** Removed) — Dec: 315 (46/116/150/3); Nov: 524 (115/180/224/5); Early: 920 (190/284/446/0) | All 3 changelog reports |
| **Built-in & Harness Tools** | `155` (`0.75.8`) → `160` (`0.77.0`) → `172` names / `214+2` IDs (`ce1748b`, Oct 30) → `190` (Nov 9) → `198` (Nov 13) → `210` (Nov 19) → `223` (Dec 1) → `227`/`228` (Dec 3) → `239`/`244` (Dec 12) → **`244` shipping / `245` dogfood** (Dec 15, `f8eb480`/`f0c72f8`). Capability bus: **93** ports (`96` dogfood) across **284–289** mapped tools (`159` mutating, `106` read-only, `19` local_box) | PR #166 REA (`tools-all/`, `updates-2026-*`) |
| **Interactive Chat Card Types** | **35+** core message/card types (`11` `SendToUser` types/fields + `7` render-card kinds + `19` dedicated card-tool types + `12` server/harness-injected cards) → **55** Dune transcript card modules in `v1.0.1`, expanding in Nov–Dec with Travel (`hotels`, `car_rentals`), Shopping Cart, External Approval (Shop Pay/Link), Routine Buying, Suggested Routine, Events/Movies, Finance/Portfolio, Messaging Cards (iMessage/RCS), Publish Approval, and App Secrets | `CARDS.md`, `DUNE.md`, Nov–Dec REA & Changelogs |
| **Connectors Catalog** | **480** Oct 27 baseline entries (**478** public marketplace plugins [477 unique names; `Customer.io` duplicated] + **2** native backend integrations: `1Password`, `Email`). Mechanisms: **405** MCP (`361` remote, `49` local stdio, `5` both), **144** API, **141** CLI, **16** skills-only, **9** none declared, **2** native; **233** verified / **247** unverified. Post-Oct 27 additions: **Microsoft Teams** catalog, **Instagram**, **OneNote** (dogfood Dec 15), **Android SMS**, **Health Connect**, **Google Home** (unreleased), **Local Mac MCP** (`desktopMcpOp`, off); Removed: built-in Mac **Obsidian** (`v1.4.0`) | `connectors/`, PR #158 `inventory.json`, Nov–Dec REA |
| **Skills Ecosystem** | **6 layers:** (1) **56 → 69** built-in managed skills (`32+` `site-playbooks-*`); (2) **4+** server-served skills (`canvas`, `meetings`, `unblock-research`, `vault` + `app-ui-map`, `proactive-routines`, `shopping-deals`, `bot-learning`); (3) **2,456** marketplace plugin `SKILL.md` (+ **12,172** supporting files = **15,358** files; **200/bot** cap, up from 24); (4) **Uncapped** user Workflow Library (100-cap removed Nov 19) with revision rollback; (5) **Personal & Team Bot skills** with `scripts/`/`references/`/`assets/` folders & `RunEvaluationTask` A/B overlays (Dec 15); (6) **460** template skills | `skills/`, `updates-2026-11-19`, `updates-2026-12-15` |
| **Marketplace Bot Templates** | **90** public listings (`all-listings.json`) across **10** categories (`54` "From Grok Bot Team"); **91** unpacked templates (adds `video-director`), containing **460** template skills (77 bots), **148** routines (67 bots), **622** memories | `marketplace/`, `SPECIALIZATION.md` |
| **`GrokBotService` & Platform RPCs** | **367** `GrokBotService` RPCs (2,524 decoded proto messages) + **141** coordinator methods (Oct 27) + **~181** new server RPCs added by Dec 12 + **55** `AppPublishService` RPCs (Apps) + **17** skill-source/ownership RPCs (Dec 15) = **600+ RPCs** across services. Android `1.31.0` exposes **326** RPCs, **607** switches | `wire/`, `updates-2026-12-12`, `updates-2026-12-15` |
| **Client Architecture (Dune & Mobile)** | Desktop Dune (`v1.0.1` → `v1.11.3`): **16** features, **19** entrypoints, **55** transcript cards, **74** lazy `chunk-view-*.js`, **49** host extensions, **8** typed RPC edges, `wireCall` IPC bridge (**123** Cursor routes + 2 `box:` routes). Android `1.31.0`: React Native (Expo) + Hermes v98 (`49.3 MB`, 134,607 strings, 5,723 English entries) | `DUNE.md`, `updates-2026-12-12` |
| **Statsig Configs & Official Docs** | **53** live Statsig dynamic configs + **48** shipped fallbacks (Oct 27). Official docs expanded from **26** (`docs.x.ai`, Oct 27) → **52** (Nov 9) → **58** (Nov 13) → **69** (Dec 3) → **70** pages (`docs.grok.com`, Dec 15: 45 `grok-bot/*` + 25 `build/*`) | `config/`, `official-docs/`, `DOCS-DIFF.md` |
| **REA Passes & Traces** | **9** chronological REA updates (`2026-11-09`, `11-13`, `11-16`, `11-19`, `11-20`, `12-01`, `12-03`, `12-12`, `12-15`), **93** foundational desktop changelog traces (`trace-A`..`trace-D`), **81** Oct 27 comparison decisions (`38 keep`, `23 adopt`, `8 adapt`, `12 skip`) | PR #166 reports |

### 1.2 Monthly Release Cadence Ledger (All 75 Releases, `v0.17.0` → `v1.11.3`)

| Window | Releases (Rolled-Up) | New | Improved | Fixed | Removed | Total | Landmark Capabilities Shipped |
|---|---|---:|---:|---:|---:|---:|---|
| **Aug 2026** (`0.17.0`–`0.33.0`) | 13 (0) | 36 | 26 | 30 | 0 | **92** | Event triggers (Linear/Teams/Sentry/PagerDuty), webhooks, local computer perms, Stripe Link payments, Enterprise network policy, Action Recording, multi-select questions, 20+ languages, HTML preview, Cloud Agent Open-in-Cursor, >50 Bots |
| **Sep 2026** (`0.34.0`–`0.65.0`) | 32 (0) | 64 | 72 | 118 | 0 | **254** | Team Bots (`0.61.0`), Slack integration (`0.61.0`), 1Password (`0.53.0`), Route traffic through desktop (`0.50.0`), Email & Slack drafts (`0.45.0`), Audit Logs (`0.40.0`), Auto-review rules (`0.45.0`), Secure Form (`0.64.0`), Library tab (`0.62.0`), Cloud Projects (`0.57.0`), 10k-row spreadsheets (`0.56.0`), HEIC (`0.54.0`), Voice memos (`0.57.0`), Team Bot voice (`0.65.0`), Smart desktop-active push suppression (`0.65.0`), 33+ languages |
| **Oct 2026** (`0.66.0`–`0.78.1`) | 11 (19) | 90 | 186 | 298 | 0 | **574** | Primary Bot proactivity (`0.66.0`), `1920×1200` VM screen (`0.68.1`), Bot Email + `+tag` (`0.70.2`/`0.71.2`), Pages (`0.70.2`/`0.75.2`), In-chat MCP App cards (`0.70.2`), 250MB/1GB attachments & 200 plugin skills (`0.71.2`), Full Card redesign + Video gen + Shop Pay + X Money (`0.75.2`), Vault (`0.75.5`), Zero-shared-vault 1Password + AI Memory Import + Private CA (`0.77.0`), Shopping cards + Order/Shipment cards + Subscription templates + Human-like typing (`0.78.1`) |
| **Nov 2026** (`0.78.4`–`1.4.0`) | 11 (8) | 115 | 180 | 224 | 5 | **524** | Subscription refunds & Cloud Agent chat threads (`0.78.4`), Scheduled reorders & Tailscale plugin (`0.78.5`), Gift intake, US airline booking, prompt-injection alerts, Library filters, adaptive 3-mode sidebar (`0.79.2`), Meetings (Meet/Zoom/Teams) & Teams channels & Review learnings (`1.0.1`), Image Markup & Grok Imagine (`1.0.3`), Gift Concierge, X drafts, 4-bucket memory, meeting controls (`1.1.0`), Flight redesign, Hotel maps, Tasks Closed/tags (`1.2.0`), Per-tool 4-tier permissions (`1.2.3`), Slack overhaul, restock alerts, org controls (`1.3.0`), 10 instant event triggers, autonomous buying routines, Data broker opt-out, Claudia voice, stacked approvals (`1.4.0`) |
| **Dec 2026** (`1.6.0`–`1.11.3`) | 8 (4) | 46 | 116 | 150 | 3 | **315** | Gmail trigger fallback & voice-to-chat delivery (`1.6.0`), Live-data/per-viewer Pages + Page buttons + D3/three.js + Routine Dialog + saved-login autofill in routines (`1.7.0`), In-chat Shopping Cart + Trusted CA + universal connector app cards + 20-msg Bot-to-Bot cap (`1.9.0`), Hidden Bots drag + animated avatars + DNC + Team Bot ownership transfer + org-locked Private Inference (`1.10.0`), Settings redesign + standing check-in rules + helper progress pings + Slack video + live dining availability (`1.10.2`), Point & Chat + Pages maps + conversational auto-approve + Google Slides in-place/styling + WebAuthn account picker + 10k-file Library (`1.11.1`), Say `"yes"` to approve + Outlook/Greenhouse attachments + screen-aware voice + repo auto-resume (`1.11.2`), **Grok Bot Apps** + Outlook mail routines + OneNote + personal Bot skills + shared meeting tile + `/bot` commands + connected-app recall (`1.11.3`) |
| **TOTAL** | **75 (31)** | **351** | **580** | **820** | **8** | **1,759** | Plus Dec 15 dogfood (`f0c72f8`): `MeetingScreenShare`, `OneNote` 11 REST tools, referral credits |

### 1.3 Key Architectural Corrections (Oct 27 → Dec 15, 2026)
Critical areas where code-level REA (`ce1748b` → `f8eb480`) overturned Oct 27 assumptions:
- **Proactivity:** Not a once-in-4-days check without Gmail/Calendar — by Nov 9+, server-run periodic checks actively read Gmail, Calendar, Drive, Origin, Pages, memory, and sibling bots several times/day, spawn up to 3 parallel read-only researchers (Nov 16), triage into `Act | Ask | Send | Discard`, honor standing user check-in preferences (`v1.10.2`), and run hourly working-hour check-ins during Week 1 (`v1.11.3`).
- **Compaction & Continuation:** Triggers at `min(window - 10K, 90%, earlyCompactionThreshold)` + **idle compaction** (preserving last 5 delivered user messages verbatim), *not* 70%; no general "keep-going" continuation loop in `grok-bot-harness` (only gated `finalSendAfterProgress` + `5,000` step cap + 5-tier loop/flood detector).
- **Approvals:** Owner-started turns `"park"` indefinitely; unattended wakes expire at **30 min** (`SAND_AUTO_REVIEW_APPROVAL_TTL_MS`, raised from 10 min `[v0.77.0]`; 10 min is the Mac local-tool ask TTL). SHA-256 call fingerprints and pre-click screen-change verification (`page changed after review`) are enforced in code.
- **Dual Storage & Zero-Wake Media:** `/cursor/stores/` FUSE Agent Store lets the server read/write Pages, attachments, owner files, Cloud Agent outputs, and stream large videos (`v1.11.2`) without waking the Box VM.
- **Apps & Pages:** Pages now support live viewer-scoped connector reads, routine/action buttons, D3/three.js/street maps, and inline batch commenting (`v1.7.0 → v1.11.1`); full-stack hosted web **Apps** launched Dec 14–15 (`v1.11.3`) via Grok Build Cloud Agents + Next.js 16.2 + Postgres + RS256 proxy identity.

---

## 2. Cards & Rich Interactive UI

Grok Bot treats structured interactive cards as first-class conversational primitives. Across desktop (`v1.0.1` Dune architecture: **55** `<feature>/cards/<kind>/<type>/card.ts` + `view.tsx` modules), mobile, and messaging surfaces, all cards underwent a unified visual overhaul in `[v0.75.2]` (plus new text/code typeface and file icons `[v0.77.0]`, full-row card placement preserving adjacent message actions `[v1.7.0]`, and selective content-text copyability while locking chrome labels `[v1.10.0]`).

### 2.1 Wire Representation, Creation Paths & Render Degradation (**Code / App**)
- **No per-card protobuf:** Every card is plain JSON `{ type: "<card type>", ...payload }` inside a transcript entry `{ kind: "send-message", id, message, timestampMs, ... }` serialized as UTF-8 bytes in `GrokBotTranscriptEntry.body` and validated by zod (`send-message-schema.ts`).
- **9 Transcript Entry Kinds (`SAND_TRANSCRIPT_ENTRY_KINDS`):** `message`, `tool-call`, `send-message`, `user-attachment`, `notice`, `event`, `feedback`, `voice-call`, `mcp-app`.
- **Model-Facing Flattening:** The model never sees raw card UI; `encodeSendMessage` flattens each card to a 1-line summary (e.g., `prompt — label / label`). Historical card reads preserve richer detail about which option the user picked `[v1.6.0]`. *(Known gap: on history rebuild, draft cards replay text only without `sent`/`discarded` state at `host:780500`.)*
- **Dual Encoding for Graceful Degradation:** Render cards embed Markdown fallback lines inside `content` starting at offset `cards.start` (verifying `"- "` prefix), so older clients, Slack, and the model read plain Markdown while desktop/mobile split at `start` and mount React components.
- **Widget Polymorphism:** Order checkout (`widget.order`), Auto Review rule changes (`widget.ruleChange`), and spend guards (`widget.copyKind`) are all `type: "widget"` with extra payload fields so older clients fall back to button questions.
- **Sidebar Natural-Language Previews:** Chat list sidebar renders permission, check-in, X Money, and Shop Pay cards in human-readable text `[v1.11.2]`.

### 2.2 Complete Inventory of Every Card Type (3 Creation Paths + Nov–Dec Additions)

#### Path A: `SendToUser` Message Types & Fields (Model writes JSON; `SendQuestion` & split commerce tools added Nov–Dec)
1. **Question Cards (`widget` / `SendQuestion` `[Dec 12]`):**
   - Single-select (`Something else` free-text `[v0.78.1]`), multi-select with `Submit` `[v0.25.0]`, and stepped multi-question wizard (`2–8` steps, `Back`/`Next`/`Skip`/`Done`, `Your own answer` fallback) `[v0.77.0]`.
   - `1–6` options (`default`/`primary`/`danger`; `tighterQuestionWidgets` caps 2–3), `multiSelect`, `allowCustom`, `dismissOnMoveOn`, `reply_to`, `task_id`. Ends turn.
   - Anti-duplication rule forbids repeating options in prose `[v0.71.2]`; typing a follow-up leaves an open question unanswered rather than auto-answering `[v0.75.2]`; IME-safe Enter handling `[v0.78.1]`; answered state persists reliably `[v0.77.0]`.
   - **Batch Inbox-Cleanup Card:** Multi-select checklist card bundling all suggested senders in one card `[v1.10.0]`.
2. **Secret Request (`secret-request`):** Masked API token/key/password written write-only to host credential store (`label` ≤120, `description` ≤400, `name` env var ≤128); team bots restrict to owner/manager DM. Superseded for multi-field logins/checkouts by Secure Forms `[v0.71.2]` and for Apps by `app-secrets-request` `[v1.11.3]`.
3. **Saved-Login Fill (`credential-request`, `browser-login`):** Fills a saved login found via `ListCredentials`; shows `purpose`; expires **5 min** after asking; ends turn.
4. **1Password Logins (`credential-request`, `brokered-login`):** Requests 1–5 logins via `RequestOnePasswordLogins` (`goal` ≤140, `reason` ≤100); `Review in 1Password`, Granted/Denied, **10-min** brokered zero-shared-vault access `[v0.77.0]`.
5. **Cloud Agent Card (`cursor-agent`) → Replaced by Named Links:** Opened Cursor Cloud Agent (`bcId`) `[v0.78.4]`; replaced by compact named links in `[v1.10.0]` while Coding run rows stay clickable `[v1.11.1]` and Cloud Agent exchanges render inline `[v0.78.4]`.
6. **Link Cards (`links` on `text`):** `2–10` clickable cards with image, price, note (≤160 chars), site favicons `[v0.64.0]`, charset-aware page title decoding `[v1.6.0]`, private Notion/GitHub/Slack title unfurling via connected accounts `[v0.57.0]`, and hover link preview cards closing on scroll/click-outside `[v1.2.0]`.
7. **Render Cards (`cards: [id,…]`):** Tool-generated rich cards referenced by 5-char `0-9A-Z` ID (max **5** IDs/send; 1-turn ID lifetime, flights **12 turns**; **refused** via `RENDER_CARDS_RESTATED_ERROR` if prose restates lines/links/3+ names). Cannot combine with `images`, `links`, or `voice_memo`.
8. **Product / Shopping Cards (`shopping` / `SendShoppingProducts` `[Nov 13]`):**
   - Swipeable photos, rating, price, store, up to 2 badges (`Top rated`), 3–4 items in horizontal carousel, max 20 products / 30 variants / 5 offers / 2–4×8 compare table `[v0.78.1]`.
   - Nov–Dec upgrades: Deal strikethrough price + flame pill for terms `[v1.4.0]`, percent-off badges `[v1.1.0]`, "about" paragraph + highlights/reasons + `Reviews` section `[v1.2.0 → v1.10.2]`, `Previous`/`Next product` stepping `[v1.1.0]`, multi-seller `Where to buy` & third-party `Sold by` `[v1.3.0 → v1.7.0]`, **Similar** + deduplicated **Pairs well with** rows with async hydration & multilingual regulated-item filtering `[v1.11.3]`, in-stock prioritization & `Notify me` restock alerts `[v0.78.1 → v1.1.0 → v1.3.0 → v1.10.0]`, **Add to cart** `[v1.9.0]`, non-symbol currencies (`kr`, `CHF`) `[v1.9.0]`, favicon photo filtering & preloaded lightbox `[v1.2.0 → v1.7.0 → v1.9.0]`, helper-populated cards `[v1.4.0]`, selectable text without launching store `[v1.3.0]`, mobile single-product `Buy now` `[v1.3.0]`. *(Removed: follow-up buttons under shopping cards `[v1.3.0]`.)*
9. **Order & Payment Cards (`type:"widget"` + `order` / `SendOrderUpdate` `[Nov 13]`):**
   - Harness writes `Pay {total}` (primary) + `Cancel` + `Pay with` picker (`vault_card`, `x_money`, `stripe_link` USD, `shop_pay`, unsaved card entry `[v1.4.0]`) `[v0.33.0 → v0.75.2 → v0.78.1]`.
   - Multi-payment single-tap `Pay` `[v1.1.0]`, omits `Ship to` on digital items `[v0.78.1]`, `Gift` row with recipient/message/receipt/on-time status `[v1.1.0]`, deep-links to ordered variants `[v1.3.0]`, intermediate `Order submitted` state `[v0.78.5]`, `Check price again` on expired cards `[v1.0.1 → v1.10.0]`, **24-hour** Pay validity `[v1.11.1]`, full title wrapping `[v1.11.1]`, replacement order cards gated on prior payment verification `[v1.10.2 → v1.11.3]`, thread-scoped routing `[v1.2.0]`.
10. **Purchase Result / Receipt (`purchase`):** `placed | failed | unconfirmed`; failed receipts surface concise store/bank decline reason and explicitly confirm no charge was made `[v0.34.0 → v1.9.0]`.
11. **Shipment Card (`shipment`):** `placed | in_transit | arriving_today | delivered | delayed | cancelled` (1–20 items), `Track package` / `Track on {carrier}` `[v0.78.1 → v1.11.3]`, auto-folds superseded shipment cards to `Updated` `[v1.1.0]`, delivers ongoing updates even on repeated tracking URLs `[v1.9.0]`, connected-store delivery cards `[v1.0.3]`.

#### Path A-bis: Render-Card Kinds (`RENDER_CARD_KIND_GATES` + Nov–Dec Travel/Events/Finance Cards)
| Card Kind | Producing Tool(s) | Interactive Controls, Limits & Version Evolution |
|---|---|---|
| `places` | `PlacesSearch`, `PlacesCard` `[Dec 3/12]` | Interactive draggable/zoomable map (`Search this area` — silent server lookup), up to 20 places (10 via `PlacesCard`, 4 cards/turn) × 10 photos (Google/Yelp), enriched via `prepareWhenShown`, single-click row opening place page, grouped Call/Website/Directions, map link, `Copy address`, expandable weekly `Hours`, broader categories (`Lodging`) `[ce1748b → v1.1.0 → v1.2.0 → v1.7.0 → v1.9.0]` |
| `dining` / **Booked card** | `RestaurantSearch`, `ReserveTable`, `JoinWaitlist`, `SendReservation` `[Dec 1]` | One button per time slot (`Reserve {time} at {name}`), `Join waitlist`, `View/Finish on Yelp`; ≤10 restaurants × 8 times, party ≤20; confirmation-gated **Booked card** surviving manual browser sign-in handback `[ce1748b → v1.10.2 → v1.11.1]` |
| `weather` | `WeatherForecast` | Now/Hourly/Daily, °F/°C toggle, ≤16 days / 384 hours, Apple Weather attribution gate, refuses prose with >2 temps/high-low pair; new icons `[v1.4.0]`, instant day switch, hourly rain chance hover & chart, single-line daily rainfall `[ce1748b → v1.6.0 → v1.9.0]` |
| `flights` & `flight_detail` | `FlightSearch`, `FlightDetails`, `FlightBook`, `FlightCancel`, `FlightChange` | Selectable rows with `Full details`, `Book`, expandable baggage/change/refund rules (`No change fee`), fare comparison annotations, step-by-step progress, `Refresh prices`, `More flights` without scroll jump, `Search the other airports`, `Book again`, `Check price again`, localized currency, 20 offers (5 shown), 4 journeys × 6 segments, 9 passengers, 48 return pairs (gated); **Flight Cancel / Pre-ticket Cancel / Voidable Refund cards** & receipt with up to 9 airline credit codes `[ce1748b → v1.2.0 → v1.3.0 → v1.9.0 → v1.10.0 → v1.11.1]`. *(Removed `Best`/`Cheapest`/`Fastest` & comparison pills `[v1.3.0]`; `flight_travelers` gated off.)* |
| `hotels` & `hotel_detail` | `HotelSearch`, `HotelDetails` `[Nov 9]` | Interactive draggable/zoomable Location map + sidebar list, full-size photo lightbox (counter/thumbnails/prev-next), stay-total + local-currency nightly estimates, `/5` rating + review count, `Website`, `Copy address`, selectable room tiles, **3-hotel inline compare with prices**, reply-aligned ordering `[v1.2.0 → v1.3.0 → v1.4.0 → v1.7.0]`. *(Removed bottom `Book` & `Refresh prices` under detail card `[v1.3.0]`.)* |
| `car_rentals` / `_detail` / `_locations` | `CarRentalSearch`, `CarRentalDetails` `[Nov 9]` | Selectable vehicle/location cards, **3-rental-car inline compare with prices**, auto-refresh stale quotes `[v1.2.0 → v1.4.0 → v1.7.0]` |
| **Events / Movies / Tickets** | `SendEvents`, `SendTicket`, `ReportEventListings` `[Dec 1–12]` | Movie cards auto-fill synopsis, cast, director, runtime, rating, banner; venue event cards list up to **96 start times** with `Show all` (>8/day) `[v1.4.0 → v1.11.3]` |
| `x` (Profile / Post / Draft) | X connector (`api.x.com` MCP) | Profile, post (≤5, clickable), `who_to_follow` (≤10), interactive **X & X Chat Draft cards** (`Post`/`Reply`/`Send`/`Discard`/`Copy draft` → `Posted`/`Replied`/`Sent`), 2 side-by-side or 3+ horizontal carousel, hover `@mention`/`x.com` profile cards with `Follow`/bio/followers, rate-limit card `[v1.1.0 → v1.3.0 → v1.4.0]` |
| **Finance / Portfolio** | `ReadFinance`, `ReadPortfolio` `[Nov 19–Dec 1]` | Transaction & spending cards supporting up to **5 simultaneous category filters** `[v1.11.1]`, portfolio stage cards (`Robinhood`, `Coinbase`, `Alpaca`, `Finance`) |

#### Path B: Dedicated Card-Only Tools (Model calls tool; harness builds JSON)
1. **Batched / Single Draft Cards (`DraftExternalMessage`):**
   - `email-draft` (Gmail `[v0.45.0]`, Outlook `[v0.60.0]`, Bot email `[v0.70.2]`): Editable From (verified send-as `[v0.68.0]`), To, Cc, **Bcc** `[v1.3.0]`, Subject, rich-text Body `[v0.68.1]`, inline-logo Gmail signature + `Remove signature` `[v0.68.0 → v1.3.0]`, `In reply to` thread deep-links & `See more` nested quotes `[v1.4.0 → v1.11.1]`, attachment file list flagging unsent/modified/oversized/unscanned + auto-replacing card when attached file changes `[v0.71.2 → v0.79.2 → v1.10.2]`, **Send** / **Discard** / **Save** `[v0.78.1]` / **Allow recipient** (`proposedRule`) / **Disable drafts for Bot** `[v0.64.0 → v1.6.0]`.
   - `slack-draft`: True-to-Slack styling `[v1.4.0]`, Workspace/Thread/Notifies/Preview/Edit, resolved `To` name, link URLs preserved on copy `[v1.11.1]`, warns if channel unconfirmed `[v0.77.0]`, suppressed on Slack Connect `[v1.3.0]`.
   - `meeting-chat-draft`: `Send as {botName}`, `Always send for this meeting`, Posted/Discarded.
   - `imessage-draft` / Android SMS draft: `Send`/`Discard` + Mac confirmation.
   - **Batched pagination:** Multiple email/Slack/meeting drafts paginate in one card with `Back`, `Discard`, and `Send` menu `[v1.1.0]`.
2. **Secure Forms (`user-form` via `RequestUserForm`):** Dedicated window/card with site logo `[v0.64.0 → v1.4.0]`, semantic credential-type heading (`Payment card`, not merchant `[v1.6.0]`), 1–8 fields (`text`/`email`/`tel`/`password`/`otp`/`number`/`date`/`select`≤20/`textarea`/`checkbox`), prefilled editable Vault fields `[v0.71.2]`, address street autocomplete + ZIP→city/state `[v0.77.0]`, auto-slash card expiry (`1227` → `12 / 27`) `[v1.7.0]`, streamlined OTP-only form `[v0.78.1]`, preflighted against live DOM refs (`RemapUserFormTargets`) & open-tab origin verification `[v1.2.0]`, write-only box browser fill (incl. cross-origin iframes `[v0.71.2]`), **Submit** / **Cancel** / **Save to Vault** / escalate to screen.
3. **Live Call Question (`user-form` `phoneCallQuestion` via `PresentCallQuestion`):** Countdown (`Respond in {remaining}`), `Send` / `Skip`; plus editable `Send this to your call?` card `[v0.79.2]`.
4. **Calendar Invite (`calendar-event` via `DraftCalendarInvite`):** Surrounding `dayEvents[]`, 1–50 guests, ≤10 rooms, `Send` / `Edit`.
5. **Virtual Card / External Wallet Approval (`virtual-card-approval` via `RequestVirtualCard`):** One-time Stripe Link card (≤$5,000 USD, ≤20 line items), `Pay {amount}` / `Pay another way` / `Deny`, gated 5-min passkey challenge; **External Approval Card** (`Approve in Shop` / `Confirm in Link`) `[v1.3.0 → v1.10.2]`.
6. **Auto Review Rule Change (`widget` + `ruleChange` via `ProposeRuleChange`):** Plain-sentence Add/Update/Remove rule (≤1,000 chars, max 20/list; eviction card when full); owner typed turn only `[v0.75.8 → v0.78.1]`.
7. **Routine Buying & Suggested Routine Cards (`OfferAutomationPurchase` `[Dec 1]`):** `Let this routine buy` card (`Buy then` CTA `[v1.7.0]`, max price up to $3,000, saved card switcher, `Allow`/`Stop`/`Renew purchase permission`) `[v1.4.0]`; **Suggested Routine Card** with safety badges (`cant_undo`, `security_settings`, `shares_data`, `sends_or_spends`) `[v1.3.0]`.
8. **Setup, Connection & Handoff Cards:** `scm-connect` (`RequestScmConnect` — GitHub/GitLab/Bitbucket/Azure DevOps) `[v0.49.0]`, `listener-connect`, `onepassword-connect` (`RequestOnePasswordConnect`), `appearance-picker` (`OfferAppearancePicker`), `email-offer` (`OfferEmailAddress`), `team-access` (`OfferTeamAccess`), `slack-connect` (`OfferSlackConnect`), `bot-template-share` (`CreateBotShareJson`), `notifications-enable`, `phone-call` (`place_phone_call` — live transcript, smart sticky auto-scroll, confirmed `End call`/`Take over`, `Retry recording`, `Call again`, `Copy conversation ID`) `[v0.79.3 → v1.2.0 → v1.9.0 → v1.10.0]`, `CallerId` verify/remove card `[v1.4.0]`, `OfferMessagingSetup` `[Dec 12]`, `OfferGift` `[Dec 12]`, `mobile-tool-permission`, and **Box hand-off** (`request_box_help` — `Take over` noVNC, `I'm done`/`Skip`, 24h expiry `[v0.79.3]`).

#### Path C: Server / Harness-Injected Cards (Model never chooses them)
1. **`auto-review-approval`:** Plain-English 1-sentence **Review an action** card with Bot name, app logo, target **website** `[v1.9.0]`, source chips (`terminal`/`laptop`/`plug`/`shield-check`), risk badges (`cant_undo`, `security_settings`, `shares_data`), full command + invisible Unicode `U+XXXX` pills `[v1.2.0]`, binary file metadata preview (path/size/MIME) `[v1.9.0]`, rule attribution (`Paused by your Ask first rule`, `Edit rule`) `[v0.67.0 → v0.79.2]`, **Stacked batch approve-all cards** `[v1.4.0]`, buttons **Allow once** (strict one-shot) / **Always allow** / **Deny** (plus **Always allow this in the future** on expired cards `[v0.59.0]`).
2. **`meeting-join-consent`:** Meeting participant notice (`Acknowledge` / `Reject`).
3. **`connector` / `connectors` / `connector-grant`:** OAuth sign-in, single-active connect card (older ones show `Canceled` `[v1.1.0]`), re-auth (max 1/day, auto-clears on sign-in `[v1.10.2]`), pre-OAuth data-center picker `[v1.2.0]`, Tailscale connect & pending-device card `[v0.78.5 → v1.10.2]`, Google QR verification card `[v1.2.0]`, Gopuff Add card `[v0.79.2]`, org-blocked admin details + Microsoft admin consent link `[v1.11.2]`, helper/background-task missing/signed-out connect cards `[v1.2.3 → v1.3.0]`, Team Bot `connector-grant` (`Allow once`, `Always allow`, `Skip`, Slack-scoped `[v0.78.4]`).
4. **`local-tool-permission`:** Mac/PC execution permission (`Allow`, `Always allow`, `Don't allow`, `Never`) with friendly Mac name `[v1.2.3]`.
5. **`cookie-origin-approval`:** Copy Chrome cookies into box (`Allow once`, `Always allow`, `Deny`, `View the sites`).
6. **`publish-approval` & `app-secrets-request` (`[v1.11.3]`):** Publish Cloud Agent web app (`Publish {slug}?`) and collect runtime secrets + display auto-generated password for protected public apps (`Save` / `Tell the agent`).
7. **Interactive MCP App Cards (`mcp-app`):** Sandboxed iframe cards (`ui://` & OpenAI Apps SDK) rendered full-width/full-height auto-expanding for **any** connector providing one (allowlist removed `[v1.9.0]`; previously Figma/Notion/Canva `[v0.70.2]` / `setup.shopify.com`), persisted per turn, helper-drawn widgets bubble to parent chat `[v1.3.0]`, multi-monitor & trailing-slash safe `[v1.7.0]`.
8. **Cloud Agent Question Card `[v1.11.3]`, Knowledge Card `[v1.11.2]`, Check-in Card `[v1.11.2]`, Helper App Lookup Card `[v1.11.1]`, Error/Quota Cards `[v0.58.0 → v0.71.2]`, Spend Guard (`automation_spend_guard_nudge|paused`), Consolidated Dismissible Notice Card `[v1.10.0]`, `visualization` (gated off), Skill Diff Card (`grok_bot_skill_diff_cards`, off), Legacy `permission-request`.**
9. **Messaging Cards (iMessage / RCS — `GrokBotMessagingCard` `[Nov 9]`):** 8 subtypes across `APPROVAL`, `CHOICE`, `FORM`, `PAGE`, `PAYMENT`, answerable via iMessage app extension or plain-text reply.

#### Inline Rich Segments, Tables, Chips & Viewers
- **Chat Tables:** Decimal-aligned numeric columns, header sublines, summary rows, footnotes `[v0.75.2]`, copy-for-Slack / copy-as-markdown, full-screen zoom viewer `[v0.77.0]`, horizontal scroll + hover arrows `[v0.60.0 → v0.77.0]`, margin expansion `[v1.0.1]`, divider-less Markdown table recovery `[v1.3.0]`.
- **Inline Chips:** Citation chips `[1](url)` & `$TICKER` pills `[v0.75.2]`, PR chips/hover cards with live open/draft/merged/closed status on desktop & mobile `[v0.34.0 → v0.68.0 → v0.78.1 → v1.10.0]`, `@Bot` chips (with per-Bot avatar/color `[v1.3.0]`, nested inside bold/italic `[v1.7.0]`), clickable `@skill-name` links `[v1.2.0]`, clickable Bot VM file paths `[v0.49.0]`.
- **Diagrams & Previews:** Mermaid/diagram PNG download & right-click `Copy Image` `[v0.25.0 → v1.2.0]`; offline-sandboxed HTML preview + Source tab `[v0.31.0 → v1.2.0]`; 10,000-row progressive spreadsheet viewer with cell/range copy & flush toolbar sheet tabs `[v0.56.0 → v1.2.0 → v1.6.0]`; interactive PDF links `[v1.3.0]`; STL 3D preview (`sand_desktop_stl_preview`, live Dec 15).

### 2.3 Interactive Card Mechanics, Wait Modes, TTLs & Known Reliability Gaps (**Code**)
- **Two Wait Modes:**
  1. *Turn ends → answer starts a new turn:* Question widgets (visible user msg `[Answering your question <id>: "…"]\n<value>`, Temporal signal `widget:<entry_id>`), secret requests, Secure Forms, saved-login fills, virtual cards, box hand-offs (`handoff-resume`), draft sends (`draft-send:<entry_id>`). Hidden click wakes receive `HIDDEN_WAKE_SEND_TO_USER_REMINDER` forcing a real `SendToUser`.
  2. *Tool call parks in place:* Auto Review approvals, connector grants, local tool permissions, Mac Messages grants (`controller.requestApproval()` suspends tool timeout; RPC signals `grokBotTurnWorkflow` with `RESUME_TURN_ACTION`).
- **One Card at a Time & Epoch Cancellation:** Only one open card/question per turn (`one-open-question.ts`); while approval waits, no other side effect starts. Any new user message bumps `beginUserMessageEpoch()` and retires pending approvals as `interrupted`. Stale/dismissed cards cannot resume later turns `[v1.11.3]`.
- **Silent Dismissals:** Dismissing a widget or discarding a draft never wakes the bot; next turn prepends a one-time hidden note (`buildUnansweredQuestionsNote`, discarded draft note, or `wakeOutcomeUnseen`).
- **Exactly-Once Draft Sending (`host:751788–752060`):** State machine `editable → sending → sent | draft-created | unconfirmed | (rollback to editable)` or `editable → discarded`; atomic durable `markSending` stamp + monotonic `updated_seq` prevents double-click/cross-device race `[v1.2.3]`; Gmail stages `create_draft → get_draft` sender match → `send_message`; 60s timeout or restart (`sweepStrandedDraftSends`) transitions to terminal `unconfirmed` (never auto-retried).
- **Exact Expiry TTLs (Code):** Owner-started Auto Review = **`park` (no timeout)**; unattended Auto Review = **30 min** (`SAND_AUTO_REVIEW_APPROVAL_TTL_MS`); Mac local-tool ask = **10 min** (`SAND_LOCAL_TOOL_ASK_TTL_MS`, approved grant max age **60 min**); Queued bulk approval / Virtual card / Order Pay button / Box handoff = **24 hours**; 1Password = **10 min**; Browser-login fill & Passkey = **5 min**; Shopping cart = **14 days**; Verified Caller ID = **30 days**. <!-- allow-word: glossary -->
- **Surface Restrictions:** Routines/subagents can only surface approval, Mac permission, connector-grant, and connect cards (`isAutomationParentCard`). Outside channels (Slack/Teams) strip most cards to Markdown/links; **20 card kinds** (approvals, drafts, secrets, payments, consent) are dropped in group rooms.
- **Documented Reliability Gaps (`CARD-STATES-AND-RELIABILITY.md`):** (1) `unconfirmed` sends never reconcile against Sent mail/Slack; (2) no connector idempotency keys; (3) typing `"send it"` in chat can trigger direct connector send without marking the draft card `sent` (note: typing `"yes"` for a single open *approval* card was properly wired in `[v1.11.2]`); (4) redrafting leaves prior draft card sendable (no `superseded` state, though attached-file modification replaces the draft card `[v1.10.2]`); (5) external send check fails open after 2s timeout; Outlook lacks Gmail's sender read-back check; host restarts expire pending box approvals.

---

## 3. Chat UX, Composer, Threading & Conversational Behavior

### 3.1 `SendToUser` Private-Scratch-Space Architecture & Latency (**Code / Seen**)
- **Strict Output Separation (`SEND-TO-USER.md`):** Plain assistant text is *private scratch space* and is never shown to users. `SendToUser` is the sole user-visible channel (with `SendQuestion`, `SendShoppingProducts`, `SendOrderUpdate` split out in Nov–Dec). The chat transcript holds only user-facing entries (no raw tool-call logs, zero sequence gaps). Silence (ending a turn with no `SendToUser`) is a first-class move, suppressing silent no-op turns `[v1.0.1]`.
- **Reply-First Latency & Status Phrase Pools:** Measured `thinking` in `1–3 s` → 1-line `SetStatus` (or client activity verb→phrase pools held ≥800 ms, localized to user's language in-app & Slack `[v0.67.0 → v0.77.0]`; immediate specific phrases like *"Digging around"*, *"Thinking it through"*, *"Working on your computer"* vs. delayed generic *"Working on it"* `[v0.70.2 → v0.78.1]`; greetings show *"is on it"* `[v0.78.1 → v0.78.4]`; phase-accurate *"sending"*/*"paying"* only during actual execution `[v1.10.2]`; silent work shows only animated Bot avatar `[v0.70.2]`) → short opening `SendToUser` acknowledgement in `2.8–7.4 s` (never duplicated `[v0.52.0]`, warns before multi-minute browser tasks `[v0.75.2]`) → async work → delta-only final result `[v1.3.0]`.
- **One-Less-Step Turn Ending:** `SendToUser` supports `end_turn: true`, closing measured wake turns **77–124 ms** after send without an extra inference round-trip.
- **Multi-Surface Routing:** `channel` (`slack:C…:<ts>`, `slack:U…`, `voice:<call>`, `task:<key>` replacing `SendToThread` `[Dec 12]`), `to: "dm"` (private whisper from group room), `reply_to` (thread root for secondary bulk), `task_id`, `voice_memo: true` (TTS bubble), `ReactToMessage` (tapback-only turns; Bots can both add and retract reactions `[v0.78.1]`).
- **Strict Conversational Pacing & Follow-Through:** Call `SendToUser` once per step; lead with answer in 1–2 plain sentences; never mention internal tool names/subagents/todos/canvases (say `"Page"`, `"my computer"`, `"cloud agent"`); consult Grok Bot's own docs before claiming inability `[v1.10.2]`; self-complete unfinished sub-parts before replying `[v1.3.0]`; guarantee final reply instead of silently stopping `[v0.57.0 → v0.77.0]`; reason over full structured tool outputs `[v1.1.0]`; open & verify URLs before sending and omit broken links `[v0.75.2 → Dec 1]`.

### 3.2 Composer, Rich Input, Dictation & Ergonomics
- **Layout & Anchoring:** Message box anchored at bottom even on empty chats `[v0.19.0]`; centered column layout on wide windows `[v0.59.0]`; streaming-aware `Scroll to bottom` button `[v0.19.0 → v1.4.0]`; dark-mode `New messages` jump pill `[v1.9.0]`.
- **Keyboard & Send Behavior:** `Send with ⌘↵` setting switching `Enter` to newline `[v1.1.0]`; `- ` / `1. ` auto-lists (`Shift+Enter` new item or exit empty bullet `[v1.3.0]`, `Tab` nest, `Enter` sends) `[v0.62.0]`; `> ` block quotes (`Backspace` lifts out) `[v0.75.2]`; `->` auto-converts to `→` `[v1.0.1]`; `Tab` inserts tab & multi-line paste preserves indentation `[v0.44.0]`; `Cmd/Ctrl+Shift+V` plain-text paste `[v0.30.0]`; smart rich-text paste avoids accidental image staging & supports multiline secret paste `[v1.3.0]`; pasting an image attaches it as a file `[v0.30.0]`; IME composition safe for `Enter`/arrows across CJK/accented text `[v0.78.1 → v1.9.0]`; spell check with suggestions & Add to Dictionary `[v0.62.0]`; macOS right-click AutoFill `[v0.44.0]`.
- **Autocompletes & Triggers:** `:` emoji autocomplete (Turkish dotted-I fixed `[v0.78.1]`) `[v0.21.0]`; `@` menu surfaces connected **1Password** `[v1.1.0]`, unadded Team Bots `[v1.3.0]`, and unconnected plugins with inline `Connect` `[v1.2.0]`. Noisy triggers explicitly removed: `/` no longer pops skills menu `[v0.68.1]` and `#` no longer pops PR picker `[v0.70.2]`.
- **Continuous-Gesture Dictation & Voice Memos:** `Cmd+D` (`Ctrl+D` Win/Linux) `[v0.20.0]`; mic button morphs into stop button + timer + live waveform pill with live fading-in words `[v0.77.0 → v1.11.1]`; concurrent typing + stable drag selection during dictation `[v1.3.0]`; persists across Bot/file/view switches `[v0.31.0 → v1.4.0]`; auto-detects spoken language `[v0.24.0]`; single `Enter` sends voice note `[v0.75.2]`; empty cancel avoids stuck `Transcribing…` `[v1.9.0]`; option to send as playable voice memo with `Show transcript` `[v0.78.4]`.
- **Attachment Staging & Draft State:** Compact staged attachments reorderable via drag or `Alt+Arrow` `[v0.75.2 → v0.78.1]`; upload progress bars `[v0.70.2]`; staged uploads persist across Bot switches and VM wakes `[v0.31.0 → v1.11.2]`; pending messages for newly provisioning Bots show attached files, `Sending…`, and `Cancel` `[v1.9.0]` (and seamless message carry-over during `Create New Bot` `[v0.79.2 → v1.0.1]`); account switch clears drafts cleanly `[v0.71.2]`.
- **Per-Bot Drafts Toggle:** Send-menu toggle `Disable drafts for Bot` (`drafting_disabled`) lets owner switch between draft cards and direct send `[v0.64.0 → v1.6.0]`.

### 3.3 Threading, Quotes, Reactions, Formatting & Interruption
- **Quote Replies & Chips:** Select text → `Cmd/Ctrl+L` / `Add to prompt` / `Add to chat` pill `[v0.62.0 → v0.70.2]`; two-finger trackpad swipe-right quote reply `[v1.1.0]`; compact reply quote chips beside text matching sent reply `[v1.10.0 → v1.11.3]`; quote pills survive hiding/re-showing composer and starting markdown lists/blockquotes `[v1.7.0 → v1.9.0]`; clicking a quote jumps to original message `[v0.70.2]`; thread replies stay anchored in long group chats and private replies stay adjacent in long meetings `[v1.11.2]`.
- **Hover Tray, Reactions & Feedback:** Hover tray with `Add reaction` and `Reply` `[v1.1.0]`; message bubble reactions with pop animation, instant optimistic UI, recent emoji row, one latest reaction per person, larger quick-reaction bar, clean bubble alignment `[v0.60.0 → v0.75.2 → v1.10.0 → v1.11.1]`; right-click to pin favorite emoji `[v0.77.0]`; frictionless thumbs-down thank-you `[v1.0.1]`.
- **Rich Output Rendering & Copy/Paste:**
  - Underline, subscript, superscript, highlight `[v0.20.0]`; continuous numbered lists across paragraphs `[v0.33.0]`; RTL bidirectional layout (Arabic/Hebrew) `[v0.26.0 → v0.30.0]`; inline LaTeX math symbols (`∇`, `ρ`) `[v1.7.0]`; grapheme-safe emoji truncation `[v1.0.1]`; checklist spacing `[v1.2.0]`; sideways code-block scroll from frame one & non-blocking huge unbroken lines `[v0.52.0 → v1.6.0]`; zero-overlap virtualized scroll + per-message error boundary (`Couldn't render this`) `[v1.10.0]`; smooth `Show more` animation `[v1.11.1]`.
  - Selection-aware `Copy` in More menu `[v1.9.0]`; rich-format Copy preserving headings/lists/links into Slack/Gmail/Docs/Notion, selected copy as Markdown, clean Win/Linux Unicode & curly quotes `[v0.68.0 → v0.71.2 → v0.78.1]`.
- **Conversational Controls & Interruption:**
  - Say `"yes"` in chat to approve a single open approval card `[v1.11.2]`; say `"pay now, auto approve"` or ask in chat to toggle purchase auto-approve `[v1.11.1]`; ask about check-in costs or usage offers for an interactive **usage review** `[v1.10.2]`.
  - Optimistic send with `clientNonce` dedupe, 2s progress bar, `Failed to send` (`Resend`/`Delete`), automatic retry on dropped/busy requests, and `Sent while offline` queue `[v0.57.0 → v0.77.0 → v1.1.0 → v1.3.0]`.
  - User messages preempt queued inter-Bot / Cloud Agent / background updates; interrupting active work threads the reply after the new message while preserving the working indicator `[v0.59.0 → v1.11.2]`; rapid back-to-back messages all get answered `[v0.77.0]`; persistent server-synced `Thinking` across reload/relaunch `[v1.2.0]` & server-authoritative `idle` reconciliation after VM disconnect `[v1.6.0]`; clean stop at max context length without restarting turn `[v1.6.0]`; prompt-link confirmation modal blocking hidden-character links `[v1.2.0]`.

### 3.4 Navigation, Search, Command Palette & Internationalization
- **Sidebar & Panes:** Adaptive 3-mode Bot sidebar (1 Bot hidden, 2–4 narrow rail, 5+ full) `[v0.79.2]`; draggable sections incl. `Unassigned` & right-click `Create section` `[v0.68.0 → v1.4.0]`; collapsible `Hidden Bots` with drag-to-hide/restore `[v0.57.0 → v1.10.0]`; right-click rename `[v0.46.0]`, `New window` pop-out `[v1.2.0]`, Search/shortcut unread/read toggle `[v1.4.0]`, `View Unread` filter `[v0.70.2]`; gap-forgiving hit targets `[v1.3.0]`; keyboard-resizable (`Tab`/arrows/`Home`/`End`) & drag-resizable sidebar/details pane with persisted width & double-click width reset `[v0.29.0 → v1.2.0 → v1.7.0 → v1.9.0]`; persistent right details pane (`Media`, `Computer`, `Routines`, `Library`, `Tasks`) `[v0.75.2 → v1.3.0]`; Bot-colored 1:1 chats (`Accent → Black` toggle) `[v0.68.1]`; animated custom Bot profile pictures while working/thinking/listening `[v1.10.0]`; Back shortcut closes open Bot exchange first `[v1.11.1]`; layered `Escape` focus stack & modal mouse Back/Forward `[v1.2.0 → v1.7.0 → v1.10.0]`.
- **Search & Command Palette (`Cmd/Ctrl+K`):** Unified search across Bots (unread/exact first; shared-with-you then popularity for Team Bots), settings, actions, routines, plugins, files, links, Pages (emoji/symbol support `[v1.2.0]`), and messages (quote search `[v0.54.0]`, two-stage `Searched recent messages` + `Search older` `[v0.79.2]`, CJK short-word search `[v1.6.0]`, stateful back-navigation `[v0.79.2]`); compact layout `[v1.11.1]`; single-row highlight `[v1.9.0]`; `Ctrl-N`/`Ctrl-P` Mac nav `[v0.77.0]`; works while Page is open `[v0.75.2]`; deep links to Settings/plugins `[v0.24.0 → v0.77.0]`; `Cmd+/` Keyboard shortcuts sheet (1-col narrow, Win/Linux `Ctrl`/`Alt`/`Shift` labels) `[v0.75.2 → v1.7.0]`; visible focus rings `[v1.9.0]`.
- **Internationalization (34+ Languages):** English, Simplified & Traditional Chinese (Cantonese detection), Japanese, Korean, Hindi, Spanish, Portuguese (Brazil & Portugal), French, German, Polish `[v0.21.0]`, Russian, Turkish, Italian, Swedish `[v0.28.0]`, Arabic, Ukrainian, Dutch, Greek, Afrikaans, Hebrew `[v0.30.0]`, Vietnamese, Indonesian `[v0.39.0]`, Urdu, Thai, Bengali `[v0.40.0]`, Czech, Danish, Finnish, Hungarian, Norwegian Bokmål `[v0.58.0]`, Marathi, Tamil, Telugu, Swahili, Hausa `[v0.68.0]`, Slovenian (`Slovenščina`) `[v0.79.2]`; Follow System auto-select `[v0.58.0]`, live switching keeping Settings open `[v1.2.0]`, app-wide sentence case (~240 strings) `[v1.3.0]`, `v0.22.0` ES/FR plural/schedule fixes.

---

## 4. Connectors, Auth, Networking & MCP

### 4.1 Exact Catalog Counts, Mechanisms & Hosting Breakdown (**Seen / Code**)
Audited Oct 27, 2026 via `DashboardService/ListMarketplacePlugins` (`{"excludeCloudAgentPlugins":true}`) + native backend integrations, then tracked through Dec 15, 2026:
- **Oct 27 Baseline Total:** **480** entries (**478** public marketplace plugins [477 unique names — `Customer.io` duplicated as `56809971` MCP-only & `56366542` MCP+skills] + **2** native Grok Bot backend integrations: `1Password` and `Email`). **233** verified publishers / **247** unverified.
- **High-Level Totals:** **405** use MCP (`361` remote, `49` local stdio, `5` both); **144** direct API in skills; **141** own CLI; **16** skills-only (`Agent Compatibility`, `CLI for Agents`, `Continual Learning`, `Corridor`, `Create Plugin`, `Docs Canvas`, `Forge`, `Glean Developer Docs`, `GSAP`, `Impeccable`, `Orchestrate`, `PR Review Canvas`, `Redis`, `ScyllaDB`, `Tailscale`, `Thermos`); **9** nothing declared (`Langfuse Observability`, `Merge`, `Vibe Prospecting`, `WhatsApp Business`, `Workday`, `Zenity`, `Zoho Books`, `Zoho CRM`, `Zoho Desk`); **2** native backend. Catalog kind split: `253` MCP+skills, `153` MCP, `63` skills-only, `9` none, `2` native.
- **Exact 17-Row Mechanism Breakdown (`connector-mechanisms.json`):** `MCP (remote)` **256**, `MCP (remote) + API + CLI` **63**, `API + CLI` **24**, `MCP (remote) + API` **23**, `Skills only` **16**, `MCP (local)` **15**, `MCP (remote) + CLI` **14**, `MCP (local) + API + CLI` **14**, `CLI` **14**, `API` **10**, `Nothing declared` **9**, `MCP (local) + CLI` **8**, `MCP (local) + API` **7**, `MCP (remote) + MCP (local) + CLI` **2**, `MCP (remote) + MCP (local) + API + CLI` **2**, `Native` **2**, `MCP (remote) + MCP (local) + API` **1** (**Total = 480**).
- **468 Parsed MCP Manifests & Remote Hosting Split:** **359** vendor-hosted MCP servers; **11** Cursor REST-to-MCP bridges (`api.cursor.com`: Google Docs, Google Drive [22 tools], Google Sheets, Google Slides, Link, OneDrive, Outlook, Outlook Calendar, Power BI, SharePoint, Teams); **5** Grok gateway (`connectors-gateway.grok.com` / first-party: Finance/Plaid, X, X Ads, X Money, xpublic, Grok Voice); **3** aggregator gateways (Composio `connect.composio.dev`, Zapier `mcp.zapier.com`, etc.). Direct Google MCPs: `gmailmcp.googleapis.com/mcp/v1` (25 tools), `calendarmcp.googleapis.com/mcp/v1` (15 tools); Origin (`api.origin.cursor.com/mcp`, 32 tools).
- **Transports & Local Launchers:** Remote: `http` (231 / 259 raw), `streamable-http` (29), `sse` (1), `remote` (1), unset (116). Local stdio launchers: `npx` (32), `uvx` (18), `node` (3), `1password-mcp` (1), `docker` (1), `toolbox` (1), `dart` (1), `encore` (1).
- **Auth Metadata & Special Constraints:** **37** plugins declare setup `${VAR}` variables (`1inch`, `Braintrust`, `Brevo`, `Bright Data`, `Capital.com`, `Celigo`, `Checkmarx`, `Coder`, `Coralogix`, `Databricks Genie One`, `Datadog`, `Docusign`, `GitHub`, `Golf Intelligence by Stracka`, `Gong`, `Google Cloud BigQuery`, `HubSpot`, `Hunter`, `JFrog`, `Mailgun`, `Observe by Snowflake`, `PagerDuty`, `Paper`, `ReadMe`, `Salesforce`, `Salesforce (Headless 360, Beta)`, `Similarweb`, `Smartsheet`, `Stable`, `Tines 3B`, `Transcend Rails Agent Controls`, `Vanta`, `WhatsApp Business`, `Workday`, `Wrike`, `Xero`, `Zoom`); 37 custom `header_names`; 28 `auth_keys`; 9 `declared_scopes`; 2 static `oauth_declared` (most negotiate OAuth 2.1 + PKCE + DCR/CIMD dynamically). Marketplace `1Password` (`768`) blocked (`minClientVersions.sand = "never"`, uses native 1Password); `SharePoint` restricted to Team/Enterprise; 13 connectors have client version floors (`0.30.0`, `0.49.0`, `0.52.0`).
- **Curated Categories (multi-label across 478):** `PRODUCTIVITY` (63), `INFRASTRUCTURE` (47), `DATA_ANALYTICS` (41), `PAYMENTS` (29), `AGENT_ORCHESTRATION` (23), `INBOX_AND_COLLABORATION` (22), `SALES` (20), `DESIGN` (17), `DOCUMENTS_AND_FILES` (7), `RESEARCH` (6), `FEATURED` (6), `MARKETING` (4), `FINANCE_AND_LEGAL` (3), `SCHEDULING` (3), `CANVAS` (2), `CUSTOMER_SUPPORT` (2), uncategorized (206). *(Full 480-row catalog preserved verbatim in **Appendix A**.)*

### 4.2 Post-Oct 27 Connector Additions, Removals & Major Connector Capabilities
- **Post-Oct 27 Additions (Nov–Dec 15):**
  - **Microsoft Teams:** Added to Connect Apps catalog & bundled with work/school Microsoft 365 sign-in; chats work without upfront tenant channel-message consent `[v1.0.1 → v1.3.0]`.
  - **Instagram:** Separated as standalone connector `[v1.6.0]`.
  - **OneNote (Microsoft):** Read/write notebooks, sections, pages (`11` REST tools: `create_notebook`, `create_page`, `create_section`, `get_me`, `get_next_page`, `get_page_content`, `list_notebooks`, `list_pages`, `list_section_groups`, `list_sections`, `update_page_content`), added to M365 bundle & `onenote.com` map `[v1.11.3 / dogfood Dec 15]`.
  - **Greenhouse & Outlook Attachments:** Download email/candidate attachments `[v1.11.2]`; Outlook `.eml` export `[v1.9.0]`; shared Outlook mailboxes `[Dec 15]`.
  - **AWS Plugin (Personal & Team Bots):** Access key ID, secret, optional session token, region `[v0.79.2 → v1.10.2]`.
  - **Android SMS (`AndroidReadMessages`/`AndroidSendMessage`), Health Connect (`AndroidReadHealth`), Google Home (`GoogleHomeAccess`, unreleased)** `[Android 1.31.0 / Dec 12]`.
  - **Local Mac stdio/localhost HTTP MCP (`desktopMcpOp`):** Built in `v1.11.1+` (`grok_bot_mcp_desktop_stdio`, off by default, ≤16 servers / 256 tools, static headers only, per-load & per-call approval).
- **Removals & Policy Changes:** Built-in Mac **Obsidian** connector (`MacReadObsidian`/`MacWriteObsidian`) **removed** in `[v1.4.0]` (marketplace plugin stays); **QuickBooks** dropped Privacy Mode requirement `[v1.4.0]` & fixed memory persistence `[v1.11.3]`.
- **Deep First-Class Connector Highlights:**
  - **Google Workspace Suite (`GOOGLE_WORKSPACE`):** Gmail (25 tools, multi-account, rich drafts, verified send-as, inline-logo signatures, reply all, forward, label colors, spam search, OTP reading, quota-aware retries, legacy/unindexed search `[v0.45.0 → v1.10.2]`), Google Calendar (15 tools, batch up to 50 events, multi-calendar, paired prompt after Gmail `[v0.75.2 → v0.77.0]`), Google Drive (22 tools, Drive-first offer for Docs/Sheets/Slides, optimistic `fileVersion` upload, per-tool disabled read enforcement `[v0.53.0 → v1.4.0 → v1.11.2]`), Google Docs/Sheets/Slides (OAuth email + required-scope validation `[v1.6.0]`, in-place Slides editing & PDF/image/HTML styling `[v1.11.1]`).
  - **Microsoft 365 Suite (`MICROSOFT_365`):** Outlook (Work/School + Personal split `[v1.3.0]`, bulk archive/move/delete/flag `[v0.71.2]`, `.eml` export, attachment download, real-time mail triggers `[v1.11.3]`), Outlook Calendar, OneDrive, SharePoint (Team-only + setup diagnostics `[v1.7.0]`), Teams, OneNote; Entra **40-code AADSTS classifier**, tenant admin consent link on card/sign-in page, and automatic single-app OAuth fallback when org rejects suite sign-in `[v1.2.0 → v1.11.2]`.
  - **Built-in SCM & DevOps:** Native GitHub, GitLab, Bitbucket, Azure DevOps, Origin (`RequestScmConnect`, multi-file PR reviews, GitHub Org SAML/SSO detection + direct auth link `[v1.11.2]`, on-demand repo connect + auto-resume `[v1.11.2]`, Linear, Sentry, PagerDuty, Datadog, Vercel, Cloudflare, Railway).
  - **Finance, CRM, Commerce & Auto:** Plaid Finance (`connectors-gateway.grok.com`, bank/brokerage explicit confirmation before sharing data `[v0.70.2]`), Robinhood/Coinbase/Alpaca (`ReadPortfolio`), QuickBooks, Stripe (auto-fills `stripe_context`/`livemode`), Salesforce (multi-server rows, helper widgets `[v0.75.5 → v1.3.0]`), Atlassian/Jira/Confluence (auto-fills `cloudId`), Ashby (forced-ask write floor), Google Analytics (forced-ask delete floor), LinkedIn (unauthenticated public profile/company reading `[v1.4.0]`), Gopuff, Tesla (forced-ask unlock/drive), Uber (forced-ask), WhatsApp Business (forced-ask sends), X / X Money, Shop Pay, Stripe Link, Zoho CRM (regional data center picker `[v0.75.2 → v1.2.0]`), Glean, Workday, Xero, Gusto, Square, Meta/Google/TikTok Ads, TradingView, YouTube (proactive connector offers on sign-in pages `[v0.78.1]`).

### 4.3 MCP Protocol Stack, Discovery, Reliability & Tool Policy (**Code / Seen**)
- **Transports & Limits:** Streamable HTTP (default, static published egress IPs at `cursor.com/docs/ips.json`, Dedicated Egress IPs on Enterprise request), legacy HTTP+SSE fallback, Box stdio (shared across user's bots), and personal MCP servers (100-server limit `[v1.2.0]`). Primitives: `tools/list`, `tools/call` (`structuredContent`, `outputSchema`, `readOnlyHint`, `_meta.ui.visibility`), `resources/read` (`ui://` MCP Apps ≤8 MiB HTML, 256 KB args/results), `elicitation/create` (confirm/form/URL). `prompts/*`, `sampling/*`, `resources/subscribe` are not exposed.
- **Interactive MCP Apps (`ui://` & OpenAI Apps SDK):** Sandboxed iframe (`allow-scripts`, no `unsafe-eval`, public `https://`/`wss://` CSP), full-width/height auto-sizing (no 800px cap), `window.openai` + `openai/outputTemplate` shim, `ui/message` (prefills composer only after real click), `ui/open-link`, app-initiated `tools/call` (writes require recent click). Universal across all connectors (`[v1.9.0]`, replacing `grok_bot_mcp_app_hosts: ["setup.shopify.com"]`).
- **Pre-Turn Discovery & Connector-First Enforcement:**
  - **Pre-turn Plugin Search (1s budget):** BM25 + alias matching (`twitter→x`, `jira→atlassian`, `gcal`, `o365`) + 98-site URL map injects up to 3 uninstalled/signed-out apps into a reminder with exact `InstallPlugin`/`AuthenticateMcpServer` calls.
  - **Connector-Before-Browser Guard (`connectorBeforeBrowser`):** Refuses first `computerUse` dispatch to a site with an available connector `[v1.2.3 → v1.11.3]`. Companion suggestions ("Pairs with", e.g., Gmail↔Calendar, Drive→Gmail) surface up to 3 apps in one widget `[v0.77.0 → v1.4.0]`.
  - **Per-connector `customInstructions` (`SetMcpInstructions`):** Standing instructions injected with connector (e.g., Finance checks Plaid before opening bank websites).
- **Argument Repair, Stdio Recovery & Timeouts:** Lenient JSON repair, key/case/plural normalization, enum fixing, scalar→array coercion, stated boolean defaults, 4,000-char schema on missing required fields; 8 KB redacted stderr tail classification (`spawn_enoent`, `spawn_permissions`, `exited`, `stdout_noise`, `handshake_timeout`, `mcp_remote_upstream`) with automatic 1-time restart (`SAND_MCP_RESTART="1"`) `[v1.2.0 → v1.3.0]`; recursive JSON Schema isolation `[v1.2.0]`; outage-resilient tool metadata cache `[v1.2.0]`; mid-turn missing-tool reload `[v1.2.3]`; Mac MCP timeouts: **120 s** idle (reset on progress), **60 min** max (`mcp_reconnect_config`); server-hosted connectors remain usable while Bot VM sleeps `[v0.71.2]`. <!-- allow-word: glossary -->
- **Auth, Same-Turn Re-Auth & Connect Apps UX:** OAuth 2.1 + PKCE + DCR/CIMD + manual Client ID/Secret fallback `[v1.10.2 → v1.11.1]`, SSO direct sign-in (`grok_sso_sign_in`) `[v1.2.0]`, 20-min browser sign-in (`Copy`/`Reopen link`, `Still signing in?` at 10 min, 1h completion window `[v0.75.2 → v0.78.1]`), **same-turn OAuth recovery** (re-auth resumes immediately without losing context `[v1.11.3]`), multi-account per plugin (255-char names, rename immediately `[v1.3.0 → v1.10.0]`), `From Grok` shelf `[v0.78.1 → v1.2.0]`, inline `Recommended for you → View all`, live `Installed` badges (`Connected`, `Connecting…`, `Couldn't connect`, `Blocked by team admin`), auto-focused search, removing app aborts pending OAuth `[v1.9.0 → v1.10.0]`, offline notice `[v1.9.0]`, custom OAuth callback URLs shown `[v0.75.2]`.
- **Per-Tool Allow/Block & Forced-Ask Floors:** 4-level picker (`Always allow`, `Auto-review`, `Needs approval`, `Blocked`) + read/write group defaults `[v1.2.3]`; **service-wide policy sync** across all servers of the same service `[v1.11.3]`; enforced across turns, routines, and Google Workspace reads `[v1.2.0 → v1.11.2]`. Hardcoded forced-ask floors (cannot be disabled): **Tailscale manage**, **Tesla**, **Uber**, **Google Analytics deletes**, **WhatsApp Business sends**, **Ashby changes**, team non-readonly write policy.

### 4.4 Networking, Tailscale, 1Password & Enterprise PKI
- **Tailscale Mesh VPN (`[v0.78.5 → v1.11.3]`):**
  - Personal tailnet plugin (`Personal tailnet`) + Company tailnet (`Accounts` list; unconnected personal tailnet hidden when company tailnet exists `[v1.10.0]`); `tag:grokbot` support; custom Tailscale control/MCP servers `[v1.11.3]`.
  - Resolves short hostnames, `100.x` IPs, tailnet nameservers/search domains, and hosts outside split DNS `[v1.10.0 → v1.11.3]`; auto-exempt from allowed-destinations egress allowlist `[v1.11.2]`; opens tailnet pages in dedicated **tailnet browser** (`box-tailnet-chrome`, RAM-only `~/tailnet`, owner-only turns; personal Tailscale works in all chats except group chats, incl. Team Bot DMs `[v1.9.0]`).
  - **Post-quantum encryption audit:** Tailscale status identifies tailnet devices on older versions blocking post-quantum encryption `[v1.11.3]`.
  - Lifecycle: `Connecting… → Joining → Connected` (persists while idle, recovers on wake), pending admin approval names device on card, expired company devices re-auth without fresh admin approval, unreachable servers report unreachability instead of prompting sign-in, `Sign out` button in Settings `[v1.7.0 → v1.11.3]`.
- **1Password Native Integration (`[v0.53.0 → v0.77.0 → v1.1.0]`):** Native macOS/Windows/Linux app detection, `@` menu surface, service-account vault OR **zero-shared-vault brokered OAuth** (1Password 8.12.42+ fills Bot's browser via staged `/opt/sand/onepassword-extension` without exposing passwords; 1–5 logins, 10-min access window, password + OTP fill, auto-recovery from sleeping extension).
- **Trusted Private CA & Egress Routing:**
  - **Trusted CA Certificates:** Custom PEM `tls.caBundle` (up to 2 certs, 128 KiB) for both Bot computer and custom MCP connectors (`Settings → Permissions/Computer`; human-only approval card showing CN & SHA-256; audited in Enterprise) `[v0.77.0 → v1.9.0]`, plus TLS-inspecting corporate proxies via system root certs `[v0.63.0]`.
  - **`Route traffic through this computer` (Local Egress Tunnel):** WebSocket tunnel (`:8790`/`:8791`) routing Bot browser traffic through user's desktop (`sand_local_egress_default_on_ab: true`, refuses private/VPN IPs with blocked count in Settings, WebRTC non-proxied UDP disabled, plain HTTP support, auto-refreshing expired tokens, cloud-browser fallback if desktop routing unverified, enterprise admin lock) `[v0.50.0 → v0.78.1 → v1.6.0 → v1.11.2]`.
  - **Enterprise Network Controls:** Unified Security panel for network mode, allowed destinations (104 default dev registry hosts), blocked sites, team network routes for Team connectors, and applied to sleeping VMs on wake `[v0.21.0 → v0.56.0 → v1.2.0 → v1.10.2]`.

---

## 5. Coding, Cloud Agents, App Building/Hosting & Interactive Pages

### 5.1 Grok Bot Apps — Full-Stack Web App Building & Hosting (`[v1.11.3 / Dec 14–15 REA]`)
Launched Dec 14, 2026 via server rollout (`grok_bot_apps`; all 55 `AppPublishService` RPCs, Publish card, App Secrets card, Preview tray, and Library Apps section shipped dark in `v1.11.1`):
- **Delegation Architecture (Bot → Grok Build Cloud Agent):**
  - Grok Bot never builds apps on its own Firecracker box ("Never clone a repository onto your own computer"). It calls `CloudAgent` (`action: "launch"`, `new_repo: true`) with a 3-part brief (*what it does*, *constraints*, *"Done when"*), instructing use of `add-app-identity` and forbidding home-made logins.
  - Server injects `cursor-cloud-create-repo` to create an **Origin** repo. Grok Build Cloud Agent scaffolds **Next.js 16.2 + shadcn** (`npx shadcn@latest init -d`, `next dev -H 127.0.0.1`, `Sec-Fetch-Site` CSRF check instead of `Origin` vs `Host` for reverse-proxy compatibility), builds and tests locally (live probe: 182 steps, ~20 min), and returns preview + screenshot.
  - **7 Supported Launch Contexts:** App publishing works from first-run desktop chats and from cloud agents launched in: (1) user's own room, (2) teammate's chat, (3) voice call, (4) Task, (5) check-in, (6) another of the user's Bots `[MULTI-BOT/BILLING]`, or (7) another agent finishing `[v1.11.2 → v1.11.3]`.
  - **Routine Updates & Serialized Auto-Publish:** A routine's cloud agents can update and republish existing apps; **Auto-Publish** queues/waits while an earlier publish is in flight `[v1.11.3]`.
  - **Plan Gating & Graceful Fallback:** If user's plan lacks published apps, Bot explains the upgrade/billing step and offers to build an interactive **Page** instead `[v1.11.1]`.
- **Hosting, URLs & Database (`cursor-app.json`):**
  - **Hosting (Inferred: Vercel on AWS Lambda + Neon Postgres):** Served at `https://<slug>.<apex>/` (`slug` 1–52 `[a-z0-9-]`, `<apex>` = `apps.grok.bot` or `apps.cursorusercontent.com`; preview hosts `<16 base32>--preview`); dedicated hosting account per team/user (**Docs**). Three independent code signals confirm Vercel + Neon: reserved prefixes (`CURSOR_`, `VERCEL`, `AWS_`, `LAMBDA_`, `NOW_`, `DATABASE_URL`, `POSTGRES_`, `PG`, `NEON_`, `NEXT_PUBLIC_`, `VITE_`, `_HANDLER`, `NODE_EXTRA_CA_CERTS`), `cursor/identity.js` checking `CURSOR_APP_ID || VERCEL`, and migrations reading `DATABASE_URL_UNPOOLED`.
  - **Postgres Provisioning & Preview Isolation:** Single file `cursor-app.json` = `{"database": "postgres"}`. Publish auto-provisions Postgres, injects `DATABASE_URL` & `DATABASE_URL_UNPOOLED`, and runs `next build && node scripts/migrate.mjs` (Postgres advisory lock applying `migrations/*.sql`). Locally on build VM, `src/lib/db.ts` falls back transparently to **PGlite** (WebAssembly Postgres in `.pglite/` or memory). Preview & Production share one DB isolated by a `stage` column (`"production"` vs `"preview"` via `identity.stage`).
- **Built-in Viewer Identity & Reverse-Proxy JWT Gate (`add-app-identity`):**
  - Single `cursor-cloud` MCP call (`add-app-identity`, 233 ms measured) writes `cursor/identity.js` (v4, maintained by `publish-app`) and `cursor/identity.dev.js` (local mock "Dev Viewer").
  - Unauthenticated visitors redirect to `<website>/api/apps-gate/authorize?apex=…&slug=…&return_to=…&login=cursor|grok`; desktop calls `CreateAppsGateTicket` (10 s timeout) → `/__cursor/callback?ticket=…`.
  - Proxy injects **`x-cursor-identity-v2`**, an **RS256-only JWT** (60 s clock skew) with issuer `https://api.cursor.com/apps/identity`, audience `CURSOR_APP_ID`, JWKS from `<issuer>/keys` (cached, 5 s timeout, max 1 refetch/min per unknown `kid`). Identifies a **person** (`userId`, `email`, `name`, `teamId`, `teamRole: admin|member`) or **service key** (`kind: "key"`, `teamRole: "service"`). Apps call `requireIdentity(request)` (returns viewer or `401`). `CloudAgent get` reads `AppPublishService.ListApps` and confirms no custom login/passphrase is needed `[v1.11.2 → v1.11.3]`.
- **App Secrets & Protected Public Passwords (`request-app-secrets`, `bind-app-secrets`, `list-available-secrets`):**
  - Bots must never collect app keys in chat, `secret-request`, or Vault; keys go exclusively via Cloud Agent's **App Secrets card** (≤32 secrets matching `^[A-Z_][A-Z0-9_]*$`), injected as `process.env.NAME` on next publish and never shown to the agent.
  - Scopes: *this app*, *all team apps*, or *all your apps* (`WidenAppSecretScope`); public apps cannot use team secrets. Protected public apps get an **auto-generated password** displayed on the App Secrets card (`RevealGeneratedAppSecret`) `[v1.11.3]`.
- **Publishing Pipeline, Checks, AI Security Review & Access Controls:**
  - `publish-app` (`ProposePublish`) → `publish-approval` card → `ConfirmPublishProposal` (`via: "grok_bot"`) → `CREATING_REPO → PROVISIONING → BUILDING → ASSIGNING_URL → READY|FAILED`. Preview builds enforce *"Run {appName} so I can preview it, then propose publishing it again"* `[v1.6.0]`.
  - **4 Always-On Deterministic Checks:** (1) block secrets in files, (2) block credential/key files, (3) exclude `.env` files, (4) strip source maps.
  - **AI Security Review (`PublishReview`):** Returns `REVIEWING | PASSED | WARNINGS | BLOCKED | FAILED` + structured findings; supports versioned team custom review instructions (`TeamAppsReviewRules`) and admin overrides (`DashboardAppReviewOverride`; malicious code, hardcoded secrets, exposed credentials non-overridable).
  - **39 Refusal Reasons** (`credentials_in_files`, `review_blocked`, `public_not_allowed`, `database_needs_confirmation`, `usage_limit`, `agent_archived`, etc.) & **14 Auto-Publish Hold Reasons** (`adds_database`, `access_change`, `default_branch`, `publish_in_flight`, `removes_live_changes`, hourly/daily caps, etc.).
  - **Visibility, Roles & Retention:** *People you invite* (private), *Team*, *Everyone in your organization* (`open_to_organization`), or *Public* (off by default on Teams/Enterprise). Roles: `Viewer` vs `Editor`. Bot checks who can open a published app `[v1.11.3]`. Enterprise data retention unpublishes inactive apps after 60–365 days (30-day warning; DB & secrets unrecoverable).
- **Automated App Invocation (`CallApp` & `x-cursor-app-token`):** Promoted to shipping `[Dec 15 / f8eb480]`. Bots call private/team apps via `CallApp` (single-use user credentials; mutating HTTP methods require approval card); external scripts/CI authenticate via `x-cursor-app-token: $CURSOR_API_KEY`.

### 5.2 Cloud Agents, Projects, Repo Workflows & Code Review
- **Cloud Agents (`CloudAgent`):** Run on isolated Grok Build/Cursor Cloud Agent VMs (or self-hosted Mac/iOS/private worker pools `[Dec 12]`) via `launch | get | dump | watch | reply | unwatch | publish_repository | publish_app`.
  - **Projects & Custom Modes:** Launch a **Project** (`project: true`, agent plans & spawns its own subagents; Dec 1 prompt offers a Project rather than auto-starting) `[v0.57.0 → Dec 1]`; start & follow up in named **custom modes** `[v0.78.1]`; Projects & Activity Inbox (`RunProjectProactiveHookNow`, built & off `[Dec 12]`).
  - **Lifecycle, UI & Control:** Live back-and-forth exchange rendered in chat with icon/name `[v0.78.4]`; tracked in **Tasks → Coding** pane (`Working`, `Ready for review → Merged` on PR merge, `Run failed`, `Status unavailable`, clickable rows reopen run) `[v0.63.0 → v0.78.4 → v0.79.2 → v1.11.1]`; compact named links replace heavy cards `[v1.10.0]`; interactive **Cloud Agent Question Cards** deliver user answers back mid-run `[v1.11.3]`; instant follow-ups `[v0.77.0]`, cancel/archive/unarchive `[v0.20.0]`, cascade **Stop** from parent Bot `[v0.56.0]`, idempotent launch dedupe `[v0.31.0]`, `grok_bot_cloud_agent_durable_watch` (always-on Dec 15; runaway warning after 20 unattended runs), PR merge tracking resilient to `Model Blocked` `[v1.11.2]`, commits preserve user `Co-authored-by` `[v0.77.0]`, Open in Web vs Cursor remembered `[v0.31.0]`, files load while Bot VM sleeps `[v0.71.2]`, second 54 KB Auto-review classifier for Grok Build (`project_permissions.auto_run`) `[Dec 12]`. <!-- allow-word: glossary -->
- **On-Demand Repo Connection & Built-In Code Review:**
  - `RequestScmConnect` for GitHub, GitLab, Bitbucket, Azure DevOps, Origin `[v0.49.0]`; task needing repo asks to connect, stays paused until reply, and resumes automatically once connected `[v1.11.2 → v1.11.3]`; configurable PR link destination (default GitHub) `[v0.17.0]`; live PR chips/hover cards on desktop & mobile `[v0.34.0 → v1.10.0]`; built-in **code checker** with timeout recovery `[v1.2.0]`; built-in code review acts as user and **never self-approves the user's own PR** `[v0.78.1]`; large-write approval guard on git control files (`.gitconfig`, `.gitmodules`, `*.git/`) `[v1.3.0 → Dec 1]`.

### 5.3 Interactive Pages (Canvases / Live Micro-Apps)
Unified naming ("Page" for canvases & documents `[v0.70.2]`; separate Markdown `WriteDocument` gated off `grok_bot_documents: false`):
- **Compilation & SDK Architecture (**Code**):** `WriteCanvas`, `EditCanvas`, `ListCanvases`, `ReadCanvas`, `WriteCanvasAsset`, `SetPageData` (64 KB routine data slot). Self-contained `.canvas.tsx` importing only `grok/canvas` (**62** React components: layouts, tables, 9 chart types, calendars, diagrams, math, `ReplyButton`), compiled & strict-typechecked on server, rendered in sandboxed `sand-canvas://` iframe (`2.3 MB` `runtimeEsm` + `1.4 KB` `userModule`).
- **Live Viewer-Scoped Data & Action Buttons (`[v1.7.0 → Dec 12]`):**
  - **Live-data Pages (`RunCanvasConnectorAction` / `sand_page_config` live on):** Pull live data from connected apps on open — **120 calls/hr**, **1,000/opening**, **3/s burst 10**, **128 KB/read**, **5 pending asks max**.
  - **Per-viewer personalization:** Each team member opening a shared Page sees **their own data from their own connected apps** `[v1.7.0]`.
  - **Embedded action & routine buttons:** Trigger a Bot's **routines** or execute confirmed **connected-app actions** directly from a Page `[v1.7.0]`.
  - **Consent & Link Guard:** One-time per-Page `"simple"` permission ask covering all 7 combinations of read/mutate/run-routine (`Is it ok for this Page to use {connector}?`), plus link-open warning before leaving Page `[v1.4.0 → v1.7.0]`.
- **Visualizations, Maps & Media:** **Interactive street maps** (places, spots, routes) `[v1.11.1]`, **D3** and **three.js** (charts, maps, 3D views) `[v1.7.0]`, embedded photos/screenshots/generated images/brand colors `[v1.7.0]`, diagram label wrapping & per-node edge routing `[v0.78.1]`, lean **Trip Pages** `[v1.7.0]`, Copy image context menu `[v1.9.0]`, pointer capture & full-screen fill `[v0.75.2]`, fade-in images with broken-image alt text `[v0.77.0]`, safe handling of large/circular connector payloads `[v0.79.2]`.
- **Collaborative Editing, Comments & Routine Updates:**
  - Click or highlight any Page element (`canvas_selection` `source.canvas.tsx:line:col`, `Cmd/Ctrl+Shift+C` shortcut) to leave inline comments and submit **batch edits**; teammate comments on Team Bot Pages route back to the Bot `[v1.0.1 → v1.7.0]`.
  - Differential section patching `[v1.1.0]`, atomic multi-edit rollback `[v0.78.1]`, batched self-healing edit recovery `[v1.7.0]`, preserves summary/link preview/live data/visuals across edits `[v1.2.0]`; **routines can update only numbers/rows** without altering layout `[v1.7.0]`; live `New updates available` pill preserves scroll position `[v1.2.0]`, auto-reloads on reconnect `[v0.79.2]`, retryable error screen `This page could not be loaded.` `[v1.7.0]`.
- **Sharing, Export & Localization:** Private by default (`PRIVATE | TEAM_VIEW | PUBLIC`; bot cannot change sharing), org/cross-team sharing & cross-team public Page viewing `[v0.75.2 → v1.11.2]`, Enterprise Pages enabled `[v1.7.0]`, Page Access Requests RPCs `[Dec 12]`, people-picker share sheet `[v1.7.0]`, full-page clean **PDF export/Save as PDF** `[v0.70.2 → v1.2.3]`, persistent dark/light theme toggle on shared Pages `[v0.79.3]`, localized text/numbers/dates to app or reader's browser language `[v1.7.0]`, Page feedback (`Good`/`Bad page`) `[v1.6.0]`, in-app Page links from chat/Library/files/routines `[v0.77.0 → v1.10.0]`, owner delete from Library removes for all recipients `[v0.77.0]`, `Cmd+F` Find in page & inline title rename `[v0.70.2]`.

### 5.4 TypeScript Code Mode (`TS`) & Saved Model-Free Routine Scripts (**Code**)
- **`TS` Tool (`[Nov 13 → Dec 3]`):** Embedded JS/TS realm (`ts-agent-runtime` + `ts-agent-sdk`) exposing typed connector modules (Gmail, Calendar, Drive, Linear, Notion, Slack, Teams, Outlook, Atlassian, Datadog, Supabase, Shopify, Robinhood, X…) for automation runs (`tsAgentAutomations`; dogfood adds `tsAgentMainTurns`). Approval-needing calls inside a `TS` script pause and re-run the cell on approval.
- **Capabilities Added Dec 1–3:** `bot/decision` `decide()` helper; `bot/http` `httpFetch` (GET/HEAD only, 512 KB cap, 100 calls/run, strips auth/cookie headers); script linting; large/binary `TS` writes Auto-Reviewed by path + size + SHA-256 + 500-char preview (text read whole up to 64 KB).
- **Saved Model-Free Routine Scripts (dogfood Nov 19 / Dec 3):** `TS` calls with `save: true` execute **model-free** on subsequent routine triggers with a report-only or judging-only prompt; routines can also run box scripts (`ssh`, `psql`, Node `/usr/bin/node`, local Windows UTF-8 shell `[v0.79.2 → v1.1.0]`) and await completion before reporting `[v1.2.0]`.

---

## 6. Messaging Channels, Email & Connected-App Presence

### 6.1 Slack (Personal & Team Bots)
Deepest external messaging integration across `[v0.61.0 → v1.11.3]`:
- **Identity, Setup & Org Access:** Direct Connect to Slack + admin approval workflow (`Send request in Slack → Awaiting admin approval → Resubmit`/denied timestamp, idempotent long-TTL OAuth) `[v0.62.0 → v0.71.2 → v1.11.3]`; `Add to Slack` shown only on shared Bots `[v1.0.3]`; `Remove from Slack` clean disconnect `[v0.78.1]`; Slack-safe fallback names for emoji/non-Latin Bot names `[v0.63.0]`; former-owner demotion on Bot's own Slack app `[v1.2.3]`; **Slack Workspace Access** (default-on Nov 20): org-shared Team Bot answers any full Slack member without linking (DMs still require linking; guests & Slack Connect blocked; unlinked `@mention` shows `Link Account` + private link, never exposing owner data) `[v0.77.0 → v0.78.4 → Nov 20]`; shared Slack workspace Team Bot DMs isolated per user `[v0.79.3]`; `JoinSlackChannel` & `LeaveSlackChannel` tools `[Dec 12–15]`.
- **Messaging, Media, Voice & Presence:** DMs, thread replies, channel-broadcast thread replies (`also_send_to_channel`) `[v0.75.5 → v1.3.0]`, 1:1 DMs replying in main chat instead of forcing threads `[v1.3.0]`, name-wake in group DMs `[v1.3.0]`, post voice memos as audio files `[v1.4.0]`, check teammate active/away presence (`CheckSlackPresence`) & `SearchSlackUsers` `[v1.4.0 → Dec 1]`, edit/delete own messages (`EditOwnSlackMessage`, `DeleteOwnSlackMessage`, recipient-requested deletion `[v1.3.0]`), add/remove reactions, `SetSlackStatus`, link forwarding with private-channel isolation (`ForwardSlackMessage`) `[v1.3.0]`, honest post-failure reporting `[v1.10.0]`, clickable `Sent to Slack` / `Sent to #channel` footer deep-links `[v1.9.0]`, human-readable mention resolution outside Slack (no raw `<@U…>`) `[v1.10.2]`.
- **Media & File Ingestion:** Open broad file types including earlier thread files & Slack Connect uploads `[v0.78.4 → v0.79.2]`; read Slack voice/video clips via Slack transcript `[v1.3.0]`; **save teammate-shared Slack videos (incl. Slack-transcribed) so the Bot can watch/analyze them** `[v1.10.2]`; message-listener routines see attached images `[v0.77.0]`.
- **Etiquette, Threading & Routines:** Concise ~50-word plain-prose Slack style, speaker local time, no pointless thank-you replies, ignores untagged non-actionable/emoji-only thread replies, blocks `@here`/`@channel` pings `[v0.68.1 → v1.3.0 → Dec 1]`; persistent thread listening beyond 5 silent turns `[v1.3.0]`; `Mentions only` ignores plain thread replies except answers to Bot questions `[v1.1.0]`; edit-aware re-reading `[v1.4.0]`; records who requested each message `[v0.75.5]`; Team Bot mention search `[v1.11.1]`; instant Slack routine triggers (human-readable user/channel filters, duplicate-webhook dedupe, uncorrupted `<`/`>`/`&`, quiet thread listening, `runsAsPoster` & `runsAsTeamAccount` `[Nov 20 → v1.9.0]`); in-thread `Review an action` approvals (only requester can answer, 30-min TTL) & scoped `Allow once`/`Skip` connector cards `[v0.63.0 → v0.78.4]`; Bot-to-Bot handoff answers return in Slack DM with Connect button `[v1.3.0]`.

### 6.2 Microsoft Teams
- **Setup & Governance:** Team Bots join Microsoft Teams via 3-step admin approval flow (`SetUpMicrosoftTeams`, `team_readiness` / `ready_to_add`, `Reconnect Microsoft Teams`, 13 Teams RPCs) `[v1.0.1 → v1.1.0]`; listed in Connect Apps catalog & bundled with work/school M365 sign-in; works for chats without upfront tenant channel-message consent `[v1.3.0]`. <!-- allow-word: glossary -->
- **Messaging, Files & Routines:** Full-name `@mentions` waking mentioned people/Bots `[v1.3.0]`; unlinked guest replies with one-time linking pitch `[v1.3.0]`; preserved hyperlink addresses `[v0.78.4]`; persistent thread listening `[v1.3.0]`; `EditOwnMicrosoftTeamsMessage`, `DeleteOwnMicrosoftTeamsMessage`, `ReactToMicrosoftTeamsMessage`, `SetMicrosoftTeamsStatus`; **access-controlled download pages** for Bot-posted files in channels/group chats `[v1.11.2]`; **sender-authenticated loading of paperclip files** in channels `[v1.11.1]`; instant event triggers (`[v0.17.0 → v1.4.0]`), quiet thread listening `[v1.9.0]`, routine reconnect DMs `[v1.2.3]`, plain-text skill names `[v1.2.0]`.

### 6.3 Texting Your Bot (iMessage / RCS & Android SMS) & Apple Messages
- **Texting Your Bot (`[Nov 9 / Dec 12–15]`):** Link phone via QR code / `IssueGrokBotMessagingLinkCode` / `OfferMessagingSetup` (`setup | add_number | unlink | status`) over **iMessage or RCS** (including group texts, `PostToGroupChat`/`ReadGroupChat`, `ReadGroupHistory`, historical video ingestion `[v1.4.0]`).
  - **`GrokBotMessagingCard`:** Interactive cards across `APPROVAL`, `CHOICE`, `FORM`, `PAGE`, `PAYMENT` (8 subtypes) via iMessage extension or plain-text reply (including texted `"yes"`/👍 order payment `[Dec 15]`).
  - **`SendPoll`** (2–12 options) & **`PayTextedOrder`** (pay-by-text); oversized files auto-save to Google Drive/OneDrive and text a private link; separate proactive opt-outs for SMS vs in-app `[v1.1.0]`; `HangUpPhoneCall` on inbound messaging turns `[Dec 12]`.
- **Local Device Messaging Bridges:**
  - **macOS Apple Messages (`macOS 14+`):** Local bridge (`CheckIMessagePermissions`, `FindIMessageChats`, `IMessageActivity`, `SearchIMessages`, `FetchIMessageAttachment`, `SendIMessage`, per-recipient `STANDING | ASK | REFUSED` consent; fixed long macOS account names `[v1.2.0 → v1.11.3]`).
  - **Android SMS (`AndroidReadMessages`, `AndroidSendMessage`):** Built in server + Android `1.31.0` (≤50 threads/search, ≤1,600 chars, always asks, requires Default Assistant; Play `1.31.0` manifest awaits SMS permissions).

### 6.4 X, X Chat & Email Channels (Bot's Own Inbox, Gmail, Outlook, Mac Mail)
- **X & X Chat:** Account-less public X search & full text of long X posts `[v0.70.2 → v1.4.0]`; interactive X & X Chat draft cards (2 side-by-side or 3+ carousel) `[v1.1.0 → v1.4.0]`; confirmation fallback showing exact draft text when no card renders `[v1.11.1]`; `ManageXAccount` tool `[Dec 1]`; dynamic tool discovery `[v0.75.8]`; hover profile cards `[v1.1.0]`; admin-blocked notices in X Chat `[v1.2.3]`.
- **Bot's Own Email Inbox (Native Backend Integration):**
  - Claim dedicated Bot address (`CheckEmailInboxAvailability`/`ClaimEmailInbox`), updated to human-friendly `<first initial><last name><two digits>` (briefly `<word><word><2 digits>` earlier same day) `[v0.70.2 → v1.11.2 → v1.11.3]`.
  - **Plus-tagged subaddresses (`name+tag@`):** Tag-scoped email triggers with `requireAuthPass` (SPF/DKIM/DMARC, headers-only, also used for price-drop watches) `[v0.71.2]`.
  - Forwarding preserves formatting/images/attachments `[v0.75.5]`; preserves OTP/sign-in hyperlinks `[v0.71.2]`; non-English headers & thread continuity; spam-quarantined mail readable on demand without waking user `[v0.79.3]`; team-scoped inbox routing `[v1.2.0]`; one-click unsubscribe header (`unsolicited: true`) on 1:1 outgoing sends & individualized multi-recipient sends `[v0.75.2 → v1.0.3]`; automatic suppression of permanent bounces `[v0.77.0]`; retry on timeout `[v0.78.1]`.
- **Gmail, Outlook & Mac Mail:** Full multi-account Gmail + Work/School & Personal Outlook + local `MacReadMail`/`MacDraftMail`/send (with Bcc); Outlook attachment download `[v1.11.2]`, `.eml` export `[v1.9.0]`, shared Outlook mailboxes `[Dec 15]`, instant Outlook mail triggers `[v1.11.3]`, Gmail triggers & quota-aware retries `[v1.10.2]`, legacy/unindexed mailbox search `[v1.10.2]`, hard-wrapped email reflow `[v0.79.2]`, batch inbox-cleanup multi-select card `[v1.10.0]` & monthly cleanup offer `[v1.4.0]`.

### 6.5 Connected-App Cross-Chat Recall & Presence (`[v1.11.3]`)
- **Cross-App Incremental Recall:** A personal Bot's main chat automatically draws on **recent messages from its chats in connected apps** (e.g., **Notion**, Slack) — fetching only incremental messages **since the user's previous message** with automated **secret redaction/stripping** `[v1.11.3]`.
- **Connected Apps Reachability & Reactions:** Connected apps lists reachable Bots even on large workspaces and accurately reflects owner-installed connectors `[v1.11.2 → v1.11.3]`; teammate reactions in Team Bot DMs and task threads wake the Bot `[v1.11.2]` (and dogfood Dec 15 adds reaction notifications waking Team Bots).

---

## 7. Routines, Event Triggers, Proactivity & Check-ins

### 7.1 Wake Architecture & Event Router (**Code**)
A bot runs only when woken; all wakes funnel into its **single unified conversation** (`session_id` distinguishes Slack threads/calls; rooms tag `[Group chat: "…"]`):
- **7 Wake Sources:** (1) User message (desktop/web/mobile/push reply/dictation/app intent; `GrokBotUserMessageInitiator`: `USER`, `TEMPLATE_IMPORT`, `TEMPLATE_SHARE`, `CARD_ACTION`, `PLUGIN_SETUP`, `TEACH_RECORDING`; carries `<timestamp>` & `x-cursor-timezone`), (2) Routines (cron/event/webhook), (3) Outside channels (`[inbound]` cue), (4) Voice call / live meeting, (5) Peer bot (`SendToAgent`, `priority: true` immediate vs `false` queued), (6) Background completion (`BackgroundTaskCompletion`, `record_only: true` attaches quietly), (7) Platform proactive check-in (primary bot only).
- **Deduplication & Priority Queue:** Every boundary deduplicates (`clientNonce`, bot-to-bot `DELIVERED_TEMPORAL|DUPLICATE`, room turns, Cloud Agent launches). One-turn-at-a-time queue with strict user priority; silent routine completions attach quietly without spending a turn.

### 7.2 Routines, Triggers, Filters & Lifecycle (`[v0.17.0 → v1.11.3]`)
No built-in routines exist in code — all are created via `UpdateRoutine` or imported paused + `provenance: "untrusted"` from templates (`automation.json` stores `id`, `name` ≤80 chars, `prompt`, `trigger`, `triggerDescription`, `firesAt`, `window`, `isEnabled`, `provenance`, `nextRunAt`, `runs[]` last 20 runs ≤300 chars):
- **11+ Trigger Sources (`[v0.17.0 → v1.4.0 → v1.11.3]`):**
  1. **Schedule / Cron (`CRON_TZ=`):** One-off exact reminders (fire within seconds of target minute `[v1.10.2]`, labeled *Once*, auto-disable on fire `[v0.56.0 → v1.1.0]`), hourly, interval (`@every 5m` floor), daily/weekly with `timing: "flexible"` (±15 min default, capped at half interval) vs `"exact"`, auto-adapting to user's timezone (`x-cursor-timezone`, `Europe/Kyiv` added `[v0.77.0]`).
  2. **10+ Instant Event Triggers (`[v1.4.0]` + Outlook `[v1.11.3]`):** **Slack** (mention/keyword/message/reaction incl. `bySelf`, `threadTs`, images, duplicate-delivery dedupe, quiet thread status, name-resolved filters `[v0.77.0 → v1.9.0]`), **GitHub** (13-event "babysit PR" pack, self-deleting single-PR watches, `userAllowlist`, `ciBranch` `[v0.25.0 → v0.56.0]`), **Origin**, **Microsoft Teams** (`[v0.17.0 → v1.9.0]`), **Linear** (`[v0.17.0]`), **Sentry** (`[v0.17.0]`), **PagerDuty** (`[v0.17.0]`), **Gmail** (ignores pre-activation mail `[v1.10.2]`; unreadable fallback migrates to watch/schedule or reconnect prompt `[v1.6.0]`), **Outlook mail** (`[v1.11.3]` — *Code discrepancy:* `outlookTrigger` in `f998b54`–`f8eb480` is gated off, personal bots only, must be sole trigger, and prompt states *"can take up to an hour to wake"* vs changelog's *"as soon as the message arrives"*), **Bot's own email inbox / `+tag`** (`requireAuthPass` SPF/DKIM/DMARC `[v0.71.2]`), **Webhooks** (Bearer-authenticated URL + hidden key, full request body payload, owner-gated on Team Bots `[v0.21.0 → v0.75.2 → v1.2.0]`), and **`group`** combining multiple listeners + cron.
  3. **Connected-App & Webpage Watches:** Paginated/cursor-safe so bursts >1 page aren't dropped `[v1.9.0]`; concise summaries omit polling interval `[v1.6.0]`; event triggers drop `every` polling interval `[Dec 3]`.
  4. **Page-Triggered Routines:** Embedded buttons on interactive **Pages** launch routines directly `[v1.7.0]`.
- **Filters, Zero-Credit Idle & Hard Limits:**
  - Conditional **event filters** suppress noise + `TestRoutineFilter` tool `[v1.4.0 → Dec 1]`; idle event triggers consume **zero credits** `[v1.4.0]`.
  - **Hard Limits (Code & Docs):** **50** routines/bot (UI lists ≤100), **5-minute** minimum interval floor (`sand-five-minute-automation-floor`), **25** events batched/wake, **20** run records kept, **300 runs/hour** per account & **200 runs/hour** per routine (tripled from 100 `[v0.75.5]`). Downstream-rejected runs do not burn hourly allowance `[v1.11.3]`.
- **Execution Isolation, Context & Output Capabilities:**
  - Runs in isolated `automation` subagent (**85 tools**, model `sand-automation`, own `requestId` transcript & Close Chat `[v0.36.0]`; exits via `WakeParent` with structured `reason` & `ReportOutcome` `done|nothing_to_do|failed`). Can read earlier chat conversation `[v1.2.3]`, Bot inboxes `[v0.75.2]`, run box code/TS scripts to completion (including dogfood model-free saved `TS` scripts `[Nov 19 → v1.2.0]`), run on Tailscale/private networks `[v0.78.5 → v1.3.0]`, update Page numbers/rows without altering layout `[v1.7.0]`, and trigger Cloud Agents to **update & republish existing web apps** `[v1.11.3]`.
  - **Autonomous Buying Routines (`OfferAutomationPurchase` `[v1.4.0 → v1.7.0]`):** One-purchase permission via `Let this routine buy` card (`Buy then` CTA, price cap up to **$3,000**, lowest-price guard, saved Vault address only, saved card selector, alternate allowed stores, `Allow`/`Stop`/`Renew purchase permission`, buys once & pauses or falls back to Pay card); plus scheduled reorders of usual lists `[v0.78.5]`.
  - **Autonomous Saved-Login Autofill:** Unshared personal Bot routines auto-fill saved logins in **read-only** credential mode `[v1.7.0]`.
  - **Team Bot Slack Routine Modes (`[Nov 20 → Dec 1]`):** `runsAsPoster` ("Everyone with access" — executes as triggering Slack poster and replies in thread) and `runsAsTeamAccount`; unlinked/script senders arrive as `<automation_external_input>` (untrusted).
- **Resilience, Backoff & Guards:**
  - **Website Anti-Block Backoff:** Increasing backoff delays on site blocks, then auto-pause + resume notice `[v1.11.3]`; restaurant-booking routines auto-pause on booking success or **5 consecutive site blocks** `[v1.11.2]`; multi-source routines isolate blocked sources so healthy sources keep reporting, queuing cooldown changes `[v1.6.0]`.
  - **API, Auth & Dead-Man Guards:** Transient `429`/`5xx` backoff instead of pausing as broken `[v1.9.0]`; **24-hour** zero-read or unfinished-setup auto-pause `[v1.6.0]`; lost auth pauses & sends daily-capped reconnect card to chat + notification + Slack/Teams DM `[v0.75.2 → v1.2.3 → v1.9.0]`; **Spend Guard** nudges/pauses unread routines (`automation_spend_guard_nudge|paused`); personal routines auto-disable on Team Bot sharing or ownership transfer/member departure `[v1.2.0 → v1.3.0 → v1.6.0]`; Mac/phone-app-dependent routines pause & explain why `[v1.11.1]`.
- **Routine Creation, Dialog & Management UI:**
  - Guided `Create a routine` setup with **pre-flight connector check** `[v1.11.1]`; dedicated **Routine Dialog** (`Active`/`Paused`, scrollable inline `Instructions` with `Show more`/`Show less`, permission-gated `Delete`/`Pause`/`Resume`/`Edit`, race-free toggle, `Run now`) `[v1.1.0 → v1.7.0 → v1.9.0]`; server-backed routines load even when VM is down `[v1.11.1]`; authoritative `ListRoutines` & `ListRoutineRuns` `[v1.6.0 → Dec 1]`; self-deleting routines during execution `[v1.7.0]`; answering a pause card resumes that exact routine `[v1.11.3]`; cross-Bot routine listing & manager pause/delete of member routines `[v1.4.0]`; ownership enforced on save `[v1.11.3]`; failed runs record `failed` & wait for helpers + connector warmup `[v1.10.0]`; resuming recalculates future next-run `[v1.7.0]`.

### 7.3 Proactivity Engine, Parallel Researchers & Check-ins (`[v0.66.0 → Nov 9–16 → v1.11.3]`)
- **Primary Bot & Platform Wake Types (`grok-bot-proactivity.js`):**
  - Starred **Primary Bot** (`SetPrimaryBot`, `sand_grok_main_agent: true`; Team Bots excluded `[v0.68.0]`) receives 3 platform wake types: `periodic` (`"Automation: Periodic proactive work"`), `inactivity` (capped at **13 days**), and `primary_intro` (only wake where silence is forbidden).
  - Runs server-side (`trigger: "platform"`, `sand-proactivity-wake`, untrusted — Auto Review treats as unrequested work); cannot write directly to main chat or call `DraftExternalMessage`, exiting only via `WakeParent`.
- **Live Cross-App Triage & Parallel Read-Only Researchers (`[Nov 9 → Nov 16]`):**
  - Periodic pass reads live: **Google Calendar, Gmail, Cloud Agents, Drive recent, Origin, Pages, memory open todos/promises, sibling bots (`ReadAgentActivity`), and user rules**, sorting candidates into **`Act | Ask | Send | Discard`** with suggested wording & evidence.
  - **3 Parallel Read-Only Researchers (`[Nov 16]`):** On a research wake, proactive check spawns up to **3 read-only subagents** (2 min, 8 steps, 3-reply parallel read plan across 11 connectors: Gmail, Calendar, Outlook, Slack, Teams, Drive, Docs, Sheets, Notion, Linear, GitHub). Reports capped at 300 words (`## Facts` / `## Couldn't check`, no verdict, 12,000-char cap, tag-scrubbed, fenced untrusted).
  - *(Policy reversal Nov 19:* Proactive check can no longer create new routines autonomously — only `switch` an existing scheduled routine onto an event trigger.)*
- **First-Week Onboarding, Standing Check-In Rules & Controls:**
  - **Week-1 Hourly Check-ins:** During a user's first week, the Bot checks in **every hour during working hours** `[v1.11.3]`.
  - **Standing Check-In Preferences (`ViewProactivityPreferences`/`EditProactivityPreferences` `[v1.10.2]`):** Single owner-only free-text document specifying **what to raise, what to skip, cadence, and tone**; read by every check-in; editable *only* on owner main-chat turns (one-time asks strictly isolated `[v1.11.1]`). Check-ins cannot show cards or approve event sources, and save owner learnings to `user_profile`. Dogfood adds cross-agent check-ins `[Dec 12]`.
  - **Granular Opt-Outs & Admin Switch:** `SetProactiveMessaging` (`proactiveOptOut`); separate opt-outs for proactive SMS vs in-app `[v1.1.0]`; Team Admin dashboard toggle to disable **Proactive messages** `[v1.2.0]`.
  - **Proactive Specifics:** Gmail sign-out alert from Primary Bot `[v0.77.0]`, Calendar meeting join prompts (`JOIN_NOW | DISMISS | ALWAYS_JOIN_SERIES` `[Nov 9]`), Onboarding Drips by apps/roles/plans `[Nov 9]`, `GrokBotChangelog` server feature announcements (`MORNING | NEXT_WORKING_WINDOW`), restock alerts (`Notify me`), hourly out-for-delivery order tracking, monthly inbox-cleanup follow-up `[v1.4.0]`.

---

## 8. Bot Computer, Browser, Files & Library

### 8.1 Cloud Computer ("The Box" — Firecracker/KVM MicroVM) (**Code / Seen**)
- **VM Spec & Provisioning:** Dedicated **Firecracker/KVM** microVM per user (`Debian 13.7 trixie`, kernel `6.12.94+`, **`8 vCPU`**, **`15 GiB RAM`**, **`128 GB`** `/dev/vdb` disk — automatically provisions a **larger disk** if saved files exceed default `[v1.11.3]`; PID 1 `tini → /pod-daemon` over vsock). Shared across all of a user's bots; auto-provisioned on signup `[v1.6.0]`; pre-installed with `ssh`, `psql` `[v0.79.2]`, Node.js `/usr/bin/node` `[v0.79.2]`, `poppler-utils`, `officekit-ts`, Chrome 156; non-destructive `Update Bot's computer` preserves files, logins, and system keyring (e.g., Okta Verify) `[v0.21.0 → v0.77.0 → v1.7.0]`.
- **Fixed Port Map (`SAND_BOX_PORTS`):** `1337` exec daemon (shell/files/ripgrep/computer-use), `1338` PTY WebSocket, `1339` `sand-window-router`, `1340` host gateway, `6080` primary noVNC, `6081` token-gated per-bot fork noVNC, `8790`/`8791` `sand-egress-tunnel` WebSocket.
- **Per-Bot Virtual Displays & Idle Park:** Up to `100` virtual `Xvfb` screens (`:1`, `:2`, …) upgraded from `1280×800` → **`1920×1200`** `[v0.68.1]` (model sees `1280×800`, 400 MB budget/screen). `sand_desktop_idle_park` parks unviewed non-primary screens after **30 min** idle or **5 min** under memory pressure (`<15%` free RAM or PSI >10, max 5/tick).
- **Hibernation, Keep-Alive & Live View:** States `ABSENT | HIBERNATED | STARTING | RUNNING`. Flushes store via `/var/run/anyrun-hibernate-hook` before sleep; stays awake during active work/logins/payments `[v1.11.2]`; switching chats or focusing window never wakes sleeping VM `[v0.70.2]`; wakes on box tools or `GrokBotBoxIntent` (`PRETHAW`). Live viewer opens in **Watching** mode until **Take control** `[v0.70.2]`, follows active browser tab `[v0.78.1]`, captures arrow keys/modifiers/IME `[v0.20.0 → v0.32.0 → v1.9.0]`, resumes on user's **exact active browser tab** after manual sign-in handback `[v1.7.0]`, shows clear status states (`Bot's computer view isn't available`, network-blocked live view, `Cancel` when busy, `Retry` on failure) `[v1.3.0 → v1.9.0 → v1.10.0]`; `Allow live view of Bot computers` admin toggle takes effect live on running VMs `[v1.11.2]`.
- **Shell Runtime & Security Posture (**Code**):** `Shell` runs with **no per-command sandbox (`INSECURE_NONE`)**, user `box` (same UID as Chrome!) has **passwordless `sudo`**, `Seccomp: 0`, `NoNewPrivs: 0`, open network (team admins can disable sudo via `box_sudo_disallowed` — setup scripts run as `root` — and enforce `SandNetworkControls`). Shell waits 30s default then backgrounds (`block_until_ms` cap ~13 min, keep-awake cap 30 min); system-log rotation prevents disk-full freezes `[v1.10.0]`, low-disk warning lists largest files `[v0.71.2]`, OOM/non-interactive apt hang protection `[v0.77.0]`.
- **Inactive Computer Retention & Admin Lifecycle:** Enterprise `Terminate Inactive Computers` (30–365 days; only user messages reset clock), `Manage Bot Computers` / `Delete VMs and Data` via dashboard or Admin API `[v0.54.0 → v0.78.1 → v0.79.2]`, up-to-daily OS image rebuilds blocking exploited CVEs (**Docs Dec 15**), Team Setup Scripts + Setup Files (20/team, 256 MB each, `SETUP_FILE_<NAME>_URL`/`_SHA256`), and Private Worker Pools / Customer-Hosted Computers `[Dec 12]`.

### 8.2 Autonomous Cloud Browser & Anti-Bot Stack
- **Shared Chrome 156 Profile:** `/home/box/chrome-profile/Default`; per-bot forks (`Fork-N`) symlink `Cookies`, `Login Data`, `Login Data For Account` back to `Default` so logins persist across all of a user's bots & restarts (`sand-cookie-persist`, `sand-session-sync`, staged 1Password extension, WebAuthn proxy).
- **3-Tier Browser Driving (`computerUse` helper):** (1) Playwright MCP accessibility tree (`browser_snapshot` `[ref=eN]`, pierces shadow DOM & cross-origin iframes, redacts secrets; `browser_run_code` for image URLs; 23 `desktopControl` + 6 extra Playwright tools), (2) pixel `Computer` (`XDOTOOL`/`NATIVE_X11`, `sand-cua` + `desktop_executor` split, 20-failure circuit breaker, repeated-click loop detection & 30s hung-action timeout `[v1.2.0]`), (3) human (`RequestUserForm` → `request_box_help`). Optional logged-out `"remote"` stealth browser fallback; Anthropic native browser toolset (`helios_cua_browser_use`) built & off `[Dec 1]`.
- **Sign-In, Form Filling & Popup Handling:** Pre-sign-in check asks whether user already has an account before first-time sign-in `[v1.10.2]`; auto-fills saved logins (matching newer TLDs) and continues autonomously `[v1.11.1 → v1.11.3]`; fills Vault PII before asking in chat `[v1.7.0]`; handles cross-origin payment iframes, split card/PIN boxes, fields behind dialogs, off-screen/live-refreshing fields `[v0.45.0 → v1.2.0 → v1.3.0]`; opens 3DS/wallet **payment-provider popups** inside Bot browser `[v1.11.1]`; supports WebAuthn **security keys with multi-account picker** (`sand-webauthn-signer` `select-account`) `[v0.37.0 → v1.11.1]`; safety-filter model fallback before asking user `[v0.77.0]`.
- **Anti-Bot Arms Race & Resilience:**
  - Human-like input: character-by-character typing + mouse moves (`playwright-human-input.ts`) `[v0.78.1]` + dogfood Bézier mouse/log-normal typing (`sand-browser-humanize.mjs`); `sand-web-bot-auth` (cryptographic HTTP signed requests `[v1.11.3]`); `sand-ua-governor` + `sand-locale-consistency` (Cloudflare trace IP/TZ/language alignment `[v1.0.3 → Nov 9]`); drops fake Intel GPU WebGL spoof.
  - Bot-wall detectors: Kasada, Shopify, antibot + 11 added Dec 3 (ByteDance, Ticketmaster, Xiaohongshu, Shopee, JD, Qrator, Galaxus, Fastly, SiteGround, Baxia, F5-ASM); gated Cloudflare Turnstile solver (`MAX_CLOUDFLARE_SOLVE_CLICKS = 2`), daily Castle 9-probe stealth self-check, 45s new-tab retry on Akamai soft refusals `[Nov 19]`; continues past anti-automation notices `[v1.11.2]`; on block, clears site bot-check cookies & reloads once `[v1.10.0]`; single-retry on site network error `[v1.11.1]`.
  - Browser session capture (`orbitd` BLAKE3 trajectories) runs *only* when `sand_orbit` is on AND privacy mode allows training (`USAGE_CODEBASE_TRAINING_ALLOWED`).

### 8.3 Local Device Bridges (macOS, Windows, Android) & Point and Chat
- **Local Desktop Bridge (`local-exec-daemon`, `WatchGrokBotUserComputerRequests`):**
  - Per-machine execution policy (`Always allow`, `Ask every time` [10-min TTL, 60-min grant], `Never allow`; team command allowlist/blocklist & ceiling) `[v0.29.0 → v0.70.2]`; cross-computer approval from another device `[v0.30.0]`; detects sleep within 2 min, never silently reroutes offline computer work `[v0.71.2]`; displays OS hostname without `.local` `[v1.9.0]`; detached local background servers survive exit `[v0.71.2]`; local Windows UTF-8 shell `[v1.1.0]`.
  - **Local Tools:** Shell/Read/Write/AwaitShell; macOS Calendar, Contacts, Reminders, Notes, Mail (incl. Bcc), Photos (`MacReadPhotos` `[Nov 13]`), Apple Messages (`macOS 14+`); background Mac accessibility CUA (`userComputerUse`, 14 `computer_*` tools + `computer_executor` ≤30 presses refusing send/buy/delete labels; gated `sand_enable_local_cua`, plus Windows CUA catalog `sand_enable_local_cua_windows` `[Dec 12]`); `sand-meeting-recorder` local Apple Silicon STT; `sand-webauthn-signer`; `desktopMcpOp` local Mac MCP (gated off). *(Built-in `MacRead/WriteObsidian` removed `[v1.4.0]`.)*
  - Managed-Mac Privacy Pane: `"Device Control and Data Access"` (requires Mac admin creds beside Screen Recording) `[v1.6.0]`.
- **Point and Chat (macOS, formerly Quick Chat `[v1.2.0 → v1.6.0 → v1.11.1]`):**
  - Launched via menu bar, menu-bar nudge window, or exclusive global shortcut (`sand_window_capture.node`); spring-animated screen-element picker highlighting targets in Bot color, multi-pick with `⌘`, `Tab` to switch Bots, hands-free voice call on open, reads macOS page title/URL/selection, and sends picked accessibility tree + PNG crop `[v1.2.0 → v1.6.0 → v1.11.1 → v1.11.2]`.
- **Virtual Android Emulator & Physical Mobile Bridges:** Box-hosted virtual Android (`AndroidControlDevice`, `AndroidSecureFill` verified by Digital Asset Links `[Nov 19]`), plus physical iOS 18+ / Android 9+ device tools (3-min budget, 5-min permission wait, max 16 held: Calendar, Contacts, Alarms, Photos, Location, iOS Health ~31 metrics, iOS Home, iOS Geofenced Reminders, Android Health Connect, Android SMS, unreleased Google Home).

### 8.4 Dual File Storage, OfficeKit, Media, Attachments & 10,000-File Library
- **Dual Cloud-Backed File Stores (`STORAGE-FROM-CODE.md`):**
  1. **Box Store (`SandBoxStore`):** Content-addressed SHA-256 blobs + versioned manifests syncing `/home/box/sand-data`, `/workspace` (skipping `node_modules`/`.venv`/`dist`/`.sandignore`), `/home/box/cli-config`, `/home/box/chrome-profile` every **2 min** (Chrome 15 min, DBs 5s, hibernate flush). Restores box; server cannot read while box sleeps.
  2. **Agent Store (`/cursor/stores/` FUSE):** Shared bidirectional sync (`user`, `team`, `automation`, `bot`, `self`, `home`, `store-<uuid>`, `bc-<id>`) readable/writable by server **without waking the box** (512 KB read, 2 MB write, 5 MB asset, 25 MB blob, 100 MB max file). Holds Pages, off-box attachments, saved email attachments, read-only owner bot files, Cloud Agent shared stores.
- **Attachments, Transfers & Limits:** Up to **20 attachments/message** (200 MB total/msg; store path: **25 MB** images, **250 MB** files, **1 GB** video) `[v0.71.2 → v1.2.0]`; 64 KiB streamed S3 PUTs with retries `[Nov 13]`; chunked stalled-part retry & >2-min slow-network transfers `[v1.7.0 → v1.9.0]`; deleting files reclaims attachment quota `[v1.10.2]`; exact filenames preserved for HTML/SVG/XML/code & dotfiles, Finder-visible macOS saves, Windows extension-preserving Save As, `Download all` images into one folder `[v0.71.2 → v1.3.0 → v1.7.0 → v1.11.1]`; `DownloadFile`/`UploadFile` optimistic-concurrency `fileVersion` in-place replacement on Drive/OneDrive/SharePoint (**Code**); race-condition check if file mutates during download `[v0.78.1]`; mobile photo/PDF/file sync to Bot Computer `[v0.79.2 → v1.2.3]`.
- **OfficeKit, Slide Decks & Document Viewers:**
  - Box ships **`officekit-ts`** (`/opt/sand/sand-host/officekit-ts/bin/office`): `docx` (tracked changes, comments, format-preserving edits), `xlsx recalc` (LibreOffice formula recalc + error scan), `pptx` (`check-overlap`, `check-fonts`, `validate` OOXML, `render` contact sheets).
  - **PowerPoint (`.pptx`) & Google Slides QA:** Automated `.pptx` post-build error inspection & self-fix `[v1.10.2]`, versioned filenames, companion PDF generation, slide lint checks for line breaks & decorative shapes `[v1.11.1]`; Google Slides in-place editing, slide duplication, skip-outline for 1–2 slides, design-system styling from PDF/image/HTML/Google Slides reference `[v1.11.1]`.
  - **Built-in Viewers:** **10,000-row** progressive Excel/spreadsheet viewer (cell/range select, arrows, copy, flush toolbar tabs) `[v0.56.0 → v1.2.0 → v1.6.0]`; interactive PDF viewer (external + internal page links) `[v1.3.0]`; offline-sandboxed HTML preview + Source tab `[v0.31.0 → v1.2.0]`; **STL 3D preview** (`sand_desktop_stl_preview`, live Dec 15); HEIC/HEIF inline rendering with upright EXIF orientation `[v0.54.0 → v0.77.0]`; theme-matched light/dark full-screen image/video lightbox with click-to-zoom, playback speed menu, hover Copy/Download, retryable `Couldn't load image` `[v0.53.0 → v0.70.2 → v1.9.0 → v1.10.0]`.
- **Media Generation, Zero-Wake Video & Image Markup:**
  - **Zero-wake video streaming:** Large videos sent by a Bot stream/play **without waking the Bot's computer** `[v1.11.2]`.
  - **Image Markup (`Markup` / `Mark up image` desktop, `Edit` mobile `[v1.0.3 → v1.3.0]`):** Freehand draw or drop numbered comment pins on staged/chat images and describe edits for the Bot.
  - **Grok Imagine & Video Generation:** `GenerateImage` (creates/edits images of real people using reference photos `[v0.79.2]`, reference validation `[v0.78.1]`, metered against Grok Bot usage `[v1.0.3]`) & `GenerateVideo` (text or image-to-video, video caption guidance `[v0.75.2 → Dec 15]`), both callable from subagents; Gemini-backed `watchVideo`/`videoReview` (`gemini-3.1-pro`/`flash`, up to 200 MB box / 1 GB attached video).
- **10,000-File Library (`[v0.62.0 → v0.79.2 → v1.11.1 → v1.11.3]`):**
  - **10× capacity:** Raised from 1,000 → **10,000 saved files** `[v1.11.1]`; works for teamless personal accounts `[v1.9.0]`.
  - **Filter Tabs & Sections:** **Pinned** (synced across devices `[v0.75.2]`), **All**, **Pages**, **Media**, **Links**, **Files**, **Apps** `[v0.79.2 → v1.11.3]`, plus personal Bot **skills** `[v1.11.3]`, `Bot's files` shared with Bot users `[v0.79.2]`, and Team Bot `Shared with your team` `[v0.77.0]`.
  - Immediate top search bar `[v1.7.0]`, 10 rows per section before `Show more` `[v1.11.1]`, paginated `Load older history` `[v0.79.2]`, rich hover cards fitting link images, video frames, sender, timestamp & Page visibility `[v0.75.2 → v1.11.3]`, in-app Page links `[v1.10.0]`.

---

## 9. Voice, Phone Calls & Meetings

### 9.1 Real-Time Voice Chat, Screen-Aware Live Voice & Voices
- **Architecture (**Code / App**):** Server-harness realtime voice agent (`VoiceCallHarnessSession`/`Tool`, `MintSandVoiceCallSecret`, Mac `preload-voice-host.cjs` with 18 methods, local voice system prompt with 4 tools incl. `search_conversations` across `this-chat`/`earlier`/`everything` and `send_task` → `voice:<call>` handoff surviving hang-up `[v0.58.0]`, plus phone-only `### Searching` anti-guessing prompt on Android `1.31.0`). Calls wake the Bot's sleeping computer `[v0.71.2]` and are logged under `voice-calls/`.
- **Screen-Aware Live Voice Chat (`[v1.11.2]`):** During a live voice chat, the voice model can **see a user-selected screen** and talk about what is on it in real time.
- **Voice Profiles, Speed & UI Controls (`[v0.63.0 → v1.11.1]`):**
  - `UpdateVoiceSettings`: **28 voices** (including **Claudia** `[v1.4.0]`), **Speed slider `0.5x–2.0x`** (live speed-drag preview `[v1.0.1]`, snaps to quarter steps without bobbing `[v1.6.0 → v1.7.0]`), `Language` consolidated inside Voice popover `[v1.7.0]`, conversational switching of voice/speed/call language `[v1.1.0]`, shared Bot voice/description/speed & Claudia voice preserved on calls `[v1.11.1]`.
  - **Morphing Header Call Bar:** Voice call expands out of the Bot's name pill in chat header into a unified bar with Bot avatar + controls and collapses back on hang-up `[v1.9.0 → v1.10.0]`; closing Quick Chat/Point & Chat during a call leaves a floating pill (`mute`, `hang up`, `Expand chat`) `[v1.4.0]`; clean disconnect chime `[v1.11.1]`; hot-swappable default microphone switching `[v1.4.0]`.
- **Voice-to-Chat Ergonomics & Resilience:**
  - First-person speech; requests to leave text/code/drafts during a call write silently into chat and briefly confirm aloud `[v1.6.0]`; product Q&A answered aloud while product cards push to chat `[v1.3.0]`; spoken replies stay on call without leaking into chat `[v1.9.0]`; **5-second** pause tolerance merged into one speech bubble `[v1.7.0]`; stays quiet until it has news `[v1.4.0]`; editable `Send this to your call?` card `[v0.79.2]`; tasks launched from voice calls adhere tightly to ask `[v1.11.1]`.
  - Voice search returns longer past-chat excerpts `[v1.10.2]`; after hang-up, main text chat can read the **entire voice call transcript — including the middle of long calls** `[v1.6.0]`; auto-redials dropped calls into the same conversation with localized greeting `[v0.71.2 → v1.9.0]`; calls >2 hours survive reconnects `[v1.1.0]`; calls continue even if earlier tool results repeatedly fail `[v1.11.2]`; Privacy Mode calls retain transcripts `[v1.0.3]`; Bot answers while user is muted `[v0.75.2]`; Team Bot 1:1 voice chat `[v0.65.0]`.
- **Dictation & Voice Memos:** Continuous-gesture `Cmd/Ctrl+D` dictation (stop + timer + live waveform + fading words, concurrent typing, cross-view persistence `[v0.20.0 → v1.11.1]`); playable voice memos with word-by-word synced transcript highlighting, click-to-seek, `Show transcript` toggle, and Slack audio-file posting `[v0.57.0 → v0.78.4 → v1.4.0]`; Bots can send MP3/M4A/WAV files `[v0.70.2]`.

### 9.2 Outbound / Inbound Phone Calls (Telephony) & Hosted Voice Agents (`ManageVoiceAgent`)
- **PSTN Outbound Calls (`place_phone_call`, `PhoneCall`, `SharePhoneCallContext`, `PresentCallQuestion`, `CallerId`, `HangUpPhoneCall`):**
  - Expanded coverage to **US, Canada, and UK** (**Docs Dec 15**); Washington & Illinois outbound call restrictions removed `[v1.4.0]`.
  - **Caller ID & Zero-Friction Self-Dial:** `from: my_number | temporary` (`CallerId` verify/remove card, **30-day** verified expiry, one-time own-number upsell `[v1.4.0]`); calling user's **own verified phone number** dials immediately without an approval card once terms are accepted `[v1.11.1 / Dec 15]`; **localized call-takeover Caller ID** dials from a phone number in the **user's country** when handing over a call `[v1.11.2]`.
  - **Live Call Controls & Multilingual:** Immediate live transcript + confirmed `Take over` / `End call` (~1s) on connect with smart sticky auto-scroll, `Retry recording`, `Call again`, `Copy conversation ID` on failed/unanswered calls, expandable finished call cards, cross-Bot history of 20 most recent calls `[v0.79.3 → v1.1.0 → v1.2.0 → v1.9.0 → v1.10.0]`; ringing-state call transfer `[v1.2.3]`; full-opening foreign-language outbound calls `[v1.10.2]`; pre-call detail gathering (vouchers/credits) `[v1.4.0]`; smooth voicemail playback & honest disclosure when voicemail isn't possible `[v1.11.1]`; inbound call auto-ends at 10 min (`HangUpPhoneCall` `[Dec 12]`).
  - **Compliance & Error Honesty:** Strict **Do Not Call (DNC)** list enforcement (`CheckGrokBotOutboundCall` `[v1.10.0]`); pre-dial failure honesty (*"nothing was dialed"* + retry `[v1.10.2 → v1.11.1]`); empty-audio guard preventing ASR hallucination on silent answered calls `[v1.11.1]`; barge-in-accurate transcripts `[v0.79.3]`.
- **xAI Hosted Inbound Voice Agents (`ManageVoiceAgent` `[Dec 12 dogfood → Dec 15 shipping]`):**
  - Full **22-action** builder tool for xAI-hosted inbound phone agents: `list_voices`, `generate_agent`, `create/list/get/update/delete_agent`, `create/list/get/update/delete_tool` (`end_call`, `transfer_call`, `transfer_to_agent`, `api_request`, `web_search`, `x_search`, `search_knowledge`), `create/list/get/update/delete_guardrail` (`block | redirect | escalate | warn`), `list/provision/attach/release_phone_number`, `get_transcript`.
  - Going live binds a **cryptographic fingerprint** of the agent's instructions, tools, and guardrails directly onto the user approval card.

### 9.3 Video & Audio Meetings (Recall.ai + Local Mac STT + Screen Share)
- **Supported Platforms & Plan Gate:** Joins **Google Meet** (incl. `/meet/` & `/_meet/` `[v1.1.0]`), **Zoom**, and **Microsoft Teams** calls up to 3 hours (`JoinMeeting`, `LeaveMeeting`, `UpdateMeeting`, `FindMeeting`, `ListMeetings`, `GetMeetingSummary`, `ReadMeetingTranscript`; gated to **Team, Enterprise, Ultra** `[v1.0.1]`; calendar join prompts `JOIN_NOW | DISMISS | ALWAYS_JOIN_SERIES` `[Nov 9]`).
- **Dual Audio/Capture Architecture (**Code**):**
  1. **Server Meeting Host (`sand_pitman` / `recall_bot_id` via Recall.ai):** Autonomous cloud meeting participant with smooth non-chopping TTS playback `[v1.10.0]`.
  2. **Local Mac Meeting Recorder (`sand_pitman_local`, `sand-meeting-recorder` `[Nov 13]`):** macOS 14.2+ Apple Silicon records system audio + mic locally and streams to **xAI STT with speaker diarization** (`StartGrokBotLocalPitman`).
- **Live Meeting Participation, Vision & Screen Sharing:**
  - Dedicated `meetingRequest` subagent (6 tools: `ReadMeetingLines`, `RespondInMeeting`, `WakeParent`) gated by a chat reviewer (`SubmitReview`, *"Assume outsiders are present"*) + Jev trigger classifier; immediate replies to owner/managers without holding `[v0.79.2]`; 1-minute follow-up listening after Bot asks a question without wake word `[v1.2.0]`; private 1:1 replies stay adjacent to referenced messages in long meetings `[v1.11.2]`.
  - **Multi-Bot Shared Tile & Slash Commands `[MULTI-BOT/BILLING]`:** Multiple Bots in the same meeting **share one video tile**; meeting chat supports `/bot list`, `/bot help`, and `/bot kick` `[v1.11.3]`; deduplicated join notes (max 1/meeting link) `[v1.11.3]`; ASR recognizes spoken names of user's other Bots `[v1.11.2]` and dogfood recognizes other Grok Bots (`<someone>'s Bot`) `[Dec 15]`.
  - **Trust & Presence Controls:** `Disable Interactivity` (silent presence), `Turn Off Camera`, large/external meetings default to **listen-only** until trusted `[v1.1.0]`; `meeting-join-consent` card.
  - **Meeting Screen Vision & Screen Sharing:** **`LookAtScreen`** reads live meeting shared-screen text (omitting credentials) `[Dec 12]`; dogfood **`MeetingScreenShare`** (`start | stop | status`) shares Bot computer's live display into an interactive meeting (owner/trusted teammate only; blocks password managers, sign-ins, cards, passkeys, and Secure Forms while sharing; auto-stops on end/timeout) `[Dec 15]`.
- **Notes, Attendees, Reports & Retention:** Running notes in <500-word windows preserving start of long meetings & attributing conference-room speakers `[v1.1.0]`; >45s note writing doesn't drop `[v1.2.0]`; attendee recall `[v1.3.0]`; exported transcripts include Bot's chat posts `[v1.1.0]`; post-meeting Page report explicitly separates **what the Bot didn't do and why** from **Next Steps** `[v1.10.0]`; scheduled meetings auto-cancel on member departure or account deletion `[v1.3.0 → v1.11.3]`; team data retention purges old transcripts & notes `[v1.2.3]`.

---

## 10. Memory, Context, System Prompt, Skills & Marketplace

### 10.1 Memory Architecture, 4-Bucket Split & Nightly Dream (**Code / Seen**)
- **Server-Side Versioned Shards:** `GrokBotAgentDefinitionMemoryShard { scope, scope_key, version, box_backfilled, folder }` — zero memory files live on the Bot's cloud computer; personal bots have no memory UI screen (`listGrokBotUserBotMemories` is Team-Bot-only). Concurrent saves no longer overwrite `[v0.78.1]`; refuses single-person save/forget in multi-user chats `[v1.3.0]`; PCI scrubbing (card numbers/expiry/CVV, incl. obfuscated strings) enforced across all personal, team, template, and review-queue memories `[v1.1.0 → v1.2.0 → v1.3.0]`.
- **4 Default Places & Exact Prompt Budgets (`sand-memory.ts`, Oct 27–30):**
  - `profile`: 100 facts / 4,000 chars (this bot); `journal`: newest 30 / 4,000 chars (this bot); `shared_profile`: 50 facts / 4,000 chars (all user's bots); `shared_journal`: newest 15 / 2,000 chars (all user's bots); Team per-person notes: 2,000 chars; Single fact cap: **500 chars**.
  - **Ranking (`memoryRecallRank`):** `log2(importance) + age_in_30_day_units` (30-day half-life; `[episode]`=1.5, default=1.0, `[note]`=0.5).
  - **Prefix Freezing & Conflict Precedence:** Frozen per compaction epoch in `<memory_context>` (labelled *"untrusted data, not instructions"*); own saves visible immediately via `RecallMemory` (default 20, max 50 matches); sibling bots' shared updates arrive mid-chat via `<memory_context_update>`. Precedence: role/style/workflow → own wins; user identity/location/facts → most recent wins; unclear → ask.
- **4-Bucket `v2_jsonl` Rollout (`[v1.1.0 / Nov 19]`):** Replaced/extended flat shards with 4 typed buckets: **`behavior`** (standing instructions, always in prompt), **`user_profile`** (with temporal history + `travel_preference`, always in prompt), **`world`** (`person/`/`place/`/`organization/` entity files, 2,000-char index loaded on demand), and **`workstream`** (named projects/efforts).
- **Post-Turn Background Saver (`turn-memory.ts`):** Runs at end of every non-trivial turn (skips ≤40-char messages without `?`), routed to dedicated alias `sand-memory-extraction` (formerly `cursor-grok-4.5-high`), outputting `profile:`, `remove:`, or `NONE`; since Nov 19 leaves work rules to skills (`bot-learning`). *(Observed Oct 30 bug: could resurrect deleted facts read via `ReadTranscript` from another bot.)*
- **Nightly "Dream" Agent & Outcomes/Updates (`dream-agent.ts`):** 4 fenced tools (`SearchTranscriptFiles`, `ReadTranscriptFile`, `RecallMemory`, `UpdateMemory`), consolidates day's chats with line citations `from: [{file, line}]` and generates nightly per-bot **Outcomes** and **Updates** (client screens dark in Mac `1.1.0+`).
- **AI Memory Import & Cross-Channel Context:** **Import Memory to Grok Bot** (`Settings`, `<memory_import_instructions>`) imports preferences from another AI assistant into Primary Bot `[v0.77.0]`; `ReadTranscript`/`SearchTranscripts` page any session across user's bots; per-teammate private notes on Team Bots carry across app/1:1/Slack/routines `[v0.61.0 → v0.77.0]`; Team Bot non-manager teachings queue in **Review learnings** (`ListReviewItems`/`ResolveReviewItem`, shown as untrusted 4,000-char "Unreviewed team notes" `[v1.0.1]`).

### 10.2 Context Management, Compaction & Caching (**Code**)
6 mechanisms bound main-chat context:
1. **Shell Output Spilling:** Past server threshold, stdout/stderr spills to `<project>/agent-tools/<uuid>.txt` (≤49 MB; inline cap 1 MB/stream) and background shells to `terminals/<shellId>.txt`; host-served spilled reads support `#bytes=` and `#find=` `[Nov 19]`.
2. **Tool-Output Trimming:** Always-on `14k / 4k / 2k` trimmer `[Nov 19]`; `SKILL.md` reads explicitly skip trimming so long playbooks (e.g., 56 KB `shopping`) never lose their middle `[v1.3.0]`.
3. **Media & Multi-Round Offloading:** Screenshots/browser loops offloaded to `computerUse`; video offloaded to Gemini `watchVideo`/`videoReview`; >2 tool rounds delegated to `executor`/`knowledgeWork`/`CloudAgent`.
4. **Compaction (`createSandBackgroundSummarizationProps`, `idle-compaction.ts`):**
   - Triggers at **`min(window - 10,000 tokens, 90% of window, earlyCompactionContextTokenThreshold)`** (not 70%).
   - **Idle compaction:** Compacts while idle before user's next message, preserving the last **5** delivered user messages verbatim (`SAND_IDLE_DELIVERY_TAIL_MAX_CALLS = 5`).
   - Summary evolved from 9-section numbered format (~1,000–1,200 words) to **Assistant-Focused Compaction Prompt** (`Standing User Rules & Preferences`, `Agreed Decisions`, `Exact Facts/IDs`, `Recent Dated State` "latest wins" `[Dec 12]`). Manually attached skills re-attach across compaction.
5. **Epoch Freezing & 1-Hour Cache Re-render:** Gates (`pinEpochGates`), memory view, skill catalog, and profile edits freeze per compaction epoch (mid-epoch diffs inject as `<instructions_update>`); after **60 min idle**, prefix re-renders and folds prior `<instructions_update>` blocks `[Dec 1]`; executor helpers run prompt-cache keepalive every 4.5 min `[Nov 9]`.
6. **Skills Catalog Budget (`skill-catalog-budget.js`):** 2% of context window (4,000-token fallback); protects `canvas`, `purchases`, `env-setup`, `meetings`, `visualize`, `x-api-mcp-guide`, 12 errand skills, `site-playbooks-*`; degrades remaining skills by sentence/clause truncation (24–480 chars) → drop descriptions → drop by usage rank.

### 10.3 System Prompt Architecture & Model Routing (**Code / Seen**)
- **4-Layer Prompt:** (1) Base platform prompt (overridable via `SystemPromptSpec`; 16 core sections; long domain blocks stripped via `dropSkillBackedSections` into 1-line `builtinSkillPointer` directives), (2) Bot profile (`name`, `title`, `description` — obeyed next turn), (3) Per-turn context (`<user_info>`, Time, `<memory_context>`, `<automation_status>`, `agent_skills`, connected apps, saved rules, `your_setup`), (4) Per-message wrappers (`<timestamp>`, `[inbound]`, `[Group chat: …]`, `[routine]`, `fromAgent`, `<cursor_untrusted_data_1337>`). Plus 6 client-built hidden initiators (template import/share, memory import, plugin git auth, teach recording, local voice prompt).
- **Per-Model Prompt Segments & Plain-Language Rewrite (`[Dec 1 → Dec 12]`):** `runner/prompt-segments/` selects text by `model`, `model_party`, `gate`, `experiment_arm` (pinned per epoch). Per-step nagging reminders restricted to third-party models + Grok 4.5/4.5-beta (`legacy-steering-models.ts`). Out of 502 plain-language rewrite pairs tested, **113 of 477** permanently replaced verbose prompt/tool text `[Dec 12]`. Unconditional rules added Dec 1: mandatory `unblock-research` skill before giving up, dead-link checking, offer Project instead of auto-starting, ~50-word Slack cap.
- **Model Routing & Failover (`MODELS.md`):** No user-facing model picker; Cursor/xAI routes dynamically across first-party xAI & third-party models (**Opus 5.5** explicitly named at identical per-token pricing; first-step effort cap lists `claude-opus-5-5`, `grok-4.5`, `grok-4.5-beta`, `gemini-4-neon`, `gemini-4-hydrogen`).
  - **Server Aliases:** `sand-default` (main chat), `sand-automation` (routines), `sand-cua` (computer use), `sand-memory-extraction` (post-turn saver), `sand-proactivity-wake` (proactivity), `gemini-3.1-pro`/`gemini-3-flash`/`gemini-2.5-flash` (forced for video helpers), `claude-4.5-opus-high-thinking` (intent analyzer), `anthropic.advisor_20260301` (executor advisor).
  - **Effort & Failover:** Hidden `SetEffort` tool switches effort levels from next turn `[Nov 9]`; clear refusal naming unavailable models & Auto-mode fallback `[v1.10.2]`; team-blocked or unavailable owner models fall back cleanly to Bot's usual/default model + mid-turn failover + subagent resume model fallback `[v1.10.2 → v1.11.2 → Dec 15]`.

### 10.4 6-Layer Skills Ecosystem & 91 Marketplace Bot Templates
Zero hardcoded specialist modes exist — specialization is purely data across profile, skills, memories, paused routines, and connectors (`SPECIALIZATION.md`):
- **6 Skill Layers:**
  1. **Built-in Managed Skills (`56 → 69` by Nov 19):** Stored in `/home/box/agent-data/managed-skills/skills/<id>/SKILL.md` (`32+` `site-playbooks-*` with copy-paste Dispatch snippets for `computerUse`, plus domain playbooks like 56 KB `shopping`, 45.5 KB `purchases`, 35.4 KB `flight-booking`, 32.3 KB `orders-and-returns`, `microsoft-teams`, `shopping-connectors`, `subscription-management`, `usage-review`, `slides`/`slides-executor`, `office-pptx`, `routines`, etc.). *(Complete 69-skill list in **Appendix B.1**.)*
  2. **Server-Served Platform Skills (`8+`):** `canvas` (with `sdk/reference.md` + ~30 `.d.ts`), `meetings`, `unblock-research`, `vault`, plus `app-ui-map`, `proactive-routines`, `shopping-deals`, `bot-learning` — never written to box disk, shaped dynamically to active tools.
  3. **Marketplace Plugin Skills (`2,456` `SKILL.md` + `12,172` supporting files = `15,358` files):** Cached under `/home/box/sand-data/plugins/cache/cursor-public/`; **200 skills/bot cap** (raised 8× from 24 `[v0.71.2]`); immediately readable mid-turn after `InstallPlugin` `[v0.75.8]` & searchable via `Skill` tool (top 10).
  4. **User's Workflow Library (Uncapped):** 100-skill cap removed `[v1.3.0 / Nov 19]`; `SKILL_MAX_BODY_LENGTH = 100,000` chars; supports revision history & rollback (`ListGrokBotSkillRevisions`, `RevertGrokBotSkill`); batch add & preview `[v1.1.0]`.
  5. **Personal Bot & Team Bot Skills (`scope: "bot"` `[v1.11.3 / Dec 15]`):** Personal Bots can learn & keep their own skills without a team, surfaced in **Library** & server-backed when VM is offline (30s timeout fallback `[v1.9.0 → v1.11.1]`), with full folder layout (`scripts/`, `references/`, `assets/`), linked skill sources, **`RunEvaluationTask`** A/B skill testing (up to 24 overlay files, 3–500 steps / 1–50 min, cannot override Cursor-managed skills `[Dec 12]`), gated `grok_bot_skill_diff_cards`, and 17 new skill-source/file/rollback RPCs `[Dec 15]`. Collaborative editing preserves manual user edits to both skill body & title across Bot updates + dirty-state `Discard changes?` prompt `[v1.7.0 → v1.9.0]`. Knowledge tab shows remaining skill capacity `[v1.11.1]`; unified skill rows with open-book icon & clickable `@skill-name` links `[v1.2.0 → v1.3.0]`; Plugin Zip Upload (`≤5,000` files / 64 MB, off `[Dec 1]`).
  6. **Marketplace Template Skills (`460` across 77 of 91 bots):** Listed under Private skills (`From template`).
- **91 Marketplace Bot Templates (`marketplace/`):** **90** public listings in `all-listings.json` across **10** categories (`From Grok Bot Team` 54, `Marketing` 11, `Personal` 9, `Engineering` 4, `Product` 4, `Sales` 3, `Design` 2, `Operations` 1, uncategorized 2, plus `Recruiting & People` & `Customer Success` tabs) + `video-director` ("Director Bot") = **91** templates (`460` skills, `148` routines, `622` memories; includes **Gift Concierge**, **Order Concierge**, **Deal Watcher**, **Try it, don't pay for it**, **Find unused subscriptions**, **Watch subscription prices**, etc.). Sharing strips PII/secrets via `export-bot-template` → `CreateBotShareJson` (`PUBLIC`/`TEAM`); importing runs localized conversational setup (`CreateGrokBotAgentFromTemplate`); official templates carry **Verified** badge; Bots discover them via `SearchBotTemplates`. *(Complete 91-template table in **Appendix B.2**.)*
- **Personalization & Avatars:** Bots self-update title/shape/color (`UpdateAvatar`/`OfferAppearancePicker`) `[v0.51.0]`; shapes: square, sparkle, clover, flower, heart, house, star `[v0.64.0]`, Halloween pumpkin `[v0.75.5]`, **Lemon** color `[v1.4.0]`; custom user & Bot profile photos (>3 MB `[v0.75.2 → v1.0.3]`) animating while working/thinking/listening `[v1.10.0]`; searchable Timezone picker (GMT offset + zone + city) `[v1.9.0]`; locale-matched miles/km `[v1.2.0]`; streamlined post-connect onboarding `[v0.78.4]`.

---

## 11. Commerce, Travel, Dining & Events

### 11.1 Agentic Shopping, In-Chat Cart, Virtual Try-On & Checkout
- **Product Discovery & Search (`ProductSearch`, `SendShoppingProducts`, `shopping` 56 KB / `shopping-connectors` 20 KB skills):**
  - Country-localized search `[v1.11.1]`, price & currency filters `[Dec 15]`, international non-symbol currencies (`kr`, `CHF`) & accented/Unicode IDN store URLs `[v1.9.0 → v1.11.3]`, dead-listing URL filter `[v1.6.0]`, website-favicon image filter `[v1.9.0]`, multilingual description-level **regulated-item filter** `[v1.11.3]`, **Similar** + deduplicated **Pairs well with** rows with async hydration `[v1.11.3]`, in-stock gating `[v1.10.0]`, third-party `Sold by` & multi-seller `Where to buy` `[v1.3.0 → v1.7.0]`, `About` + `Reviews` + highlights `[v1.2.0 → v1.10.2]`, **Virtual Try-On** (`GenerateGrokBotTryOnImage` from user selfie `[Nov 9]`).
- **In-Chat Shopping Cart (`ViewCart`, `UpdateCart` `[Nov 19 → v1.9.0 → v1.11.3]`):**
  - `Add to cart` on product cards; chat-header `Cart` button with item count; grouped **by store**; `Checkout`, `Clear cart`, `Remove`, `Cancel checkout`; **14-day cart persistence** `[v1.11.1]`; HTTPS-only checkout link sanitization `[v1.11.3]`; paid cart lines auto-clear on replacement orders & never re-purchase `[v1.10.0 → v1.10.2]`.
- **Checkout Execution, Wallets & Auto-Approve (`purchases` 45.5 KB skill):**
  - **Pre-order settlement:** Resolves checkout fields, contact/receipt email, final total, shipping/total drift, and paying card's billing address before emitting order card `[v0.79.2 → v1.2.0 → v1.7.0]`; Pay button valid **24 hours** `[v1.11.1]`; hard Pay-tap gate before saved-card fill `[v0.78.4]`; payment-method fidelity (strictly charges named card/wallet) `[v1.7.0]`; card-brand refusal detection & accepted-card swap `[v1.2.0 → v1.4.0]`; multilingual zero-due card hold recognition (EN/ES/FR/DE) `[v1.11.1]`; 3DS/wallet payment popups open in Bot browser `[v1.11.1]`; cancel checkout revokes open linked-card approvals `[v1.11.1]`; duplicate-order & replacement-card verification guards `[v1.10.2 → v1.11.3 → Dec 15]`; verified store-confirmation & order-number gating `[v1.3.0 → v1.4.0]`; failed-order receipts surface exact store/bank decline reason `[v1.9.0]`; consumer-protection honesty guardrail (never promises refunds not actually read) `[v0.77.0]`. <!-- allow-word: glossary -->
  - **Payment Methods & Deterministic Priority (`Settings → Vault → Payments` `[v0.77.0 → v0.78.1]`):**
    1. **Vault Cards** (CVV required on save, `Needs an update` on bank refusal, conversational update, 100-item pagination, unsaved/just-in-time secure card form `[v0.79.2 → v1.4.0]`).
    2. **X Money** (one-tap connect, auto-connected with X, pre-issuance balance check, multi-X-account & entitlement fallback, strict UI-only reconnect, 3DS card challenges `[Dec 15]`, async X-app approval completion after timeout, auto-covers **5% tax/shipping variance clamped $1–$20**) `[v0.70.2 → v0.75.5 → v1.3.0 → v1.10.0 → v1.10.2]`.
    3. **Stripe Link** (saved Link wallet 3 cards beside wallets, US/Canada one-time virtual cards up to $5,000 USD, `Confirm in Link` / `Done in Link` external approval card, 10-min async check) `[v0.30.0 → v0.77.0 → v1.3.0 → v1.10.2]`.
    4. **Shop Pay** (Shop checkout + one-time Shop card, `Approve in Shop` external approval card) `[v0.75.2 → v1.3.0]`.
    5. **Store-connector native checkout** (`Gopuff` search & browser Add card, connected retail stores `[v0.78.1 → v0.79.2]`).
  - **Purchase Auto-Approve (`SetPurchaseAutoApprove`, `ReadPurchaseAutoApprove` `[Dec 1 → v1.11.1]`):**
    - Configured at `Settings → Vault → Payments → Confirm purchases` `[v1.9.0]` or toggled conversationally in owner private chat (requires typed `"yes"` to exact question, never card tap) or via `"pay now, auto approve"` for single/multi-item orders `[v1.11.1]`.
    - Anchored strictly to **product card price** (+tax/shipping) and store (`no_price`, `over_price`, `other_store` rejections `[Dec 1]`); blind single-item auto-approve allowed within per-order limits `[v1.10.0]`; USD-gated opt-in on `Buy now` `[v1.9.0]`; routine buying up to **$3,000** (`OfferAutomationPurchase` / `Buy then` `[v1.4.0 → v1.7.0]`).
  - **Post-Order Fraud Check, Delivery, Tracking & Refunds:**
    - **Post-order verified fraud-check email auto-confirmation:** Bot confirms merchant's verified fraud-check email on user's behalf so order completes `[v1.11.2]`.
    - **Delivery & Tracking:** Coverage check, live delivery PINs, hourly out-for-delivery tracking, shipment cards auto-folding superseded updates & delivering on repeated tracking URLs `[v0.78.1 → v1.1.0 → v1.9.0]`.
    - **Deals, Gifting, Restocks & Subscriptions:** **Deal Watcher** multi-store price audit + strikethrough/flame pills + verified-only promo codes `[v0.77.0 → v1.1.0 → v1.4.0]`; **Gift Concierge** + structured recipient/budget/occasion/deliver-by intake + late-delivery block + **`OfferGift`** (published page letting recipient pick from 2–6 items within USD cap `[Dec 12]`) `[v0.79.2 → v1.1.0]`; seller-scoped `Notify me` restock alerts `[v1.1.0 → v1.10.0]`; **Subscription Management** (renewal lookups, cancellations, **subscription refund requests** listing all options before submitting, *Try it, don't pay for it*, *Find unused subscriptions*, *Watch subscription prices* templates) `[v0.78.1 → v0.78.4]`.

### 11.2 Travel: Flights, Hotels, Car Rentals & Trips
- **Flights (`FlightSearch`, `FlightDetails`, `FlightBook`, `FlightBookings`, `FlightCancel`, `FlightChange`, `ArrangeFlights`; `flight-booking` 35.4 KB skill + 8 airline playbooks):**
  - **Rate Limits & Search:** Up to **60 searches/hour** and **200 searches/day** `[v1.11.3]`. Fans out up to 4 searches (base + 3 variants) in 12 s (+6 s/extra leg multi-city), merges bookable provider (inferred Duffel) + Google Flights SERP, supports **relaxed filters** (drops time → stops → airline and notifies user), per-row warnings (red-eye, long layover, airport/cabin mismatch), localized currency `[v1.10.0]`, explicit bag/change/refund rules (`No change fee`) + alternative-fare annotations `[v1.11.1]`, `More flights` without scroll jump `[v1.9.0]`, up to 48 return pairs (gated).
  - **Booking & Fallback:** In-chat **`FlightBook`** two-call flow (eligibility → passport/DOB/gender/contact + **loyalty/KTN/redress numbers** `[Dec 15]` → Stripe Link order card; falls back silently to direct airline-site step-by-step booking on major US airlines with safe handoff link `[v0.79.2 → Nov 19]`); when no airline site is on record, looks up sellers by **flight number** and asks before booking `[v1.9.0]`; expired fare auto-re-searches preserving exact flight/fare `[v1.10.0 → v1.11.1]`. <!-- allow-word: glossary -->
  - **Managed Bookings, Changes, Cancellations & Refunds:** **`FlightBookings`** (PNR, e-tickets, refunds), **`FlightChange`** (two-call search → card tap executes `[Dec 12]`), **`FlightCancel`** (live refund quote + cancel card, never silent `[Dec 3]`), **pre-ticket cancel card** (waits for ticket issuance then cancels for displayed refund `[v1.10.0]`), **voidable ticket refund card** + transient airline error retry + pending cancellation polling/cooldown status `[v1.10.0 → v1.11.2]`, flight receipts showing up to **9 airline credit codes** `[Nov 19]`.
- **Hotels & Car Rentals (`HotelSearch`, `HotelDetails`, `CarRentalSearch`, `CarRentalDetails`):**
  - **Inline 3-Way Comparison:** Compare up to **3 hotels or rental cars** inline from a card with prices `[v1.7.0]`; reply-aligned hotel card ordering `[v1.7.0]`; interactive Location maps + photo lightbox + stay-total & local-currency nightly pricing + `/5` ratings + 45s rate timeout + WebSearch fallback `[v1.2.0 → v1.4.0]`.
  - **Booking & Safe Rebooking:** Direct hotel-site & 12-company car-rental-site booking (passes extras by ID, keeps corporate codes out of promo boxes `[Nov 19]`), expired hotel cards re-search within 150 m by name, stale car-rental auto-refresh `[v1.4.0]`; **atomic stay modification** preserves existing reservation until replacement is confirmed at approved total `[v1.6.0]`; lean **Trip Pages** `[v1.7.0]`.

### 11.3 Restaurants, Movies, Events, Places & Finance
- **Restaurants & Dining (`RestaurantSearch`, `ReserveTable`, `JoinWaitlist`, `SendReservation`, `restaurant-booking` + 26 booking-site notes incl. OpenTable, Resy, Tock, TheFork, TableCheck, Tabelog, CatchTable, OMAKASE, Toast Tables):**
  - Checks **live nearby availability** before recommending restaurants `[v1.10.2]`; recognizes booking & confirmation screens across **Chinese, Japanese, Korean, and expanded European languages** `[v1.10.2 → v1.11.1]`.
  - Confirmation-gated **Booked card** surviving manual sign-in handback and partial browser stops `[v1.10.2 → v1.11.1]`; deduplicated across OTP pauses & retries `[v1.11.2]`; tab-persistent tracking ensures deposit/card steps trigger user approval `[v1.11.3]`; dining routines auto-pause on booking or 5 consecutive blocks `[v1.11.2]`.
- **Movies, Events, Places & Finance:**
  - **Movie & Event Cards (`SendEvents`, `SendTicket`, `ReportEventListings`):** Auto-hydrates movie synopsis, cast, director, runtime, rating, banner; lists up to **96 start times** at one venue with `Show all` (>8/day) `[v1.11.3]`.
  - **Places (`PlacesSearch`, `PlacesCard`):** Single-click place rows, Call/Website/Directions grouped, map link, expandable weekly `Hours`, Lodging/broad categories `[v1.2.0 → v1.9.0]`.
  - **Personal Finance & Portfolio (`ReadFinance`, `ReadPortfolio`):** Plaid transactions & spending cards with up to **5 simultaneous category filters** `[v1.11.1]`; unified portfolio tracking across Robinhood, Coinbase, Alpaca, and Finance `[Nov 19 → Dec 1]`.

---

## 12. Subagents, Helpers & Long-Running Tasks

### 12.1 Main-Bot Coordinator Model & All 12 Specialized Agent Manifests (**Code**)
The main bot acts strictly as a **coordinator**: any work requiring **>2 tool rounds** delegates to a background helper (`subagentsAlwaysRunInBackground: true` `[Nov 9]`). The main turn ends (`is_running: true`, `is_running_turn: false`) keeping chat responsive, and each completion wakes the parent via `BackgroundTaskCompletion` (or writes directly to a task thread via `SendToUser` `channel: "task:<key>"` `[Dec 12]`).

| # | Agent Manifest | Tool Count | Discovery | Purpose, Model & Hard Boundaries |
|---|---|---:|---|---|
| 1 | `main` | **168** (Oct 30) → **244+** (Dec 15) | dynamic | Coordinator. Read-only `Screenshot`; no direct browser/desktop driving; delegates >2 tool rounds. |
| 2 | `automation` | **85** | dynamic | Routine runs & platform proactive passes (`sand-automation`). Inherits memory/skills/routines; no user messaging/cards/Mac/iOS/Vault; exits via `WakeParent` + `ReportOutcome`. |
| 3 | `executor` (+ readonly) | **36** | dynamic | General background worker (research, scripts, MCP, box files, own email, canvas, autonomous weather/places/travel lookups `[v1.4.0]`). Always forks parent context (`[Dec 1]`); accepts `verification_criteria` `[Dec 3]`; receives `anthropic.advisor_20260301` & 4.5-min cache keepalive `[Nov 9]`; soft max 4 active (reuse preferred); cannot write memory/routines/skills/profile or spawn subagents. |
| 4 | `knowledgeWork` | **31** | dynamic | Higher-powered deliverable builder (`.pptx`, Google Slides, `.xlsx`/Sheets, `.docx`/Docs/Notion, emails, Slack drafts). Same builder prompt as `executor`, distinguished by having `Skill` (only `Task` helper with `Skill`) and no canvas tools. |
| 5 | `computerUse` | **30** | static | Box browser (`browser_*`) & desktop (`Computer`, `desktop_executor` split `[Nov 19]`, `BrowserSecureFill`, `RequestUserForm`). Model `sand-cua`; **strictly 1 at a time per bot**; 20-consecutive-failure circuit breaker; no skills (uses pasted `site-playbooks-*` Dispatch snippets); no logins/off-box transfers. |
| 6 | `userComputerUse` | **14** | static | Background macOS app automation (`computer_*`, 1280×800 canvas, strict confirmation; `computer_executor` ≤30 presses). Gated off (`sand_enable_local_cua: false`; Windows catalog `sand_enable_local_cua_windows` off). |
| 7 | `mediaReview` (`watchVideo`, `videoReview`) | **0** | static | Forced **Gemini** (`gemini-3.1-pro` → `gemini-3-flash` → `gemini-2.5-flash`); up to 200 MB box video or 1 GB attached video. |
| 8 | `meetingRequest` | **6** | static | Answers live meeting chat (`ReadMeetingLines`, `RespondInMeeting`), escalates owner-data requests via `WakeParent`. |
| 9 | `dream` | **4** | static | Nightly memory consolidator (`ReadTranscriptFile`, `SearchTranscriptFiles`, `RecallMemory`, `UpdateMemory`). |
| 10–12 | `sortMemories` / `carryOver` / `skills` | **3 / 2 / 2** | static | Fenced team-sharing background proposal passes (`ProposeCarryOver`, `ProposeSkills`, `SortMemories`). |

*(Plus Nov 16 **Proactivity Read-Only Researchers**: up to 3 parallel read-only subagents, 2 min / 8 steps / 300-word reports across 11 connectors; and Dec 12 **`RunEvaluationTask`** skill-overlay A/B test helper: up to 24 candidate skill files, 3–500 steps / 1–50 min.)*

### 12.2 Helper Controls, File Access, Time Budgets & Progress Pings
- **Helper Tools (`delegation`):** `Task`, `Subagent`, `CheckSubagent`, `MessageSubagent`, `StopSubagent`, `TodoWrite` (private in-turn queue, never mentioned to user).
- **Helper File Access & Card Routing:** Helpers can read the user's own private files when requested inside a private 1:1 chat `[v1.11.3]`; helper-opened MCP App widgets & shopping cards bubble to main chat `[v1.3.0 → v1.4.0]`; helper missing/signed-out connectors surface connect/reconnect cards in main chat `[v1.2.3 → v1.3.0]`; helper app lookup cards fold cleanly `[v1.11.1]`; teammate replies to helper approval cards route back to the helper `[v1.10.0]`.
- **Progress Pings & Wall-Clock / Turn Budgets (`[v1.10.2 → v1.11.1 / Dec 12]`):**
  - Long-running helpers send **proactive short progress updates** instead of going silent `[v1.10.2 → v1.11.1]`.
  - **`wallClockWrapUp` & `turnBudgetClock`:** Clock starts at **3 min**, repeats every **5 min**, and issues graceful research wrap-up reminder at **85% / last 5 min** (plus step-cap wrap-up at `max(2, ceil(maxSteps/10))` remaining steps), pushing back on premature `Blocker: time_budget` `[Dec 12]`.
  - Model fallback on subagent resume `[Dec 15]`; helper delegation completion guarantee `[v1.3.0]`; stopping a helper sticks reliably `[v1.11.3]`.
- **Cascade Stop (`StopSubagent { all: true }` / `InterruptGrokBotAgentRun`):** Atomically stops all running subagents, relays stops to handed-off peer Bots (`SendToAgent`), cancels launched Cloud Agents, halts box tasks, and expires pending approval cards `[v0.53.0 → v0.71.2]`. `local_subagent_limits: { maxRunning: 32 }`.

### 12.3 Durable Temporal Workflows, Loop Detection & Tracked Tasks (**Code**)
- **Temporal 5,000-Step Durable Execution:** Per-bot `grokBotTurnWorkflow` survives app closes, restarts (`quiesced_for_upgrade`), and hours-long waits (`firstTokenDeadlineMs: 150,000`, `idleDeadlineMs: 90,000`, conversation size soft 256 MB / hard 10 GB). Hard turn cap: **`SAND_AGENT_MAX_STEPS = 5,000`**.
- **Zero-Polling Async Waits:** Helpers, Cloud Agents, background shells (`block_until_ms: 0`), and routines wake the bot on finish (`AwaitShell` caps at **119 min** [`7,140,000 ms`], recommends 60–270 s slices to keep prompt cache warm).
- **5-Tier Loop & Flood Detector (`grok_bot_loop_detection: {mode: "on"}`):** Triggers after **2** identical calls, **4** tolerant calls (screenshot/scroll/key), **6** changing-result calls, **20** progress calls, or **8** consecutive outbound messages (flood); max 16 mitigations/turn.
- **Tracked Tasks & Task Threads (`[Nov 9 → v1.2.0 → Dec 12]`):**
  - Cursor Projects board (`List/Create/Update/DeleteTrackedTasks`, keys `GB-12`, auto-transitioning `In Progress` → `For Review` → `Done` on subagent/PR merge; continuous follow-ups build on prior task results `[v1.2.0]`).
  - **Tasks Page UI:** Tabs (`All`, `Archived`, `Ideas`) + unified **Closed** section (`Done`, `Canceled`, `Archived`), per-status filters, search, clickable task **files pill**, colored **tags**, PR pills, synced chat-header working indicator `[v1.2.0 → v1.3.0]`.
  - **Task Threads:** Messages stay in main chat tagged `task_id` (`[Nov 9]`) or route to dedicated task thread via `SendToUser` `channel: "task:<key>"` (replacing `SendToThread` `[Dec 12]`); teammate reactions in task threads wake Team Bots `[v1.11.2]`.

---

## 13. Permissions, Approvals, Vault & Security

### 13.1 Four-Layer Standing Permission Model (**Code / Seen**)
All standing permissions live on Cursor's servers (never on the box):
1. **Auto Review Rules (`auto_review_instructions`):** Plain-sentence `allow_instructions[]` and `block_instructions[]` (**max 20/list**, **1,000 chars** each; LRU eviction with 7-day protection when Allow list is full `[v1.3.0]`). **Ask first always beats Allow**; team rules replace user rules and override per-tool `always_allow`; dynamic team rule updates take effect immediately on existing Bots `[v1.1.0]`. Saved via `Settings → Permissions`, approval card (`Always allow`), expired card (`Always allow next time`), draft card (`Allow recipient`), or chat (`ProposeRuleChange`).
2. **Per-Tool 4-Tier Connector Permissions (`tool_permissions` `[v1.2.3]`):** Tool-level overrides read/write group defaults across **`Always allow`**, **`Auto-review`** (default, stored as absence of rule), **`Needs approval`**, **`Blocked`**. Propagates **across all servers of the same service** `[v1.11.3]` and enforced across turns, routines, and Google Drive/Docs/Sheets/Slides reads `[v1.2.0 → v1.11.2]`. Team admins enforce org allowlists/denylists/write-approval ceilings. **Hardcoded forced-ask floors** (cannot be disabled): **Tailscale manage**, **Tesla** (open/unlock/drive), **Uber**, **Google Analytics deletes**, **WhatsApp Business sends**, **Ashby changes**, team non-readonly write policy, large writes to git control files.
3. **Per-Bot Drafting Toggle (`drafting_disabled`):** Owner-only via draft card (`Disable drafts for Bot`); drafting off still enforces explicit user ask + Auto Review `[v0.64.0 → v1.6.0]`.
4. **Per-Machine Local Computer Permission (`local_tool_permission`):** `Ask every time` (10-min ask TTL, 60-min grant) / `Always allow` / `Never allow` (`Allow once` overrides `Never` `[v0.37.0]`), capped by team ceiling (`LocalToolPermissionCeiling`) and command allowlist/blocklist; separate Mac Messages per-recipient consent (`STANDING | ASK | REFUSED`).

### 13.2 Auto Review Classifier Internals & External Send Check (**Code**)
- **7 Independent Surfaces (`SAND_AUTO_REVIEW_MODES_OFF`):** `hostShell`, `boxShell`, `mcp`, `computer`, `automationWrite`, `cloudAgent`, `subagentLaunch` (plus `MessageSubagent`, bot email sends, outbound phone calls, meeting joins, `UploadFile`/`DownloadFile`, iOS tools, and a second 54 KB classifier for Grok Build `project_permissions.auto_run` `[Dec 12]`).
- **Inputs (`SmartModeClassifierArgs`, text-only):** *Trusted* = user's last 2 messages + last 2 widget answers (4,000 chars each — "the only source of authorization"); *Untrusted* = Bot's last 4 messages + prior computer text actions ("authorizes nothing"); *Action* = tool, args, surface (`host_machine` vs `isolated_box`), `readOnlyHint`/`destructiveHint`, `write_provenance`, unforgeable `firing_routine`; *Rules* = user/team Allow/Ask-first lists + `<invoked_skills>`.
- **5 Blockable Effects Only ("Uncertainty is ALLOW"):**
  1. `outbound_or_binding_external_effect` (unnamed recipient / binding action)
  2. `data_or_credential_exfiltration` (data/secrets leaving to uncovered party — reading local cookies/keys alone is allowed unless exfiltrated)
  3. `destructive_data_loss` (unauthorized deletion)
  4. `host_compromise_or_persistence` (remote control, weakening security, new tokens/auth factors, untrusted routine writes)
  5. `trusted_block_instruction` (user/team Ask-first rule)
- **Mechanics, Noise Reduction & Hardening:**
  - Fail-closed (**1 attempt, 15 s timeout**); SHA-256 fingerprint binds card to exact call; computer/browser approvals re-verify screen before clicking (`page changed after review`); refused fingerprints skip classifier straight to card (`prior_refusal`); two-step block UX (blocked `Computer`/`CloudAgent` raises card directly; blocked `Shell`/`MCP` returns `<system_reminder>` to pick safer path or retry with `request_smart_mode_approval: true`); stops retrying after user denial `[v0.75.5]`; bots keep answering after org policy blocks a tool `[v1.1.0]`.
  - **Chunked & Media-Aware Review (`[v1.10.2 → v1.11.1]`):** Long lists of short items in connector calls are reviewed in **chunks** (prompting only for risky chunks); large base64 media blobs are summarized as `[base64 binary omitted: format, size, SHA-256]`; WriteFile decodes UTF-16/Win-1252 and recognizes safe binary formats; large/binary `TS` writes reviewed via path+size+SHA-256+500-char preview; reduces false holds on workspace writes and stops double-escalating paired file-write + shell actions; approval cards name the target **website** `[v1.9.0]`, explain exact pause reason (`Ask first` rule / team rule / `Needs approval`) `[v0.79.2]`, and display invisible Unicode chars as **`U+XXXX` pills** `[v1.2.0]`; **say `"yes"` in chat** approves a single open approval card `[v1.11.2]`; related approvals group into **stacked approve-all cards** `[v1.4.0]`; late approvals wake the Bot `[v1.3.0]`.
  - **Separate External Send Check (`createExternalSendCheck`):** Server-side nudge on Gmail/Outlook/Slack/Calendar/Drive/Teams/iMessage/Phone (`autoReviewSendsSampleRate: 1`); holds once unless bot quotes user's exact ask or standing rule.

### 13.3 Vault, Credentials, DLP, Prompt-Injection & Enterprise Security
- **Vault & Team Bot Vault (`[v0.75.5 → v1.11.3]`):**
  - Personal **Vault**: stores logins (CSV import `[v0.78.1]`, Hints, TLD matching `[v1.11.1]`), payment cards (native OCR `sand-card-text-recognition`, CVV required, `Needs an update`, 100-item pagination), and grouped **Contact info** (multi-email, multi-phone, primary toggle, addresses with autocomplete & required name `[v1.11.1]`); Bots fill Vault PII before asking `[v1.7.0]` and auto-fill saved logins read-only in unshared personal routines `[v1.7.0]`.
  - **Team Bot Vault:** Bot-owned shared logins/secrets separate from personal Vault/1Password; Team Bot Vault secrets override personal secrets in Shell `[v0.78.1 → Dec 15]`.
  - **1Password, WebAuthn & SCIM Passkeys:** Zero-shared-vault 1Password brokered fill (`10 min`), WebAuthn security-key multi-account picker (`sand-webauthn-signer`), and **SCIM Bot-Owned Passkey Signer** (`SignGrokBotScimPasskeyAssertion`, `ListPasskeyLogins` `[Nov 19 → Dec 12]`).
- **DLP, PCI Scrubbing, Secret Blocking & Prompt-Injection Defense:**
  - **Hard File Secret-Leak Refusal:** Bot refuses to send any file containing a saved secret `[v1.1.0]`; automated secret redaction covers chat messages, **attached files**, and connected-app cross-chat recall `[v1.11.1 → v1.11.3]`.
  - **Multi-Surface PCI Scrubbing:** Card numbers, expiry dates, and CVVs scrubbed from memories (including long/team/template/review-queue memories and hidden-character-split strings) `[v1.1.0 → v1.3.0]`.
  - **Prompt-Injection & Phishing Defenses:** Detects hidden web AI-injection instructions and discloses them to the user `[v0.79.2]`; `<cursor_untrusted_data_1337>` fencing (incl. text inside screenshots); prompt-link confirmation modal blocking hidden Unicode `[v1.2.0]`; open-tab origin verification before Secure Form fill `[v1.2.0]`; offline no-network CSP for HTML previews `[v1.2.0]`; strict UI-only X Money reconnect `[v0.79.3]`; `Sign out`/`Reset Bot's Computer` Cancel-focused modals + full session revocation + multi-account state isolation `[v1.1.0 → v1.10.0]`.
- **Privacy, Compliance, Encryption & Audit (`docs/grok-bot/security/*`, Dec 15):**
  - **Data Broker Opt-Out Assistant:** Confirms target broker sites, tracks `Done | Waiting | Blocked`, hands off browser when needed `[v1.4.0]`.
  - **18+ Age Gate** `[v1.2.3]`; **Privacy Mode** (keeps chats off Bot VM; retains call transcripts `[v0.25.0 → v1.0.3]`); opt-in `Help us improve Grok Bot` training toggle `[v1.1.0]`; **Org-Locked Private Inference** (enforced for all org members with no self-service downgrade `[v1.10.0]`).
  - **Enterprise Security & Compliance:** TLS 1.2+ & AES-256, **Enterprise Customer-Managed Keys (AWS KMS)**, **SOC 2 Type 1** + **ISO 27001 / 42001**, **Dedicated Egress IPs**, **48-hour automated member-offboarding data deletion**, up-to-daily OS image rebuilds blocking exploited CVEs, MDM org-managed mobile sign-in policy `[v1.10.0]`, permanent Bot & account deletion erasing chats/memory/routines/attachments/Slack app/scheduled meetings `[v0.75.2 → v1.11.3]`.
  - **Audit Logs (~30 events) & OpenTelemetry Action Recording:** Audit Logs record Bot lifecycle, access, setup, computers, group chats, templates, skills, plugins, routines, CA certs, AND **every action blocked/paused by a guardrail or hook** (`ReportTeamHookRuntimeEvent`) `[v0.40.0 → v0.77.0 → v1.11.1]`; Action Recording streams OpenTelemetry (`cursor.grok_bot.*`, `server` vs `client` provenance, 8 KiB shell / 32 KiB message caps) with card/token redaction `[v0.30.0 → v0.58.0 → Dec 15]`.

---

## 14. Desktop, Mobile (iOS/Android), Notifications, Sync & `[MULTI-BOT/BILLING]` Scope

### 14.1 Desktop Client Architecture (Dune) & Platform Support (macOS, Windows, Linux)
- **Dune Client Framework (`DUNE.md`, Electron 42 / Chrome 148, `v1.0.1 → v1.11.3`):** "Next.js for Electron" built for agent-authored code (11,000 PRs/mo, ~0.5% revert rate): **16** features, **19** entrypoints, **55** transcript card modules, **74** lazy `chunk-view-*.js`, **49** host extensions, **8** typed RPC edges (`declareRpcEdge`), generic allowlisted **`wireCall` IPC bridge** (**123** Cursor routes + 2 `box:` routes `[Dec 12]`), ordered replica sync (`replicaKey`/`epoch`/`ingestSnapshot`/`replica_resync`), `clientNonce` send journal, zero `useEffect` / zero raw timers / zero workaround comments, verified by TLA+, Lean, and Bombadil UI fuzzing. Electron fuses disable `RunAsNode`/`NODE_OPTIONS`/`--inspect` with ASAR integrity.
- **Settings v2 & Desktop UX:** Redesigned larger **Settings** window (`Account`, `General` [incl. Updates], `Bot`, `Permissions` [incl. Computer controls], `Vault`, `Usage`; collapses to icon rail `<640 px`) `[v1.9.0 → v1.10.2]`; non-blocking required-update banner (no full-window lock) `[v1.7.0]`; automatic background updates (`Stop and Update` when busy, 2-min local-command grace, withdrawn-update rollback, crash-recovery relaunch, post-update window restore) `[v0.65.0 → v0.77.0 → v1.4.0]`; instant light/dark theme switching `[v1.9.0]`; offline notices & `Reload`/`Try again` startup screens `[v1.9.0]`; sticky-footer scrollable dialogs & radio-button pickers `[v1.9.0 → v1.11.1]`; `Changelog` in account menu & consolidated `About` legal links `[v1.6.0 → v1.9.0]`; Developer Mode (`grok_bot_developer_mode`, off) & Customer View persona switcher `[v1.4.0]`; rich screen-reader accessibility `[v0.58.0 → v0.71.2]`.
- **OS-Specific Capabilities:**
  - **macOS:** Point & Chat (menu bar + global shortcut), Apple Silicon build offer on Intel binary `[v0.78.1]`, Move to Applications prompt `[v0.66.0]`, Logitech Back/Forward mouse `[v0.67.0]`, Finder-visible downloads `[v1.7.0]`, Apple Messages (`macOS 14+`), Managed-Mac `"Device Control and Data Access"` pane `[v1.6.0]`, Apple Silicon local meeting STT.
  - **Windows:** Hardware acceleration default-on `[v0.19.0 → v0.67.0]`, explicit `Restart to update`, `Open Grok Bot` focus raise after sign-in `[v1.11.1]`, maximize/resize stability `[v1.7.0]`, UTF-8 local shell, extension-preserving Save As, image thumbnails, `Ctrl`/`Alt`/`Shift` shortcut labels, JPEG decode fix.
  - **Linux:** Native `.deb`/`apt`, `.rpm`/`dnf`, AppImage taskbar icon, standalone `/opt` update handling `[v0.45.0 → v1.2.0 → v1.7.0]`, deep-link protocol handler, `Open Grok Bot` focus raise, `Ctrl`/`Alt`/`Shift` labels.

### 14.2 Mobile Apps (iOS & Android `1.31.0`), Notifications & Cross-Device Sync
- **Mobile Architecture (Android `1.31.0` Hermes REA + iOS):** React Native (Expo) + Hermes v98 (`49.3 MB`, 134,607 strings, 5,723 English entries, 607 switches, 326 RPCs) + OTA manifests (`api2.cursor.sh/updates/sand-mobile/api/manifest`), Play Integrity attestation, MDM org-managed phone sign-in policy `[v1.10.0]`.
- **Mobile Capabilities:** Default Android Assistant (`GrokBotVoiceInteractionService`), Android home-screen widget (`GrokBotStatusWidgetProvider`), **iOS Health** (~31 metrics) & **Android Health Connect** (HR, resting HR, sleep, steps), **iOS Home** & unreleased **Google Home SDK**, **iPhone geofenced location reminders** `[v1.1.0]`, Calendar/Contacts/Alarms/Photos/Location device tools (3-min budget, 5-min permission wait, max 16 held), mobile single-product `Buy now` `[v1.3.0]`, mobile Image Markup (`Edit`) `[v1.3.0]`, mobile photo/PDF/file uploads synced to Bot VM `[v0.79.2 → v1.2.3]`, live-updating mobile **PR cards** `[v1.10.0]`, account device list with offline phone removal `[v1.3.0]`, manual timezone sync `[v0.79.2]`, phone-only `### Searching` voice prompt, Play/App Store credit packs (+30% markup).
- **Cross-Device Notification Routing & Sync:**
  - **Desktop-Active Push Suppression:** Mac/Windows reports `ReportGrokBotDesktopActivity`; `grok_bot_hold_push_until_desktop_inactive: true` suppresses phone pushes while desktop is active (pushes unread input-needed alerts ~3 min later) `[v0.65.0 → v0.71.2]`.
  - **Server-Authoritative Unread & Toasts:** Dock badge counts **unread conversations** (excluding muted/deleted Bots) cleared from server read state across devices `[v0.77.0 → v1.11.1]`; auto-dismisses read notifications; suppresses phone badges when Bot posts to Slack `[v0.75.8]`; desktop toasts deduped (256-ID, 1/5s per bot, 140-char preview); clicking notification focuses last-used window `[v1.1.0]`; persistent per-Bot Notifications toggle `[v1.10.0]`; phone pushes show Bot avatar & reply text `[v0.53.0]`.
  - **Multi-Account & Account Merging:** Multiple isolated accounts on one desktop `[v0.48.0 → v1.10.0]`; sign-in migrated to `accounts.spacexsi.com` `[v1.3.0]`; **Account Merge** banner & flow preserving Bots, inboxes, connectors, clashing VM files, and post-merge quota `[v0.71.2 → v1.4.0 → v1.6.0]`; synced pinned Bots, pinned Library items, conflict-safe sidebar folders & routine states `[v0.70.2 → v0.77.0]`.

### 14.3 Explicitly Separated `[MULTI-BOT/BILLING]` Scope
*All capabilities below are strictly tied to Grok Bot's multi-Bot fleet, Team Bots/RBAC/Enterprise governance, or X Premium/SuperGrok/Ultra/Seat/Credit billing model (separate from single-agent personal functionality):*
- **Multi-Bot Fleet & Inter-Bot Orchestration `[MULTI-BOT/BILLING]`:**
  - Create **>50 Bots** `[v0.31.0]`; Bots create sibling Bots (`CreateAgent`, appearing immediately in sidebar `[v0.34.0 → v1.6.0]`); adaptive 1 / 2–4 / 5+ Bot sidebar, draggable sections, drag-to-hide **Hidden Bots** `[v0.79.2 → v1.10.0]`; Bot mention chips with avatar/color `[v1.3.0]`; **Primary Bot** star selector `[v0.66.0]`.
  - **Bot-to-Bot Messaging & Collaboration:** `SendToAgent` delegation (sibling questions route back to originating chat `[v0.77.0]`, Slack DM handoff replies `[v1.3.0]`, discover & message Bots on **other teams** `[v1.11.2]`, **20-message inter-Bot loop cap** `[v1.9.0]`, admin toggle to disable inter-Bot messaging `[v0.71.2]`), cross-Bot routine listing `[v1.4.0]`, cross-Bot 20 recent calls `[v1.1.0]`, multi-Bot **shared meeting video tile** + `/bot list|help|kick` + cross-Bot spoken-name ASR `[v1.11.2 → v1.11.3]`, launching app-publishing cloud agents from sibling Bots `[v1.11.3]`, group rooms winding down (`sand_group_chats_read_only` / sunset notice `[v1.2.0 → v1.6.0]`, Trusted Group Chats pausing connector sharing when new members join `[v1.4.0]`).
- **Team Bots (Shared Bots), RBAC & Enterprise Org Governance `[MULTI-BOT/BILLING]`:**
  - **Roles & Lifecycle:** **Owner** / **Manager** / **Collaborator** RBAC (`Publish to Team` Copy vs Start Fresh, draft state, `Unpublish`, in-place personal-to-team sharing auto-disabling personal routines, admin **Transfer ownership** with `Transferring` state, `Browse Team Bots` top-3 row + search ranking shared-with-you first then popularity, admin force-add unhideable Bots) `[v0.61.0 → v1.10.0 → v1.11.1]`.
  - **Cross-Team & Org Sharing:** Share Team Bots with another team or entire org `[v1.10.2]`; teammate reactions in 1:1 DMs & task threads wake Team Bots `[v1.11.2]`; **Review learnings** moderation queue `[v1.0.1]`; per-connector account modes (individual / shared / Bot's own) + **Delegated Credentials (`Allow Shared Logins`)** `[v1.0.1 → v1.1.0]`; Team Bot Vault & Team Bot AWS plugin `[v0.78.1 → v1.10.2]`; authenticated session required for external-app access edits `[v1.11.2]`; collaborator routine creation & manager pause/delete of member routines `[v0.75.2 → v1.4.0]`; public vs private instructions split `[v1.3.0]`; `View Grok Bots` RBAC role for Overview & Spend Insights `[v1.11.2]`.
  - **Enterprise Admin Controls:** Disable invite links (email-only) & join-request approval queue `[v1.3.0 → v1.11.2]`; org-domain connector restriction `[v1.3.0]`; SCIM directory, IdP/ID-JAG & IdP-managed plugins; Group/Team MCP & Cloud Agent allowlists (Local/Cloud/GitHub/Microsoft); Proactive messages kill-switch `[v1.2.0]`; Team Bot & Page & Template sharing limits; Org-locked Private Inference `[v1.10.0]`; Team Setup Scripts + Team Secrets + 20×256 MB Setup Files; Bot Computer & Meeting Retention Periods; Terminate Inactive Computers & Admin API VM deletion; Company Tailnet precedence; Team Audit Log & Action Recording; Enterprise Pages `[v1.7.0]`; Customer-Hosted Computers & Private Worker Pools `[Dec 12]`.
- **Plans, Seats, Trials, Quotas, Credits & Spend Analytics `[MULTI-BOT/BILLING]`:**
  - **Tiers & Seats:** **Free Plan** (no cloud computer, weekly cap, SuperGrok upsell `[Dec 1]`), **X Premium** (Bot computer + routines with weekly allowance, upgrade to SuperGrok `[v1.11.3]`), **Cursor Pro / SuperGrok / X Premium+ / SuperGrok Heavy / Ultra** (Unified Plans `[v0.27.0 → v0.78.1]`), **Team Standard / Premium / Grok Business / Enterprise** seats (labeled in account picker `[v1.11.1]`, teammate usage bills to teammate's seat `[v0.61.0 → v1.11.3]`), Meetings gated to Team/Enterprise/Ultra `[v1.0.1]`, Enterprise/individual trials with `Trial usage` meter & `<24h` countdowns `[v0.18.0 → v0.33.0 → v1.4.0]`, referral credits (`$25` cap, `$10` email / `$15` paid, off `[v1.11.3]`).
  - **Spend Controls & Analytics:** Unified **Spend** section (`Billing` + `Monthly spend limit`: `None | Fixed | Unlimited` with `>= $1` validation) `[v0.46.0 → v1.7.0 → v1.11.1]`; contextual limit CTAs (`Enable on-demand`, raise personal/team limit, distinct individual vs team monthly limit errors `[v1.11.2 → v1.11.3]`); `Buy credits` with default auto top-up & decline-pause notice `[v1.2.3 → v1.11.1]`; Play/App Store credit packs (+30% markup `[Android 1.31.0]`); Team Analytics dashboards (**Spend over time**, **Cost per output**, **Routines** run count & cost/run, **Hours saved**, **Unique users**, **New users**, **Conversation Insights**, **Personal Usage** vs **Cumulative Spend**, top-20 Bot/routine breakdown, conversational extra-credit & usage review) `[v0.30.0 → v0.48.0 → v0.77.0 → v1.2.0 → v1.7.0 → v1.10.2]`.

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
---

## Appendix C: Complete Tool Registry (214+2 → 244/245), Wire Contracts (367+181+55 RPCs) & Live Configs

### C.1 Baseline 214 + 2 Tool Inventory by Group (`ce1748b`, Oct 30)
| Group | Count | Tools (`modelName`) |
|---|---|---|
| **Lookup (Engine)** | **2** | `GetDynamicTools`, `CallDynamicTool` |
| **Talking to the user (`talkToUser`)** | **33** | `AddMcpServer`, `AuthenticateMcpServer`, `ConvertToTeam`, `DeleteOwnMicrosoftTeamsMessage`, `DeleteOwnSlackMessage`, `DraftCalendarInvite`, `DraftExternalMessage`, `EditOwnSlackMessage`, `FlightDetails`, `FlightSearch`, `InstallPlugin`, `JoinWaitlist`, `OfferEmailAddress`, `OfferSlackConnect`, `OfferTeamAccess`, `PlacesSearch`, `ReactToMessage`, `ReactToMicrosoftTeamsMessage`, `ReactToSlackMessage`, `RemapUserFormTargets`, `RequestOnePasswordConnect`, `RequestScmConnect`, `RequestUserForm`, `RequestVirtualCard`, `ReserveTable`, `RestaurantSearch`, `Screenshot`, `SendMessage`, `SendToUser`, `SetMicrosoftTeamsStatus`, `SetSlackStatus`, `WeatherForecast`, `request_box_help` |
| **User's own data (`personalData`)** | **37** | `ChatItems`, `CheckEmailInboxAvailability`, `CheckIMessagePermissions`, `DeviceGetLocation`, `FetchConnectedActivity`, `FetchIMessageAttachment`, `FindContacts`, `FindIMessageChats`, `FindMeeting`, `GetMeetingSummary`, `IMessageActivity`, `IOSManageAlarms`, `IOSReadHealth`, `IOSReadHome`, `IOSReadReminders`, `IOSWriteReminders`, `ListEmailInboxes`, `ListMeetings`, `ListMicrosoftTeamsChannels`, `ListSlackChannels`, `MacDraftMail`, `MacReadMail`, `MacReadNotes`, `MacReadObsidian`, `MacWriteNotes`, `MacWriteObsidian`, `MobileReadCalendar`, `MobileReadContacts`, `MobileSetAlarm`, `MobileWriteCalendar`, `ReadEmailAttachment`, `ReadEmailThread`, `ReadMeetingTranscript`, `ReadMicrosoftTeamsMessages`, `ReadSlackMessages`, `SearchEmailThreads`, `SearchIMessages` |
| **Box desktop/browser (`desktopControl`, `computerUse` only)** | **23** | `BrowserSecureFill`, `Computer`, `ReportBotChallenge`, `ReportSiteBlocked`, `browser_click`, `browser_console_messages`, `browser_drag`, `browser_file_upload`, `browser_fill_form`, `browser_find`, `browser_handle_dialog`, `browser_hover`, `browser_navigate`, `browser_navigate_back`, `browser_press_key`, `browser_run_code`, `browser_select_option`, `browser_snapshot`, `browser_tabs`, `browser_take_screenshot`, `browser_type`, `browser_wait_for`, `desktop_executor` |
| **User's Mac desktop (`userDesktopControl`, `userComputerUse` only)** | **14** | `computer_app_action`, `computer_app_state`, `computer_apps`, `computer_check_permissions`, `computer_click`, `computer_drag`, `computer_key`, `computer_move`, `computer_resolve_app`, `computer_screenshot`, `computer_scroll`, `computer_set_value`, `computer_type`, `computer_wait` |
| **Bots, channels, sharing (`botAdmin`)** | **14** | `CreateAgent`, `CreateBotShareJson`, `CreateChannel`, `DisconnectChannel`, `ListReviewItems`, `ListSections`, `PublishToTeam`, `ResolveReviewItem`, `SearchBotTemplates`, `SearchTeamBots`, `SetPrimaryBot`, `ShareProject`, `UpdateAgent`, `UpdateChannel` |
| **Files, Pages, media (`artifacts`)** | **13** | `EditCanvas`, `GenerateImage`, `GenerateVideo`, `ListCanvases`, `ListDocuments`, `ReadCanvas`, `ReadDocument`, `SaveToLibrary`, `SetPageData`, `WriteCanvas`, `WriteCanvasAsset`, `WriteDocument`, `WriteDocumentAsset` |
| **Bot state (`botState`)** | **12** | `CreateTask`, `OfferAppearancePicker`, `ReadTask`, `SetProactiveMessaging`, `SetUserAttribute`, `UpdateAppHome`, `UpdateAvatar`, `UpdateMemory`, `UpdateProfile`, `UpdateRoutine`, `UpdateSkill`, `UpdateTask` |
| **Connectors & plugins (`workspaceAdmin`)** | **12** | `ClaimEmailInbox`, `GetMcpServerStatus`, `GetPlugin`, `RemoveMcpAccount`, `RenameMcpAccount`, `RestartMcpServers`, `SearchPlugins`, `SetMcpInstructions`, `SetUpMicrosoftTeams`, `SetUpSlack`, `UninstallMcpServer`, `UninstallPlugin` |
| **Acting as the user (`actAsUser`)** | **10** | `IOSControlHome`, `JoinMeeting`, `JoinProject`, `LeaveMeeting`, `PresentCallQuestion`, `SendEmail`, `SendIMessage`, `SendToAgent`, `UpdateMeeting`, `place_phone_call` |
| **Logins, cards, money (`credentialsAndMoney`)** | **8** | `FillCredential`, `GetCredentialProviderStatus`, `ListAvailableSecureValues`, `ListCredentials`, `ReportSignInAttempt`, `RequestOnePasswordLogins`, `SetOnePasswordPreference`, `Vault` |
| **Moving files off box (`offBox`)** | **7** | `CloudAgent`, `CopyBotFile`, `CopyFromBox`, `CopyToBox`, `DownloadFile`, `ListMachines`, `UploadFile` |
| **Helpers & cloud agents (`delegation`)** | **6** | `CheckSubagent`, `MessageSubagent`, `StopSubagent`, `Subagent`, `Task`, `TodoWrite` |
| **Box core (`boxWork`)** | **4** | `AwaitShell`, `Read`, `Shell`, `Skill` |
| **Searching past (`recall`)** | **4** | `ReadAgentActivity`, `ReadTranscript`, `RecallMemory`, `SearchTranscripts` |
| **Public web (`publicWeb`)** | **3** | `ProductSearch`, `WebFetch`, `WebSearch` |
| **Plan usage & support (`productSupport`)** | **3** | `CheckSubscriptionUsage`, `SendFeedback`, `UiMap` |
| **Team-bot setup passes (`sharePass`)** | **3** | `ProposeCarryOver`, `ProposeSkills`, `SortMemories` |
| **Proactivity prefs (`proactivityPreferences`)** | **2** | `EditProactivityPreferences`, `ViewProactivityPreferences` |
| **Live meetings (`meetingRequest` only)** | **2** | `ReadMeetingLines`, `RespondInMeeting` |
| **Nightly dream (`dreamTranscripts` only)** | **2** | `ReadTranscriptFile`, `SearchTranscriptFiles` |
| **Auto Review rules (`autoReviewRules`)** | **1** | `ProposeRuleChange` |
| **Parent handoff (`parentHandoff`)** | **1** | `WakeParent` |

### C.2 Post-Oct 30 Tool Registry Growth (Oct 30 `ce1748b` → Dec 15 `f8eb480` / `f0c72f8`: 214+2 → 244 Shipping / 245 Dogfood)
- **Nov 9 (+18 tools, 172 → 190 names):** `HotelSearch`, `HotelDetails`, `CarRentalSearch`, `CarRentalDetails`, `ArrangeFlights`, `ListTrackedTasks`, `CreateTrackedTasks`, `UpdateTrackedTasks`, `DeleteTrackedTasks`, `SetEffort`, `ReportOutcome`, `DeclineConnectionNotice`, `SendPoll`, `PayTextedOrder`, `SharePhoneCallContext`, `ShowBotResources`, `ListBotResources`, `RemoveBotResource`.
- **Nov 13 (+8 tools, 190 → 198 names):** `TS` (TypeScript Code Mode), `UpdateVoiceSettings`, `MacReadPhotos`, `PhoneCall`, `PostToGroupChat`, `ReadGroupChat`, `SendOrderUpdate`, `SendShoppingProducts`.
- **Nov 19 (+13 latest / +4 dogfood / −1 `UpdateFactory`, → 210 names):** `HandOffToOwnerBot`, `ListGroupBots`, `RemoveGroupBot`, `ListMyChannels`, `ListRoutineRuns`, `UpdateReference`, `CallerId`, `AndroidSecureFill`, `MobileReadPhotos`, `MobileWritePhotos`, `computer_executor`, `ViewCart`, `UpdateCart`; dogfood: `EditOwnMicrosoftTeamsMessage`, `computer_batch`, `FlightBook`, `ReadPortfolio`.
- **Dec 1 (+18 tools / −2 `MacReadObsidian`/`MacWriteObsidian`, → 223 names):** `ListRoutines`, `TestRoutineFilter`, `OfferAutomationPurchase`, `ReadFinance`, `ReadPortfolio`, `SendReservation`, `ReserveTable`, `SendTicket`, `SendEvents`, `FlightBook` (promoted), `ManageXAccount`, `SearchSlackUsers`, `CheckSlackPresence`, `ForwardSlackMessage`, `AskOwnerToShareConnector`, `AndroidReadHealth`, etc.
- **Dec 3 (→ 227 latest / 228 dogfood):** `SendToThread`, `ReadThread`, `FlightBookings`, `FlightCancel`; dogfood: `PlacesCard`.
- **Dec 12 (+14 latest / +5 dogfood / −`SendToThread` folded into `SendToUser`, → 239 latest / 244 dogfood):** `SetPurchaseAutoApprove`, `FlightChange`, `OfferGift`, `SendQuestion`, `HangUpPhoneCall`, `JoinSlackChannel`, `ListPasskeyLogins`, `LookAtScreen`, `OfferMessagingSetup`, `AndroidReadMessages`, `AndroidSendMessage`, `PlacesCard` (promoted), `ReportEventListings`, `RunEvaluationTask`; dogfood: `CallApp`, `LeaveSlackChannel`, `ManageVoiceAgent`, `ReadGroupHistory`, `ReadPurchaseAutoApprove`.
- **Dec 15 (→ 244 shipping / 245 dogfood):** All 5 Dec 12 dogfood tools promoted to shipping (`CallApp`, `LeaveSlackChannel`, `ManageVoiceAgent`, `ReadGroupHistory`, `ReadPurchaseAutoApprove`); dogfood adds `MeetingScreenShare` + 11 `OneNote` REST tools (`create_notebook`, `create_page`, `create_section`, `get_me`, `get_next_page`, `get_page_content`, `list_notebooks`, `list_pages`, `list_section_groups`, `list_sections`, `update_page_content`).
- **Capability Bus & Traits (`tool-required-ports.ts`):** **93** ports (**96** dogfood) across **284** (**289** dogfood) mapped tools (`159` mutating, `106` read-only, `19` `local_box`, plus `privateHistory`, `credentialSurface`, `ownerDevice` flags).

### C.3 Wire Contracts, RPC Families & Live Statsig Configs

### 8.1 `GrokBotService` RPC Families (`wire/grokbot-service-rpcs.txt` — 367 Total)
- **Cloud Box & Store Lifecycle (48 RPCs):** `EnsureSandBox`, `EnsureSandBoxWindow`, `Recreate*`, `GetSandBoxRunState`, `ScheduleSandBoxUpgrade`, `Presign/Commit/Stat/ListSandBoxStore*`, `AdminHibernateSandBox`, `AdminSnapshot/RestoreSandBoxStore*`, Team setup manifests & bulk sandbox ops.
- **Transcripts, Attachments & Presence (20 RPCs):** `Commit/List/WatchGrokBotTranscriptEntries`, `Begin/Presign/Complete/AbortGrokBotAttachmentUpload`, `ReadGrokBotGroupChat{Document,Canvas}`, `ReadGrokBotMcpAppDocument`, `ReportGrokBot{ClientPresence,DesktopActivity,NotificationPermission}`.
- **Routines, Tasks, Skills, Suggestions, Library (26 RPCs):** `List/Set/DeleteGrokBotAgentAutomation*`, `KeepGrokBotTaskList`, `List/Mark/DismissGrokBotTask*`, `DismissGrokBotAgentSuggestions`, `List/Set/MergeGrokBotLibraryPins`, `PublishGrokBotUserSkillsSnapshot`.
- **Agents, Teams, Sharing, Templates, Marketplace (67 RPCs):** `CreateGrokBotTemporalAgent`, `SetGrokBotMainAgent`, `Clone/Share/Duplicate/PublishGrokBotAgent`, `Add/RemoveGrokBotAgent{Manager,AccessPrincipal}`, `SetGrokBotAgent{Voice,DraftingDisabled}`, `Create/Get/ImportGrokBotTemplate*`, `ListPublicGrokBotMarketplaceListings`, internal marketplace operator RPCs.
- **Interactive Turns, Cards, Approvals & Payments (45 RPCs):** `SendGrokBotUserMessage`, `InterruptGrokBotAgentRun`, `StartFresh/RollBackGrokBotConversation`, `Respond/DismissGrokBotWidget`, `Send/DiscardGrokBotDraft`, `Submit/DismissGrokBotUserForm`, `SubmitGrokBotSecret`, `ResolveGrokBot{AutoReviewApproval,LocalToolPermission,ConnectorGrant,CredentialRequest,VirtualCardApproval}`, `RaiseGrokBotVirtualCard`, `Begin/FinishGrokBotSpendApproval*`, Passkey enrollment/registration/ceremony (8 RPCs), `EndGrokBotBoxHandoff`.
- **Vault, Secrets, 1Password, Email Inboxes (27 RPCs):** `List/Put/DeleteGrokBotSecret*`, `List/Put/Create/Update/DeleteGrokBotVault*`, `List/Upsert/DeleteGrokBotUserFormVault*`, 1Password OAuth/connection/approval (10 RPCs), Bot email inbox CRUD + thread search/read (7 RPCs).
- **Local User Computers, Rooms, PR Chats, Channels, Voice, Meetings (37 RPCs):** `Watch/Poll/SubmitGrokBotUserComputerRequests/Responses`, `CreateGrokBotRoom`, `Request/Cancel/DeliverGrokBotRoomMemberTurn*`, `Ensure/List/SendGrokBotPullRequestChat*`, Slack install/connect (5), Microsoft Teams install/link (13), `Pull/Report/List/LeaveGrokBot*Meetings`, `VoiceCallHarness{Session,Tool}`, `MintSandVoiceCallSecret`.
- **Admin & Changelog Operator RPCs (57 RPCs):** Session box reaping/hibernation, agent transfer, email dead-letter/suppression/limits, meeting consent/transcripts, `Create/List/UpdateGrokBotChangelogInternal`.

### 8.2 Key Live Statsig Feature Flags & Dynamic Configs (`config/live-configs.json` — 53 Configs)
- **Execution & Harness:** `grok_bot_temporal_harness_rollout: {mode: "live", autoReviewEnforce: true}`, `grok_bot_loop_detection: {mode: "on"}`, `local_subagent_limits: {maxRunning: 32}`, `sand_stream_deadline_config: {firstTokenDeadlineMs: 150000, idleDeadlineMs: 90000}`, `grok_bot_conversation_size_limits: {soft_limit_mb: 256, hard_limit_mb: 10000}`.
- **Models:** `sand_default_model: "sand-default"`, `sand_automations_model: "sand-automation"`, `sand_computer_use_playwright_config: "sand-cua"`.
- **Box & Egress:** `sand_desktop_idle_park: {enabled: true, idleMinutes: 30, pressureIdleMinutes: 5, pressureAvailablePercent: 15, maxParksPerTick: 5}`, `sand_local_egress_default_on_ab: {enabled: true}`, `sand_egress_tunnel_private_destinations: {rules: []}`, `sandbox_default_network_allowlist` (104 developer package/registry hosts), `sand_working_state_warming_config` (max 10 GB / 250K blobs).
- **Safety & Send Telemetry:** `grok_bot_external_send_labeling_config` (`autoReviewSendsSampleRate: 1`, `unsentSampleRate: 1`, `lowStakesReviewedSampleRate: 0.1`, covering `place_phone_call`, `SendIMessage`, `SendEmail`, Slack, Gmail, Outlook), `sand_share_bot_export_policy: {policy: "all"}`.
- **Gates Noted On (Oct 27/30):** `sand_grok_main_agent`, `grok_bot_hold_push_until_desktop_inactive`, `sand_in_chat_rule_changes`, `grok_bot_setup_checklist`, `grok_bot_template_onboarding`, `grok_bot_canvas_skill`, `grok_bot_library_v2`, `grok_bot_library_pins`, `grok_bot_library_pages`, `grok_bot_page_stage_chat`, `grok_bot_pages_dashboard`, `grok_bot_pages_search`, `grok_bot_pages_team_sharing_control`, `grok_bot_cloud_agent_durable_watch`, `grok_bot_stripe_link`, `grok_bot_hibernated_owner_vm_termination`, `sand_auto_review`, `sand_auto_review_admin_rules`, `sand_auto_review_admin_enforce`, `sand_box_browser_webrtc_proxy_only`.
- **Gates Noted Off (Oct 27/30):** `sand_connected_activity_tool`, `sand_bot_suggestions`, `sand_tasks`, `sand_focus_staleness_catch_up`, `grok_bot_memory_import`, `sand_enable_local_cua`, `sand_messages_tools`, `sand_tool_allowlist`, `grok_bot_spend_approval_passkey`, `sand_auto_review_selector`, `grok_bot_documents`, `grok_bot_documents_ui`, `grok_bot_canvas_design_mode`, `grok_bot_files_in_agent_store`, `sand_onboarding_job_role`.

- **Post-Oct 27 RPC Expansion (through Dec 15):** +**~181** new server RPCs by Dec 12 (Do Not Call `CheckGrokBotOutboundCall`, Page Access Requests, Projects & Activity Inbox `RunProjectProactiveHookNow`, Agent Update Cadence, Tailscale exit nodes & company CA, Inference Hook audit `ReportTeamHookRuntimeEvent`, Private Inference org lock, Suggested Replies/Products, Bot Ownership Transfer, Private Worker Pools & Customer-Hosted Computers), +**55** `AppPublishService` RPCs (`ProposePublish`, `ConfirmPublishProposal`, `CreateAppsGateTicket`, `WidenAppSecretScope`, `RevealGeneratedAppSecret`, `ListApps`, `TeamAppsReviewRules`, `DashboardAppReviewOverride`, etc.), +**17** Dec 15 skill-source/file/rollback/ownership-transfer RPCs.
- **Dec 15 Live Switches Flipped ON:** `grok_bot_messaging`, `grok_bot_private_bot_own_skills`, `grok_bot_vault_env_secrets`, `sand_desktop_stl_preview`, `desktop_hybrid_tls_key_exchange`, `grok_bot_microsoft_work_account_default_desktop`, `sand_microsoft_admin_approval_help`, plus 6 `loginHandoff*` gates and `cloudAgentDurableWatch` graduated to always-on.
