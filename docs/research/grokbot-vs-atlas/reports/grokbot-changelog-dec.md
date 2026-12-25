# Grok Bot Changelog Exhaustive Extraction — December 2026 (Releases 1.11.3 – 1.6.0)

- **Source file:** [`../grokbot_raw_changelog.txt`](../grokbot_raw_changelog.txt) (Lines 1–414)
- **Source header metadata (L1–L17):** Updated Dec 14, 2026. Covers Grok Bot across **Desktop, iPhone, Android**. Latest release: **1.11.3 (Dec 14, 2026)** · 75 total releases to date · **December 2026: 8 published releases**.
- **Notation:**
  - `L#` = exact source line number in the changelog file (100% of bullets across L1–L414 accounted for).
  - `[MULTI-BOT/BILLING]` = items strictly tied to Grok Bot's multi-bot architecture, team seats, or X Premium/SuperGrok/on-demand billing model.
  - Every `Fixed` and `Removed` entry explicitly extracts the **underlying capability / system behavior** it reveals.

---

## 1. Summary Statistics

| Release | Date (2026) | Headline | Rolled-up Versions | New | Improved | Fixed | Removed | Total Bullets |
|---|---|---|---|---:|---:|---:|---:|---:|
| **Grok Bot 1.11.3** | Dec 14 | Apps, Outlook mail routines, and OneNote | — | 7 | 9 | 18 | 0 | **34** |
| **Grok Bot 1.11.2** | Dec 14 | Say yes to approve, email attachments, repos | — | 5 | 14 | 14 | 0 | **33** |
| **Grok Bot 1.11.1** | Dec 11 | Point and Chat, Pages maps, and auto-approve | Includes 1.11.0 | 6 | 16 | 10 | 0 | **32** |
| **Grok Bot 1.10.2** | Dec 10 | Settings redesign, check-ins, and Team Bots | Includes 1.10.1 | 6 | 11 | 12 | 0 | **29** |
| **Grok Bot 1.10.0** | Dec 9 | Hidden Bots, animated pictures, app connecting | — | 5 | 9 | 18 | 3 | **35** |
| **Grok Bot 1.9.0** | Dec 8 | In-chat cart, flight details, and Connect apps | Includes 1.8.0 | 4 | 26 | 35 | 0 | **65** |
| **Grok Bot 1.7.0** | Dec 3 | Pages updates, routine dialog, and saved logins | — | 12 | 23 | 26 | 0 | **61** |
| **Grok Bot 1.6.0** | Dec 1 | Steadier routines and voice calls | Includes 1.5.0 | 1 | 8 | 17 | 0 | **26** |
| **TOTAL** | **Dec 1–14** | **8 published releases (12 version numbers)** | **4 included** | **46** | **116** | **150** | **3** | **315** |

- **Coverage check:** All **315/315** changelog bullet lines (L23–L414) extracted with zero omissions; many single lines contain 2–5 distinct sub-clauses, all decomposed below.

---

## 2. Release-by-Release Exhaustive Log

### Grok Bot 1.11.3 — Dec 14, 2026: *Apps, Outlook mail routines, and OneNote* (34 bullets: 7 New, 9 Improved, 18 Fixed)

#### New (7)
- **L23:** Bots can build and publish web apps directly from chat, backed by a **Publish card**, an **App secrets card**, and an **Apps section in the Library**.
- **L24:** Routines can trigger instantaneously on **new mail arriving in a connected Outlook account** (event-driven, runs as soon as the message arrives).
- **L25:** **OneNote connector** added — Bots can read and write user notebooks, sections, and pages.
- **L26:** `[MULTI-BOT/BILLING]` Users on the **X Premium** plan receive a Bot computer and routines with a weekly allowance, with an upgrade path to **SuperGrok** upon hitting the allowance.
- **L27:** Personal Bots can **learn and keep their own skills without needing a team**, and those learned skills appear in the **Library**. <!-- allow-word: glossary -->
- **L28:** `[MULTI-BOT/BILLING]` Multiple Bots joining the same meeting **share a single video tile**, and meeting chat supports slash commands: `/bot list`, `/bot help`, and `/bot kick`.
- **L29:** A personal Bot's main chat can draw on **recent messages from its chats in connected apps** (e.g., Notion) when answering.

#### Improved (9)
- **L32:** A routine's **cloud agents can update and republish existing apps**; when a new app cannot be created, the Bot explains why (e.g., an app requires an update). The Bot checks **who has access to open a published app**, and **protected public apps receive an auto-generated password displayed on the App secrets card**.
- **L33:** On a Bot's computer, hitting a sign-in page for a site with a **saved login auto-fills credentials and continues autonomously**; if a site already has an active **connector**, the Bot uses the connector instead of handing browser control to the user.
- **L34:** **Movie event cards** automatically fill in missing synopsis, cast, director, runtime, rating, and banner; **event cards list up to 96 start times at one venue** with a **Show all** toggle when a day has >8 showtimes.
- **L35:** **First-week onboarding proactivity:** During a user's first week, the Bot **checks in every hour during working hours**.
- **L36:** **Anti-block backoff for routines:** When a website blocks a routine, subsequent runs use exponential/increasing backoff delays, then **auto-pause** and notify the user that they can resume it.
- **L37:** **Bot email address format** updated to `<first initial><last name><two digits>` (superseding the L82 two-words+digits format from earlier same day).
- **L38:** **Flight search rate limits** raised/specified: up to **60 searches/hour** and **200 searches/day**.
- **L39:** **Helper/subagent file access scoping:** A helper spawned by the Bot can read the user's own files when requested inside a private chat only the user can read.
- **L40:** Checking **Tailscale status** identifies tailnet devices running older Tailscale versions that prevent **post-quantum encryption**.

#### Fixed (18)
- **L43:** Publishing a new app now works from cloud agents started in: (1) your own room, (2) a teammate's chat, (3) a voice call, (4) a Task, (5) a check-in, (6) another of your Bots `[MULTI-BOT/BILLING]`, or (7) another agent finishing; **Auto-Publish** queues/waits while an earlier publish is in progress.
  - *→ Underlying capability:* Cloud agents can be triggered from 7 distinct entry contexts (rooms, teammate chats, voice calls, Tasks, check-ins, Bot-to-Bot calls, agent completion chains) and support serialized Auto-Publish pipelines.
- **L44:** Shopping **"Pairs well with"** omits items already in the **"Similar"** row; both rows filter out **regulated items** even when mentioned only in a description or another language; a slow Similar row still hydrates asynchronously.
  - *→ Underlying capability:* Multi-row product recommendation UI ("Similar" + "Pairs well with") with multilingual description-level regulated-goods compliance filtering and progressive row hydration.
- **L45:** **"Check out my cart"** sends only secure (HTTPS) store links to the Bot; **purchase cards** no longer falsely expire while still purchasable; **replacement order cards** wait until prior payment status is verified.
  - *→ Underlying capability:* Cart checkout link sanitization, purchase-card validity lifecycle, and payment-verification gating before issuing replacement order cards.
- **L46:** A connector that lost auth surfaces **"needs sign-in again"** status and executes immediately **on the same turn** the user re-authenticates; a connector's **blocked and allowed tools list applies across all servers of the same service**.
  - *→ Underlying capability:* Same-turn OAuth resume without losing conversational context, plus service-wide per-tool allow/block policy propagation across multi-server connectors.
- **L47:** Tailscale connectors recover after device wake from idle and reach hosts outside **split DNS**; **Connect** and **Retry** work with custom Tailscale servers; unreachable tailnet servers report unreachability rather than prompting for sign-in.
  - *→ Underlying capability:* Custom Tailscale control/MCP servers, split-DNS bypass routing, idle-wake recovery, and distinct network-unreachability vs. auth-failure diagnostics.
- **L48:** Answering a card that paused a routine **resumes that exact routine**; a routine rejected by a downstream limit does not consume the hourly allowance; routines cannot be saved for a Bot the user does not own.
  - *→ Underlying capability:* Card-driven routine pause/resume state machine, hourly routine quota accounting with rollback on rejection, and ownership authorization on routine persistence.
- **L49:** Stopping a background **helper** keeps it stopped; answering an already-dismissed/stale card does not resume a subsequent turn.
  - *→ Underlying capability:* Cancellable helper/subagent lifecycle and stale interactive-card response invalidation.
- **L50:** Store names and URLs containing **accented/Unicode characters (IDN/diacritics)** are preserved across product search, checkout, and chat replies.
  - *→ Underlying capability:* Internationalized URL/store handling across commerce search, checkout, and chat link rendering.
- **L51:** `[MULTI-BOT/BILLING]` Team-seated members draw from **that seat's weekly allowance**; stale pricing opt-out flags no longer block upgrading to a paid plan; monthly limit errors explicitly distinguish **team limit vs. individual limit**.
  - *→ Underlying capability:* Seat-scoped weekly allowances and differentiated individual vs. team monthly quota messaging.
- **L52:** Account deletion completes cleanly even when **scheduled meeting Bots** still exist; meeting chat receives **at most one join note per meeting link**.
  - *→ Underlying capability:* Scheduled future meeting Bot registry with cascade teardown on account deletion and deduplicated meeting join announcements.
- **L53:** A newly provisioned Bot computer whose saved files exceed the default disk size automatically gets a **larger disk**; sites that rejected the Bot computer's **HTTP signed requests** load again.
  - *→ Underlying capability:* Dynamic disk sizing based on persisted user file footprint, and cryptographic HTTP request signing (`Web Bot Auth` / signed requests) from the Bot computer.
- **L54:** **Connected apps** lists reachable Bots even for large workspaces with many users; main chat cross-app memory recall fetches only connected-app messages **since the user's previous message** and **redacts/strips secrets**.
  - *→ Underlying capability:* Incremental delta recall from connected messaging/workspace apps into main chat with automated secret scrubbing.
- **L55:** After connecting **source control**, a waiting repository task stays paused until the user replies; a **cloud agent's question card** properly delivers the user's answer back to the agent.
  - *→ Underlying capability:* Source-control connection handshake pausing repo tasks and interactive **cloud-agent Question cards** that route user replies back to running cloud agents.
- **L56:** A restaurant booking that resumes on the same browser tab retains restaurant tracking context so a **payment step triggers user approval**.
  - *→ Underlying capability:* Tab-persistent booking state tracking ensuring deposit/payment gates cannot be bypassed across browser resume flows.
- **L57:** **Mac Messages** connects reliably even when the macOS user account name is long (Unix socket path length / local bridge handling).
  - *→ Underlying capability:* Local macOS Messages connector bridge.
- **L58:** Link thumbnails and video frames fit cleanly inside the **Library hover card**; the **reply chip above the composer** matches the sent reply.
  - *→ Underlying capability:* Rich media preview hover cards in Library (link images + video frames) and composer reply-chip parity.
- **L59:** Chats using the **QuickBooks** connector display previously saved memories and persist new memories properly.
  - *→ Underlying capability:* **QuickBooks connector** and memory persistence across connector-heavy chats.
- **L60:** A **Slack** app installation opened twice or left idle on the OAuth approval screen finishes cleanly instead of failing.
  - *→ Underlying capability:* Idempotent / long-TTL Slack OAuth installation state handling.

---

### Grok Bot 1.11.2 — Dec 14, 2026: *Say yes to approve, email attachments, repos* (33 bullets: 5 New, 14 Improved, 14 Fixed)

#### New (5)
- **L66:** **Conversational approval:** Typing/saying `"yes"` in chat approves a single open **approval card**, identical to clicking **Yes** or **Pay**.
- **L67:** Bots can **download attachments from Outlook email and Greenhouse**.
- **L68:** **Repository connection handoff:** When a task needs access to a code repository, the Bot asks the user to connect it and **resumes the task automatically** once connected.
- **L69:** `[MULTI-BOT/BILLING]` Teammates can **react to messages** in their own 1:1 chat with a Team Bot and in its **task threads**, and the **Bot wakes up for the reaction**. A Bot can also **discover and message Bots on other teams** the user has permission to use.
- **L70:** `[MULTI-BOT/BILLING]` Team admins can **disable invite links**, invalidating copied links so only email invitations can add members.

#### Improved (14)
- **L73:** **Screen-aware voice chat:** During a voice chat, the voice model can **see a user-selected screen** and talk about what is on it.
- **L74:** `[MULTI-BOT/BILLING]` At a **team spending limit**, the CTA button and explanation specify the exact action needed (turn on on-demand usage, raise your limit, or raise the team limit); at the **weekly limit**, users with team billing permissions see **Enable on-demand**.
- **L75:** A **restaurant-booking routine** auto-pauses once it successfully books a table, or after a website blocks it **five consecutive times**, explaining why.
- **L76:** **Post-order fraud-check confirmation:** When a merchant sends a **verified fraud-check email** after an order, the Bot can confirm it on the user's behalf so the order completes.
- **L77:** Bots **continue working on websites that display anti-automation notices** instead of halting immediately.
- **L78:** Files a Bot posts to a **Microsoft Teams channel or group chat** link to an **access-controlled download page** for people permitted to use the Bot; **large videos** sent by a Bot stream/play **without needing to wake its Bot computer**.
- **L79:** `[MULTI-BOT/BILLING]` Users with the **View Grok Bots** RBAC role can view team **Overview** and **Spend insights**; toggling **Allow live view of Bot computers** takes effect immediately on already-running computers.
- **L80:** **Localized call-takeover Caller ID:** When a Bot rings the user to hand over/take over a phone call, it dials from a **phone number in the user's country**.
- **L81:** `[MULTI-BOT/BILLING]` In meetings, a Bot **recognizes the spoken names of the user's other Bots** (ASR biasing/name awareness).
- **L82:** New Bot email addresses use **two everyday words + two digits** instead of random strings *(further changed to first-initial+last-name+2-digits in 1.11.3 L37)*.
- **L83:** `[MULTI-BOT/BILLING]` When team policy blocks the model a turn would have used, the turn falls back to the **Bot's usual model**.
- **L84:** When an organization blocks a connector, both its **sign-in page and in-chat card** explain that an admin must allow it and provide **details to send to the admin**.
- **L85:** When a **Microsoft connector** requires tenant admin approval, its sign-in page and card provide a **direct admin consent link** to forward to IT.
- **L86:** If a Microsoft organization rejects a **Microsoft suite sign-in** due to missing admin approval, retrying connection falls back to **single-app OAuth** for only that app.

