# Grok Bot Changelog Extraction — November 2026 (Lines 415–1057)

Source file: [`../grokbot_raw_changelog.txt`](../grokbot_raw_changelog.txt) (lines 415–1057, 643 raw lines).

> **Tagging conventions used in this report:**
> - `[L###]` = exact source line number in the attachment (enables 100% line-level auditability).
> - `[Teams]` / `[Enterprise]` = plan badges present directly in the source changelog.
> - `[MULTI-BOT/BILLING]` = items tied strictly to Grok Bot's multi-bot architecture, team seats/ownership/org-admin governance, X-Premium/Super/Ultra tiers, or credit/usage-limit billing model.
> - Every **Fixed** bullet includes an explicit **`→ Capability revealed:`** extraction capturing the underlying feature, architectural contract, or edge-case behavior evidenced by the fix.

---

## Part 1: Summary Statistics

- **Date Range:** November 3 – November 30, 2026
- **Published Releases Covered:** **11** (grouped in source as "4 releases" Nov 16–30 + "7 releases" Nov 3–13)
- **Intermediate Point Releases Rolled Up (`Includes ...`):** **8** (`1.2.1`, `1.2.2`, `1.0.2`, `1.0.0`, `0.79.0`, `0.79.1`, `0.78.2`, `0.78.3`)
- **Total Changelog Bullets Extracted:** **524** (100% of all non-header bullet lines in lines 415–1057)
  - **New:** **115** (21.9%)
  - **Improved:** **180** (34.4%)
  - **Fixed:** **224** (42.7%)
  - **Removed:** **5** (1.0%)
- **Plan-Badged Items in Source:** 35 `[Teams]`, 4 `[Enterprise]` (39 total explicitly badged in source; additional multi-bot/billing items tagged `[MULTI-BOT/BILLING]` below).

### Release-by-Release Breakdown

| # | Date | Version | Headline | Includes | New | Improved | Fixed | Removed | Total | Source Lines |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| 1 | Nov 30 | **Grok Bot 1.4.0** | Events, routines that buy, and broker opt-outs | — | 22 | 9 | 7 | 2 | **40** | L418–L468 |
| 2 | Nov 24 | **Grok Bot 1.3.0** | Smarter Slack Bots, restock alerts, org controls | — | 25 | 33 | 43 | 3 | **104** | L469–L583 |
| 3 | Nov 18 | **Grok Bot 1.2.3** | Tool permissions and routine reconnect cards | 1.2.1, 1.2.2 | 4 | 15 | 12 | 0 | **31** | L584–L625 |
| 4 | Nov 16 | **Grok Bot 1.2.0** | Flight redesign and hotel maps | — | 6 | 39 | 64 | 0 | **109** | L626–L743 |
| 5 | Nov 13 | **Grok Bot 1.1.0** | Gift Concierge, X drafts, and meeting controls | — | 25 | 27 | 21 | 0 | **73** | L747–L828 |
| 6 | Nov 12 | **Grok Bot 1.0.3** | Image markup, profile photos, and Vault cards | 1.0.2 | 4 | 14 | 9 | 0 | **27** | L829–L866 |
| 7 | Nov 11 | **Grok Bot 1.0.1** | Meetings, Microsoft Teams, and shared connectors | 1.0.0 | 7 | 11 | 8 | 0 | **26** | L867–L903 |
| 8 | Nov 6 | **Grok Bot 0.79.3** | Shared page themes and call card fixes | — | 2 | 4 | 8 | 0 | **14** | L904–L926 |
| 9 | Nov 5 | **Grok Bot 0.79.2** | New app icon and gift requests | 0.79.0, 0.79.1 | 12 | 21 | 31 | 0 | **64** | L927–L1001 |
| 10 | Nov 4 | **Grok Bot 0.78.5** | Scheduled reorders and Slack linking | — | 3 | 3 | 4 | 0 | **10** | L1002–L1020 |
| 11 | Nov 3 | **Grok Bot 0.78.4** | Refund requests and smoother checkout | 0.78.2, 0.78.3 | 5 | 4 | 17 | 0 | **26** | L1021–L1057 |
| **Total** | **Nov 3–30** | **11 releases** | — | **8 point builds** | **115** | **180** | **224** | **5** | **524** | **L415–L1057** |

---

## Part 2: Release-by-Release Exhaustive Log (100% Coverage)

### 1. Grok Bot 1.4.0 — Nov 30, 2026 (40 items: 22 New, 9 Improved, 7 Fixed, 2 Removed)
**Headline:** *Events, routines that buy, and broker opt-outs*

