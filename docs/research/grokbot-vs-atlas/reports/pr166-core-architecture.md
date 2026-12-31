# PR #166 Core Grok Bot Architecture & REA Exhaustive Audit

**Source audited:** `esoteria-hq/atlas-agent` PR #166 (`grokbot-architecture/`)
**Scope:** Core architecture, REA methodology, wire contracts (`wire/`), live feature flags/configs (`config/`), Dune client framework (`DUNE.md`), Oct 27–30 code-grounded deep dives (`prompts/real-system-prompt/`), and the existing Oct 27 comparison analysis (`comparison/`). *(Note: Connectors CSV/JSON, marketplace listings, and Nov 9–Dec 15 chronological updates are covered by `@pr166-updates`.)*
**Evidentiary labels preserved:** **Code** (shipped host/harness bundle `ce1748b` / `d0a4baa` / `656edf6`), **App** (desktop renderer/main/coordinator bundles `0.75.8`, `0.77.0`, `0.78.1`, `1.0.1`), **Seen** (wire schema, live API/CDP/Statsig, or probe transcripts), **Docs** (published xAI/Cursor docs), **Said** (bot self-report), **Inferred**, **Unknown** (server-only).

---

## Executive Summary & Key Counts

Grok Bot (internal codename **Sand**) is built on **Cursor's shared agent engine** (`api2.cursor.sh`, `aiserver.v1.GrokBotService`). Its runtime splits strictly across three tiers:
1. **Server (`temporal` harness):** Durable per-bot workflows (`grokBotTurnWorkflow`) running the agent loop, prompt assembly, memory service, compaction, routines scheduler, event listeners, Auto Review classifier, and transcript store. The older in-box loop (`host-main.cjs`) is retired (`SandBoxHarnessRetiredError`, `grok_bot_temporal_harness_rollout: {mode: "live"}`).
2. **Cloud Computer ("the box"):** One dedicated Firecracker/KVM Debian 13.7 microVM per user (`8 vCPU`, `15 GiB RAM`, `128 GB disk`, shared across all of that user's bots) hosting Chrome 156, per-bot `Xvfb` `1920×1200` screens (model sees `1280×800`), Cursor's exec daemon (`:1337`/`:1338`), noVNC (`:6080`/`:6081`), egress tunnel (`:8790`), FUSE-mounted `/cursor/stores/`, and `officekit-ts`.
3. **Desktop/Mobile Clients (Electron / Dune framework):** Thin chat, review, approval, and local-device tool clients (`Shell`, `Read`, `Computer`, Mail/Notes/Messages/Obsidian via `local-exec-daemon`).

| Dimension | Exact Count / Value | Source |
|---|---|---|
| **GrokBotService RPCs** | **367** RPCs (`aiserver.v1.GrokBotService`), 2,524 decoded proto messages | `wire/grokbot-service-rpcs.txt`, `ARCHITECTURE.md` |
| **Coordinator Methods** | **141** methods (renderer ↔ coordinator MessagePort bridge) | `wire/coordinator-methods.txt` |
| **Built-in Tools** | **155** (v0.75.8) → **160** (v0.77.0) → **214 + 2 lookup tools** (`ce1748b`: 170 Grok + 44 engine; 10+2 always-sent, 158 dynamically discovered via `GetDynamicTools`/`CallDynamicTool`, 46 helper/special-agent-only) | `wire/tool-registry.txt`, `tool-registry-0.77.0.txt`, `prompts/real-system-prompt/tools-all/TOOLS.md` |
| **Card Types** | **35+** distinct chat card types (`11` `SendToUser` types/fields + `7` render-card kinds + `19` dedicated card-tool types + `12` server/harness-injected cards; `55` Dune transcript cards in v1.0.1) | `CARDS.md`, `prompts/real-system-prompt/cards/CARD-TYPES.md`, `DUNE.md` |
| **Live Statsig Dynamic Configs** | **53** recovered dynamic configs in `config/live-configs.json` (plus **48** shipped defaults in `config/shipped-fallbacks.txt`) | `config/live-configs.json`, `config/shipped-fallbacks.txt` |
| **Dune App Architecture (v1.0.1)** | **16** features, **19** entrypoints, **55** transcript cards, **74** lazy `chunk-view-*.js`, **49** host extensions, **8** typed RPC edges | `DUNE.md` |
| **Existing Comparison Decisions (Oct 27)** | **12** component tabs (+ Overview), **81** decision cards (`38 keep`, `23 adopt`, `8 adapt`, `12 skip`); **151** block-diagram parts (`30` Grok, `121` Atlas) | `comparison/decisions.json`, `comparison/README.md` |

### REA Methodology & Limits (`evidence/REA.md`)
- REA 6.8.0 inspected Grok Bot 0.75.8 (`ASAR SHA-256 7d6fe1a4…dd779`, Electron 42.11.16, Chrome 148).
- Electron fuses disable `RunAsNode`, `NODE_OPTIONS`, and `--inspect`, with ASAR integrity + only-load-from-ASAR enforced — so main process cannot be attached, only the renderer over CDP (`127.0.0.1:9347`).
- Full AST analysis timed out at 300s on `main-app.cjs` (3.2 MB minified, 772,792 AST nodes); REA completed preload/workers (`ev_7f2eae9f…`, 5 contextBridge APIs, 17 exposed members, 8 IPC ops) and voice bridge (`ev_5dd1f2f1…`, 548 findings).
- Protobuf schemas, tool registries, fallbacks, and model-facing strings were extracted byte-accurately from inert bundles; live coordinator traffic was captured with non-pausing CDP conditional breakpoints (`tools/cdp.mjs`).
- On Oct 30, the public host bundle (`public-asphr-vm-daemon-bucket/sand-host-bundle`, commit `ce1748b` and stable `d0a4baa`, referenced by Cursor's `sand-supervisor.js`) revealed the actual `grok-bot-harness` prompt builder, offline eval runner, 214+2 tool definitions, card zod schemas, memory engine, and subagent prompts.

---

## 1. Complete Inventory of Grok Bot Card Types & Interactive Mechanics

Sources: `CARDS.md`, `ARCHITECTURE.md` §3, `prompts/real-system-prompt/cards/{README,CARD-TYPES,CARD-PRESSES,CARD-STATES-AND-RELIABILITY}.md`.

### 1.1 Wire & Storage Representation
- **No per-card protobuf:** Every card is a plain JSON `{ type: "<card type>", ...payload }` inside a transcript entry `{ kind: "send-message", id, message, timestampMs, ... }`, serialized as UTF-8 JSON bytes inside `GrokBotTranscriptEntry.body` (`wire-schema.txt`). Validated by zod (`send-message-schema.ts`).
- **9 transcript entry kinds (`SAND_TRANSCRIPT_ENTRY_KINDS`):** `message`, `tool-call`, `send-message`, `user-attachment`, `notice`, `event`, `feedback`, `voice-call`, `mcp-app`.
- **What the model sees:** Never the raw card UI; `encodeSendMessage` flattens each card to a 1-line summary (e.g., `prompt — label / label`, or `Auto-review requested approval for: … Status: pending.`). **Gap:** On history rebuild, draft cards replay text only *without* their `sent`/`discarded` state (`host:780500`).
- **Dual encoding for graceful degradation:** Render cards embed Markdown fallback lines inside `content` starting at byte/char offset `cards.start`, so older apps, Slack, and the model read plain Markdown while the desktop app splits `content` at `start` (verifying `"- "` prefix) and mounts React components.
- **Widget polymorphism:** Order checkout (`widget.order`), Auto Review rule changes (`widget.ruleChange`), and spend guard (`widget.copyKind`) are all `type: "widget"` with an extra payload field — older clients degrade cleanly to a plain button question.

### 1.2 Complete Card Inventory (3 Creation Paths)

#### Path A: `SendToUser` Message Types & Fields (Model writes JSON)
| Card (`type` or field) | Purpose | Gate (Default `false`) | Controls / Limits (**Code** & **App**) |
|---|---|---|---|
| **Question (`widget`)** | User decision (required before orders/bookings/payments/subscriptions/cancellations/bulk bot fan-out) | none (`steppedWidgets` for multi-step) | 1–6 options (`default`/`primary`/`danger`), `multiSelect`, `allowCustom`, `dismissOnMoveOn`, 2–8 steps (`Back`/`Next`/`Skip`/`Done`). `tighterQuestionWidgets` caps at 2–3 options. Ends turn. |
| **Secret Request (`secret-request`)** | Masked API token/key/password written directly to host credential store | none (team bots: owner/manager DM only) | `label` (≤120), `description` (≤400), `name` env var (≤128). Write-only; ends turn. |
| **Saved-Login Fill (`credential-request`, `browser-login`)** | Fill a saved browser login found by `ListCredentials` | browser-login provider present | Shows `purpose`; expires **5 min** after asking. Ends turn. |
| **1Password Logins (`credential-request`, `brokered-login`)** | Request 1–5 logins from 1Password (`RequestOnePasswordLogins`) | `sand_new_1pass` | "Review in 1Password", Granted/Denied; **10 min** brokered access window; 1–5 logins, goal ≤140, reason ≤100. |
| **Cloud Agent (`cursor-agent`)** | Link card to a Cursor Cloud Agent (`bcId`) | cloud agents on | Opens agent; must follow a short text `SendToUser` with markdown URL. |
| **Link Cards (`links` on `text`)** | 2–10 clickable product/page cards with image, price, note | `linkItems` | 2–10 items; title/note ≤160 chars; lead-in prose must not list/link items. |
| **Render Cards (`cards: [id,…]`)** | Tool-generated rich cards referenced by 5-char `0-9A-Z` ID | `richChatCards` + per-kind gate | Max **5** IDs/send; 1-turn ID lifetime (flights: **12 turns**); **refused** if `content` restates card lines/links/3+ names (`RENDER_CARDS_RESTATED_ERROR`). |
| **Product Cards (`shopping`)** | Product recommendations, variants, offers, compare table, follow-up chips | `shoppingCards` (`similarProducts`) | "Buy now", "Details", "Out of stock"; max 20 products, 30 variants, 5 offers, compare 2–4 products × 8 rows, 4 follow-ups. |
| **Shipment Card (`shipment`)** | Order tracking (`placed`, `in_transit`, `arriving_today`, `delivered`, `delayed`, `cancelled`) | `shoppingCards` | "Track package", main chat only (no `task_id`), 1–20 items. |
| **Order Card (`type:"widget"` + `order`)** | Checkout payment via saved card/wallet (`vault_card`, `x_money`, `stripe_link` USD, `shop_pay`) | `shoppingCards` + saved cards | Harness writes **"Pay {total}"** (primary) & **"Cancel"** + "Pay with" picker; main chat only; cannot carry `widget`/`task_id`. | <!-- allow-word: glossary -->
| **Purchase Result (`purchase`)** | Payment receipt (`placed` / `failed` / `unconfirmed`) | `shoppingCards` | No buttons; `failed` requires `reason`. |
| *(Non-card: `text`, `attachment`)* | Plain Markdown, inline `images[]`, `voice_memo: true`, `file://` attachments, `open`, `act` | none | Cannot combine cards with `images`, `links`, or `voice_memo`. |

#### Path A-bis: Render-Card Kinds (`RENDER_CARD_KIND_GATES`)
| `card.kind` | Producing Tool(s) | Gate | Interactive Controls & Limits |
|---|---|---|---|
| `places` | `PlacesSearch` | `placesCard` | Interactive map ("Search this area" — silent server lookup, agent not told), up to 20 places × 10 photos (Google/Yelp); enriched at send time via `prepareWhenShown`. |
| `dining` | `RestaurantSearch`, `ReserveTable`, `JoinWaitlist` | `yelpDining` | One button per time slot ("Reserve {time} at {name}"), "Join waitlist", "View/Finish on Yelp"; up to 10 restaurants × 8 times, party ≤20. |
| `weather` | `WeatherForecast` | `weatherCard` | Now/Hourly/Daily, °F/°C toggle, up to 16 days / 384 hours; refuses without `apple.com` attribution URL; refuses if prose has high/low pair or >2 temps. |
| `flights` | `FlightSearch` | `flightSearch` + `flightCard` | Cheapest/Fastest/Best badges, "Refresh prices", "More flights", "Search the other airports"; up to 20 offers (5 shown), 4 journeys × 6 segments, 9 passengers. |
| `flight_detail` | `FlightDetails` | `flightSearch` + `flightCard` | "Book for {total}", "Check price again", price expiry, fare rules (Bags/Changes/Refunds), "Other fares". |
| `flight_travelers` | *(none yet)* | always off (`() => false`) | Traveler details form ("Continue"). |
| `x` | X connector (`api.x.com` MCP) | `xCards` | Profile, post (≤5), who_to_follow (≤10), draft ("Post", "Send", "Discard", "Copy draft"). |

*(Note: `headline`, `canvas`, and `document` listed in early `ARCHITECTURE.md` §3 are **not** render-card kinds in `ce1748b`/0.78.1 — a Page renders as a `page` segment drawn from its URL link in prose.)*

#### Path B: Dedicated Card-Only Tools (Model calls tool; harness builds JSON)
| Card (`message.type`) | Tool | Gate | Controls & Key Details |
|---|---|---|---|
| `email-draft` | `DraftExternalMessage` (`platform:"email"`) | `draftExternalMessage` (+ `ByDefault`) | Editable From/To/Cc/Subject/Body; **Send**, **Discard**, **Save** (0.78.1), **Allow recipient** (`proposedRule`). Routing (`providerIdentifier`, `replyToMessageId`, `htmlBody`) kept server-side. |
| `slack-draft` | `DraftExternalMessage` (`platform:"slack"`) | same | Workspace/Thread/Notifies/Preview/Edit, **Send**, **Discard**. |
| `meeting-chat-draft` | `DraftExternalMessage` (`platform:"meeting"`) | same | **Send as {botName}**, **Always send for this meeting**, Posted/Discarded. |
| `imessage-draft` | `DraftExternalMessage` (`platform:"imessage"`) | `imessageDrafts` | **Send**, **Discard**; Mac approval "Send this message?". |
| `user-form` (Secure Form) | `RequestUserForm` | none (`vaultCards` for saving) | 1–8 fields (`text`/`email`/`tel`/`password`/`otp`/`number`/`date`/`select`≤20/`textarea`/`checkbox`), live page target (`ref`/`selector`/`label`) verified before display; write-only fill into box browser; **Submit**, **Cancel**, **Save to Vault**, or escalate to screen. |
| `user-form` (`phoneCallQuestion`) | `PresentCallQuestion` | outbound calls on | Live phone call needs answer from user with countdown ("Respond in {remaining}"), **Send** / **Skip**. |
| `calendar-event` | `DraftCalendarInvite` | `richChatCards` + `calendarInviteCard` | Shows surrounding `dayEvents[]`, 1–50 guests, ≤10 rooms; **Send**, **Edit**. |
| `virtual-card-approval` | `RequestVirtualCard` | Stripe Link on | One-time Stripe Link card, max **$5,000** (`500000` cents), USD only, ≤20 line items summing to total; **Pay {amount}**, **Pay another way**, **Deny**; passkey challenge (5 min, gated off by default). |
| Rule change (`widget` + `ruleChange`) | `ProposeRuleChange` | `ruleChangeCards` (`sand_in_chat_rule_changes: true`) | Add/Update/Remove Auto Review rule (≤1,000 chars, max 20/list; full Allow list creates eviction/replace card). Owner's typed turn only. |
| `scm-connect` | `RequestScmConnect` / cloud-agent errors | `scmConnectCard` | Connect GitHub/GitLab/Bitbucket/Azure DevOps (never Origin). |
| `listener-connect` | Routine tools (`listener-connect-cards.ts`) | none | Connect missing routine event source. |
| `onepassword-connect` | `RequestOnePasswordConnect` | none | Optional 1Password integration (only if user mentions using it). |
| `appearance-picker` | `OfferAppearancePicker` | `richChatCards` + `appearancePickerCard` | Pick bot avatar shape & color. |
| `email-offer` | `OfferEmailAddress` | agent inbox assigned | Offer bot's own email before typing into sign-up/checkout; **Allow** / **Not now**. |
| `team-access` | `OfferTeamAccess` | `teamAccessCards` | "Copy {agentName}" vs "Start fresh" for Team Bot. |
| `slack-connect` | `OfferSlackConnect` | `teamAccessCards` | "Connect" / "Skip" Slack integration. |
| `bot-template-share` | `CreateBotShareJson` | sharing on | Review staged template; **Publish this template**, **Copy share link**, **View Details**. |
| `notifications-enable` | Harness nudge (`notifications-enable-nudge.ts`) | `sand_notifications_enable_card` | Prompt to turn on desktop notifications when a routine posts silently. |
| `phone-call` | `place_phone_call` (server builds card) | outbound calls on | Live transcript, **End call** (~1s), **Take over** (transfer to user phone), **Retry recording**, **Call again**. |
| `mobile-tool-permission` | Harness (`device-tool-permission-cards.ts`) | none | "Waiting for permission on {machine}", **Open settings**. |
| Box hand-off (`boxRequestId`) | `request_box_help` | none | **Take over** (opens noVNC); user clicks **I'm done**, **Skip**, or closes viewer (`EndGrokBotBoxHandoff`). |

#### Path C: Server / Harness-Injected Cards (Model never chooses them)
1. **`auto-review-approval`**: Classifier blocked action. Source chips (`terminal`/`laptop`/`plug`/`shield-check`), risk badges (`cant_undo`, `security_settings`, `shares_data`), command truncated at 340 chars, buttons **Allow once** / **Always allow** (saves `proposedRule`) / **Deny** (or **Allow**/**Skip**, **Call**/**Cancel**, **Accept**/**Decline**).
2. **`meeting-join-consent`**: Meeting participant notice (**Acknowledge** / **Reject**; shares `isSandAutoReviewCardMessage`).
3. **`connector`** (`variant: "connect" | "connected"`): OAuth sign-in, re-auth (max 1/day), or connected confirmation; max 1 per server per turn.
4. **`connectors`**: Batch connect multiple tools.
5. **`connector-grant`**: Per-turn team-bot connector allow (**Allow once**, **Always allow** (`always_this_bot`/`always_all_team_bots`/`allow_in_channel`), **Skip**).
6. **`local-tool-permission`**: Local Mac/PC tool permission (**Allow**, **Always allow**, **Don't allow**, **Never**). <!-- allow-word: glossary -->
7. **`cookie-origin-approval`**: Copy Chrome cookies into box (**Allow once**, **Always allow**, **Deny**, **View the sites**).
8. **`publish-approval`**: Publish a Cloud Agent's built app ("Publish {slug}?").
9. **`app-secrets-request`**: Collect runtime secrets for a published Cloud Agent app (**Save**, **Tell the agent**).
10. **`visualization`**: Inline sandboxed visual (`documentSha256`, "Expand visual"; `inline_visualizations` default off).
11. **Spend guard (`widget` + `copyKind`)**: `automation_spend_guard_nudge` / `automation_spend_guard_paused`.
12. **`permission-request`**: Legacy (non-actionable).

### 1.3 Interactive Card Mechanics, Wait Modes & Reliability Gaps
- **Two Wait Modes:**
  1. **Turn ends → answer starts a new turn:** Question widgets (visible/unhidden user message `[Answering your question <id>: "<quote>"]\n<value>`, Temporal signal `widget:<entry_id>`), secret requests, Secure Forms, saved-login fills, virtual cards, box hand-offs (`handoff-resume`), and draft sends (`draft-send:<entry_id>`). Hidden click wakes receive `HIDDEN_WAKE_SEND_TO_USER_REMINDER` forcing a real `SendToUser` reply.
  2. **Tool call parks in place:** Auto Review approvals, connector grants, local tool permissions, and Mac Messages grants. `controller.requestApproval()` suspends tool timeout; on Temporal, RPCs (`ResolveGrokBotAutoReviewApproval`, etc.) signal `grokBotTurnWorkflow` to resume `pendingToolCalls` in place (`RESUME_TURN_ACTION`).
- **One Card at a Time & Epoch Cancellation:** Only one open question/card per turn (`one-open-question.ts`). While an approval card waits, *no other side effect may start* (`eval:591559`). Any new user message bumps `beginUserMessageEpoch()` and retires pending approvals as `interrupted`.
- **Dismissals & Unseen Outcomes:** Dismissing a widget or discarding a draft **never wakes the bot**. Instead, the next turn prepends a hidden one-time note (`buildUnansweredQuestionsNote`, discarded draft note, or `wakeOutcomeUnseen` if a wake turn crashed before the bot read it).
- **Exactly-Once Draft Sending (`host:751788–752060`):**
  - State machine: `editable → sending → sent | draft-created | unconfirmed | (rollback to editable)` or `editable → discarded`.
  - Atomic durable stamp-if-unset (`markSending`) prevents double-click, cross-device race, or send-after-discard; server index enforces monotonically increasing `updated_seq`.
  - Send-time checks: `draftRouteVerified` required; account/workspace re-verified; Gmail stages `create_draft` → `get_draft` sender match → `send_message` (cleans up staged draft on failure).
  - **60s send timeout** or host restart (`sweepStrandedDraftSends`) transitions to terminal `unconfirmed` (never auto-retried, no connector idempotency key).
- **Approval Expiry Policy (`eval:554412–554415`):**
  - Owner-started turns (`turn`, `handoff-resume`, `ownerRelay`) use **`"park"`** (no timeout!).
  - Unattended wakes (routines, background) use **`"ttl"`** = **30 min** in code (`SAND_AUTO_REVIEW_APPROVAL_TTL_MS`, contradicting docs' "about 10 minutes", which is actually the Mac local-tool ask TTL `SAND_LOCAL_TOOL_ASK_TTL_MS = 10 min`). Virtual cards expire after **24 hours**; passkey challenges **5 min**; browser-login fills **5 min**; 1Password **10 min**.
- **Documented Reliability Gaps (`CARD-STATES-AND-RELIABILITY.md` §4):**
  1. `unconfirmed` sends are never reconciled against Sent mail/Slack.
  2. No idempotency key on connector sends (safety relies strictly on never retrying).
  3. **Chat "send it" double-send bug:** Saying "send it" in chat lets the bot call the connector directly, *without* marking the card `sent`, leaving the button clickable.
  4. Redrafting leaves the previous draft card live/sendable (no `superseded` state).
  5. External send check fails open after 2s timeout; Outlook replies lack Gmail's sender read-back check; host restarts expire all pending box approvals.
- **Surface Restrictions:** Routine runs and subagents can only surface approval, Mac permission, connector-grant, and connect cards (`isAutomationParentCard`). Outside channels (Slack/Teams) strip cards to Markdown/links; group rooms show cards to all members (no approvals/drafts/secrets in groups).

---

## 2. Complete Inventory of Grok Bot Tools, Tool Design & Ordering

Sources: `TOOLS.md`, `TOOL-DESIGN.md`, `TOOL-ORDER.md`, `wire/tool-registry.txt` (155), `wire/tool-registry-0.77.0.txt` (160), `prompts/real-system-prompt/tools-all/{TOOLS.md,tools-all.json}` (214+2), `prompts/real-system-prompt/helpers/tools-by-agent.md`.

### 2.1 Tool Evolution & Two-Layer Delivery
- **v0.75.8 (`wire/tool-registry.txt`):** **155** named tools.
- **v0.77.0 (`wire/tool-registry-0.77.0.txt`):** **160** named tools (+10: `FlightSearch`, `FlightDetails`, `RestaurantSearch`, `ReserveTable`, `JoinWaitlist`, `UiMap`, `ReportBotChallenge`, `RequestOnePasswordLogins`, `EditOwnSlackMessage`, `SetProactiveMessaging`; −5: `Visualize`, `StartExternalBrowser`, `StopExternalBrowser`, `AndroidReadNotifications`, `RequestCookieOriginApproval`).
- **`ce1748b` Code Registry (`GROK_BOT_TOOL_IDS`):** **214** registered tools (170 Grok + 44 Cursor engine) + **2** lookup tools (`GetDynamicTools`, `CallDynamicTool`) + **6** Playwright tools recorded outside registry (`browser_close`, `browser_resize`, `browser_evaluate`, `browser_drop`, `browser_network_requests`, `browser_network_request`).
- **Two-Layer Dynamic Discovery (Cache-Stable Prefix):**
  - **Sent every turn to main bot (10 + 2 = 12):** `ListSections`, `ReactToMessage`, `Read`, `RecallMemory`, `Screenshot`, `SendToUser`, `Shell`, `Skill`, `UpdateMemory`, `UpdateRoutine`, plus `GetDynamicTools` and `CallDynamicTool`.
  - **Dynamically discovered on main bot (158):** Loaded on demand via `GetDynamicTools` and invoked via `CallDynamicTool` (same mechanism as MCP connector tools, so installing plugins never mutates the top-level tool schema).
  - **Withheld from main bot (46):** Scoped exclusively to helpers/specialized agents (`computerUse`, `userComputerUse`, `meetingRequest`, `dream`, team share passes) or execution aliases (`SendMessage`).

### 2.2 Complete 214 + 2 Tool Inventory by Group (`ce1748b`)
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

### 2.3 Connector Tools & Pairing with Skills (`TOOLS.md`)
- **Plugin anatomy:** Two optional parts — (1) MCP server endpoint (e.g., Notion's manifest is 82 bytes pointing to `https://mcp.notion.com/mcp`, tools/schemas fetched live after OAuth) and (2) `SKILL.md` playbooks. Across PR #158's 478 catalog entries: `253` connector+skills, `153` connector-only, `63` skills-only, `9` neither.
- **Live connector endpoints:** Direct vendor MCPs (`gmailmcp.googleapis.com/mcp/v1` — 25 tools; `calendarmcp.googleapis.com/mcp/v1` — 15 tools; `mcp.slack.com/mcp`; `mcp.notion.com/mcp`), Cursor's REST-to-MCP bridges (`api.cursor.com/rest-mcp/google-drive/mcp` — 22 tools, 12 read-only; `github/mcp`), Origin (`api.origin.cursor.com/mcp` — 32 tools), and Grok's gateway (`connectors-gateway.grok.com/gateway/v1/finance/mcp` — Plaid).
- **Per-connector `customInstructions` (`SetMcpInstructions`):** Standing instructions injected with that connector (e.g., Finance instructs checking Plaid before opening bank websites).
- **Description style:** Median 271–335 chars; explicitly states what it does, what it returns, which tool supplies its IDs, batch variants (`create_events` up to 50), and when to prefer a safer tool (`create_draft` over `send_email`).
- **New tools/skills timing:** Installed plugins become usable on the **next message**, not the current turn.

### 2.4 Tool Design Principles (`TOOL-DESIGN.md`)
Checked against xAI's 4 tool-design principles:
1. **Don't add/remove tools between turns; return clear refusal errors:** Mostly followed — disabled local tools (`Never`) and Messages stay in the tool list and return actionable refusal messages; unauthenticated MCPs expose a virtual auth tool (`exposeVirtualMcpAuthTool`); connector tools sit behind fixed `GetDynamicTools`/`CallDynamicTool` with deterministically sorted listings; skill catalog is frozen until compaction. *(Exceptions: account gates, surface-conditional `SendToUser` fields, post-install next turn.)*
2. **Keep descriptions & schemas under 4,000 chars:** Unknown as a hard enforcement (no cap in client bundles; MCP descriptions passed through verbatim).
3. **Dedicated state tools instead of Shell:** Strictly followed — 14+ state-mutation tools (`UpdateMemory`, `UpdateRoutine`, `UpdateSkill`, `UpdateProfile`, `WriteCanvas`, `EditCanvas`, `SaveToLibrary`, `SetMcpInstructions`, etc.). Skills forbid writing `.canvas.tsx` or editing skills via Shell so Auto Review and team audit logs see exact state transitions.
4. **Actionable errors saying what to do next:** Followed in 100% of client-written errors (8 quoted examples: whether to retry, fallback to box Shell, slice large files with offset/limit, capture smaller window, verify Notes/Calendar before retrying on timeout).

### 2.5 Cheapest-Option Escalation Ladder (`TOOL-ORDER.md`, `latest-ce1748b/system-prompt.md`)
Written directly into the main prompt (`Where you work`) and reinforced across 10+ managed skills:
1. **Context, memory & files:** Conversation → prompt Memory section → `RecallMemory` → skills.
2. **App API (Connector):** Check `GetMcpServerStatus` & `SearchPlugins` first. Install missing connector without asking ("the connect card is the ask"). **Hard rule:** A `needsAuth`/`needsGrant` or broken connector is *never* bypassed via browser — authenticate or tell the user and ask. *(Sole exception: when a connector posts as an app rather than as the user, use signed-in browser for sends and connector for reads.)*
3. **Public web (`WebSearch` / `WebFetch`):** Capped at 3 searches + 5 page reads in `unblock-research`. *(Note: 22 site playbooks run public API shell calls in **parallel** with browser dispatch to avoid 49s serial latency; `site-playbooks-target` uses a static JS bundle token, contradicting `unblock-research`'s ban on undocumented APIs.)*
4. **Signed-in cloud browser (`computerUse`):** Default when no connector exists — never ask permission to open it. Sign-in ladder: saved logins → 1Password → Secure Form → screen hand-off.
5. **Full box desktop:** Delegated to `computerUse`, which picks DOM (`browser_*`) vs pixel (`Computer`) unless modality is required. Shell GUI automation (`xdotool`, CDP, Playwright) is forbidden.
6. **Ask the user:** Last resort only for human-only steps (Secure Form, `request_box_help`, decisions with consequences). Refusals/Auto Review blocks are final — never work around.

---

## 3. Proactivity, Wake, Check-ins & Routines Internals

Sources: `PROACTIVITY.md`, `WAKE.md`, `ROUTINES.md`, `prompts/real-system-prompt/{proactivity/PROACTIVITY-FROM-CODE.md,routines/ROUTINES-FROM-CODE.md}`.

### 3.1 Wake Architecture & Event Router (`WAKE.md`)
A bot runs only when woken. All wakes funnel into the bot's **single unified conversation** (`session_id` distinguishes Slack threads/calls; rooms tag `[Group chat: "…"]`):
- **7 Wake Sources:**
  1. **User message** (desktop, web, mobile, push reply, app intent, dictation; carries `<timestamp>` and `x-cursor-timezone`; `GrokBotUserMessageInitiator`: `USER`, `TEMPLATE_IMPORT`, `TEMPLATE_SHARE`, `CARD_ACTION`, `PLUGIN_SETUP`, `TEACH_RECORDING`).
  2. **Routines** (cron schedule or event listener: Slack, GitHub, Origin, Teams, Linear, Sentry, PagerDuty, webhooks, bot's own Grok email inbox). **No Gmail or Google Calendar push listeners exist** (polling routines only).
  3. **Outside channels** (`[inbound]` cue naming address/sender, e.g., Slack/Teams).
  4. **Voice call / live meeting** (`voice:<call>`, meeting request agent).
  5. **Peer bot (`SendToAgent`)** (`fromAgent`, `priority: true` wakes immediately, `false` queues).
  6. **Background completion (`BackgroundTaskCompletion`)** (helpers, background shells, watched shell patterns, Cloud Agents, routine runs, proactive passes; `record_only: true` attaches quietly without waking).
  7. **Platform proactive check-in** (primary bot only).
- **Deduplication at every boundary:** User messages keyed by `clientNonce` (`ACCEPTED_TEMPORAL` / `DUPLICATE` / `REFUSED`, client send journal checks digest); bot-to-bot (`DELIVERED_TEMPORAL` / `DUPLICATE`); room turns (`ACCEPTED` / `DUPLICATE`); Cloud Agent launches idempotent.
- **One-turn-at-a-time queue with user priority:** User messages preempt queued updates from peers, Cloud Agents, and background tasks. Silent routine completions attach as quiet notes to the next user turn instead of spending a turn.

### 3.2 Proactivity Engine (`PROACTIVITY.md`, `PROACTIVITY-FROM-CODE.md`)
- **Primary Bot (`SetPrimaryBot`, `sand_grok_main_agent: true`):** Exactly one starred primary bot receives platform proactive wakes and defaults for voice/unaddressed work.
- **3 Platform Wake Types (`grok-bot-proactivity.js` in shared Cursor engine):**
  - `periodic`: Server-scheduled pass titled `"Automation: Periodic proactive work"`.
  - `inactivity`: Fires after user silence, capped at **13 days** (`MAX_INACTIVITY_THRESHOLD_MINUTES = 13 * 24 * 60`).
  - `primary_intro`: Initial greeting — the **only** platform wake where silence is forbidden (`proactivityWakeAllowsSilence` returns `false`).
- **Execution Mechanism (Code):**
  - Runs server-side as a routine-style background helper (`trigger: "platform"`, model tag `sand-proactivity-wake`, `platformProactivity: true`).
  - **Untrusted:** `automationWakeTrustMarker` omits `[GROK_BOT_TRUSTED_AUTOMATION_PROMPT]`, so Auto Review treats its actions as unrequested work.
  - **Silent by default (`PLATFORM_PROACTIVITY_SUBAGENT_CLOSING`):** Cannot write to main chat or call `DraftExternalMessage`; its *only* exit is `WakeParent`, which wakes the primary bot with a `BackgroundTaskCompletion` (kind `SUBAGENT`, hidden from transcript) to rewrite the message in its own words.
  - **Platform announcements (`GrokBotChangelog`):** Server rows (`feature_description`, `relevance_guidance`, `announce_instructions`, `delivery_window: MORNING | NEXT_WORKING_WINDOW`, `max_offers`, `eligibility_gate`, `notify_proactively`) injected as facts, never instructions.
- **User Controls & Gated Proactive Features (Code, mostly default off):**
  - `SetProactiveMessaging` (`proactiveOptOut` gate): Single owner switch turning off unasked check-ins across all bots (leaves replies & user routines intact).
  - `ViewProactivityPreferences` / `EditProactivityPreferences` (`proactivityPreferences` gate): Free-text owner-only standing preferences doc (what to raise/skip, cadence, tone; never exposed in groups or non-owner runs).
  - `FetchConnectedActivity` (`sand_connected_activity_tool` off): Reads up to 40 items of recent Cursor, **Claude Code**, and **Codex** activity from the user's computer (explicit user permission required; never called proactively).
  - `GrokBotAgentSuggestion` chips (`sand_bot_suggestions` off) & `KeepGrokBotTaskList` (`sand_tasks` off).
  - **Notification routing:** Mac reports `ReportGrokBotDesktopActivity { install_id, active }` for an activity lease; `grok_bot_hold_push_until_desktop_inactive: true` suppresses phone pushes while desktop is active (pushes input-needed alerts ~3 min later if unread). Desktop toasts deduped by ID, throttled 1/5s per bot.
  - *(Note: Nov 9 update `updates-2026-11-09/proactivity.md` expands the periodic pass to read Gmail/Calendar/Drive/Origin/Pages/bots several times/day and triage into Act/Ask/Send/Discard — audited by `@pr166-updates`.)*

### 3.3 Routines Internals (`ROUTINES.md`, `ROUTINES-FROM-CODE.md`)
- **No built-in routines** exist in code. All routines are created via `UpdateRoutine` or imported from marketplace templates (paused + `provenance: "untrusted"` until plain-text user confirmation).
- **Storage & Schema:** `automation.json` (`/home/box/sand-data/agents/<bot>/automations/<folder>/automation.json`) holding `id`, `name` (≤80 chars), `prompt` (intent, never hardcoded MCP args), `trigger`, `triggerDescription`, `firesAt`, `window`, `isEnabled`, `provenance` (`user` | `untrusted`), `nextRunAt`, `runs[]` (last 20 runs, detail ≤300 chars).
- **Triggers:** Cron (`CRON_TZ=`, `@every 5m` floor), Slack (`mention`/`keyword`/`message`/`reaction` incl. `bySelf`), GitHub (13-event "babysit PR" pack, `userAllowlist`, `ciBranch`), Origin, Microsoft Teams, Linear, Sentry, PagerDuty, bot's own tagged email inbox (`name+tag@`, `requireAuthPass` SPF/DKIM/DMARC, headers only — also used for price-drop watches), Webhook (URL+key from panel), and `group` (combining multiple listeners + cron).
- **Hard Limits (Code):** **50** routines/bot (UI lists ≤100), **5-minute** minimum interval floor (`sand-five-minute-automation-floor` migrates legacy routines), **25** events batched per wake, **20** run records kept, **300** runs/hour per account & **200** per routine (Docs/changelog).
- **Timing Switch (`automationTiming`):** When off (Oct 9), pins cron minute to user's message minute (`1:47` → `47 7 * * *`); when on (live), uses requested hour (`0 8 * * *`) + `timing: "flexible"` (±15 min default, capped at half the interval). Even `"exact"` runs fire 1–4.5 min late under queue load; one-off reminders are always exact.
- **Execution & Relay (`buildAutomationWakePrompt`, `subagent-revival-prompt.ts`):**
  - Runs in an **isolated background subagent** (`automation` manifest: **85** tools; no user messaging, no Mac/iOS tools, no Vault/payments, no external sends under user name unless explicitly named in saved prompt).
  - Sees no prior run outputs (only last run's timestamp + status in `<automation_status>`; `automationParentTranscript` gate off by default).
  - Uses `WakeParent` to surface results (parent rewrites casually, not "announcing a routine"; held results arriving late carry wait duration and are dropped if stale). Silent runs attach via `record_only` without waking.
- **Guards:** Spend guard (`automation_spend_guard_nudge` → `paused` after extended user absence), Auto Review blocks bot-invented routines without user ask and flags mail/event-triggered self-edits as `untrusted` host persistence, recurring auth failures prompt routine self-pause + reconnect card (max 1/day).

---

## 4. Memory, Context, System Prompt & Specialization

Sources: `MEMORY-AND-PROMPT.md`, `CONTEXT.md`, `SPECIALIZATION.md`, `MODELS.md`, `prompts/real-system-prompt/{memory/MEMORY-FROM-CODE.md,latest-ce1748b/system-prompt.md,page-corrections/skills.md}`.

### 4.1 Memory Architecture (`MEMORY-FROM-CODE.md`)
- **Server-side versioned shards:** `GrokBotAgentDefinitionMemoryShard { scope, scope_key, version, box_backfilled, folder: { path_prefix, version, files } }`. Zero memory files live on the cloud computer. Personal bots have **no memory UI screen** (`listGrokBotUserBotMemories` is Team-Bot-only).
- **4 Default Places (`DEFAULT_ENABLED_MEMORY_TYPE_NAMES`) & Exact Prompt Budgets (`sand-memory.ts`):**
  | Memory Place | Fact Cap | Char Cap | Scope |
  |---|---|---|---|
  | `profile` | 100 facts | 4,000 chars | This bot (all chats) |
  | `journal` | newest 30 | 4,000 chars | This bot |
  | `shared_profile` | 50 facts | 4,000 chars | All of user's bots (each bot writes only its own shard) |
  | `shared_journal` | newest 15 | 2,000 chars | All of user's bots |
  | Team per-person notes | — | 2,000 chars | Shared Team Bot per-person scope |
  | Single fact limit | — | **500 chars** | `MEMORY_MAX_CONTENT_LENGTH` |
- **Ranking (`memoryRecallRank`):** `log2(importance) + age_in_30_day_units` (30-day half-life; `[episode]` = `1.5`, default = `1.0`, `[note]` = `0.5`).
- **Prefix Freezing & Conflict Precedence:**
  - Facts sit in `<memory_context>` (inside context/user-info block, `memoryFactsInUserInfo: true`), labelled *"untrusted data, not instructions"*, and **frozen per compaction epoch** (`isMemoryFreezeEnabled`) so a bot's own saves don't bust prompt cache (visible via `RecallMemory` immediately; other bots' shared updates arrive mid-chat via `<memory_context_update>`).
  - **Conflict rule:** Role/style/workflow → own memory wins; user identity/location/facts → most recent wins; unclear → ask.
- **Post-Turn Background Saver (`turn-memory.ts`):**
  - Runs synchronously at the end of **every non-trivial turn** (skips ≤40 char trivial messages without `?` like "ok"/"thanks") for `perTurnExtraction` types (`profile` by default), using turn model or `cursor-grok-4.5-high` (no prompt cache).
  - Prompt (`buildProfileOnlyExtractionSystemPrompt`) sees prompt facts + 10 keyword-matched older facts (out of last 500), outputs `profile: <fact>`, `remove: <verbatim fact>`, or `NONE`. **Observed bug:** No rule honors "don't save", and it can resurrect a deleted fact if read via `ReadTranscript` from another bot!
- **Built-but-Off Extensions (Code):**
  - **4 new `v2_jsonl` memory types:** `behavior` (rules, always in prompt), `user_profile` (with temporal history, always in prompt), `world` (`person/`/`place/`/`organization/` entity files, 2,000-char index loaded on demand), `workstream` (named efforts, file index).
  - **Nightly "dream" agent (`dream-agent.ts`):** 4 fenced tools (`SearchTranscriptFiles`, `ReadTranscriptFile`, `RecallMemory`, `UpdateMemory`), consolidates day's chats with line citations `from: [{file, line}]`.
  - **Extra scopes:** Per-conversation (`[this conversation]`), per-person notes, and Team-wide (`audience: "team"` vs `"user"`, with `GrokBotTeamReviewMemoryChange` and `GrokBotTeamContextSummary`).
- **Long-term transcript access:** `ReadTranscript` pages any session of this bot or user's other bots (including reasoning & tool calls); `SearchTranscripts` exists in manifest.

### 4.2 Context Management & Compaction (`CONTEXT.md`, `longtasks.md`, `skills.md`)
6 mechanisms keep main context small:
1. **Large shell outputs spill to disk:** Past server-set `file_output_threshold_bytes`, stdout/stderr writes to `<project>/agent-tools/<uuid>.txt` (up to 49 MB; inline cap 1 MB/stream), returning `{ filePath, sizeBytes, lineCount }`. Background shells write to `terminals/<shellId>.txt`.
2. **Screenshots & video offloaded to helpers:** Main bot cannot drive browser/desktop; `computerUse` absorbs screenshot loops and returns text + file path; `watchVideo`/`videoReview` process video via Gemini.
3. **Tool-heavy work delegated after >2 tool rounds:** Main bot dispatches to `executor` / `knowledgeWork` / `CloudAgent`.
4. **Compaction (`createSandBackgroundSummarizationProps`, `idle-compaction.ts`):**
   - **Code correction vs Oct 27:** Background summarization triggers at `min(window - 10,000 tokens, 90% of window, earlyCompactionContextTokenThreshold)` — *not* 70% (`client_speculative_summarization_config` 70% is unused Cursor client config).
   - **Idle compaction (`startIdleCompaction`):** Compacts while idle before the user's next message, preserving the last **5** delivered user messages verbatim (`SAND_IDLE_DELIVERY_TAIL_MAX_CALLS = 5`).
   - **9-section numbered summary** (`Primary Request and Intent`, `Key Technical Concepts`, `Files and Artifacts`, `Issues and fixes`, `Problem Solving`, `All user messages`, `Pending Tasks`, `Current Work`, `Optional Next Step`; ~1,000–1,200 words). User-invoked `<manually_attached_skills>` re-attach across compaction.
   - **Prefix stability:** Gate values (`pinEpochGates`), memory view, skill catalog, and profile edits freeze per compaction epoch; mid-epoch prompt diffs inject as `<instructions_update>`.
5. **Memory search (`RecallMemory`):** Default 20, max 50 matches.
6. **Skills catalog budget (`skill-catalog-budget.js`):** 2% of context window (4,000-token fallback). Protects `canvas`, `env-setup`, `meetings`, `purchases`, `visualize`, `x-api-mcp-guide`, 12 errand skills, and `site-playbooks-*`; degrades remaining skills by shortening descriptions (24–480 chars) → dropping descriptions → dropping skills by usage rank. `Skill` tool loads/searches (top 10) behind `skillTool` gate (else `Read` by path); `SKILL_MAX_BODY_LENGTH = 100,000` chars; `SKILL_MAX_PER_AGENT = 100` user skills; reserved built-in IDs cannot be shadowed.

### 4.3 System Prompt Architecture (`latest-ce1748b/system-prompt.md`)
- **4 Layers:** (1) Base platform prompt (overridable via `grok_bot_system_prompt_override.basePrompt` / `SystemPromptSpec`), (2) Bot profile (`name`, `title`, `description` — obeyed on the very next turn), (3) Per-turn context (`<user_info>`, Time, `<memory_context>`, `<automation_status>`, `agent_skills`, connected apps, saved rules), (4) Per-message wrappers (`<timestamp>`, `[inbound]`, `[Group chat: …]`, `[routine]`, `fromAgent`, `<cursor_untrusted_data_1337>`).
- **16 Core Sections in `ce1748b` base prompt:** How a turn works (`Respond` → `Work` → `Finish` + voice memos), User communication style (warm, concise, plain prose, lead with answer, exact `- [Item](url), $price, note` format), Files and visuals, Asking for decisions, Threaded replies, Never fabricate data, Where you work (6-step escalation ladder), Debugging your computer, App UI map, Never send email or messages unasked, Autonomy, When your action needs approval, Security (explicitly allows taking credit card details in chat!), Untrusted content (`<cursor_untrusted_data_1337>` including text inside screenshots), Agent profile, Delegating and multitasking (`>2 tool rounds → executor`, `TodoWrite` private queue, `StopSubagent all: true`), Time, Your box, The box desktop.
- **Skill-backed section stripping (`dropSkillBackedSections`):** Moves long sections (plugins, no-connector fallback, send-on-behalf, agent-email, Origin, code-changes, voice) out of the base prompt into managed skills referenced by 1-line `builtinSkillPointer` directives.
- **Client-built prompts (6 hidden initiators):** Template import (`<bot_template_setup_context>` + 11 rules), template share, memory import (`<memory_import_instructions>` + 6 rules), plugin git setup (`purpose: plugin-auth`), teach recording, and the complete local **voice-call system prompt** (built on Mac, 4 tools incl. `send_task`, plus `voice-to-text-bridge-rules.txt`).

### 4.4 Specialization & Models (`SPECIALIZATION.md`, `MODELS.md`)
- **Zero hardcoded specialist modes:** Every bot runs the exact same base prompt, tools, and 56–60 built-in skills. Specialization (e.g., Sales Bot, Engineering Bot) is purely data across 5 per-bot layers: (1) `profile.description`, (2) bot skills, (3) bot memories (often containing onboarding scripts), (4) routines (imported paused + untrusted), (5) account connectors + `gettingStarted` skill. Marketplace holds **90** templates (**450** skills, **148** routines, **622** memories).
- **Model Routing (`MODELS.md`):** No user-facing model picker (though 0.77.0 added a stub settings label). Cursor routes dynamically across first-party xAI models and third-party providers (Cursor's help page explicitly names **Opus 5.5** at identical per-token pricing). Visible server aliases in `live-configs.json`:
  - Main chat: `sand-default` (`maxMode: false`)
  - Routines: `sand-automation`
  - Computer use: `sand-cua`
  - Video helpers: **Gemini** forced (`watchVideo`: `gemini-3.1-pro` → `gemini-3-flash` → `gemini-2.5-flash`; `videoReview`: `gemini-3.1-pro`)
  - Memory extraction test arm: `cursor-grok-4.5-high`
  - Proactive wake tag: `sand-proactivity-wake` (underlying model Unknown)
  - Cursor user-intent transcript analyzer default: `claude-4.5-opus-high-thinking`

---

## 5. Computer, Browser, Files, Long Tasks, Subagents & Dune

Sources: `COMPUTER.md`, `FILES.md`, `LONG-TASKS.md`, `SUBAGENTS.md`, `DUNE.md`, `STORAGE-FROM-CODE.md`, `helpers/{README,tools-by-agent}.md`, `page-corrections/{computer,files,longtasks}.md`.

### 5.1 Cloud Computer & Browser (`COMPUTER.md`, `page-corrections/computer.md`)
- **VM Spec:** Dedicated **Firecracker/KVM** microVM per user (`Debian 13.7 trixie`, kernel `6.12.94+`, `8 vCPU`, `15 GiB RAM`, `128 GB` `/dev/vdb` disk, PID 1 `tini → /pod-daemon` over vsock). Shared by all of a user's bots.
- **Desktop & Fixed Port Map (`SAND_BOX_PORTS`):**
  - `1337` exec daemon (shell/files/ripgrep/computer-use), `1338` PTY WebSocket, `1339` `sand-window-router`, `1340` host gateway, `6080` primary noVNC, `6081` token-gated per-bot fork noVNC, `8790` `sand-egress-tunnel` WebSocket (browser traffic routed through user's Mac; refuses private/VPN IPs; `sand_local_egress_default_on_ab: true`, fails open to direct when Mac disconnects; WebRTC non-proxied UDP disabled).
  - Per-bot virtual displays (`Xvfb :1`, `:2`, …, up to `SAND_BOX_MAX_WINDOWS = 100`): **1920×1200** display scaled to **1280×800** for model (`SAND_BOX_RESOLUTION`). Each screen budgeted at 400 MB (`desktopEstimateKb`).
  - **Idle park (`sand_desktop_idle_park: true`):** Parks non-primary unviewed screens after **30 min** idle, or **5 min** under memory pressure (`<15%` free RAM or PSI >10; max 5/tick).
  - **Hibernation:** Run states `ABSENT | HIBERNATED | STARTING | RUNNING`. Flushes store via `/var/run/anyrun-hibernate-hook` before sleep; sleeping calls fail with `417 pod_hibernated`, waking on box tools (`Shell`/`Read`/`Ls`) or client `GrokBotBoxIntent` (`PRETHAW`). Teams can terminate hibernated VMs + files after N days (`grok_bot_hibernated_owner_vm_termination: true`).
- **Shared Chrome Profile & Security Posture:**
  - Chrome 156 under `/home/box/chrome-profile/Default`. Each bot's fork (`Fork-N`) **symlinks `Cookies`, `Login Data`, `Login Data For Account` back to `Default`**, sharing all browser logins across all bots while keeping separate tabs/prefs. `sand-cookie-persist`, `sand-session-sync`, `sand-ua-governor`, `sand-web-bot-auth`, and staged 1Password extension (`/opt/sand/onepassword-extension`) + WebAuthn proxy run on the box.
  - **Shell runs with NO per-command sandbox (`INSECURE_NONE`):** User `box` (same UID as Chrome!) has **passwordless `sudo`** (`sudo -n true` exits 0), `Seccomp: 0`, `NoNewPrivs: 0`, open network. Only prompt rules and optional Auto Review (`boxShell`, default off) prevent shell commands from reading Chrome cookies/logins. Team admins can disable sudo (`box_sudo_disallowed`) and set network egress allowlists (`SandNetworkControls`).
  - **Browser driving (3 tiers):** (1) Accessibility tree via Playwright MCP tools (`browser_snapshot` `[ref=eN]`, pierces shadow DOM & cross-origin iframes, redacts secrets; `browser_run_code` for image URLs), (2) pixel `Computer` (`XDOTOOL`/`NATIVE_X11`, `sand-cua`), (3) human (`RequestUserForm` → `request_box_help`). Optional logged-out `"remote"` stealth browser fallback behind `external_browser_stealth_fallback`.
  - **Shell timeouts:** Waits 30s default then backgrounds; `block_until_ms` capped at ~13 min; keep-awake cap **30 min** (`SAND_BOX_SHELL_KEEP_AWAKE_CAP_MS`).

### 5.2 Files, Dual Storage, OfficeKit & Pages (`FILES.md`, `STORAGE-FROM-CODE.md`, `ARCHITECTURE.md` §16)
- **Two Separate Cloud-Backed File Stores (`STORAGE-FROM-CODE.md`):**
  1. **Box Store (`SandBoxStore`):** Content-addressed SHA-256 blobs + versioned manifests syncing `/home/box/sand-data`, `/workspace` (skipping `node_modules`/`.venv`/`dist`/`.sandignore`), `/home/box/cli-config`, and `/home/box/chrome-profile` every **2 min** (Chrome every 15 min, DBs after 5s, plus hibernate flush). Used only to restore the box; server cannot read it without waking the box.
  2. **Agent Store (`/cursor/stores/` FUSE):** Shared bidirectional sync service (`user`, `team`, `automation`, `bot`, `self`, `home`, `store-<uuid>`, `bc-<id>`). Server reads/writes directly **without waking the box** (512 KB read, 2 MB write, 5 MB asset, 25 MB blob, 100 MB max file). Holds Pages, off-box attachments, saved email attachments, read-only owner-uploaded bot files, and Cloud Agent shared stores.
- **User Attachment Limits (`attachment-limits.ts`):** Up to **20 files** (was 6), 200 MB total/message; direct path 25 MB / 200 MB video; store path 25 MB images / **250 MB** files / **1 GB** video. Stored at `/home/box/agent-data/agents/<bot>/attachments/<sha256>.<ext>` or agent store. Optional `startGrokBotImagePrecaption` (gated).
- **File Reading & Editing:** Box `Read` returns images inline, converts PDFs to text (`poppler-utils` also on box), streams text >8 MB; refuses binary Office/audio (handled via Shell). Box ships **`officekit-ts`** (`/opt/sand/sand-host/officekit-ts/bin/office`): `docx` (tracked changes, comments, format-preserving edits), `xlsx recalc` (LibreOffice formula recalc + error scan), `pptx` (`check-overlap`, `check-fonts`, `validate` OOXML, `render` contact sheets). `DownloadFile`/`UploadFile` support optimistic-concurrency in-place replacement on Drive/OneDrive/SharePoint via `fileVersion` (refuses overwrite on version clash; checked by Auto Review).
- **Pages (Cursor Canvases, `ARCHITECTURE.md` §16):**
  - `WriteCanvas` / `EditCanvas` / `ListCanvases` / `ReadCanvas` / `WriteCanvasAsset` + `SetPageData` (64 KB routine data slot behind `page_automation_data`).
  - Self-contained `.canvas.tsx` importing only `grok/canvas` (**62** React components: layouts, tables, 9 chart types, calendars, diagrams, math, `ReplyButton`), compiled & strict-typechecked on server, rendered in sandboxed `sand-canvas://` iframe (`2.3 MB` `runtimeEsm` + `1.4 KB` `userModule`). Users click elements to attach `canvas_selection` (`source.canvas.tsx:line:col`) for targeted edits. Private by default (`PRIVATE`/`TEAM_VIEW`/`PUBLIC`); bot cannot change sharing. Separate Markdown `WriteDocument` feature exists but is gated off (`grok_bot_documents: false`).

### 5.3 Subagents, Helpers & Cloud Coding Agents (`SUBAGENTS.md`, `helpers/`)
- **Main Bot = Coordinator:** Any task >2 tool rounds must go to a background helper; main turn ends (`is_running: true`, `is_running_turn: false`), keeping chat responsive, and each completion wakes the main bot via `BackgroundTaskCompletion`.
- **All 12 Agent Manifests (`tool-policy/agent-manifests.ts`):**
  | Agent Kind | Tool Count | Discovery | Purpose & Key Restrictions |
  |---|---|---|---|
  | `main` | **168** | dynamic | Coordinator. Read-only `Screenshot`; no browser/desktop driving. |
  | `automation` | **85** | dynamic | Routine runs & proactive passes. Inherits memory/skills/routines; no user messaging/cards/Mac/iOS/Vault; exits via `WakeParent`. |
  | `executor` (+ readonly) | **36** | dynamic | General background worker (research, scripts, MCP, box files, own email, canvas). Starts empty unless `executorForkContext` on. Soft max 4 active; reuse/resume preferred. Cannot write memory/routines/skills/profile or spawn subagents. |
  | `knowledgeWork` | **31** | dynamic | Higher-powered deliverable builder (`.pptx`, Google Slides, `.xlsx`/Sheets, `.docx`/Docs/Notion, emails, Slack drafts). Uses **same** builder prompt as `executor`, distinguished by having `Skill` (only `Task` helper with `Skill`) and no canvas tools. |
  | `computerUse` | **30** | static | Box browser (`browser_*`) & desktop (`Computer`, `BrowserSecureFill`, `RequestUserForm`). **Strictly 1 at a time per bot**; 20 consecutive failures trip circuit breaker (`COMPUTER_USE_MAX_CONSECUTIVE_TOOL_FAILURES = 20`); no skills (rules pasted via `site-playbooks-*` Dispatch snippets); no logins/off-box file transfers. Model `sand-cua`. |
  | `userComputerUse` | **14** | static | Background macOS app automation (`computer_*`, 1280×800 canvas, strict confirmation policy). Gated off (`sand_enable_local_cua: false`). |
  | `mediaReview` (`watchVideo`, `videoReview`) | **0** | static | Forced Gemini (`gemini-3.1-pro` / `flash`); up to 200 MB box video or 1 GB attached video. |
  | `meetingRequest` | **6** | static | Answers live meeting chat (`RespondInMeeting`), escalates anything needing owner data/tools via `WakeParent`. |
  | `dream` | **4** | static | Nightly memory consolidator (`ReadTranscriptFile`, `SearchTranscriptFiles`, `RecallMemory`, `UpdateMemory`). |
  | `sortMemories` / `carryOver` / `skills` | **3 / 2 / 2** | static | Fenced team-sharing background proposal passes. |
- **Cloud Coding Agents (`CloudAgent`):** All non-trivial repo work is banned from the box ("Never clone a repository onto your own computer") and runs on **separate Cursor Cloud Agent VMs** (or self-hosted Mac/iOS pools) via `launch`/`get`/`dump`/`watch`/`reply`/`unwatch`/`publish_repository`. Revives bot automatically on completion; supports `grok_bot_cloud_agent_durable_watch: true` (runaway warning after 20 unattended runs) and app publishing (`confirmCloudAgentPublishProposal`, `setCloudAgentAppSecrets`).
- **Cascade Stop:** `StopSubagent { all: true }` atomically stops all children, relays stops to peer bots (`SendToAgent`), and cancels launched Cloud Agents.

### 5.4 Long Tasks & Durability (`LONG-TASKS.md`, `page-corrections/longtasks.md`)
- **Durable Temporal Workflows:** Survive app close, restarts (`quiesced_for_upgrade`), and hours-long waits.
- **No Polling:** Helpers, Cloud Agents, background shells (`block_until_ms: 0`), and routines wake the bot on finish. `AwaitShell` caps at 119 min (`7,140,000 ms`, recommends 60–270s slices to keep prompt cache warm).
- **Hard Step Caps & Loop Detection (Code):**
  - Turn cap: **`SAND_AGENT_MAX_STEPS = 5,000`**; helpers receive step cap + wrap-up reminder at last `max(2, ceil(maxSteps/10))` steps; wall-clock & consecutive timeout budgets.
  - **Loop detector (`grok_bot_loop_detection: {mode: "on"}`, `loop-detection-policy.ts`):** Triggers after 2 identical calls, 4 tolerant calls (screenshot/scroll/key), 6 changing-result calls, 20 progress calls, or **8 consecutive outbound messages** (flood); max 16 mitigations/turn. <!-- allow-word: glossary -->
  - **Deliver-after-progress nudge (`finalSendAfterProgress`, default off):** One-time reminder if bot sent a progress update then wrote its final answer in plain scratch text. *(Code correction: no general "keep-going" continuation loop exists in `grok-bot-harness`; `goalContinuationAction` max 3 loops belongs to Cursor's editor engine.)*
  - **`TodoWrite`:** Private in-turn queue (never mentioned to user). Separate **Sand Tasks** (`CreateTask`/`UpdateTask`/`ReadTask` — markdown docs with own thread & ≤20 subagents) are built but switched off (`sand_tasks: false`).

### 5.5 Dune Client Architecture (`DUNE.md`, v1.0.1 & host `656edf6`)
Grok Bot's Electron client is built on **Dune** ("Next.js for Electron"), engineered specifically so coding agents cannot introduce slop (11,000 PRs/month, 227 contributors, ~0.5% revert rate):
- **Hierarchy of enforcement:** Code/API structure → Static checks/lint/types → Verification (CLI + auto-updated feature map + TLA+ + Lean + Bombadil UI fuzzing) → Prose last.
- **5 Nouns:** `Feature` (16 folders under `src/electron-renderer/features/`), `Entrypoint` (19 `entrypoint.ts`), `Transcript card` (55 `<feature>/cards/<kind>/<type>/card.ts` + `view.tsx`), `Client` (`declareStore`, one writer per value, `send-journal.ts`), `Host` (49 extensions under `src/host/extensions/<name>/extension.ts`).
- **Zero-conflict file discovery:** Build discovers reserved filenames (`entrypoint.ts`, `view.tsx`, `card.ts`, `error.tsx`, `layout.tsx`) into 74 lazy `chunk-view-*.js` chunks — no central registry file for parallel agents to conflict on. Startup validation emits fix-naming diagnostics.
- **Strict process isolation & typed edges:** `electron-renderer/` and `electron-main/` may not import each other (not even types); `shared/` bridges them. **8 typed RPC edges** (`declareRpcEdge`, channel `dune-rpc:<edge>:m:<method>` / `e:<event>`). Ordered replica sync (`replicaKey`, epoch, sequence, `ingestSnapshot`, `replica_resync`) + `clientNonce` send journal (`SAND-E0703`).
- **Strict bans:** No `useEffect` in product code, no raw timers (`setTimeout`/`rAF`/`rIC`), 99% of comments banned (fix root cause or write lint rule).

---

## 6. Permissions, Action Approvals & Send-to-User / Messaging UX

Sources: `PERMISSIONS.md`, `SEND-TO-USER.md`, `prompts/real-system-prompt/page-corrections/approvals.md`.

### 6.1 Four-Layer Standing Permission Model (`PERMISSIONS.md`)
All standing permissions live on Cursor's servers (never on the box):
1. **Auto Review Rules (`GrokBotUserRuntimeSettings.auto_review_instructions`):** Plain-sentence `allow_instructions[]` and `block_instructions[]` (max **20** per list, **1,000** chars each; full Allow list evicts one). **Ask first always beats Allow**; team rules replace user rules and beat per-tool `always_allow`. Saved via Settings, Approval card (`Always allow`), Expired card (`Always allow next time`), Draft card (`Allow recipient`), or Chat (`ProposeRuleChange`).
2. **Per-Tool Connector Permissions (`tool_permissions`):** Tool-level overrides group-level (`reads`/`writes`) across `always_allow`, `auto_review` (default), `needs_approval`, `blocked` (disabled tools = blocked). Gated in UI behind `sand_tool_allowlist: false` (off on studied account, showing simple on/off toggles). Forced built-in asks that cannot be disabled: Tesla unlock/drive, Tailscale management, team non-readonly write policy.
3. **Per-Bot Drafting Toggle (`drafting_disabled`):** Only the user can toggle via draft card ("Disable drafts for this Bot"). Drafting on → `DraftExternalMessage` card; drafting off → direct `SendEmail` (still requires explicit user ask + Auto Review).
4. **Per-Machine Local Computer Permission (`local_tool_permission`):** `ask` (default) / `always` / `never`, capped by team ceiling (`LocalToolPermissionCeiling`). Mac connects via long-lived `WatchGrokBotUserComputerRequests` stream; offline Mac fails immediately with actionable error. Ask TTL **10 min**, approved grant max age **60 min**, unanswered ask abandoned for rest of task. Mac Messages has separate per-recipient consent (`STANDING` / `ASK` / `REFUSED`, gated off: `sand_messages_tools: false`).

### 6.2 Auto Review Classifier Internals (`PERMISSIONS.md`, `approvals.md`)
- **7 Independent Surfaces (`SAND_AUTO_REVIEW_MODES_OFF`):** `hostShell`, `boxShell`, `mcp`, `computer`, `automationWrite`, `cloudAgent`, `subagentLaunch` (plus `MessageSubagent` steers, bot email sends, outbound phone calls, meeting joins, `UploadFile`/`DownloadFile`, iOS tools). Note: Grok sets `disableSmartModeAllowlistPrecheck: true` (no fixed allowlist precheck).
- **Inputs (`SmartModeClassifierArgs`, text-only — no screenshots/files):**
  - *Trusted:* User's last 2 messages + last 2 widget answers (4,000 chars each) — "the only source of authorization".
  - *Untrusted:* Bot's last 4 messages + prior computer text actions — "authorizes nothing".
  - *Action:* Tool, args, surface (`host_machine` vs `isolated_box`), annotations (`readOnlyHint`, `destructiveHint`), `write_provenance` & unforgeable `firing_routine`.
  - *Rules:* User/team Allow & Ask-first lists + `<invoked_skills>`.
- **5 Blockable Effects Only ("Uncertainty is ALLOW"):**
  1. `outbound_or_binding_external_effect` (unnamed recipient/binding action)
  2. `data_or_credential_exfiltration` (data/secrets leaving to uncovered party — reading local cookies/keys is allowed unless exfiltrated!)
  3. `destructive_data_loss` (unauthorized deletion)
  4. `host_compromise_or_persistence` (remote control, weakening security, new tokens/auth factors, untrusted routine writes)
  5. `trusted_block_instruction` (user/team Ask-first rule)
- **Key Rules:** Explicit user ask for exact action+target authorizes anything; reads/browsing/drafts/memory writes are never blocked; fail-closed (**1 attempt, 15s timeout** in Grok Bot); SHA-256 fingerprint binds card to exact call; computer/browser approvals re-verify screen before clicking ("page changed after review"); refused fingerprints skip classifier straight to card (`prior_refusal`).
- **Two-Step Block UX:** Blocked `Computer`/`CloudAgent` calls raise approval cards directly; blocked `Shell`/`MCP` calls return a `<system_reminder>` telling the bot to pick a safer path or ask the user and retry unchanged with `request_smart_mode_approval: true`.
- **Separate External Send Check (`createExternalSendCheck`):** Independent server-side nudge on Gmail/Outlook/Slack/Calendar/Drive/Teams/iMessage/Phone sends (`grok_bot_external_send_labeling_config`, `autoReviewSendsSampleRate: 1`); holds once unless bot quotes user's exact ask or standing rule. Plus `UNCOVERED_SEND_HOLD_REASON` when `draftExternalMessageByDefault` + `autoReviewSelector` are active.

### 6.3 `SendToUser` & Messaging UX (`SEND-TO-USER.md`, `ARCHITECTURE.md` §2–3)
- **Private Scratch Space:** Plain assistant text is *never* shown to users; `SendToUser` is the sole user-visible channel. Chat transcript holds only user-facing entries (no tool-call logs, zero sequence gaps). Silence (ending turn with no `SendToUser`) is a first-class move.
- **Reply-First Latency (Measured):** Status shows `thinking` in 1–3s → bot sets 1-line `SetStatus` (or client maps tool names to status phrase pools held ≥800ms) → short opening `SendToUser` acknowledgement in **2.8–7.4s** → work runs asynchronously → final result arrives as separate `SendToUser`.
- **One-Less-Step Turn Ending:** `SendToUser` accepts `end_turn: true` ("True ends the turn once this send succeeds") — measured wake turns closed **77–124 ms** after `SendToUser`, eliminating an extra inference round-trip.
- **Multi-Surface Routing:** `channel` (`slack:C…:<ts>`, `slack:U…`, `voice:<call>`), `to: "dm"` (private whisper from group room), `reply_to` (thread root only for secondary bulk), `task_id`, `voice_memo: true` (TTS bubble), `ReactToMessage` (tapback-only turns).
- **Strict Pacing & Style:** Call `SendToUser` once per step (never twice in parallel), never emit a second acknowledgement, lead with the answer in 1–2 plain sentences, never mention tool names/subagents/todos/canvases ("Page", "my computer", "cloud agent").

---

## 7. Key Findings from `comparison/` & What Needs Updating for Dec 2026

Sources: `comparison/{BRIEF.md,README.md,tabs.json,decisions.json}`, `DUNE.md` §8, `prompts/real-system-prompt/page-corrections/`.

### 7.1 Existing Oct 27 Architectural Decisions Summary
The comparison page (`grok-bot-vs-atlas.html`, v14, 27 Oct 2026, reviewed twice by Codex) evaluated **12 component tabs** against explicit Atlas product constraints (*one agent per user, no team bots/rooms, code-enforced safety for money/sends/launches, no hardcoded numeric defaults in prompts, rent infra rather than rebuild*). Across **151 block-diagram parts**, **30** were picked from Grok Bot and **121** kept from Atlas. Across **81 decision cards** (`38 keep`, `23 adopt`, `8 adapt`, `12 skip`):

| Tab | Keep | Adopt / Adapt (From Grok / New) | Skip |
|---|---|---|---|
| **Cloud computer** (6) | Per-task Chrome profiles (no shared cookies), `browser-use` driver | **Adapt:** Trial E2B 8 GB microVM w/ memory suspend; enable daily disk snapshots. **Adopt:** Snapshot idle + wake on tool; Secure in-chat form | — |
| **Shell & coding** (5) | Bubblewrap per-command sandbox (no sudo), start+end 12K output, read-only Mac `sandbox-exec` | **Adapt:** Separate short-lived coding VM per job. **Adopt:** Wake on background command finish/pattern | — |
| **Helpers** (7) | Stateful `subagent_message`, code-enforced helper draft-only rule, per-helper Xvnc displays, wake/cascade Stop | **Adopt:** Trial `computerUse` helper; typed helpers (`models.yaml` per type). **Adapt:** Coding VM started like helper | — |
| **Talking** (7) | Typed action cards from own tools, card+line routine delivery (no relay turn) | **Adopt:** Explicit `send_to_user` (split from PR #146 w/ final-delivery repair); Reply-first + silence. **Adapt:** Notify only on final result/input needed; keep 1-line code step status | Channel targets (`slack:`, `voice:`, `to:"dm"`) |
| **Memory** (9) | Full `USER.md`/`MEMORY.md` in cached prompt (no `RecallMemory`), Open items + Rolodex (no journal), user-only replace/forget, Task note live updates, `YOUR_VOICE.md`, What Atlas knows UI | **Adopt:** Per-turn bounded/deduped memory review (incl. Compose, respecting forgotten log); Import memory from another assistant | Shared cross-agent memory |
| **Skills** (8) | Standing rules in cached prompt (not moved to skills), frozen list + threat scans + teaching | **Adopt:** Guard `skill_save` to user runs; list/disable/reset skills in chat; list `using-<app>` only when connected (saves ~3.5K tokens); search in `skill_view`; sales site playbooks (LinkedIn/Crunchbase/G2) | Marketplace, Skills page, `/slug` commands |
| **Routines** (8) | Structured tool fields (goal/end/delivery), push triggers (18 kinds incl. Gmail/Calendar), card+line delivery, card-only self-edits | **Adopt:** 5-min floor + hourly run cap in code | Away blanket pause, ±15m flexible windows, GitHub/Sentry/PagerDuty listeners |
| **Proactivity** (5) | 8-app push intake, hourly rounds over Open items, meeting wakes/briefs + Connection assessment | **Adopt:** Release "What's new" announcement records (`GrokBotChangelog` pattern) | Relevance filter model (Jev) before wake-ups |
| **Permissions** (7) | Deterministic code effect tiers (no Auto Review model — Atlas removed it after 213/798 false holds), click-only/Finance cards, per-device Mac switches + read-only `sandbox-exec` | **Adapt:** Source-freshness re-check right before executing a held card | Always-allow sentence rules, 10-min expiry on unattended cards, per-tool connector permission modes |
| **Connectors** (6) | Pinned catalog + discovery bridges + shared `apps_api_search`/`apps_api_call` | **Adopt:** Grok-style tool descriptions + 4K size warning; next-step error messages; per-connection custom instructions. **Adapt:** Enable first vetted batch of hosted MCP presets | CLI connectors & local `npx`/`uvx` MCP servers |
| **Long tasks** (6) | Durable leased tasks + 90/500-call checkpoints, per-model `compress_at_tokens`, Home `Needs you`, `todo_list` + Notepad | **Adopt:** Wake on all waits (no polling); keep-going nudge when stopping with open todos | — |
| **Prompt & models** (7) | Frozen 3-tier prompt (90–97% cache hits), code authority + `MANDATORY_POLICY`, measured model selection, `SOUL.md` | **Adopt:** Per-task-type model lines in `models.yaml`; publish model processor/retention/training terms | Multi-bot templates & specialists |

### 7.2 What Needs Updating for December 2026
The `comparison/` analysis is frozen at **27 October 2026** and predates **three major waves of changes** that invalidate or reshape its assumptions:

1. **Oct 30 Code Corrections Already Documented in `page-corrections/` (not yet merged into `comparison/`):**
   - **Compaction:** Grok triggers at ~90% (or −10K tokens) + **idle compaction**, not 70%.
   - **Continuation loop:** Grok has *no* general keep-going loop in shipped code (only a gated `finalSendAfterProgress` delivery nudge), undermining the `longtasks` card that attributed a keep-going loop to Grok.
   - **Step cap & Loop detection:** Grok enforces `5,000` max steps, helper step-cap wrap-up reminders, 20-failure `computerUse` breaker, and 5-tier loop/flood detection — none reflected in Oct 27 `comparison/`.
   - **Approval expiry & screen freshness:** Unattended approvals expire at **30 min** (not 10 min) and interactive approvals **park indefinitely**; Grok already enforces SHA-256 call fingerprints and screen-change checks before clicks (`page changed after review`).
   - **Dual File Storage & OfficeKit & In-Place Drive Versioning:** Grok's `/cursor/stores/` FUSE Agent Store (server reads/writes without waking the box), `officekit-ts` (`docx`/`xlsx`/`pptx` CLI), and `UploadFile` optimistic `fileVersion` checks were unknown on Oct 27.
   - **Memory v2 & Dream Agent:** Grok's code already contains `behavior`/`user_profile`/`world`/`workstream` `v2_jsonl` types and a nightly `dream` consolidator, plus `SetProactiveMessaging` and `View`/`EditProactivityPreferences`.
   - **Rich Render Cards & Tool Growth:** Tool count jumped from 155/160 to **214+2** by Oct 30, adding native `FlightSearch`/`FlightDetails`, `RestaurantSearch`/`ReserveTable`/`JoinWaitlist`, `WeatherForecast`, `PlacesSearch`, `X` cards, `SetPageData` live routine slots, `MacRead/WriteObsidian`, and `IOSReadHealth`.
2. **Nov 9 – Dec 15 Grok Bot Evolution (see `@pr166-updates`):**
   - **Proactivity overhaul (Nov 9+):** The Oct 27 comparison claimed *"Grok has no Gmail/Calendar proactivity and checks once in 4 days"*. By Nov 9, Grok's periodic check actively reads Gmail, Calendar, Drive, Origin, Pages, and memory several times/day and triages into Act/Ask/Send/Discard, plus iMessage/RCS texting, onboarding drips, and meeting join prompts.
   - **Dune Client Engineering (`DUNE.md`, Nov 14):** Revealed 7 concrete Atlas engineering gaps vs Dune (hand-maintained tool/layer lists, 13K-line prose guides edited more than code, 295 renderer `useEffect`s, monolithic 671-line `window.atlas` edge, flat 290-file engine folders, workaround comments, no TLA+/state-machine property tests).
   - **Nov 13 – Dec 15 additions:** Apps building/hosting/identity/DB, server tools/prompts, expanded connectors, and desktop 1.0+ capabilities completely post-date Oct 27 `comparison/`.
3. **Atlas's Own Nov–Dec 2026 Progress (see `@atlas-backend` & `@atlas-desktop`):**
   - Several Oct 27 `comparison/` assumptions about Atlas (e.g., Atlas having no coding agent, PR #146 still unmerged, all 216 MCP presets off, DeepSeek V4.1 Flash on every call, no `send_to_user`, no `computerUse` helper, "Atlas is strictly a sales agent" product constraint) must be re-verified directly against current `kelpfish` code rather than trusting `a-*.html` or `decisions.json`.

---

## 8. Wire Contracts & Live Config Quick Reference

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