#### Fixed (14)
- **L89:** **Point and Chat** stays anchored on its target after the highlight overlay closes; clicking the desktop, Dock, or menu bar while picking closes **Quick Chat**.
  - *→ Underlying capability:* macOS **Point and Chat** screen-element picker integrated with a **Quick Chat** floating surface.
- **L90:** Files staged in a chat retain their completed upload state across **switching Bots** `[MULTI-BOT/BILLING]` or **waking the Bot computer**.
  - *→ Underlying capability:* Persistent composer attachment staging decoupled from active chat focus and VM wake state.
- **L91:** Bot computer stays awake while working or filling logins/payments; falls back to its **own cloud browser** when unable to verify whether the desktop app is routing its traffic; reaches hosts on a connected **Tailscale tailnet** without manually adding them to **allowed destinations** (egress allowlist).
  - *→ Underlying capability:* Activity-based VM keep-alive, desktop-proxied traffic vs. cloud-browser fallback, and network egress allowlist ("allowed destinations") auto-exempting connected tailnets.
- **L92:** `[MULTI-BOT/BILLING]` A Bot queried by a shared Bot from a teammate's chat replies properly; a teammate whose plan lacks a shared Bot's model still gets a fallback reply; a teammate's **Knowledge card** accurately counts the owner's skills imported from connected apps.
  - *→ Underlying capability:* Cross-bot delegation from teammate chats, plan-aware model fallback, and **Knowledge card** surfacing owner skills from connected apps.
- **L93:** When a new user message interrupts active work, the Bot's reply threads after the new message and the **"working" indicator** persists until reply completion; the **chat list sidebar** previews **permission, check-in, X Money, and Shop Pay cards** in natural human-readable text.
  - *→ Underlying capability:* Mid-turn user interruption handling and dedicated natural-language sidebar previews for 4 structured card families (permission, check-in, X Money, Shop Pay).
- **L94:** App publishing works from a Bot's **very first chat in desktop** and from cloud agents launched in the user's own room; Bots no longer prompt for a **passphrase secret** when publishing an app.
  - *→ Underlying capability:* Streamlined app publishing without manual passphrase prompts across first-run desktop chats and user rooms.
- **L95:** **Google Drive** searches and **Google Docs, Sheets, and Slides** reads honor individual **read tools switched off** by the user; when a **GitHub organization requires SAML/SSO**, the Bot detects it, explains it, and links the SSO authorization page.
  - *→ Underlying capability:* Granular per-tool disable switches enforced across Google Workspace read paths, and GitHub Org SSO detection with direct authorization links.
- **L96:** `[MULTI-BOT/BILLING]` Modifying a **Team Bot's access for outside apps** requires an authenticated session; connected apps querying a personal Bot's connectors now accurately see owner-installed connectors.
  - *→ Underlying capability:* External-app access controls on Team Bots and connector-registry reflection for connected apps.
- **L97:** While a **flight cancellation** is pending/unconfirmed, asking again reports **how much longer confirmation checks will run** or **when a fresh cancellation attempt can start**.
  - *→ Underlying capability:* Asynchronous flight-cancellation polling window with status reporting and cooldown tracking.
- **L98:** A **restaurant booking** that pauses for a **verification code (OTP)** or retries shortly after a failure stays tracked as **one single booking** until confirmed (preventing duplicate reservations).
  - *→ Underlying capability:* Booking deduplication across OTP pauses and immediate retries.
- **L99:** Replies in long **group chat threads** stay anchored inside their thread; in long **meetings**, a **private reply** stays adjacent to the messages it answers.
  - *→ Underlying capability:* Group-chat thread reply anchoring and private 1:1 replies inside meeting chats.
- **L100:** Saving a **routine** no longer times out on slow saves; a **phone/voice call** continues even if an earlier tool/call result repeatedly fails.
  - *→ Underlying capability:* Resilient routine persistence and fault-tolerant live call execution loop.
- **L101:** `[MULTI-BOT/BILLING]` Signed-in users can open **another team's public Page** from an in-chat link.
  - *→ Underlying capability:* Cross-team public Page sharing and link opening for authenticated users.
- **L102:** **Cloud agents** launched from Grok Bot continue recording **pull request updates (e.g., merges)** instead of halting with `Model Blocked`.
  - *→ Underlying capability:* Long-lived cloud-agent PR lifecycle tracking immune to model-block policy errors during status updates.

---

### Grok Bot 1.11.1 — Dec 11, 2026: *Point and Chat, Pages maps, and auto-approve* (Includes 1.11.0) (32 bullets: 6 New, 16 Improved, 10 Fixed)

#### New (6)
- **L110:** **Point and Chat (macOS):** Launched from the **menu bar** or a **global keyboard shortcut**, letting users point a Bot at any UI/content on screen to ask questions or kick off work in visual context.
- **L111:** **Pages interactive street maps:** Pages can embed interactive street maps displaying places, spots, and routes.
- **L112:** **Conversational purchase auto-approve:** Users can tell a Bot in chat to toggle **purchase auto-approve** on/off, or say `"pay now, auto approve"` to approve a single-item or multi-item order immediately.
- **L113:** **Advanced Google Slides editing & styling:** Bots can edit a named **Google Slides** deck **in place**, duplicate slides, skip the outline step for 1–2 slide edits, and **style a brand-new deck from a PDF, image, HTML, or Google Slides reference**.
- **L114:** **WebAuthn / Security Key multi-account picker:** When a hardware security key stores multiple accounts for a site, users can pick which account to authenticate with.
- **L115:** `[MULTI-BOT/BILLING]` **Team Audit Log** records whenever a **guardrail or hook blocks or pauses** an agent's action.

#### Improved (16)
- **L118:** **Redesigned dictation gesture:** In chat and New chat, dictation is a single continuous gesture — the mic button morphs into a **stop button, timer, and live waveform pill**, and **transcribed words fade in live** as the user speaks.
- **L119:** **Streamlined personal phone calls & voicemail:** Calls to the user's **own verified phone number** dial immediately without an approval card (once phone call terms are accepted); Bot informs the user when a call cannot leave voicemail; voicemails play smoothly without pausing after the intro.
- **L120:** **Extended commerce TTLs:** **Pay** button on a single order remains valid for **24 hours** before requiring a price re-check; **shopping cart items persist for 14 days**.
- **L121:** **Finance transaction and spending cards** support filtering by **up to 5 categories simultaneously**.
- **L122:** `[MULTI-BOT/BILLING]` Dashboard merges a Bot's **Billing** and **Monthly spend limit** settings into one **Spend** section; the **account picker** explicitly labels **team** and **enterprise** seats.
- **L123:** `[MULTI-BOT/BILLING]` **Search** uses a more compact layout; **Browse Team Bots** row displays the **3 most-used Team Bots side by side**; **hidden Team Bots** include an **Add** action to restore them.
- **L124:** **Chat & Library polish:** `See more` on an **email reply draft** opens the full email including **nested quotes**; **Library** sections show **10 rows** before `Show more`; message reactions align cleanly on bubbles; `Show more` animates smoothly on long messages.
- **L125:** **PowerPoint (.pptx) output polish:** Finished PowerPoint decks save with **versioned filenames**, generate a **companion PDF** for new decks, and run refined **slide lint checks** for line breaks and decorative shapes.
- **L126:** **Guided routine creation & pre-flight connector checks:** Before saving a routine, the Bot validates required connectors and prompts to connect any missing ones; routine runs requiring a **Mac or phone app** pause and explain why; **Create a routine** kicks off a guided setup request.
- **L127:** **Tailscale UX & tailnet browser:** Tailscale sign-in/join errors explain the root cause and fix; Settings Tailscale row describes what traffic it routes; Bots open tailnet pages inside the **tailnet browser**.
- **L128:** **Auto-review approval noise reduction:** Auto-review summarizes large media blobs inside connector calls, flags fewer routine workspace file writes for approval, and stops double-escalating paired file-write + shell actions.
- **L129:** **Background helper check-ins & voice-task fidelity:** Long-running background helpers send **progress updates** and gracefully **wrap up research when approaching their time limit**; tasks launched from a voice call adhere more tightly to what was asked.
- **L130:** **Flight price-expiry recovery & fare comparisons:** Reopening a flight whose fare expired triggers an automatic re-search for that trip; searches lacking explicit fare rules annotate when **other fares on the same flights include bags, changes, or refunds**.
- **L131:** **Helper app lookup cards & X draft safety:** Helper app lookup cards fold cleanly in chat; when an **X post** or **X Chat draft** lacks a structured card, the Bot shows the exact draft text and asks confirmation before sending.
- **L132:** **Knowledge tab, server-backed Private skills & dialog polish:** A Bot's **Knowledge tab** displays how many additional skills it can use; **Private skills** load from the **server library** even when the Bot's computer is offline/unavailable; desktop dialogs adopt updated layouts including **radio-button account pickers**.
- **L133:** `[MULTI-BOT/BILLING]` **App-building plan gate with Page fallback:** When a user's plan does not include building published apps, the Bot explains the upgrade/billing step required and **offers to build a Page instead**.

#### Fixed (10)
- **L136:** Downloading a Bot's **HTML, SVG, XML, or code file** preserves its original filename *(reversing/refining the `.txt` fallback in 1.10.0 L203)*; copying from a **Slack draft** preserves link URLs; **order cards** wrap long item titles without truncation; clicking a **Coding row** opens the run again.
  - *→ Underlying capability:* Exact-filename code/markup downloads, rich-link preservation in Slack draft cards, full-wrap order cards, and clickable Coding run rows.
- **L137:** Unread **dock badge** clears from **server read state**; **"Open Grok Bot"** focuses/raises the window after sign-in on Windows and Linux; the **Back shortcut** closes an open **Bot exchange** before navigating further; Bot shows as **working immediately** upon message acceptance.
  - *→ Underlying capability:* Server-authoritative cross-device unread/dock badge sync, deep-link window focus on Win/Linux, Back-shortcut navigation stack for Bot-to-Bot exchanges, and immediate optimistic working state.
- **L138:** `[MULTI-BOT/BILLING]` Calls to a **shared Bot** preserve its saved voice, description, and playback speed; Bots configured with the **Claudia** voice keep Claudia on calls; the **disconnect chime** finishes cleanly after hang-up.
  - *→ Underlying capability:* Shared Bot voice/speed/persona inheritance on calls, named voice profiles (e.g., Claudia), and call audio cues (disconnect chime).
- **L139:** **Zero-due card holds** recognized across expanded **English, Spanish, French, and German** phrasings; **restaurant confirmations** work across more **European and East Asian languages** and survive partial browser stops; stalled dining runs recover or terminate sooner.
  - *→ Underlying capability:* Multilingual checkout/hold parser (EN/ES/FR/DE) and restaurant booking confirmation detector (European + East Asian) with stall recovery.
- **L140:** **Product search** localizes to the user's **country**; **payment-provider popups** open inside the Bot's browser; cancelling checkout **revokes open linked-card approvals**; replacement order cards remain held after an unconfirmed checkout; **saved logins** match newer domain TLDs/suffixes.
  - *→ Underlying capability:* Country-localized commerce search, popup-window support for 3DS/wallet payment providers, linked-card approval revocation on cancel, and modern-TLD credential matching.
- **L141:** Outbound phone calls failing before connecting explicitly tell the user **nothing was dialed** and offer retry; answered calls where nobody spoke report **no transcript** rather than hallucinating dialogue.
  - *→ Underlying capability:* Pre-dial failure reporting and silence/empty-audio guard preventing ASR hallucination in call transcripts.
- **L142:** **Library saves capacity raised 10×** from 1,000 to **10,000 files**; secret redaction extends to **attached files** in addition to chat messages; **image descriptions** work reliably again.
  - *→ Underlying capability:* High-scale Library storage (10k files), attachment-level DLP/secret redaction, and vision/image description pipeline.
- **L143:** `[MULTI-BOT/BILLING]` Sharing a personal Bot in place succeeds on first try and refreshes immediately on joining a team; **Usage** displays when **auto top-up** pauses after card declines; **plugin sign-ins** explicitly indicate when **Client ID and Client Secret** are required; **Create address** requires a name field.
  - *→ Underlying capability:* In-place personal-to-team Bot sharing, billing auto top-up with decline pause state, custom OAuth plugin Client ID/Secret flow, and Vault/shipping address creation validation.
- **L144:** **Server-saved routines** load even when a Bot's computer is unresponsive; routine dialog close button stays clickable; sending a **Gmail draft** retries transient quota errors; **one-time check-in asks** no longer pollute **standing check-in rules**.
  - *→ Underlying capability:* Server-hosted routine metadata independent of VM availability, Gmail draft send retry, and strict separation between one-off check-in asks vs. standing proactive check-in instructions.
- **L145:** Paperclip-attached files in **Microsoft Teams channels** load with the sender's identity; **Slack searches** return **Team Bot mentions**; teammates' private chats with a Team Bot preserve **strict turn order** and check their connectors before falling back to browser automation; Bots retry a web page once on site-side network error.
  - *→ Underlying capability:* Teams channel attachment sender-scoped loading, Slack mention indexing for Team Bots, connector-first routing before browser fallback in teammate chats, and single-retry browser network recovery.

---

### Grok Bot 1.10.2 — Dec 10, 2026: *Settings redesign, check-ins, and Team Bots* (Includes 1.10.1) (29 bullets: 6 New, 11 Improved, 12 Fixed)

#### New (6)
- **L153:** `[MULTI-BOT/BILLING]` **Cross-team / Org-wide Team Bot sharing:** Team Bots can be shared with another specific team in the organization or with the entire organization.
- **L154:** **Standing proactive check-in instructions:** Users can configure standing rules for Bot-initiated messages — **what to raise, what to skip, how often to write, and the tone**.
- **L155:** **Background helper progress pings:** When a helper continues working in the background, the Bot sends a short progress update rather than going silent.
- **L156:** **Pre-sign-in existing-account check:** Before signing into a website for the first time, the Bot checks whether the user already has an account there and asks whether to use it or sign up for a new account.
- **L157:** **Slack video ingestion:** Videos shared in Slack by a linked teammate are saved so the Bot can **watch/analyze them**.
- **L158:** `[MULTI-BOT/BILLING]` **AWS plugin for Team Bots:** Accepts **AWS access key, secret, session token, and region**, enabling the Bot to execute AWS calls.