#### New (22)
- `[L423]` **Event-driven routines:** Routines can start immediately when an event arrives (e.g., email from a prospect, Sentry alert in Slack, new pull request), so Bots react in real time rather than polling on a schedule.
- `[L424]` **10 instant event trigger sources:** Trigger instantly from **Slack**, **GitHub**, **Origin**, **Microsoft Teams**, **Linear**, **Sentry**, **PagerDuty**, **Gmail**, a **Bot's own email inbox**, and **webhooks**.
- `[L425]` **Event trigger filters:** Filters restrict a routine to run only when specific conditions are met so Bots ignore noise.
- `[L426]` **Zero-credit idle event triggers** `[MULTI-BOT/BILLING]`: Event-based routines run only when their event fires, so they consume zero credits on scheduled polling checks.
- `[L427]` **Autonomous buying routines:** Routines can buy for you — a permitted routine finishes checkout within your set spending limit or leaves an order card for you to pay; each routine row has a **Let this routine buy** button. <!-- allow-word: glossary -->
- `[L428]` **Buying routine card & renewal:** The **Let this routine buy** card displays which saved card the routine pays with, lets you switch cards, and offers **Renew purchase permission** when permission expires.
- `[L429]` **Deal pricing & flame pill on shopping cards:** Shopping cards and product pages display deals found by Grok Bot with the earlier price struck through, plus a **flame pill** in the price row that opens the deal's terms.
- `[L430]` **Unsaved card checkout, Copy link, helper-populated shopping cards:** Pay with an unsaved card directly through an order card; store pages opened from a shopping card have **Copy link**; products found by a task helper can populate a shopping card. <!-- allow-word: glossary -->
- `[L431]` **Slack voice memos, presence check, & Bot-identity thread replies:** Bots can post voice memos in Slack as audio files, check whether a teammate is active or away, and a Bot with its own Slack identity answers in the thread where it was mentioned.
- `[L432]` **Data broker opt-out workflow:** Ask the Bot to opt you out of data broker sites — it confirms the target sites, tracks/reports each site as **Done**, **Waiting**, or **Blocked**, and shows you the browser screen when a site blocks it.
- `[L433]` **Cross-Bot routine listing, manager controls, & monthly inbox cleanup follow-up** `[MULTI-BOT/BILLING]`: Bot lists all your routines including ones on your other Bots; managers can get, pause, or delete a member's personal routine from chat; after an inbox cleanup, the Bot offers to check again every month.
- `[L434]` **Floating call pill, 30-day caller ID expiry, & own-number upsell:** Closing Quick Chat during a live call leaves a compact pill with **mute**, **hang up**, and **Expand chat**; a verified caller number now expires after **30 days**; after a call from a temporary number, the Bot offers once to set up your own number.
- `[L435]` **Smart Share suggestions & access-restriction enforcement** `[MULTI-BOT/BILLING]`: With the share field empty, **Share this Bot** suggests groups (starting with the Bot's team and organization) then people; shares that would cross an access restriction are refused with an explanation.
- `[L436]` **Google Drive-first connect & unauthenticated public LinkedIn reading:** Connecting Google Docs, Sheets, or Slides offers **Google Drive** first; the Bot can read public **LinkedIn** profiles and company pages without signing in.
- `[L437]` **Sidebar sections & unread/read actions** `[MULTI-BOT/BILLING]`: Right-click the sidebar to **Create section**; mark the open Bot unread or read from Search or via keyboard shortcut.
- `[L438]` **Merge accounts banner & work-account onboarding** `[MULTI-BOT/BILLING]`: If your agents exist on another account of yours, a banner above the composer offers **Merge accounts**; desktop onboarding asks work accounts what they will work on most.
- `[L439]` **Desktop Invite teammates dialog & team-wide plugin admin note** `[MULTI-BOT/BILLING]`: **Invite teammates** opens a dialog in the desktop app explaining why an account can't invite; a member adding a plugin is informed that their admin can add it for the whole team.
- `[L440]` **Trial usage indicator** `[MULTI-BOT/BILLING]`: On a trial, **Trial usage** displays beside the weekly limit, and sending continues while trial credits remain.
- `[L441]` **Task helper autonomous lookups:** Task helpers can look up **weather** on their own, and **places**, **restaurants**, **flights**, **hotels**, or **rental cars** whenever those lookups are enabled for the chat.
- `[L442]` **New Bot color & voice:** Bots gain a new **Lemon** color and a new voice, **Claudia**.
- `[L443]` **Universal Pages creation:** The Bot can make **Pages** in any chat that is permitted to save its work.
- `[L444]` **Stacked batch approval cards:** Related approval cards are grouped into a single stack you can approve at once.

#### Improved (9)
- `[L447]` **Product page layout & auto-buy prompt:** Product pages show a photo strip, a **Sold by** row, and sold-out options; **Back** always sits top-left; right after **Buy now**, chat asks whether Grok Bot should buy without asking next time.
- `[L448]` **Buying routine inline setup & guardrails:** Letting a routine buy is configured on an in-chat card with a **max price**, **Allow**, and **Stop**; the routine ships only to a saved **Vault** address and can buy the same product at another allowed store.
- `[L449]` **Hotel/car rate loading & stay-total pricing:** Opening a hotel or rental car loads its rates directly on the page without posting a chat message; hotel prices lead with the **stay total**.
- `[L450]` **Pre-call detail gathering, natural relay, & caller ID card:** Before a call, the Bot gathers needed details (e.g., vouchers or credits); during the call it conveys your answers in its own words; verify or remove a caller ID by answering an in-chat card.
- `[L451]` **Slack draft fidelity & X post/draft card layout:** A Slack draft card visually matches the message it will send; clicking an X post card opens it on X; two X drafts in one message render side by side.
- `[L452]` **Quick Chat focus, working avatar, & weather icons:** Quick Chat opens with the message field focused; the Bot's avatar sits over the composer while it works; weather cards use new icons.
- `[L453]` **Connect apps category shelves, logos, & safeguard list:** In **Connect apps**, plugins appear on category shelves with their own logos; the connect dialog lists each safeguard on its own line.
- `[L454]` **Starred Library items & email reply context:** Library rows can be starred to pin them to the top; an email reply's **In reply to** line opens the thread in **Gmail** or **Outlook**; a Gmail reply draft displays the email it answers.
- `[L455]` **Vault CVV requirement, pagination, & secure form logos:** Saving a card to **Vault** requires its security code (CVV); Settings loads Vault items 100 at a time with **Show more**; secure form cards display the target site's logo.

#### Fixed (7)
- `[L458]` The Bot says an order or booking went through only after the store confirms it, a failed purchase says when the store doesn't take your card brand, and Pay stops early when your bank already refused the card's details.
  - → *Capability revealed:* Confirmed-receipt gating for commerce/travel orders, card-brand acceptance diagnostics, and pre-flight bank-refusal short-circuiting during Pay execution.
- `[L459]` A routine that buys on its own pays only when the checkout total is within your limit and no higher than the lowest price it found, and otherwise waits for your Pay tap.
  - → *Capability revealed:* Dual price-ceiling guard on autonomous buying routines (user max limit AND lowest-found-price check), with automatic fallback to manual Pay confirmation card.
- `[L460]` Book on a hotel card starts on the hotel's own site, a hotel that can't load rates says so within 45 seconds, and an expired car rental opens fresh details instead of failing.
  - → *Capability revealed:* Direct-site hotel booking launch, 45-second rate-fetch timeout handling, and automatic stale car-rental quote refresh.
- `[L461]` A blank chat repaints when the window comes back, Scroll to bottom reaches the end even while messages are still moving, and the app returns with its window after an update.
  - → *Capability revealed:* Desktop renderer window-restore repaint recovery, streaming-aware Scroll-to-bottom tracking, and post-update window restoration.
- `[L462]` A live call switches to a newly plugged-in default microphone, dictation keeps your words when you open a file or switch chats, and on a call the Bot stays quiet until it has news.
  - → *Capability revealed:* Hot-swappable default audio input device switching during live calls, cross-view persistent dictation buffer, and silent-hold etiquette on calls until updates occur.
- `[L463]` Asking the Bot to remove apps works in more languages and phrasings, and a connect card appears only when an app says you are signed out.
  - → *Capability revealed:* Multilingual natural-language app disconnection/removal intents, and strict auth-state gating for connect cards.
- `[L464]` When you edit a Slack message, the Bot works from the newest wording, it reads the full text of long X posts, and a video sent earlier in a texted group reaches the Bot later.
  - → *Capability revealed:* Slack message-edit re-ingestion, long-form X post full-text retrieval, and historical MMS/group-text video attachment access.

#### Removed (2)
- `[L467]` **Built-in Mac Obsidian removed & QuickBooks Privacy Mode dropped:** On macOS, the built-in **Obsidian** connector is removed (the marketplace Obsidian connector remains); connecting **QuickBooks** no longer prompts to enable Privacy Mode.
- `[L468]` **WA & IL outbound call restriction lifted:** Outbound phone calls are no longer refused for people or numbers in Washington or Illinois.

---

### 2. Grok Bot 1.3.0 — Nov 24, 2026 (104 items: 25 New, 33 Improved, 43 Fixed, 3 Removed)
**Headline:** *Smarter Slack Bots, restock alerts, org controls*

#### New (25)
- `[L474]` **Bot-to-Bot handoff answers in Slack DM** `[MULTI-BOT/BILLING]`: When a Bot delegates work to another Bot, the response returns in your Slack DM along with a **Connect** button for any connector the helper Bot still needs.
- `[L475]` **Also send to channel in Slack:** A Slack thread reply can also be broadcast to the channel when you ask for it to be shared there.
- `[L476]` **Slack message link forwarding & privacy boundary:** The Bot can forward a Slack message as a link, while keeping messages from private conversations confined to that conversation.
- `[L477]` **Name-wake in Slack group DMs:** Saying a Bot's name in a Slack group DM wakes it, equivalent to an `@mention`.
- `[L478]` **Recipient-requested Slack post deletion:** Whoever a Slack post was written for can ask the Bot to delete it.
- `[L479]` **Main-chat replies in Slack 1:1 DMs:** In a 1:1 Slack DM, the Bot can reply in the main chat instead of always spawning a thread.
- `[L480]` **Voice-call product Q&A synced to chat cards:** On a voice call, product questions are answered aloud while the corresponding product cards are pushed to your chat.
- `[L481]` **Meeting attendee recall:** The Bot can name who attended a meeting it joined.
- `[L482]` **Restock alerts (`Notify me`):** A sold-out product card offers **Notify me**, which monitors that seller and notifies you when the item comes back in stock.
- `[L483]` **Mobile single-product `Buy now`:** A single-product card on iPhone and Android shows **Buy now** whenever the chat can purchase it.
- `[L484]` **Multi-item order deep-link with preselected options:** On an order containing multiple products, clicking an item opens that product page with your ordered variants/options already selected.
- `[L485]` **Email Bcc support:** Email drafts support **Bcc**, both on the draft card and in **Mac Mail**.
- `[L486]` **Account device management & offline phone removal:** Settings lists all devices on your account and lets you remove an offline phone.
- `[L487]` **Org domain-restricted connector accounts** `[MULTI-BOT/BILLING]`: Organizations can restrict members to connecting only accounts on the organization's own domains.
- `[L488]` **Helper-opened widgets in main chat:** A widget opened by one of the Bot's helpers (such as a **Salesforce** card) now renders directly in your main chat.
- `[L489]` **X Money pre-issuance balance check:** When your **X Money** balance is insufficient, the purchase is refused before issuing a virtual card and the Bot asks you to add funds or pay another way.
- `[L490]` **Ashby recruiting connector:** With **Ashby** connected, the Bot answers recruiting questions about candidates, interviews, jobs, and offers.
- `[L491]` **Unadded Team Bots in `@` menu** `[MULTI-BOT/BILLING]`: Typing `@` in chat also lists team Bots you can reach even if you haven't added them yet.
- `[L492]` **Bank-refused Vault card status & targeted fix:** A saved card refused by its bank displays **Needs an update** in your Vault, and the Bot asks for the specific refused detail before reporting failure.
- `[L493]` **Gmail draft `Remove signature` toggle:** An editable Gmail draft displaying a signature offers a **Remove signature** control so the email sends without it.
- `[L494]` **Bundled Microsoft Teams sign-in:** Signing in to Microsoft with a work or school account can connect **Microsoft Teams** alongside other Microsoft apps.
- `[L495]` **Work/school vs. personal Microsoft account picker:** Connecting **Outlook**, **Outlook Calendar**, or **OneDrive** offers a work/school account plus a separate choice for personal **Outlook.com**, **Hotmail**, or **Live** accounts.
- `[L496]` **Disconnect notices for Okta, Warp, Salesforce:** When **Okta**, **Warp**, or **Salesforce** terminates a connection, the Bot sends a short note with a card to sign in again.
- `[L497]` **Unlinked Microsoft Teams guest replies** `[Teams]` `[MULTI-BOT/BILLING]`: In Microsoft Teams, someone who hasn't linked a Grok Bot account can still get a reply from the team's Bot, accompanied by a one-time note explaining what linking adds.
- `[L498]` **Invite-link join approval queue** `[Teams]` `[MULTI-BOT/BILLING]`: Team admins can require approval before invite-link visitors join, and review pending requests on a **Requests** tab on the Members page.

#### Improved (33)
- `[L501]` **Purchase approval card settled states:** A purchase requiring approval shows an approval card that settles to **Approved**, **Declined**, or **Expired** matching your response.
- `[L502]` **Late approval wake-up:** An approval arriving after the Bot stopped waiting wakes the Bot to finish the purchase and report back.
- `[L503]` **Concise Slack reply style:** Slack replies default to one short plain paragraph without bold labels, headings, or lists unless a breakdown is requested.
- `[L504]` **Slack channel etiquette:** The Bot follows Slack etiquette, e.g., not replying to a simple thank-you with another message.
- `[L505]` **Slack media transcript fallback & speaker local times:** When the Bot can't play a Slack voice or video clip, it answers from Slack's transcript; replies can reflect each speaker's local time.
- `[L506]` **Hotel pricing currency & rating display:** Hotel results show estimated nightly prices in your local currency, lead with nightly price, and display rating out of 5 beside the star icon.
- `[L507]` **Out-of-budget hotel fallback:** When no hotels match your budget, the Bot shows the closest rooms above budget or searches the web and discloses that those prices are not live.
- `[L508]` **Checkout Link card ordering:** Checkout displays three **Link** cards alongside your other wallets and lists any additional Link cards last.
- `[L509]` **Pre-order payment-field verification:** Before sending an order card, the Bot verifies the checkout page has a card input field, and otherwise names the payment methods that page accepts. <!-- allow-word: glossary -->
- `[L510]` **Verbatim checkout error reporting:** After a decline, sold-out item, or price change, the Bot repeats what the checkout page reported.
- `[L511]` **Selectable product page text:** On a product page, store, title, price, and details are text-selectable, and selecting text no longer triggers opening the store.
- `[L512]` **X draft carousel & sent states:** Three or more X drafts in one message render in a single horizontal carousel; sent drafts transition to **Replied**, **Posted**, or **Sent**.
- `[L513]` **Invite dialog pills & toast** `[MULTI-BOT/BILLING]`: The invite dialog converts typed emails into removable pills, labels the input **Emails**, and closes with a toast once all invites send.
- `[L514]` **App-wide sentence case:** Settings, menus, dialogs, and error titles across the app use sentence case.
- `[L515]` **Unified skill rows & open-book iconography:** Skill rows show a readable name plus a one-line description, and every skill row, chip, and card uses the same open-book icon.
- `[L516]` **Branded connector sign-in & neutral cancel page:** Connector sign-in pages show that connector's logo beside the Grok Bot mark; canceled sign-ins display a neutral page.
- `[L517]` **Interactive PDF viewer links:** Links inside PDFs work in the viewer — external URLs open externally and internal links jump to the target page.
- `[L518]` **Always-available staged image markup:** Image markup is always accessible on a staged image (**Mark up image** on desktop, **Edit** on mobile).
- `[L519]` **Full long-skill adherence:** The Bot follows a loaded skill completely, including instructions in the middle of a long skill.
- `[L520]` **Helper delegation completion guarantee:** After delegating work to a helper, the Bot either finishes the turn or sends a status update.
- `[L521]` **Failed local connector diagnostics:** A connector that failed to start displays its last error plus a hint for fixing its launch command.
- `[L522]` **Microsoft Teams full-name `@mentions`:** In Microsoft Teams, asking the Bot to greet or ping a person or another Bot `@mentions` the full name, and a mentioned Bot wakes and can reply.
- `[L523]` **One-dialog personal-to-team upgrade & invite** `[MULTI-BOT/BILLING]`: Users on a personal plan can create a team and invite teammates in a single dialog.
- `[L524]` **Self-completion before replying:** If a draft reply would leave part of the user's request undone and the Bot can finish it, the Bot completes that work before answering.
- `[L525]` **Graceful hotel search failure fallback:** When a live hotel search fails, the Bot still replies with hotel names and a lowest stay price.
- `[L526]` **Background-task missing connector card:** When a background task identifies an uninstalled connector it needs, chat shows a card to add it.
- `[L527]` **Non-blocking Connect apps list:** **Connect apps** renders the app catalog immediately while checking connection statuses asynchronously.
- `[L528]` **Concise app naming & descriptions:** App lists, search suggestions, and connector cards display shorter app names with a one-sentence description.
- `[L529]` **Plugin header Connect state machine:** A plugin needing sign-in displays **Connect** at the top of its page, transitioning to **Connecting…** during auth and **Retry** on failure.
- `[L530]` **Singular/plural app search matching:** Searching for an app matches singular/plural variants (e.g., `grocery` matches `groceries`).
- `[L531]` **Delivery address coverage check & order outcome reporting:** Delivery addresses are verified for service coverage before saving; after paying for a delivery order, the Bot states whether it was placed or why it failed.
- `[L532]` **Copied Bot sign-in checklist** `[MULTI-BOT/BILLING]`: After copying a Bot to a new account, its first reply lists which apps need a fresh sign-in.
- `[L533]` **Auto-review Allow list LRU eviction with 7-day protection:** When your Auto-review Allow list is full, saving a new rule evicts the least-used rule while preserving any rule saved within the last week.

#### Fixed (43)
- `[L536]` Card numbers, expiry dates, and security codes copied into a saved memory are replaced with removed placeholders.
  - → *Capability revealed:* PCI/payment-credential redaction filter in the memory persistence layer.
- `[L537]` A saved card is left untyped when a checkout box is meant for a postal code, email, phone, or name, and split card fields are filled in full.
  - → *Capability revealed:* Semantic field classification for Vault checkout autofill plus multi-input split credit card field filling.
- `[L538]` When a store refuses a saved card's brand, the Bot names the brands that page takes and offers a card the store accepts.
  - → *Capability revealed:* Checkout page card-brand scraping paired with Vault alternative-card matching.
- `[L539]` A checkout that reports an order reference counts as confirmed, and Pay with no checkout started says so and points you at your email.
  - → *Capability revealed:* Order-reference confirmation heuristics and orphan-Pay-tap recovery pointing users to email receipts.
- `[L540]` A shopping card with a missing photo tries the next one and falls back to an image icon instead of leaving a gap.
  - → *Capability revealed:* Multi-photo fallback chain and placeholder iconography on shopping cards.
- `[L541]` Product photos with busy edges or cut-out backgrounds sit on a blurred copy or a white backdrop instead of gray bars.
  - → *Capability revealed:* Adaptive product-image framing (blurred bleed vs. clean white backdrop for transparent/cut-out imagery).
- `[L542]` Where to buy lists each offer under the seller it came from, so Buy now and Notify me follow that seller.
  - → *Capability revealed:* Multi-seller offer comparison ("Where to buy") with seller-scoped purchase and restock-alert bindings.
- `[L543]` After a progress update the Bot sends only the new part of its answer, instead of repeating what you already read.
  - → *Capability revealed:* Incremental delta messaging following mid-turn progress updates.
- `[L544]` A refused or failed view of the Bot's computer says the view is off, unavailable, or failed to load, instead of sitting on Connecting.
  - → *Capability revealed:* Distinct Bot Computer screen-stream error states (`off`, `unavailable`, `failed to load`).
- `[L545]` Opening the Bot's computer shows its screen even when the computer answers slowly, and a denied screen fails at once.
  - → *Capability revealed:* Tolerant slow-connect timeout vs. fast-fail permission denial for remote Bot Computer viewing.
- `[L546]` A message keeps retrying after a dropped or busy request and then lands, instead of stopping at Failed to send.
  - → *Capability revealed:* Automatic client-side message send retry queue on transient network/server errors.
- `[L547]` Library skills past the old limit of 100 load, search, and save, and an empty save names the field that is missing.
  - → *Capability revealed:* Uncapped (>100) paginated/searchable personal Library skills store with field-level save validation.
- `[L548]` Save As and Download keep a file's extension on Windows, Download all saves every image into one folder, and a dotfile keeps its name.
  - → *Capability revealed:* Cross-platform file export (`Save As`, `Download`, bulk `Download all` for image sets, dotfile preservation).
- `[L549]` Pasting styled text from a document inserts the text instead of staging it as an image attachment, and a pasted secret keeps its line breaks.
  - → *Capability revealed:* Smart clipboard paste disambiguation (rich text vs. image) and multiline secret-input pasting (e.g., PEM/SSH keys).
- `[L550]` Shift+Enter on an empty bullet leaves the list instead of stacking more empty bullets.
  - → *Capability revealed:* Rich-text/markdown list editing behavior inside the chat composer.
- `[L551]` Clicks in the gaps between sidebar rows and pinned tiles land on the nearest one.
  - → *Capability revealed:* Pinned tiles and gap-forgiving hit-testing in the sidebar.
- `[L552]` A Bot name in a chat chip wraps with the message, and a reply that names a Bot shows that Bot's own avatar and color `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Inline Bot mention chips with per-Bot avatar and theme color rendering inside messages.
- `[L553]` Edits typed while dictation is on stay in the box, and a drag selection in the composer stays put.
  - → *Capability revealed:* Concurrent keyboard editing + live voice dictation in the composer.
- `[L554]` A sign-in you cancel in the app still finishes when the browser hands you back.
  - → *Capability revealed:* Browser-to-app OAuth callback completion even after premature in-app cancellation.
- `[L555]` A plugin row with one signed-in account reads Connected when another account on the same connector still needs to connect.
  - → *Capability revealed:* Multi-account support per connector plugin with partial-connection status semantics.
- `[L556]` A custom connector whose process has stopped starts again and the refused call is tried once more.
  - → *Capability revealed:* Local/custom MCP connector process crash recovery + automatic single tool-call retry.
- `[L557]` Connecting an app says Added while its skills finish syncing, and the skills appear when the sync is done.
  - → *Capability revealed:* Asynchronous plugin-bundled skill synchronization triggered on connector install.
- `[L558]` A Bot tagged in a Slack or Microsoft Teams thread keeps hearing later messages instead of leaving after five silent replies.
  - → *Capability revealed:* Persistent thread-subscription listener in Slack and Microsoft Teams after tagging, even across silent/no-op turns.
- `[L559]` A new Team Bot's first direct message shows its shared description instead of its private instructions `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Separation between a Team Bot's public/shared description and private system instructions.
- `[L560]` Signing out ends the Grok Bot session, and a time zone counts as saved only once the server stores it for the signed-in account.
  - → *Capability revealed:* Server-persisted per-account time zone setting and full session revocation on sign-out.
- `[L561]` A scheduled routine that hits a passing database error runs on its retry instead of being dropped.
  - → *Capability revealed:* Fault-tolerant scheduled routine execution with transient DB error retry.
- `[L562]` A departing member's scheduled meetings are cancelled, and their personal routines pause with a note in the Bot's chat `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Team member offboarding lifecycle: auto-cancels scheduled meetings and pauses personal routines with chat notifications.
- `[L563]` After buying a plan, Grok Bot grants access on the next check instead of holding a cached refusal for up to five minutes `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Real-time subscription entitlement refresh upon plan purchase.
- `[L564]` A 1Password pairing failure explains how to disconnect Grok Bot and connect again, and a connect that races a token refresh still saves the key.
  - → *Capability revealed:* 1Password device/key pairing protocol with token-refresh concurrency safety and recovery guidance.
- `[L565]` In a conversation several people can read, the Bot refuses to save or forget notes meant for only one person `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Multi-user conversation privacy guard preventing single-user personal memory mutations in shared chats.
- `[L566]` A large write to a git control file asks you to approve it first.
  - → *Capability revealed:* Security guard requiring explicit user approval on large writes to git control files (e.g., `.git/config`, hooks).
- `[L567]` Destructive Google Analytics tools ask for approval before they run, and the card gives that reason.
  - → *Capability revealed:* Built-in Google Analytics connector with per-tool destructive-action approval cards carrying explanatory rationale.
- `[L568]` A Slack draft shows the other person's name on its To row, and no draft card is offered for a Slack Connect conversation.
  - → *Capability revealed:* Resolved DM recipient names on Slack draft cards and intentional suppression of draft cards in Slack Connect channels.
- `[L569]` The usage line in the account menu stops at 99% until usage reaches the limit, and the weekly tray clears once on-demand spend is on `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Usage meter percentage clamping in account menu and on-demand spend/overage billing mode clearing weekly limit trays.
- `[L570]` A reply made of table rows that left out the divider row renders as a table.
  - → *Capability revealed:* Forgiving Markdown table parser tolerating missing header-separator rows.
- `[L571]` Switching views no longer slides the details pane shut and open, and creating a Bot keeps the header lined up with the pane.
  - → *Capability revealed:* Persistent right-hand details pane state across view navigation and Bot creation.
- `[L572]` Before saying an app is not connected or cannot do something, the Bot checks that app's connection.
  - → *Capability revealed:* Live connector-state verification before asserting missing connections or capability denials.
- `[L573]` Connecting Microsoft Teams no longer needs an admin to approve channel-message access first, and chats work without it.
  - → *Capability revealed:* Incremental/least-privilege Microsoft Teams OAuth scopes enabling DM/chat use without tenant-admin channel consent.
- `[L574]` Microsoft Teams shows in the connector catalog, and a team Bot can install it `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* First-class Microsoft Teams listing in the connector catalog installable by Team Bots.
- `[L575]` A routine's report reaches your chat when the Bot's computer is on your private network.
  - → *Capability revealed:* Private-network/tailnet Bot Computer routine result delivery back to main chat.
- `[L576]` Connect on a chat card for a server reachable only on your private network opens sign-in and finishes it.
  - → *Capability revealed:* Private-network OAuth/sign-in flow initiated directly from an inline chat connect card. <!-- allow-word: glossary -->
- `[L577]` Connecting X Money tries another of your X accounts when the first one has no X Money account.
  - → *Capability revealed:* Multi-X-account fallback discovery during X Money wallet linking.
- `[L578]` When a site in the Bot's browser asks for a security key and none is plugged in, the prompt says so and stops after a short wait.
  - → *Capability revealed:* WebAuthn/FIDO2 hardware security-key detection and bounded-wait error feedback in the Bot's browser.

#### Removed (3)
- `[L581]` **Shopping card follow-up buttons removed:** Shopping cards no longer display follow-up buttons below products on desktop or mobile.
- `[L582]` **Flight ranking badges & comparison pills removed:** Flight rows no longer show **Best**, **Cheapest**, or **Fastest** labels, or pills comparing a row to the top pick.
- `[L583]` **Hotel detail card bottom buttons removed:** **Book** and **Refresh prices** no longer appear beneath the hotel detail card.

---

### 3. Grok Bot 1.2.3 — Nov 18, 2026 (31 items: 4 New, 15 Improved, 12 Fixed, 0 Removed)
**Headline:** *Tool permissions and routine reconnect cards* (`Includes 1.2.1 and 1.2.2`)

#### New (4)
- `[L591]` **Per-tool 4-tier connector permissions:** Connector pages allow configuring every individual tool as **Always allow**, **Auto-review**, **Needs approval**, or **Blocked**.
- `[L592]` **MCP App message buttons:** Clicking a message button inside an **MCP App** populates its text into the chat composer ready for you to send.
- `[L593]` **18+ age requirement:** Signing up for Grok Bot requires being 18 or older.
- `[L594]` **Team admin GitHub tool restrictions** `[Teams]` `[MULTI-BOT/BILLING]`: Team admins can restrict which tools the built-in **GitHub** connector exposes, and the Bot informs users when an admin limited a tool.

#### Improved (15)
- `[L597]` **Multi-channel routine reconnect alerts:** When a routine needs you to reconnect an account, its reconnect card is also sent as a push/desktop notification and as a **Slack** or **Microsoft Teams** DM.
- `[L598]` **Routine pause on lost auth:** A routine that loses a connector sign-in automatically skips scheduled runs until you sign back in.
- `[L599]` **Routines read prior chat history:** Routines can read the earlier conversation in the chat where they run.
- `[L600]` **Helper signed-out reconnect card:** When a connector used by a Bot's helper is signed out, a reconnect card surfaces in your main chat.
- `[L601]` **Connector-first routing over browser:** For any site with an available connector, the Bot uses the connector (or shows its connect card) before falling back to opening the browser.
- `[L602]` **Structured 4-bucket memory model:** The Bot maintains separate memories for **people and organizations**, **your profile**, **your standing instructions**, and **your projects**.
- `[L603]` **X connect card on demand:** Asking for an X post when **X** isn't connected shows the X connect card.
- `[L604]` **Default auto top-up on credit purchase** `[MULTI-BOT/BILLING]`: With a saved card and no existing top-up rule, **Buy credits** opens with automatic top-up turned on by default.
- `[L605]` **Per-turn persistent MCP App cards:** Each turn retains its own **MCP App** card instead of newer cards replacing earlier ones.
- `[L606]` **Airline-specific flight booking & safe link handoff:** When booking flights, the Bot follows each airline's specific booking flow and hands you the checkout link instead of re-clicking if final purchase confirmation cannot be verified. <!-- allow-word: glossary -->
- `[L607]` **Blocked-connector explanations in Slack & X Chat** `[Teams]` `[MULTI-BOT/BILLING]`: In Slack and X Chat, requesting a team-admin-blocked connector yields a reply stating it is blocked and why.
- `[L608]` **MCP settings remediation hint on tool block** `[Teams]` `[MULTI-BOT/BILLING]`: When a team rule blocks a Bot tool, the Bot explains that a team admin can change it in the team's **MCP settings**.
- `[L609]` **GitHub connector governed by MCP allowlist** `[Teams]` `[MULTI-BOT/BILLING]`: The built-in **GitHub** connector obeys the team's MCP allowlist and is disabled unless explicitly allowed by a rule.
- `[L610]` **Team MCP rules override IdP-managed plugins** `[Enterprise]` `[MULTI-BOT/BILLING]`: Team admin MCP rules also block plugins managed by your identity provider, marking them **Blocked by team admin** in the connector list.
- `[L611]` **Meeting transcript & notes data retention** `[Teams]` `[MULTI-BOT/BILLING]`: Team data retention policies also purge meeting transcripts and notes older than the team's retention limit.

#### Fixed (12)
- `[L614]` The usage limit tray goes away after you add credits `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Live usage-limit tray dismissal upon credit top-up.
- `[L615]` After you change plans, the usage limit warning clears once the new plan takes effect `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Plan-change reactive clearing of usage-limit warning banners.
- `[L616]` When a connector you already connected is missing its tools, the Bot reloads them and continues in the same reply.
  - → *Capability revealed:* Mid-turn dynamic tool-schema reload for already-connected connectors.
- `[L617]` Pressing Send again on a draft card while the first send is still running no longer leaves the card stuck on Sending.
  - → *Capability revealed:* Idempotent/re-entrant send button handling on draft cards.
- `[L618]` Photos and PDFs you send from the phone reach your Bot's computer, so it can open them.
  - → *Capability revealed:* Mobile-to-Bot-Computer attachment bridge for photos and PDFs.
- `[L619]` Macs show their computer name instead of their network host name on permission cards and in the computer list.
  - → *Capability revealed:* Multi-computer management list and computer-labeled permission cards displaying friendly macOS computer names.
- `[L620]` Product searches try again once when the search service briefly fails.
  - → *Capability revealed:* Automatic single retry on transient product-search backend failures.
- `[L621]` Published Pages no longer stall, jump, or lose their scroll position on screen when you print them.
  - → *Capability revealed:* Print-friendly rendering for published **Pages**.
- `[L622]` Personal MCP servers saved in the app follow your team's MCP allowlist and the 100-server limit `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Personal custom MCP server registry with a 100-server cap subject to team MCP allowlists.
- `[L623]` While a call transfer is still ringing, the Bot no longer says the transfer failed.
  - → *Capability revealed:* Live phone call transfer with ringing-state lifecycle tracking.
- `[L624]` On a Bot's own Slack app, a former owner is no longer treated as the owner and is asked to link their account `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Dedicated per-Bot Slack app ownership transfer and account-linking enforcement.
- `[L625]` When a Bot's owner has no seat on the Bot's team, the Bot says so once instead of retrying `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Team seat verification for Bot owners with non-looping error notification.

---

### 4. Grok Bot 1.2.0 — Nov 16, 2026 (109 items: 6 New, 39 Improved, 64 Fixed, 0 Removed)
**Headline:** *Flight redesign and hotel maps*

#### New (6)
- `[L631]` **Google phone verification QR card:** Google phone checks inside a Bot's message render as a **Google verification card** with a QR code to scan or open on your phone.
- `[L632]` **Team-wide Proactive messages toggle** `[Teams]` `[MULTI-BOT/BILLING]`: Team admins can disable **Proactive messages** for the team's Bots from the dashboard.
- `[L633]` **Enterprise SSO connector flow** `[Enterprise]` `[MULTI-BOT/BILLING]`: Connectors backed by an organization's single sign-on authenticate via **Sign in with SSO**, with the browser returning to the Bot afterward.
- `[L634]` **Full-size hotel photo lightbox viewer:** Hotel photos open in a full-size viewer displaying the hotel name, a photo counter, thumbnails, and previous/next navigation buttons.
- `[L635]` **Interactive hotel & place maps + Copy address:** Hotel and place maps add **Zoom in** and **Zoom out** buttons, the **Location** map can be dragged and recentered, and hotel pages add **Copy address**.
- `[L636]` **Mermaid diagram Copy Image as PNG:** In the expanded Mermaid diagram view, right-click and choose **Copy Image** to copy the diagram to the clipboard as a PNG.

#### Improved (39)
- `[L639]` **Redesigned flight results:** Select a flight to reveal **Full details** and **Book**, or expand it inline for baggage, change, and refund rules.
- `[L640]` **Flight search progress & booking lock:** Flight searches show live progress steps (e.g., **Searching flights**, **Checking the fare**), and **Book** buttons hide while the Bot is booking that flight.
- `[L641]` **Relaxed-filter flight fallback:** When no flights match airline, departure time, or stop filters, the Bot shows the closest options and discloses which filters it relaxed.
- `[L642]` **Tasks page Closed section, filters, & search:** The **Tasks** page groups **Done**, **Canceled**, and **Archived** tasks into one **Closed** section with per-status filters and search.
- `[L643]` **Task files pill & colored tags:** On the Tasks page, clicking a task's files pill lists and opens its files; task tags render as colored pills.
- `[L644]` **Continuous tracked-task follow-ups:** Follow-ups, corrections, and repeats of tracked work continue the existing task and build on its earlier results instead of starting a new task from scratch.
- `[L645]` **Live Page update pill preserving scroll:** When the Bot rewrites an open **Page**, a **New updates available** pill loads the latest revision while keeping your current scroll position.
- `[L646]` **Non-blocking updater & sidebar progress:** Clicking **Update** dismisses the dialog immediately, the sidebar shows checking/downloading/preparing progress, and Grok Bot restarts automatically when ready.
- `[L647]` **Live call Take over & End call confirmations:** **Take over** and **End call** on a live phone call card require confirmation so accidental clicks cannot end or transfer a call.
- `[L648]` **Full command approval visibility & hidden-character highlighting:** Command approval cards display the complete command with hidden characters highlighted, and **Allow once** permits exactly one execution.
- `[L649]` **Prompt-link confirmation & hidden-character blocking:** Opening a prompt link requires confirmation before populating a Bot's composer, and prompt links containing suspicious hidden characters are blocked outright.
- `[L650]` **Pop-out Bot window via right-click:** Open a Bot in its own window via **New window** in its right-click menu; double-clicking a sidebar row no longer pops it out.
- `[L651]` **Quick Chat element highlight & macOS page context:** In Quick Chat, the picked UI element stays highlighted in your Bot's color; on macOS, the Bot also receives the page title, URL/address, and highlighted text.
- `[L652]` **Product page option folding, About, & Reviews:** Product pages show up to four options per group with **Show all**, plus **About** and **Reviews** sections with star rating and review count.
- `[L653]` **Hotel page reviews, website link, & map sidebar:** Hotel pages display review score with stars and review count, a **Website** detail opening the hotel's site, and a map listing hotels beside it.
- `[L654]` **Locale-aware search radius units:** Hotel and car rental results display search radius in miles or kilometers matching the computer's OS settings.
- `[L655]` **Photo-quality filtering on shopping cards:** Shopping cards omit products without real photos when other results have them, and a result set with no photos renders as a text list instead of a broken card grid.
- `[L656]` **Adaptive order-tracking cadence:** Order tracking polls more frequently as delivery approaches, scaling up to **hourly** once a package is out for delivery.
- `[L657]` **Pre-order checkout contact settlement:** Before showing an order card, the Bot settles checkout contact details (such as the receipt email) so payment doesn't stall after tapping **Pay**. <!-- allow-word: glossary -->
- `[L658]` **QR-only sign-in link extraction:** When a sign-in page provides only a QR code to scan, the Bot extracts and sends its link for you to tap instead.
- `[L659]` **Auto-review for large & binary file writes:** Auto-review evaluates large and binary file writes on the Bot's computer so safe writes proceed without prompting an approval card.
- `[L660]` **Faster remote browser startup with state carryover:** The Bot's remote browser launches several seconds faster when preserving sign-ins, cookies, and open tabs.
- `[L661]` **Faster desktop automation speed:** Automations controlling the desktop type and respond much faster, matching interactive computer use.
- `[L662]` **Meeting 1-minute follow-up listening without wake word:** In meetings, the Bot picks up your answer to its question (or the remainder of your request) spoken within one minute without needing its name repeated.
- `[L663]` **Project sharing page & visibility summary** `[MULTI-BOT/BILLING]`: Asking the Bot to share a **Project** returns the Project's page and states who can join (the team, invitees only, or owner only).
- `[L664]` **Team Bot intro message details** `[Teams]` `[MULTI-BOT/BILLING]`: When you're added to a Team Bot, its intro message can describe its role, owner, and which team accounts it uses.
- `[L665]` **Desktop MCP tool toggles enforced across turns & routines:** MCP tools turned off for a server in desktop MCP settings are also hidden and refused during your own Grok Bot turns, including routines.
- `[L666]` **Multi-source flight fare checking:** Flight searches query fares across more sources for higher reliability and comparison options.
- `[L667]` **Standardized connector button labels & local indicator:** Connector controls use **Sign In**, **Sign In Again**, and **Sign Out**; local apps display **Runs on your computer** after sign-in.
- `[L668]` **Read-only team Bot skill inspection** `[Teams]` `[MULTI-BOT/BILLING]`: Users who can use but not edit a Team Bot can click its skills in chat to inspect them read-only.
- `[L669]` **Streamlined unconnected plugins in `@` menu:** Unconnected plugins in the `@` mention menu display only the plugin name and a **Connect** action.
- `[L670]` **Offline-sandboxed HTML file previews:** HTML file previews execute with network access disabled so external scripts, stylesheets, fonts, and images cannot load.
- `[L671]` **Progressive large Excel workbook viewer:** Large Excel workbooks render their initial rows immediately while remaining rows stream in.
- `[L672]` **Keyboard-accessible sidebar resizing:** The sidebar resize handle can be focused via `Tab` and resized with arrow keys, `Home`, and `End`.
- `[L673]` **Unified Security panel for network & blocked sites** `[Teams]` `[MULTI-BOT/BILLING]`: Team admins configure Grok Bot network mode, allowed destinations, and team blocked sites inside **Security**, alongside org-level blocked sites.
- `[L674]` **Scoped Group MCP allowlist imports** `[Teams]` `[MULTI-BOT/BILLING]`: Group MCP allowlist imports indicate whether each rule applies to **Local only**, **Cloud only**, or **Local and Cloud**, and require confirmation on each surface's first rule.
- `[L675]` **Customer-hosted computer setup script telemetry** `[Enterprise]` `[MULTI-BOT/BILLING]`: The **Setup** column for customer-hosted computers shows each computer's team setup script status, with revisions and failure details on hover.
- `[L676]` **Host-side team setup scripts receive Team Secrets** `[Teams]` `[MULTI-BOT/BILLING]`: Team setup scripts configured to run outside the guest container receive the team's **Team Secrets** and setup files.
- `[L677]` **Explicit Context Sync off state:** When context sync is disabled, a Project's **Notes** page and **Library** display **Context sync is not running** instead of a generic loading error.

#### Fixed (64)
- `[L680]` Chat uploads over 25 MB, including videos, reach the Bot's computer so it can open and work with them.
  - → *Capability revealed:* Large (>25 MB) file and video attachment transfer from chat into the Bot's computer filesystem.
- `[L681]` The Bot stops computer tasks stuck repeating the same clicks, and a hung click, keystroke, or wait stops after 30 seconds and tries something else.
  - → *Capability revealed:* Computer-use loop detection (repeated identical clicks) and 30-second per-action timeout recovery for hung clicks, keystrokes, or waits.
- `[L682]` Computer use clicks land on their target instead of drifting up and to the left.
  - → *Capability revealed:* Coordinate calibration/DPI scaling accuracy in visual computer-use clicking.
- `[L683]` Browser and screenshot tools wake the Bot's sleeping computer instead of refusing.
  - → *Capability revealed:* Bot Computer sleep/idle hibernation with automatic wake-on-tool-call for browser and screenshot tools.
- `[L684]` Browser and desktop tasks no longer stop with a model not offered in your region error; the Bot switches to an available model.
  - → *Capability revealed:* Regional model-availability failover specifically for browser and desktop computer-use models.
- `[L685]` Hotel searches show bookable rooms and rates for hotels that previously said their rooms couldn't be shown.
  - → *Capability revealed:* Live room-inventory and rate retrieval inside hotel detail pages.
- `[L686]` When a store doesn't accept your card's brand, the Bot offers a new order card with an accepted payment option instead of stopping. <!-- allow-word: glossary -->
  - → *Capability revealed:* Automated fallback order-card generation substituting an accepted payment method/card brand.
- `[L687]` When X Money card payments aren't enabled for your account, the Bot says so and offers the same order with another payment method.
  - → *Capability revealed:* X Money virtual-card entitlement check with alternate-payment order-card fallback.
- `[L688]` Shopping and product cards appear reliably, including when the reply also links a product, and order and shipment cards appear in their task's thread.
  - → *Capability revealed:* Coexistence of rich shopping/product cards with inline product links, plus thread-scoped routing of order and shipment cards to their originating task thread.
- `[L689]` The Bot reliably notices when a checkout declines your card or asks for it again, and uses your own email for receipts and order updates.
  - → *Capability revealed:* Checkout decline/re-prompt detection and automatic use of the user's personal email for order receipts and updates.
- `[L690]` Approving a purchase card while the Bot replaces it no longer shows the new card as expired, and the replaced card shows as expired.
  - → *Capability revealed:* Superseding/versioned purchase-approval card state transitions preventing race conditions between approval and card replacement.
- `[L691]` Card numbers, expiry dates, and security codes are removed from memories, including long ones, team memory, Bots shared as templates, and forget requests held for review.
  - → *Capability revealed:* Multi-surface PCI scrubbing spanning long personal memories, shared team memory, Bots exported/shared as templates, and queued forget requests held for review.
- `[L692]` Before filling a saved login, the Bot opens the site's sign-in page, and a fill that stalls stops after two minutes.
  - → *Capability revealed:* Automated navigation to sign-in pages prior to Vault/1Password credential injection, bounded by a 2-minute timeout. <!-- allow-word: glossary -->
- `[L693]` When filling a form you answered, the Bot checks the open tab, so a crafted page address can't send your answers to another site.
  - → *Capability revealed:* Origin/tab verification security check before injecting user-submitted secure-form answers, defending against cross-site form-fill hijacking.
- `[L694]` Connectors linked through your own account work in your private Grok Bot chats instead of showing as not connected.
  - → *Capability revealed:* Per-user personal connector inheritance into private chats.
- `[L695]` Connected apps no longer disappear for hours after a brief outage, and your MCP tools stay available when the server list briefly can't be read.
  - → *Capability revealed:* Resilient connector/MCP metadata caching preventing transient backend outages from unmounting user tools.
- `[L696]` Changes to your team's MCP allowlist and connector settings take effect right away, including after you add, edit, or remove a skill `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Real-time policy cache invalidation for team MCP allowlists, connector settings, and skill mutations.
- `[L697]` On Slack and X Chat, replies about a connector or plugin your team admin blocked name it and say it's disabled by your admin `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Cross-channel (Slack & X Chat) policy-denial messaging identifying the exact admin-disabled connector/plugin.
- `[L698]` When a team admin has turned MCP servers off, the Bot refuses adding one right away instead of showing an approval card first `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Pre-approval policy gating that rejects MCP server additions immediately when org/team policy disables MCP servers.
- `[L699]` Group MCP rules that list no servers keep the team's MCP servers, and Local only or Cloud only rules keep team servers allowed for Grok Bot `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Hierarchical Group + Team MCP rule composition semantics across Local and Cloud execution surfaces.
- `[L700]` In Slack, a shared Bot's sign-in link for a team-added connector opens a working sign-in page `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Per-user OAuth sign-in links generated inside Slack for connectors installed on a shared Team Bot.
- `[L701]` Skill links in replies on Slack and Teams show as their plain name instead of raw link text.
  - → *Capability revealed:* Channel-specific formatting downgrading internal skill deep-links to clean plain names in Slack and Microsoft Teams.
- `[L702]` A Grok Bot running on a team's own computer no longer picks up skills from the owner's personal computer `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Tenant/computer isolation separating team-hosted Bot computers from an owner's local personal computer skills.
- `[L703]` An email to your Bot's inbox wakes a bot on that inbox's team, never one from another team `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Team-scoped routing for dedicated Bot email inboxes.
- `[L704]` Grok Bot can read and upload SharePoint files in chats with no team selected.
  - → *Capability revealed:* Built-in **SharePoint** file read and upload support in personal/teamless chats.
- `[L705]` Meeting notes no longer get dropped when they take longer than 45 seconds to write.
  - → *Capability revealed:* Asynchronous long-running meeting-note generation supporting >45-second synthesis.
- `[L706]` Transferring a Grok Bot's ownership completes reliably and pauses the previous owner's routines `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Bot ownership transfer workflow with automatic suspension of the departing owner's personal routines.
- `[L707]` Routines finish running their code before reporting back, and a routine deleted elsewhere is reported as already deleted.
  - → *Capability revealed:* Code-executing routines that await script completion before reporting, plus cross-client routine deletion awareness.
- `[L708]` Work handed to another of your bots no longer leaves a task stuck in For Review `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Inter-Bot task delegation integrated with the Tasks **For Review** lifecycle state.
- `[L709]` The Bot recovers when its code checker times out or a server hiccups mid-task, instead of ending with the work undone.
  - → *Capability revealed:* Built-in code verification/checker step in agentic execution with timeout and transient-error recovery.
- `[L710]` A connector tool with a self-referencing input schema no longer stops the Bot from using your other connector tools.
  - → *Capability revealed:* Recursive JSON Schema isolation in MCP/connector tool loading so one malformed/recursive schema cannot poison sibling tools.
- `[L711]` Asking for a usage breakdown of more than 20 bots or routines lists the top 20 with a note instead of failing `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Conversational per-Bot and per-routine usage/credit breakdown query capped cleanly at top 20.
- `[L712]` Publishing a skill to your team refuses links and unreadable files in its folder and names the entry to fix `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Team skill package publishing from multi-file folders with symlink/unreadable-file security validation.
- `[L713]` With a proxy set on the Bot's computer, healthy windows no longer restart, and taking over to sign in brings the open page forward.
  - → *Capability revealed:* HTTP/network proxy configuration on Bot Computers plus human-in-the-loop "take over to sign in" browser foregrounding.
- `[L714]` Editing a Page with the Bot keeps its summary, link preview card, live data, and visualizations, and printing or saving it as PDF includes the whole Page.
  - → *Capability revealed:* Rich **Pages** document architecture supporting summaries, link preview cards, live data bindings, visualizations, incremental Bot edits, and full-document PDF export/print.
- `[L715]` The consent page for connecting an outside app to Grok Bot loads reliably for users with many bots `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Grok Bot acting as an OAuth/consent provider allowing external third-party apps to connect to a user's Bots.
- `[L716]` Grok Bot no longer says your phone isn't connected when the device status check is slow or the app is briefly in the background.
  - → *Capability revealed:* Live paired-phone connectivity bridge for mobile-side actions (e.g., iPhone reminders, phone file transfers).
- `[L717]` The Test Setup Scripts panel in team settings masks Team Secrets and setup file URLs that scripts print `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* **Test Setup Scripts** runner in team settings with stdout/stderr redaction of Team Secrets and signed setup-file URLs.
- `[L718]` Clicking Update installs the newest build, including when a newer version is downloading or a restart for an update failed on macOS.
  - → *Capability revealed:* Self-updating desktop app pipeline handling concurrent downloads and failed macOS restart recovery.
- `[L719]` When a monthly spend limit blocks sends after buying credits, the banner stays visible and offers Increase limit `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Separate monthly spend cap distinct from credit balance, with an inline **Increase limit** recovery CTA.
- `[L720]` The Messages connector reads chats on macOS 14 and earlier, and older Macs say they need macOS 14 or later.
  - → *Capability revealed:* Local macOS **Apple Messages** connector (with macOS 14+ OS requirement messaging on unsupported versions).
- `[L721]` The plugins dialog loads plugin status and skills for people on several teams, and plugins your admin disabled hide their Setup section `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Multi-team plugins dialog showing per-plugin skills and hiding Setup controls for admin-disabled plugins.
- `[L722]` Signing out on desktop switches you to your other saved account instead of showing the sign-in screen `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Multi-account desktop session switching with automatic fallback to another saved account on sign-out.
- `[L723]` Connectors that need a data center before sign-in show a connect card where you pick it, and Connect shows Connecting… until you're signed in.
  - → *Capability revealed:* Pre-OAuth regional data-center selector embedded directly in inline chat connect cards. <!-- allow-word: glossary -->
- `[L724]` Connectors on the From Grok shelf in Connect Apps show their logos and their server's host.
  - → *Capability revealed:* Curated **From Grok** first-party/hosted connector shelf displaying brand logos and underlying server hostnames.
- `[L725]` Read-only tools in the built-in pull request connector count as reads, so Read-only bots can use them `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Built-in **pull request** connector with read/write tool classification and a **Read-only bot** permission tier.
- `[L726]` Inline MCP App cards fill the conversation width and expand to their full height, so tall widgets are no longer cut off.
  - → *Capability revealed:* Full-width, auto-expanding inline **MCP App** iframe/widget cards inside chat threads.
- `[L727]` Hotel photos load reliably, and hotel, car rental, and place pages scroll every tile and room card into view and let you select text.
  - → *Capability revealed:* Dedicated full detail pages for hotels, car rentals, and places with scrollable tile/room cards and text selection.
- `[L728]` After a declined or cancelled flight booking, the trip card shows Book again, and expired cheaper fares no longer show a Book for button.
  - → *Capability revealed:* Flight trip card lifecycle supporting **Book again** retries and hiding stale **Book for [price]** buttons on expired fares.
- `[L729]` Clicking a link inside a Page opens it in your browser, even on Pages with draggable strips or carousels.
  - → *Capability revealed:* Interactive Pages supporting draggable horizontal strips and carousels alongside external browser links.
- `[L730]` Pressing Enter twice quickly on a Search result opens it without sending the draft in the Prompt.
  - → *Capability revealed:* Keyboard focus isolation between Search results and the main Prompt composer.
- `[L731]` Closing menus, dialogs, and panels with Escape returns keyboard focus to where you were, and dialogs open with focus on their first field.
  - → *Capability revealed:* Accessible focus-management stack across menus, dialogs, and panels.
- `[L732]` Keyboard shortcuts in a popped-out chat act on that window, and shortcuts no longer change the chat behind an open dialog.
  - → *Capability revealed:* Multi-window desktop keyboard-shortcut scoping and modal dialog shortcut trapping.
- `[L733]` On Linux, the title bar Minimize, Maximize, and Close buttons work while a dialog that can't be dismissed is open.
  - → *Capability revealed:* Native Linux desktop client with custom window title bar controls even during non-dismissible modals.
- `[L734]` The Thinking indicator stays on a running turn after a reload or relaunch, and shows when a credit grant pays for the reply `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Server-synced running-turn **Thinking** indicator surviving app reload/relaunch, plus visibility when promotional/credit grants fund a turn.
- `[L735]` The Tasks list and the chat header agree on which tasks are working, scrolling fast no longer shows blank rows, and long task titles truncate.
  - → *Capability revealed:* Virtualized Tasks list synchronized with active-task status indicators in the chat header.
- `[L736]` A Bot profile's Routines section no longer gets stuck on Loading…, and a saved time zone that isn't valid no longer breaks it.
  - → *Capability revealed:* Per-Bot profile view containing a **Routines** management section resilient to invalid stored time zones.
- `[L737]` Webhook routines on shared team Bots explain that only the owner can get the URL and key, or that team settings block personal API keys `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Owner-restricted webhook routine URL/secret-key access on shared Team Bots and a team policy switch blocking personal API keys.
- `[L738]` A teammate's new or shared bot no longer flashes in your own bot list in the sidebar and tray `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* System tray + sidebar personal Bot list scoped cleanly apart from teammates' Bots.
- `[L739]` A skill name after @ in a reply, such as `@pack-for-rain`, links to the skill, and prompt links no longer fill a message box.
  - → *Capability revealed:* Inline clickable `@skill-name` citations in assistant replies and safe prompt-link handling.
- `[L740]` Searching the `Ctrl+K` palette for emoji or symbols finds Bots and Pages with them in their names.
  - → *Capability revealed:* `Ctrl+K` command/quick-jump palette indexing Bots and Pages including Unicode emoji and symbols.
- `[L741]` Link preview cards close when you click outside or scroll, and checklists in chat match the spacing of other lists.
  - → *Capability revealed:* Interactive hover/popover link preview cards and Markdown checklist rendering in chat messages.
- `[L742]` Changing the language keeps Settings open on the same section, and onboarding fits small windows.
  - → *Capability revealed:* Live in-place UI localization switching in Settings and responsive small-window onboarding.
- `[L743]` Plugin account names over 255 characters show the limit inline, and the avatar editor no longer errors when the Bot's computer is unreachable.
  - → *Capability revealed:* Named multi-account plugin labels (255-char limit) and decoupled Bot avatar editor independent of Bot Computer availability.

---

### 5. Grok Bot 1.1.0 — Nov 13, 2026 (73 items: 25 New, 27 Improved, 21 Fixed, 0 Removed)
**Headline:** *Gift Concierge, X drafts, and meeting controls*

#### New (25)
- `[L752]` **Gift Concierge Bot template:** Choose the **Gift Concierge** template to maintain a budgeted gift list, research ideas, track deliveries, and buy only gifts you approve.
- `[L753]` **Gift row on order cards:** Gift orders display a **Gift** row showing the recipient, gift message, gift receipt status, and whether it arrives in time.
- `[L754]` **Multi-payment single-tap order card:** A single order card can bundle multiple separate payments and approve all of them with one **Pay** tap. <!-- allow-word: glossary -->
- `[L755]` **X Chat & X post draft cards:** Bots render **X Chat** messages and **X** posts as interactive draft cards with **Send**, **Discard**, **Post**, and **Reply**, publishing only after confirmation.
- `[L756]` **X profile hover cards:** Hovering an X `@mention` or `x.com` profile link pops up a profile card showing **Follow**, bio, and follower counts.
- `[L757]` **iPhone geofenced location reminders:** Bots can add, edit, or remove an **iPhone** reminder triggered when you arrive at or leave a physical place.
- `[L758]` **Meeting `Disable Interactivity` & `Turn Off Camera` controls:** Choose **Disable Interactivity** to keep the Bot in a meeting silently without speaking or posting, and **Turn Off Camera** to hide its video feed.
- `[L759]` **Listen-only default for large/external meetings:** On large or external calls, the Bot joins in listen-only mode and asks you whether the meeting is trusted before participating.
- `[L760]` **Conversational voice, speed, & call language switching:** Ask the Bot in chat to change its voice, speaking speed, or the language it speaks on phone calls.
- `[L761]` **Cross-Bot recent call history:** Bots can list your **20 most recent calls** across all your Bots, including phone number and how each call ended.
- `[L762]` **Full Google Docs/Sheets/Slides editing via Drive:** With **Google Drive** connected, Bots unlock every **Google Docs**, **Google Sheets**, and **Google Slides** editing tool.
- `[L763]` **1Password in composer `@` menu:** The composer's `@` menu lists a connected **1Password** integration so you can tag it to use saved logins for a task.
- `[L764]` **Per-connector account sharing mode on Team Bots** `[MULTI-BOT/BILLING]`: On a Team Bot, configure each connector individually to use **individual accounts**, **share your account**, or give the **Bot its own account**.
- `[L765]` **Paginated batched draft cards:** Bots paginate batched **email**, **Slack**, and **meeting chat** drafts inside a single card with **Back**, **Discard**, and a **Send** menu.
- `[L766]` **Percent-off badges & auto-applied promo codes:** Product results display percentage off list price, and promo codes discovered by the Bot are automatically entered at checkout.
- `[L767]` **Selectable sold-out variants & `Notify me` restock setup:** Sold-out product variants can be selected, and clicking **Notify me** instructs the Bot to configure a restock alert.
- `[L768]` **Product page prev/next stepping:** Product pages provide **Previous product** and **Next product** controls to step through search results.
- `[L769]` **Conversational Vault card update:** Ask the Bot to update a saved card's number or security code and securely type the new value.
- `[L770]` **Granular proactive channel opt-outs:** Tell the Bot to stop texting you first (SMS), or to stop messaging you first inside the app, independently without disabling both.
- `[L771]` **In-app personal-to-team Invite teammates** `[MULTI-BOT/BILLING]`: **Invite teammates** in the account menu converts a personal plan into a team and dispatches invites without leaving Grok Bot.
- `[L772]` **Batch skill import & preview:** Add multiple skills at once from **Add from your skills**, and preview any skill's contents before adding it.
- `[L773]` **`Send with ⌘↵` composer setting:** General settings add **Send with ⌘↵**, switching `Enter` to insert a newline and `⌘+Enter` / `Ctrl+Enter` to send.
- `[L774]` **Trackpad two-finger swipe-right quote reply:** Swipe right on a message with two fingers on a trackpad to start a quote reply.
- `[L775]` **Training data opt-in & usage-limit reset** `[MULTI-BOT/BILLING]`: Choose **Allow** in **Help us improve Grok Bot** to share interactions for model training, including at the usage limit to reset your limit.
- `[L776]` **Default Tailscale account selection:** **Make default** on a connected **Tailscale** account sets it as the default tailnet for short MagicDNS names and addresses.

#### Improved (27)
- `[L779]` **Named tier upgrade rows** `[MULTI-BOT/BILLING]`: Account menu upgrade rows explicitly name the target tier (e.g., **Upgrade to Super**, **Upgrade to Ultra**).
- `[L780]` **Automatic fallback merchant on checkout failure:** When checkout repeatedly fails at an unrequested merchant, the Bot switches to an alternate store and asks confirmation before paying.
- `[L781]` **Deal Watcher multi-store price audit:** **Deal Watcher** checks competing stores for a lower price prior to payment and lists every store it compared.
- `[L782]` **Full connected-store variants & color-matched galleries:** Product pages list all variants offered by a connected store, and switching colors updates the gallery to that color's photos.
- `[L783]` **Auto-folding superseded shipment cards:** When a newer shipment card arrives for the same order, older shipment cards collapse to show **Updated**.
- `[L784]` **Connected-store live delivery status & PINs:** After ordering from a connected store, the Bot reports status transitions including arrival time and any required **delivery PIN**.
- `[L785]` **Place page live Hours row:** On a place page, the **Hours** row shows when the business closes or next opens and expands to the full weekly schedule.
- `[L786]` **Slack `Mentions only` thread discipline:** Slack Reply mode **Mentions only** now ignores plain thread replies while still hearing direct answers to the Bot's own questions.
- `[L787]` **Slack forwarded message awareness:** In Slack, the Bot reads forwarded messages and ignores forwards not addressed/intended for it.
- `[L788]` **Single active connect card per flow:** Only the newest connect card remains interactive; superseded connect cards transition to **Canceled**.
- `[L789]` **Specific connector failure diagnostics:** When a connector fails to connect, the Bot surfaces the exact underlying error instead of guessing.
- `[L790]` **Explicit admin/allowlist block explanations** `[MULTI-BOT/BILLING]`: Team-blocked connectors show **Disabled by team admin** or the MCP allowlist reason, and the Bot explains signing in will not bypass it.
- `[L791]` **Microsoft Teams setup states & repair button:** Microsoft Teams setup accurately reports **Finishing setup** or **Awaiting admin approval**, and broken installs offer **Reconnect Microsoft Teams**.
- `[L792]` **Actionable Tailscale device remediation:** Stuck **Tailscale** devices show the exact required step (admin approval, signing the machine, or signing in).
- `[L793]` **Hardened web form autofill:** Bots fill web forms more reliably, including inputs behind modal dialogs, dynamically refreshing inputs, and split-box verification/PIN codes.
- `[L794]` **Fuzzy Vault field matching:** Vault fills saved logins and payment cards in more checkout fields even when field labels don't match standard names.
- `[L795]` **Structured tool-result reasoning:** Bots answer using the full structured data returned by connected tools rather than relying solely on short text summaries.
- `[L796]` **Differential Page editing:** Bots write a **Page** once and patch only changed sections on subsequent updates for much faster revisions.
- `[L797]` **Long meeting memory & conference-room speaker attribution:** Long meeting notes retain the beginning of the meeting, and notes can identify conference-room speakers.
- `[L798]` **Bot chat messages in exported meeting transcripts:** Exported meeting transcripts include chat messages posted by the Bot during the meeting.
- `[L799]` **Real-time spoken voice-call replies:** Your own Bot speaks replies aloud during a voice call rather than displaying them only as post-call text.
- `[L800]` **Offline hang detection & send queue:** If connectivity hangs, the app shows an offline notice, queues your message, and tags it **Sent while offline**.
- `[L801]` **Instant desktop browser-return sign-in:** Desktop sign-in completes immediately when the browser hands back control, eliminating waiting on **Continue in your browser**.
- `[L802]` **Faster Usage & Billing charts** `[MULTI-BOT/BILLING]`: Usage charts load much faster when opening **Usage & Billing**.
- `[L803]` **Conversational extra-credit balance check** `[MULTI-BOT/BILLING]`: Ask a Bot directly in chat how many additional usage credits remain.
- `[L804]` **Smart notification window focusing:** Clicking a notification focuses the last-used desktop window while preserving conversations open in other windows.
- `[L805]` **Windows explicit-restart update policy:** On Windows, closing the app no longer silently installs a pending update; use **Restart to update** instead.

#### Fixed (21)
- `[L808]` Bots refuse to send a file that contains a saved secret instead of sending a placeholder and reporting success.
  - → *Capability revealed:* Outbound file-exfiltration DLP guard scanning outgoing files for Vault/saved secrets and hard-blocking transfer rather than silently redacting.
- `[L809]` Card numbers, expiry dates, and security codes are kept out of memory even when hidden characters split them.
  - → *Capability revealed:* Unicode/zero-width obfuscation-resistant PCI redaction in the memory layer.
- `[L810]` An existing Bot follows the current team rules after they are added, edited, or removed `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Live propagation of team governance rules to already-provisioned Bots.
- `[L811]` Bots keep answering later messages after your organization's policy blocks a tool call `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Non-fatal org-policy tool-call rejection allowing conversation turns to recover cleanly.
- `[L812]` Run now starts a scheduled routine from the desktop again, and one-time routines leave Upcoming after their time passes.
  - → *Capability revealed:* Manual **Run now** trigger for scheduled routines from desktop UI and **Upcoming** schedule queue filtering for one-time routines.
- `[L813]` Voice calls no longer end after two hours, and a call that reconnects no longer loses track or repeats itself.
  - → *Capability revealed:* >2-hour long-duration voice call support with stateful mid-call reconnection recovery.
- `[L814]` Google Meet links with a `/meet/` or `/_meet/` path join instead of being rejected.
  - → *Capability revealed:* Google Meet URL parser supporting custom Workspace/enterprise `/meet/` and `/_meet/` paths.
- `[L815]` In Slack, the Bot keeps your request after you approve access to a shared Google Docs, Sheets, or Drive link.
  - → *Capability revealed:* Slack-to-Google-Workspace deferred-resume workflow continuing the original request after OAuth/file-access approval.
- `[L816]` A follow-up sent while the Bot is browsing keeps the open page and sign-in, and a stopped browser restarts.
  - → *Capability revealed:* Persistent authenticated browser session surviving mid-task user follow-ups and automatic crash restarts.
- `[L817]` Pages in the Bot's browser no longer show a certificate error when team network rules apply `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Custom CA/TLS certificate trust inside the Bot's remote browser under enterprise/team network-inspection rules.
- `[L818]` Files deleted on the Bot's computer no longer reappear after an update.
  - → *Capability revealed:* Persistent Bot Computer filesystem synced across container/image updates.
- `[L819]` The first request after the Bot's computer wakes no longer stalls on a connection left open during sleep.
  - → *Capability revealed:* Post-sleep connection pool reset on Bot Computer wake-up.
- `[L820]` On Windows, shell commands a Bot runs on your computer keep non-ASCII text.
  - → *Capability revealed:* Local Windows shell command execution by the Bot with UTF-8/non-ASCII preservation.
- `[L821]` A large file attachment that is not an image or video no longer fails the turn.
  - → *Capability revealed:* Large arbitrary (non-media) file attachments in chat turns.
- `[L822]` Buying credits waits for the charge, then shows Credits added or the failure instead of staying on Payment processing `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Synchronous/confirmed in-app credit purchase checkout with explicit **Credits added** or failure states.
- `[L823]` Usage banners match your prepaid credit, so Weekly usage limit reached no longer appears by mistake `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Prepaid credit pool integrated into weekly usage-limit banner calculations.
- `[L824]` The send shortcut no longer sends a hidden chat draft from an image viewer, the computer view, or a name field.
  - → *Capability revealed:* Overlay/viewer keyboard-shortcut isolation across image viewer, Bot Computer view, and inline rename inputs.
- `[L825]` Sign out, Log out, and Reset Grok Bot's Computer open focused on Cancel, so Enter does not confirm them.
  - → *Capability revealed:* **Reset Grok Bot's Computer** destructive action and safe Cancel-first default focus on destructive confirmation modals.
- `[L826]` The hover tray on a message stays reachable, so Add reaction and reply work again.
  - → *Capability revealed:* Per-message hover action tray supporting emoji **Add reaction** and **Reply**.
- `[L827]` You can keep typing while a new Bot is created, and its screen appears right away `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Non-blocking optimistic Bot creation allowing immediate prompt drafting.
- `[L828]` When a weather request goes past the available forecast, the Bot says so instead of guessing.
  - → *Capability revealed:* Built-in weather lookup tool with explicit forecast-horizon boundary enforcement.

---

### 6. Grok Bot 1.0.3 — Nov 12, 2026 (27 items: 4 New, 14 Improved, 9 Fixed, 0 Removed)
**Headline:** *Image markup, profile photos, and Vault cards* (`Includes 1.0.2`)

#### New (4)
- `[L836]` **Interactive Image Markup:** Choose **Markup** on an image to freehand draw or place numbered comment pins, then describe the edits for the Bot to perform.
- `[L837]` **Custom profile photo:** Change your account avatar from Settings via **Change profile photo**.
- `[L838]` **Vault & new-card checkout fallback for connected stores:** When no card saved with a connected store can pay for an order, the Bot can inject a card from your **Vault** (or a newly entered card) and complete payment.
- `[L839]` **Named Microsoft app rules on MCP & Cloud Agent allowlists** `[Teams]` `[MULTI-BOT/BILLING]`: Team admins can allow Grok Bot's Microsoft apps (e.g., **Outlook**, **SharePoint**) by name on both the **MCP Allowlist** and **Cloud Agent Allowlist**.

#### Improved (14)
- `[L842]` **Scoped `Add to Slack` button visibility:** **Add to Slack** appears only on Bots you have shared with others, while setting up Slack via the Bot's chat continues to work.
- `[L843]` **Likely-cause leading error on local connectors:** When a local connector fails to start, its row on the **Connectors** page leads with the likely cause and fix.
- `[L844]` **X plugin rate-limit disclosure:** The **X** plugin's Settings card clarifies that reads performed with your account count against your X rate limits.
- `[L845]` **Individualized multi-recipient emails with one-click unsubscribe:** When the Bot emails multiple recipients at once, each receives an individual copy with a one-click unsubscribe link. <!-- allow-word: glossary -->
- `[L846]` **Location-matched browser locale:** The Bot's browser sets its time zone and language to match the geographic location it browses from.
- `[L847]` **Grok Imagine usage metering** `[MULTI-BOT/BILLING]`: Images generated with **Grok Imagine** count toward Grok Bot usage limits.
- `[L848]` **Connected-store delivery shipment cards:** Delivery orders placed through a connected store render a shipment card tracking order status.
- `[L849]` **Allowed-first plugin catalog sorting** `[Teams]` `[MULTI-BOT/BILLING]`: The plugin catalog sorts addable plugins ahead of plugins blocked by your team.
- `[L850]` **Public marketplace covered by Grok connector allow rule** `[Teams]` `[MULTI-BOT/BILLING]`: A team rule permitting Grok connectors also permits public marketplace connectors.
- `[L851]` **Team Bot MCP allowlist enforcement** `[Teams]` `[MULTI-BOT/BILLING]`: Team Bot MCP connectors obey the team's **MCP Allowlist**.
- `[L852]` **Slack & X Chat admin-disabled connector notice** `[Teams]` `[MULTI-BOT/BILLING]`: In Slack and X Chat, the Bot explicitly reports when a requested connector is disabled by your team admin.
- `[L853]` **Shared Bot public description fallback** `[MULTI-BOT/BILLING]`: A shared Bot falls back to its one-line description as its public description if no dedicated public description is set.
- `[L854]` **Pages browser tab title & favicon:** Grok Bot **Pages** display their page title and the Grok Bot icon in browser tabs.
- `[L855]` **Branded mobile sign-in links:** Mobile sign-in links opened from the Grok Bot app display the Grok Bot logo.

#### Fixed (9)
- `[L858]` Flight searches on airline sites read return fares, fare tiers, and flight status more reliably.
  - → *Capability revealed:* Direct airline-site scraping/browsing for round-trip return fares, cabin/fare tiers, and live flight status.
- `[L859]` Saving a login after a browsing helper finishes keeps the website it was working on.
  - → *Capability revealed:* Post-browsing-helper Vault login-save prompt preserving the exact target origin URL.
- `[L860]` Calls made with Privacy Mode on keep their transcript.
  - → *Capability revealed:* **Privacy Mode** voice calls still retain user-accessible call transcripts.
- `[L861]` Connectors whose servers refuse a public sign-in client can now finish connecting.
  - → *Capability revealed:* OAuth confidential/non-public client fallback for MCP/connector servers rejecting public OAuth clients.
- `[L862]` A Team Bot follows its own team's connector rules when someone from another team uses it `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Cross-team shared Bot invocation governed by the Bot's owning team's connector policy.
- `[L863]` If you're on more than one team, Pages from a personal Bot go to the Library of the team you're using `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Multi-team context routing of personal-Bot Pages into the active team's Library.
- `[L864]` Tailscale stays connected when two requests rejoin the same device at once.
  - → *Capability revealed:* Concurrent Tailscale device-rejoin idempotency.
- `[L865]` Connectors reached over Tailscale are no longer held back by another network's block page.
  - → *Capability revealed:* Network-routing isolation ensuring Tailscale-routed connectors bypass external/corporate network blocklists.
- `[L866]` A personal Tailscale device stays connected when a tailnet admin tags it `tag:grokbot` after it joins.
  - → *Capability revealed:* Support for Tailscale ACL device tagging (`tag:grokbot`) without breaking existing personal device sessions.

---

### 7. Grok Bot 1.0.1 — Nov 11, 2026 (26 items: 7 New, 11 Improved, 8 Fixed, 0 Removed)
**Headline:** *Meetings, Microsoft Teams, and shared connectors* (`Includes 1.0.0`)

#### New (7)
- `[L874]` **Autonomous meeting participation (Meet, Zoom, Teams)** `[MULTI-BOT/BILLING]`: On **Team**, **Enterprise**, and **Ultra** plans, a Bot can join a **Google Meet**, **Zoom**, or **Microsoft Teams** call from a meeting link, reply in the meeting chat, and send a summary afterward.
- `[L875]` **Team Bots in Microsoft Teams** `[Teams]` `[MULTI-BOT/BILLING]`: Team Bots can join **Microsoft Teams** via a three-step governance flow: team admin enables it, Bot owner or Manager connects the Bot, and a Microsoft Teams admin approves it.
- `[L876]` **Owner/Manager shared connector logins** `[Teams]` `[MULTI-BOT/BILLING]`: Owners and Managers can share their own app login as a shared connector once a team admin enables **Allow Shared Logins**.
- `[L877]` **Team Bot `Review learnings` moderation queue** `[Teams]` `[MULTI-BOT/BILLING]`: Things teammates teach a Team Bot wait in **Review learnings** until the owner or a Manager approves them.
- `[L878]` **Team `Bot sharing` admin restriction** `[Teams]` `[MULTI-BOT/BILLING]`: Team admins can restrict who is permitted to share Bots via **Bot sharing**.
- `[L879]` **Voice Speed slider (0.5x–2x) & voice cards:** A Bot's **Voice** menu adds a **Speed** slider (`0.5x` to `2x`) and individual voice cards, mirrored inside live call settings.
- `[L880]` **Expired order card `Check price again`:** An expired order card displays **Check price again**, prompting the Bot to generate a fresh order card. <!-- allow-word: glossary -->

#### Improved (11)
- `[L883]` **Wide table overflow expansion:** Wide Markdown tables in replies expand horizontally into the empty margin beside the message.
- `[L884]` **Frictionless thumbs-down feedback:** Clicking thumbs down on a reply settles directly to a thank-you without prompting a follow-up reason form.
- `[L885]` **Opt-in device diagnostics in feedback:** **Send Feedback** adds **Include additional device diagnostics**, defaulting to off unless explicitly checked.
- `[L886]` **Graceful slow Bot creation (`Still creating`):** A new Bot taking longer to provision displays **Still creating** instead of failing, preserving anything already typed in the composer.
- `[L887]` **Explicit disabled connector CTA** `[MULTI-BOT/BILLING]`: When a team admin disables a connector, its Connect button reads **Disabled by team admin**.
- `[L888]` **Compact sidebar Update icon:** The **Update** button in the sidebar footer stays a round icon with a **Restart to update** tooltip.
- `[L889]` **Arrow typographic ligature in composer:** Typing `->` in the message box automatically converts it into `→`.
- `[L890]` **Brazilian Portuguese localization polish:** Brazilian Portuguese phrasing reads more naturally across the app.
- `[L891]` **Teammate Page comments forwarded to Team Bot** `[Teams]` `[MULTI-BOT/BILLING]`: Teammates' comments on a Team Bot's **Pages** are delivered directly to the Bot.
- `[L892]` **Team Bot custom MCP shared-by-default display** `[Teams]` `[MULTI-BOT/BILLING]`: Custom MCP connectors on a Team Bot display as shared with everyone and hide the **Share my account** option.
- `[L893]` **Silent no-op turn suppression:** On turns with nothing meaningful to report, the Bot no longer posts a filler message saying only that it is done.

#### Fixed (8)
- `[L896]` Files up to 250 MB on the Bot's computer no longer make a reply fail.
  - → *Capability revealed:* Large-file handling up to **250 MB** directly on the Bot's computer during replies.
- `[L897]` Escape closes only the top dialog or menu, and one Escape from an empty search closes Connect Apps.
  - → *Capability revealed:* Layered modal/menu Escape-key stack and quick Escape dismissal of **Connect Apps**.
- `[L898]` `Cmd+Enter` or `Ctrl+Enter` in a dialog no longer sends the chat message behind it.
  - → *Capability revealed:* Modal keyboard event containment preventing accidental background chat submission.
- `[L899]` Clicking Connected on a plugin in Connect Apps opens that plugin.
  - → *Capability revealed:* Direct navigation from a plugin's **Connected** status pill to its configuration page.
- `[L900]` Team Bot account lists in Configure no longer get stuck loading `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Per-Bot **Configure** view displaying connected Team Bot accounts.
- `[L901]` Names and previews are never cut off in the middle of an emoji.
  - → *Capability revealed:* Grapheme-cluster-safe text truncation for names and message previews.
- `[L902]` A finished phone call card shows its text once when expanded.
  - → *Capability revealed:* Expandable finished phone-call summary/transcript card in chat.
- `[L903]` On Linux, the AppImage shows its icon in the taskbar after installing.
  - → *Capability revealed:* Linux desktop distribution packaged as an **AppImage** with desktop/taskbar icon integration.

---

### 8. Grok Bot 0.79.3 — Nov 6, 2026 (14 items: 2 New, 4 Improved, 8 Fixed, 0 Removed)
**Headline:** *Shared page themes and call card fixes*

#### New (2)
- `[L909]` **Shared Page dark/light theme toggle:** Shared **Pages** include a title-bar button (**Switch to dark theme** / **Switch to light theme**) that persists your preference.
- `[L910]` **Shared Slack workspace Team Bot DMs** `[Teams]` `[MULTI-BOT/BILLING]`: Users from a shared Slack workspace can DM a Team Bot directly, with each distinct person starting their own isolated conversation.

#### Improved (4)
- `[L913]` **Direct-read web fetch fallback:** When standard page fetch fails, the Bot reads the page directly instead of spinning up a browser.
- `[L914]` **End-to-end connected-store order tracking:** Orders placed via a connected store are automatically tracked all the way to delivery.
- `[L915]` **Strict UI-only X Money reconnection:** A revoked **X Money** connection remains signed out until you explicitly tap **Connect** in the app — saying "yes" in chat cannot reconnect it.
- `[L916]` **Diagnostics ID on failed/unanswered call cards:** Unanswered and failed phone call cards offer **Copy conversation ID**.

#### Fixed (8)
- `[L919]` A busy or unreachable phone call now shows No answer instead of Didn't go through.
  - → *Capability revealed:* Granular phone-call outcome statuses distinguishing **No answer** (busy/unreachable) from call-setup failure.
- `[L920]` When someone interrupts a phone call, the live transcript shows only the part of the Bot's line they heard.
  - → *Capability revealed:* Barge-in / interruption-aware live voice-call transcript truncation reflecting actual spoken audio heard.
- `[L921]` Disconnecting 1Password no longer shows a Service Unavailable message or leaves the plugin page on Connected.
  - → *Capability revealed:* Clean **1Password** plugin disconnection lifecycle.
- `[L922]` When nobody takes back a computer the Bot handed you, the chat stops showing Waiting for you after 24 hours.
  - → *Capability revealed:* Human-in-the-loop Bot Computer handoff ("Waiting for you") with automatic 24-hour expiration.
- `[L923]` With a team selected, Always allow on a local command saves, and your computer is no longer listed as Another computer `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Local computer command execution with persistent **Always allow** rules scoped cleanly across team contexts and device identity recognition.
- `[L924]` Email the spam filter holds is kept so the Bot can read it when you ask, and it still doesn't wake you.
  - → *Capability revealed:* Spam-filtered inbound Bot email quarantine that stays quiet (no proactive wake) while remaining queryable on demand.
- `[L925]` A failed Microsoft Teams admin sign-in shows Microsoft's error, with Try again and Back to dashboard `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Microsoft Teams tenant-admin OAuth consent error reporting with retry/dashboard recovery navigation.
- `[L926]` On an Enterprise trial, the Bot replies instead of saying it hit a usage limit `[Enterprise]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Enterprise trial tier quota handling.

---

### 9. Grok Bot 0.79.2 — Nov 5, 2026 (64 items: 12 New, 21 Improved, 31 Fixed, 0 Removed)
**Headline:** *New app icon and gift requests* (`Includes 0.79.0 and 0.79.1`)

#### New (12)
- `[L934]` **Structured gift-finding intake & delivery-date guard:** When asked to find a gift, the Bot gathers recipient, budget, occasion, and deliver-by date, and refuses to order anything arriving late.
- `[L935]` **Major US airline step-by-step flight booking:** On several major US airline sites, flight booking follows the airline's checkout workflow and finishes with a handoff link if booking stops mid-way.
- `[L936]` **Attachments on Gmail & Outlook draft cards:** **Gmail** and **Outlook** draft cards list attached files, and tapping **Send** transmits those attachments.
- `[L937]` **Hidden web prompt-injection detection & disclosure:** When a web page hides prompt-injection instructions aimed at AI agents, the Bot alerts you that it detected and ignored them.
- `[L938]` **Seamless message carry-over during `Create New Bot`:** Sending a message in **New chat** while **Create New Bot** is still running routes it cleanly to the newly created Bot and keeps it visible on screen.
- `[L939]` **Slovenian localization (`Slovenščina`):** Settings adds **Slovenščina**, and the app auto-selects Slovenian when the OS language is Slovenian.
- `[L940]` **`ssh` and `psql` on Bot Computer:** The Bot's computer includes `ssh` and `psql` CLI tools.
- `[L941]` **Library category filters:** The **Library** provides filter tabs for **Pinned**, **All**, **Pages**, **Media**, **Links**, **Files**, and **Apps**.
- `[L942]` **Adaptive 3-mode Bot sidebar** `[MULTI-BOT/BILLING]`: With 1 Bot, the sidebar collapses behind a toggle; with 2–4 Bots, it renders as a narrow rail; with 5+ Bots, it expands in full.
- `[L943]` **AWS plugin credential setup:** Configuring an **AWS** plugin collects AWS access key ID, secret access key, optional session token, and region.
- `[L944]` **Real-people image generation & editing:** The Bot can create and edit images of real people, pulling reference photos for well-known figures.
- `[L945]` **Admin Bot Computer Retention Period** `[Teams]` `[MULTI-BOT/BILLING]`: Admins can configure a **Bot Computer Retention Period** after which inactive members' Bot computers are automatically terminated.

#### Improved (21)
- `[L948]` **New flat desktop app icon:** The desktop client ships with a redesigned flat Grok Bot app icon.
- `[L949]` **Same-run checkout continuation & receipt summary:** After tapping **Pay**, a paused checkout continues in the same run and can reply with the order number and charged total.
- `[L950]` **Verified-only promo codes & rejection feedback:** During shopping, the Bot enters only discount codes supplied by you or a tool (no hallucinated codes) and notifies you when a store rejects one.
- `[L951]` **Frictionless Gopuff / product search:** The Bot searches your connected **Gopuff** store or general products without interrupting to demand connecting Gopuff first.
- `[L952]` **In-browser Gopuff connect prompt:** Signing in at `gopuff.com` offers a **Let Grok Bot use Gopuff** card with an **Add** button. <!-- allow-word: glossary -->
- `[L953]` **Mandatory Tesla physical-access approvals:** Commands that open or unlock your **Tesla**, or let someone drive it, always require explicit user approval.
- `[L954]` **Auto-review pause reason attribution:** Auto-review approval cards explain exactly what paused the action: your **Ask first** rule, your team's **Ask first** rule, or your **Needs approval** setting.
- `[L955]` **Two-stage chat search (`Search older`):** Chat search displays **Searched recent messages** alongside a **Search older** button to expand search further into history.
- `[L956]` **Name-first connector search ranking:** Connector search prioritizes name matches first (e.g., typing `salesf` surfaces **Salesforce** at the top).
- `[L957]` **Uniform high-contrast connector icons:** Connector icons share uniform sizing and contrasting backgrounds for legibility in both light and dark themes.
- `[L958]` **Editable `Send this to your call?` card:** Sharing text into a live phone call presents a **Send this to your call?** confirmation card where you can edit the text before sending.
- `[L959]` **Shared `Bot's files` Library saves:** Asking a Bot to save a file to its Library stores it in **Bot's files**, accessible to everyone who can use that Bot.
- `[L960]` **Interactive connector App cards in chat:** Apps returned inside a connector's tool response render as interactive cards directly inside the chat stream.
- `[L961]` **Pre-filled Microsoft OAuth sign-in:** Microsoft connector sign-ins open with your account email already pre-filled.
- `[L962]` **Admin-blocked OAuth explanation & shareable details** `[MULTI-BOT/BILLING]`: A connector sign-in blocked by an organization's admin clearly states it is blocked by your organization and provides details you can forward to your admin.
- `[L963]` **Proactive Google Workspace connector offer over browser:** On a **Google Docs**, **Sheets**, or **Slides** page, the Bot offers that app's connector (installing it if needed) before handing over the browser.
- `[L964]` **On-demand Google app connector suggestions:** When asked about an unconnected Google app, the Bot offers to add its connector.
- `[L965]` **Bot Computer connector startup diagnostics:** When a connector on the Bot's computer fails to start, the Bot identifies the likely cause (missing command, permission, or credential).
- `[L966]` **Direct meeting replies for owner/managers:** Inside a meeting, the Bot responds immediately to requests from you or a manager without holding the reply for review first.
- `[L967]` **Hard-wrapped email reflow:** Emails the Bot reads or composes rejoin hard-wrapped lines back into clean paragraphs and lists.
- `[L968]` **`Done in Link` payment return page:** After approving a **Link** payment, a **Done in Link** interstitial automatically routes you back to Grok Bot.

#### Fixed (31)
- `[L971]` Before placing an order, the Bot rechecks the shipping and total you approved, and tells you if the charged total differs.
  - → *Capability revealed:* Pre-submission price-drift verification comparing final checkout shipping + total against user-approved amount.
- `[L972]` With no saved card, the Bot opens a secure Card number form before the order card, and Pay uses that card. <!-- allow-word: glossary -->
  - → *Capability revealed:* Just-in-time secure card-entry form card preceding an order card when Vault has no saved payment card. <!-- allow-word: glossary -->
- `[L973]` Card fields inside payment frames and on other checkout sites fill in, instead of the Bot handing you the screen.
  - → *Capability revealed:* Cross-origin payment `<iframe>` (e.g., Stripe/Braintree/Adyen) Vault card autofill without manual screen takeover.
- `[L974]` Shopping cards show the product's photos and the chosen color's photo, and later colors and sizes show their price.
  - → *Capability revealed:* Variant-level pricing and color-variant photo switching on shopping/product cards.
- `[L975]` A View at store page for a store the Bot manages opens in the app instead of This page could not be opened.
  - → *Capability revealed:* In-app **View at store** viewer for Bot-managed/connected stores.
- `[L976]` After you approve a Link payment, the Bot keeps checking for about ten minutes before saying the request is still pending.
  - → *Capability revealed:* Asynchronous 10-minute polling window for **Link** payment authorization completion.
- `[L977]` Files you upload from your phone are copied onto the Bot's computer, so it can open them.
  - → *Capability revealed:* Automatic synchronization of mobile file uploads onto the Bot's computer disk.
- `[L978]` A one-off routine turns off after it runs instead of firing again next year.
  - → *Capability revealed:* One-shot / one-off scheduled routines that auto-disable upon execution.
- `[L979]` You're offline shows only when your computer is offline, and an unreachable Bot computer gets its own message.
  - → *Capability revealed:* Distinct network-health states differentiating local client offline vs. unreachable remote Bot Computer.
- `[L980]` Long Library histories no longer hang the app, and Load older history loads the next batch.
  - → *Capability revealed:* Paginated **Library** history loading (**Load older history**).
- `[L981]` An open Page reloads to its latest version after a reconnect, and a Page that fails to load retries once.
  - → *Capability revealed:* Post-reconnect **Page** auto-sync and single-retry load resilience.
- `[L982]` A finished coding run shows Merged when its pull request merges, instead of staying on Ready for review.
  - → *Capability revealed:* Coding agent runs linked to GitHub PR lifecycle states (**Ready for review** → **Merged**).
- `[L983]` On Windows, Grok Bot no longer freezes for seconds the first time it loads a JPEG.
  - → *Capability revealed:* Native Windows desktop client JPEG image decoding pipeline.
- `[L984]` Switching back to a chat no longer makes the text jump, and opening a task no longer flashes the main chat.
  - → *Capability revealed:* Scroll-position stability on chat switch and isolated task-view rendering.
- `[L985]` A Bot created while the list was unavailable appears on its own instead of after Try again `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Self-healing Bot list reconciliation after temporary fetch failures.
- `[L986]` Search with no matches says No results, and going back from a plugin opened in search returns to that search.
  - → *Capability revealed:* Stateful search-to-plugin back-navigation and empty-state **No results** feedback.
- `[L987]` The usage chart shows the same usage as the meter, including for a team you belong to `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Team-level and personal usage charts paired with real-time usage meters.
- `[L988]` In dark mode, Purchase Credits in Top up your balance shows its label instead of a blank white button `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Dark-mode **Top up your balance** / **Purchase Credits** billing modal.
- `[L989]` Pages that pass very large or looping connector data no longer crash the app.
  - → *Capability revealed:* Circular-reference / large-payload serialization safeguards for connector data embedded in **Pages**.
- `[L990]` When 1Password doesn't finish connecting, the message asks you to try connecting again.
  - → *Capability revealed:* Guided retry messaging for incomplete **1Password** connections.
- `[L991]` Choosing a time zone on your phone, with Set Time Zone Automatically off, sets the Bot's clock to that zone.
  - → *Capability revealed:* Mobile manual time-zone override synchronizing to the Bot's runtime clock.
- `[L992]` The Bot's computer runs Node.js scripts, including ones that start with `#!/usr/bin/node`.
  - → *Capability revealed:* Pre-installed **Node.js** runtime at `/usr/bin/node` on the Bot's computer.
- `[L993]` When routine history cannot load, the Bot says it cannot check recent runs instead of saying the routine never ran.
  - → *Capability revealed:* Conversational routine execution history inspection distinguishing load failure from zero runs.
- `[L994]` If a connector sign-in times out, coming back to the app picks it up again, and finishes it if you already signed in.
  - → *Capability revealed:* App-foreground resume polling for timed-out external OAuth sign-in flows.
- `[L995]` When one of your Gmail accounts signs out, the Bot names that account, and its reconnect card signs that account back in.
  - → *Capability revealed:* Multi-account **Gmail** support with per-account targeted reconnect cards.
- `[L996]` Gmail drafts end with your account signature once, and drafts the Bot saves to Gmail keep it.
  - → *Capability revealed:* Automatic **Gmail** signature preservation on both chat drafts and server-saved Gmail drafts.
- `[L997]` In Slack, the Bot can open more file types, including files shared earlier in the thread.
  - → *Capability revealed:* Broad Slack file-type ingestion including historical files posted earlier in a Slack thread.
- `[L998]` A routine run that needs a connector sign-in fails with Connector needs a sign-in, and says to connect it from the card in your Bot's chat.
  - → *Capability revealed:* Structured routine auth-failure state (**Connector needs a sign-in**) directing users to inline reconnect cards.
- `[L999]` When a provider rejects a connector's Client Secret, the message says to update the Client Secret in its settings, then reconnect.
  - → *Capability revealed:* Custom OAuth app Client Secret configuration and targeted invalid-secret diagnostics. <!-- allow-word: glossary -->
- `[L1000]` A connector on the Bot's computer that stops running starts again, so the Bot can keep using it.
  - → *Capability revealed:* Auto-restart supervisor for connectors hosted inside the Bot's computer.
- `[L1001]` A custom connector your team policy blocks shows the admin's reason instead of Something went wrong `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Admin-authored block rationale surfaced on custom connectors blocked by team policy.

---

### 10. Grok Bot 0.78.5 — Nov 4, 2026 (10 items: 3 New, 3 Improved, 4 Fixed, 0 Removed)
**Headline:** *Scheduled reorders and Slack linking*

#### New (3)
- `[L1007]` **Scheduled reorders with single total approval:** A scheduled reorder of your usual shopping list asks for one approval per order, displaying the checkout total upfront.
- `[L1008]` **Personal Tailscale tailnet plugin:** Connect your personal tailnet via the **Tailscale** plugin so Bots can reach private MCP servers hosted on your tailnet.
- `[L1009]` **Inline Tailscale connect card:** When a reply requires your **Tailscale** device, chat presents a Tailscale connect card.

#### Improved (3)
- `[L1012]` **Branded Slack link completion page:** Linking a Slack workspace ends on a confirmation page naming the workspace with **See your connections** and **Open Slack** buttons.
- `[L1013]` **Tailnet-connected scheduled routines (self-only scope):** Scheduled routines can execute on your Bot computer while connected to your tailnet, running only tasks you yourself send it.
- `[L1014]` **Repeated Google token-revocation diagnostics:** When **Google** revokes a connector's access soon after reconnection, the Bot explains why access may not persist and links directly to your Google security checkup.

#### Fixed (4)
- `[L1017]` While a checkout is still finishing, the order card stays on Order submitted instead of saying the order couldn't be confirmed. <!-- allow-word: glossary -->
  - → *Capability revealed:* Intermediate **Order submitted** state on order cards during asynchronous checkout confirmation.
- `[L1018]` Greetings and small talk keep a working line such as Thinking it through while the Bot replies.
  - → *Capability revealed:* Contextual dynamic status lines (e.g., **Thinking it through**) during light conversational turns.
- `[L1019]` Tailscale no longer signs you out when your login is briefly missing, and a real sign-out says why.
  - → *Capability revealed:* Resilient Tailscale session persistence across transient auth checks with explicit sign-out reasons.
- `[L1020]` In the last day, usage reset and trial labels count down in hours or minutes `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* High-precision (<24h) hour/minute countdown labels for usage quota resets and trial expirations.

---

### 11. Grok Bot 0.78.4 — Nov 3, 2026 (26 items: 5 New, 4 Improved, 17 Fixed, 0 Removed)
**Headline:** *Refund requests and smoother checkout* (`Includes 0.78.2 and 0.78.3`)

#### New (5)
- `[L1028]` **Subscription refund request workflow:** The Bot can request a refund on a subscription charge, listing all available refund channels/options for your review before sending or submitting anything.
- `[L1029]` **Cloud agent conversation thread in chat:** When a Bot launches a **cloud agent**, chat renders their exchange as a visible conversation showing the cloud agent's icon and name.
- `[L1030]` **Cloud agent lifecycle in Tasks pane:** The **Tasks** pane tracks Bot-launched cloud agents as **Working**, **Run failed**, or **Status unavailable**, and switches a finished agent back to **Working** when a follow-up starts.
- `[L1031]` **Voice memo dictation with transcript toggle:** Dictation can be sent directly as a playable **voice memo** in chat featuring a **Show transcript** toggle.
- `[L1032]` **Team Bot peer discovery & handoff links** `[Teams]` `[MULTI-BOT/BILLING]`: A Team Bot can recommend other Team Bots suited to a user's request and provide a direct link to start a chat with one.

#### Improved (4)
- `[L1035]` **Live PR status badges in chat replies:** Pull request links in chat replies dynamically update their status when the PR merges or closes without requiring an app restart.
- `[L1036]` **Diff-first usual-order rebuilds:** When rebuilding a usual/recurring order, the Bot leads with what is out of stock and what changed price.
- `[L1037]` **Action-specific quick-reply status lines:** For greetings and quick replies, the status line names the actual work rather than generic "Bot is on it" text.
- `[L1038]` **Streamlined post-connect onboarding:** After connecting apps on desktop, onboarding no longer redundantly asks for your email address in chat.

#### Fixed (17)
- `[L1041]` After you approve a flight, stay, or grocery cart and its total, the Bot pays on its own and asks again only if something material changes.
  - → *Capability revealed:* Single-approval autonomous checkout across flights, hotel stays, and grocery carts with material-change re-approval gating.
- `[L1042]` When a site asks for payment for a plan, credits, a top-up, or a domain, the Bot handles checkout instead of handing you the screen.
  - → *Capability revealed:* Autonomous SaaS/digital checkout handling for subscriptions/plans, credits, top-ups, and domain purchases.
- `[L1043]` Checkout with a saved card always waits for you to tap Pay on the order card before filling in the card. <!-- allow-word: glossary -->
  - → *Capability revealed:* Hard human-in-the-loop **Pay** tap gate before Vault card autofill triggers on manual purchases.
- `[L1044]` Auto-review shows fewer unneeded approval cards when its check is slow or the conversation is long.
  - → *Capability revealed:* LLM/policy Auto-review evaluator tuned for latency and long-context conversations to minimize approval fatigue.
- `[L1045]` The Bot no longer shows a connect card for a connector account that needs no sign-in.
  - → *Capability revealed:* Zero-auth / keyless connector accounts that bypass sign-in connect cards.
- `[L1046]` Mentioning a Bot in Slack without a linked account shows a Link Account button and sends you a private link.
  - → *Capability revealed:* Self-service Slack-to-Grok-Bot account linking triggered on unlinked `@mention` via private link + **Link Account** button.
- `[L1047]` Slack Connect uploads such as PDFs, images, and text files now load in the chat.
  - → *Capability revealed:* Cross-org **Slack Connect** file attachment ingestion (PDFs, images, text files).
- `[L1048]` In Slack, connector permission cards ask only about the connector the Bot is using, with Allow once and Skip.
  - → *Capability revealed:* Scoped inline Slack connector-permission cards offering **Allow once** and **Skip**.
- `[L1049]` Routines on a private Slack channel, DM, or group DM run only while you're still a member through your linked Slack account.
  - → *Capability revealed:* Continuous Slack membership verification gating routines targeting private channels, DMs, or group DMs.
- `[L1050]` When the Bot reads Microsoft Teams messages, pasted links keep their address so it can open them.
  - → *Capability revealed:* Hyperlink URL extraction when reading **Microsoft Teams** messages.
- `[L1051]` Removing and reconnecting a Microsoft Teams Bot no longer leaves a duplicate in Teams search `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Clean Microsoft Teams Bot app unregistration/re-registration lifecycle.
- `[L1052]` An MCP server on a private Tailscale network now says to connect your tailnet from the Tailscale plugin, then try again.
  - → *Capability revealed:* Tailscale-aware MCP connectivity diagnostics guiding users to connect their tailnet.
- `[L1053]` The usage warning banner hides when the open chat already shows a usage-limit card `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Deduplication between global usage warning banner and in-chat usage-limit cards.
- `[L1054]` After your accounts merge, the weekly usage-limit card clears once your usage recovers `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Account-merge quota state reconciliation.
- `[L1055]` Deleting your Grok Bot account no longer times out when you have many computers `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Full account deletion workflow tearing down multiple associated Bot computers.
- `[L1056]` GitHub shows Disabled by team admin only when your team MCP rules actually block it `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Accurate admin-block badge computation for the built-in **GitHub** connector.
- `[L1057]` Plugin installs follow your team's allowlist, and a blocked plugin says Your team admin has disabled this plugin's MCP servers `[Teams]` `[MULTI-BOT/BILLING]`.
  - → *Capability revealed:* Team allowlist enforcement at plugin install time with explicit MCP-server block messaging.

---

## Part 3: Categorized Synthesis Across 14 Domains

### 1. Cards & Rich UI
- **Commerce & Checkout Cards:**
  - **Shopping & Product Cards / Product Pages:** Deal strikethrough prices + flame pill for deal terms (`L429`), percent-off badges (`L766`), photo strip + Sold by row + sold-out options + top-left Back (`L447`), up to 4 options per group with `Show all`, `About` & `Reviews` sections with rating/count (`L652`), `Previous product` / `Next product` stepping (`L768`), all connected-store variants & color-matched galleries (`L782`, `L974`), multi-seller `Where to buy` (`L542`), selectable text without triggering store launch (`L511`), `Copy link` on store pages (`L430`), `Notify me` restock alerts on sold-out items (`L482`, `L767`), mobile single-product `Buy now` (`L483`), multi-photo fallback + blurred/white backdrop framing (`L540`, `L541`), photo-quality filtering / text-list fallback (`L655`), helper-populated shopping cards (`L430`), in-app `View at store` (`L975`). *(Removed: follow-up buttons under shopping cards `L581`.)*
  - **Order & Shipment Cards:** Multi-payment single-tap `Pay` (`L754`), unsaved card entry (`L430`) & pre-order secure `Card number` form (`L972`), `Gift` row with recipient/message/receipt/on-time status (`L753`), deep-link to ordered variants on multi-item orders (`L484`), intermediate `Order submitted` state (`L1017`), `Check price again` on expired order cards (`L880`), auto-folding superseded shipment cards to `Updated` (`L783`), connected-store delivery shipment cards (`L848`), thread-scoped order/shipment routing (`L688`).
  - **Routine Buying Card:** In-chat `Let this routine buy` card with max price, saved card selector, `Allow`, `Stop`, and `Renew purchase permission` (`L427`, `L428`, `L448`).
- **Travel & Local Cards:**
  - **Flight Results & Trip Cards:** Redesigned selectable rows with `Full details`, `Book`, expandable baggage/change/refund rules (`L639`), step-by-step search progress (`L640`), `Book again` on declined/cancelled trip cards & expired fare button hiding (`L728`). *(Removed: `Best`/`Cheapest`/`Fastest` and comparison pills `L582`.)*
  - **Hotel, Car Rental, & Place Pages:** Full-size hotel photo lightbox with counter/thumbnails/prev-next (`L634`), interactive draggable/zoomable Location maps + hotel list sidebar + `Copy address` (`L635`, `L653`), stay-total & local-currency nightly pricing + `/5` star rating + review counts + `Website` link (`L449`, `L506`, `L653`), selectable scrollable tile/room cards (`L727`), live expandable weekly `Hours` row on place pages (`L785`). *(Removed: bottom `Book` & `Refresh prices` under hotel detail card `L583`.)*
  - **Weather Cards:** New weather icons (`L452`).
- **Draft & Social Cards:**
  - **Batched Paginated Drafts:** Email, Slack, and meeting chat drafts paginated in one card with `Back`, `Discard`, and `Send` menu (`L765`); idempotent `Send` button (`L617`).
  - **Email Drafts:** Bcc support (`L485`), attached files list (`L936`), Gmail `Remove signature` (`L493`), Gmail reply context & `In reply to` deep links to Gmail/Outlook (`L454`).
  - **Slack Drafts:** True-to-Slack preview styling (`L451`), resolved recipient name on `To` row, suppressed on Slack Connect (`L568`).
  - **X & X Chat Drafts / Profile Cards:** Interactive X posts/replies/X Chat draft cards (`Send`, `Discard`, `Post`, `Reply`) transitioning to `Replied`/`Posted`/`Sent` (`L755`, `L512`), 2 drafts side-by-side (`L451`), 3+ drafts in a horizontal carousel (`L512`), clickable X post cards (`L451`), hover X `@mention` / `x.com` profile cards with `Follow`, bio, follower counts (`L756`).
- **Auth, Approval, MCP App & Verification Cards:**
  - **Stacked Approval Cards:** Related approvals grouped into one approve-all stack (`L444`); purchase approval cards settling to `Approved`/`Declined`/`Expired` (`L501`, `L690`); command approval cards showing full command + hidden characters + `Allow once` (`L648`); Auto-review pause-reason attribution (`L954`); Slack-scoped connector permission cards (`L1048`).
  - **Connect / Reconnect / Verification Cards:** Single active connect card (older ones show `Canceled`, `L788`), pre-OAuth data center picker on connect cards (`L723`), Tailscale connect card (`L1009`), Gopuff browser-login `Add` card (`L952`), **Google verification card** with scannable/tappable QR code (`L631`), secure form cards displaying site logo (`L455`), caller ID verify/remove card (`L450`), `Send this to your call?` editable card (`L958`).
  - **MCP App & Helper Widgets:** Connector-returned apps render as full-width, full-height auto-expanding inline interactive cards (`L960`, `L726`), persisted per turn (`L605`), with message buttons that fill the composer (`L592`); helper-opened widgets (e.g., Salesforce) bubble into main chat (`L488`).
- **Call Cards, Link Previews & Tables:**
  - Live call cards with confirmed `Take over`/`End call` (`L647`), floating Quick Chat call pill (`L434`), expandable finished call card (`L902`), `Copy conversation ID` on failed/unanswered call cards (`L916`).
  - Hover link preview cards closing on click-outside/scroll (`L741`); wide tables expanding into margins (`L883`); divider-less Markdown table recovery (`L570`); checklist spacing (`L741`); Mermaid diagram right-click `Copy Image` PNG (`L636`).

---

### 2. Chat UX, Composer & Conversational Behavior
- **Composer & Input:**
  - `Send with ⌘↵` setting switching `Enter` to newline (`L773`); `->` auto-converts to `→` (`L889`); `Shift+Enter` exits empty bullet list (`L550`); smart rich-text paste (no accidental image staging) & multiline secret paste (`L549`); concurrent typing during live dictation + stable drag selection (`L553`); persistent dictation across view switches (`L462`); voice memo dictation with `Show transcript` (`L1031`).
  - `@` menu surfaces connected **1Password** (`L763`), unadded Team Bots (`L491`), and streamlined unconnected plugins with `Connect` (`L669`).
  - Prompt-link confirmation modal + hidden-character link blocking (`L649`, `L739`).
- **Replies, Threading, Search & Navigation:**
  - Two-finger trackpad swipe-right quote reply (`L774`); hover message tray with `Add reaction` and `Reply` (`L826`); frictionless thumbs-down thank-you (`L884`).
  - Inline `@skill-name` links (`L739`), inline Bot mention chips with per-Bot avatar and color (`L552`), grapheme-safe emoji truncation (`L901`).
  - Two-stage chat search (`Searched recent messages` + `Search older`, `L955`); `Ctrl+K` quick-jump supporting emoji/symbols for Bots & Pages (`L740`); stateful search back-navigation (`L986`).
  - Quick Chat opens focused, shows working Bot avatar over composer (`L452`), keeps picked element highlighted in Bot color, and reads macOS page title/URL/selection (`L651`).
- **Conversational Execution & Polish:**
  - Self-completion before replying when part of a request would otherwise be left undone (`L524`); silent no-op turn suppression (`L893`); delta-only replies after progress updates (`L543`); helper delegation completion guarantee (`L520`); structured tool-result reasoning over short summaries (`L795`).
  - Action-specific working status lines on greetings/quick replies (`L1018`, `L1037`); persistent server-synced `Thinking` indicator across reload/relaunch (`L734`).
  - Continuous tracked-task follow-ups building on prior task results (`L644`); optimistic `Still creating` & `Create New Bot` prompt carry-over (`L827`, `L886`, `L938`).
  - App-wide sentence case (`L514`); Brazilian Portuguese polish (`L890`); Slovenian (`Slovenščina`) UI (`L939`); live language switching keeping Settings section open (`L742`).

---

### 3. Connectors & Auth/Networking
#### Exhaustive Catalog of Every Connector, Integration & Protocol Mentioned (Nov 2026)
| Category | Connectors / Services Mentioned | Source Lines |
|---|---|---|
| **Messaging & Collaboration** | **Slack** (incl. Slack Connect, Bot's own Slack app), **Microsoft Teams**, **X Chat**, **Apple Messages** (macOS 14+), **SMS / Group Text** | `L424, L431, L464, L474–479, L494, L497, L573–574, L720, L755, L875, L1047` |
| **Email & Calendar** | **Gmail** (multi-account), **Microsoft Outlook** (Work/School + Personal Outlook.com/Hotmail/Live), **Outlook Calendar**, **Mac Mail** (Apple Mail), **Bot's own email inbox** | `L424, L454, L485, L495, L703, L839, L936, L995–996` |
| **Productivity, Storage & Docs** | **Google Drive**, **Google Docs**, **Google Sheets**, **Google Slides**, **Microsoft OneDrive**, **Microsoft SharePoint**, **Obsidian** *(built-in Mac connector removed 1.4.0; marketplace version remains)*, **iPhone Reminders** | `L436, L467, L495, L704, L757, L762, L815, L839, L963–964` |
| **Engineering, DevOps & Incidents** | **GitHub** (built-in GitHub & built-in Pull Request connectors), **Linear**, **Sentry**, **PagerDuty**, **Origin**, **AWS** (access key/secret/session token/region), **Webhooks** | `L423–424, L594, L609, L725, L737, L943, L1056` |
| **CRM, Recruiting, Finance & Analytics** | **Salesforce** (incl. helper widgets), **Ashby** (candidates/interviews/jobs/offers), **QuickBooks** *(no longer needs Privacy Mode)*, **Google Analytics** (destructive-tool guards), **LinkedIn** (unauthenticated public profiles & company pages) | `L436, L467, L488, L490, L496, L567, L956` |
| **Identity, Secrets & Networking** | **Okta**, **Warp**, **1Password** (pairing + `@` menu), **Tailscale** (personal tailnet, multi-account default, `tag:grokbot`, private MCP servers) | `L496, L564, L763, L776, L792, L864–866, L921, L990, L1008–1009, L1013, L1019, L1052` |
| **Social & Media** | **X / X.com** (X plugin, posts, replies, rate-limit card), **Grok Imagine** (image gen/edit) | `L451, L464, L512, L603, L755–756, L844, L847, L944` |
| **Meetings & Voice** | **Google Meet** (incl. `/meet/` & `/_meet/`), **Zoom**, **Microsoft Teams** (meetings), **PSTN Phone / Caller ID** | `L434, L450, L468, L758–761, L814, L874` |
| **Payments, Stores & Vehicles** | **X Money**, **Link** (Stripe Link), **Gopuff**, **Tesla**, generic **Connected Stores** (retail/delivery) | `L489, L508, L577, L687, L782, L784, L838, L848, L914–915, L951–953, L968, L976` |
| **Extensibility & Open Standards** | **Custom MCP servers**, **Personal MCP servers** (100-server limit), **MCP Apps**, **From Grok** shelf, **Public Marketplace** plugins, **IdP-managed plugins**, **External OAuth Apps connecting to Grok Bot** | `L453, L556, L592, L605, L610, L622, L674, L715, L724, L726, L850, L892, L960` |

#### Auth, Networking & Connector Lifecycle Capabilities
- **Connector-first Routing & Discovery:** Bot uses a connector (or shows its connect card) before opening the browser (`L601`); offers Google Drive first for Docs/Sheets/Slides (`L436`, `L963–L964`); checks live connection state before claiming an app is unconnected (`L572`); name-first + singular/plural search (`L530`, `L956`); non-blocking Connect Apps catalog (`L527`), category shelves + logos (`L453`), `From Grok` shelf with server host (`L724`), uniform high-contrast icons (`L957`), shorter names + 1-sentence descriptions (`L528`).
- **Auth & OAuth Resilience:** Enterprise `Sign in with SSO` (`L633`), pre-filled Microsoft sign-in (`L961`), work/school vs. personal Microsoft account split (`L495`), Microsoft Teams without upfront tenant channel consent (`L573`), confidential/non-public OAuth client fallback (`L861`), pre-sign-in data center picker (`L723`), QR-only sign-in link extraction (`L658`), Google security checkup link on rapid token revocation (`L1014`), invalid Client Secret guidance (`L999`), foreground resume after timed-out OAuth (`L994`) & canceled in-app sign-in completion (`L554`), instant desktop browser-return auth (`L801`), branded sign-in & neutral cancel pages (`L516`, `L855`), keyless connectors skipping connect cards (`L1045`), multi-account per plugin with 255-char names (`L555`, `L743`, `L995`).
- **Private Networks & Tailscale:** Personal tailnet plugin (`L1008`), default tailnet selection (`L776`), inline Tailscale connect card (`L1009`), actionable stuck-device steps (`L792`), concurrent rejoin stability (`L864`), bypass of other networks' block pages (`L865`), `tag:grokbot` compatibility (`L866`), private-network OAuth connect cards (`L576`), private-network routine reports (`L575`), tailnet scheduled routines (`L1013`), custom CA/TLS trust under team network rules (`L817`), Bot Computer proxy support (`L713`).
- **Local / Remote MCP Stability:** Auto-restart + retry for crashed custom & Bot-Computer connectors (`L556`, `L1000`), likely-cause startup error diagnostics (`L521`, `L843`, `L965`), mid-turn missing-tool reload (`L616`), recursive JSON Schema isolation (`L710`), outage-resilient tool metadata cache (`L695`), async skill sync on connect (`L557`), local `Runs on your computer` indicator (`L667`). <!-- allow-word: glossary -->

---

### 4. Coding, Cloud Agents & App Building/Publishing
- **Cloud Agents:**
  - Bot-launched **cloud agents** render their back-and-forth exchange directly inside chat with agent icon and name (`L1029`).
  - Tracked in the **Tasks** pane with states `Working`, `Run failed`, `Status unavailable`, and re-entering `Working` on follow-ups (`L1030`).
  - Finished coding runs automatically transition from `Ready for review` to `Merged` when their PR merges (`L982`); PR links in replies live-update merged/closed status without restart (`L1035`).
  - Team admins control Microsoft app access on the **Cloud Agent Allowlist** (`L839`).
- **Code Execution & Developer Tools:**
  - Bot Computer includes `ssh`, `psql` (`L940`), and **Node.js** (`/usr/bin/node`, `L992`), plus local Windows UTF-8 shell commands (`L820`).
  - Built-in **code checker** step with timeout/hiccup recovery (`L709`); built-in **GitHub** and **pull request** connectors with read-only tool classification for Read-only Bots (`L594`, `L609`, `L725`, `L1056`); large-write approval guard on git control files (`L566`).
  - Routines can run code and await script completion before reporting (`L707`).
- **Pages (Grok Bot's Publishable Interactive Artifacts / Micro-Apps):**
  - Can be created in any chat permitted to save work (`L443`); differential section patching for fast edits (`L796`); preserves summary, link preview card, live data, and visualizations across Bot edits (`L714`); handles large/circular connector payloads safely (`L989`).
  - Live `New updates available` pill preserves scroll position (`L645`), reconnect auto-reloads (`L981`), browser tab shows Page title + Grok Bot icon (`L854`), shared Pages support persistent dark/light theme toggle (`L909`), clickable external links work even inside draggable strips/carousels (`L729`), full-page clean PDF export & printing (`L621`, `L714`), teammates' comments on Team Bot Pages route back to the Bot (`L891`).
  - Local **HTML file previews** execute in a network-isolated offline sandbox (`L670`).

---

### 5. Messaging Channels & Connected Apps
- **Slack (Deepest November Investment):**
  - **Event triggers:** Instant routine triggers from Slack (`L423–L424`).
  - **Presence, Voice & Media:** Post voice memos as audio files (`L431`), check teammate active/away presence (`L431`), read Slack voice/video clips via Slack's transcript (`L505`), open broad file types including earlier thread files (`L997`) and Slack Connect uploads (`L1047`).
  - **Threading & Etiquette:** Own-Slack-identity Bots answer in the mentioned thread (`L431`), 1:1 DMs can answer in main chat instead of forcing threads (`L479`), thread replies can broadcast to channel (`L475`), persistent thread listening beyond 5 silent turns (`L558`), `Mentions only` ignores plain thread replies except answers to Bot questions (`L786`), name-wake in group DMs (`L477`), concise single-paragraph plain style & etiquette (no pointless thank-you replies, speaker local time, `L503–L505`), edit-aware re-reading (`L464`), link forwarding with private-channel isolation (`L476`), forwarded message filtering (`L787`), recipient-requested message deletion (`L478`).
  - **Auth, Handoffs & Linking:** Bot-to-Bot handoff answers return in Slack DM with Connect button (`L474`), unlinked `@mention` shows `Link Account` + private link (`L1046`), branded workspace link completion page (`L1012`), shared Slack workspace Team Bot DMs isolated per user (`L910`), shared Bot sign-in links for team connectors (`L700`), Google Workspace approval resume (`L815`), scoped `Allow once`/`Skip` connector cards (`L1048`), former-owner demotion on Bot's own Slack app (`L624`), `Add to Slack` shown only on shared Bots (`L842`), plain-text skill names (`L701`), admin-blocked connector explanations (`L607`, `L697`, `L852`).
- **Microsoft Teams:**
  - Team Bots join Microsoft Teams via 3-step admin approval flow (`L875`, `L925`), listed in connector catalog (`L574`), bundled with work/school Microsoft sign-in (`L494`), works for chats without upfront channel-message admin consent (`L573`), accurate setup states + `Reconnect Microsoft Teams` (`L791`), clean remove/reconnect without search duplicates (`L1051`). <!-- allow-word: glossary -->
  - Full-name `@mentions` waking mentioned people/Bots (`L522`), unlinked guest replies with one-time linking pitch (`L497`), preserved hyperlink addresses in read messages (`L1050`), persistent thread listening (`L558`), instant event triggers (`L424`), routine reconnect DMs (`L597`), plain-text skill names (`L701`).
- **Email (Gmail, Outlook, Mac Mail, Bot's Own Inbox):**
  - Multi-account Gmail & Work/Personal Outlook (`L495`, `L995`); instant triggers from Gmail & Bot's own inbox (`L424`), team-scoped Bot inbox routing (`L703`), spam-quarantined email readable on demand without waking user (`L924`).
  - Draft cards with attachments (`L936`), Bcc (`L485`), Gmail signature keep/remove (`L493`, `L996`), reply context + `In reply to` thread links (`L454`), individualized multi-recipient sends with 1-click unsubscribe (`L845`), hard-wrapped email reflow (`L967`).
- **X / X Chat, Apple Messages & Group Text:**
  - X & X Chat draft cards (`L755`, `L451`, `L512`), full text of long X posts (`L464`), X connect card on demand (`L603`), admin-blocked notices in X Chat (`L607`, `L697`, `L852`).
  - macOS **Apple Messages** connector (macOS 14+, `L720`); historical video ingestion in texted groups (`L464`); separate proactive opt-outs for SMS vs. in-app messaging (`L770`).

---

### 6. Routines, Triggers, Proactivity & Check-ins
- **Event-Driven Triggers (1.4.0 Breakthrough):**
  - Instant event triggers from **10 sources**: Slack, GitHub, Origin, Microsoft Teams, Linear, Sentry, PagerDuty, Gmail, Bot's own email inbox, and webhooks (`L423`, `L424`).
  - Conditional **filters** to suppress noise (`L425`); zero credits consumed when idle (`L426`).
  - Owner-gated webhook URL/key on shared Team Bots (`L737`).
- **Autonomous Buying & Scheduled Reorder Routines:**
  - Routines can complete purchases autonomously within a user-set max price and lowest-price guard, shipping only to a saved Vault address, able to use alternate allowed stores, or falling back to a manual Pay order card (`L427`, `L428`, `L448`, `L459`). <!-- allow-word: glossary -->
  - Scheduled reorders of usual lists ask one approval per order showing checkout total (`L1007`), and usual-order rebuilds lead with stock-outs & price changes (`L1036`).
- **Proactive Check-ins & Monitoring:**
  - Restock alerts (`Notify me`) watching specific sellers (`L482`, `L542`, `L767`); monthly recurring inbox-cleanup offer after cleanups (`L433`); hourly out-for-delivery order tracking (`L656`, `L784`, `L914`).
  - Granular user controls to stop proactive texts vs. proactive in-app messages (`L770`); Team Admin dashboard toggle to disable **Proactive messages** (`L632`).
- **Routine Execution, Context & Lifecycle:**
  - Routines can read earlier conversation in their chat (`L599`), run code to completion (`L707`), execute on tailnet/private-network Bot Computers (`L575`, `L1013`), and respect desktop disabled MCP tools (`L665`).
  - Lost connector auth pauses scheduled runs, fails cleanly with `Connector needs a sign-in`, and sends reconnect cards to chat + notifications + Slack/Teams DM (`L597`, `L598`, `L998`).
  - Cross-Bot routine listing & manager pause/delete of member routines (`L433`); manual `Run now`, one-off auto-disable & `Upcoming` cleanup (`L812`, `L978`), transient DB retry (`L561`), honest routine-history load error (`L993`), private-Slack membership guard (`L1049`), automatic pause on ownership transfer or member departure (`L562`, `L706`), profile Routines tab resilient to bad time zones (`L736`).

---

### 7. Bot Computer, Browser & Files
- **Bot Computer Runtime & Reliability:**
  - Includes `ssh`, `psql` (`L940`), **Node.js** (`/usr/bin/node`, `L992`), local Windows UTF-8 shell commands (`L820`), and persistent files across updates (`L818`).
  - Handles chat uploads >25 MB (incl. videos, `L680`), phone photos/PDFs/files synced to Bot Computer (`L618`, `L977`), arbitrary large non-media files (`L821`), and on-disk files up to **250 MB** (`L896`).
  - Automatic sleep/wake on browser & screenshot tools (`L683`), post-sleep connection pool reset (`L819`), `Reset Grok Bot's Computer` confirmation (`L825`), distinct unreachable-computer vs. client-offline notices (`L979`), clear screen-stream error states (`off`, `unavailable`, `failed to load`, `L544`, `L545`), 24-hour expiry on unclaimed computer handoffs (`L922`).
  - **Computer Use & Desktop Automation:** Faster desktop automation matching interactive speed (`L661`), accurate click coordinates (`L682`), repeated-click loop detection & 30-second hung-action timeout (`L681`), regional model failover (`L684`).
- **Remote Browser, Form Filling & Security:**
  - Faster startup carrying over sign-ins, cookies, and open tabs (`L660`); persistent session across user follow-ups & crash auto-restart (`L816`); location-matched time zone & language (`L846`); direct page-read fallback before spinning up browser (`L913`); proxy & custom CA/TLS support (`L713`, `L817`); foregrounded sign-in takeover (`L713`).
  - Robust form & checkout filling: cross-origin payment iframes (`L973`), split card & PIN boxes (`L537`, `L793`), fields behind dialogs & live-refreshing fields (`L793`), fuzzy Vault label matching (`L794`), semantic non-card field avoidance (`L537`), auto-navigation to sign-in with 2-min stall timeout (`L692`), post-browsing login save preserving origin (`L859`).
  - Browser security: hidden web prompt-injection detection & user alert (`L937`), open-tab origin verification before injecting secure-form answers (`L693`), WebAuthn/FIDO2 missing security-key bounded wait (`L578`).
- **File Viewing & Export:**
  - Interactive PDF links (external + internal page jumps, `L517`); progressive large Excel viewer (`L671`); offline-sandboxed HTML previews (`L670`); Windows extension-preserving `Save As`/`Download`, bulk `Download all` images into one folder, dotfile preservation (`L548`).

---

### 8. Voice, Phone Calls & Meetings
- **Phone Calls & Voice Synthesis:**
  - **Voice Controls:** New voice **Claudia** (`L442`), Voice menu with `0.5x–2x` **Speed** slider & voice cards mirrored in live call settings (`L879`), conversational switching of voice, speed, and call language (`L760`).
  - **Live Call Experience:** Closing Quick Chat during a call leaves a floating pill (`mute`, `hang up`, `Expand chat`, `L434`); `Take over` and `End call` require confirmation (`L647`); hot-swappable default mic switching (`L462`); real-time spoken replies during calls (`L799`); product Q&A answered aloud while cards push to chat (`L480`); pre-call detail gathering (vouchers/credits) & natural-word relay (`L450`); Bot stays quiet until it has news (`L462`); editable `Send this to your call?` text injection card (`L958`).
  - **Call Reliability, Caller ID & Compliance:** Verified caller IDs expire after **30 days**, verify/remove via in-chat card, and temporary-number calls offer once to set up your own number (`L434`, `L450`); outbound call restrictions removed for **Washington and Illinois** (`L468`); >2-hour call duration & seamless reconnect recovery (`L813`); ringing-state call transfer handling (`L623`); barge-in-accurate live transcripts (`L920`); Privacy Mode calls retain transcripts (`L860`); `No answer` status (`L919`); `Copy conversation ID` on failed/unanswered calls (`L916`); expandable finished call cards (`L902`); cross-Bot history of 20 most recent calls (`L761`).
  - **Dictation & Voice Memos:** Voice memo dictation playable in chat with `Show transcript` (`L1031`), Slack voice memo audio uploads (`L431`), concurrent typing during dictation (`L553`), dictation preserved across file/chat switches (`L462`).
- **Meetings (Google Meet, Zoom, Microsoft Teams):**
  - Join **Google Meet** (including `/meet/` and `/_meet/` paths, `L814`), **Zoom**, and **Microsoft Teams** calls from a link, reply in meeting chat, and send post-meeting summary (`L874`, Team/Enterprise/Ultra).
  - **Interactivity & Trust Controls:** `Disable Interactivity` (silent presence) and `Turn Off Camera` (`L758`); large or external meetings default to **listen-only** until user confirms meeting is trusted (`L759`); immediate replies to owner/managers without holding for review (`L966`); 1-minute follow-up listening after Bot's question without wake word (`L662`).
  - **Notes, Attendees & Transcripts:** Recall meeting attendees (`L481`), long meeting notes keep start of meeting & attribute conference-room speakers (`L797`), >45-second note writing completes without dropping (`L705`), exported transcripts include Bot's meeting chat posts (`L798`), departing members' scheduled meetings auto-cancel (`L562`), team data retention purges old transcripts & notes (`L611`).

---

### 9. Memory, Skills & Personalization
- **Structured Memory & Privacy:**
  - **4-Bucket Memory Architecture:** Separate memories for **people & organizations**, **your profile**, **your standing instructions**, and **your projects** (`L602`).
  - **PCI Redaction Everywhere:** Card numbers, expiry dates, and CVVs are scrubbed from memories — including long memories, team memory, Bots shared as templates, forget requests held for review, and obfuscated/hidden-character-split strings (`L536`, `L691`, `L809`).
  - **Shared-Chat Guard & Moderation:** Refuses single-person save/forget in multi-user conversations (`L565`); teammate teachings on Team Bots queue under **Review learnings** for owner/Manager approval (`L877`).
- **Skills Ecosystem:**
  - Uncapped (>100) Library skills load/search/save with missing-field validation (`L547`); batch add & preview from `Add from your skills` (`L772`); unified skill rows (readable name + 1-line description + open-book icon across rows, chips, cards, `L515`); inline clickable `@skill-name` links in chat (`L739`, downgraded to plain names in Slack/Teams `L701`).
  - Improved full-body adherence in the middle of long skills (`L519`); async plugin skill sync on connect (`L557`); read-only Team Bot skill inspection for non-editors (`L668`); team skill folder publishing rejects symlinks/unreadable files (`L712`); team-computer skill isolation from owner's personal computer (`L702`).
- **Personalization & Templates:**
  - New **Lemon** Bot color & **Claudia** voice (`L442`); custom user profile photos (`L837`); decoupled Bot avatar editor (`L743`); **Gift Concierge** Bot template (`L752`); server-persisted account time zone & mobile manual time-zone sync (`L560`, `L991`); Slovenian (`Slovenščina`) & Brazilian Portuguese localization (`L890`, `L939`); locale-matched miles/km radius (`L654`). <!-- allow-word: glossary -->

---

### 10. Commerce, Travel, Flights, Restaurants & Events
- **Commerce & Agentic Checkout (Flagship November Push):**
  - **Purchasing Flows:** Single-approval autonomous payment for flights, stays, and grocery carts (`L1041`), SaaS/digital purchases (plans, credits, top-ups, domains, `L1042`), autonomous buying routines (`L427–L428`, `L448`, `L459`), scheduled reorders (`L1007`, `L1036`), multi-payment single `Pay` tap (`L754`), post-`Buy now` prompt to buy without asking next time (`L447`), fallback to alternate merchant when unrequested store fails (`L780`), hard `Pay` tap gate before saved-card fill (`L1043`), same-run checkout continuation with order number & total (`L949`), pre-checkout contact/receipt email settlement (`L657`, `L689`), pre-submission shipping/total drift check (`L971`), verified store-confirmation & order-reference gating (`L458`, `L539`), pre-order payment-field verification (`L509`), verbatim checkout decline/stock/price reporting (`L510`).
  - **Payment Methods & Vault:** Vault cards (CVV required on save, `Needs an update` on bank refusal, conversational number/CVV update, 100-item pagination, `L455`, `L492`, `L769`), unsaved & just-in-time secure card forms (`L430`, `L972`), Vault/new-card fallback on connected stores (`L838`), card-brand refusal detection & accepted-card swap (`L458`, `L538`, `L686`), **X Money** (pre-issuance balance check, multi-X-account fallback, entitlement fallback, strict UI-only reconnect, `L489`, `L577`, `L687`, `L915`), **Link** (3 cards beside wallets, `Done in Link` return, 10-min async check, `L508`, `L968`, `L976`).
  - **Deals, Gifting, Restocks, Delivery & Refunds:** **Deal Watcher** multi-store price audit (`L781`), deal strikethroughs + flame-pill terms (`L429`), percent-off badges (`L766`), verified-only promo codes (`L766`, `L950`), **Gift Concierge** template + recipient/budget/occasion/deliver-by intake & late-delivery block + `Gift` order row (`L752–L753`, `L934`), seller-scoped `Notify me` restock alerts (`L482`, `L542`, `L767`), **Gopuff** search & browser Add card (`L951–L952`), delivery address coverage check, live delivery PINs, hourly out-for-delivery tracking (`L531`, `L656`, `L784`, `L914`), **subscription refund requests** listing all options before submitting (`L1028`), product-search retry (`L620`).
- **Travel: Flights, Hotels, Car Rentals, Places, Restaurants & Weather:**
  - **Flights:** Redesigned selectable rows with `Full details`, `Book`, expandable baggage/change/refund rules (`L639`), multi-source fare checking (`L666`), direct airline-site scraping for return fares/tiers/status (`L858`), step-by-step booking on major US airlines with safe handoff link (`L606`, `L935`), relaxed-filter fallback (`L641`), live search progress & booking button lock (`L640`), `Book again` on cancelled/declined trips (`L728`).
  - **Hotels & Car Rentals:** Interactive maps + lightbox photo viewer + `Copy address` + `Website` link (`L634–L635`, `L653`), in-page rate loading without chat messages & stay-total lead (`L449`), local-currency nightly estimates & `/5` ratings (`L506`), over-budget / web / failure fallbacks (`L507`, `L525`), bookable rooms & rates fix (`L685`), direct hotel-site booking start + 45-second rate timeout (`L460`), automatic stale car-rental refresh (`L460`), miles/km radius (`L654`).
  - **Places, Restaurants & Weather:** Place pages with zoomable maps & expandable weekly `Hours` (`L635`, `L785`); task helpers autonomously look up **weather**, and **places, restaurants, flights, hotels, or rental cars** when enabled for the chat (`L441`); forecast-horizon honesty on weather (`L828`). *(Note: no standalone ticketed Events surface appeared in November releases.)*

---

### 11. Library, Media & Attachments
- **Library Organization & Performance:**
  - Filter tabs: **Pinned**, **All**, **Pages**, **Media**, **Links**, **Files**, and **Apps** (`L941`).
  - Starred rows pinned to top (`L454`), `Bot's files` shared across everyone who can use a Bot (`L959`), paginated `Load older history` preventing hangs (`L980`), explicit `Context sync is not running` state for Project Notes/Library (`L677`), multi-team personal-Bot Page routing to active team Library (`L863`).
- **Image Markup & Generation:**
  - **Image Markup** (`Markup` / `Mark up image` on desktop, `Edit` on mobile): freehand draw or drop numbered comment pins on staged/chat images and describe edits for the Bot (`L518`, `L836`).
  - **Grok Imagine** creates & edits images of real people using reference photos for well-known figures (`L944`), metered against Grok Bot usage (`L847`).
- **Attachments & Media Viewers:**
  - Chat uploads >25 MB (videos) & arbitrary large non-media files (`L680`, `L821`), Bot Computer files up to 250 MB (`L896`), mobile photo/PDF/file transfers to Bot Computer (`L618`, `L977`), Windows JPEG decode fix (`L983`), interactive PDF viewer links (`L517`), progressive Excel viewer (`L671`), Mermaid PNG `Copy Image` (`L636`), bulk `Download all` images + dotfile/extension preservation (`L548`).

---

### 12. Permissions, Security, Privacy & Quotas
- **Granular Tool & Action Permissions:**
  - **Per-tool 4-tier matrix** on connector pages: `Always allow`, `Auto-review`, `Needs approval`, `Blocked` (`L591`); desktop MCP tool off-toggles enforced across turns & routines (`L665`); local command `Always allow` fixed with team selected (`L923`).
  - **Auto-review Engine:** Evaluates large & binary file writes (`L659`), tuned against false-positive approval cards on slow checks/long chats (`L1044`), explains exact pause reason (`Ask first` rule / team `Ask first` / `Needs approval`, `L954`), LRU eviction with 7-day protection when Allow list is full (`L533`), stacked approve-all cards (`L444`), late approval wake-up (`L502`).
  - **High-Risk Mandatory Approval Guards:** **Tesla** open/unlock/allow-drive commands (`L953`), destructive **Google Analytics** tools (`L567`), large writes to **git control files** (`L566`), full-command display with hidden-character highlighting & strict single-use `Allow once` (`L648`).
- **Security, DLP & Privacy:**
  - **Prompt Injection & Phishing Defense:** Hidden web AI-instruction detection & disclosure (`L937`), prompt-link confirmation + hidden-character blocking (`L649`, `L739`), open-tab origin verification before secure-form filling (`L693`), offline-sandboxed HTML previews (`L670`), strict UI-only X Money reconnection (`L915`).
  - **Secret & PCI Protection:** Hard refusal to send any file containing a saved secret (`L808`), Team Secrets & setup-file URL masking in `Test Setup Scripts` (`L717`), multi-surface & obfuscation-resistant PCI scrubbing from memory (`L536`, `L691`, `L809`), `Sign out`/`Log out`/`Reset Grok Bot's Computer` Cancel-focused modals (`L825`), full session revocation on sign-out (`L560`).
  - **Privacy Workflows & Compliance:** **Data broker opt-out** assistant (`Done`/`Waiting`/`Blocked` + browser screen handoff, `L432`), **18+ age gate** on signup (`L593`), Privacy Mode retains call transcripts (`L860`) & dropped from QuickBooks (`L467`), opt-in `Help us improve Grok Bot` training toggle (`L775`), opt-in device diagnostics in feedback (`L885`).
- **Org/Enterprise Governance & Quotas:**
  - Org domain-restricted connector accounts (`L487`), unified Security panel for network mode/allowed destinations/blocked sites (`L673`), Group/Team MCP & Cloud Agent allowlists across Local/Cloud + IdP-managed plugins (`L594`, `L608–L610`, `L622`, `L674`, `L696–L699`, `L790`, `L839`, `L849–L852`, `L1001`, `L1056–L1057`), Team Bot Computer Retention Period (`L945`), meeting transcript/notes data retention (`L611`), admin-blocked OAuth details (`L962`).

---

### 13. Notifications, Sync, Desktop & Mobile
- **Desktop Windowing, Navigation & Accessibility:**
  - Adaptive 3-mode Bot sidebar (1 Bot hidden, 2–4 narrow rail, 5+ full, `L942`), right-click `Create section` & Search/shortcut unread/read toggle (`L437`), gap-forgiving sidebar/pinned-tile hit targets (`L551`), keyboard-resizable sidebar (`Tab`/arrows/`Home`/`End`, `L672`), right-click `New window` pop-out (`L650`), persistent right details pane (`L571`), stable scroll on chat switch (`L984`), streaming-aware `Scroll to bottom` & blank-chat window-restore repaint (`L461`).
  - Full keyboard focus hygiene: Escape stack + focus return + first-field dialog focus (`L731`, `L897`), multi-window shortcut scoping & modal shortcut trapping (`L732`, `L824`, `L898`, `L730`).
  - **Platform-Specific (macOS, Windows, Linux):** Flat new desktop app icon (`L948`); non-blocking sidebar auto-updater + post-update window restore + macOS restart recovery (`L461`, `L646`, `L718`, `L888`); Windows explicit `Restart to update` (not on close), JPEG freeze fix, UTF-8 shell, Save As extensions (`L548`, `L805`, `L820`, `L983`); Linux AppImage taskbar icon & title-bar buttons during non-dismissible modals (`L733`, `L903`); macOS friendly computer name on permission cards (`L619`), macOS Quick Chat page context (`L651`), macOS 14+ Messages (`L720`).
- **Notifications, Offline Queue & Sync:**
  - Smart notification click focusing last-used window (`L804`); routine reconnect alerts fanned out to desktop/push notification + Slack/Teams DM (`L597`).
  - Offline hang detection + `Sent while offline` queue (`L800`), automatic send retry on dropped/busy requests (`L546`), distinct client-offline vs. unreachable Bot Computer notices (`L979`).
  - Multi-account desktop switching on sign-out (`L722`) and `Merge accounts` banner (`L438`).
- **Mobile (iPhone & Android):**
  - Account device list with offline phone removal (`L486`), resilient phone-connected status (`L716`), **iPhone geofenced location reminders** (`L757`), mobile single-product `Buy now` (`L483`), mobile image markup (`Edit`, `L518`), mobile photo/PDF/file uploads synced to Bot Computer (`L618`, `L977`), mobile manual time-zone sync (`L991`), branded mobile sign-in links (`L855`).

---

### 14. Multi-Bot / Team Seats / Billing `[MULTI-BOT/BILLING]`
*Consolidates all items tied strictly to Grok Bot's multi-Bot architecture, Team/Enterprise seats & org governance, Super/Ultra/X-Premium tiers, and credit/spend-limit billing.*

- **Multi-Bot Architecture & Collaboration `[MULTI-BOT/BILLING]`:**
  - Adaptive 1 / 2–4 / 5+ Bot sidebar (`L942`), sidebar sections & per-Bot unread (`L437`), Bot mention chips with avatar/color (`L552`), unadded Team Bots in `@` menu (`L491`), Bot-to-Bot handoffs returning in Slack DM (`L474`) & Task `For Review` fixes (`L708`), Team Bot peer recommendations (`L1032`), cross-Bot routine listing (`L433`), cross-Bot 20 recent calls (`L761`), copied-Bot sign-in checklist (`L532`), optimistic Bot creation (`L827`, `L886`, `L938`, `L985`), personal vs. teammate Bot list isolation (`L738`), Bot ownership transfer pausing old routines (`L706`), external OAuth consent for users with many Bots (`L715`), multi-computer account deletion (`L1055`).
- **Team Bots, Roles, Sharing & Governance `[MULTI-BOT/BILLING]`:**
  - Per-connector Team Bot account modes (individual / shared / Bot's own, `L764`), `Allow Shared Logins` for Owners/Managers (`L876`), custom MCP shared by default (`L892`), `Review learnings` moderation queue (`L877`), Team Bot intro message (`L664`), public vs. private instructions separation (`L559`, `L853`), read-only skill viewing (`L668`), teammate Page comments routed to Team Bot (`L891`), Project sharing visibility (`L663`), smart `Share this Bot` group suggestions & restriction enforcement (`L435`), `Bot sharing` admin limit (`L878`), cross-team invocation governed by owning team's rules (`L862`), member offboarding cancelling meetings & pausing personal routines (`L562`), owner seat check (`L625`), manager control over member routines (`L433`), Team Bot Microsoft Teams & shared Slack workspace DMs (`L497`, `L574`, `L875`, `L910`, `L925`).
  - Team/Enterprise Admin controls: Invite-link join `Requests` approval queue (`L498`), one-dialog personal-to-team creation & `Invite teammates` (`L439`, `L513`, `L523`, `L771`), org domain connector restriction (`L487`), SSO connectors (`L633`), Proactive messages admin kill-switch (`L632`), MCP & Cloud Agent allowlists (Local/Cloud/IdP/GitHub/Microsoft, `L594`, `L607–L610`, `L622`, `L674`, `L696–L699`, `L790`, `L839`, `L849–L852`, `L1001`, `L1056–L1057`), Security network/blocked-sites panel (`L673`), customer-hosted computer setup scripts & Team Secrets (`L675–L676`, `L717`), Bot Computer Retention Period (`L945`), meeting data retention (`L611`), team skill publishing validation (`L712`), personal API key block on webhooks (`L737`), multi-team plugins/Library routing (`L721`, `L863`).
- **Plans, Trials, Credits & Usage Metering `[MULTI-BOT/BILLING]`:**
  - Tiers & Trials: `Upgrade to Super` / `Upgrade to Ultra` (`L779`), Meetings gated to **Team, Enterprise, Ultra** (`L874`), Enterprise trial quota fix (`L926`), `Trial usage` beside weekly limit (`L440`), `<24h` hour/minute reset & trial countdowns (`L1020`), immediate post-purchase entitlement grant (`L563`), `Merge accounts` banner & post-merge quota recovery (`L438`, `L1054`), work-account onboarding (`L438`).
  - Credits, Limits & Spend: Event-triggered routines consume zero idle credits (`L426`), `Buy credits` defaults to auto top-up (`L604`), synchronous `Credits added` confirmation (`L822`), dark-mode `Top up your balance` (`L988`), prepaid credit & credit-grant visibility (`L734`, `L823`), on-demand spend clearing weekly limit tray (`L569`), monthly spend limit `Increase limit` banner (`L719`), usage limit tray/banner dismissal & deduplication (`L614–L615`, `L1053`), 99% account-menu clamp (`L569`), faster `Usage & Billing` charts matching meters (`L802`, `L987`), conversational extra-credit check (`L803`) & top-20 Bot/routine usage breakdown (`L711`), Grok Imagine usage metering (`L847`), training opt-in usage-limit reset (`L775`).
