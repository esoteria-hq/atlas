# Complete Current Atlas Product & Technical Inventory

**Audit Date:** 2026-12-15
**Repository:** `` (Desktop `0.1.16`)
**Verification Standard:** Unified, 100% code-verified synthesis of the Atlas backend (`atlas/`, `cloud_computer/`, `skills/`, `docs/`) and Desktop/Web/Canvas/Native OS (`desktop/src/renderer`, `desktop/src/main`, `desktop/src/shared`, `desktop/src/preload`, `desktop/src/canvas`, `desktop/canvas`, `desktop/native`, `desktop/web`, `docs/self-hosting.md`) Stage-1 audits. All counts, connector names, card types, RPCs, file paths, and observed gaps are verified directly from current source code.

---

## 1. Executive Snapshot & Exact Metrics

### 1.1 Headline Codebase & Capability Counts

| Dimension | Exact Count | Verified Breakdown & Canonical Sources |
|---|---:|---|
| **Desktop / Web Codebase Scale** | **1,564+ files** | `desktop/src/renderer` (**1,053** files), `desktop/src/main` (**252** files across **21** integration modules), `desktop/src/shared` (**52** files), `desktop/src/preload` (**40** files), `desktop/src/canvas` + `desktop/canvas` (**21** files), `desktop/native` (**138** helper/conformance files across Mac Swift+CoreML, Windows C#, Linux C++17 + **35** conformance scripts), `desktop/web` (**7** files), release notes (**8** files). |
| **Total Named Integrations** | **314** | **27** tiled native + **63** apps table + **214** Hosted MCP presets + **10** local OS/device bridges (plus unlimited Custom HTTP/Tailscale & local `stdio` MCP servers, built-in keyless research [Hacker News, Polymarket, RSS/Atom, Web Search/Fetch], and CSV/LinkedIn uploads). |
| **First-Class Connector Definitions** | **91** | **28** native (`atlas/native_connectors.py`: 27 tiled + untiled `custom_mcp`) + **63** apps table (`atlas/apps.py` across 17 `apps_*.py` modules: **50 active** + **13 switched off** for vendor ToS/policy). |
| **Active Connectors-Page Tiles** | **77** | **27** tiled native + **50** active apps (`atlas/api/connectors.py`). Note: **4** native finance connectors (`stripe`, `link`, `quickbooks`, `ramp`) default to `finance_switch=False` unless enabled in `config.yaml`. |
| **Hosted MCP Catalog Presets** | **214** | Across **204 unique services** & **8 categories** (`atlas/hosted_mcp_catalog.py`: **204** `oauth`, **6** `bearer`, **4** `anonymous`). All 214 enabled by default on **self-hosted**; only **`granola`** (`starts_on=True`) enabled by default on **hosted**. |
| **Local OS / Device Bridges** | **10** | `apple_notes`, `imessage`, `mac_files`, `mac_commands`, `mac_apps`, `mac_screen_control`, `mac_contacts`, `apple_mail`, `obsidian`, `mac_glances` (`atlas/devices/devices.py`; ~75 device RPCs over `WS /device`). |
| **Registered Agent Tools** | **309** | Across **17 namespaces** (`atlas/tools/registry.py`) and **20 named toolsets** (`atlas/tools/toolsets.py`), plus dynamic tool discovery (`GetDynamicTools`/`CallDynamicTool`) and per-app/MCP dynamic actions. |
| **Approval / Action Card Kinds** | **21 (23 wire)** | **21** `CardKind` / `ApprovalKind` values across **5 families** (`atlas/card_kinds.py`, `desktop/src/contract/generated.ts`); **23** wire `CardBody` / `ApprovalCard.body.kind` variants (`atlas/api/contracts/approval_bodies.py`, `card-faces.tsx`, splitting `credits.app_action` and `tool.request`). |
| **Asked Cards (Inline Tool Prompts)** | **6** | `saved_login`, `connect` (+ `KeyCard`), `model_setup`, `mcp_app`, `secure_form`, `secret_request` (`desktop/src/renderer/app/cards/AskedCards.tsx`). |
| **Info Card Kinds** | **7** | `headline`, `product`, `shipment`, `place`, `flight`, `hotel`, `reservation` (`atlas/api/contracts/info_cards.py`, `InfoCards.tsx`). |
| **Additional Chat/Work/Overlay Cards** | **15+** | `QuestionCard`/`AnsweredQuestionCard`, `DidItGoThrough`, `CodingJobCard`/`CodingJobGroup`, `ResultCard`, `StuckCard`, `ReceiptCard`, `CloudComputerCard`/`SignInCard`, `MacPermissionCard`, `FileCards`/`MacFileCard`, `VoiceMemoBubble`, `AnswerVisual` (`figure`/`table`/`chart`), `TimeCard`, `ReplyErrorCard`, `HeldOnYourKey`, `PauseCard`, `AttachedCardChip`/`SentCard`, `UpdateCard`, `Comeback`, `FirstDiscovery`. |
| **Bundled Skills** | **1,165** | Every directory in `skills/` containing `SKILL.md` (`atlas/skills/catalog.py`: 101 `using-*`, 35 `site-*`, ~700+ vendor workflow packs, ~200+ domain/errand/office/artifact skills, 3 `playbook` skills), plus personal skills (`UpdateSkill` / `skill.save` / overlays / Teach Atlas). |
| **Coding Agents & Harnesses** | **4 + 7 ACP** | **4** built-in drivers (`pi` [default], `atlas` [OpenCode 2 local managed], `claude_code` [config-gated], `codex` [config-gated]) + **7** open-source ACP presets (`opencode`, `openhands`, `qwen`, `hermes`, `kimi`, `goose`, `cline`) + up to **20** user-configured ACP harnesses (`atlas/coding_agent_kinds.py`, `CodingTab.tsx`). |
| **Subagents & Background Workers** | **9 + 4** | **9** callable `SubagentType`s (`executor`, `clone`, `knowledgeWork`, `computerUse`, `userComputerUse`, `watchVideo`, `videoReview`, `listenAudio`, `proactiveResearcher`) + **4** Coordinator `BackgroundType`s (`routineRun`, `openItemCheck`, `brief`, `financial`). |
| **Routine Triggers & Event Sources** | **19 + 15 + 5** | **19** `RoutineEventSource` values + **15** `GitHubEvent` types + **5** zero-LLM `RoutineWatch` diff checkers (`page`, `feed`, `hacker_news`, `mail`, `web`). |
| **Speech & Voice Models** | **4 + 7 / 3** | **4** local pinned GGUF STT models + **7** cloud STT providers; **3** TTS backends (built-in local **Kokoro-82M ONNX** default, local OpenAI-compatible TTS server, cloud Deepgram Aura-2). |
| **Native OS Modules & Helpers** | **21 + 3 OS** | **21** `desktop/src/main/` integration modules backed by **3** native stdio helpers: macOS (Swift + CoreML Nemotron 3), Windows (C# .NET + WASAPI/UIA), Linux (C++17 + X11/AT-SPI2). |
| **Settings Tabs** | **16** | Across 4 groups (`General`, `AI & Tools`, `Security`, `System & Footer`), dynamically filtered by Hosted vs. Self-Hosted and Desktop vs. Web vs. macOS. |

### 1.2 Standout Strengths vs. Top Code-Verified Gaps

**Top Architectural Differentiators:**
1. **Unified Action-Decision Safety Floor & Voice-First Card UX:** Single shared decision pipeline (`before_a_call.py` → `floor.py`), non-bypassable hard safety floor (money/passkey, deletes, access changes, >10 recipients, attachments, private links), independent Auto Review model, unified `CardFrame` with voice `dotlight`, `Cmd/Ctrl+Enter`, undo grace bars, click-to-edit, batching, and AES-256-GCM sealed Vault/credentials.
2. **Deep Local + Cloud Computer Control:** Dedicated AWS EC2 fleet (hosted) plus self-hosted Docker and hardware-isolated `smolvm` microVM (with checkpoints), bubblewrap terminal sandbox, persistent Chrome with residential Mac Route, background per-app UI driving (Mac AX / Win UIA / Linux AT-SPI2), foreground Screen Control with synthetic-input tagging & instant physical abort, Floating Compose Capsule, Point & Chat, Global Dictate, Glances, local Meeting Capture + CoreML Nemotron 3 diarization, and macOS drag-to-allow Permission Coach.
3. **Massive Governed Integration & Proactive Engine:** 314 named integrations + unlimited Custom HTTP/Tailscale & local `stdio` MCP, 19 routine event sources, 15 GitHub events, 5 zero-LLM diff watches, ambient fast Decision model filter, deterministic Attention Budget, hourly Rounds, and morning/pre/post-meeting briefs.
4. **Sealed Interactive Canvas & Collaborative Versioned Docs:** Server-compiled strict TypeScript/React Canvas kit with AST-enforced sandboxing (`default-src 'none'`), `"Point at a part"` block selection, batched review comments, version diffs, live data sources, PDF export, and verified Office artifacts (`.docx`/`.xlsx`/`.pptx`/`.pdf`).
5. **Local-First Voice, 4-Layer Memory & Self-Hosting Parity:** Local GGUF STT + local Kokoro-82M TTS, 4-layer memory (`USER.md`/`MEMORY.md` + consolidation, Rolodex, Continual Harness ledger, `YOUR_VOICE.md`), 1,165 bundled skills + personal skill saving, and full self-hosted Web/Desktop parity.

**Top Code-Verified Gaps:**
1. **No Built-In Public / Stateful App Hosting:** Canvases and `.html` docs are private, offline (`default-src 'none'`), and stateless (`skills/app-creation/SKILL.md` explicitly flags *"public pages"* and *"apps that save data"* as unsupported).
2. **Missing Consumer Messaging Channels & Own Identity:** No **Telegram**, **Discord**, **Signal**, or **personal WhatsApp** bridge (only Meta Business WABA); no built-in **"Atlas's own email inbox"** or dedicated phone number.
3. **No Real-Time Conversational Voice or AI Phone Calls:** Voice is push-to-talk STT + async Voice Memo TTS only (realtime/live models explicitly excluded; Twilio is strictly US1 SMS-only).
4. **Composer & Chat UX Gaps:** No `/` slash-command menu, no `@mention` picker, no inline per-chat model/reasoning picker, no message quote/reply-to, no desktop inline mic button (`DictateKey` is Web-only), no syntax highlighting in chat Markdown code blocks, no WYSIWYG Docs/Sheets editing (`SheetGrid` is read-only), and client-local `localStorage` unread/pin state.
5. **No Native Mobile App or PWA:** Responsive web breakpoints exist, but `desktop/web/` ships no `manifest.webmanifest`, service worker, push notifications, or iOS/Android wrapper; Web also lacks MCP App views and Canvas PDF export.
6. **Commerce/Personal-Life Connectors, ToS Holdbacks & OS Asymmetry:** No native flight/hotel/dining/shopping/rideshare/maps/health/photos/Instagram/Facebook APIs, no unified spend log, no saved cards outside Ramp/Link (US/CA only); 13 apps switched off for ToS (`intercom`, `dayai`, `affinity`, `activecampaign`, `fireflies`, `smartlead`, etc.), 213/214 Hosted MCP presets off by default on hosted, 4 native finance tiles off by default; Windows lacks Apple local bridges/Nemotron3/Mac Route/Permission Coach and Linux lacks hotkeys/Dictate/Compose/Glances/Meetings; Make's `Video` and `Audio` are stubbed `coming: true`.

---

## 2. Cards & Rich Interactive UI

**Key Backend Files:** `atlas/card_kinds.py`, `atlas/api/contracts/approval_bodies.py`, `info_cards.py`, `connect_cards.py`, `mcp_apps.py`, `coding_jobs.py`, `model_setup_cards.py`, `secure_forms.py`, `canvases.py`, `docs.py`, `briefs.py`, `meetings.py`, `atlas/tools/send_to_user.py`.
**Key Desktop Files:** `desktop/src/contract/generated.ts`, `desktop/src/renderer/components/card-frame.tsx`, `card-state.tsx`, `card-details.tsx`, `card-about.tsx`, `card-more.tsx`, `proposal-card.tsx`, `card-charge.tsx`, `app/approvals/card-faces.tsx`, `CardGroupView.tsx`, `app/cards/AskedCards.tsx`, `InfoCards.tsx`.

### 2.1 Unified `CardFrame` & Interaction System

Every actionable approval card renders through a single `CardFrame`:
- **Anatomy:** `CardHead` (icon, source + kind, `CardAboutOpen` origin link outside chat, right-aligned `CardStatePill` or `CategoryTag` [`Grow` / `Save` / `Answer` with dollar worth]) → `CardHeading` → `CardSub` → optional `CardWhy` → card body → optional `CardRuleBox` (showing matching `Allow` or `Ask first` rules with `Edit rule`) → `CardFold` (`Details` collapsible disclosure) → `CardFoot` (left: Details + `CardMore` overflow menu; right: decline/secondary keys + rightmost `CardMainKey`) → optional warning `caption` underneath.
- **Visual States (`CardStateTone` in `card-state.tsx`):**
  - `working` (clock icon, `bg-work-soft text-work`)
  - `success` (check icon, `bg-settled-soft text-settled`)
  - `failure` (alert icon, `bg-warn-soft text-warn`)
  - `stopped` (pause icon, `bg-paused-soft text-paused`)
  - `quiet` (x icon, `bg-paper text-answer`)
  - `handed` (hand icon, `bg-paused-soft text-paused`)
- **Voice-First `dotlight`, Spoken Actions & Undo Grace:**
  - The currently aimed/lit card glows with an animated `.dotlight` (tinted by `Grow`/`Save` book).
  - Holding the Compose hotkey lets users speak button phrases (`Send`, `Allow`, `Not now`, `Make it shorter`, `Change it`, option labels); spoken approvals display `SpokenBar` with a timed **Undo** grace countdown before commit (`store/voice.ts`, `use-undo-wait.ts`, `atlas/voice/spoken_approval.py`).
  - Sensitive `click_only=True` cards refuse spoken approval (`NEEDS_A_CLICK`).
- **Keyboard Execution & Roving Focus:** `Cmd/Ctrl+Enter` invokes `[data-main-key]` on the lit card (`pressMainKey`); `RovingCards` provides arrow-key focus traversal across lists.
- **Settled Collapsing (`SettledCard`):** Once settled in chat, cards collapse to a compact single-line receipt (`icon · source · status pill · truncated detail · inline keys like "Open in …" or "Always allow next time" · expand chevron`). Clicking anywhere expands the full card read-only.
- **Set-Aside ("Not now"):** Outside chat (`Needs you` / `Home`), cards defer until the user's next 8:00 AM (`setAsideWords` / `notNowWords` in `shared/card-outcome.ts`) with an Undo toast and `"Bring it back now"`.
- **Batching (`CardGroupView.tsx`):** Multiple pending cards of the same kind/account collapse into one grouped card (`Send all` / `Allow all` / `Dismiss all` up to `MOST_IN_A_PRESS` via `approval.decide_all`, with undo grace for send kinds). Individual rows expand in place (`ApprovalCardView` flat `letter` style).
- **Passkey Enforcement (`card-charge.tsx`):** Financial/sensitive cards prompt inline WebAuthn / Touch ID passkey enrollment (`AddPasskeyBar`) before approving.
- **Supported Decisions (`ApprovalDecision`):** `approve`, `dismiss`, `not_now`, `back_now`, `do_it_myself`, `try_again`, `always_allow`, `save_draft`, `always_allow_next_time`, `never`. Failed/stuck cards render `FailedKeys` (`Try again`, `Not now`, `Dismiss`/`Discard`, or `Reconnect <App>` via `useLostApp`).

### 2.2 Complete Approval Card Catalog (21 `CardKind`s / 23 Wire `CardBody` Variants)

| # | Family | `body.kind` (`CardKind`) | Desktop Component | Click-Only? | Backend Editable Fields | Desktop Click-to-Edit? | Controls, Fields & Special Behavior |
|---|---|---|---|---|---|---|---|
| 1 | **Draft** | `email.send` | `EmailCard.tsx` (`EmailShown`, `EmailInPlace`) | No | `to`, `cc`, `bcc`, `subject`, `body`, `files`, `from_address` | **Yes** (body + `From` alias `<select>`) | From/To/Cc/Bcc/Subject, `ReplyingTo` thread preview (`email-thread.tsx`), `Forwarding` quote block (notes skipped >2 MB attachments), removable `CardFiles`, signature/footer, `WhatChanged` diff post-send, `Save to Gmail/Outlook Drafts`, `NeedsApprovalMenu` ("Always allow these recipients"), word-revision support. |
| 2 | **Draft** | `slack.send` | `SlackCard.tsx` (`SlackShown`, `SlackInPlace`) | No | `text`, `files` | **Yes** (message) | Channel / private channel / DM / group DM destination, workspace disambiguation when multiple connected, `CardFiles`, `Warnings`. |
| 3 | **Draft** | `imessage.send` | `TextCard.tsx` (`TextShown`, `TextInPlace`) | No | `text`, `files` | **Yes** (message) | Recipient or group (`(a group of N)`), `replying_to` snippet (clipped at 150 chars), `CardFiles`, `Always allow <recipient>`. |
| 4 | **Draft** | `calendar.change` | `CalendarCard.tsx` (`CalendarShown`) | No | `title`, `start`, `end`, `attendees`, `location`, `description` | No (voice/text via `ChangeInWords`) | Timezone-explicit date/time (`Intl.DateTimeFormat`), attendees (`ManyGuests`), location/meet link, revised-field highlights (`ChangedInRevision`), create/update/cancel/respond. |
| 5 | **Draft** | `browser.send` | `BrowserCard.tsx` (`BrowserShown`) | No | `fields` | No | Parked website form submission on cloud computer: filled field key/value table + base64 JPEG page screenshot (`useCardPicture`), plus **"Send it myself"** handing control to `ScreenPane`. |
| 6 | **Held Action** | `notes.append` | `NoteCard.tsx` (`NoteShown`, `NoteInPlace`) | No | `text` | **Yes** (text) | Local Mac Apple Notes create/append (`MacWriteNotes`) + sharing warning ("Other people can see this note" / unknown sharing status). |
| 7 | **Held Action** | `google.request` | `RequestShown` (`card-view-parts.tsx`) | No | — | No | Exact raw Google REST API request (`RunGoogleMethod`) folded under `Details`. |
| 8 | **Held Action** | `microsoft.request` | `RequestShown` (`card-view-parts.tsx`) | No | — | No | Exact raw Microsoft Graph API request (`RunMicrosoftMethod`) folded under `Details`. |
| 9 | **Held Action** | `crm.change` | `CrmCard.tsx` (`CrmShown`) | No | `stage`, `amount`, `close_date`, `next_step`, `title`, `phone`, `company`, `note` | No | Structured HubSpot / Salesforce / Pipedrive record mutation & field diff lines. |
| 10 | **Held Action** | `instantly.send` | `LaunchCard.tsx` (`LaunchShown`) | No | — | No | Cold outreach Instantly campaign launch summary, audience/count/schedule preview. |
| 11 | **Held Action** | `app.launch` | `LaunchCard.tsx` (`AppLaunchShown`) | No | — | No | Third-party outreach/marketing/app launch action details. |
| 12 | **Held Action** | `tool.action` | `RequestShown` (`card-view-parts.tsx`) | No | — | No | Generic held write across MCP/API/native tools (with recorded result) under `Details`. |
| 13 | **Held Action** | `tool.request` *(wire split of `tool.action`)* | `RequestShown` (`card-view-parts.tsx`) | No | — | No | Generic tool request approval variant in `approval_bodies.py` & `card-faces.tsx`. |
| 14 | **Held Action** | `auto_review.action` | `AutoReviewCard.tsx` (`AutoReviewShown`, `AutoReviewKeys`) | No | — | No | Blocked/un-evaluable Auto Review or Ask-first rule pause: syntax-styled `CommandBlock`, plain-English JSON diffs (`plainLine`), `PausedByRule` (`Edit rule`), `Always allow`/`Deny`/`Not now`, post-dismissal `AllowNextTime`. |
| 15 | **Held Action** | `mac_app.use` | `MacAppCard.tsx` (`LastsTheRequest`) | No | — | No | Permission to drive a specific local desktop app for the duration of the request. |
| 16 | **Held Action** | `screen_control.lease` | `card-faces.tsx` inline | **Yes** | — | No | Per-task time-bounded foreground full-desktop screen control grant showing instant abort shortcut (`Cmd+Shift+Esc` / `Ctrl+Alt+Esc`), mouse move abort, and Stop button. |
| 17 | **Payment** | `credits.spend` | `CostCard.tsx` (`CostShown`, `CostInPlace`) | **Yes** | `count` | **Yes** (`CostInPlace`) | Prospect enrichment / research credit spend breakdown with editable count and `ChargeShown`. |
| 18 | **Payment** | `credits.app_action` *(wire split of `credits.spend`)* | `CostCard.tsx` (`AppActionShown`) | **Yes** | — | No | Paid third-party app action breakdown & confirmation. |
| 19 | **Payment** | `finance.write` | `FinanceCard.tsx` (`FinanceShown`) | **Yes** | — | No | Stripe/QuickBooks/Xero/Ramp/Brex financial write (invoice, refund, memo, reimbursement, card lock): deduped mutation lines, amount, warnings, post-execution outcome. |
| 20 | **Payment** | `finance.buy` | `FinanceCard.tsx` (`PurchaseShown`) + `ReceiptCard.tsx` | **Yes** | — | No | Checkout purchase via Ramp Agent Card or Stripe Link (passkey-protected): up to 5 items + "and N more", card/method note, Link test-mode banner, `WaitingInLink` ("Allow or deny it in Link" + Cancel), confirmation page details + screenshot; on `sent`, renders companion **`ReceiptCard`** (order number, paid amount, thumbnail, "Open receipt"). |
| 21 | **Rule** | `rule.change` | `RuleCard.tsx` (`RuleShown`) | **Yes** | — | No | Proposes add/update/remove of an Auto-review rule (`Allow automatically` or `Ask first`) with before/after diff. |
| 22 | **Atlas Own** | `skill.save` | `SkillCard.tsx` (`SkillShown`) | No | — | No | Proposes saving/updating a personal skill ("Save as a skill?") from Teach Atlas or weekly review: name, trigger description, rationale, expandable `"The recipe"` raw Markdown `<pre>`. |
| 23 | **Atlas Own** | `lessons.offer` | `OfferCard.tsx` (`OfferShown`) | **Yes** | — | No | Adaptive preference/lesson proposal (`stop_bringing`, `send_without_asking`, `still_want`, `set_eager`) naming the exact settings list updated. |

### 2.3 Asked Cards (6 Inline Tool Prompts — `AskedCards.tsx`, rendered in `ASKED_ORDER`)

1. **`SavedLoginInChat` (`SavedLoginRow.tsx`):** Auto-fill status row (`Filling…`/`Filled`/`Failed` + reason) for Vault or password-manager fills on the cloud browser; cross-domain approval (`NewWebsiteCard`): `"Also use your <title> login on <host>?"`, lists `saved_for` domains, lookalike phishing warning (`LOOKALIKE`), `Don't allow`/`Allow`, collapses to `SettledLine`.
2. **`ConnectCardInChat` (`ConnectCard.tsx`):** Inline OAuth/MCP connection offer (`Connect`, `Add account` for target account/workspace, handles `missed_account` mismatch), launches OAuth directly (`useSignInHere`), `Waiting` pill + `Reopen`/`Copy link`/`Try again`, device-code flow (`SignInCodeShown`), data-consent drawer (`NoticeDrawer`), custom/preset `McpSetup` modal. **`KeyCard` variant** (`connect_card.save_key`): inline password input (`Save`/`Not now`, "Stored securely, never shown to Atlas") settling to `Saved`.
3. **`ModelSetupCardInChat` (`ModelSetupCard.tsx`):** Inline setup for missing `image`, `video`, or `audio` model capability with 1-click key reuse (`Use <Provider>`), expandable provider chips + masked API key input + `"Save & continue"`, and link to `Settings › Models`.
4. **`McpAppInChat` (`McpAppCard.tsx` → `app/views/ViewCard.tsx`):** Embedded interactive HTML UI from an MCP server (`McpAppPage`, served via sealed `atlas-page:` with strict `connect_domains`/`resource_domains` CSP, sandboxed iframe without `window.atlas`). Lazy-mounts within 2 viewports (`IntersectionObserver` `rootMargin: 200%`), max 3 live frames per chat (older collapse to `ViewRow`), moves seamlessly into `SidePane` without reloading via `ViewKeeper`, click-gated (`user_activated=True`) read-only callbacks (`MOST_CALLS_PER_CLICK`).
5. **`SecureFormCard` (`SecureFormCard.tsx` / `RequestUserForm`):** Zero-knowledge browser form filling ("What you type goes straight into the page on your cloud computer. Atlas never sees it."). Secret forms open modal `SecureFormPanel`; non-secret forms (OTP/text) render inline with `autoComplete="one-time-code"`, numeric `inputMode`, verbatim `password_rules`, `"Save to the Vault"` (checked by default), `uncertain` recovery state, and `Not now`/`Stop`.
6. **`SecretRequestCard` (`SecretRequestCard.tsx` / `RequestSecret`):** Requests an env-var API key/token (`$NAME`) for cloud computer commands; masked input cleared immediately on submit (`secret_request.submit`), never stored in transcript.

### 2.4 Info Cards (7 Kinds — `atlas/api/contracts/info_cards.py` & `InfoCards.tsx`)

Read-only structured cards via `SendToUser(cards=[...])` (up to 5 per message; backend refuses replies that restate card content) or `ShowInfoCards`. Renderer intentionally never fetches external web images (monochrome icon tile + metadata + external action button):
1. `headline` (`title`, `source`, `url`, relative `published_at`, pipeline `why`, `Open`)
2. `product` (`name`, `price`, `seller`, `url`, `rating`, `availability`, `Open`)
3. `shipment` (`item`, `carrier`, `status`, `url`, `arrival`, **"Track package"**)
4. `place` (`name`, dynamic `category`, `location`, `url`, `rating`, `price_level`, `note`, `Open`)
5. `flight` (`route`, `airline`, `departure → arrival`, `url`, `stops`, `price`, `confirmation`, `Open`)
6. `hotel` (`name`, `location`, `dates`, `url`, `price`, `rating`, `confirmation`, `Open`)
7. `reservation` (`venue`, `when`, `url`, `category ?? "Reservation"`, `party_size`, `location`, `confirmation`, `Open`)

### 2.5 Additional Chat, Work, Media & Overlay Cards (15+ Types)

- **`QuestionCard` / `TaskQuestionCard` / `AnsweredQuestionCard` (`SendToUser(type="widget")`):** 1–6 options (`label`, `value`, `description`, `style: default|primary|danger`), multi-step (`1 of N`, Back/Skip/Next/Done) or single-step, lettered keyboard shortcuts (`A`–`Z` via `useLetterKeys`), `multi_select`, `"Something else"` custom `AnswerBox` (`allowCustom`), file attachment (`answer_kind === "file"` → `QuestionFiles`), voice option picking (`useHeldAnswer` + undo), `dismissOnMoveOn`, blocking vs. optional ("Research continues while you answer").
- **`DidItGoThrough`:** Reconciliation card verifying uncertain external actions (`"Yes, it went through"` / `"No, it didn't"` + optional note).
- **`CodingJobCard` & `CodingJobGroup` (`CodingJobView.tsx`, `CodingJobDiff.tsx`):** Up to 10 grouped jobs; live states (`Waiting`, `Starting`, `Working`, `Done`, `Failed`, `Stopped`, `Outcome unknown`), agent name, Cloud vs. Local machine badge, repo/branch, `+added −removed · N files`, PR state badge (`Draft`/`Open`/`Merged`/`Closed`) + `View PR`, artifact thumbnails (`PictureViewer`, video tiles, file chips, `MacFileCard`), `Stop`, `Retry`, `Open folder`, `Coding settings`, `Open`/`Hide` into `SidePane` (`Steps`, `Changes` unified diff, follow-up steer composer).
- **`ResultCard` & `FirstDiscovery` (`PublishResultCard`, `PublishFirstDiscovery`):** Proactive/routine outputs on `Home` & `Needs you` with `CardAboutOpen`, `FigureSource`, Markdown summary, `Your move` pill, `WorkFiles`, `TaskDetails`, inline `Discussion`, `CardMore` (`Not now`, `Pause`/`Resume`/`Stop` open item, `Stop bringing`), `Dismiss`, `Ask Atlas` (attaches `AttachedCardChip` to a new chat) / `Open chat`.
- **`StuckCard` & `PauseCard` (`ChatTaskProgress.tsx`):** `Reconnect`/`Connect`/`Sign-in` (embeds live `ScreenPane`)/`Retry`/`Check-in` with voice-actionable primary fix, `Not now`, `Stop`.
- **`CloudComputerCard` & `SignInCard` (`HandOverCards.tsx`, `RequestTakeOver`, `LeaveLoginCard`):** Live `ScreenPreview` thumbnail, `In control`/`Waiting` pill, `Skip`, `I'm done`, `Take over` (opens `SidePane`), collapses to `SettledLine`.
- **`MacPermissionCard`:** Inline blocker for `full_disk_access` (`Open settings` + `Reopen Atlas`), `automation` (Mail/Notes), `files_and_folders` (`Allow`), or `contacts`.
- **`FileCards` & `MacFileCards`:** Inline image thumbnails (`max-h-[280px]` + `PictureViewer` lightbox, `DriveFileKey`, `Download`); compact cards for Canvas/Doc/PDF/Office/HTML/Code/Video/Audio (Plan badge, unfinished verification warnings, `Open preview`/`Hide`, `DriveFileKey`, `Download`/Canvas PDF, hover pre-render via `useCanvasAhead`); `MacFileCard` (`Open`, `Show in Finder/Explorer`, remote `Download`).
- **`VoiceMemoBubble`:** Segmented audio player (`voice_memo.segments`/`voice_memo.audio`) with Play/Pause, scrubber, `1x`/`1.5x`/`2x` speed, and click-to-seek synchronized word-by-word transcript highlighting.
- **`AnswerVisual` (`shared/answer-visual.ts`):** Shared by Capsule & Chat — renders `figure` (KPI + up/down/flat delta), compact `table` (1–4 cols × 1–6 rows), and zero-baseline SVG `chart` (`line` or `bars`, 2–24 points).
- **`TimeCard` (`capsule/TimeCard.tsx`):** Radio-selectable scheduling slot picker (3–4 slots with `theirs` timezone comparison, free/busy dot, `reason`).
- **`Comeback` Divider (`Comeback.tsx`):** `"Atlas came back · <time>"`, `"Watching: <topic>"`, `"Next look <when>"`.
- **`ReplyErrorCard` & `HeldOnYourKey`:** Categorized rate-limit vs. provider failure notices with collapsible `Details`, `Try again`, `Language settings`.
- **`DurableTaskPanel` & `CampaignProgress`:** Task standing, checkpoint, subagent tree, `TaskTodos`, outreach campaign counts (`scheduled`, `accepted`, `sent`, `delivered`, `replied`, CRM sync), developer-mode USD `TaskCosts`.
- **`UpdateCard` (`shell/UpdateCard.tsx`):** Sidebar footer update progress, ready-to-restart, active-work wait, move-to-Applications prompt, release notes modal, `"Just updated"` banner.
- **Hover Peeks & Calm Toolbars:** Left rail hover peek (`use-hover-peek.ts`, 120ms open / 180ms close, `foldPressShield`), Work flyout (`RailWork.tsx`), hover/focus-reveal action toolbars on user bubbles (`Edit`, `Copy`, `Send again`) and Atlas replies (`Copy`, `Thumbs up`, `Thumbs down`, `Ask it again`).

---

## 3. Chat UX, Composer, Threading & Conversational Behavior

**Key Files:** `desktop/src/renderer/app/shell/Shell.tsx`, `Rail.tsx`, `nav.ts`, `Palette.tsx`, `work/areas.ts`, `session/SessionPage.tsx`, `SessionMessages.tsx`, `ReplyView.tsx`, `Composer.tsx`, `ComposerFiles.tsx`, `SidePane.tsx`, `store/chat.ts`, `chat-send.ts`, `store/unsent.ts`, `store/seen.ts`, `store/pinned-chats.ts`, `components/markdown.tsx`, `markdown-repair.ts`, `task-notifications.ts`.

### 3.1 Navigation, Work Areas & Session Management
- **Today:** `Home` (animated Orb, time/timezone greeting, financial `Grow`/`Save` realized totals, `AskBox`, 3 contextual quick prompt chips, `HomeNeeds`, `HomeOutput`, `HomeToday` calendar preview, `HomePulseFooter`), `Needs you` (`approvals` — stopping & waiting badge synced to macOS Dock badge).
- **Work:** `Work` overview + **5 Work Areas** (`Sales`, `Marketing`, `Finance`, `Operations`, `Make`), each with custom domain dashboards (`SalesBoard`, `MarketingBoard`, `FinanceBoard`, `OperationsBoard`: `DealsTable`, `CampaignTile`, `FigureTile`, `ListTile`, `PersonTile`, `ReadTile`, `GoingOutRows`, `RunningBar`) and skill-gated `StartGallery` starters (`SALES_STARTERS`, `MARKETING_STARTERS`, `FINANCE_STARTERS`, `OPERATIONS_STARTERS`, searchable via `StarterSearch`).
- **Records:** `Calendar`, `Rolodex` (People / Companies / Deals / Topics), `Routines`.
- **Chats:** Newest-first in rail (up to 15 shown + `"All chats (N)"`; collapsed rail has Chats dropdown with unread badge). Context menu (`SessionMenu.tsx`: right-click, double-click, Shift+F10): **Pin/Unpin**, **Rename** (`RenameField`), **Assign Work Area** (`No area` / `Make` / `Sales` / `Marketing` / `Finance` / `Operations`), **Delete** (confirmation dialog).
- **Account Footer & Off-Rail Pages:** `Activity` (`trail`), `Connectors` (lost-connector badge), `Settings`; off-rail via `⌘K`/links/voice: `Documents` (briefs & written docs with unread counts + inline `PageAsk`), `What Atlas knows` (`memory`).

### 3.2 Streaming, Mid-Run Steering, Threading & Split Pane
- **Send-to-User Streaming:** Atlas communicates via explicit `message` parts (`SentMessageView`) and `text` parts (`ReplyWords`), hiding noisy internal tool traces behind an animated `Orb` + debounced `StatusLine` (`HeldLine` avoids flicker; surfaces compaction status).
- **Mid-Run Corrections (Live UI Steering):** While Atlas streams (`canCorrect`), submitting in Composer injects a right-aligned `Correction` bubble inside the active reply (`"Atlas will read this next"` pulsing indicator) carrying text, files, Canvas selections, or review comments without terminating the turn. *(Note: Backend `skills/` still contains a legacy caveat noting `"messages during a turn"` as unsupported in certain contexts such as running subagents/routines.)*
- **Edit, Re-send, Regenerate & Stop:** Non-compacted user messages support inline editing (`MessageEditor.tsx`) or `Send again` (truncates session at `truncate_before_message_id` and re-runs); latest Atlas reply supports `"Ask it again"`; `Esc` (empty composer, no modal) or `Stop` sends `session.interrupt` (cleanly cancels uncreated sessions via `StoppedOpening`).
- **Emoji Reactions:** User messages and mid-run corrections display `ReactionPill` (`ReactToMessage` / `message.reaction`).
- **Virtualization & Pagination:** Short chats render directly; long chats seamlessly switch to `LongChat` (`@legendapp/list/react` `LegendList`) preserving reading anchor, with floating `"Jump to latest"` (`useScrollAway`), `"Show earlier messages"`, and automatic backfill when a pending card lives in earlier pages (`useWaitingCardsRead`).
- **Split-Screen `SidePane`:** Resizable (`PaneDivider`, persisted `$width`), expandable to full width (`FullBox` keeps composer + waiting count docked at bottom), dropdown switcher (`here.opened`) across all opened Files, Canvases, Docs, Coding Jobs, MCP Views, and Cloud Screen in the session.

### 3.3 Composer Capabilities Matrix

| Capability | Status | Exact Behavior & Implementation |
|---|---|---|
| **Draft Persistence** | **Yes** | Per-session unsent text & pending files (`store/unsent.ts`: `window.atlas.drafts` on Desktop; `localStorage` text + in-memory files on Web). |
| **File Attachments** | **Yes** | `+` picker (`AttachKey`), clipboard paste (`onPaste`), full-window drag-and-drop (`FileDrop`); enforces engine `MESSAGE_FILES` count & per-kind MB limits (`Picture`/`Audio`/`Video`/`Other`); image chips open `PictureViewer` lightbox. |
| **Context Chips** | **Yes** | `AttachedCardChip` (from `ResultCard` "Ask Atlas"), `PickedChip` (Canvas "Point at a part"), `shownFrom` (MCP View → `BoxHandles`). |
| **Inline Dictation Mic** | **Web only** | `DictateKey` renders only when `window.atlas.voice` exists (Web); Desktop relies on the global hardware Dictate key (`VoiceKeysHint`). |
| **Voice Mode** | **Yes (Push-to-Talk)** | Desktop: Global Compose hotkey (`⌥Space` / `Alt+Shift+Space`) hands words to `useConversationTarget("chat")` inside Atlas or floating Capsule outside. Web: TopBar `"Talk to Atlas"` hold button (`Ctrl+Shift+Space`) over `/voice/compose` WS. |
| **Slash Commands (`/`)** | **Missing** | No `/` command palette or autocomplete in `Composer.tsx` or `AskBox.tsx`. |
| **`@Mentions`** | **Missing** | No `@` autocomplete for files, people, connectors, or skills. |
| **Inline Per-Chat Model Picker** | **Missing** | Model & reasoning effort live globally in `Settings › Models` (`ModelsTab.tsx`). |
| **Message Quote / Reply-To** | **Missing** | Cannot quote/reply to a specific prior chat message. |

### 3.4 Search, Markdown Rendering, Notifications & Known UX Gaps
- **Global Search & Command Palette (`⌘K`/`Ctrl+K`, `Palette.tsx`):** Searches pages, work areas, starters, Rolodex people/companies, made files (`useMadeRows`), full-text chat transcripts (`sessions.search`, reserving up to 3 slots), plus `"Ask Atlas: '<query>'"`.
- **Markdown & Media (`markdown.tsx`, `markdown-repair.ts`, `media-lines.ts`):** `react-markdown` + `remark-gfm` (`skipHtml`), streaming syntax repair (`repairStreaming`), privacy-first external images (external `![](https://...)` renders as links, never `<img>`, preventing tracking pixels), `MEDIA:` lines render inline `FileCards`, internal `#atlas/` links navigate in-app, bare private URLs resolve fetched titles (`useLinkTitles`). Code blocks have Copy (1.8s `"Copied"`) but **no syntax highlighting** in chat markdown (syntax highlighting only exists in `files/TextViews.tsx` via `code-colours.ts`).
- **Context-Aware Notifications (`task-notifications.ts`, `main/task-alerts.ts`, `web/alerts.ts`):** Polls `notification.claim` every 5s per `device_id`, sends active viewing context (`viewing_session_id`, `viewing_document_id`, `viewing_execution_id`, `viewing_execution_ids`, `viewing_meeting_id`, `viewing_person_id`) when focused to suppress redundant alerts, acknowledges via `notification.ack` (OS notification with in-app toast fallback).
- **Known Chat/UX Gaps:** (1) Missing `/`, `@`, inline model picker, quote-reply, and desktop composer mic button; (2) no chat markdown code syntax highlighting; (3) unread (`store/seen.ts` → `atlas.sessions.seen`) and pinned chats (`store/pinned-chats.ts`) are stored in device-local `localStorage` and **do not sync across devices**; (4) no WYSIWYG Docs/Sheets editor.

---

## 4. Connectors, Auth, Networking & MCP

**Key Backend Files:** `atlas/native_connectors.py`, `atlas/apps.py`, `atlas/apps_*.py` (17 modules), `atlas/hosted_mcp_catalog.py`, `atlas/api/connectors.py`, `connections.py`, `connection_holds.py`, `stuck_connections.py`, `atlas/integrations/custom_mcp.py`, `mcp_stdio.py`, `public_address.py`, `tokens.py`, `atlas/store/permission_levels.py`, `atlas/devices/devices.py`, `atlas/connect_command.py`.
**Key Desktop Files:** `desktop/src/renderer/app/connectors/**` (`ConnectorsPage.tsx`, `AddAnApp.tsx`, `connector-categories.ts`, `HostedMcpCatalog.tsx`, `CustomMcp.tsx`, `LocalManage.tsx`, `MacManage.tsx`, `OtherWaysIn.tsx`, `ConsentSheet.tsx`, `OwnAppSetup.tsx`, `DisconnectSheet`, `ManageSheet.tsx`, `ConnectorActions.tsx`, `McpToolChoices.tsx`, `SourceMonitoring.tsx`, `ConnectorSkills.tsx`, `GitHubRepositories`).

### 4.1 Native Connectors (28 Total: 27 Tiled + `custom_mcp` — `atlas/native_connectors.py`)

Backend defines **11 Connectors-page shelves** (`SHELVES`: `crm`, `find_people`, `research`, `outreach`, `automation`, `finance`, `mail_and_calendar`, `chat`, `docs`, `projects`, `code`); Desktop `"Add an app"` groups connectors into **13 business categories** (`Communication`, `Sales`, `Marketing`, `Finance`, `Productivity`, `Customer support`, `Operations`, `HR and recruiting`, `Research`, `Data and analytics`, `Design and media`, `Engineering`, `Automation`).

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
| `finance` | `link` | Link (Stripe) | `sign_in` | No | No | `False` | No | Reads saved cards & agent spend limits; fills checkout purchases (US/CA, requires Link Allow + passkey). |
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
| *(untiled)* | `custom_mcp` | Custom MCP | `sign_in` / bearer / anonymous / stdio | No | No | — | No | Powers Hosted MCP Catalog entries, user-added HTTP/HTTPS MCP servers, and local `stdio` MCP servers. |

### 4.2 Apps Table (63 Total: 50 Active + 13 Switched Off — `atlas/apps.py`)

Defined across 17 modules (`apps_crm.py`, `apps_find_people.py`, `apps_find_people_api.py`, `apps_research.py`, `apps_research_apis.py`, `apps_outreach.py`, `apps_automation.py`, `apps_mail_and_calendar.py`, `apps_docs.py`, `apps_projects.py`, `apps_web_apis.py`, `apps_dataverse.py`, `apps_books.py`, `apps_mail_knowledge_apis.py`, `apps_twilio.py`, `apps_whatsapp.py`, `apps_zoho.py`, `apps_launch_connectors.py`):

**Active Apps (50):**
- **`crm` (8):** **Attio** (`attio`, OAuth, MCP), **Close** (`close`, OAuth, MCP), **folk** (`folk`, OAuth, MCP), **Streak** (`streak`, OAuth, MCP), **Copper** (`copper`, OAuth/Esoteria app, API), **Nutshell** (`nutshell`, API key, API), **Microsoft Dataverse** (`dataverse`, OAuth, API), **Zoho CRM** (`zoho_crm`, OAuth, API).
- **`find_people` (9):** **Hunter** (`hunter`, OAuth, MCP), **Prospeo** (`prospeo`, OAuth, MCP), **RocketReach** (`rocketreach`, OAuth, MCP), **Anymail Finder** (`anymailfinder`, OAuth, MCP), **Findymail** (`findymail`, OAuth, MCP), **SignalHire** (`signalhire`, API key bearer, MCP), **Tomba** (`tomba`, OAuth self-registered, API), **Icypeas** (`icypeas`, API key, API), **Blitz** (`blitz`, API key, API).
- **`research` (9):** **TheirStack** (`theirstack`, OAuth, MCP), **Store Leads** (`storeleads`, OAuth, MCP), **Coresignal** (`coresignal`, API key, API), **Monid** (`monid`, OAuth, API — $0 read-only allowlist), **Treg** (`treg`, OAuth, MCP), **Firecrawl** (`firecrawl`, API key, API), **Exa** (`exa`, API key, API), **Apify** (`apify`, API key, API), **Bright Data** (`bright_data`, API key, API).
- **`outreach` (5):** **Mailgun** (`mailgun`, API key, API), **AgentMail** (`agentmail`, API key, API), **Twilio** (`twilio`, API key + Account SID + Auth Token, API — SMS only), **WhatsApp Business** (`whatsapp_business`, system-user token + WABA/Phone/App Secret, API), **LinkedIn Publishing** (`linkedin_publish`, OAuth, API).
- **`automation` (4):** **n8n** (`n8n`, `address_then_sign_in`, MCP), **Okta** (`okta`, API key, API), **Gusto** (`gusto`, OAuth, MCP), **X** (`x`, OAuth, MCP).
- **`mail_and_calendar` (1):** **Calendly** (`calendly`, OAuth, MCP).
- **`docs` (6):** **Dropbox** (`dropbox`, OAuth, MCP), **Gamma** (`gamma`, OAuth, MCP), **Canva** (`canva`, OAuth, MCP), **Miro** (`miro`, OAuth, MCP), **Glean** (`glean`, API key, API), **DocuSign** (`docusign`, OAuth, MCP).
- **`projects` (7):** **Atlassian** (`atlassian`, OAuth, MCP), **Asana** (`asana`, OAuth, MCP), **monday.com** (`monday`, OAuth, MCP), **ClickUp** (`clickup`, OAuth, MCP), **Todoist** (`todoist`, OAuth, MCP), **Airtable** (`airtable`, OAuth, MCP), **Zoho Desk** (`zoho_desk`, OAuth, API).
- **`finance` (1):** **Zoho Books** (`zoho_books`, OAuth, API).

**Switched-Off Apps (13 — blocked in code & custom MCP host checks due to vendor ToS/policy reviews):**
- **CRM (4):** `dayai` (Day.ai), `affinity` (Affinity), `activecampaign` (ActiveCampaign), `intercom` (Intercom).
- **Find People (6):** `lusha` (Lusha), `leadmagic` (LeadMagic), `dropcontact` (Dropcontact), `bouncer` (Bouncer), `fullenrich` (FullEnrich), `zerobounce` (ZeroBounce).
- **Research (1):** `explorium` (Explorium).
- **Outreach (1):** `smartlead` (Smartlead).
- **Mail & Calendar (1):** `fireflies` (Fireflies).

### 4.3 Hosted MCP Catalog (214 Presets across 204 Unique Services — `atlas/hosted_mcp_catalog.py`)

**Auth breakdown:** **204 `oauth`**, **6 `bearer`** (`smartsheet`, `render`, `sonatype-cursor-plugin`, `superagent`, `readme`, `wrike`), **4 `anonymous`** (`infobip-mcp--infobip-search`, `infobip-mcp--infobip-deep-research`, `godaddy`, `excalidraw`).
**Hosted vs. Self-Hosted Defaults:** On **self-hosted Atlas**, all **214** presets are enabled by default (unless listed in `hosted_mcp.disabled`). On **hosted Atlas**, only **`granola`** (`starts_on=True`, with `meeting_notes` tool declaration) is enabled by default until enabled in `hosted_mcp.enabled`.

- **automation (18):** Adapter (`adapter-mind`), Artie (`artie`), Atlan (`atlan`), Composio (`composio`), DataGrout (`datagrout`), Executor (`executor`), Gumloop (`gumloop`), IFTTT (`ifttt`), Kody (`kody`), Mainframe (`mainframe`), Manufact (`manufact`), Modem (`modem`), Opsera (`opsera-devsecops`), Orthogonal (`orthogonal`), Spacefast (`spacefast`), Subtext US (`subtext--subtext`), Subtext EU (`subtext--subtext-eu1`), Zapier (`zapier`).
- **communications (25):** Ando (`ando`), Basecamp (`basecamp`), beehiiv (`beehiiv`), Bird (`bird`), Brevo (`brevo`), Buffer (`buffer`), ClickFunnels (`clickfunnels`), Customer.io (`customer-io`), Fastio (`fast-io`), Infobip messaging (`infobip-mcp--infobip-message`), Infobip search (`infobip-mcp--infobip-search`, anon), Infobip deep research (`infobip-mcp--infobip-deep-research`, anon), Infobip Observe (`infobip-mcp--infobip-observe`), Kit (`kit`), Klaviyo (`klaviyo`), Knock (`knock`), MailerLite (`mailerlite`), Migma (`migma`), Nitrosend (`nitrosend`), Plain (`plain`), postiz (`postiz`), Quo (`quo`), Resend (`resend`), Superhuman Mail (`mcp-mail`), Zernio (`zernio`).
- **data (18):** Adaption (`adaption`), Aleph (`aleph`), Amplitude (`amplitude`), Basedash (`basedash`), Braintrust (`braintrust`), ClickHouse (`clickhouse-cursor-plugin`), Fullstory (`fullstory`), Grafana Cloud (`grafana-cloud-mcp`), Hex (`hex`), Hugging Face (`huggingface-skills`), Pendo (`pendo-analytics`), PostHog (`posthog`), Postman (`postman`), prisma (`prisma`), Roboflow (`roboflow`), Semrush (`semrush`), Smartsheet (`smartsheet`, bearer), Statsig (`statsig`).
- **design (28):** 21st.dev (`21st`), Cartesia (`cartesia`), Descript (`descript`), ElevenLabs (`elevenlabs`), fal (`fal-ai`), Framer (`framer`), HeyGen (`heygen`), Higgsfield (`higgsfield`), HTML/CSS to Image (`html-css-to-image`), invideo (`invideo`), Krea (`krea`), Magic Patterns (`magic-patterns`), MagicPath (`magicpath`), Mobbin (`mobbin`), Mural (`mural`), Mux (`mux`), OpusClip (`opusclip`), Pascal (`pascal-agent-skills`), PicsArt (`picsart`), QuiverAI (`quiverai`), Refero (`refero`), Restream (`restream`), Riverside (`riverside`), Runway (`runway`), Runway Dev (`runway-api`), Slides.com (`slides`), Streamline Icons (`streamline-icons`), Wonder (`wonder`).
- **engineering (40):** Bitrise (`bitrise`), Buildkite (`buildkite`), CircleCI (`circleci`), Cisco ThousandEyes (`thousandeyes`), Clerk (`clerk`), Cloudflare (`cloudflare`), Dash Security (`dash`), DigitalOcean (`digitalocean`), Floot (`floot`), GitLab (`gitlab`), GoDaddy (`godaddy`, anon), IcePanel (`icepanel`), incident.io (`incident-io`), Jam (`jam`), LaunchDarkly feature flags (`launchdarkly--launchdarkly-feature-management`), LaunchDarkly AI Configs (`launchdarkly--launchdarkly-ai-configs`), Lightrun (`lightrun-ai`), Lovable (`lovable`), Macaly Cloud (`macaly-code`), Meticulous (`meticulous`), Mintlify (`mintlify-cursor-plugin--mintlify-admin`), Neon Postgres (`neon-postgres`), PlanetScale (`planetscale`), Railway (`railway`), Render (`render`, bearer), Replit (`replit`), Resolve AI (`resolve-ai`), Revyl (`revyl`), Scandit (`scandit-sdk`), Sentry (`sentry`), Sonatype (`sonatype-cursor-plugin`, bearer), Supabase (`supabase`), Superagent (`superagent`, bearer), TierZero (`tierzero`), Token Security (`token-security`), Tuist (`tuist`), Turso (`turso`), Upstash Redis (`upstash`), Vercel (`vercel`), WorkOS (`workos`).
- **productivity (61):** AirOps (`airops`), Allo (`allo`), Ashby (`ashby`), AthenaHQ (`athenahq`), ChatPRD (`chatprd`), Circleback (`circleback`), Cloudinary assets (`cloudinary--cloudinary-asset-mgmt`), Cloudinary settings (`cloudinary--cloudinary-env-config`), Cloudinary metadata (`cloudinary--cloudinary-smd`), Coda (`coda`), Contracko (`contracko`), Craft (`craft`), Envoy (`envoy`), Excalidraw (`excalidraw`, anon), Extend (`extend`), Falconer (`falconer`), Fathom (`fathom`), Feishu (`feishu`), Flexport (`flexport`), Freight Right (`freightright`), GitBook (`gitbook`), GitHits (`githits`), **Granola** (`granola`, `starts_on`, `meeting_notes`), Greenhouse (`greenhouse`), Guru (`guru`), Kapa (`kapa`), Lark (`lark`), Listen Labs (`listen-labs`), Mem (`mem`), Mem0 (`mem0`), Otter.ai (`otter`), Perspective AI (`perspective-ai`), Pi Security (`pi-security`), Plaud (`plaud`), Profound (`profound`), QRStuff (`qrstuff-mcp-server`), Raisely (`raisely`), Read AI (`read-ai`), ReadMe (`readme`, bearer), Readwise (`readwise`), RevenueCat (`revenuecat`), Ryze AI (`ryze-ai`), Sanity (`sanity`), SenseLab (`senselab`), Speko (`speko`), SuperMe (`superme`), TinyFish (`tinyfish`), Trello (`trello`), TubeAlfred (`tubealfred-youtube`), Typeform (`typeform`), Upwork (`upwork`), UserTesting (`usertesting`), Vertiso Memory (`vertiso-memory`), Vexo (`vexo`), Webflow (`webflow`), Windmill HR (`windmill-hr`), Wispr Flow (`wispr-flow`), Wix (`wix`), WordPress.com (`wordpress-com`), Workable (`workable`), Wrike (`wrike`, bearer).
- **research (10):** Ahrefs (`ahrefs`), Context.dev (`context-dev`), Context7 (`context7`), Daloopa (`daloopa`), S&P Global (`sp-global`), Tavily (`tavily`), You.com search (`you--you`), You.com finance (`you--you-finance`), You.com research (`you--you-research`), You.com discover (`you--you-discover`).
- **sales (14):** Amplemarket (`amplemarket`), Cello (`cello`), Clarify (`clarify`), Clearskies (`clearskies`), Crustdata (`crustdata`), Gojiberry AI (`gojiberry`), Gong (`gong`), Harmonic (`harmonic`), Juicebox (`juicebox`), Landbase (`landbase-agent-plugins`), Monaco (`agent-plugins`), Outreach (`outreach`), Simmie (`simmie`), ZoomInfo (`zoominfo`).

### 4.4 Local OS / Device Bridges (10 Bridges — `atlas/devices/devices.py`)

Desktop clients connect outbound over persistent `WS /device` and advertise toggled connectors:
1. `apple_notes` (Apple Notes — read/create/append)
2. `imessage` (iMessage — search/read/list/attachments/send)
3. `mac_files` (Files — search/list/read/open/edit; macOS, Windows, and engine-local Linux via `ENGINE_DEVICE_ID`)
4. `mac_commands` (Commands — run/check/stop shell commands + local coding jobs on macOS/Linux)
5. `mac_apps` (Apps — background AX/UIA/AT-SPI2 UI control of desktop apps)
6. `mac_screen_control` (Full-screen control — foreground desktop input under time-limited per-task `ScreenLeases`)
7. `mac_contacts` (Contacts — read-only lookup)
8. `apple_mail` (Apple Mail — search/read/draft)
9. `obsidian` (Obsidian — search/read/create/append/edit vault notes; macOS & Windows)
10. `mac_glances` (Glances — ambient front-window text capture; also powers `"Open on N days in the past month"` connector suggestions in `atlas/api/connectors.py`)

### 4.5 Custom HTTP MCP, Local `stdio` MCP, Tailscale, Auth, Refresh & Tool Governance
- **Custom HTTP MCP (`custom_mcp.py`, `public_address.py`):**
  - **Hosted Atlas:** `PublicOnly` (HTTPS only, DNS-pinned `PublicTransport` blocking DNS rebinding, loopback, RFC1918, Tailscale/CGNAT, link-local, 6to4, NAT64).
  - **Self-Hosted Atlas (`allow_loopback_endpoints=True`):** `LocalOrPublic` — permits HTTP/HTTPS to **public, loopback (`127.0.0.1`/`localhost`), RFC1918 LAN, and Tailscale/CGNAT (`100.64.0.0/10`)** while still blocking link-local metadata (`169.254.0.0/16`, `fe80::/10`), multicast, and unspecified IPs.
  - Rejects credential query params (`token`, `api_key`, `bearer`, etc.); enforces max **500 tools**, 256-char tool names, 20k-char descriptions, JSON Schema Draft 2020-12 (local-only `$ref`), **1 MiB** max total definitions, and secret-leak scanning; supports sealed **MCP Apps** (`McpAppPage`).
- **Local `stdio` MCP (`mcp_stdio.py`, self-hosted only):** Spawns binary via `create_subprocess_exec` (no shell), strips host env to `_SAFE_INHERITED_ENV` (blocking `ATLAS_VAULT_KEY`/`ATLAS_HOME`), injects sealed per-connection env vars, JSON-RPC 2.0 over stdin/stdout (2 MiB line cap, 20s timeout, spawns per call/list and tears down cleanly).
- **Tailscale Remote Access (`atlas/connect_command.py`):** `atlas connect --tailscale` detects `tailscale ip -4` and issues a connect code for remote desktop pairing over LAN/Tailscale/SSH.
- **Auth, Consent, Token Refresh & Re-Auth (`tokens.py`, `connections.py`, `connection_holds.py`, `stuck_connections.py`, `ConsentSheet.tsx`):**
  - Signed Mac builds bundle Esoteria OAuth client IDs (`esoteria-apps.ts`) for 1-click Google, Microsoft, Slack, Linear, and GitHub sign-in; source builds guide `OwnAppSetup.tsx` / `OwnAppTokenSetup.tsx`. Supports multi-account (`Add another account`/`Switch account`), pre-connect data-sharing consent drawer (`ConsentSheet.tsx` — for Google, lists every active AI service and blocks providers without no-training guarantees as of 0.1.15), and drag-and-drop CSV/LinkedIn uploads (`OtherWaysIn.tsx`).
  - Tokens & keys live as `0600` JSON in `0700` `credentials/`, sealed with **AES-256-GCM** (HKDF keys from `ATLAS_VAULT_KEY`) with per-connection lock files preventing concurrent refresh races.
  - Revoked/expired tokens enter `needs_reconnect` with `sign_out_reason`, `blocked_products`, Google Security Checkup help links, held-work counts (`connection_holds.py`), and proactive recovery (`stuck_connections.py` + `LostBanners`).
  - Disconnect (`remove_connection` / `DisconnectSheet`) revokes upstream tokens, deletes credentials, and supports `"Keep it"` vs. `"Delete it"` (`forget=True` on Google purges all synced mail/calendar/files/quotes/unrecorded meetings).
- **Per-Action & MCP Tool Filtering (`permission_levels.py`, `ConnectorActions.tsx`, `McpToolChoices.tsx`, `SourceMonitoring.tsx`, `ConnectorSkills.tsx`, `GitHubRepositories`):**
  - Every connected action has `enabled`, `level` (`always_allow` | `auto_review` [default] | `needs_approval`), and `drafts_off` (default `False`).
  - Discovered Custom & Hosted MCP tools start **disabled** (`enabled=False`) until user-clicked; schema changes on `custom_mcp.refresh` automatically re-disable modified tools. Agent tools can never mutate `permission_levels`.
- **Observed Connector Gaps:** Cannot add a brand-new OAuth connector directly inside chat (`AskToConnect` opens Connectors UI, except key-only cards); incomplete deep MCP coverage flagged in skills for Figma canvas editing, Glean, Atlassian, Google MCP bridge, Notion database properties, and Dropbox shared links.

---

## 5. Coding, Cloud Agents, App Building/Hosting & Canvas/Make

**Key Backend Files:** `atlas/coding_agent_kinds.py`, `coding_job_results.py`, `coding_job_github.py`, `tools/coding_agent.py`, `tools/canvases.py`, `api/canvas_pages.py`, `document_models.py`, `builder/`, `skills/app-creation/SKILL.md`.
**Key Desktop Files:** `desktop/src/main/coding-jobs/` (34 files), `coding-tool-setup/` (2 files), `project-folders/` (1 file), `desktop/src/canvas/**`, `desktop/canvas/compile.mjs`, `desktop/src/main/canvas-frames.ts`, `canvas-pdf.ts`, `desktop/src/renderer/app/files/CanvasFrame.tsx`, `DocPane.tsx`, `app/make/**`, `settings/CodingTab.tsx`.

### 5.1 Coding Agents & Harnesses (4 Built-In + 7 Open-Source ACP Presets + Up to 20 Custom ACP)
- **Built-In Drivers (`atlas/coding_agent_kinds.py`):**
  1. **`pi`** (`DEFAULT_AGENT`) — open-source coding agent (`@mariozechner/pi-coding-agent` RPC mode locally, routed through Atlas's model relay).
  2. **`atlas`** — Atlas's native coding agent loop (locally backed by **OpenCode 2** via loopback model `relay.ts`).
  3. **`claude_code`** — Anthropic Claude Code (config-gated behind `config.yaml` until legal OK; cloud computer sign-in or user's Mac; SHA-256 verified install for subscription plans).
  4. **`codex`** — OpenAI Codex (config-gated behind `config.yaml` until legal OK).
- **Open-Source ACP (Agent Client Protocol JSON-RPC 2.0) Harnesses (`acp:<slug>`):** Up to **20** user-configured ACP harnesses (strictly validated command, args, and isolated dotfolder `state_dirs`, blocking `.ssh`, `.aws`, `.docker`, `.kube`, `.git`, `.config/gh`), with **7 built-in presets**: **OpenCode** (`opencode`), **OpenHands** (`openhands`), **Qwen Code** (`qwen`), **Hermes** (`hermes`), **Kimi CLI** (`kimi`), **Goose** (`goose`), **Cline** (`cline`).
- **Execution Places, Sandboxing & Limits:**
  - Runs on **Cloud Computer** (bubblewrap sandbox + isolated agent state dir) OR **User's Local Machine** (`macos` / `linux` when Commands is enabled; macOS `/usr/bin/sandbox-exec` [`box.ts`] or Linux `/usr/bin/bwrap` [`bubblewrap.ts`, `linux-box.ts`] + seccomp Unix-socket `EACCES` filter [`socket-filter.ts`]).
  - Local jobs clone repos or create git worktrees (`side-copy.ts`) on discovered Project Folders (`coding.projects`), keep coding skills isolated, scrub stray processes/git locks (`strays.ts`, `left-locks.ts`), and push branches / open PRs outside the sandbox from a bare copy using user's `gh` (`push.ts`, `pull-request.ts`, `PublishGitHubBranch`). Git credentials are isolated so coding jobs cannot silently push.
  - Max **2 concurrent jobs** per machine (`MOST_RUNNING = 2`), **24-hour** max wall clock (`LONGEST_JOB`).
  - **12 Local Coding RPCs:** `coding.start`, `coding.reply`, `coding.stop`, `coding.status`, `coding.dump`, `coding.transcript`, `coding.diff`, `coding.open_folder`, `coding.remove`, `coding.pull_request`, `coding.check`, `coding.artifact`.
  - **Coding Tool Discovery (`coding-tool-setup/`, macOS):** After explicit approval (`coding_tools.read`), inspects `~/.claude` / `~/.claude.json` and `~/.codex` to discover MCP servers, plugins, skills, commands, session counts, and redacted prompt history (`shortened.ts`).

### 5.2 Canvas TSX Interactive Artifact Engine (`desktop/src/canvas/**`, `compile.mjs`, `CanvasFrame.tsx`)
- **Strict Server-Side TSX Compiler (`desktop/canvas/compile.mjs`):** Persistent JSON-lines Node.js compiler running strict TypeScript (`strict: true`, `noUncheckedIndexedAccess: true`) against `desktop/src/canvas/kit/index.ts`.
  - **Security & Design Linter:** Refuses all imports except `"atlas/canvas"`, rejects network/escape globals (`fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `sendBeacon`, `RTCPeerConnection`, `Worker`, `serviceWorker`, `WebTransport`, `location`, `eval`, `Function`, `*.constructor`, computed global indexing), and forbids hardcoded color literals (`#hex`, `rgb()`, `hsl()`, `oklch()`) on paint props — enforcing `useCanvasTheme()` Light/Dark/Obsidian parity.
  - **AST Source-Location Instrumentation:** Injects `__at="line:col"` and `__block="<Name>"` on every kit component for exact click-to-source mapping.
- **Sealed Runtime (`runtime.tsx`, `main/canvas-frames.ts`, `atlas/api/canvas_pages.py`):** Strict nonce CSP (`sandbox allow-scripts`, `default-src 'none'`, `webrtc 'block'`, zero outbound network); Desktop uses sealed custom protocol, Web uses `/canvases/<fileId>?theme=<theme>`; hover pre-render cache (`kept-canvas-frames.tsx`).
- **Complete `"atlas/canvas"` Kit (13 Modules):**
  - *Layout & Text:* `Page` (`column`/`wide`/`full`), `Section`, `Text`, `Callout` (`info`/`success`/`warning`/`danger`), `Quote`, `Divider`, `TableOfContents`, `Status`, `Grid` (2–7 cols), `Metrics`, `Segmented`.
  - *Charts (`charts.tsx`):* `Legend`, `Bars`, `Columns`, `ColumnSeries` (+ `ReferenceLine`), `LineChart` (+ `LineAnnotation`), `Pie`, `StackedBars`, `Scatter`, `Heatmap`, `CalendarHeatmap`.
  - *Diagrams (`diagrams.tsx`):* `computeDAGLayout`, `Diagram` (`box`/`decision`/`terminal`/`person`), `Matrix2x2`, `Venn`.
  - *Tables & Lists:* `Table`, `BulletList` (`pro`/`con`), `NumberedList`, `Steps`, `Checklist`, `Rows`, `Properties`, `ProsCons`.
  - *Calendar & People:* `DayView`, `WeekView`, `MonthView`, `Avatar`, `AvatarStack`.
  - *Math & Media:* `Equation`, `Frac`, `Paren`, `Pow`, `Sqrt`, `Sum`, `Image` (verified base64 `data:image/*` via `SaveCanvasImage`), `LinkCards`.
  - *Interactive Controls & Live Data:* `Button`, `Checkbox`, `Input`, `Select`, `Toggle`, **`ReplyButton`** (posts user-activated reply into chat, 6s throttle); `useSource(id)` + `SourceStamp` + `LiveBar` (bound via `SetCanvasData` with user consent & manual/live refresh).
- **Canvas Collaboration, Versioning & Export:**
  - **"Point at a part":** Block-picker mode inside iframe emits `{ file_id, at, block, row, text }` to chat Composer (`PickedChip`) or Make revise box.
  - **Pinned Review Comments:** `"Comment"` mode queues block notes in `ReviewCommentsTray` → `"Apply N comments"` sends all in one turn.
  - **Versioning & Export:** Auto-polls every 15s (`FOLLOW_MS`), `v1..vN` `VersionHistoryBar`, `VersionDiffView`, `Good page`/`Bad page` rating, PDF export (Desktop via `canvas-pdf.ts`), and `LinkGuard` confirmation dialog on external links.

### 5.3 Make Studio & Verified Document Generation (`app/make/**`, `atlas/document_models.py`)
- **Make Studio (`app/make/**`):** Creation studio & gallery for `Anything`, `Picture` (aspect ratios `1:1`, `4:3`, `3:4`, `16:9`, `9:16`, reference image uploads, inline model setup strip), `Deck`, `Document`, `Sheet`, `Canvas`, and **`Tool`** (`app-creation` skill). `Video` and `Audio` are stubbed with `coming: true`.
  - **`PieceView`:** Full-width reader, `Versions.tsx`, inline revision `MakeBox` (with Canvas Point-at-a-part), voice commands (`"Show last"`, `"Download it"`), delete/share/Drive controls.
  - **`Sites and apps` Shelf (`SitesShelf.tsx`, `SiteView.tsx`):** Groups coding-job projects into tiles with screenshot previews, active build orb/timer, summary, expandable `CodingJobView` rows, and direct revision via `MakeBox`.
- **Verified Office & Markdown Artifacts (`atlas/document_models.py`, `WriteDocument`, `CheckDocument`, `WriteDoc`):**
  - `.docx` / `.pdf` (`Block`: `paragraph`, `heading`, `table`, `page_break`, `image`), `.xlsx` (`Sheet`: rows, cells, formula `expected` verification, charts), `.pptx` (`Slide`: layout matching, placeholders, tables, native `SlideChart` [`column`, `bar`, `line`, `pie`], cropped pictures, speaker notes, `storyboard=True`), `.html` single-file pages, and versioned Markdown `Doc`s.
  - Independent post-generation `Verification` (`structure`, `content`, `layout`, `calculation`, rendered visual preview checks via LibreOffice).

### 5.4 App Building & Hosting — Exact Boundaries (Code-Verified)
- **Note on `atlas/builder/`:** Not an App Builder — it is Esoteria's hosted **server profile & subscription lifecycle provisioner** (hosted user profiles, Stripe plan sweeps, guest free weeks, invite rewards, disk/model health alerts).
- **What Atlas CAN build:** (1) Private offline Canvases (`WriteCanvas`); (2) Private offline single-file `.html` pages (`WriteDocument`); (3) External full-stack apps delegated via MCP connectors (**Lovable**, **Replit**, **Vercel**, **Webflow**, **Wix**, **Framer**, **Supabase**, **Neon**, **Turso**, **Railway**, **Render**, **Clerk**, **WorkOS**) or `CodingAgent` → GitHub PRs.
- **Explicit Limits (`skills/app-creation/SKILL.md`):**
  - ❌ **No built-in public web-app / page hosting** (`"Atlas can't do this step yet: public pages"` — no public URL `artifact.share`).
  - ❌ **No built-in full-stack app runtime with managed per-app database, server endpoints, or end-user auth** (`"Atlas can't do this step yet: apps that save data"` — no `artifact.create_web_fullstack`).

---

## 6. Messaging Channels, Email & Connected-App Presence

**Key Files:** `atlas/native_connectors.py`, `atlas/apps_twilio.py`, `atlas/apps_whatsapp.py`, `atlas/apps_mail_knowledge_apis.py`, `atlas/routes/`, `desktop/src/main/imessage/` (8 files), `desktop/src/main/apple-mail/` (2 files).

### 6.1 Complete Messaging & Email Channel Matrix

| Channel | Mechanism & OS | Read | Write / Send | Inbound Push / Events | Notes, Details & Gaps |
|---|---|---|---|---|---|
| **Gmail / Outlook Email** | Native OAuth (`google`, `microsoft`) | Yes | Yes (draft / send) | Yes (`POST /events/google/{route}` Gmail Pub/Sub; `POST /events/graph/{route}` MS Graph) | Full thread read, attachments, signatures, send-as aliases, `Save to Gmail/Outlook Drafts`. |
| **Apple Mail** | Local Mac bridge (`apple_mail`, macOS JXA) | Yes | Draft only (`DraftMacMail`) | Local poll | Never marks messages read or auto-sends; creates drafts in Mail.app (`mail.accounts`, `mail.search`, `mail.read`, `mail.draft`). |
| **AgentMail / Mailgun** | Apps Table API key | Yes | Yes | Via polling/API | AgentMail limited to 1 inbox; no built-in "Atlas's own inbox" address yet. |
| **Slack** | Native OAuth (`slack`) | Yes | Yes (send/edit/delete/react/status) | Yes (`POST /events/slack/{route}` Events API) | Channels, private channels, DMs, group DMs, multi-workspace disambiguation. |
| **iMessage** | Local Mac bridge (`imessage`, macOS) | Yes | Yes (`SendIMessage`) | Yes (`device.imessage`) | Reads `~/Library/Messages/chat.db` (Full Disk Access), decodes macOS 13+ `attributedBody` NeXT `typedstream`, folds tapbacks (2000–3999) & group events, streams attachments ≤100 MiB with `sips` HEIC→JPEG, stages outgoing attachments, sends via parameterized AppleScript. 1:1 iMessage can bypass draft if `drafts_off`; SMS fallback always requires card. |
| **Microsoft Teams** | Native OAuth (`microsoft` Graph) | Yes | Via `RunMicrosoftMethod` | Yes (`graph.teams`) | Covered under Microsoft 365 connector. |
| **SMS (Twilio)** | Apps Table (`twilio`, Account SID + Auth Token) | Yes | Yes (approved SMS) | Yes (`POST /events/twilio/{route}`) | **US1 SMS only — NO voice calling.** |
| **WhatsApp Business** | Apps Table (`whatsapp_business`) | Yes | Yes (text & approved templates) | Yes (`GET/POST /events/whatsapp_business/{route}`) | Requires dedicated Meta Business App + WABA + System User token + App Secret — **NOT a personal WhatsApp QR bridge**. |
| **Feishu / Lark / Basecamp / Plain / Quo / Bird / Superhuman Mail** | Hosted MCP Catalog (OAuth) | MCP | MCP | No push | Available via Hosted MCP Catalog (self-hosted default on; hosted requires enablement). |
| **Telegram** | **NONE** | ❌ | ❌ | ❌ | Not in native, apps, or Hosted MCP catalog (Custom MCP only). |
| **Discord** | **NONE** | ❌ | ❌ | ❌ | Not in native, apps, or Hosted MCP catalog (Custom MCP only; detected for local meeting recording only). |
| **Signal / Personal WhatsApp** | **NONE** | ❌ | ❌ | ❌ | No personal WhatsApp bridge or Signal integration. |
| **Atlas's Own Email / Phone** | **NONE** | ❌ | ❌ | ❌ | Explicitly flagged in skills (`"Atlas can't do this step yet: an inbox of Atlas's own"`). |

---

## 7. Routines, Event Triggers, Proactivity & Briefs

**Key Files:** `atlas/proactive/`, `atlas/config_proactivity.py`, `atlas/config_briefs.py`, `atlas/attention_command.py`, `atlas/decision_models.py`, `atlas/api/background_loops.py`, `own_work.py`, `source_observers.py`, `brief_*.py`, `comebacks*`, `contracts/routines.py`, `atlas/routes/`, `atlas/gateway/shared_doors.py`, `relay_broker.py`.

### 7.1 Supervised Background Loops & Ambient Event Pipeline
All loops run under `BackgroundLoops` supervision with exponential restart backoff (`1s` → `300s`), `15 min` loop guardrails, and atomic `paused()` support (used by `"Forget everything"`):
- **`source_observers` (4 sub-loops):** `source_production` (polls/ingests external changes), `source_admission` (runs ambient **Decision model** classifier → wakes Atlas), `stuck_connections` (monitors broken/reauth connections), `first_discovery` (initial onboarding discovery scan).
- **Other Core Loops:** `briefs` (`brief_delivery.recover`), `linear_events` (`linear_events.recover`), `github_routines`, `routine_rewrites`, `routine_descriptions`, `financial_research`, `teaching`, `task_recovery`, `rolodex_changes`, `computer_stages`, `closed_windows`, `hand_over_expiry`, plus relay/heartbeat loops when paired to the hosted gateway.
- **Verified Webhook Routes (`atlas/routes/`):** `POST /events/google/{route}` (Gmail Pub/Sub, Calendar, Drive, Chat, Meet), `POST /events/graph/{route}` (MS Graph mail, calendar, drive, Teams, transcripts), `POST /events/slack/{route}`, `POST /events/linear/{route}`, `POST /events/github/{route}`, `POST /events/custom/{route}`, `POST /events/twilio/{route}`, `GET/POST /events/whatsapp_business/{route}`. Shared hosted doors multiplex via `broker.py` / `shared_doors.py`, or relay to self-hosted engines over outbound WebSocket (`relay_broker.py`).
- **Ambient Decision Model Filter (`atlas/decision_models.py`):** Filters noisy events before waking the primary LLM using configurable fast models (`off`, `llm`, `auto`, or dedicated `openai`, `anthropic`, `perplexity`, `openrouter`, `gemini`, `deepseek`, `typesafe` [TypeSafe Jev], `local` Ollama/LM Studio). Also scores `ends_item` to detect when an Open Item's `done_when` condition has been met.

### 7.2 Routines (`atlas/proactive/scheduler.py`, `contracts/routines.py`)
- **4 Trigger Kinds:**
  1. **`schedule`:** 5-field cron (user's or explicit timezone), optionally paired with **5 zero-LLM `RoutineWatch` diff checkers** (`page` [public HTTPS], `feed` [RSS/Atom], `hacker_news` [story/topic], `mail` [mailbox + sender filter], `web` [Perplexity monitor]) — unchanged watches exit quietly with **zero LLM calls**.
  2. **`once`:** One-shot scheduled timestamp.
  3. **`event` (19 `RoutineEventSource` values):** `linear.issue`, `slack.thread`, `mail.changed`, `business.changed`, `declared.changed`, `device.file`, `device.imessage`, `device.note`, `device.obsidian`, `google.calendar`, `google.drive`, `google.chat`, `google.meet`, `graph.mail`, `graph.calendar`, `graph.drive`, `graph.teams`, `graph.transcripts`, `custom.webhook`.
  4. **`github` (15 `GitHubEvent` types):** `pr-opened`, `pr-pushed`, `pr-merged`, `pr-closed`, `review-requested`, `review-approved`, `review-changes-requested`, `review-commented`, `pr-comment`, `inline-review-comment`, `review-thread-resolved`, `review-thread-unresolved`, `issue-assigned`, `ci-passed`, `ci-failed` (with `pr`, `user_allowlist`, `ci_branch` filters; single-PR routines auto-delete on merge/close).
- **Execution Semantics:** Atomic occurrence dedupe, non-overlapping runs (event bursts **attach** to a waiting run), persistent `routine_memory`, read-only **dry runs** (`routine_dry_run` toolset), lifecycle states (`active`, `paused`, `stopped`, `completed`, `expired`), stuck-routine recovery (`connect`, `take_over`, `try_again`, `answer`).

### 7.3 Hourly Rounds, Comebacks, Briefs & Attention Budget
- **Hourly Rounds (`proactivity.rounds`):** Default `every_minutes: 60`, active `08:00`–`20:00` local time; sweeps non-push sources, checks Open Items, spawns Wake-ups (`origin="round"` or `"check"`). Rounds never bring approval cards directly (`LeftToCheck` defers to an Open Item check).
- **Comebacks (`atlas/api/comebacks*`, `comeback_news.py`, `Comeback.tsx`):** Returns to an existing chat thread when an unfinished waiting item or follow-up comes due.
- **Briefs & Meeting Write-Ups (`config_briefs.py`, `briefs.py`, `meetings.py`):**
  - `morning` brief (default `06:00` local).
  - `pre` (pre-meeting brief; `brief_pre_lead`: `15_minutes`, `30_minutes`, `60_minutes`, or `day_before` [default: day-before for first external meetings, 60m for others]).
  - `post` (post-meeting write-up generated after recording finishes: structured decisions, promises [`WhosePromise`, `PromiseDoer`, `PromiseFiled`], risks [`said`|`inferred`], thumbs-up/down verdict).
- **Throttling, Quiet Hours & Deterministic Attention Budget (`config_proactivity.py`, `attention_command.py`):**
  - **Bringing level:** `quiet` (3 notices/day), `balanced` (default 10/day), `eager` (20/day).
  - **Writing First (`SetWritingFirst`):** User-configured quiet hours (`HH:MM`–`HH:MM`, overnight wrap) + custom daily cap; outside hours, unsolicited notices queue silently while rounds/checks still run.
  - **Attention Budget (`proactivity.attention` + `atlas attention` CLI):** Permanently suppresses declined topics until `atlas attention reopen <topic>`; triggers **7-day cooldown** on unanswered (`unanswered_after_hours=24`) or declined offers (`cooldown_scope: category` default; `strict: true` enforces global cooldown, `max_unsolicited_per_24h=1`, and fail-closed working-hours gate).
  - **Pause/Resume:** `proactivity.enabled: false` pauses collection/wakes/rounds while preserving watermarks so resume catches up cleanly (`catchup_days=7`, max 30).

---

## 8. Computer, Browser, Local OS Control, Files & Library

**Key Backend Files:** `cloud_computer/cloud_computer/`, `atlas/cloud_computer_docker.py`, `cloud_computer_smolvm.py`, `smolvm_runtime.py`, `atlas/machines/`, `atlas/tools/registry.py` (`cloud-computer` [47], `computer` [32], `mac` [18]).
**Key Desktop Files:** `desktop/src/main/mac-files/` (11), `mac-apps/` (2), `mac-commands/` (4), `screen-control/` (5), `compose/` (21), `glances/` (7), `permission-coach/` (4), `obsidian/` (9), `apple-notes/` (2), `mac-contacts/` (1), `mac-route/` (6), `project-folders/` (1), `desktop/src/renderer/app/files/**`, `app/screen/**`, `app/teaching/**`, `app/documents/**`, `app/trail/**`, `app/calendar/**`, `app/rolodex/**`.

### 8.1 Cloud Computer: 3 Runtime Backends, Sandboxing & Browser Automation
- **3 Runtime Backends:**
  1. **Hosted AWS EC2 Fleet (`atlas/machines/aws.py`, `fleet.py`, `broker.py`, `service.py`):** Per-user dedicated EC2 instance with idle hibernation/sleep, EBS persistence, wake-on-demand.
  2. **Self-Hosted Docker (`atlas/cloud_computer_docker.py`):** `atlas cloud-computer docker` runs the systemd cloud-computer image on `127.0.0.1:18790` with persistent `atlas-cloud-computer-data` volume (`--cap-add=SYS_ADMIN`).
  3. **Self-Hosted `smolvm` MicroVM (`cloud_computer_smolvm.py`, `smolvm_runtime.py`):** Hardware-isolated Linux microVM (`debian:13-slim`, default 30 GiB / min 20 GiB disk) running Chrome, Xvnc, openbox, bubblewrap terminal, coding jobs, and guest `nftables` **without Docker or `--privileged` containers**, plus named **VM checkpoints** (`_checkpoints_dir`).
- **Disk & Terminal Sandboxing (`cloud_computer/cloud_computer/`):**
  - Persistent `/data/home` (chats, routines, coding-jobs, uploads, downloads) + kernel-capped 10 GiB `/data/projects` (soft 2 GiB / hard 512 MiB disk-pressure warnings).
  - Every `Shell` command runs inside **bubblewrap (`bwrap`)** (`terminal_sandbox.py`) with egress proxy (`egress_policy.py`, `egress_proxy.py`) and strict credential isolation (shell never sees browser sign-ins; coding jobs see only their own state dir).
- **Browser, Take Over, Teaching & Mac Route (`browser*.py`, `mac_route.py`, `desktop/src/main/mac-route/`):**
  - Persistent real Chrome with saved sign-ins (`sign_ins.py`), idle tab freezing & browser parking (`idle_closing.py`), 47 `cloud-computer` tools (DOM element/region/pixel targeting, `RunBrowserCode`, `SavePageAsPdf`, `RecordScreen`, `PublishScreenRecording`, `CaptureComputerAudio`), **Web Bot Auth** HTTP message signatures (`web_bot_auth.py`), automatic parked sends (`browser_parked_send.py`), and private Vault/password-manager/checkout fills (`private_fill.py`, `password_managers.py`, `checkout.py`).
  - **Live Screen & Teaching (`app/screen/**`, `app/teaching/**`):** Interactive noVNC + frame-streaming `ScreenPane` with `BrowserBar` (tabs, URL bar, find-in-page, zoom, uploads/downloads, media controls), `Take over`/`Hand back`, and `TeachingPanel` workflow demonstrations.
  - **Chrome Mac Route (`desktop/src/main/mac-route/`, macOS):** Secondary `WS /mac-route` tunnel proxying Cloud Computer HTTP/HTTPS browsing (ports 80/443 only, up to 128 concurrent streams, 5-min idle timeout) through the user's residential Mac IP; resolves DNS once and blocks private/loopback/CGNAT/Tailscale/non-global-IPv6 ranges (`public-address.ts`) to prevent SSRF.

### 8.2 Local OS Control: Background Apps, Foreground Screen Control, Files & Shell
- **Background Per-App UI Automation (`mac-apps/`, macOS / Windows / Linux):** 15 RPCs (`apps.list`, `resolve`, `state`, `screenshot`, `focus`, `click`, `drag`, `move`, `scroll`, `key`, `type`, `set_value`, `action`, `wait`, `permissions`) routed to native helper `app-*` (macOS AX, Windows UIA + Win32 `EM_REPLACESEL`/`WM_VSCROLL`/`BN_CLICKED` with 3s per-process worker timeout, Linux X11 + AT-SPI2 over D-Bus with 3s timeout; pure Wayland returns `wayland_unsupported`). Verified against `app_changed` bundle-ID drift.
- **Foreground Full-Desktop Screen Control (`screen-control/`, macOS / Windows / Linux):** 12 RPCs (`screen.lease_start/end/suspend/resume`, `screenshot`, `click`, `drag`, `move`, `scroll`, `key`, `type`, `hit_test`). Enforces single active time-bounded lease, full-display pulsing orange `ScreenControlBorder` (`setContentProtection(true)` so screenshots exclude it, click-through), resting Capsule `"Controlling screen · Stop"` pill, strict self-click barrier around Atlas's own windows, synthetic-input tagging (`dwExtraInfo = 0x41544C53` on Windows), and instant abort via `Cmd+Shift+Esc` (Mac/Linux) / `Ctrl+Alt+Esc` (Win) or physical mouse move (>24 px) / click / key (`abort.ts`).
- **Local Files, Obsidian, Notes, Contacts & Commands:**
  - **`mac-files/` (11 files, macOS + `desktop-open.ts` Win/Linux):** 11 RPCs (`files.scope`, `list`, `search`, `read`, `fetch`, `write`, `change`, `patch`, `changed`, `open`, `present`). Reads user-enabled folders + Spotlight (`spotlight.ts`) & directory walk (`anywhere.ts`), skips iCloud-evicted files, enforces strict `off-limits.ts` blocklist (`Library/Keychains`, Chrome/Safari/Arc/Brave/Edge/Firefox profiles, 1Password/Bitwarden/Dashlane/Keeper/LastPass, `LaunchAgents`, SSH keys, `.pem`/`.p12`/`.pfx`, `.env*`, `~/.atlas`), moves overwritten originals to Trash (`changes.ts`).
  - **`obsidian/` (9 files, macOS & Windows):** Auto-discovers vaults (`obsidian.json`) + folder picker, vault-confined UTF-8 Markdown, atomic crash-recoverable commits (`commit.ts`, `recover.ts`), optimistic concurrency (`obsidian.search`, `read`, `write`).
  - **`apple-notes/` (macOS):** JXA `notes.search`, `read`, `create`, `append`. **`mac-contacts/` (macOS):** Read-only `contacts.find`.
  - **`mac-commands/` (4 files):** Read-only `commands.run` runs `zsh` inside macOS `/usr/bin/sandbox-exec` (no writes outside scratch, no network, no AppleEvents, restricted mach-lookup, off-limits blocklist, `ulimit -t` CPU cap, `stopFamily` cleanup); mutating `commands.shell` (macOS/Win/Linux) supports foreground/background jobs with 256 KB cap (`commands.check`, `commands.stop`).
  - **`project-folders/` (macOS & Linux):** Nearest-first `$HOME` walk discovering local git repos (`coding.projects`).

### 8.3 Floating Compose Capsule, Point-and-Chat, Glances & Permission Coach
- **Compose Capsule & Point-and-Chat (`desktop/src/main/compose/`, 21 files, macOS & Windows):** Global hotkey (`⌥Space` Mac / `Alt+Shift+Space` Win / custom chord or mouse button) opens non-focus-stealing `Capsule.tsx`, captures active window context + screenshot with capture flash ring (`capture-ring.ts`, `ring-window.ts`), enforces `never-look.ts` (password managers & uncheckable private browsers), supports **Point and Chat** transparent click-or-drag region crop (`point-picker.ts`), routes voice into Atlas when frontmost (`atlas-window.ts`), answers `"What needs me?"` inline, renders streaming markdown, `AnswerVisual`, `TimeCard`, questions, and actionable drafted cards (`drafted-card.ts`) with reading-pause auto-dismiss (`reading-clock.ts`). *(On Windows, `capture` lacks target identity, so Compose insertion falls back to clipboard.)*
- **Glances (`desktop/src/main/glances/`, 7 files, macOS & Windows):** Ambient front-window context watcher subscribing to helper `watch-focus`, waits briefly after focus switch, reads window text, filters `never-read.ts` (password managers, private browsing, banks, payroll, health) and unconnected accounts (`app-accounts.ts`), deduplicates identical pages within 10 min or ≥98% Jaccard similarity (`near-copies.ts`), buffers in user-only `$ATLAS_HOME/glance-outbox`, batches to engine. Searchable via `SearchGlances`/`ReadGlance`; pause & blocklists in `Settings › Privacy`.
- **Permission Coach (`desktop/src/main/permission-coach/`, 4 files, macOS):** Floating `344×158` coach window docking beside macOS System Settings via CoreGraphics JXA (`settings-bounds.ts`, requiring no Accessibility), letting users drag Atlas's PNG icon (`webContents.startDrag`) into Privacy & Security lists (`Accessibility`, `Input Monitoring`, `Screen Recording`, `Full Disk Access`), polling every 650ms and auto-advancing step-by-step.

### 8.4 File Previews, Library, Sharing & Records Surfaces (`desktop/src/renderer/app/files/**`)
- **Docs (`DocPane.tsx`):** Rendered Markdown + raw `<textarea>` editor (no WYSIWYG) with optimistic version locking, conflict recovery, `Restore vN`, `VersionDiffView`, and text-selection/paragraph-click review comments (`ReviewCommentsTray`).
- **Spreadsheets (`SheetGrid.tsx`, `.xlsx`/`.xls`/`.csv`/`.tsv`):** Multi-sheet tabs, sticky A..ZZ headers & row numbers, numeric alignment, up to 2,000 rows × 100 columns — **strictly read-only** (falls back to PDF/text).
- **Slides (`.pptx`/`.odp`), Office Docs (`.docx`) & PDFs (`PdfPages.tsx`):** `pdfjs-dist` lazy near-viewport canvas (`NEAR = 600px`, up to 2,000 pages), selectable `TextLayer`, zoom, XFA disabled; automatic `slideWords`/text fallback if PDF render fails.
- **HTML (`SealedPage.tsx`):** `atlas-page:` (Desktop) or `blob:` (Web) in `<iframe sandbox="allow-scripts">`.
- **Code & Plain Text (`TextViews.tsx` + `code-colours.ts`):** Syntax-highlighted viewer up to 5,000 lines.
- **Images, Video & Audio (`MediaPreview.tsx`, `PictureViewer.tsx`):** Inline players + keyboard-navigable lightbox gallery.
- **Sharing & Drive Sync (`SharePanel.tsx`, `DriveFileKey.tsx`):** Share with named emails or expiring links (`1`/`7`/`30` days), view/Revoke shares, Save/Open in Google Drive or OneDrive (`stale`/`removed` detection), Download, Delete, Jump to Chat (falls back to Download on non-internet-reachable self-hosted).
- **Records Surfaces:** `Documents` (`app/documents/**`), `Activity` (`app/trail/**` audit log + `DismissedCards` + `Grow`/`Save` tally + `Watching`), `Calendar` (`app/calendar/**` Month/Week/Day, `FindTime`, `NewMeetingForm`, Join) & `MeetingPage` (`BriefTab`, `WriteUpTab`, `TranscriptTab`, `RecordingKeys`, `MeetingPeople`, `MeetingTaskProgress`), `Rolodex` (`app/rolodex/**`, `app/person/**` People/Companies/Deals/Topics, `AddPageSheet`, `MergePageSheet`, `PageFacts`, `PageGlance`, `Reminder`, `WithinReach`).

---

## 9. Voice, Dictation & Meetings

**Key Backend Files:** `atlas/voice/`, `config_voice.py`, `speech_models.py`, `tts_models.py`, `audio_models.py`, `local_tts.py`, `api/voice_ws.py`, `api/voice_memos.py`, `voice/meeting_stt.py`, `local_meeting_stt.py`, `bleed.py`, `spoken_approval.py`.
**Key Desktop Files:** `desktop/src/main/dictate/` (6 files), `meetings/` (11 files), `desktop/native/mac/Sources/Nemotron3/`, `MeetingRecorder.swift`, `MicHolders.swift`, `desktop/native/windows/MeetingRecorder.cs`, `ProcessLoopbackCapture.cs`, `MicHolder.cs`, `VoiceMemoBubble.tsx`, `web/` AudioWorklet voice client.

### 9.1 Speech-to-Text (4 Local GGUF + 7 Cloud Providers)
- **4 Local Pinned GGUF Models (`NeMo-Speech.cpp` + Silero VAD ONNX):** `Parakeet v3` (25 European languages), `Parakeet v2` (English), `Nemotron English`, `Nemotron multilingual` (40+ languages).
- **7 Cloud STT Providers (BYO Key):** `deepgram`, `openai`, `groq`, `elevenlabs`, `assemblyai`, `mistral`, `gemini`.
- **Streaming Endpoints:** `WS /voice/dictate` (global dictation) and `WS /voice/compose` (global Compose capsule & Web `TalkKey`) streaming 16 kHz mono PCM16 → partial/final transcripts.

### 9.2 Text-to-Speech & Voice Memos
- **3 TTS Backends (`tts_models.py`, `local_tts.py`, `voice/speak.py`):**
  1. Built-in local **Kokoro-82M ONNX** (8 US/UK voices, CPU, free/private — default as of 0.1.16).
  2. Optional **OpenAI-compatible local TTS server** (Voicebox / Qwen3-TTS).
  3. Cloud **Deepgram Aura-2**.
- **Surface (`SendToUser(voice_memo=True)` → `VoiceMemoBubble.tsx`):** Async segmented Voice Memos with Play/Pause, scrubber, `1x`/`1.5x`/`2x` speed, and click-to-seek synchronized word-by-word transcript highlighting.

### 9.3 Global Dictate & Audio/Video Understanding
- **Global Dictate (`desktop/src/main/dictate/`, macOS & Windows):** Global hotkey (`fn` Mac / `Right Ctrl` Win / custom chord or mouse button) streams 16 kHz PCM16 over `/voice_ws`, inserts text directly (`insert-text`) or snapshots/pastes/restores clipboard (`clipboard.ts`, `deliver.ts`; Windows refuses `elevated_window`). Failed takes retain text + short-lived audio in `recovery.ts` for Copy or re-transcription retry. On Web, `DictateKey` renders directly in Composer via `AudioWorklet`.
- **Audio & Video Understanding:** Dedicated `listenAudio` subagent + `ListenToAudio` tool (`audio_models.py`) and `watchVideo` / `videoReview` subagents (`video_models.py`).

### 9.4 Local Meeting Capture & Diarization (`desktop/src/main/meetings/`, macOS & Windows)
- **Bot-Free Local Recording:** Never joins calls as a visible bot.
- **Auto-Detection (`detection.ts`, `detection-apps.ts`):** Combines active mic holders (`MicHolders.swift` / `MicHolder.cs`) + browser tab AppleScript (Chrome, Edge, Arc, Dia, Comet, Brave, Safari, Vivaldi, Opera) + window titles + calendar feed across **12 platforms**: **Zoom, Google Meet, Microsoft Teams, Slack Huddles, Discord, Webex, FaceTime, WhatsApp, Whereby, Jitsi, AWS Chime, GoTo**.
- **Consent, Recording, Acoustic Bleed & Diarization:** Prompts recording consent in Capsule (`meeting-offer`, `meeting-check-in`), spawns isolated native recorder (`MeetingRecorder.swift` via Core Audio/SCStream on Mac; `MeetingRecorder.cs` + `ProcessLoopbackCapture.cs` via WASAPI loopback on Windows), marks user's spoken asides to Atlas so they are excluded (`asides.ts`), runs optional **on-device CoreML NVIDIA Nemotron 3 speaker diarization** on macOS (`diarizer.ts`, downloaded to `~/.atlas/models`), queues audio in a durable retry `outbox.ts` until atomically uploaded to the engine (local offline STT + acoustic `bleed.py` cancellation by default), and triggers post-meeting write-ups.

### 9.5 Voice & Calling Gaps (Code-Verified)
- ❌ **No full-duplex / real-time conversational voice mode:** `atlas/model_providers.py` explicitly excludes `realtime`, `gpt-live`, `native-audio`, and `live` models; no WebRTC/Realtime voice conversation loop exists.
- ❌ **No outbound or inbound AI phone calling:** Twilio is strictly US1 SMS-only.
- ❌ **No Linux meeting recording or global dictation**, and **no Windows Nemotron 3 diarizer**.

---

## 10. Memory, Context, System Prompt, Your Voice & Skills

**Key Files:** `atlas/memory/`, `atlas/your_voice/learn.py`, `atlas/harness/frozen_prompt.py`, `compression.py`, `prune.py`, `atlas/model_providers.py`, `claude_subscription.py`, `codex_subscription.py`, `atlas/store/rolodex_*.py`, `search_embeddings.py`, `atlas/skills/`, `skills/` (1,165 dirs), `atlas/approvals/skill_suggestions.py`, `desktop/src/renderer/app/memory/**`.

### 10.1 Four-Layer Memory Architecture
1. **Hot Memory (`USER.md` & `MEMORY.md` — `layout.py`, `consolidate.py`, `archive.py`, `threats.py`, `credentials.py`):**
   - Two structured Markdown files (**4,000-char limit each**) always injected into the system prompt:
     - **`USER.md`:** `Name`, `What to call them`, `Timezone`, `Notes`, `Context`.
     - **`MEMORY.md`:** `Facts`, **`How you sell`** (**13 structured sales ICP fields:** `what_we_sell`, `who_buys`, `titles`, `the_ask`, `proof`, `do_not_contact`, `geography_language`, `channel`, `win`, `postal_address`, `customer_words`, `objections`, `why_us`), and **`Preferences`** (protected `stays=True`, 2,000-char cap — never archived so standing rules persist).
   - Every fact carries provenance comments (`<!-- evidence -->`, shown to model as `(you said in chat, Oct 30, 2026)`).
   - **Automatic Consolidation (`consolidate.py`):** Fires when >75% full (`3,000 chars`) and ≥6 lines (24h cooldown); merges near-duplicates and moves stale non-protected lines to **Archived memory** (`archive.py`) with undo log (`log.py`) and Forget support (`forget.py`).
   - **Injection & Secret Scanning (`threats.py`, `credentials.py`):** Blocks prompt-injection payloads and secrets/credentials from entering memory.
   - **UI & Agent Recall:** Editable in `"What Atlas knows"` (`app/memory/`, `MemoryEditors.tsx`, references, archived memories, `ForgetLine`) and via `UpdateMemory`, `RecallMemory` (hybrid search + embeddings via `search_embeddings.py` / `embedding_models.py` / `local_embeddings.py`), `ReadReferences`, `UpdateReference`, `SubmitUserFact`, `SearchPastChats`, `ReadTranscript`, `ReadTrail`.
2. **Rolodex (`atlas/store/rolodex_*.py`):** Per-person, per-company, deal, and topic Markdown dossiers auto-enriched from email, calendar, meetings, Slack, iMessage, Mac Files, Glances, and CSV/LinkedIn uploads. Supports search, link graphs (`ListRolodexLinks`, `FindRolodexRoutes`), full edit history/undo, touch logs, notes (`LeaveRolodexNote`/`SettleRolodexNote`), and exclusion/forgotten lists (`rolodex_forgotten.py` **blocks messaging excluded recipients**).
3. **Continual Harness State & Lessons (`continual_harness.py`, `lessons.py`, `daily.py`):** `memories/HARNESS_STATE.json` tracks learned `harness_note`, `voice_rule`, `skill_overlay`, and `skill_trigger` entries (`candidate` → `global` → `archived`) under a two-phase CAS `refinement_ledger` with snapshot rollback and IDF-weighted digest rendering (`<learned_harness_notes>`), plus daily notes (`daily.py`) and user-approved `lessons.offer` cards.
4. **Your Voice (`atlas/your_voice/learn.py` → `YOUR_VOICE.md`):** Mines up to 20 user-sent emails (stripping quoted replies) + up to 10 edited drafts + 10 user revision instructions (`draft_revisions`) to learn openings, sign-offs, length, tone, punctuation, and phrases. Refreshes every 30 days, on new mail connection, incrementally after ≥3 edits/revisions (min 6h interval), or on demand (`GetUserVoice`).

### 10.2 Frozen System Prompts, Context Caching & Multi-Provider LLMs
- **Frozen Prompts (`frozen_prompt.py`):** System prompt + pinned tool catalog freeze on turn 1 to maximize provider prompt-cache hit rates; re-render on prompt version/model change or after **1 hour idle** (`IDLE_PREFIX_REFRESH_SECONDS = 3600`, injecting a superseding note).
- **Prompt Sizing (`PromptSize`):** `"full"` for cloud API/subscription providers; `"slim"` for local model servers (Ollama/LM Studio), moving non-core tools behind `GetDynamicTools`/`CallDynamicTool`.
- **Context Compression (`compression.py`, `prune.py`):** Compacts long histories while preserving continuity (surfaced in UI `StatusLine`).
- **Model Providers (`model_providers.py`, `Settings › Models`):** **7 API/server providers** — **OpenAI** (Responses API), **Anthropic** (Messages API), **OpenRouter**, **DeepSeek**, **Kimi** (Moonshot), **Google Gemini** (`generate-content`), and **Local model server** (OpenAI-compatible) — plus **BYO Claude subscription** and **BYO ChatGPT/Codex subscription** OAuth flows, dedicated subagent (`model_keys.saved_subagent`) & background model overrides, and separate **Embedding**, **Image**, **Video**, **Audio**, **Decision**, and **OCR** (`ocr_models.py`) models.

### 10.3 Skills Ecosystem (1,165 Bundled + Personal Skill Saving)
- **Exact Bundled Count:** **1,165** skills in `skills/` (each with `SKILL.md`, plus `skills/README.md`):
  - **101** `using-*` connector/tool guides (including 8 `using-hosted-mcp-<category>` guides covering all 214 Hosted MCP presets).
  - **35** `site-*` website automation guides (`site-booking`, `site-doordash`, `site-google-flights`, `site-bestbuy`, `site-facebook-marketplace`, etc.).
  - **~700+** deep vendor workflow packs (`posthog-*` 73, `twilio-*` 57, `elevenlabs-*` 42, `zoominfo-*` 35, `vercel-*` 33, `amplitude-*` 26, `webflow-*` 22, `render-*` 21, `clerk-*` 20, `glean-*` 20, `planetscale-*` 19, `cloudflare-*` 16, `postman-*` 16, `fal-*` 15, `mailgun-*` 15, `figma-*` 14, `notion-*` 14, `ramp-*` 14, `revenuecat-*` 14, `upstash-*` 14, `atlassian-*` 13, `stripe-*` 10, `firecrawl-*` 10, `agentmail-*` 9, `runway-*` 9, `airtable-*` 8, `dataverse-*` 8, `neon-*` 8, `sentry-*` 8, `slack-*` 8, etc.).
  - **~200+** domain, errand, sales, engineering, office & artifact skills (`slides`, `docx`, `xlsx`, `pdf`, `canvas`, `app-creation`, `flight-booking`, `accommodation-booking`, `restaurant-booking`, `food-ordering`, `grocery-shopping`, `shopping`, `orders-and-returns`, `event-tickets`, `babysit-a-pull-request`, `account-research`, `campaign`, etc.).
  - **3** `playbook` skills (`playbook-account-signals`, `playbook-watchlist`, `playbook-weekly-planner`); **1** `subagent_only` skill; **35** declare `requires_tools`.
- **Personal Skill Creation, Overlays & Weekly Review (`atlas/skills/management.py`, `security.py`, `skill_suggestions.py`):** Full support for `personal:<name>` via `UpdateSkill`, base64 package import (`management.install` with atomic swap, version check, symlink rejection, and prompt-injection/security scan `security.problem`), per-skill enable/disable, **overlays** (`OVERLAYS_DIR`), **Teach Atlas** cloud-browser demonstrations (`teaching.py`), and **weekly skill review** proposing `skill.save` cards from repeated tasks/corrections (with Undo).

---

## 11. Commerce, Travel, Dining & Events

**Key Files:** `atlas/approvals/purchases.py`, `link_purchases.py`, `ramp_purchases.py`, `atlas/api/contracts/info_cards.py`, `desktop/src/renderer/app/approvals/FinanceCard.tsx`, `ReceiptCard.tsx`, `skills/` (`site-*`, errand skills).

### 11.1 What Exists Today
- **Real Website Checkout & Payment (`purchases.py`, `link_purchases.py`, `ramp_purchases.py`):**
  - Atlas completes real web purchases via `computerUse` on the Cloud Computer, filling Vault shipping/billing privately and paying with either a **Ramp Agent Card** or a **Stripe Link wallet** (US/Canada).
  - Strictly gated by click-only `finance.buy` card + **WebAuthn/Touch ID passkey** + spend-limit enforcement + external Link wallet Allow tap (`WaitingInLink`). Settled purchases emit a companion **`ReceiptCard`** (order number, paid amount, thumbnail, `"Open receipt"`).
- **Rich Display Info Cards:** Structured read-only cards for `product`, `shipment` (`Track package`), `place`, `flight`, `hotel`, and `reservation`.
- **Corporate Travel/Expense Connectors:** Native read-only **Navan** (`navan`) and **Expensify** (`expensify`), plus read/draft **Ramp** (`ramp`, including trips) and **Brex** (`brex`, including trips).
- **Browser Automation & Errand Skills:** **35 `site-*` guides** (`site-booking`, `site-doordash`, `site-google-flights`, `site-bestbuy`, `site-facebook-marketplace`, etc.) + dedicated errand skills (`flight-booking`, `flight-tracking`, `accommodation-booking`, `restaurant-booking`, `restaurant-recommendations`, `food-ordering`, `grocery-shopping`, `shopping`, `orders-and-returns`, `event-tickets`, `ramp-book-flight`).

### 11.2 Explicit Gaps (Code- & Skill-Verified)
- ❌ **No native consumer API connectors** for flights, hotels, restaurants, shopping, rideshare, or food delivery (no Uber, DoorDash, OpenTable, Resy, Instacart, Amazon, FlightAware, or Google Maps/routing API connectors — relies entirely on `computerUse` browser automation).
- ❌ **No shopping cart UI**, **no native price-drop / deal / restock alert primitives** (must be approximated via generic `RoutineWatch` `page`/`web` schedules).
- ❌ **No saved payment cards outside Ramp & Link** (and Link is US/Canada only, with both `ramp` and `link` defaulting to `finance_switch=False`).
- ❌ **No unified spend log** across personal/web purchases.
- ❌ **Missing personal-life connectors** flagged in `skills/`: no maps & routing connector, no product search API, no health/fitness connectors (Apple Health, Oura, Whoop, Strava), no photo library connector, no Instagram/Facebook connectors, and no podcast feed connector.

---

## 12. Subagents, Helpers, Campaigns & Long-Running Tasks

**Key Files:** `atlas/tools/subagent_types.py`, `subagents.py`, `harness/delegation.py`, `store/tasks.py`, `task_states.py`, `task_todos.py`, `waits.py`, `campaign_types.py`, `tools/campaign_*.py`, `atlas/compose/`, `atlas/tools/registry.py`, `toolsets.py`.

### 12.1 Registered Tool Footprint (309 Tools across 17 Namespaces & 20 Toolsets)

| Namespace | Count | Complete Tool Families & Capabilities (`atlas/tools/registry.py`) |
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

- **20 Named Toolsets (`atlas/tools/toolsets.py`):** `chat` (233), `child` (238), `routine` (210), `brief` (208), `brief_discussion` (195), `discussion` (195), `proactive` (189), `wake_up` (187), `round` (182), `connection_assessment` (179), `compose` (178), `first_discovery` (177), `proactive_researcher` (38), `routine_dry_run` (38), `financial` (37), `rolodex_reading` (29), `sign_in` (24), `tidy_up` (22), `rolodex_check` (9), `coordinator` (7).

### 12.2 Subagents (9 Callable `SubagentType`s + 4 Coordinator `BackgroundType`s)
Managed via `Task`, `CheckSubagent`, `MessageSubagent`, `StopSubagent`:
1. **`executor`:** Headless general workhorse (shell/files, web, connected apps, research; fresh context; optional `readonly: true`). Cannot talk to user, send messages, spend, or spawn subagents.
2. **`clone`:** Cache-sharing background fork inheriting full conversation history & prompt-cache prefix (same safety boundaries as `executor`).
3. **`knowledgeWork`:** Office/artifact specialist (`.pptx`, `.docx`, `.xlsx`, `.pdf`, `.csv`, `.html`, Canvases, Notion, drafts).
4. **`computerUse`:** Operates cloud computer browser & desktop (singleton per task; shares browser sign-ins; handles Take Over; escalates floor-protected site sends to parent chat via `WaitsInParentChat`).
5. **`userComputerUse`:** Operates desktop apps on user's own computer (chat-only; background single-app control + optional foreground full-screen lease).
6. **`watchVideo`:** Analyzes user-sent videos (up to 20 MB attachments; resumable for follow-up Q&A).
7. **`videoReview`:** Verifies Atlas-recorded screen demos before presenting to the user.
8. **`listenAudio`:** Isolated read-only audio analysis/transcription (podcasts, calls, voice notes, media URLs, audio files).
9. **`proactiveResearcher`:** Proactive/wake-up-only bounded read-only helper (max 3 per wake, 3 tool turns + wrap-up, 2-min cap, <300 words wrapped as untrusted data).
- **4 Coordinator Background Types (not directly spawned via `Task`):** `routineRun`, `openItemCheck`, `brief`, `financial`.

### 12.3 Durable Tasks, Multi-Step Campaigns & Global Compose
- **Durable Task Runtime (`store/tasks.py`, `task_states.py`, `task_todos.py`, `waits.py`):** Lease-based ownership (`tasks.owned`), crash recovery (`task_recovery`), `TodoWrite` checklists, Open Items (`UpdateOpenItems`) with scheduled next-checks, and `Waits` for long async operations.
- **Multi-Step Outbound Sales Campaigns (`campaign_types.py`, `tools/campaign_*.py`):** First-class durable state machine with **3 modes** (`research`, `draft`, `send`) across **8 requirements** (`prospecting`, `email`, `verification`, `research`, `qualification`, `draft`, `sending`, `crm`), up to **10,000 target prospects**, **20-step** email sequences (`delay_days`), `SendWindow` (days, hours, timezone, daily limit), Apollo/Clay/app prospect lists, opt-out/exclusion enforcement, reply tracking, and automatic CRM note syncing with retry. Hosted-only **"Atlas's own service" (`stackless`)** runs a campaign itself via a priced Quote card when the user has nothing connected.
- **Global Compose (`atlas/compose/`):** System-wide hotkey overlay over any app with `blocklist.py` / `exclusions.py` protecting sensitive windows.

### 12.4 Orchestration Limitations (Code-Verified)
- ❌ **Flat 1-level delegation only:** Subagents cannot spawn nested subagents (`"Atlas can't do this step yet: helpers that start helpers"`).
- ⚠️ **Mid-turn steering asymmetry:** While Desktop chat UI supports injecting a `Correction` bubble (`canCorrect` → `"Atlas will read this next"`) during an active main-chat stream, backend `skills/` still flag `"messages during a turn"` as an unsupported limitation in non-interactive/subagent/routine execution contexts.

---

## 13. Permissions, Approvals, Vault & Security

**Key Files:** `atlas/tools/action_decision/` (`before_a_call.py`, `when_a_card_is_made.py`, `floor.py`, `carry_out.py`, `auto_review_gate.py`), `atlas/harness/auto_review.py`, `atlas/authority.py`, `atlas/store/emergency_stop.py`, `permission_levels.py`, `vault.py`, `passkeys.py`, `atlas/vault_*.py`, `atlas/credential_*.py`, `atlas/secure_form_fields.py`, `desktop/src/renderer/app/settings/SafetyTab.tsx`, `VaultTab.tsx`, `ReachTab.tsx`.

### 13.1 Shared Action-Decision Pipeline
Every tool call passes through one deterministic decision pipeline (`before_a_call.py` → `when_a_card_is_made.py` → `floor.py` → `carry_out.py`):
1. **Emergency Stop (`store/emergency_stop.py`):** Global kill switch.
2. **Context Guards:** `research_authority` (financial read fence), `campaign_boundary`, `write_up_crm`, `coding_job_folders`, `unasked_money` (refuses unsolicited spend), `file_shares`.
3. **Per-Account Permission Levels (`permission_levels.py`):** Per-action `enabled` toggle, 3-tier `level` (`always_allow` | `auto_review` [default] | `needs_approval`), and `drafts_off` (default `False` — drafts shown before sending). Only user UI clicks can mutate `permission_levels`; prior Auto Review denials/locks refuse subsequent calls.
4. **Desktop App & Full-Screen Gates:** `mac_app.use` for unapproved desktop apps; click-only `screen_control.lease` for foreground screen control.
5. **Duplicate & Repeat Suppression:** `action_reviews.repeat`, `dismissed_repeats` (respects dismissals & Save-to-Drafts), `send_repeats` (24h dedupe).
6. **Live Evidence & `AuthorityChanged` Guard (`authority.py`):** Verifies live button/contract evidence against `request_scope` and checks a `ContextVar` guard immediately before hitting external systems.
7. **Auto Review Gate (`auto_review_gate.py`, `harness/auto_review.py`):** Independent reviewer model evaluates `auto_review` actions (and enforces user `Allow automatically` / `Ask first` rules managed in `Settings › Auto-review`), diverting suspicious/out-of-scope shell/browser/API actions into `auto_review.action` cards.

### 13.2 Hard-Coded Non-Bypassable Safety Floor (`atlas/tools/action_decision/floor.py`)
Neither `always_allow` nor `drafts_off` can ever bypass these code-enforced boundaries:
- **Money, Credits & Purchases (`finance.buy`, `finance.write`, `credits.spend`):** Always `click_only=True` (spoken approvals forbidden); Ramp Agent Card & Link purchases require **WebAuthn/Touch ID passkey** (`atlas/store/passkeys.py`, `AddPasskeyBar`) and Link wallet Allow tap.
- **Mass Sends, Attachments & Private Links:** Sends to `> 10` recipients (`MANY_PEOPLE = 10`), Slack `@here`/`@channel`/`@everyone`, any file attachment, any private-file link (`docs.google.com`, `drive.google.com`, `sharepoint.com`, `dropbox.com`, `notion.so`, URL shorteners), non-iMessage SMS fallback, or campaign launches (`instantly.send`, `app.launch`, `emails_a_list`) always require an approval card.
- **Destructive / Permanent / Access Changes:** Permanent deletes (`Effects.deletes_for_good`, Slack delete, Rolodex/Vault delete, calendar cancel, Finder/Windows permanent-delete hotkeys), permission/sharing changes (`Effects.access_change`), website checkout/pay/delete/admin buttons (`_SITE_FLOOR`), and destructive CLI operations (`gh`/`glab` delete/archive/visibility/permissions, `npm unpublish/access`, inline unreadable code `python -c`/`node -e`/encoded PowerShell on user computer) are blocked or forced onto cards.
- **Subagent Isolation (`kept_from_subagents`):** Subagents can never send messages, launch campaigns, spend credits/money, or directly display cards; proposals return `Withheld` to the main agent (except `computerUse` site sends hitting the floor, which escalate via `WaitsInParentChat`).

### 13.3 Vault, Keychain, Credential Sealing & Privacy Controls
- **Encrypted Vault (`store/vault.py`, `vault_*.py`, `VaultTab.tsx`):** Stores `ContactDetails` and `LoginDetails` (generated passwords via `vault_passwords.py`, TOTP 2FA generator via `vault_totp.py`), supports CSV password import (`VaultCsvImport.tsx`) and encrypted backups (`vault_backup.py`, `VaultBackupDrawers.tsx`). Every row is sealed whole with **AES-256-GCM** using HKDF-derived keys from `ATLAS_VAULT_KEY` (loaded from macOS login Keychain / Windows Credential Manager / Linux Secret Service, or sealed profile key file via `write_private`, `0600` files in `0700` `credentials/`).
- **Zero-Knowledge Private Fill & Redaction (`credential_values.py`, `credential_privacy.py`, `credential_logging.py`, `secure_form_fields.py`):** In-memory redactor scrubs all loaded secrets from prompts, tool outputs, logs, and campaign plans. Website logins, TOTP, password managers, and checkout cards fill directly on the cloud computer (`FillVaultLogin`, `UsePasswordManager`, `SecureForm`, `SecretRequest`) without exposing plaintext to the LLM.
- **Local Privacy & Data Controls:** `off-limits.ts` file blocklist, `never-look.ts` Compose blocklist, `never-read.ts` Glances blocklist, `"Forget everything"` atomic wipe (`PrivacyTab.tsx` + `BackgroundLoops.paused()`), Google `"Delete it"` disconnect wipe, and no-training provider enforcement on Google consent.

---

## 14. Desktop, Web, Self-Hosting, Mobile, Notifications, Sync & OS Parity

**Key Files:** `desktop/native/` (`contract.md`, `mac/`, `windows/`, `linux/`), `desktop/src/main/` (21 modules + `updater.ts`, `update-*.ts`, `app-menu.ts`), `desktop/web/` (7 files), `docs/self-hosting.md`, `atlas/gateway/`, `atlas/devices/devices.py`, `atlas/connect_command.py`, `desktop/src/renderer/app/first-launch/**`, `onboarding/**`, `settings/**`, `store/theme.ts`.

### 14.1 Cross-Platform OS & Web Feature Parity Matrix

| Capability / Module | macOS Desktop | Windows Desktop | Linux Desktop | Web App (`desktop/web/`) |
|---|---|---|---|---|
| **Native Helper (`atlas-helper`)** | Swift Universal + CoreML (45+ cmds) | C# .NET + WASAPI/UIA | C++17 + X11/AT-SPI2 (no pure Wayland) | N/A (bridges via paired Desktop over `/device`) |
| **Background App UI Driving (`mac-apps`)** | ✅ Full (AX) | ✅ Full (UIA + Win32, 3s timeout) | ✅ Full (X11/AT-SPI2, 3s timeout; no pure Wayland) | Via paired Desktop |
| **Foreground Screen Control (`screen-control`)** | ✅ Full (`⌘⇧Esc`) | ✅ Full (`Ctrl+Alt+Esc`, `dwExtraInfo` tag) | ✅ Full (`⌘⇧Esc`, X11/XWayland) | Via paired Desktop |
| **Global Compose Capsule & Point-and-Chat** | ✅ Full (`⌥Space`, direct target insert) | ⚠️ Partial (`Alt+Shift+Space`; no target identity → clipboard fallback) | ❌ Not implemented | ⚠️ Web TopBar `TalkKey` (`Ctrl+Shift+Space`, no Capsule/Point-and-Chat) |
| **Global Dictate** | ✅ Full (`fn`, direct insert + clipboard) | ✅ Full (`Right Ctrl`; refuses elevated windows) | ❌ Not implemented | ✅ Composer `DictateKey` (`AudioWorklet` → `/voice_ws`) |
| **Passive Glances** | ✅ Full | ✅ Full | ❌ Not implemented | ❌ Unavailable |
| **Local Meeting Capture (12 call apps)** | ✅ Full (Core Audio/SCStream) | ✅ Full (WASAPI loopback) | ❌ Not implemented | ❌ Unavailable |
| **On-Device CoreML Nemotron 3 Diarization** | ✅ Full | ❌ Not implemented | ❌ Not implemented | ❌ Unavailable |
| **Local Coding Jobs (`coding-jobs`, `project-folders`)** | ✅ Full (`sandbox-exec`) | ❌ Not implemented | ✅ Full (`bwrap` + seccomp) | Via paired Desktop / Cloud Computer |
| **Local Files (`mac-files`) & Shell (`mac-commands`)** | ✅ Full (`sandbox-exec` read-only + `shell`, Spotlight) | ⚠️ `shell` + `desktop-open.ts` (no `mac-files` Spotlight bridge) | ⚠️ `shell` + engine-local files (`ENGINE_DEVICE_ID`) | Via paired Desktop |
| **Obsidian Vaults** | ✅ Full | ✅ Full | ❌ Not implemented | Via paired Desktop |
| **iMessage / Apple Mail / Apple Notes / Contacts** | ✅ Full | ❌ macOS only | ❌ macOS only | Via paired Mac |
| **Chrome Mac Route (`WS /mac-route`)** | ✅ Full | ❌ macOS only | ❌ macOS only | ❌ Unavailable |
| **Permission Coach & `This Mac` Settings Tab** | ✅ Full (drag-to-allow) | ❌ macOS only (Mic-only onboarding) | ❌ Skipped | ❌ Skipped |
| **MCP App Views (`serveApp`) & Canvas PDF Export** | ✅ Full | ✅ Full | ✅ Full | ❌ Disabled (`APPS_ON_YOUR_COMPUTER`; no Canvas PDF) |
| **Native App Menu Bar & Accelerators** | ✅ Full native menu + Dock badge | ⚠️ Minimal `WINDOWS_MENU` (missing Go/Settings/Back accelerators) | ⚠️ `Menu.setApplicationMenu(null)` (renderer key listeners only) | Browser shortcuts |

### 14.2 Complete Inventory of All 21 `desktop/src/main/` Modules
1. `imessage/` (8 files, Mac) · 2. `apple-mail/` (2, Mac) · 3. `apple-notes/` (2, Mac) · 4. `obsidian/` (9, Mac/Win) · 5. `mac-contacts/` (1, Mac) · 6. `mac-files/` (11, Mac + `desktop-open.ts` Win/Linux) · 7. `mac-apps/` (2, Mac/Win/Linux) · 8. `mac-commands/` (4, Mac sandbox + Win/Linux shell) · 9. `screen-control/` (5, Mac/Win/Linux) · 10. `meetings/` (11, Mac/Win) · 11. `glances/` (7, Mac/Win) · 12. `dictate/` (6, Mac/Win) · 13. `permission-coach/` (4, Mac) · 14. `coding-jobs/` (34, Mac/Linux) · 15. `coding-tool-setup/` (2, Mac) · 16. `project-folders/` (1, Mac/Linux) · 17. `compose/` (21, Mac/Win) · 18. `self-hosting/` (7, Mac/Win/Linux) · 19. `device/` (10, Mac/Win/Linux — persistent `WS /device` ~75 RPCs, `~/.atlas/device.json`, `time-zone-probe.ts`, `online.ts`) · 20. `helper/` (5, Mac/Win/Linux — stdio supervision) · 21. `mac-route/` (6, Mac).

### 14.3 Settings Architecture (16 Tabs across 4 Groups — `settings-parts.tsx`)
- **General:** `Account` (profile, 4 themes, open at login, devices/remote sign-out, sign-out flushing active meeting up to 2 min + wiping local drafts/glances/logs), `Auto-review` (`Allow automatically`/`Ask first` rules, metrics, `TextSends`), `What Atlas brings` (proactivity/routing/card preferences), `Voice & keys` (Desktop only: hotkeys/mouse buttons, mic priority, sounds, Globe/Fn fix), `Billing` (Hosted only: Stripe), `Invite` (Hosted only: invite link/QR/email).
- **AI & Tools:** `Models` (6 sub-tabs: Language, Audio/Speech, Image, Video, Decision, Embeddings), `Search` (Self-hosted only: web search keys), `Coding` (7 harnesses + custom ACP drawer, Local vs. Cloud default, per-harness model routing, GitHub repos).
- **Security:** `Safety & spend`, `Vault` (logins, TOTP, CSV import, encrypted backup, OS keychain status, cloud `SecretsSection`), `Privacy` (Glances toggle/pause/blocklist, `What Atlas knows`, `"Forget everything"`).
- **System & Footer:** `This Mac` (macOS only: permissions/coach, per-app grants, Files reach, Mac Route), `Where Atlas runs` (Desktop only: switch local vs. remote `atlas connect` code), `Updates` (Desktop only: `stable`/`nightly`, release notes), `Tell us` (Hosted only).

### 14.4 Hosted Gateway, Self-Hosting, Multi-Device & Web/Mobile
- **Hosted Gateway (`atlas/gateway/`):** Multi-tenant reverse proxy (behind Caddy on Unix socket), desktop bearer keys & website OpenID cookies, Stripe billing & free-week invites, OAuth callbacks, shared Gmail/Linear/GitHub/Slack webhook doors, model relay, and WebSocket relays to per-user engine profiles.
- **Self-Hosting (`docs/self-hosting.md`, `main/self-hosting/`, `first-launch/`):** Zero-terminal Desktop first-launch (`install.sh` launchd/systemd/AppImage on Mac/Linux; `install.ps1` Scheduled Tasks no-admin on Windows), official Docker image (`ghcr.io/esoteria-hq/atlas` with `--cap-add=SYS_ADMIN`) + Docker-less `smolvm` microVM, remote pairing via `install.sh --listen <LAN/Tailscale IP>` + `atlas connect` code, HTTPS reverse proxy (`ATLAS_PUBLIC_URL` for Caddy/nginx/Traefik/Tailscale Serve/Cloudflare Tunnel), online migration (`atlas export`/`atlas import`), enterprise proxy (`NODE_USE_SYSTEM_CA=1`), optional Langfuse traces (`atlas langfuse set`).
- **Multi-Device Engine Support (`atlas/devices/devices.py`):** Multiple Mac/Win/Linux clients connect simultaneously; tracks recency (`active()`), per-device switches, live timezone migration (`zoned()`), quiet/unreachable read fallback, and explicit `device_id` targeting for writes & coding jobs.
- **Web App (`desktop/web/`):** Renders the exact same `<MainWindow />` over `webBridge()` (`/app`, `/sign-in` via connect code/token, HttpOnly cookie auth), supporting full chat, cards, Docs, Canvases, Make, Work Areas, Calendar, Rolodex, Routines, Activity, Web `DictateKey` & `TalkKey`, and browser Web Notifications (`web/alerts.ts`).
- **Mobile & Sync Gaps (Code-Verified):**
  - ❌ **No native iOS/Android mobile app**, **no PWA `manifest.webmanifest`**, and **no service worker / Web Push** (responsive breakpoints `max-[760px]` slide-over rail and `max-[900px]` single-pane toggle exist, plus invite phone pages `/invite/<code>/show`).
  - ❌ **Unread (`atlas.sessions.seen`) and pinned chats (`store/pinned-chats.ts`) live in device-local `localStorage`** rather than syncing across desktop/web devices.

### 14.5 Delta Auto-Updater, Keyboard Shortcuts & Themes
- **Transactional Delta Auto-Updater (`main/updater.ts`, `update-driver.ts`, `update-while-away.ts`, `update-quit.ts`, `engine-update.ts`):** State machine (`idle` → `checking` → `downloading` → `ready` → `waiting` → `verifying` → `installing`), `stable`/`nightly` channels, differential/delta downloads, signed feeds (`linux-update-keys.pem`), min-version & `MAX_BUILD_AGE_DAYS`, macOS `/Applications` move guard, busy-work wait (up to 120s for Dictate/Compose/Meeting/Device or `"Stop and update"`), crash-recovery rollback guard (`couldNotStart`), verified relaunch receipt, idle/quit background install, post-update macOS permission recovery (`LetAtlasBackIn.tsx`), and **automatic lockstep self-hosted engine updates**.
- **Keyboard Shortcuts:** Global (`⌥Space`/`Alt+Shift+Space` Compose, `fn`/`Right Ctrl` Dictate, `⌘⇧Esc`/`Ctrl+Alt+Esc` Screen Control abort) + In-Window (`⌘K`/`Ctrl+K` Search Palette, `⌘,` Settings, `⌘1`–`⌘0` Go pages, `⌥⌘I`/`Ctrl+Alt+I` Activity, `⌘[`/`⌘]` + trackpad swipe Back/Forward, `Ctrl+⌘S` Sidebar, `⌘Z`/`⇧⌘Z` Undo/Redo, `⌘Enter`/`Ctrl+Enter` lit card main key, `A`–`Z` QuestionCard options, `Esc` stop/close/breadcrumb up, `Home`/`End`/`PageUp`/`PageDown` scroll, `ArrowUp`/`ArrowDown` roving list, `Ctrl+Shift+Space` Web `TalkKey`).
- **Themes (`store/theme.ts`):** `Light` (default), `Dark`, `Obsidian` (`data-theme-variant="obsidian"`), and `System` (`prefers-color-scheme: dark`), automatically propagated into sealed Canvas iframes (`useCanvasTheme()`) and persisted across sign-out (`holdTheme`).