#### Improved (11)
- **L161:** **Settings window redesign:** Larger window with consolidated navigation — **Account** and **Bot** each get dedicated pages, **Updates** moved into **General**, and **Computer controls** moved into **Permissions**.
- **L162:** **Live restaurant availability & CJK dining support:** When asked for a table for a party/date, the Bot checks **live availability nearby** before recommending restaurants, and recognizes **Chinese, Japanese, and Korean** booking pages and confirmation screens.
- **L163:** **Full-opening multilingual phone calls:** When asked to place a phone call in another language, the Bot speaks that language for the **entire opening**.
- **L164:** **Richer shopping cards:** Shopping cards include an **"about" paragraph** and **several reasons/highlights** extracted from the full product listing.
- **L165:** **Precision routines:** Newly enabled **Gmail routines** ignore pre-existing mail from before activation; **one-off routines** scheduled for an exact minute fire **within seconds** of that minute.
- **L166:** **Dated web search & richer voice memory recall:** Web search results include **publication dates** so answers about dated content use the correct year; on a **voice call**, searching past chats returns **longer excerpts** of each match.
- **L167:** **Chunked connector approval review:** A connector call containing a long list of short items is reviewed in **chunks/parts**, prompting for user approval only when a specific part requires it.
- **L168:** **Clear model-unavailability errors:** When a requested model isn't available to the user, the refusal names the specific model; **Auto** model mode reports when it couldn't find any available model.
- **L169:** **Stripe Link payment state:** Clicking **Pay** on an order using **Link** displays **Confirm in Link** instead of re-prompting to pay.
- **L170:** **Automated PowerPoint QA:** After finishing a slide deck, the Bot inspects the `.pptx` file for errors and **auto-fixes them before sending**.
- **L171:** **Dynamic email draft attachment refresh:** When the Bot modifies a file attached to an unsent email draft, the **draft card is replaced with an updated card**.

#### Fixed (12)
- **L174:** When **Gmail quota** runs out, the Bot stops retrying and tells the user; an already-approved draft waits and retries; a routine's large Gmail call still completes.
  - *→ Underlying capability:* Gmail API quota-exhaustion detection with distinct behavior for interactive calls vs. user-approved sends vs. bulk routine calls.
- **L175:** A **Booked card** appears only after confirmed reservation (including after manual user sign-in and computer handback); confirmation screens are no longer misclassified as unfinished checkouts.
  - *→ Underlying capability:* **Booked card** confirmation gating across human-in-the-loop browser sign-in handoffs.
- **L176:** When an outbound phone call never starts, the Bot informs the user **nothing was dialed** and offers retry.
  - *→ Underlying capability:* Call initiation telemetry and retry offer.
- **L177:** After pressing **Pay** on an unconfirmed order, the Bot no longer auto-sends a duplicate order card; already-bought cart lines are never re-purchased; an **X Money card** automatically covers **tax or shipping variance up to 5% (clamped between $1 and $20)** above the approved total. <!-- allow-word: glossary -->
  - *→ Underlying capability:* Idempotent cart line-item purchasing, duplicate order-card suppression, and **X Money** bounded price-tolerance authorization (5%, $1–$20).
- **L178:** `[MULTI-BOT/BILLING]` Dashboard **Spend over time**, **Cost per output**, and **Routines** analytics load without timing out on merged teams and shared-credit teams; busy routines show true **run count** and **cost per run**.
  - *→ Underlying capability:* Team analytics dashboard with Spend over time, Cost per output, per-routine run count, and cost-per-run metrics.
- **L179:** `[MULTI-BOT/BILLING]` **Team connectors** route through the **team's network route**; **connect cards** auto-clear after sign-in; **Slack sign-in buttons** still appear after a reply; connectors unable to dynamically register (DCR) prompt for **Client ID and Client Secret**.
  - *→ Underlying capability:* Team-level network egress routing for connectors, auto-dismissing connect cards, and OAuth Dynamic Client Registration fallback to manual Client ID/Secret.
- **L180:** Outside Slack, replies render **human names instead of raw Slack `<@U...>` mention codes**; videos uploaded in Slack load even when **Slack auto-transcribed** them.
  - *→ Underlying capability:* Cross-channel Slack mention resolution and Slack-transcribed video ingestion.
- **L181:** **Email search** works again on older mailboxes, and unindexed emails remain searchable by **subject and body text**.
  - *→ Underlying capability:* Hybrid indexed + fallback subject/text email search across historical mailboxes.
- **L182:** `[MULTI-BOT/BILLING]` A teammate messaging a Team Bot falls back to the **default model** when the owner's model isn't available to them; Bots continue replying cleanly during **model failover**.
  - *→ Underlying capability:* Cross-seat model fallback and transparent mid-turn model failover.
- **L183:** **Tailscale** connectors and hosts route properly again; a Tailscale device **waiting for admin approval** is explicitly named on its card.
  - *→ Underlying capability:* Tailscale device-approval status card naming pending devices.
- **L184:** Before claiming inability, a Bot **consults Grok Bot's own docs**; asking whether check-ins cost money or saying yes to a usage offer triggers a **usage review**; the live **"working" status line** says `"sending"` or `"paying"` only once that exact action is occurring.
  - *→ Underlying capability:* Self-documentation lookup before refusal, interactive **usage review** flow, and phase-accurate action status verbs ("sending"/"paying").
- **L185:** Deleting a file frees **attachment quota space** so previously rejected sends succeed; Bots stop retrying unavailable **Google Slides imports** in an infinite loop.
  - *→ Underlying capability:* Per-chat/account attachment storage quota reclaimed on deletion, and Google Slides import loop-breaker.

---

### Grok Bot 1.10.0 — Dec 9, 2026: *Hidden Bots, animated pictures, app connecting* (35 bullets: 5 New, 9 Improved, 18 Fixed, 3 Removed)

#### New (5)
- **L191:** `[MULTI-BOT/BILLING]` **Hide/unhide Bots via drag-and-drop:** Drag a Bot onto **Hidden Bots** to hide it, or drag it back onto the active list to restore it.
- **L192:** **Animated custom Bot avatars:** A Bot with a custom profile picture **animates that picture** while working, thinking, and listening.
- **L193:** **Do Not Call (DNC) compliance:** The Bot refuses to dial phone numbers on the **Do Not Call list** and explains that the person asked not to be called.
- **L194:** `[MULTI-BOT/BILLING]` **Team Bot ownership transfer:** Team admins can transfer a Team Bot to a new owner via **Transfer ownership**, displaying a **Transferring** state while migrating.
- **L195:** `[MULTI-BOT/BILLING]` **Org-locked Private Inference:** When **Private Inference** is locked for a team or organization, every member is enforced onto it and enrollment modifications are refused.

#### Improved (9)
- **L198:** **Selective text copy across cards/pages:** Names, prices, figures, and content text on **Bot pages, places, events, and results** are selectable and copyable, while UI chrome (labels and controls) remains non-selectable.
- **L199:** **Blind single-item purchase auto-approve:** Auto-approved purchases can pay for a single-item order requested directly by the user **even without first viewing a product card**, subject to order and per-order spending limits; mismatched orders pause and wait for **Pay**.
- **L200:** **Connect apps UI refinements:** Taller **Connect** buttons, **Add a custom connector** shown only under the full catalog view, and admin-restricted connectors display a **Blocked by team admin** pill.
- **L201:** **Tailscale Accounts & short-name routing:** The Tailscale page lists **Accounts** (one row per usable tailnet), and the Bot's computer resolves **short hostnames** and **`100.x` Tailscale IPs**.
- **L202:** **Chat message chrome updates:** Replying shows a **compact quote chip** beside text; system notices consolidate into **one shared card with a Dismiss button**; the **quick reaction bar** uses larger emoji.
- **L203:** **In-app Page links & safe file downloads:** Page links inside files, the Library, routine instructions, or a Bot's knowledge open natively inside the app; saving Bot-sent files saves code as `.txt` and blocks disallowed file types *(later refined in 1.11.1 L136 to keep original names for HTML/SVG/XML/code)*.
- **L204:** **Batch inbox-cleanup card:** Asking to clean up an inbox always presents all suggested senders on **one multi-select checklist card** so the user can tick several at once.
- **L205:** **In-stock gating & restock alerts:** After product search, the Bot offers to buy only items reported **in stock**, and offers to **notify the user when a sold-out item comes back in stock**.
- **L206:** **Localized flight currencies & pre-ticket cancel card:** Flight search displays fares in the **user's currency**; requesting cancellation before ticket issuance shows a **cancel card** that waits for ticket issuance and then cancels for the displayed refund.

#### Fixed (18)
- **L209:** While scrolling chat, rich blocks (images, tables, lists, headings, code blocks) maintain proper vertical layout without overlapping the next message; an unrenderable message falls back to **`Couldn't render this`** without crashing the rest of the chat.
  - *→ Underlying capability:* Fault-isolated per-message renderer (`Couldn't render this` error boundary) and virtualized chat scroll layout for rich markdown/media blocks.
- **L210:** Switching accounts or signing out isolates active calls, actions, dialogs, toasts, voice picks, teams, and tool permissions so nothing leaks across accounts.
  - *→ Underlying capability:* Multi-account session isolation across voice calls, tool permissions, teams, and UI state.
- **L211:** When Bot computer live view is unavailable, the **Computer tab** says **`Bot's computer view isn't available`** instead of offering **Wake**; opening a waking computer clears stale unreachable banners; a busy screen offers **Cancel**.
  - *→ Underlying capability:* Computer-tab permission/availability state machine with Wake/Cancel controls.
- **L212:** Checking out or returning to chat from **Cart** navigates back to the chat; paid cart lines clear upon replacement order placement; failed **Pay** prompts retry or **`Check price again`**.
  - *→ Underlying capability:* In-chat shopping cart navigation, replacement-order cart clearing, and price re-verification on Pay failure.
- **L213:** Restaurant booking marks a reservation complete only after seeing confirmation, checks for an existing confirmation before resubmitting, and **prompts the user for payment** when a restaurant requires a card or deposit.
  - *→ Underlying capability:* Idempotent restaurant reservation confirmation and credit-card/deposit handoff.
- **L214:** When a saved flight fare expires, **Book** re-searches while preserving the same flight and fare; flight cancellation retries transient airline errors; voidable tickets surface a **refund card**.
  - *→ Underlying capability:* Auto-reprice flight booking, transient-error airline cancellation retry, and **24-hour/voidable ticket refund card**.
- **L215:** An **X Money** payment approved in the **X app** after the Bot's wait window timed out still completes, and the Bot notifies the user.
  - *→ Underlying capability:* Asynchronous webhook/callback completion for X Money external-app payment approvals.
