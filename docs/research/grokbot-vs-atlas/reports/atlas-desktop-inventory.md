# Atlas Desktop, Web, Canvas & Native OS Integration Inventory

> **Scope & Verification**: Exhaustive code-verified audit of `desktop/` (1,053 renderer files, 252 Electron main files, 52 shared files, 40 preload files, 19 Canvas files, 138 native helper/conformance files, 7 web files, 8 release-note files) plus `docs/self-hosting.md`. All counts, types, paths, and behaviors are verified directly from current source code as of desktop `0.1.16`.

---

## Executive Summary

- **Codebase Scale**: `desktop/src/renderer` (1,053 files), `desktop/src/main` (252 files across 21 integration modules), `desktop/src/shared` (52 files), `desktop/src/preload` (40 files), `desktop/src/canvas` + `desktop/canvas` (21 files), `desktop/native` (Mac Swift + CoreML Nemotron3, Windows C# + WASAPI/UIA, Linux C++17 + X11/AT-SPI2, plus 35 conformance scripts), `desktop/web` (7 files).
- **Card System Breadth**:
  - **21 `ApprovalKind` values / 23 `ApprovalCard.body.kind` variants** (all rendered through one unified `CardFrame` with voice-driven `dotlight`, `Cmd/Ctrl+Enter` execution, undo grace bars, in-place click-to-edit on 5 kinds, `CardGroupView` batching, and collapsible `SettledCard` receipts).
  - **6 `AskedCard` types** (`saved_login`, `connect`, `model_setup`, `mcp_app`, `secure_form`, `secret_request`).
  - **7 `InfoCard` types** (`headline`, `product`, `place`, `flight`, `hotel`, `reservation`, `shipment`).
  - **15+ additional chat/work/overlay card & rich-widget types** (`QuestionCard` / `AnsweredQuestionCard`, `DidItGoThrough`, `CodingJobCard` / `CodingJobGroup`, `ResultCard`, `StuckCard`, `ReceiptCard`, `CloudComputerCard` / `SignInCard`, `MacPermissionCard`, `FileCards` / `MacFileCard`, `VoiceMemoBubble`, `AnswerVisual` [figure/table/chart], `TimeCard`, `ReplyErrorCard`, `HeldOnYourKey`, `PauseCard`, `AttachedCardChip` / `SentCard`, `UpdateCard`).
- **Standout Differentiators**:
  1. **Unified Voice-First & Keyboard-First Card Architecture** (`CardFrame`, `dotlight`, spoken action confirmation with undo countdown, voice revision of drafts).
  2. **Floating Ambient Compose Capsule + Point & Chat + Global Dictate + Passive Glances** across macOS & Windows.
  3. **Deep Native OS Integration**: Background per-app UI driving (macOS AX, Windows UIA/Win32, Linux X11/AT-SPI2), full-desktop foreground Screen Control with synthetic-input tagging & instant physical abort, local iMessage/Apple Mail/Apple Notes/Contacts/Files/Obsidian bridges, local meeting recording + on-device CoreML NVIDIA Nemotron 3 diarization, macOS drag-to-allow Permission Coach, residential Mac IP browsing tunnel (`mac-route`), and local sandboxed coding agents (`sandbox-exec` / `bubblewrap` + seccomp) across OpenCode, Pi, Claude Code, Codex, and custom ACP harnesses.
  4. **Sealed Interactive Canvas & Collaborative Versioned Docs** with AST-enforced sandboxing, block-level "Point at a part", batched review comments, version diffs, live data sources, and PDF export.
  5. **Web & Self-Hosted Parity**: Same React app (`MainWindow`) served by the engine behind cookie auth with browser WebSocket voice (`DictateKey` + `TalkKey`), Docker/bare-metal one-line installers, connect-code pairing, and cross-platform export/import.
- **Key UX Gaps Spotted**:
  1. **Composer lacks power-user affordances**: No slash-command menu (`/`), no `@mention` picker (files/people/connectors/skills), no inline per-chat model/reasoning picker, no quote/reply-to-specific-message chip, and no desktop inline mic button (`DictateKey` renders only on Web where `window.atlas.voice` exists).
  2. **No syntax highlighting in chat Markdown code blocks** (`markdown.tsx` renders plain `<pre>` with a Copy button; syntax highlighting exists only in `files/TextViews.tsx` via `code-colours.ts`).
  3. **Client-local unread & pin state**: Session unread tracking (`store/seen.ts` -> `atlas.sessions.seen`) and pinned chats (`store/pinned-chats.ts`) live in `localStorage` per device rather than syncing across desktop/web devices.
  4. **No native mobile app or PWA manifest/service worker**: Web UI has responsive breakpoints (`max-[760px]`, `max-[900px]`), but `desktop/web/` ships no `manifest.webmanifest`, no offline/push service worker, and no mobile wrapper; MCP App views (`serveApp`) and Canvas PDF export are disabled on Web.
  5. **Platform feature asymmetry**: Windows lacks local `mac-files` / `iMessage` / `Apple Mail` / `Apple Notes` / `Contacts` / `Permission Coach` / `Nemotron3` diarizer / `mac-route` and Compose target-aware direct insertion (falls back to clipboard); Linux helper supports `app-*` and `screen-*` only (no global hotkeys, Dictate, Compose capture, Glances, or Meetings); Make's `Video` and `Audio` creation kinds are still stubbed as `coming: true`.
  6. **No rich WYSIWYG editing for Docs or Sheets**: `DocPane` edits raw Markdown in a `<textarea>`, and `SheetGrid` is strictly read-only (capped at 2,000 rows × 100 columns).

---

## 1. All Cards & Interactive Chat UI

### 1.1 Unified Card Frame & Design System (`desktop/src/renderer/components/card-frame.tsx`, `card-state.tsx`, `card-details.tsx`, `card-about.tsx`, `card-more.tsx`, `proposal-card.tsx`)

Every actionable card shares one `CardFrame`:
- **Structure**: `CardHead` (icon, source + kind, `CardAboutOpen` origin outside chat, right-aligned `CardStatePill` or `CategoryTag` [`Grow` / `Save` / `Answer` with dollar worth]) -> `CardHeading` -> `CardSub` -> optional `CardWhy` -> body -> optional `CardRuleBox` (showing Allow or Ask-first rules with `Edit rule`) -> `CardFold` ("Details" collapsible disclosure) -> `CardFoot` (left: Details + `CardMore` overflow menu; right: decline/secondary buttons + rightmost `CardMainKey`) -> optional warning `caption` underneath.
- **States (`CardStateTone` in `card-state.tsx`)**:
  - `working` (clock icon, `bg-work-soft text-work`)
  - `success` (check icon, `bg-settled-soft text-settled`)
  - `failure` (alert icon, `bg-warn-soft text-warn`)
  - `stopped` (pause icon, `bg-paused-soft text-paused`)
  - `quiet` (x icon, `bg-paper text-answer`)
  - `handed` (hand icon, `bg-paused-soft text-paused`)
- **Interactive Polish**:
  - **Voice `dotlight` & Spoken Actions**: The currently aimed/lit card displays an animated `.dotlight` glow (tinted by Grow/Save book). Holding the Compose hotkey lets users speak button phrases (`Send`, `Allow`, `Not now`, `Make it shorter`, `Change it`, option labels); spoken approvals show `SpokenBar` with a timed **Undo** grace countdown before commit (`store/voice.ts`, `use-undo-wait.ts`). Click-only sensitive actions refuse spoken approval (`NEEDS_A_CLICK`).
  - **Keyboard Execution**: `Cmd/Ctrl+Enter` clicks `[data-main-key]` on the lit card (`pressMainKey`). Arrow-key roving focus works inside lists (`RovingCards`).
  - **Settled Collapsing (`SettledCard`)**: Once resolved in chat, cards shrink to a compact single-line summary (`icon · source · status pill · truncated detail · inline keys like "Open in …" or "Always allow next time" · expand chevron`). Clicking anywhere on the row expands the full card read-only.
  - **Set-Aside ("Not now")**: Outside chat (`Needs you` / `Home`), cards can be deferred until the user's next 8 am (`setAsideWords` / `notNowWords` in `shared/card-outcome.ts`) with an Undo toast and "Bring it back now" button.
  - **Batching (`CardGroupView.tsx`)**: Multiple pending cards of the same kind/account collapse into one grouped card (`Send all` / `Allow all` / `Dismiss all` up to `MOST_IN_A_PRESS` via `approval.decide_all`, with undo grace for send kinds). Individual rows expand in place (`ApprovalCardView` with `letter` flat styling).
  - **Passkey Enforcement (`card-charge.tsx`)**: Financial/sensitive cards can prompt inline WebAuthn/Touch ID passkey enrollment (`AddPasskeyBar`) before approving.

### 1.2 Complete Approval Card Catalog (21 `ApprovalKind` / 23 `ApprovalCard.body.kind`)

Verified from `desktop/src/contract/generated.ts` (`ApprovalKind`, `KIND_FACTS`) and the exhaustive `switch (body.kind)` in `desktop/src/renderer/app/approvals/card-faces.tsx`:

| # | `body.kind` (`ApprovalKind`) | Component | In-Place Edit? | Controls, Fields & Special Behavior |
|---|---|---|---|---|
| 1 | `email.send` | `EmailCard.tsx` (`EmailShown`, `EmailInPlace`) | **Yes** (click-to-edit body + `From` alias `<select>`) | Displays From/To/Cc/Bcc/Subject, `ReplyingTo` thread preview (`email-thread.tsx`), `Forwarding` quote block (noting skipped >2 MB attachments), `CardFiles` (removable attachments), signature/footer, `WhatChanged` diff after send, `Save to Gmail/Outlook Drafts`, `NeedsApprovalMenu` ("Always allow these recipients"). |
| 2 | `slack.send` | `SlackCard.tsx` (`SlackShown`, `SlackInPlace`) | **Yes** (click-to-edit message) | Shows channel/private channel/DM/group DM destination, workspace disambiguation when multiple connected, `CardFiles`, `Warnings`. |
| 3 | `imessage.send` | `TextCard.tsx` (`TextShown`, `TextInPlace`) | **Yes** (click-to-edit message) | Shows recipient or group (`(a group of N)`), `replying_to` snippet (clipped at 150 chars), `CardFiles`, `Always allow <recipient>` button. |
| 4 | `calendar.change` | `CalendarCard.tsx` (`CalendarShown`) | No (voice/text revision via `ChangeInWords`) | Shows timezone-explicit date/time (`Intl.DateTimeFormat`), attendees (`ManyGuests`), location/meet link, revised-field highlights (`ChangedInRevision`). |
| 5 | `notes.append` | `NoteCard.tsx` (`NoteShown`, `NoteInPlace`) | **Yes** (click-to-edit text) | Shows appended note block + sharing warning ("Other people can see this note" / unknown sharing status). |
| 6 | `credits.spend` | `CostCard.tsx` (`CostShown`, `CostInPlace`) | **Yes** (`CostInPlace`) | Shows spend/credits breakdown with editable fields and `ChargeShown`. |
| 7 | `credits.app_action` | `CostCard.tsx` (`AppActionShown`) | No | Paid third-party app action breakdown and confirmation. |
| 8 | `browser.send` | `BrowserCard.tsx` (`BrowserShown`) | No | Shows filled web form field key/value table + base64 JPEG screenshot of the cloud-browser page (`useCardPicture`), plus **"Send it myself"** button that opens ScreenPane and hands browser control to the user. |
| 9 | `crm.change` | `CrmCard.tsx` (`CrmShown`) | No | Structured CRM record/field change lines (e.g., HubSpot/Salesforce stage/property diffs). |
| 10 | `finance.write` | `FinanceCard.tsx` (`FinanceShown`) | No | Money app mutation lines (deduped against heading), monetary amount, warnings, and post-execution outcome text. |
| 11 | `finance.buy` | `FinanceCard.tsx` (`PurchaseShown`) + `ReceiptCard.tsx` | No | Purchase items (up to 5 shown + "and N more"), payment card, payment method note, Link test-mode banner, Link external-approval bar (`WaitingInLink` -> "Allow or deny it in Link" + Cancel), confirmation page details + screenshot; on `sent`, renders companion **`ReceiptCard`** with order number, paid amount, thumbnail, and "Open receipt" link. |
| 12 | `instantly.send` | `LaunchCard.tsx` (`LaunchShown`) | No | Cold outreach campaign launch summary, audience/count/schedule preview. |
| 13 | `app.launch` | `LaunchCard.tsx` (`AppLaunchShown`) | No | Launching/deploying an app/tool action details. |
| 14 | `auto_review.action` | `AutoReviewCard.tsx` (`AutoReviewShown`, `AutoReviewKeys`) | No | Triggered when Auto Review blocks or cannot evaluate an action (or an Ask-first rule pauses it). Renders syntax-styled `CommandBlock` for shell/computer commands, plain-English JSON diffs (`plainLine`), `PausedByRule` with "Edit rule", `Always allow` / `Deny` / `Not now`, and post-dismissal `AllowNextTime` ("Always allow next time"). |
| 15 | `mac_app.use` | `MacAppCard.tsx` (`LastsTheRequest`) | No | Grants Atlas permission to drive a specific local desktop app for the duration of the request. |
| 16 | `screen_control.lease` | `card-faces.tsx` inline | No | Foreground full-desktop screen control lease card displaying the instant abort shortcut (`Cmd+Shift+Esc` / `Ctrl+Alt+Esc`), mouse movement abort, or Stop button. |
| 17 | `rule.change` | `RuleCard.tsx` (`RuleShown`) | No | Proposes adding/updating/removing an Auto-review rule (`Allow automatically` or `Ask first`), showing before/after state. |
| 18 | `skill.save` | `SkillCard.tsx` (`SkillShown`) | No | Proposes saving/updating a learned skill ("Save as a skill?") with skill name, trigger description, rationale, and expandable `"The recipe"` raw Markdown/instructions `<pre>`. |
| 19 | `lessons.offer` | `OfferCard.tsx` (`OfferShown`) | No | Adaptive preference/lesson proposal (`stop_bringing`, `send_without_asking`, `still_want`, `set_eager`) showing exactly which settings list it updates. |
| 20 | `google.request` | `RequestShown` (`card-view-parts.tsx`) | No | Raw Google API write/request details folded under `Details`. |
| 21 | `microsoft.request` | `RequestShown` (`card-view-parts.tsx`) | No | Raw Microsoft Graph API request details folded under `Details`. |
| 22 | `tool.action` | `RequestShown` (`card-view-parts.tsx`) | No | Generic MCP/connector tool action approval showing exact tool call under `Details`. |
| 23 | `tool.request` | `RequestShown` (`card-view-parts.tsx`) | No | Generic tool request approval (in `card-faces.tsx` union, maps to `RequestShown`). |

**Approval Decisions Supported (`ApprovalDecision` in `contract/generated.ts`)**: `approve`, `dismiss`, `not_now`, `back_now`, `do_it_myself`, `try_again`, `always_allow`, `save_draft`, `always_allow_next_time`, `never`. Failed/stuck approval cards show `FailedKeys` (`Try again`, `Not now`, `Dismiss`/`Discard`, or `Reconnect <App>` when `useLostApp` detects a broken connector).

### 1.3 Asked Cards (`desktop/src/renderer/app/cards/AskedCards.tsx`)

Rendered under the specific Atlas reply whose `tool_call_id` requested them, in `ASKED_ORDER`:
1. **`SavedLoginInChat` (`SavedLoginRow.tsx`)**:
   - Auto-fill status row (`Filling…` / `Filled` / `Failed` + reason) for Vault or password-manager fills on the cloud browser.
   - Cross-domain approval card (`NewWebsiteCard`): `"Also use your <title> login on <host>?"`, lists `saved_for` domains, lookalike phishing caption warning (`LOOKALIKE`), `Don't allow` / `Allow`, collapses to `SettledLine`.
2. **`ConnectCardInChat` (`ConnectCard.tsx`)**:
   - Inline single-row OAuth/MCP connection offer (`Connect`, `Add account` for a specific target account/workspace, handles `missed_account` mismatch). Starts OAuth directly in browser (`useSignInHere`), shows `Waiting` pill + `Reopen` / `Copy link` / `Try again`, renders device-code flow (`SignInCodeShown`), data-consent drawer (`NoticeDrawer`), or custom/preset `McpSetup` modal.
   - **`KeyCard` variant**: When `key_help` is present (or OAuth falls back to API key), renders an inline password input form (`Save` / `Not now`, "Stored securely, never shown to Atlas") settling to a `Saved` line.
3. **`ModelSetupCardInChat` (`ModelSetupCard.tsx`)**:
   - Inline setup row for missing `image`, `video`, or `audio` model capability. Supports **1-click key reuse** (`Use <Provider>`) if a compatible key already exists, or an expandable inline drawer with provider chips + masked API key input + `"Save & continue"` + link to `Settings › Models`.
4. **`McpAppInChat` (`McpAppCard.tsx` -> `app/views/ViewCard.tsx`)**:
   - Embedded interactive HTML UI returned by an MCP server (`atlas-page:` sealed custom protocol with CSP restricted to declared `connect_domains` / `resource_domains`, sandboxed iframe without `window.atlas`).
   - Lazy-mounts within 2 viewports (`IntersectionObserver` `rootMargin: 200%`), keeps at most 3 live frames per chat (older ones collapse to `ViewRow`), moves seamlessly into `SidePane` without reloading via `ViewKeeper`, enforces read-only user-click-gated tool callbacks (`MOST_CALLS_PER_CLICK`).
5. **`SecureFormCard` (`SecureFormCard.tsx`)**:
   - Zero-knowledge browser form filling ("What you type goes straight into the page on your cloud computer. Atlas never sees it.").
   - Forms with secret fields render as a compact row (`Open` -> modal `SecureFormPanel` with `Cancel` / `Submit`); non-secret forms (e.g. OTP/text) render inline. Supports `autoComplete="one-time-code"` / numeric `inputMode`, verbatim `password_rules`, `"Save to the Vault"` checkbox (checked by default), `uncertain` fill recovery state, and `Not now` / `Stop` outside chat.
6. **`SecretRequestCard` (`SecretRequestCard.tsx`)**:
   - Requests an env-var API key/token for cloud computer commands (`$NAME`). Masked password input cleared immediately on submit (`secret_request.submit`), never sent in chat transcript, with `Dismiss` / `Submit` and `SettledLine`.

### 1.4 Info Cards (`desktop/src/renderer/app/cards/InfoCards.tsx`)

Read-only structured display cards from `show_info_cards` (compact row with monochrome icon tile — renderer intentionally never fetches external web images — kind label, title, metadata subline, and external `Open` / `Track package` button):
1. `headline` ("Headlines": title, source, relative `published_at`, pipeline `why`, Open)
2. `product` ("Product": name, price, seller, rating, availability, Open)
3. `place` (dynamic `card.category`: name, location, rating, price_level, note, Open)
4. `flight` ("Flight": route, airline, `departure → arrival`, stops, price, confirmation, Open)
5. `hotel` ("Hotel": name, location, dates, price, rating, confirmation, Open)
6. `reservation` (`card.category ?? "Reservation"`: venue, when, party_size, location, confirmation, Open)
7. `shipment` ("Shipment": item, carrier, status, `arrives …`, **"Track package"**)

### 1.5 Questions, Coding Jobs, Cloud Screen, Files, Visuals & System Cards

- **Question Cards (`QuestionCard.tsx`, `TaskQuestionCard.tsx`, `AtlasAsks.tsx`)**:
  - Multi-step (`1 of N`, Back/Skip/Next/Done) or single-step questions with lettered options (`A`, `B`, `C`… keyboard shortcuts via `useLetterKeys`), `multi_select` checkboxes, option descriptions & `danger`/`primary` styling, `"Something else"` custom text `AnswerBox`, file attachment (`answer_kind === "file"` -> `QuestionFiles`), voice option selection (`useHeldAnswer` + undo), blocking vs. optional questions ("Research continues while you answer"), and `AnsweredQuestionCard` collapsed settled view.
- **Reconciliation Card (`DidItGoThrough.tsx`)**: Asks user to verify uncertain external actions (`"Yes, it went through"` / `"No, it didn't"` + optional custom note).
- **Coding Job Cards (`CodingJobCard.tsx`, `CodingJobView.tsx`, `CodingJobDiff.tsx`)**:
  - Live-updating single card (`Waiting`, `Starting`, `Working`, `Done`, `Failed`, `Stopped`, `Outcome unknown`) showing agent name, location (`On the cloud computer` vs `On your Mac/PC/Linux`), repo/project, mono branch name, `+added −removed · N files`, PR state badge (`Draft`/`Open`/`Merged`/`Closed`) + `View PR` button, artifact thumbnails (lightbox `PictureViewer`, video tiles, file chips, or `MacFileCard`), `Stop`, `Retry` (steers job), `Open folder` (local), `Coding settings` (on config errors), and `Open`/`Hide` toggle into `SidePane` (`CodingJobView`: live Steps transcript, `Changes` unified diff tab, and inline follow-up steer composer).
  - Multiple jobs in one message collapse into **`CodingJobGroup`** (compact list rows with inline Stop & PR link).
- **Result Card (`ResultCard.tsx`)**: Proactive/routine work summary on `Home` & `Needs you` with `CardAboutOpen`, `FigureSource`, Markdown summary, `Your move` pill, `WorkFiles`, `TaskDetails` ("Why"), inline follow-up `Discussion`, `CardMore` (`Not now`, `Pause`/`Resume`/`Stop` open-item tracking, `Stop bringing`), `Dismiss`, and `Ask Atlas` (attaches card to a new chat) / `Open chat`.
- **Stuck / Paused Cards (`StuckCard.tsx`, `PauseCard` in `ChatTaskProgress.tsx`)**: `Reconnect` / `Connect` / `Sign-in` (embeds live `ScreenPane`!) / `Retry` / `Check-in` with voice-actionable primary fix, `Not now`, and `Stop`.
- **Cloud Computer Hand-over Cards (`CloudComputerCard.tsx` & `SignInCard` via `HandOverCards.tsx`)**: Inline card with live `ScreenPreview` thumbnail, `In control` / `Waiting` pill, `Skip`, `I'm done`, and `Take over` (opens `SidePane` screen control). Collapses to `SettledLine` (`Done`/`Skipped`/`Closed`/`Expired`) with `Open` button.
- **Mac Permission Wait Card (`MacPermissionCard.tsx`)**: Inline blocker for `full_disk_access` (`Open settings` + `Reopen Atlas`), `automation` (Mail/Notes), `files_and_folders` (`Allow`), or `contacts`.
- **File & Media Cards (`FileCards.tsx`, `MacFileCards.tsx`)**:
  - Image files render inline preview thumbnails (`max-h-[280px]`) with hover `View` (opens `PictureViewer` lightbox), `DriveFileKey`, and `Download`.
  - Non-image files (Canvas, Doc, PDF, Office, HTML, Code, Video, Audio) render compact file cards with type icon, Plan badge, file kind/size, unfinished check status (`Unfinished: its checks failed` / `not checked`), `Open preview` / `Hide` (toggles `SidePane`), `DriveFileKey`, and `Download` (or PDF export for Canvases). Hovering/focusing a Canvas card pre-renders it (`useCanvasAhead`).
  - Local files render via `MacFileCard` (`Open` in default app, `Show in Finder/Explorer`, or `Download` when remote).
- **Voice Memo Bubble (`VoiceMemoBubble.tsx`)**: Segmented audio playback (`voice_memo.segments` / `voice_memo.audio`) with Play/Pause, range scrubber, `1x` / `1.5x` / `2x` speed toggle, and **click-to-seek synchronized word-by-word transcript highlighting** (local TTS by default as of 0.1.16, or Deepgram Aura 2 / custom server).
- **Inline Data Visuals (`AnswerVisual.tsx` + `shared/answer-visual.ts`)**: Shared between Capsule and Chat — renders `figure` (KPI label, value, up/down/flat arrow delta), compact `table` (1–4 cols × 1–6 rows, right-aligned numeric cells), and zero-baseline SVG `chart` (`line` or `bars`, 2–24 points).
- **Capsule Time Card (`capsule/TimeCard.tsx`)**: Radio-selectable scheduling slot picker (3–4 times with timezone comparison `theirs`, free/busy indicator dot, and `reason`).
- **Comeback Divider (`Comeback.tsx`)**: Horizontal rule `"Atlas came back · <time>"`, `"Watching: <topic>"`, and `"Next look <when>"` when proactive checks return to an existing chat.
- **Error & Provider Notice Cards (`ReplyErrorCard.tsx`, `HeldOnYourKey.tsx`)**: Calm inline notices categorizing held/rate-limit vs. provider failures with collapsible `Details`, `Try again`, and `Language settings` link.
- **Task & Campaign Progress (`ChatTaskProgress.tsx`, `DurableTaskPanel.tsx`, `CampaignProgress.tsx`)**: Shows task standing, checkpoint, subagent tree, todo lists (`TaskTodos`), outreach campaign counts (`scheduled`, `accepted`, `sent`, `delivered`, `replied`, CRM sync), and developer-mode USD cost tracking (`TaskCosts`).
- **Update Card (`shell/UpdateCard.tsx`)**: Sidebar footer card showing download progress, ready-to-restart, waiting-on-active-work, move-to-Applications prompt, release notes modal, and "Just updated" banner.

### 1.6 Hover Peeks & Visual Polish
- **Sidebar Hover Peek (`lib/use-hover-peek.ts`, `Rail.tsx`)**: When the left rail is collapsed to icon mode (`RAIL_FOLDED_WIDTH`), hovering pops it out smoothly (`120ms` open / `180ms` close delay, stays open while menus/inputs/dialogs are active, `foldPressShield` prevents accidental immediate re-peek on collapse click).
- **Work Flyout (`RailWork.tsx`)**: Hover/click flyout for Work areas beside the rail.
- **Message Action Toolbars**: Hover/focus-within reveal (`opacity-0 group-hover:opacity-100`) on user bubbles (`Edit`, `Copy`, `Send again`) and Atlas replies (`Copy`, `Thumbs up`, `Thumbs down`, `Ask it again`), keeping the transcript visually calm.

---

## 2. Chat UX, Composer & Threading Behavior

### 2.1 Navigation, Work Areas & Sessions (`shell/Shell.tsx`, `Rail.tsx`, `nav.ts`, `work/areas.ts`, `session/RailSessions.tsx`, `SessionMenu.tsx`)

- **Top-Level Navigation**:
  - **Today**: `Home` (animated Orb, time/timezone greeting, financial Grow/Save realized totals, `AskBox`, 3 contextual quick prompt chips, `HomeNeeds`, `HomeOutput`, `HomeToday` calendar preview, `HomePulseFooter`), `Needs you` (`approvals` — badge shows stopping count & total waiting; synced to macOS Dock badge).
  - **Work**: `Work` overview page + **5 Work Areas** (`Sales`, `Marketing`, `Finance`, `Operations`, `Make`), each with custom domain dashboards (`SalesBoard`, `MarketingBoard`, `FinanceBoard`, `OperationsBoard` with `DealsTable`, `CampaignTile`, `FigureTile`, `ListTile`, `PersonTile`, `ReadTile`, `GoingOutRows`, `RunningBar`) and skill-gated `StartGallery` starters (`SALES_STARTERS`, `MARKETING_STARTERS`, `FINANCE_STARTERS`, `OPERATIONS_STARTERS`, searchable via `StarterSearch`).
  - **Records**: `Calendar`, `Rolodex` (People / Companies / Deals / Topics), `Routines`.
  - **Chats**: Listed newest-first in the rail (up to 15 shown by default + `"All chats (N)"` expansion; collapsed rail shows a Chats dropdown with unread badge). Per-session context menu (`SessionMenu.tsx`, right-click or double-click or Shift+F10): **Pin/Unpin**, **Rename** (inline `RenameField`), **Assign Work Area** (`No area` / `Make` / `Sales` / `Marketing` / `Finance` / `Operations`), and **Delete** (confirmation dialog).
  - **Account Menu (Rail Footer)**: `Activity` (`trail`), `Connectors` (badge for lost connectors not already blocking Needs you), `Settings`.
  - **Off-Rail Pages (via `⌘K` / links / voice)**: `Documents` (briefs & written documents with unread counts and `PageAsk`), `What Atlas knows` (`memory`).

### 2.2 Streaming, Threading, Editing & Mid-Run Steering (`store/chat.ts`, `chat-send.ts`, `SessionPage.tsx`, `SessionMessages.tsx`, `ReplyView.tsx`)

- **Send-to-User Streaming**: Atlas speaks through explicit `message` parts (`SentMessageView` speech bubbles) and `text` parts (`ReplyWords`), hiding raw internal tool chatter while showing an animated `Orb` + debounced `StatusLine` (`HeldLine` prevents flicker on fast steps; shows compaction notes when compacting).
- **Mid-Run Corrections (Live Steering)**: While Atlas is actively streaming (`canCorrect`), submitting in the Composer injects a `Correction` bubble right-aligned inside the active reply (`"Atlas will read this next"` pulsing indicator), carrying text, files, Canvas selections, or review comments without killing the turn.
- **Edit & Regenerate**: Any non-compacted user message can be edited inline (`MessageEditor.tsx`) or re-sent (`Send again`), which truncates the session from `truncate_before_message_id` and re-runs. The latest Atlas reply supports `"Ask it again"` (regenerate).
- **Stop Behavior**: `Esc` (when composer is empty and no dialog is open) or the `Stop` button sends `session.interrupt` (and cleanly cancels uncreated new sessions via `StoppedOpening`).
- **Emoji Reactions**: Both user messages and mid-run corrections display `ReactionPill` when Atlas reacts (`message.reaction`).
- **Virtualization & Scroll UX**: Short chats render directly; long chats switch seamlessly to `LongChat` (`@legendapp/list/react` `LegendList`), preserving reading anchor across mode switches and showing a floating `"Jump to latest"` pill (`useScrollAway`) when scrolled up. Supports `"Show earlier messages"` pagination and automatically fetches earlier pages when a waiting card lives in older history (`useWaitingCardsRead`).
- **Split-Screen Side Pane (`SidePane.tsx`)**: Resizable (`PaneDivider`, persisted `$width`), expandable to full width (`FullBox` keeps the composer and status/waiting count docked at the bottom when chat is hidden), with a dropdown switcher (`here.opened`) across all opened Files, Canvases, Docs, Coding Jobs, MCP Views, and Cloud Screen in that session.

### 2.3 Composer Capabilities (`session/Composer.tsx`, `ComposerFiles.tsx`, `home/AskBox.tsx`)

| Capability | Status | Exact Implementation Details |
|---|---|---|
| **Draft Persistence** | **Yes** | Per-session unsent text & pending files persisted via `store/unsent.ts` (`window.atlas.drafts` on Desktop, `localStorage` text + in-memory files on Web). |
| **File Attachments** | **Yes** | `+` file picker (`AttachKey`), clipboard paste (`onPaste`), and full-window drag-and-drop with overlay veil (`FileDrop`). Enforces engine `MESSAGE_FILES` limits (count + per-kind MB limits for Picture/Audio/Video/Other in `lib/extras-words.ts`). Image chips open `PictureViewer` lightbox before sending. |
| **Card / Canvas Context Chips** | **Yes** | `AttachedCardChip` (when clicking "Ask Atlas" on a `ResultCard`), `PickedChip` ("About this part of the Canvas: `<block>` · `<text>`"), and `shownFrom` (when an MCP View populates the box via `BoxHandles`). |
| **Dictation Button** | **Web only** | `DictateKey` renders only when `window.atlas.voice` exists (Website). On Desktop, dictation uses the global hardware key (`VoiceKeysHint` hints the chord; floating Capsule handles audio). |
| **Voice Mode** | **Yes (different UX)** | Desktop: Global Compose hotkey (`⌥Space` / `Alt+Shift+Space`) works both outside Atlas (floating Capsule) and inside Atlas (hands words to `useConversationTarget("chat")` / page commands). Web: TopBar `"Talk to Atlas"` hold button (`Ctrl+Shift+Space` or pointer-hold) via `/voice/compose` WebSocket. |
| **Slash Commands (`/`)** | **Missing** | No slash command menu or autocomplete exists in `Composer.tsx` or `AskBox.tsx`. |
| **`@Mentions`** | **Missing** | No `@` mention autocomplete for people, files, connectors, or skills in the composer. |
| **Per-Chat Model Picker** | **Missing** | Model & reasoning effort selection lives globally in `Settings › Models` (`ModelsTab.tsx`), not inline in the chat composer. |
| **Message Quote / Reply-To** | **Missing** | Users cannot quote/reply to a specific prior chat message (only Result Cards and Canvas blocks can be attached as context chips). |

### 2.4 Search, Markdown, Notifications & Unread Sync
- **Global Search & Command Palette (`⌘K` / `Ctrl+K`, `shell/Palette.tsx`)**: Searches pages, work areas, starters, Rolodex people/companies, made files (`useMadeRows`), and full-text chat transcripts (`sessions.search` reserving up to 3 slots so pages don't crowd out chat matches), plus `"Ask Atlas: '<query>'"` to launch a new chat directly.
- **Markdown & Media Rendering (`components/markdown.tsx`, `markdown-repair.ts`, `ReplyWords.tsx`, `media-lines.ts`)**:
  - Uses `react-markdown` + `remark-gfm` with `skipHtml`.
  - Streaming repair (`repairStreaming`) closes unfinished fences/formatting while tokens stream.
  - **Privacy-first images**: External markdown images `![](https://...)` render as links, never `<img>`, to block tracking pixels. Local/engine files named on `MEDIA:` lines render inline `FileCards` / image previews.
  - **Internal `#atlas/` links** navigate inside the app (`place-links.ts`, Rolodex page links) and bare private URLs resolve to fetched titles (`useLinkTitles`).
  - **Code blocks**: Copy button with 1.8s `"Copied"` feedback, **no syntax highlighting** in chat markdown.
- **Notifications & Read Sync**:
  - **Durable Notifications (`task-notifications.ts`, `main/task-alerts.ts`, `web/alerts.ts`)**: Polls `notification.claim` every 5s per `device_id`, passing active viewing context (`viewing_session_id`, `viewing_document_id`, `viewing_execution_id`, `viewing_execution_ids`, `viewing_meeting_id`, `viewing_person_id`) when `document.hasFocus()` so alerts are suppressed on the screen the user is already looking at, then acknowledges via `notification.ack` (OS native notification with in-app toast fallback).
  - **Unread State (`store/seen.ts`)**: Stored **locally in `localStorage` (`atlas.sessions.seen`)** — tracks `last_reply_at` and `needsYou` session marks per computer, NOT synced across devices.

---

## 3. Library, Files, Canvas & Artifacts

### 3.1 Canvas Architecture (`desktop/src/canvas/**`, `desktop/canvas/compile.mjs`, `desktop/src/renderer/app/files/CanvasFrame.tsx`, `desktop/src/main/canvas-frames.ts`, `canvas-pdf.ts`)

Atlas's Canvas is a full **sandboxed React TSX interactive artifact engine**:
- **Server-Side Strict TypeScript Compiler (`desktop/canvas/compile.mjs`)**:
  - Runs as a persistent JSON-lines Node.js compiler process spawned by the engine.
  - Strict TypeScript (`strict: true`, `noUncheckedIndexedAccess: true`) against `desktop/src/canvas/kit/index.ts`.
  - **Static Security & Design Linter**: Refuses any import other than `"atlas/canvas"`, rejects all network/escape identifiers (`fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `sendBeacon`, `RTCPeerConnection`, `Worker`, `serviceWorker`, `WebTransport`, `location`, `eval`, `Function`, `*.constructor`, computed global indexing), and forbids hardcoded color literals (`#hex`, `rgb()`, `hsl()`, `oklch()`, etc.) on paint properties — forcing `useCanvasTheme()` for automatic Light/Dark theme parity.
  - **Source-Location AST Instrumentation**: Automatically injects `__at="line:col"` and `__block="<Name>"` props onto every kit component so user clicks map back to exact source lines.
- **Sealed Runtime (`desktop/src/canvas/runtime.tsx` + `main/canvas-frames.ts`)**:
  - Desktop serves compiled Canvases over a sealed custom protocol with CSP blocking network egress; Web serves them from `/canvases/<fileId>?theme=<theme>` sandboxed to scripts alone.
  - Pre-rendering cache (`kept-canvas-frames.tsx`) warms frames on hover/focus.
- **Complete Canvas Kit (`"atlas/canvas"` — 13 modules)**:
  - **Layout & Text**: `Page` (`column`/`wide`/`full`), `Section`, `Text`, `Callout` (`info`/`success`/`warning`/`danger`), `Quote`, `Divider`, `TableOfContents`, `Status`, `Grid` (2–7 cols), `Metrics`, `Segmented`.
  - **Charts (`charts.tsx`)**: `Legend`, `Bars`, `Columns`, `ColumnSeries` (with `ReferenceLine`), `LineChart` (multi-series + `LineAnnotation`), `Pie`, `StackedBars`, `Scatter`, `Heatmap`, `CalendarHeatmap`.
  - **Diagrams (`diagrams.tsx`)**: `computeDAGLayout`, `Diagram` (node kinds: `box`, `decision`, `terminal`, `person`), `Matrix2x2`, `Venn`.
  - **Tables & Lists**: `Table` (custom cell tones & alignment), `BulletList` (`pro`/`con` markers), `NumberedList`, `Steps`, `Checklist`, `Rows`, `Properties`, `ProsCons`.
  - **Calendar & People**: `DayView`, `WeekView`, `MonthView`, `Avatar`, `AvatarStack`.
  - **Math & Media**: `Equation`, `Frac`, `Paren`, `Pow`, `Sqrt`, `Sum`, `Image` (fed via verified base64 `data:image/*` pictures map), `LinkCards`.
  - **Interactive Controls**: `Button`, `Checkbox`, `Input`, `Select`, `Toggle`, **`ReplyButton`** (posts a user-activated reply back into chat, throttled to 6s).
  - **Live Data Sources (`sources.tsx`, `canvas-live.tsx`)**: `useSource(id)` + `SourceStamp`, with host `LiveBar` for user consent and manual/live data refresh.
- **Canvas Interaction, Versioning & Export (`CanvasFrame.tsx`)**:
  - **"Point at a part"**: Toggles block-picker mode inside the iframe; clicking any block/row posts `{ file_id, at, block, row, text }` to the chat composer (`PickedChip`) or Make revise box.
  - **Pinned Review Comments**: `"Comment"` mode lets users click multiple blocks to queue targeted notes in `ReviewCommentsTray`, then `"Apply N comments"` sends all comments in one chat turn.
  - **Version History & Diff**: Auto-polls every 15s (`FOLLOW_MS`) for updates, lets users browse `v1..vN` (`VersionHistoryBar`), compare any two versions (`VersionDiffView`), rate pages (`Good page` / `Bad page`), export to PDF (Desktop via `canvas-pdf.ts`), and guards external link clicks with an explicit `LinkGuard` dialog.

### 3.2 Documents, Spreadsheets, Slides, PDFs & Web Previews (`desktop/src/renderer/app/files/**`)

| Artifact / File Type | Renderer Component | View / Edit / Export / Share Capabilities |
|---|---|---|
| **Atlas Docs (`kind: "doc"`)** | `DocPane.tsx` | Rendered Markdown + raw Markdown `<textarea>` editor with optimistic version locking ("You edited it last" / "Atlas wrote it last", conflict recovery via "Open its newest version"), **Restore vN**, version diff (`VersionDiffView`), and **text-selection / paragraph-click review comments** (`ReviewCommentsTray` -> batch apply to chat). |
| **Canvases** | `CanvasFrame.tsx` | Interactive sealed React TSX frame, Point-at-a-part, block comments, live data sources, version history/diff, PDF download (Desktop), SharePanel. |
| **Spreadsheets (`.xlsx`, `.xls`, `.csv`, `.tsv`)** | `SheetGrid.tsx` | Multi-sheet tab switcher (`Tabs`), sticky A..ZZ column headers & row numbers, right-aligned numeric detection, up to 2,000 rows × 100 columns. **Read-only** (no cell editing/formulas in UI); falls back to PDF or text preview if sheet parsing fails. |
| **Slides / Decks (`.pptx`, `.odp`) & Office Docs (`.docx`)** | `PdfPages.tsx` + `TextViews.tsx` | Rendered via `pdfjs-dist` with lazy near-viewport canvas pages (`NEAR = 600px`, up to 2,000 pages), selectable `TextLayer`, zoom controls (`pdf-zoom.ts`), and automatic fallback to structured `slideWords` / text preview if PDF conversion fails. |
| **PDFs** | `PdfPages.tsx` | Native `pdfjs-dist` canvas + text layer (XFA disabled for security), zoom, retry. |
| **HTML / Web Pages** | `SealedPage.tsx` | Served via sealed `atlas-page:` (Desktop) or `blob:` (Web) inside `<iframe sandbox="allow-scripts">`. |
| **Code & Plain Text** | `TextViews.tsx` + `code-colours.ts` | Syntax-highlighted code viewer (up to 5,000 lines). |
| **Images, Video, Audio** | `MediaPreview.tsx`, `PictureViewer.tsx` | Inline media players + full-screen lightbox gallery (`PictureViewer`) with keyboard nav across all images in the session/work. |
| **Sharing & Drive Sync** | `SharePanel.tsx`, `FileKeys.tsx`, `DriveFileKey.tsx` | Share with named email addresses or expiring links (`1`, `7`, or `30` days), view active shares & **Revoke**, Save/Open in Google Drive or Microsoft OneDrive (detects `stale`/`removed` Drive state), Download, Delete, Jump to Chat. When self-hosted without internet reachability, `SharePanel` cleanly falls back to Download. |

### 3.3 Make Studio, Sites & Apps, Documents, Rolodex, Calendar & Activity Surfaces

- **Make Studio (`app/make/**`)**:
  - Dedicated artifact gallery & creation studio supporting `Anything`, `Picture` (aspect ratios `1:1`, `4:3`, `3:4`, `16:9`, `9:16`, reference image uploads, inline model setup strip if unconfigured), `Deck`, `Document`, `Sheet`, `Canvas`, and **`Tool`** (`app-creation` skill -> `"Build me a little tool where …"`). `Video` and `Audio` are listed with `coming: true`.
  - **`PieceView`**: Full-width reader with version switcher (`Versions.tsx`), inline revision box (`MakeBox` with Canvas Point-at-a-part), voice commands (`"Show last"`, `"Download it"`), and delete/share/Drive controls.
  - **`Sites and apps` Shelf (`make/sites/SitesShelf.tsx`, `SiteView.tsx`)**: Groups coding-job projects into clickable tiles with screenshot previews, active build orb/timer, summary, expandable per-change `CodingJobView` rows, and direct revision prompts via `MakeBox`.
- **Documents (`app/documents/**`)**: Dedicated reader/list for briefs and Atlas-authored documents (`All` / category tabs, unread counts, prev/next stepping, inline `PageAsk` contextual Q&A bar).
- **Activity (`app/trail/**`)**: Chronological audit log of everything Atlas did, wrote (files open in side-by-side `FileView`), and dismissed (`DismissedCards`), with tabs, search, financial tally (`Grow`/`Save`), and `Watching` active triggers.
- **Calendar & Meeting (`app/calendar/**`, `app/meeting/**`)**: Month/Week/Day views, `FindTime` free-block finder, `NewMeetingForm` with guest picker, Join button, and `MeetingPage` with `BriefTab`, `WriteUpTab`, `TranscriptTab`, `RecordingKeys`, `MeetingPeople`, and `MeetingTaskProgress`.
- **Rolodex & Person (`app/rolodex/**`, `app/person/**`)**: People/Companies/Deals/Topics CRM-style directory with search, `AddPageSheet`, `MergePageSheet`, `PageFacts`, `PageGlance`, `Reminder`, and `WithinReach`.
- **What Atlas Knows (`app/memory/**`)**: Structured overview + section editors (`MemoryEditors.tsx`), references, archived memories, and `ForgetLine`.
- **Cloud Computer Screen & Teaching (`app/screen/**`, `app/teaching/**`)**: Full interactive browser pane (noVNC + frame streaming) with `BrowserBar` (tabs, address bar, find-in-page, zoom, uploads/downloads, media controls), `Take over` / `Hand back` toggle, and `TeachingPanel` so users can demonstrate workflows directly on the screen.

---

## 4. Local Mac, Windows & Linux Native Integrations

### 4.1 Native Helper Binary (`desktop/native/contract.md`, `desktop/native/mac/`, `windows/`, `linux/`, `desktop/src/main/helper/`)

One native helper binary per OS communicating via UTF-8 line-delimited JSON over stdio (`stdin`/`stdout`), supervised by `desktop/src/main/helper/`:
- **macOS (`desktop/native/mac/`, Swift + CoreML)**: Universal binary (`build-universal.sh`) implementing all 45+ commands: global hotkeys (`CGEventTap`), text insertion/paste with captured target validation (`target_changed`), frontmost/window-bounds, VoiceOver `announce`, `secure-input` detection, `permissions` (Accessibility, Input Monitoring, Screen Recording, Meeting Audio, Contacts, Automation), `capture` & `capture-selection`, `window-text`, `watch-focus`, `activate`, `contacts-*`, all 14 background `app-*` commands, all 9 foreground `screen-*` commands, `audio-inputs`, `MeetingRecorder.swift` (Core Audio / SCStream), `MicHolders.swift`, `Passkey.swift`, and **on-device CoreML NVIDIA Nemotron 3 speaker diarization (`Sources/Nemotron3/`)**.
- **Windows (`desktop/native/windows/`, C# .NET)**: Implements `ping`, `audio-inputs`, `keys` / `keys-suspend`, `insert-text` / `paste` (refusing `elevated_window`), `frontmost`, `clock`, `secure-input`, `screen-reader` (NVDA/JAWS/Narrator), `permissions`, `capture` (no target identity yet -> Compose copies to clipboard), `window-text`, `watch-focus`, all 14 background `app-*` commands (UI Automation + native Win32 `EM_REPLACESEL`/`WM_VSCROLL`/`BN_CLICKED` with 3s per-process worker timeout to prevent hanging apps), all 9 foreground `screen-*` commands (stamped with `dwExtraInfo = 0x41544C53`), `MeetingRecorder.cs` + `ProcessLoopbackCapture.cs` (WASAPI loopback), `MicHolder.cs`, and Start Menu app discovery.
- **Linux (`desktop/native/linux/`, C++17)**: Implements `ping`, `permissions`, `frontmost`, `clock`, all 14 background `app-*` commands (X11 + AT-SPI2 over D-Bus, graceful X11-only fallback, per-process 3s worker timeout), and foreground `screen_commands.cpp`. Pure Wayland without XWayland returns `wayland_unsupported`. Does **not** implement global hotkeys, `dictate`/`compose` capture, `insert-text`, `watch-focus`, `audio-inputs`, `meetings`, or `contacts`.

### 4.2 Exhaustive Audit of All 21 Folders in `desktop/src/main/`

| # | Folder | OS Support | Exact Device RPCs / IPC & Verified Capabilities |
|---|---|---|---|
| 1 | `imessage/` (8 files) | **macOS** | Reads `~/Library/Messages/chat.db` on demand (requires Full Disk Access). Decodes macOS 13+ `attributedBody` NeXT `typedstream` (`typedstream.ts`), folds tapbacks (2000–3999) and group events (`threads.ts`), streams attachments ≤100 MiB from Messages' folder with `sips` HEIC→JPEG conversion (`attachments.ts`), stages outgoing attachments into Messages' sandboxed folder (`stage.ts`), and sends approved texts via parameterized AppleScript (`send.ts`). **RPCs**: `imessage.chats`, `imessage.activity`, `imessage.read`, `imessage.search`, `imessage.attachment`, `imessage.stage`, `imessage.send`. |
| 2 | `apple-mail/` (2 files) | **macOS** | Parameterized JXA scripts (`scripts.ts`) against Mail.app (requires Automation). Never marks messages read or sends automatically; creates drafts in Mail.app. **RPCs**: `mail.accounts`, `mail.search`, `mail.read`, `mail.draft`. |
| 3 | `apple-notes/` (2 files) | **macOS** | Parameterized JXA scripts (`scripts.ts`) against Apple Notes (requires Automation). **RPCs**: `notes.search`, `notes.read`, `notes.create`, `notes.append`. |
| 4 | `obsidian/` (9 files) | **macOS & Windows** | Auto-discovers local vaults via `obsidian.json` (`discover.ts`) + native folder picker (`connection.ts`). Vault-confined UTF-8 Markdown reading/searching/writing with hidden-file filtering, atomic crash-recoverable publication (`commit.ts`, `recover.ts`), exclusive create handles, and optimistic concurrency that avoids clobbering user saves. **RPCs**: `obsidian.search`, `obsidian.read`, `obsidian.write`. |
| 5 | `mac-contacts/` (1 file) | **macOS** | Read-only macOS Contacts lookup/handle resolution via native helper `contacts-find` / `contacts-resolve`. **RPC**: `contacts.find`. |
| 6 | `mac-files/` (11 files) | **macOS** (+ `desktop-open.ts` for Win/Linux) | Reads user-enabled folders + on-demand whole-Mac search via Spotlight (`spotlight.ts`) & directory walk (`anywhere.ts`), skips iCloud-evicted files to avoid triggering downloads (`files.ts`), enforces strict `off-limits.ts` blocklist (`Library/Keychains`, Chrome/Safari/Arc/Brave/Edge/Firefox profiles, 1Password/Bitwarden/Dashlane/Keeper/LastPass, `LaunchAgents`, SSH keys, `.pem`/`.p12`/`.pfx`, `.env*`, `~/.atlas`). Mutations move prior versions to Trash before overwriting (`changes.ts`). **RPCs**: `files.scope`, `files.list`, `files.search`, `files.read`, `files.fetch`, `files.write`, `files.change`, `files.patch`, `files.changed`, `files.open`, `files.present`. |
| 7 | `mac-apps/` (2 files) | **macOS, Windows, Linux** | Background per-app UI automation routed to native helper `app-*` commands (bundle-ID verified against `app_changed`). **RPCs**: `apps.list`, `apps.resolve`, `apps.state`, `apps.screenshot`, `apps.focus`, `apps.click`, `apps.drag`, `apps.move`, `apps.scroll`, `apps.key`, `apps.type`, `apps.set_value`, `apps.action`, `apps.wait`, `apps.permissions`. |
| 8 | `mac-commands/` (4 files) | **macOS** (read-only box) / **macOS, Win, Linux** (`shell`) | Read-only `commands.run` executes `zsh` inside macOS `/usr/bin/sandbox-exec` (denies writes outside scratch, denies network, denies AppleEvents, denies mach-lookup except opendirectory/mds, blocks off-limits paths, enforces `ulimit -t` CPU cap + full descendant `stopFamily` kill). Mutating `commands.shell` runs foreground or background jobs with pattern/first-output wait and `256 KB` output cap. **RPCs**: `commands.run`, `commands.shell`, `commands.check`, `commands.stop`. |
| 9 | `screen-control/` (5 files) | **macOS, Windows, Linux** | Per-task time-bounded foreground screen-control lease (`lease.ts` — single active lease, TTL auto-expiry, suspend/resume), full-display pulsing orange `ScreenControlBorder` (`setContentProtection(true)` so screenshots exclude it, click-through), resting Capsule `"Controlling screen · Stop"` pill, strict self-click barrier around Atlas's own windows, and instant abort via `Cmd+Shift+Esc` (Mac/Linux) / `Ctrl+Alt+Esc` (Windows) or physical user mouse move (>24 px) / click / key (`abort.ts`). **RPCs**: `screen.lease_start`, `screen.lease_end`, `screen.lease_suspend`, `screen.lease_resume`, `screen.screenshot`, `screen.click`, `screen.drag`, `screen.move`, `screen.scroll`, `screen.key`, `screen.type`, `screen.hit_test`. |
| 10 | `meetings/` (11 files) | **macOS & Windows** | **Local capture (never joins calls as a bot)**. Auto-detects live calls (`detection.ts`, `detection-apps.ts`) via active mic holders + browser tab AppleScript (Chrome/Edge/Arc/Dia/Comet/Brave/Safari/Vivaldi/Opera) + window titles + calendar feed across **Zoom, Google Meet, Microsoft Teams, Slack Huddles, Discord, Webex, FaceTime, WhatsApp, Whereby, Jitsi, AWS Chime, GoTo**. Offers recording consent in Capsule (`meeting-offer`, `meeting-check-in`), spawns an isolated native recorder process (`MeetingRecorder.swift` / `MeetingRecorder.cs` + `ProcessLoopbackCapture.cs`), marks user's spoken asides to Atlas so they're excluded (`asides.ts`), runs optional **on-device CoreML NVIDIA Nemotron 3 diarization** on Mac (`diarizer.ts`, downloaded to `~/.atlas/models`), and persists audio in a durable retry `outbox.ts` until atomically uploaded to the engine (which runs local offline transcription by default). |
| 11 | `glances/` (7 files) | **macOS & Windows** | Passive ambient screen-context watcher (`watcher.ts`): subscribes to helper `watch-focus` events, waits a short pause after focus switches, reads active window text, drops pages matching `never-read.ts` (password managers, private browsing, banks, payroll, health) and unconnected app accounts (`app-accounts.ts`), deduplicates identical pages within 10 min or ≥98% Jaccard similarity (`near-copies.ts`), queues locally in user-only `outbox.ts` (`$ATLAS_HOME/glance-outbox`), and batches to the engine. Supports pause/privacy blocklists in Settings. |
| 12 | `dictate/` (6 files) | **macOS & Windows** | Global Dictate hotkey (`fn` on Mac, `Right Ctrl` on Windows, or custom chord/mouse button) -> streams 16 kHz PCM16 audio over `/voice_ws` -> delivers text directly into focused field (`insert-text`) or snapshots/pastes/restores clipboard (`clipboard.ts`, `deliver.ts`). Failed takes retain words and short-lived audio in `recovery.ts` for Copy or explicit re-transcription retry. |
| 13 | `permission-coach/` (4 files) | **macOS** | Floating `344×158` coach window (`coach-window.ts`, `controller.ts`) that reads macOS System Settings' window frame via CoreGraphics JXA (`settings-bounds.ts` — requires no Accessibility!) and docks beside it, letting users drag Atlas's PNG icon (`drag-icon.ts` via synchronous `webContents.startDrag`) directly into Privacy & Security lists (`Accessibility`, `Input Monitoring`, `Screen Recording`, `Full Disk Access`), polling every 650ms and auto-advancing step-by-step. |
| 14 | `coding-jobs/` (34 files) | **macOS & Linux** | Runs local sandboxed coding jobs: **OpenCode 2** (Atlas's managed agent via loopback model `relay.ts`), **Pi** (`@mariozechner/pi-coding-agent` RPC mode), **Claude Code**, **Codex**, and **custom open-source ACP JSON-RPC 2.0 harnesses** (`acp-program.ts`). Sandboxed via macOS `sandbox-exec` (`box.ts`) or Linux `/usr/bin/bwrap` (`bubblewrap.ts`, `linux-box.ts`) + seccomp Unix-socket `EACCES` filter (`socket-filter.ts`). Clones repos or uses git worktree `side-copy.ts` on user Project Folders, keeps Atlas coding skills isolated in the job dir, scrubs stray processes/git locks (`strays.ts`, `left-locks.ts`), and pushes branches / opens PRs outside the sandbox from a bare copy using user's `gh` (`push.ts`, `pull-request.ts`). **RPCs**: `coding.start`, `coding.reply`, `coding.stop`, `coding.status`, `coding.dump`, `coding.transcript`, `coding.diff`, `coding.open_folder`, `coding.remove`, `coding.pull_request`, `coding.check`, `coding.artifact`. |
| 15 | `coding-tool-setup/` (2 files) | **macOS** | After explicit user approval, reads `~/.claude` / `~/.claude.json` (`CLAUDE_CONFIG_DIR`) and `~/.codex` (`CODEX_HOME`) to discover installed MCP servers, plugins, skills, commands, session counts, and redacted prompt history (`shortened.ts` strips secrets and paths). **RPC**: `coding_tools.read`. |
| 16 | `project-folders/` (1 file) | **macOS & Linux** | Nearest-first walk of `$HOME` skipping hidden/system directories to discover local git repositories for local coding jobs. **RPC**: `coding.projects`. |
| 17 | `compose/` (21 files) | **macOS & Windows** | Global Compose hotkey (`⌥Space` Mac / `Alt+Shift+Space` Win / custom chord or mouse button) drives the floating non-focus-stealing **Capsule** (`capsule.ts`, `Capsule.tsx`). Captures active window context + screenshot with a visible non-focus-stealing capture flash ring (`capture-ring.ts`, `ring-window.ts`), enforces `never-look.ts` (password managers & uncheckable private browsers), supports **Point and Chat** transparent click-or-drag region crop (`point-picker.ts`), routes voice directly into Atlas's window when Atlas is frontmost (`atlas-window.ts`), answers `"What needs me?"` inline (`what-needs-me.ts`), renders streaming markdown, `AnswerVisual`, `TimeCard`, questions, and directly actionable drafted cards (`drafted-card.ts`) with a reading-pause auto-dismiss clock (`reading-clock.ts`). |
| 18 | `self-hosting/` (7 files) | **macOS, Windows, Linux** | Zero-terminal first-launch setup (`installer.ts` runs bundled `install.sh` / `install.ps1` with `--no-app`), SHA-256-verified installation of Claude Code / Codex for subscription plans (`plan-installs.ts`, `plan-programs.ts`), bundled Esoteria OAuth client IDs for 1-click Google/Microsoft/Slack/Linear/GitHub (`esoteria-apps.ts`), automatic engine update after app updates (`engine-update.ts`), and zero-terminal local re-sign-in (`sign-in-here.ts`). |
| 19 | `device/` (10 files) | **macOS, Windows, Linux** | Persistent `WS /device` bridge (`line.ts`) keeping this computer connected while Atlas runs (even with window closed). Routes all ~75 local device RPCs (`asks.ts`, `local-apps.ts`), enforces per-connector on/off switches (`this-device.ts` in `~/.atlas/device.json`), monitors network recovery (`online.ts`), and probes live OS timezone changes via a utility process (`time-zone-probe.ts`). |
| 20 | `helper/` (5 files) | **macOS, Windows, Linux** | Spawns, unpacks (Windows), supervises, and communicates with `atlas-helper` over JSON-lines stdio (`client.ts`, `commands.ts`, `protocol.ts`). Streams `compose.*`, `dictate.*`, `focus.*`, and `screen.input` events. |
| 21 | `mac-route/` (6 files) | **macOS** | Secondary WebSocket tunnel (`WS /mac-route`) that proxies Cloud Computer HTTP/HTTPS browsing (ports 80/443 only, up to 128 concurrent streams, 5-min idle timeout) through the user's residential Mac IP. Resolves DNS once and strictly blocks private/loopback/CGNAT/Tailscale/non-global-IPv6 ranges (`public-address.ts`) to prevent SSRF. |

---

## 5. Connectors UI, Onboarding, Settings, Remote/Web/Mobile

### 5.1 Connectors Discovery, Auth, Re-Auth & Tool Governance (`desktop/src/renderer/app/connectors/**`)

- **Discovery & Browsing (`ConnectorsPage.tsx`, `AddAnApp.tsx`, `connector-categories.ts`)**:
  - Top `"Connected (N)"` grid (`ConnectedList`) + `"LostBanners"` prominent reconnect alerts + searchable `"Add an app"` catalog grouped into **13 business categories** (`Communication`, `Sales`, `Marketing`, `Finance`, `Productivity`, `Customer support`, `Operations`, `HR and recruiting`, `Research`, `Data and analytics`, `Design and media`, `Engineering`, `Automation`).
  - Merges native OAuth/API-key connectors, **Hosted MCP Catalog presets** (`HostedMcpCatalog.tsx`, showing `McpPermissions` advertised scopes & auth mode: `OAuth sign-in`, `Access token`, `No sign-in required`), **Custom MCP servers** (`CustomMcp.tsx` -> `"Add custom connector"`), **Local desktop connectors** (`LocalManage.tsx`, `MacManage.tsx` — iMessage, Apple Mail, Apple Notes, Mac Contacts, Mac Files with per-folder switches, Obsidian vault picker, Mac Route, Glances), and **Other Ways In** (`OtherWaysIn.tsx` — drag-and-drop CSV and LinkedIn export uploads).
- **Connection & Re-Auth Flows**:
  - Pre-connect data-sharing consent drawer (`ConsentSheet.tsx`, `data-notice.tsx` — for Google, lists every active AI service and blocks providers without no-training guarantees as of 0.1.15).
  - Signed Mac builds carry Esoteria OAuth IDs (`esoteria-apps.ts`) for 1-click Google, Microsoft, Slack, Linear, and GitHub sign-in; self-hosted source builds guide users through `OwnAppSetup.tsx` / `OwnAppTokenSetup.tsx`. Supports OAuth browser flow (with Reopen/Copy link/device-code `SignInCodeShown`), API key pasting (`usePastedKeys.ts`), and multi-account (`Add another account` / `Switch account`).
  - Disconnecting (`DisconnectSheet`) lets users choose **"Keep it"** vs **"Delete it"** (wipes synced mail/calendar/files/quotes/unrecorded meetings) and immediately revokes stored credentials.
- **Per-Connector Permission, Monitoring & Tool Controls (`ManageSheet.tsx`, `ConnectorActions.tsx`, `McpToolChoices.tsx`, `SourceMonitoring.tsx`, `ConnectorSkills.tsx`)**:
  - **`ConnectorActions`**: Per-action on/off toggle + 3-tier execution policy dropdown (`Always allow`, `Auto-review`, `Needs approval`), searchable when >12 actions.
  - **`ToolChoices` (Custom/Hosted MCP)**: Per-tool checkbox allowlist with search filter when >12 tools.
  - **`SourceMonitoring`**: Per-connection proactive watching/monitoring toggles.
  - **`ConnectorSkills`**: Lists all Atlas skills powered by that connector.
  - **`GitHubRepositories`**: Scopes which GitHub repos Atlas can access on GitHub connections.

### 5.2 First-Launch & Onboarding (`desktop/src/renderer/app/first-launch/**`, `onboarding/**`, `access/**`)

- **First Launch (`SettingUpHere.tsx`, `ChooseAi.tsx`, `PlanSetUp.tsx`, `where-atlas-runs/ConnectByCode.tsx`)**:
  - One-click `"Get started"` runs local self-hosted setup automatically (`SetUpChecklist` shows progress) OR lets users choose `"Atlas already runs on another computer? Connect to it"` by pasting a connect code.
  - **`ChooseAi`**: Compares API keys, Claude/ChatGPT subscriptions (installing pinned Claude Code/Codex binaries if needed), or local model servers.
- **Onboarding Wizard (`Onboarding.tsx`, `grant-rows.ts`, `ConnectMailAndCalendar.tsx`)**:
  - Conditional steps (`steps.ts`): (1) Choose AI (self-hosted/web if unconfigured) -> (2) Connect Mail & Calendar (optional) -> (3) OS Permissions (`LetAtlasIn` — skipped on Linux & Web; Microphone-only on Windows; on macOS lists required `Microphone`, `Accessibility`, `Input Monitoring`, `Screen Recording` + optional `Meeting Audio`, `Browser Calls`, `Folders`, `Full Disk Access` with a 1-click **"Set up all permissions"** launcher that drives the floating **Permission Coach**).
  - Post-update macOS permission recovery (`LetAtlasBackIn.tsx`) detects revoked grants after updates.

### 5.3 Settings Architecture (`desktop/src/renderer/app/settings/**`)

16 top-level tabs across 4 groups (`settings-parts.tsx`), dynamically filtered by Hosted vs. Self-Hosted and Desktop vs. Web vs. macOS:
- **General**:
  - `Account` (`AccountTab.tsx`): Profile, Appearance Theme picker (`System`, `Light` [default], `Dark`, `Obsidian` high-contrast dark — `store/theme.ts`), Open at login, Devices list & remote sign-out, Sign out (flushes active meeting recording up to 2 min and wipes local drafts/glances/logs).
  - `Auto-review` (`ReachTab.tsx`, `AutoReview.tsx`): Manage `Allow automatically` and `Ask first` rules, Auto-review metrics (`AutoReviewNumbers`), per-person text send allowlist (`TextSends`).
  - `What Atlas brings` (`BringingTab.tsx`, `BringingRouting.tsx`): Level, attention routing, learned card preferences.
  - `Voice & keys` (`KeysTab.tsx`, `MicrophoneSettings.tsx`, `SoundsRow.tsx` — *Desktop only*): Rebind Compose & Dictate global chords/mouse buttons (`capture-shortcut.ts`), microphone priority ordering (`MicrophoneOrder`), sound cues toggle, Globe/Fn key macOS fix.
  - `Billing` (`BillingTab.tsx`, `CardSheet.tsx` — *Hosted only*): Stripe portal, plan cancellation/keep.
  - `Invite` (`InviteTab.tsx` — *Hosted only*): Invite link, QR code, email invite.
- **AI & Tools**:
  - `Models` (`ModelsTab.tsx`): 6 sub-tabs — **Language** (primary model, reasoning effort, subscription CLIs with 1-click updates, `SubagentModelSection`, `BackgroundModelSection`, `ModelsLocalServerCard` for local OpenAI-compatible servers), **Audio/Speech** (STT, `ModelsVoiceMemoTtsSection` with free local TTS default, `ModelsAudioUnderstandingSection`), **Image**, **Video**, **Decision**, **Embeddings**.
  - `Search` (`SearchTab.tsx` — *Self-hosted only*): Web search provider keys.
  - `Coding` (`CodingTab.tsx`, `CodingHarnessDrawer.tsx`): Default coding harness selector across **7 agents** (Pi [default], OpenCode/Atlas, Claude Code, Codex, plus open-source ACP catalog presets & custom ACP harness drawer), Local vs. Cloud default run location, per-harness model routing, GitHub repositories.
- **Security**:
  - `Safety & spend` (`SafetyTab.tsx`): Spend limits, safety controls.
  - `Vault` (`VaultTab.tsx`, `VaultLogins.tsx`, `VaultCsvImport.tsx`, `VaultBackupDrawers.tsx`, `VaultKeyCard.tsx`): Encrypted logins, TOTP 2FA generator, CSV password import, encrypted Vault backup/export, OS Keychain / Credential Manager / Secret Service key status, cloud computer `SecretsSection`.
  - `Privacy` (`PrivacyTab.tsx`): Glances toggle, Glances pause & app/host blocklist, link to `What Atlas knows`, `"Forget everything"`.
- **System & Footer**:
  - `This Mac` (`PermissionsTab.tsx`, `MacPermissions.tsx`, `MacAppGrants.tsx`, `FilesReachSection.tsx` — *macOS only*): OS permission status + coach, per-app automation grants, Files folder reach, Mac Route toggle.
  - `Where Atlas runs` (`WhereAtlasRunsTab.tsx` — *Desktop only*): Switch between local computer and remote engine via `atlas connect` code (`ConnectByCode`).
  - `Updates` (`UpdatesTab.tsx` — *Desktop only*): `stable` / `nightly` channel switcher, check/install, release notes viewer.
  - `Tell us` (`TellUsTab.tsx` — *Hosted only*): Feedback submission (also in Help menu).

### 5.4 Web UI, Self-Hosting, Remote Access & Mobile (`desktop/web/**`, `docs/self-hosting.md`)

- **Web App (`desktop/web/`)**: Renders the exact same `<MainWindow />` component with `webBridge()` implementing `AtlasBridge`. Served directly from the engine (`/app`, `/sign-in` via connect code or token, HttpOnly cookie auth).
  - **Works on Web**: Full chat, cards, Docs, Canvases (`/canvases/:id`), Make, Work Areas, Calendar, Rolodex, Routines, Activity, Settings (cloud/account tabs), browser WebSocket **Dictate** (`DictateKey` in composer) & **Talk to Atlas** (`TalkKey` in TopBar via `AudioWorklet` 16 kHz PCM16 -> `/voice/*`), browser Web Notifications (`web/alerts.ts`), and remote control of the user's paired Mac/PC over `/device` while the desktop app runs there.
  - **Unavailable on Web**: Global OS hotkeys, floating Capsule, Meetings capture, Glances, local connectors (iMessage, Apple Mail/Notes, Mac Files, Obsidian), **MCP App views** (`serveApp` throws `APPS_ON_YOUR_COMPUTER`), Canvas PDF export, and Desktop auto-updates.
- **Self-Hosting & Remote Access (`docs/self-hosting.md`)**:
  - 1-line installers for macOS/Linux (`install.sh` — launchd/systemd/AppImage) and Windows (`install.ps1` — Scheduled Tasks, no admin needed), plus official Docker image (`ghcr.io/esoteria-hq/atlas` with `--cap-add=SYS_ADMIN` for Chrome sandbox and smolvm lightweight VM option for Docker-less cloud computer as of 0.1.16).
  - Remote laptop-to-home-server pairing via `install.sh --listen <LAN/Tailscale IP>` + `atlas connect` code; HTTPS reverse-proxy support (Caddy/nginx/Traefik/Tailscale Serve/Cloudflare Tunnel with `ATLAS_PUBLIC_URL`); consistent online backup/migration via `atlas export` / `atlas import`; enterprise proxy support via `NODE_USE_SYSTEM_CA=1`; optional Langfuse trace export (`atlas langfuse set`).
- **Mobile Support**: Responsive layout breakpoints exist (`max-[760px]` slide-over mobile rail drawer, `max-[900px]` single-pane chat/preview toggle with sticky composer), **but there is no native iOS/Android app, no PWA manifest, and no service worker/push support** in `desktop/web/`.

### 5.5 Auto-Updates, Keyboard Shortcuts & Themes

- **Auto-Updates (`main/updater.ts`, `update-driver.ts`, `update-while-away.ts`, `update-quit.ts`, `self-hosting/engine-update.ts`)**:
  - Transactional state machine (`idle` -> `checking` -> `downloading` -> `ready` -> `waiting` -> `verifying` -> `installing`), supporting **`stable` and `nightly` channels**, differential/delta downloads, cryptographic/signed feeds (`linux-update-keys.pem`), minimum-version & max-build-age (`MAX_BUILD_AGE_DAYS`) checks, macOS `/Applications` move guard, busy-work protection (waits up to 120s for Dictate/Compose/Meeting/Device work, or explicit `"Stop and update"`), crash-recovery rollback guard (`couldNotStart` prevents auto-reinstalling a broken version), verified relaunch receipt, idle/quit background install, and **automatic lockstep self-hosted engine update** after app update.
- **Keyboard Shortcuts (`main/app-menu.ts`, `Shell.tsx`, `nav.ts`, `card-frame.tsx`, `QuestionCard.tsx`, `Composer.tsx`)**:
  - **Global (OS-wide via native helper)**: Compose (`⌥Space` Mac / `Alt+Shift+Space` Win, customizable to any chord or mouse button 2–7), Dictate (`fn` Mac / `Right Ctrl` Win, customizable), Screen Control Emergency Abort (`⌘⇧Esc` Mac/Linux / `Ctrl+Alt+Esc` Win).
  - **In-Window**: `⌘K`/`Ctrl+K` (Search/Command Palette), `⌘,` (Settings), `⌘1`–`⌘0` (fixed Go page shortcuts), `⌥⌘I`/`Ctrl+Alt+I` (Activity/Trail), `⌘[` / `⌘]` + trackpad horizontal swipe (Back/Forward), `Ctrl+⌘S` (Toggle Sidebar), `⌘Z` / `⇧⌘Z` (dynamic app-level Undo/Redo), `⌘Enter`/`Ctrl+Enter` (approve/trigger lit card's main key), `A`–`Z` letter keys (pick QuestionCard option), `Esc` (stop active chat run when box empty, close modals/drawers, or navigate up breadcrumb), `Home`/`End`/`PageUp`/`PageDown` (scroll chat), `ArrowUp`/`ArrowDown` (roving list navigation), `Ctrl+Shift+Space` (Web `TalkKey`).
  - *Note*: macOS gets a full native menu bar + dynamic Dock menu/badge; Windows outside developer mode gets a minimal `WINDOWS_MENU` (Zoom/Edit/Window only — missing Go/Settings/Back menu accelerators); Linux sets `Menu.setApplicationMenu(null)` (relying on renderer key listeners).
- **Themes (`store/theme.ts`)**: 4 choices — `Light` (default), `Dark`, `Obsidian` (deep dark variant via `data-theme-variant="obsidian"`), and `System` (watches `prefers-color-scheme: dark`). Automatically propagated into sealed Canvas iframes (`useCanvasTheme()`), persisted across sign-out (`holdTheme`).