- **L216:** Slow-loading images (e.g., while Bot's computer wakes) display **`Couldn't load image`** with **Retry** and load once the VM is ready.
  - *→ Underlying capability:* Retryable image attachments served lazily from a sleeping Bot VM.
- **L217:** Bot computer no longer freezes when its system log fills; chats with very large messages still open and receive replies; when a website blocks the Bot's browser, it **clears that site's bot-check cookies and reloads once**.
  - *→ Underlying capability:* VM log-rotation/disk-full resilience, huge-message chat rendering, and automated anti-bot cookie reset + single reload.
- **L218:** Saving files on slow networks completes instead of failing with `Couldn't save this file`; refused image saves consistently show `Couldn't save this file`.
  - *→ Underlying capability:* Slow-network resilient file download/save pipeline.
- **L219:** Opening **Connect apps** auto-focuses its search box; renaming a connector account reflects immediately; rejected OAuth sign-ins display **`Authentication failed`** plus the exact reason.
  - *→ Underlying capability:* Multi-account connector naming/renaming, immediate search focus, and descriptive OAuth error reporting.
- **L220:** Hostnames known only to **tailnet nameservers or search domains** resolve on the Bot's computer; completing Tailscale sign-in shows **`All set! Feel free to return to Grok Bot`**.
  - *→ Underlying capability:* Tailnet custom DNS / search-domain resolution inside Bot VM.
- **L221:** Failed routine runs record **`failed`** in run history (not stuck `running`); routine runs wait for **helper** results before reporting; scheduled automations wait longer for connectors to initialize. <!-- allow-word: glossary -->
  - *→ Underlying capability:* Routine run-history status tracking, routine-to-helper synchronization barrier, and connector-warmup grace window on scheduled runs.
- **L222:** In meetings, the Bot's synthesized voice plays smoothly without chopping; **post-meeting reports** explicitly list what the Bot **didn't do and why** instead of conflating those items under **Next Steps**.
  - *→ Underlying capability:* Live meeting TTS audio streaming and structured post-meeting reports with explicit Next Steps vs. uncompleted-actions audit.
- **L223:** On Bot-placed phone calls, the **live transcript** and **Take over** button appear immediately on connect; during voice calls, the call bar controls and Bot avatar revert to their proper size.
  - *→ Underlying capability:* Real-time outbound call live transcript and one-click human **Take over** handoff.
- **L224:** Per-Bot **Notifications** toggle persists across reloads; mouse **Back/Forward** buttons navigate inside an open dialog rather than switching the underlying Bot.
  - *→ Underlying capability:* Per-Bot notification preferences and modal-aware mouse history navigation.
- **L225:** When unable to post to **Slack**, the Bot reports nothing was sent rather than claiming success; a teammate's response to a **helper's approval card** routes back to that helper.
  - *→ Underlying capability:* Honest Slack delivery failure reporting and teammate-to-helper approval routing.
- **L226:** On **MDM / organization-managed phones**, sign-in enforces the org's **device sign-in policy**; **pull request cards on mobile** display **live merge status**.
  - *→ Underlying capability:* Enterprise mobile MDM sign-in policy enforcement and live-updating mobile PR cards.

#### Removed (3)
- **L229:** `[MULTI-BOT/BILLING]` An unconnected **Personal tailnet** is hidden from the Tailscale page when the user's team has a **company tailnet**.
  - *→ Underlying capability:* Company-tailnet precedence in Tailscale account UI.
- **L230:** When starting or referencing a **cloud agent**, the Bot now sends a **named link** instead of a full **card**.
  - *→ Underlying capability:* Compact link representation for cloud agent launches/mentions (replacing heavier cloud-agent cards).
- **L231:** `[MULTI-BOT/BILLING]` **Private Inference** is restricted solely to organization-enrolled members, and enrolled members cannot opt back into standard models.
  - *→ Underlying capability:* Strict org-enforced Private Inference policy with no self-service downgrade.

---

### Grok Bot 1.9.0 — Dec 8, 2026: *In-chat cart, flight details, and Connect apps* (Includes 1.8.0) (65 bullets: 4 New, 26 Improved, 35 Fixed)

#### New (4)
- **L239:** **In-chat Shopping Cart:** Product cards add **Add to cart**; non-empty carts show a **Cart button with item count** in the chat header; Cart groups items **by store**; **Checkout** triggers Bot checkout; menus offer **Clear cart**, **Remove**, and **Cancel checkout**.
- **L240:** **Changelog** link added to the account menu.
- **L241:** **Outlook `.eml` export:** With Outlook connected, the Bot can save an entire email message as an **`.eml` file**.
- **L242:** **Trusted CA certificates:** Under `Settings → Computer` *(moved to Permissions in 1.10.2 L161)*, users can add/remove custom **Certificate Authorities** trusted by both the **Bot's computer** and **connectors** (enterprise TLS/MITM proxy / internal PKI support).

#### Improved (26)
- **L245:** **Flight fare rules & non-jumping expansion:** Flight details explicitly state bag and change rules (e.g., `No change fee`) instead of "rules not given"; searches can surface fares matching requested bags/changes; **More flights** expands without scroll-jumping the chat.
- **L246:** **Fallback flight seller lookup:** When no airline website is on record for a fare, the Bot looks up sellers by **flight number** and asks user confirmation before booking there.
- **L247:** **Morphing voice-call header bar:** Starting a voice call expands out of the **Bot's name pill** in the chat header into a unified bar showing the Bot's picture and call controls, and collapses back into the pill on hang-up.
- **L248:** **Connect apps live states:** `View all` on **Recommended for you** filters in place; every row under **Installed** displays its live status (`Connected`, `Blocked by team admin`, etc.); rows show **`Connecting…`** while browser OAuth is active.
- **L249:** **Connect apps visual polish:** Connected apps show a gray **Connected** badge with checkmark; connector pages remove the **Share** button; failed connections display **`Couldn't connect`** instead of `Error`.
- **L250:** **Inline routine instructions:** Routine instructions expand/collapse inline with **Show more / Show less** instead of opening in a floating card.
- **L251:** **Human-readable Slack routines:** Routine filters and instructions resolve **Slack users and channels by display name**.
- **L252:** **Searchable Timezone picker:** In `Settings → Bot`, each timezone row shows **GMT offset, zone name, and a city**, and **Search timezone** matches by city or offset.
- **L253:** **Weather card upgrades:** Selecting a day updates immediately, hovering an hour displays its **chance of rain**, and the card is more compact.
- **L254:** **Place page & category polish:** Place pages group **Call, Website, and Directions** together; place cards label broader categories (e.g., **Lodging**).
- **L255:** **Pane width reset:** Double-clicking the divider of the **sidebar** or **Bot details pane** resets it to default width.
- **L256:** **Theme-matched media lightbox:** Full-screen image/video previews follow the app's **light or dark theme** rather than forcing a dark backdrop.
- **L257:** **Offline states:** When offline, Settings and Connect apps display **`Offline`** or **`Available when you're back online`** instead of infinite spinners.
- **L258:** **Startup recovery buttons:** `Couldn't start Grok Bot` screen adds **Reload** alongside **Try again**; Bot computer startup failure screen offers **Try again**.
- **L259:** **Network-blocked computer screen notice:** When a corporate/local network blocks live computer screen streaming, the pane explains it is blocked on this network, will auto-recover on switching networks, and offers **Retry**.
- **L260:** **Pending-Bot message queue:** While a newly created Bot is still provisioning, queued messages display their attached images/files, show **`Sending…`**, and offer **Cancel**.
- **L261:** **Responsive Settings rail:** Below **640px** window width, Settings navigation collapses into an **icon rail**.
- **L262:** **Slack outbound footer link:** Replies posted by the Bot to Slack display an understated clickable line underneath (`Sent to Slack` or `Sent to #<channel>` for public channels) that deep-links to the Slack message, replacing the inline Slack pill.
- **L263:** `[MULTI-BOT/BILLING]` **Bot-to-Bot chaining & loop cap:** A Team Bot queried by another Bot can reply to a Team Bot the user already chats with; **Bot-to-Bot conversations auto-stop after 20 messages** to prevent infinite loops.
- **L264:** `[MULTI-BOT/BILLING]` **Team Bot search ranking:** In Search, unadded Team Bots rank **shared-with-you first**, then by **usage popularity**.
- **L265:** **Profile Shared connectors rows:** In a Bot's profile, **Shared connectors** render in the same row style as Connect apps with a trailing checkmark for already-attached connectors.
- **L266:** **Universal connector app cards:** Interactive **app cards from connectors** render in chat for **any connector that provides one** (removing the hardcoded allowlist of connectors).
- **L267:** **Auto-review site attribution:** Auto-review approval cards explicitly name the **website** where the action occurs.
- **L268:** **Vault payment settings pointer:** Asking how to enable automatic purchase approvals directs users to `Settings → Vault → Payments → Confirm purchases`.
- **L269:** **Personal Tailscale chat scoping:** On a user's own Bot computer, their personal Tailscale network works in every chat **except group chats**, including DMs with the team's Team Bots.
- **L270:** **Tailscale Sign out:** `Settings → Computer` adds a **Sign out** action on Tailscale rows.

#### Fixed (35)
- **L273:** **Copy** in a message's More menu copies only the **highlighted selection** if text is selected, or the entire message otherwise.
  - *→ Underlying capability:* Selection-aware message Copy action.
- **L274:** **IME composition safety:** While composing CJK/accented characters via an Input Method Editor, `Enter` and arrow keys do not submit messages or move highlights.
  - *→ Underlying capability:* International IME composition support in chat composer.
- **L275:** Dropped voice calls **auto-redial the same conversation**; opening greeting uses the configured **voice language**; spoken call replies stay on the call instead of leaking into text chat.
  - *→ Underlying capability:* Resilient voice-call auto-reconnect, localized voice greeting, and voice/text output separation.
- **L276:** Cancelling **voice dictation** before speaking returns cleanly to the message box without getting stuck on `Transcribing…`.
  - *→ Underlying capability:* Clean empty-dictation cancellation.
- **L277:** **Quote pills** in the composer survive hiding/re-showing the composer box.
  - *→ Underlying capability:* Persistent composer quote pills.
- **L278:** Light/dark **theme toggle** switches colors instantaneously without laggy fade transitions.
  - *→ Underlying capability:* Instant light/dark theme switching.
- **L279:** Visible **keyboard focus rings** restored on `Find in chat`, `Connect apps` search, and in-chat choice fields.
  - *→ Underlying capability:* Keyboard accessibility / focus-ring styling and in-chat Find.
- **L280:** **Command palette** arrow-key navigation highlights only the single active row.
  - *→ Underlying capability:* Desktop **Command Palette** keyboard navigation.
- **L281:** Dark mode readability fixed for the **`New messages`** pill.
  - *→ Underlying capability:* Unread `New messages` jump pill.
- **L282:** In short windows, **Purchase**, **Invite**, and **Add Bot template** dialogs pin action buttons and scroll body content; busy dialogs (e.g., **Import from CSV** while importing) resist accidental click-outside dismissal.
  - *→ Underlying capability:* Scrollable sticky-footer modals, **Bot templates**, and **Import from CSV** flow with modal-lock while busy.
- **L283:** While interactively controlling the **Bot's computer**, arrow keys stay captured inside the remote screen; view failures show **`Can't show the Bot's computer`** with **Retry**.
  - *→ Underlying capability:* Interactive remote-desktop keyboard capture for the Bot VM screen.
- **L284:** Downloading/saving Bot-sent files retries stalled chunks instead of aborting.
  - *→ Underlying capability:* Chunked resumable file transfer from Bot.
- **L285:** Local computers display their OS hostname **without `.local` suffix**.
  - *→ Underlying capability:* Friendly mDNS/OS hostname display for connected local computers.
- **L286:** When Settings fails to fetch computer update status, it shows **`Couldn't load computer update status`** with **Try again**.
  - *→ Underlying capability:* Bot computer image/version update status checker in Settings.
- **L287:** Unsaved edits on a **skill page** persist when switching chats or opening Settings; closing prompts **`Discard changes?`**.
  - *→ Underlying capability:* Editable user Skill pages with dirty-state retention and discard confirmation.
- **L288:** Manual user edits to a skill are **preserved** when the Bot next updates that skill.
  - *→ Underlying capability:* Collaborative human+Bot skill editing without clobbering manual edits.
- **L289:** **Private skills** loading times out cleanly at **30 seconds** if the Bot's computer is unreachable, showing **`Couldn't load skills`** with **Try again**.
  - *→ Underlying capability:* Private skills stored on Bot computer (later supplemented with server library fallback in 1.11.1 L132).
- **L290:** A personal Bot's **Library** lists saved files even for users with **no team**.
  - *→ Underlying capability:* Teamless personal-account Library file storage.
- **L291:** **Copy image** works on pictures embedded inside a **Page**.
  - *→ Underlying capability:* Context-menu image copy inside interactive Pages.
- **L292:** Removing an app in **Connect apps** cancels any in-flight OAuth sign-in for it.
  - *→ Underlying capability:* Clean teardown of pending OAuth flows on connector removal.
- **L293:** Unconnected connectors display **Connect** prominently at top and hide the **Accounts** section until first sign-in.
  - *→ Underlying capability:* Progressive disclosure in connector detail pages.
- **L294:** When a connector's OAuth server explicitly rejects Grok Bot, the UI surfaces that refusal reason instead of a generic error.
  - *→ Underlying capability:* Granular OAuth provider refusal diagnostics.
- **L295:** In the details pane, a **routine's enable/disable toggle** serializes one change at a time and shows a busy state until saved.
  - *→ Underlying capability:* Race-free routine toggle in Bot details pane.
- **L296:** Routines suppress duplicate **"connect account again"** warnings if a connect card for that account was recently posted.
  - *→ Underlying capability:* Re-auth notification deduplication for routines.
- **L297:** Event-listening routines encountering **429 rate limits or 5xx server errors** from a connected app back off and retry instead of pausing as broken.
  - *→ Underlying capability:* Transient error backoff for connected-app routine listeners.
- **L298:** Polling/watching routines do not drop items when more items arrive than fit in a single check page/batch.
  - *→ Underlying capability:* Paginated/cursor-safe connected-app watch routines.
- **L299:** Duplicate **Slack** webhook deliveries trigger only **one** routine run; HTML-special characters (`<`, `>`, `&`) typed in Slack arrive uncorrupted at the Bot.
  - *→ Underlying capability:* Idempotent Slack event-trigger deduplication and unescaped Slack text parsing.
- **L300:** Routines listening in **Slack** or **Microsoft Teams** no longer display a distracting "working" status in threads where the Bot hasn't posted or been tagged.
  - *→ Underlying capability:* Quiet background listening for Slack/Teams trigger routines.
- **L301:** **Approval cards** for saving **binary / non-text files** display **path, size, and MIME/file type** instead of dumping raw binary bytes.
  - *→ Underlying capability:* Safe metadata preview on file-write approval cards for binary files.
- **L302:** `[MULTI-BOT/BILLING]` Failed teammate invites keep the **Invite teammates** dialog open with `Couldn't set up your team. Try again.`; failed invite link creation shows `Couldn't get an invite link.`.
  - *→ Underlying capability:* Resilient team onboarding & invite-link modal error states.
- **L303:** Failed order **receipts** surface the concise decline/error reason returned by the **store or bank**.
  - *→ Underlying capability:* Structured failed-order receipts with merchant/issuer reason codes.
- **L304:** Shopping cards filter out website favicons/icons mistaken for product photos; **shipment tracking updates** still deliver even when repeating an existing tracking URL.
  - *→ Underlying capability:* Product image quality filter and ongoing post-purchase shipment tracking notifications.
- **L305:** Product lists priced in **non-symbol currencies** (e.g., `kr`, `CHF`) render properly as **product cards**.
  - *→ Underlying capability:* International currency parsing for product cards.
- **L306:** **Buy now** offers the opt-in prompt for automatic future purchase approvals **only for USD prices**.
  - *→ Underlying capability:* USD-scoped auto-approve onboarding gate on Buy now.
- **L307:** **Phone call cards** resume auto-scrolling with new transcript lines after the user scrolls up briefly and stops.
  - *→ Underlying capability:* Smart sticky auto-scroll on live phone call transcript cards.

---

### Grok Bot 1.7.0 — Dec 3, 2026: *Pages updates, routine dialog, and saved logins* (61 bullets: 12 New, 23 Improved, 26 Fixed)

#### New (12)
- **L313:** **Inline Page commenting & batch edits:** Click or highlight any element on a **Page** to leave comments; submit multiple comments at once so the Bot edits each exact spot without verbal chat descriptions.
- **L314:** **Live-data Pages:** Pages dynamically pull **live data from connected apps** on open — always current without prompting the Bot to regenerate.
- **L315:** **Per-viewer personalized Pages:** Each team member opening a shared Page sees **their own data from their own connected apps**, enabling one shared Page template to serve an entire team.
- **L316:** **Page routine buttons:** Embed buttons directly inside a Page that **trigger a Bot's routines** (e.g., follow up on every overdue invoice), launching full workflows from the Page.
- **L317:** **Page connected-app action buttons:** Embed buttons on a Page that execute an **action in a connected app** (e.g., sending a reviewed message) after user confirmation.
- **L318:** **Per-Page one-time permission grant:** The first time a Page reads, mutates, or runs an action in a connected app, it asks the user once for that Page.
- **L319:** **D3 and three.js in Pages:** Pages support **D3** and **three.js** for rich data visualizations, maps, and interactive 3D scenes.
- **L320:** **Rich visual Page branding:** Embed **photos, screenshots, generated images, and brand colors** into shareable Pages.
- **L321:** `[MULTI-BOT/BILLING]` **Enterprise Pages:** Pages enabled for **Enterprise** teams.
- **L322:** **Dedicated Routine Dialog:** Routines open in a structured modal showing routine title, `Active` / `Paused` status subtitle, and ordered footer actions (`Delete`, `Pause`/`Resume`, `Edit`) gated by permissions (`Edit` shown for owned personal Bots).
- **L323:** **Autonomous saved-login autofill in routines:** A routine on a user's own **unshared** Bot can auto-fill **saved logins** on matching sites in **read-only credential mode** (never modifying stored credentials).
- **L324:** `[MULTI-BOT/BILLING]` **Team Bot Analytics expansion:** Alongside **Hours saved**, Team Bot Analytics adds **Unique users** and **New users** metric cards.

#### Improved (23)
- **L327:** **Data-only Page updates by routines:** Routines refresh a Page by updating **only numbers and rows**, preserving the user's custom layout.
- **L328:** **Batched & self-healing Page edits:** Bots batch edits to Pages and automatically recover from failed edit operations.
- **L329:** **Non-blocking required updates:** Required app updates no longer lock the entire window behind a blocking `Update required` wall; the app stays usable with banners in the sidebar and Settings.
- **L330:** **Deferred routine-purchase CTA:** On a routine's purchase approval card, the approve button clearly reads **`Buy then`** (distinguishing future conditional purchase approval from immediate `Pay`). <!-- allow-word: glossary -->
- **L331:** **Pre-order checkout settlement:** Before presenting an order card, the Bot resolves all required checkout fields, computes the **final total**, and applies the **paying card's billing address**. <!-- allow-word: glossary -->
- **L332:** **Payment-method fidelity:** Clicking **Pay** charges strictly the card or wallet named on the Pay button; if that method fails, the Bot emits a fresh order card. <!-- allow-word: glossary -->
- **L333:** **Bank-check / 3DS / OTP failure handling:** After a bank verification fails, the Bot waits for the user to click **Pay** on a new order card before retrying; if a verification code is rejected, it asks for a new code. <!-- allow-word: glossary -->
- **L334:** **Vault PII autofill before prompting:** Before asking in chat for name, address, phone number, or email required by a webpage, the Bot fills what **Vault** already stores and asks only for missing fields.
- **L335:** **Hotels & rental cars comparison:** Bots can compare **up to 3 hotels or rental cars** inline from a card with prices.
- **L336:** **Reply-aligned hotels card ordering:** Hotels cards rank properties explicitly named in the Bot's reply first, followed by remaining search results.
- **L337:** **Simplified places rows:** Each row in a places list is a single clickable button opening the place's page (removing cluttered icon buttons); clicking the address opens it on a map in the browser.
- **L338:** **Marketplace seller attribution:** Third-party marketplace sellers display beneath the store name in **Where to buy** and on the **Sold by** row whenever different from the storefront.
- **L339:** **Full-row inline cards:** Cards inside replies (weather, link list, verification, etc.) sit on their own dedicated row while adjacent message text retains its own actions (e.g., `Add reaction`).
- **L340:** **Localized Pages:** Pages localize rendered text, numbers, dates, loading states, and error notices to the app language; web-opened Pages localize their chrome to the **reader's browser language**.
- **L341:** **Leaner Trip Pages:** Trip Pages omit empty placeholder summary lines and include stay/drive rows only when requested.
- **L342:** **Immediate Library search:** Opening the **Library tab** displays a search bar directly above files (replacing the extra header search icon click).
- **L343:** **Pre-checked Tailscale connect card:** When asked to connect Tailscale, the Bot inspects current connection status first before offering a connect card.
- **L344:** **Tailscale page hierarchy:** Lists **Accounts** first and labels the default row **`Personal tailnet`**.
- **L345:** **SharePoint setup diagnostics:** When **SharePoint** cannot be added, its plugin page gives the exact blocker: `Needs a team`, `Not set up for your team`, or `Team setup unfinished`.
- **L346:** **Cross-platform shortcut labels & narrow layout:** Windows and Linux show `Ctrl`, `Alt`, `Shift` (instead of macOS symbols) in tooltips and the command palette; the **Keyboard shortcuts sheet** collapses to 1 column in narrow windows.
- **L347:** **Bot settings consolidation:** `Language` moves inside the **Voice popover** rather than occupying a standalone row.
- **L348:** **Shared connectors fallback avatars & tooltips:** Team plugins lacking logos render a colored initial letter; truncated titles display in full on hover.
- **L349:** `[MULTI-BOT/BILLING]` **Team Bots window sticky header:** Shorter sticky top bar appears on scroll, and `View all` aligns cleanly with row buttons.

#### Fixed (26)
- **L352:** On voice calls, **pauses up to 5 seconds** stay merged into a single speech bubble.
  - *→ Underlying capability:* 5-second VAD/turn-segmentation tolerance on live voice calls.
- **L353:** Windows desktop chat no longer turns blank on window maximize or resize.
  - *→ Underlying capability:* Windows Electron/desktop viewport resize stability.
- **L354:** Dark mode contrast fixed for white-on-white text and the **Sign in** button.
  - *→ Underlying capability:* Dark-mode theme parity across auth and chat UI.
- **L355:** Routine dialog's **Instructions card** stays bounded inside short windows with internal scrolling.
  - *→ Underlying capability:* Responsive scrolling routine instructions modal.
- **L356:** Resuming a paused routine computes a **future next-run timestamp** rather than a stale past time.
  - *→ Underlying capability:* Routine scheduler next-run recalculation on resume.
- **L357:** A routine can **self-delete** during its own execution when instructed to.
  - *→ Underlying capability:* Self-terminating/ephemeral routines.
- **L358:** Company Tailscale devices cycle cleanly through **`Connecting…`** → **`Joining`** → **`Couldn't connect` + `Retry`** if stalled.
  - *→ Underlying capability:* Explicit Tailscale company-device join state machine.
- **L359:** Tailscale remains `Connected` while idle; expired company devices state they expired and **Connect** re-authenticates without requiring fresh admin approval.
  - *→ Underlying capability:* Persistent Tailscale idle sessions and approval-free re-auth for expired company devices.
- **L360:** Unloadable Pages display **`This page could not be loaded.`** with **Try again**.
  - *→ Underlying capability:* Retryable Page load error state.
- **L361:** The **Page share sheet** no longer shifts horizontally when searching for people.
  - *→ Underlying capability:* People-picker sharing sheet on Pages.
- **L362:** On macOS, files saved from chat appear visibly in **Finder** rather than staying hidden.
  - *→ Underlying capability:* macOS Finder-visible chat file downloads.
- **L363:** Custom dragged **sidebar width** persists across app restarts.
  - *→ Underlying capability:* Persisted desktop layout preferences.
- **L364:** Holding/pressing **Escape** dismisses **one UI layer at a time** across dialogs, Connect apps search, and the chat prompt.
  - *→ Underlying capability:* Layered Escape-key focus stack.
- **L365:** **LaTeX/math formulas** in Bot messages keep symbols like `∇` (nabla) and `ρ` (rho) inline instead of breaking onto separate lines.
  - *→ Underlying capability:* Inline math/formula rendering in chat markdown.
- **L366:** An **`@mention`** nested inside **bold or italic** formatting renders properly as a mention chip.
  - *→ Underlying capability:* Markdown-aware `@mention` chip parser.
- **L367:** Voice **Speed slider** no longer jumps/bobs while dragging.
  - *→ Underlying capability:* Smooth continuous drag on voice playback speed control.
- **L368:** After a user manually signs in on the **Bot's computer** and hands control back, the Bot resumes on the **exact browser tab** the user was on.
  - *→ Underlying capability:* Active-tab handback synchronization between human takeover and Bot browser automation.
- **L369:** When the Bot computer's screen fails to start, the Bot prompts the user to run **`Update Bot's computer`** and reassures them that **files and logins are preserved**.
  - *→ Underlying capability:* Non-destructive `Update Bot's computer` VM image upgrade preserving persisted user files and logins.
- **L370:** Copying large files from the Bot's computer to the user's machine over slow connections completes instead of timing out at 2 minutes.
  - *→ Underlying capability:* Long-timeout Bot-VM-to-local file transfer.
- **L371:** Opening/closing a **product card** no longer flashes a blank image or gray placeholder frame.
  - *→ Underlying capability:* Preloaded/transition-smooth product card lightbox.
- **L372:** Every **card expiry field** auto-inserts the slash while typing (`1227` → `12 / 27`).
  - *→ Underlying capability:* Masked payment card input formatting in Vault/Secure Forms.
- **L373:** Starting a markdown list or blockquote right after an **`Add to chat` quote pill** preserves both the pill and typed text.
  - *→ Underlying capability:* `Add to chat` inline quote-pill workflow compatible with markdown shortcuts.
- **L374:** `[MULTI-BOT/BILLING]` In **Usage & billing**, invalid **Fixed on-demand monthly limits** explain the exact validation error (e.g., `< $1` or misplaced commas).
  - *→ Underlying capability:* Fixed on-demand monthly spend cap input validation.
- **L375:** Connector **app cards** load even when the connector's base URL has a trailing slash, and no longer leave a tall blank gap after moving the window to another monitor/display.
  - *→ Underlying capability:* Multi-monitor-safe embedded connector app-card iframe/webview sizing.
- **L376:** A **skill name** manually edited by the user is preserved across subsequent Bot edits to that skill.
  - *→ Underlying capability:* Immutable user-chosen skill titles during Bot skill updates.
- **L377:** On **Linux**, non-package-managed `/opt` installs show `Updates aren't available on this platform` instead of broken package update prompts; `apt`/`dnf`-updated installs are no longer falsely flagged `Update required` based on age.
  - *→ Underlying capability:* Native Linux desktop distribution supporting `apt`, `dnf`, and standalone `/opt` installs with package-manager-aware update detection.

---

### Grok Bot 1.6.0 — Dec 1, 2026: *Steadier routines and voice calls* (Includes 1.5.0) (26 bullets: 1 New, 8 Improved, 17 Fixed)

#### New (1)
- **L385:** **Gmail routine trigger fallback:** When a routine's **Gmail trigger** cannot read mail, the Bot either prompts the user to connect Gmail or migrates the routine to a **watch** or **schedule** that polls mail instead.

#### Improved (8)
- **L388:** **Voice speed & card styling:** Voice **Speed slider** (in Bot settings and live calls) snaps to **quarter steps from `0.5x` to `2.0x`**; unselected voice cards use a lighter outline.
- **L389:** **Voice-call-to-chat artifact delivery & first-person speech:** During a voice call, requests to leave text, code, or a draft in chat are **written directly into chat and only briefly confirmed aloud**; the Bot speaks in the **first person**.
- **L390:** **Cleaner watch summaries:** When saving a **watch** on a connected app or webpage, the Bot states **what it watches** and omits internal polling-frequency details.
- **L391:** **Google Docs/Sheets/Slides OAuth validation:** Connecting Google Docs, Sheets, or Slides requests the account's **email address**, and unticking that product's required permission scope is rejected with a clear prompt to reconnect.
- **L392:** **Semantic Secure Form titles:** **Secure Form** headings name the **credential/data type** (e.g., `Payment card`) instead of the merchant/seller name.
- **L393:** **Rain forecast & spreadsheet viewer polish:** Rain forecast keeps each day's rainfall on one line and plots **hourly chance of rain**; the **built-in spreadsheet viewer** aligns sheet tabs flush inside the toolbar.
- **L394:** **Menu, About dialog & split buttons:** Account menu reads `Sign out`; **About** dialog consolidates `Privacy Policy`, `Terms of Service`, and `Grok Bot Terms`; split buttons render lighter dividers.
- **L395:** **Connect apps error recovery:** When Connect apps fails to load, the dialog retains its title and displays **Try again**.

#### Fixed (17)
- **L398:** After a voice call ends, the Bot can read the **entire call transcript — including the middle of long calls** — from the main text chat.
  - *→ Underlying capability:* Full-length voice call transcript memory accessible from main chat.
- **L399:** A routine whose webpage stays blocked **pauses with a notice** while its **other sources continue reporting changes**; changes arriving during a **cooldown** are queued and reported once the cooldown finishes.
  - *→ Underlying capability:* Multi-source routines with per-source fault isolation and deferred post-cooldown change delivery.
- **L400:** Routines on a personal Bot check connected apps under the **team context where the routine was saved**; routines with unfinished setup or **zero reads for 24 hours** auto-pause and notify the user.
  - *→ Underlying capability:* Team-scoped connector binding on personal routines and dead-man/no-data 24h auto-pause.
- **L401:** `[MULTI-BOT/BILLING]` Sharing a personal Bot with a team automatically **disables its personal routines** and notifies the owner in their private chat.
  - *→ Underlying capability:* Safety guardrail preventing personal routines from leaking/running unexpectedly upon Bot-to-team sharing.
- **L402:** Asking a Bot to **list its routines** queries live routine storage instead of hallucinating from conversational memory.
  - *→ Underlying capability:* Authoritative tool-backed routine listing.
- **L403:** When a saved card was approved but the checkout total cannot be confirmed, the Bot states **nothing was paid or placed** and offers **Tap Pay**; reports mentioning a wallet no longer inject bogus `"finish in the app"` lines into purchase cards.
  - *→ Underlying capability:* Checkout-total confirmation gate before reporting payment completion.
- **L404:** **Product search** filters out dead listings that lack a real product page URL.
  - *→ Underlying capability:* Product-URL validity filtering in shopping search.
- **L405:** **Safe hotel/stay modification:** When moving a stay, the Bot **keeps the existing reservation intact** until the replacement booking is confirmed at the user-approved total.
  - *→ Underlying capability:* Atomic swap-on-confirm travel reservation rebooking.
- **L406:** With **`Route traffic through this computer`** enabled, expired tunnel/auth tokens auto-refresh so the Bot computer's network self-heals; if an **admin locked** that setting, the Bot explains it is admin-controlled.
  - *→ Underlying capability:* Local-desktop network proxy (`Route traffic through this computer`) with self-healing token refresh and enterprise admin policy lock.
- **L407:** Newly created accounts reliably finish **Bot computer** cold provisioning.
  - *→ Underlying capability:* Automatic Bot VM provisioning on new user signup.
- **L408:** After a connection drop to a Bot computer, an idle Bot accurately reflects **`idle`** in chat and sidebar instead of stuck `working`.
  - *→ Underlying capability:* Server-authoritative idle/working reconciliation after VM disconnect.
- **L409:** Chat link previews decode page titles correctly even for webpages declaring **legacy character encodings** (non-UTF-8).
  - *→ Underlying capability:* Charset-aware web link unfurling.
- **L410:** Chats containing a **single huge unbroken line** open without UI freeze, and the first **code block** renders at its proper width from frame one.
  - *→ Underlying capability:* Non-blocking long-line markdown wrapping and stable code-block layout.
- **L411:** **Past-chat search** finds short **CJK (Chinese, Japanese, Korean)** terms; historical cards read by the Bot preserve more detail about **which option the user picked**.
  - *→ Underlying capability:* CJK-tokenized past-chat full-text search and richer persisted user-selection history on interactive cards.
- **L412:** Asking the Bot to turn off drafts points the user to **`Disable drafts for Bot`** in the menu next to **Send**.
  - *→ Underlying capability:* Per-Bot **drafts** feature (send-menu toggle: `Disable drafts for Bot`).
- **L413:** `[MULTI-BOT/BILLING]` A Bot **created by another Bot** appears in the sidebar immediately.
  - *→ Underlying capability:* Programmatic Bot-creates-Bot capability with real-time sidebar sync.
- **L414:** A chat hitting the **maximum context/length limit** halts cleanly at that point instead of re-running the entire turn from scratch.
  - *→ Underlying capability:* Graceful context-limit termination without wasteful turn restarts.

---

## 3. Categorized Synthesis Across All 14 Domains

### 3.1 Cards & Rich UI
Grok Bot treats structured interactive cards and rich interactive **Pages** as first-class primitives across chat and standalone views:
- **App & Builder Cards:** **Publish card** (L23), **App secrets card** with generated passwords for protected public apps (L23, L32), **Cloud agent question card** (L55), **Coding run row** (L136), **Pull request cards** with live merge status on mobile (L226). *(Note: Cloud agent launch cards were replaced with named links in 1.10.0 L230.)*
- **Commerce & Finance Cards:** **Product / Shopping cards** with "about" paragraph, highlights/reasons, Add to cart, stock gating, non-symbol currency support (`kr`, `CHF`), marketplace `Sold by` / `Where to buy`, and **Similar** + **Pairs well with** rows (L44, L164, L205, L239, L304, L305, L338, L371); **Purchase / Order cards** (`Pay`, `Buy then` for routines, `Confirm in Link`, `Check price again`, replacement order cards, 24h TTL, full title wrapping, failed order receipts) (L45, L120, L136, L140, L169, L177, L212, L303, L330–L333, L403); **X Money & Shop Pay cards** (L93, L177, L215); **Finance transaction & spending cards** with up to 5 simultaneous category filters (L121).
- **Travel, Dining, Events & Places Cards:** **Flight cards** (bag/change rules, More flights without scroll jump, fare comparison notes, localized currency) + **Flight cancel / refund cards** (pre-ticket wait-and-cancel, voidable ticket refund) (L206, L214, L245); **Hotels & Rental Cars cards** (inline 3-item comparison with prices, reply-aligned ordering) (L335–L336); **Booked card** (confirmed restaurant reservations) (L175); **Movie & Event cards** (auto-filled synopsis, cast, director, runtime, rating, banner; up to 96 start times/venue with `Show all` >8) (L34); **Places list & Place pages** (single-click row, Call/Website/Directions grouped, map link, expanded categories like Lodging) (L254, L337).
- **Weather & Utilities:** **Weather / Rain forecast cards** (instant day switch, hourly rain chance hover & chart, single-line daily rainfall, compact layout) (L253, L339, L393); **Built-in Spreadsheet viewer** with flush sheet tabs in toolbar (L393); **Link lists & rich charset-aware link previews** (L339, L409).
- **Action, Approval & Auth Cards:** **Approval / Permission cards** (say `"yes"` in chat to approve single open card; Auto-review cards naming target website; binary file save cards showing path/size/type instead of raw bytes; teammate-to-helper approval routing) (L66, L93, L225, L267, L301); **Verification / OTP cards** (L333, L339); **Secure Forms** titled by credential type (`Payment card`) with auto-slash expiry `12 / 27` (L372, L392); **Connect cards** (auto-clear on sign-in, org-blocked admin details, Microsoft admin consent link, Tailscale pending-approval device naming) (L84–L85, L179, L183, L296, L343).
- **Communication & Workflow Cards:** **Email draft cards** (`See more` opens nested quotes; auto-replaced when attached file changes) (L124, L171); **Slack draft cards** preserving link URLs on copy (L136); **Inbox cleanup multi-select sender card** (L204); **Phone call card** (live transcript, `Take over`, smart sticky auto-scroll) (L223, L307); **Check-in cards** (L93); **Helper app lookup cards** folding cleanly in chat (L131); **Knowledge card** (owner skills from connected apps) (L92); **Universal Connector App Cards** rendered for *any* connector that provides one (multi-monitor & trailing-slash safe) (L266, L375).
- **Interactive Pages (Canvas / Live Micro-Apps):**
  - Inline click/highlight **commenting & batch Bot edits** with batched self-healing recovery (L313, L328).
  - **Live data from connected apps on open**, personalized **per-viewer** (each teammate sees their own connected-app data) with **one-time per-Page permission grant** (L314–L315, L318).
  - **Actionable buttons** on Pages: trigger Bot **routines** or execute confirmed **connected-app actions** (L316–L317).
  - **Routines can update only numbers/rows** on a Page while preserving user layout (L327).
  - Visual stack: **Interactive street maps** (places, spots, routes) (L111), **D3 & three.js** (charts, maps, 3D views) (L319), photos/screenshots/generated images/brand colors (L320), **Trip Pages** (L341), localized frames & numbers (L340), in-app Page links & cross-team public Page access (L101, L203), people-picker share sheet & Copy image (L291, L361), Enterprise availability (L321).
- **Card UX Chrome:** Dedicated full-row placement keeping adjacent message actions (L339), selective text copy on content while locking chrome labels (L198), consolidated dismissible notice cards (L202), natural-language sidebar previews for permission/check-in/X Money/Shop Pay cards (L93), persisted richer user-selection history on past cards (L411).

---

### 3.2 Chat UX, Composer & Conversational Behavior
- **Composer & Input:**
  - **Continuous-gesture Dictation:** Mic button morphs into stop + timer + live waveform pill; words fade in live; empty cancel avoids stuck `Transcribing…` (L118, L276).
  - **Quote & Reply Chips:** Compact reply quote chips matching sent reply; `Add to chat` quote pills survive composer hide/show and markdown list/quote starts (L58, L202, L277, L373).
  - **Staging & Drafts:** Staged file uploads persist across Bot switches and VM wakes (L90); pending messages for newly provisioning Bots show files, `Sending…`, and `Cancel` (L260); per-Bot **drafts** toggle (`Disable drafts for Bot` in Send menu) (L412).
  - **IME & Keyboard Ergonomics:** IME composition safe for `Enter`/arrows (L274); layered `Escape` dismissal (L364); visible focus rings on `Find in chat`, search, choice fields (L279); Command Palette single-row highlight & OS-native shortcut labels (`Ctrl`/`Alt`/`Shift` on Win/Linux, responsive 1-column shortcut sheet) (L280, L346).
- **Conversational Intelligence & Controls:**
  - **Say `"yes"`** in chat approves a single open approval card (L66); **say `"pay now, auto approve"`** or ask in chat to toggle purchase auto-approve (L112).
  - **Self-documentation check before refusal:** Bot consults Grok Bot's docs before saying it can't do something; usage-offer / check-in cost questions trigger an interactive **usage review** (L184).
  - **Mid-turn interruption & status accuracy:** New user messages interrupt smoothly with reply threaded after the new message; optimistic immediate `"working"` state; phase-accurate verbs (`"sending"` / `"paying"` only when actually executing); server-authoritative `idle` reconciliation after VM disconnect (L93, L137, L184, L408).
  - **Context-limit & error resilience:** Clean stop at max context length without re-running the whole turn (L414); per-message error boundary (`Couldn't render this`) (L209); zero-overlap scrolling for images/tables/code/long unbroken lines (L209, L410); inline LaTeX math symbols (`∇`, `ρ`) (L365); `@mention` chips inside bold/italic (L366).
- **Message Actions & Navigation:** Selection-aware `Copy` in More menu (L273), larger quick-reaction bar + clean bubble alignment (L124, L202), smooth `Show more` animation (L124), `New messages` dark-mode pill (L281), compact Search layout (L123), CJK-capable past-chat search (L411), Back shortcut closes open Bot exchange first (L137), thread anchoring in long group chats and private replies in long meetings (L99), animated custom Bot profile pictures while working/thinking/listening (L192).

---

### 3.3 Connectors & Auth/Networking

#### Complete Inventory of Every Named Connector / Integration / Protocol Mentioned (Lines 1–414)
1. **Outlook (Microsoft)** — Real-time incoming mail routine triggers (L24), download email attachments (L67), save entire message as `.eml` (L241).
2. **OneNote (Microsoft)** — New connector: read & write notebooks, sections, and pages (L25).
3. **Microsoft Teams** — Routine triggers/quiet listening in threads (L300), access-controlled download links for Bot-posted files in channels/group chats (L78), sender-scoped loading of paperclip files in channels (L145).
4. **SharePoint (Microsoft)** — Team plugin with explicit setup diagnostics (`Needs a team`, `Not set up for your team`, `Team setup unfinished`) (L345).
5. **Microsoft Suite / Tenant Connectors (general)** — Tenant admin consent link on sign-in page/card (L85); automatic single-app sign-in fallback when org refuses suite-wide sign-in (L86).
6. **Gmail (Google)** — Mail triggers ignoring pre-activation mail (L165), trigger fallback to watch/schedule or reconnect prompt (L385), draft sending with quota-error retries & large routine call handling (L144, L174), historical mailbox + unindexed subject/body email search (L181).
7. **Google Drive** — Searches respect per-tool disabled read switches (L95).
8. **Google Docs** — Reads respect disabled read tools (L95); OAuth requests account email & blocks unticked product permission (L391).
9. **Google Sheets** — Reads respect disabled read tools (L95); OAuth requests account email & blocks unticked product permission (L391).
10. **Google Slides** — In-place editing of named decks, slide duplication, skip outline for 1–2 slide edits, style new deck from PDF/image/HTML/Google Slides reference (L113); reads respect disabled read tools (L95); OAuth validation (L391); stops infinite retry on unavailable imports (L185).
11. **Notion** — Connected-app chat messages recalled in personal Bot's main chat (L29).
12. **Slack** — OAuth install durability (L60), sign-in button post-reply (L179), `Sent to Slack` / `Sent to #channel` footer deep-links (L262), Slack draft copy preserving URLs (L136), teammate video ingestion including Slack-transcribed videos (L157, L180), human-readable mention resolution outside Slack (L180), Team Bot mention search (L145), routine name resolution + duplicate-delivery dedup + `<`/`>`/`&` preservation + quiet thread listening (L251, L299, L300), honest post-failure reporting (L225).
13. **Greenhouse** — Download attachments (L67).
14. **QuickBooks** — Connected chat with memory persistence (L59).
15. **AWS (Team Bot Plugin)** — `[MULTI-BOT/BILLING]` Credentials via access key, secret, session token, and region for direct AWS API calls (L158).
16. **GitHub / Source Control** — On-demand repo connection & task resume (L55, L68), GitHub Org SAML/SSO detection & link (L95), PR merge tracking & live mobile PR cards (L102, L226).
17. **Apple Messages (macOS local bridge)** — Connects on macOS including long account names (L57); broader Mac/phone app local connectors noted in routines (L126).
18. **X / X Chat / X Money** — X post & X Chat draft confirmation fallback (L131); X Money card payment approval, async X-app completion, 5% ($1–$20) tax/shipping tolerance (L93, L177, L215). <!-- allow-word: glossary -->
19. **Shop Pay & Stripe Link** — Shop Pay card sidebar previews (L93); Stripe Link `Confirm in Link` checkout state (L169).
20. **Tailscale (Private Networking / Mesh VPN)** — Multi-account `Accounts` list (`Personal tailnet` vs. company tailnet; unconnected personal tailnet hidden when company tailnet exists) (L201, L229, L344); short hostnames, `100.x` IPs, tailnet nameservers/search domains, hosts outside split DNS (L47, L201, L220); auto-exempt from Bot computer allowed-destinations egress list (L91); opens tailnet pages in **tailnet browser** (L127); custom Tailscale servers (L47); **post-quantum encryption** version check per tailnet device (L40); device approval status card (L183); state machine (`Connecting…`, `Joining`, `Couldn't connect` + `Retry`, idle persistence, approval-free re-auth for expired company devices, `Sign out`) (L270, L358–L359); personal Tailscale works across all chats except group chats (incl. Team Bot DMs) (L269).
21. **Custom Connectors / OAuth Plugins (MCP/HTTP)** — `Add a custom connector` in full catalog (L200); DCR fallback asking for **Client ID & Client Secret** (L143, L179); universal connector **app cards** for any connector (L266, L375); multi-server **blocked/allowed tools policy** sync across servers of the same service (L46).
22. **Built-in Bot Email & Telephony/Meetings** — Native Bot email address (`<first initial><last name><2 digits>`, formerly `<word><word><2 digits>`) (L37, L82); built-in outbound/inbound phone dialing & meeting-joiner Bots (L28, L80, L119).

#### Auth, Networking & Connector Platform Mechanics
- **Same-turn OAuth recovery:** Lost sign-in surfaces clearly and resumes execution on the **same turn** the user re-signs in (L46); connect cards auto-clear on sign-in (L179); removing an app aborts pending OAuth (L292); provider refusals show `Authentication failed` + exact reason (L219, L294).
- **Connector-first routing:** When a website has an active connector, the Bot uses the connector instead of handing browser control to the user (L33, L145).
- **Enterprise Networking & PKI:** **Trusted CA certificates** (`Settings → Computer/Permissions`) trusted by both Bot computer and connectors (L242); **Team network routes** for Team connectors (L179); **`Route traffic through this computer`** desktop proxy with auto-refreshing tokens, admin lock notice, and automatic cloud-browser fallback if desktop routing status is indeterminate (L91, L406).
- **Connect Apps UX:** Auto-focus search, taller Connect buttons, inline `Recommended for you → View all`, live `Installed` states (`Connected` badge, `Connecting…`, `Couldn't connect`, `Blocked by team admin`), account renaming, offline banners, Shared connectors rows with letter avatars & hover titles, `Share` removed from connector pages (L200, L219, L248–L249, L257, L265, L293, L348, L395).

---

### 3.4 Coding, Cloud Agents & App Building/Publishing
- **Full-Stack Web App Building & Publishing (Headline 1.11.3 feature):**
  - Bots build and publish live web apps directly from chat, backed by a **Publish card**, **App secrets card**, and a dedicated **Apps section in Library** (L23).
  - **Access control & secrets:** Bot verifies who can open a published app; **protected public apps** receive an auto-generated password shown on the App secrets card (L32); manual passphrase prompts removed (L94).
  - **Trigger surfaces:** App publishing works from first-run desktop chats and from cloud agents launched from 7 contexts: user's own room, teammate's chat, voice call, Task, check-in, another of the user's Bots, or another agent finishing (L43, L94).
  - **Continuous updates via Routines & Auto-Publish:** A routine's cloud agents can **update and republish existing apps**; **Auto-Publish** serializes/waits while an earlier publish finishes (L32, L43).
  - **Plan gating & graceful fallback:** If user's plan lacks published apps, Bot explains the upgrade/billing step and offers to build a **Page** instead (L133); when a new app can't be created, Bot states why (e.g., an app needs an update) (L32).
- **Cloud Agents & Repository Workflows:**
  - **On-demand repo access:** When a task requires a code repo, Bot prompts user to connect source control, keeps the repo task paused until user replies, and resumes once connected (L55, L68).
  - **Interactive Question Cards:** Cloud agents can send interactive question cards and receive user answers mid-run (L55).
  - **PR & Coding Run Tracking:** Clicking a **Coding row** reopens the run (L136); cloud agents continue recording **PR updates (e.g., merges)** without halting on `Model Blocked` (L102); mobile **PR cards** show live merge status (L226); cloud-agent mentions use compact named links instead of cards (L230).
- **Document/Deck Code & Generation:**
  - **PowerPoint (`.pptx`) engineering:** Automated post-build `.pptx` error checking & self-fixing (L170), versioned filenames, companion PDF generation, refined slide lint checks for line breaks & decorative shapes (L125).
  - **Google Slides programmatic editing:** In-place edits, slide duplication, skip-outline fast path for 1–2 slides, design-system styling from PDF/image/HTML/Google Slides reference (L113).

---

### 3.5 Messaging Channels & Connected Apps
- **Cross-App Context Ingestion:** Personal Bot's main chat pulls incremental recent messages (since user's last message) from its chats in connected apps like **Notion**, with automatic **secret redaction** (L29, L54).
- **Slack Integration Depth:** Bidirectional messaging (`Sent to Slack` / `Sent to #channel` clickable links), name-resolved mentions outside Slack, Slack draft link preservation, Slack teammate video watching (even Slack-transcribed videos), Team Bot mention search, deduplicated routine triggers with raw `<`/`>`/`&` preservation, quiet background listening (L60, L136, L145, L157, L179–L180, L225, L251, L262, L299–L300).
- **Microsoft Teams Integration:** Access-controlled download pages for Bot-shared files in channels/group chats, sender-authenticated paperclip file loading, quiet thread routine listening (L78, L145, L300).
- **Email Channels (Outlook, Gmail, Native Bot Email):** Real-time Outlook mail triggers, Outlook attachment download & `.eml` export, Gmail draft retry & quota handling, Inbox cleanup batch sender card, legacy/unindexed email search, native human-friendly Bot email addresses (`<first initial><last name><2 digits>`) (L24, L37, L67, L82, L144, L171, L174, L181, L204, L241, L385).
- **Apple Messages (macOS):** Local Messages bridge supporting long macOS account names (L57).
- **X & X Chat:** Draft confirmation fallback showing exact post/chat text before sending when no card is rendered (L131).
- **Group Chats & Multi-Participant Threads:** Replies stay anchored in long group chat threads; private replies in long meetings stay adjacent to referenced messages; teammate reactions in Team Bot DMs and task threads wake the Bot (L69, L99).

---

### 3.6 Routines, Triggers, Proactivity & Check-ins
- **Triggers & Scheduling:**
  - **Instant event triggers:** Real-time **Outlook** new-mail triggers (L24); **Gmail** triggers (ignoring pre-activation mail; auto-fallback to watch/schedule if unreadable) (L165, L385); **Slack** & **Microsoft Teams** triggers (deduplicated, quiet thread status, name-resolved filters) (L251, L299–L300).
  - **Watches & Schedules:** Paginated connected-app watches (no missed items past batch limit) with concise summaries omitting polling interval (L298, L390); **one-off routines** execute within seconds of exact target minute (L165).
  - **Page-triggered routines:** Buttons embedded in interactive Pages can trigger Bot routines directly (L316); routines can update Page data rows without disturbing layout (L327) and can trigger cloud agents to **update & republish web apps** (L32).
- **Routine Lifecycle, Creation & UI:**
  - **Guided setup & pre-flight checks:** `Create a routine` launches guided setup; Bot checks required connectors before saving and prompts for missing ones; Mac/phone-app-dependent runs pause and explain why (L126).
  - **Dedicated Routine Dialog:** Title, `Active`/`Paused` status, scrollable inline `Instructions` (`Show more`/`Show less`), permission-gated `Delete` / `Pause`/`Resume` / `Edit` footer, race-free enable toggle (L250, L295, L322, L355).
  - **Server-backed & authoritative:** Server-saved routines load even when Bot VM is down (L144); asking Bot to list routines queries real storage instead of memory (L402); routines can **self-delete** during their own run (L357); ownership enforced on save (L48); personal routines auto-disable with owner notice if Bot is shared with a team (L401).
- **Resilience, Backoff & Quotas:**
  - **Website blocking backoff:** Increasing wait intervals on blocks, auto-pause + resume notice (L36); restaurant-booking routines auto-pause on booking success or **5 consecutive site blocks** (L75); multi-source routines isolate blocked sources so healthy sources keep reporting, with deferred post-cooldown delivery (L399).
  - **API & failure handling:** Transient 429/5xx backoff instead of marking broken (L297); 24-hour zero-read or unfinished-setup auto-pause (L400); failed runs properly marked `failed` (not stuck `running`), wait for helper completion, longer connector-init wait, future next-run recalc on resume (L221, L356); answering a pause card resumes that exact routine; rejected runs don't burn hourly allowance (L48); duplicate re-auth warnings suppressed (L296).
  - **Saved logins & purchases in routines:** Unshared personal Bot routines can fill saved logins read-only (L323); routine purchase cards use **`Buy then`** CTA (L330).
- **Proactive Check-ins & Background Helpers:**
  - **First-week onboarding check-ins:** Bot checks in **every hour during working hours** in week 1 (L35).
  - **Standing check-in instructions:** User-configurable standing rules for Bot-initiated messages (**what to raise, what to skip, cadence, tone**), strictly isolated from one-time check-in asks (L154, L144).
  - **Background Helpers (Subagents):** Long-running helpers send proactive progress updates, wrap up research cleanly near time limits, can read user's private files in private chats, support stop/cancel that sticks, and route teammate approval card replies back to the helper (L39, L49, L129, L155, L221, L225).

---

### 3.7 Bot Computer, Browser & Files
- **Bot Computer (Cloud VM) Architecture:**
  - **Provisioning & Disk:** Auto-provisioned on new accounts (L407); dynamic larger disk allocation when persisted user files exceed default disk size (L53); non-destructive **`Update Bot's computer`** preserves files and logins (L369); resilient against system-log disk-full freezes (L217).
  - **Wake, Sleep & Keep-Alive:** Stays awake during active work, login autofill, or payment (L91); Computer tab accurately shows `Bot's computer view isn't available` (when restricted), clears stale unreachable errors on wake, offers `Cancel` when busy, `Retry` on view/network failure, and explains network-blocked live view (L211, L258–L259, L283); `Allow live view of Bot computers` admin toggle takes effect live on running VMs (L79).
  - **Remote Screen Control & Handoff:** Captures arrow keys inside remote screen (L283); after human manual sign-in and handback, Bot resumes on the **exact browser tab** the user left open (L368).
- **Autonomous Browser & Auth Automation:**
  - **Saved logins & Vault autofill:** Auto-fills saved credentials and continues autonomously (matching newer TLDs) (L33, L140); checks whether user already has an account before first-time sign-in and asks use-existing vs. sign-up (L156); fills Vault PII (name, address, phone, email) before asking in chat (L334); supports WebAuthn **security keys** with multi-account selection (L114).
  - **Anti-bot & Resilience:** Continues working on sites showing anti-automation notices (L77); on site block, **clears site bot-check cookies and reloads once** (L217); single-retry on site-side network error (L145); fixes cryptographic **signed HTTP requests** compatibility (L53); supports **payment-provider popups** inside Bot's browser (L140); opens tailnet sites in dedicated **tailnet browser** (L127).
- **File Transfers & Naming:**
  - Exact filenames preserved for HTML, SVG, XML, and code downloads (L136, refining L203 `.txt` behavior); macOS downloads visible in Finder (L362); chunked stalled-part retry & long-timeout (>2 min) VM-to-local transfers on slow connections (L218, L284, L370); local hostnames displayed without `.local` (L285); Import from CSV modal lock (L282).

---

### 3.8 Voice, Phone Calls & Meetings
- **Real-Time Voice Chat:**
  - **Screen-aware voice chat:** During a live voice chat, the voice model can **see a user-selected screen** and discuss it in real time (L73).
  - **Morphing header call bar:** Expands out of the Bot's name pill in the chat header into a unified bar with Bot avatar + controls, folding back into the pill on hang-up (L247, L223).
  - **Voice controls & profiles:** Speed slider snaps to quarter steps (`0.5x`–`2.0x`) without bobbing (L367, L388); `Language` moved inside the Voice popover (L347); named voice profiles (e.g., **Claudia**) and shared Bot voice/description/speed preserved on calls (L138); lighter outlines on unselected voice cards (L388); disconnect chime plays cleanly after hang-up (L138).
  - **Conversational voice ergonomics:** First-person speech; text/code/draft requests during a call are written silently into chat and briefly confirmed aloud (L389); spoken replies stay on the call and don't leak into text chat (L275); 5-second speech pause tolerance in a single bubble (L352); auto-redials dropped calls into the same conversation with localized greeting (L275); tasks launched from voice calls stay tightly scoped to the ask (L129); voice call can read longer past-chat excerpts (L166) and main chat can read the **entire voice call transcript** afterward including the middle of long calls (L398); calls continue even if an earlier tool result repeatedly fails (L100).
- **Outbound & Takeover Phone Calls (Telephony):**
  - **Auto-dial verified personal number:** Calls to the user's own verified number dial immediately without an approval card once phone call terms are accepted (L119).
  - **Localized call-takeover Caller ID:** When ringing the user to hand over a live call, dials from a phone number in the **user's country** (L80).
  - **Live transcript & Take over:** Phone call card shows live transcript and **Take over** immediately on connect, with smart sticky auto-scroll (L223, L307).
  - **Multilingual & Voicemail:** Full-opening foreign-language outbound calls (L163); smooth voicemail playback without post-intro pause and disclosure when voicemail isn't possible (L119).
  - **Compliance & Error Honesty:** Strict **Do Not Call (DNC)** list enforcement with explanation (L193); honest reporting when nothing was dialed + retry offer (L141, L176); empty-audio guard reports no transcript instead of hallucinating dialogue on silent answered calls (L141).
- **Video/Audio Meetings (Meeting-Joiner Bots):**
  - `[MULTI-BOT/BILLING]` Multiple Bots in the same meeting **share one video tile** (L28).
  - **Meeting chat slash commands:** `/bot list`, `/bot help`, and `/bot kick` (L28); deduplicated join notes (one per meeting link) (L52); private replies stay adjacent to referenced messages in long meetings (L99).
  - **Audio & ASR:** Smooth non-chopping TTS playback in meetings (L222); ASR recognizes spoken names of the user's other Bots `[MULTI-BOT/BILLING]` (L81).
  - **Post-meeting reports & cleanup:** Reports explicitly distinguish **what the Bot didn't do and why** from **Next Steps** (L222); scheduled meeting Bots tear down cleanly on account deletion (L52).

---

### 3.9 Memory, Skills & Personalization
- **Skills (Personal, Private & Team):**
  - **Standalone Personal Bot skills:** Personal Bots can **learn and keep their own skills without needing a team**, surfaced in the **Library** (L27).
  - **Server-backed Private Skills:** Private skills load from the **server library** when the Bot's computer is unavailable (with a 30s timeout + `Retry` fallback when loading from VM) (L132, L289).
  - **Human + Bot collaborative skill editing:** Editable skill pages retain unsaved text across chat/Settings switches and prompt `Discard changes?` on close (L287); manual edits to a skill's **body** and **name** are preserved when the Bot next edits that skill (L288, L376).
  - **Knowledge tab & card:** Bot's **Knowledge tab** displays how many additional skills it can use (L132); teammate's **Knowledge card** counts owner skills imported from connected apps (L92).
- **Memory & Cross-Channel Context:**
  - Personal Bot's main chat recalls recent connected-app messages (e.g., Notion) since the user's prior message with secrets stripped (L29, L54).
  - Saved memories persist reliably across connector chats (e.g., QuickBooks) (L59).
  - Full-text past-chat search supports short **CJK** words (L411), voice-call past-chat search returns longer excerpts (L166), and past-card reads preserve richer option-selection details (L411).
  - Web search results carry **publication dates** for accurate temporal reasoning (L166).
- **Personalization & Bot Identity:**
  - **Standing proactive instructions:** Customize what Bot raises, skips, cadence, and tone (L154).
  - **Bot Settings:** Searchable **Timezone** picker (GMT offset + zone + city) (L252); custom animated Bot avatars (L192); Voice + Language + Speed preferences (L347, L388); human-friendly Bot email address (`<first initial><last name><2 digits>`) (L37, L82).

---

### 3.10 Commerce, Travel, Flights, Restaurants & Events
- **Shopping & In-Chat Cart:**
  - **In-chat Shopping Cart:** `Add to cart` on products, chat-header `Cart` button with badge count, grouped by store, `Checkout`, `Clear cart`, `Remove`, `Cancel checkout`; cart items persist **14 days**; paid lines clear on replacement orders; already-bought lines never re-purchased; HTTPS-only checkout links (L45, L120, L177, L212, L239).
  - **Product Discovery & Cards:** Country-localized search (L140); filters dead listings without product URLs (L404), website icons mistaken for photos (L304), and multilingual/description-only **regulated items** (L44); international non-symbol currencies (`kr`, `CHF`) & accented/Unicode store URLs (L50, L305); rich "about" + highlights + `Where to buy` / third-party `Sold by` (L164, L338); **Similar** & deduplicated **Pairs well with** rows with async fill-in (L44); in-stock gating + **back-in-stock alerts** (L205).
  - **Checkout, Payments & Auto-Approve:**
    - Pre-order checkout settles required fields, final total, and paying card's billing address (L331); **Pay** stays valid **24 hours** (L120); payment-method fidelity + failed-order receipts with store/bank decline reason (L303, L332); bank-check / 3DS / OTP failure waits for new `Pay` tap or new code (L333); payment-provider popups open in Bot browser (L140); cancel checkout revokes linked-card approvals (L140); checkout-total uncertainty halts before charging (L403).
    - **Auto-Approve:** Configurable under `Settings → Vault → Payments → Confirm purchases` (L268), toggleable in chat or via `"pay now, auto approve"` for single/multi-item orders (L112), supports blind single-item auto-approve within per-order limits (L199), USD-gated opt-in prompt on `Buy now` (L306), and `Buy then` for routine purchases (L330).
    - **Payment Wallets & Fraud Checks:** **X Money** (async X-app approval completion + auto-covers 5% tax/shipping variance clamped $1–$20) (L177, L215); **Stripe Link** (`Confirm in Link`) (L169); **Shop Pay** (L93); **post-order verified fraud-check email auto-confirmation** (L76); **shipment tracking updates** even with repeated tracking URLs (L304); multilingual **zero-due card hold** recognition (EN/ES/FR/DE) (L139).
- **Flights:**
  - **Rate limits & Search:** Up to **60 searches/hr and 200 searches/day** (L38); localized user currency (L206); bag & change rules spelled out (e.g., `No change fee`) plus annotations when other fares include bags/changes/refunds (L130, L245); `More flights` expands without chat jump (L245).
  - **Booking & Fallback:** Automatic re-search preserving same flight/fare when saved price expires (L130, L214); when no airline site is on record, looks up sellers by **flight number** and asks before booking (L246).
  - **Cancellation & Refunds:** Pre-ticket **cancel card** waits for ticket issuance then cancels for displayed refund (L206); transient airline retry & **voidable ticket refund card** (L214); pending cancellation status reports remaining check duration or next retry window (L97).
- **Hotels, Rental Cars & Trips:**
  - Compare up to **3 hotels or rental cars** inline with prices (L335); reply-aligned hotel ordering (L336); **atomic stay rebooking** preserves existing reservation until replacement is confirmed at approved total (L405); lean **Trip Pages** (L341).
- **Restaurants & Dining:**
  - **Live nearby availability check** before recommending restaurants (L162); multilingual booking & confirmation detection across **Chinese, Japanese, Korean, and expanded European languages** (L139, L162).
  - Confirmation-gated **Booked card** (survives manual sign-in handback and partial browser stops), deduped across OTP pauses & retries, preserves restaurant context on same-tab resume so payment/deposit requests trigger user approval (L56, L98, L139, L175, L213); dining routines auto-pause on booking or 5 consecutive blocks (L75).
- **Movies, Events & Places:**
  - **Movie event cards** auto-hydrate synopsis, cast, director, runtime, rating, banner; venue event cards list up to **96 start times** with `Show all` (>8/day) (L34).
  - **Places** list & detail pages with grouped Call/Website/Directions, browser map links, broader categories (e.g., Lodging) (L254, L337).

---

### 3.11 Library, Media & Attachments
- **Library Architecture & Scale:**
  - **10× storage scale:** Library now supports up to **10,000 saved files** (up from 1,000) (L142).
  - **Sections & Discovery:** Dedicated **Apps section** (L23), personal Bot **skills** in Library (L27), immediate **search bar** at top of Library tab (L342), 10 rows per section before `Show more` (L124), works for teamless personal accounts (L290).
  - **Hover & Links:** Rich **Library hover cards** properly fit link images and video frames (L58); Page links in Library open in-app (L203).
- **Media & Video Playback:**
  - **Zero-wake video streaming:** Large videos sent by a Bot play **without waking the Bot's computer** (L78).
  - **Slack video watching:** Teammate-shared Slack videos (including Slack-transcribed videos) are saved for the Bot to watch (L157, L180).
  - **Images & Viewer:** Theme-matched light/dark full-screen lightbox (L256); retryable `Couldn't load image` when VM is waking (L216); reliable image descriptions (L142); Copy image inside Pages (L291); built-in spreadsheet viewer (L393).
- **Attachments & File Handling:**
  - Deleting files reclaims **attachment quota space** (L185); staged uploads persist across Bot switches and VM wakes (L90); Outlook & Greenhouse attachment downloads (L67); Outlook `.eml` export (L241); Teams access-controlled file download pages & sender-scoped paperclip files (L78, L145); DLP **secret redaction extends to attached files** (L142).

---

### 3.12 Permissions, Security, Privacy & Quotas
- **Approvals, Auto-Review & Guardrails:**
  - **Auto-review** summarizes large media blobs in connector calls, checks long lists of short items in **chunks** (prompting only for risky chunks), names the target **website** on approval cards, reduces noise on ordinary workspace file writes, and stops double-escalating paired file-write + shell actions (L128, L167, L267).
  - **Team Audit Log** records every action blocked or paused by a **guardrail or hook** `[MULTI-BOT/BILLING]` (L115).
  - **Tool-level permissions:** Per-tool blocked/allowed switches apply across all servers of the same service (L46) and are enforced on Google Drive/Docs/Sheets/Slides reads (L95).
  - **Payment & sensitive-action safety:** Say `"yes"` approves single open approval card (L66); stale/dismissed cards cannot resume later turns (L49); binary file save approvals show safe metadata (L301); linked-card approvals revoked on checkout cancel (L140); Vault PII & saved-login autofill rules (read-only in unshared personal routines) (L323, L334); Do Not Call list enforcement (L193).
- **Secrets, DLP & Cryptography:**
  - Secrets automatically stripped from **attached files**, chat messages, and connected-app cross-chat recall (L54, L142).
  - Published **protected public apps** get auto-generated passwords on the App secrets card (L32); manual publish passphrases eliminated (L94).
  - **Trusted CA certificates** for Bot computer & connectors (L242); **Tailscale post-quantum encryption** version audit (L40); WebAuthn **security key multi-account chooser** (L114).
- **Enterprise Access, Isolation & Compliance:**
  - **Org-locked Private Inference:** `[MULTI-BOT/BILLING]` Enforces Private Inference for all org/team members with no downgrade to standard models (L195, L231).
  - **MDM mobile sign-in policy** on org-managed phones (L226); multi-account session isolation on sign-out/switch (L210); admin connector blocks & Microsoft tenant admin consent flows (L84–L86, L200); admin-locked `Route traffic through this computer` (L406); live `Allow live view of Bot computers` toggle (L79); disabling team invite links (L70); authenticated session required for Team Bot external-app access edits (L96).
- **Quotas & Rate Limits:**
  - Flight search: **60/hour, 200/day** (L38); Library: **10,000 files** (L142); Bot-to-Bot loop cap: **20 messages** (L263); attachment quota freed on delete (L185); Gmail quota handling (L174); routine hourly allowance rollback on downstream refusal (L48); weekly/monthly spend & usage limits with distinct individual vs. team messaging (L26, L51, L74, L143, L374).

---

### 3.13 Notifications, Sync, Desktop & Mobile
- **Desktop Platforms (macOS, Windows, Linux):**
  - **macOS:** **Point and Chat** (menu bar + global shortcut) integrated with **Quick Chat** (L89, L110); Finder-visible file saves (L362); Mac Messages long-account-name support (L57).
  - **Windows & Linux:** `"Open Grok Bot"` raises window after sign-in (L137); Windows maximize/resize blank-chat fix (L353); native `Ctrl`/`Alt`/`Shift` shortcut labels (L346); Linux `apt`/`dnf` update detection + standalone `/opt` `Updates aren't available on this platform` handling (L377).
  - **Desktop Window & Settings UX:** Redesigned larger **Settings** window (`Account`, `Bot`, `General` with Updates, `Permissions` with Computer controls; collapses to icon rail `<640px`) (L161, L261); non-blocking required-update banner in sidebar/Settings (L329); persisted dragged sidebar width + double-click divider reset for sidebar and details pane (L255, L363); sticky-footer scrollable dialogs & radio-button account pickers (L132, L282); mouse Back/Forward dialog navigation (L224); instant light/dark theme switching (L278, L354); offline banners & `Reload`/`Try again` startup recovery (L257–L258); `Changelog` in account menu & consolidated `About` dialog legal links (L240, L394).
- **Mobile (iPhone & Android):**
  - Listed in header alongside Desktop (L8–L11); MDM org-managed phone sign-in policy enforcement & live-updating mobile **pull request cards** (L226); phone-app-dependent routine explanation (L126).
- **Notifications & Sync:**
  - Server-authoritative **unread dock badge** clearing across devices (L137); persistent per-Bot **Notifications** toggle (L224); real-time sidebar sync for newly created Bots (L413); server-authoritative idle/working state sync (L408).

---

### 3.14 Multi-Bot / Team Seats / Billing `[MULTI-BOT/BILLING]`
*All items below are specifically tied to Grok Bot's multi-bot fleet architecture, team RBAC/sharing model, or X Premium / SuperGrok / On-Demand billing system:*
- **Plans, Seats & Billing `[MULTI-BOT/BILLING]`:**
  - **X Premium tier:** Includes a Bot computer and routines with a **weekly allowance**, with upgrade prompt to **SuperGrok** at cap (L26).
  - **Team Seats & Allowances:** Members seated on another person's team draw from that seat's weekly allowance; account picker explicitly labels **team** and **enterprise** seats; stale pricing opt-outs cleared (L51, L122).
  - **Spend Controls & On-Demand:** Dashboard merges Bot `Billing` + `Monthly spend limit` into one **Spend** section (L122); `Usage & billing` validates **Fixed on-demand monthly limits** (e.g., `>= $1`, commas) (L374); `Usage` indicates when **auto top-up** pauses after card declines (L143); spending-limit CTAs specify exact remediation (`Enable on-demand`, raise personal limit, or raise team limit) and distinguish **team vs. individual monthly limits** (L51, L74); app-building plan gate explains upgrade/billing step and offers a Page fallback (L133).
  - **Team Analytics & Spend Insights:** `View Grok Bots` role grants access to team **Overview** and **Spend insights** (L79); dashboard tracks **Spend over time**, **Cost per output**, and **Routines** (true run count & cost per run) across merged/shared-credit teams (L178); Team Bot Analytics adds **Unique users** and **New users** beside **Hours saved** (L324).
- **Multi-Bot Fleet Management & Inter-Bot Communication `[MULTI-BOT/BILLING]`:**
  - **Hidden Bots:** Drag a Bot onto **Hidden Bots** to hide or drag back to restore; hidden Team Bots show an **Add** action (L123, L191).
  - **Bot-to-Bot Collaboration:** Bots can create other Bots (appearing immediately in sidebar) (L413), discover & message Bots on **other teams** the user is allowed to use (L69), delegate across shared Bots & Team Bots with a **20-message inter-Bot loop cap** (L92, L263), launch app-publishing cloud agents from another Bot (L43), share one meeting video tile with `/bot list|help|kick` and recognize each other's spoken names in meetings (L28, L81).
  - **Team Bot Sharing, Discovery & Governance:** Share Team Bots with **another team** or the **entire organization** (L153); in-place sharing of personal Bot with team (auto-disabling its personal routines for safety) (L143, L401); admin **Transfer ownership** with `Transferring` state (L194); `Browse Team Bots` displays 3 most-used side by side & Search ranks shared-with-you first then popularity (L123, L264); Team Bots sticky header & Bot templates (L282, L349); cross-team public Page viewing (L101).
  - **Team Security, Models & Org Controls `[MULTI-BOT/BILLING]`:** Org-locked **Private Inference** (L195, L231); **Team Audit Log** for guardrail/hook blocks (L115); admin can **disable invite links** (email invites only) + invite error recovery (L70, L302); **Team Bot AWS plugin** (L158); **Team connectors** use team network route & hide unconnected Personal tailnet when company tailnet exists (L179, L229); model policy fallbacks (team-blocked model → Bot's usual model; unavailable owner model → default model for teammate) (L83, L92, L182); teammate reactions in Team Bot DMs/task threads wake the Bot (L69); authenticated session required for Team Bot external-app access changes (L96); Enterprise Pages (L321).
