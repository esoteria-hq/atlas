# Grok Bot Changelog Extraction (Early Window: Oct–Aug 2026, v0.78.1 → v0.17.0)

**Source:** [`../grokbot_raw_changelog.txt`](../grokbot_raw_changelog.txt) (lines 1058–2539)

## 1. Summary Statistics & Tail Inspection

| Metric | Value |
|---|---|
| Releases covered | **56** listed releases (11 in Oct 2026, 32 in Sep 2026, 13 in Aug 2026) |
| Bundled point releases noted (`Includes ...`) | **19** (`0.78.0`, `0.76.0`, `0.75.6`, `0.75.7`, `0.75.3`, `0.75.4`, `0.72.0`, `0.72.1`, `0.73.0`, `0.73.1`, `0.74.0`, `0.75.0`, `0.75.1`, `0.71.0`, `0.71.1`, `0.69.0`, `0.69.1`, `0.70.0`, `0.70.1`) |
| Version span | `Grok Bot 0.78.1` (Oct 27, 2026) → `Grok Bot 0.17.0` (Aug 12, 2026) |
| Unlisted version numbers in span | `0.47.0`, `0.43.0`, `0.42.0`, `0.23.0` (skipped in published changelog) |
| **Total items extracted** | **920** (100% of bullets in lines 1058–2474; 0 omitted) |
| — `New` items | **190** |
| — `Improved` items | **284** |
| — `Fixed` items | **446** |
| `[Teams]`-badged items | **89** |
| `[Enterprise]`-badged items | **24** |

### Monthly Breakdown

- **October 2026:** 11 releases, **574** items (90 New, 186 Improved, 298 Fixed)
- **September 2026:** 32 releases, **254** items (64 New, 72 Improved, 118 Fixed)
- **August 2026:** 13 releases, **92** items (36 New, 26 Improved, 30 Fixed)

### Inspection of Tail Lines (Lines 2475–2539)

There are **no Grok Build or Grok API changelog / release notes** at the tail of the file. Lines 2475–2539 contain only the Grok marketing call-to-action and global website footer:
- **Lines 2475–2481 (CTA / Availability):** `Hand off the first job.` / example prompt `Reply to the three unanswered emails from this morning` / mode `Auto` / `Grok — Chat, search, reason, and create — in one place. Free to try on the web, iOS and Android.` / `Grok Bot is on macOS, iOS and Marketplace.`
- **Lines 2483–2494 (Products nav):** `Grok`, `Grok Bot`, `Grok Build`, `Grok Voice`, `Grokipedia`, `Model`, `Marketplace`, `Explore`, `Download`, `Pricing`.
- **Lines 2495–2506 (Business nav):** `Overview`, `Startups`, `Support`, `Sales`, `Marketing`, `Finance`, `Legal`, `Security`, `Product`, `Contact Sales`.
- **Lines 2507–2515 (Developers nav):** `API overview`, `Chat API`, `Voice API`, `Changelog`, `Merchants`, `Docs`, `Console`.
- **Lines 2516–2525 (Resources nav):** `News`, `Release notes`, `Help center`, `Content Hub`, `Bot guides`, `Customer stories`, `Customers`, `Safety`.
- **Lines 2526–2539 (Company & Legal):** `About`, `Colossus`, `Contact`, `© 2026 SpaceX Super Intelligence LLC`, `Terms and Policies`, `Privacy`, `Cookies`, `AUP`, `Privacy choices`, `@grok`, `@SpaceXSI`.

---

## 2. Release-by-Release Exhaustive Log (56 Releases, 920 Items)

> Every single bullet from lines 1058–2474 is recorded verbatim below with source line numbers `(L#)`, cleaned `[Teams]` / `[Enterprise]` tier badges, and `[MULTI-BOT/BILLING]` tags.

### October 2026

#### 1. Grok Bot 0.78.1 — Oct 27, 2026 — Shopping cards and subscription templates *(Includes 0.78.0)*
*(Source L1062; 100 items: 13 New, 27 Improved, 60 Fixed)*

**New**
- `(L1068)` Shopping with a Bot shows products as cards with photos, rating, price, and store, plus up to two badges such as Top rated.
- `(L1069)` Three or four product results scroll in a carousel, and you can swipe through each product's photos.
- `(L1070)` On a product page, in-stock options come first, options no store has are disabled, and Buy now starts an order you approve.
- `(L1071)` After you place an order, the Bot tracks it and tells you when it ships or arrives, and shipment cards show the carrier and stage.
- `(L1072)` Connect Shop Pay in the Vault's Payments tab, then pick it in Pay with or make it the payment method Bots use first.
- `(L1073)` The Try it, don't pay for it template starts a free trial for you and cancels it, or reminds you, before it bills. [MULTI-BOT/BILLING]
- `(L1074)` The Find unused subscriptions template cancels plans you pick from the ones you still pay for, and Watch subscription prices checks renewal prices.
- `(L1075)` Bots can cancel a subscription or look up its price and renewal date, and confirm with you before changing anything.
- `(L1076)` On an Apple silicon Mac, the Intel version of Grok Bot offers to download the Apple silicon version.
- `(L1077)` Editing a Vault contact offers Add email, Add phone, and Make primary.
- `(L1078)` Bots can start cloud agents in a custom mode you name, and keep replying to them in it.
- `(L1079)` In Share, Who has access lists your team and organization, and a Team Bot can be limited to Only you. [Teams] [MULTI-BOT/BILLING]
- `(L1080)` Managers can add logins to a Team Bot's own Vault in Configure, under Tools, and the Bot signs in with them for the team. [Teams] [MULTI-BOT/BILLING]

**Improved**
- `(L1083)` App cards, plugin rows, sign-in errors, and connector errors the Bot relays show the connector's name instead of an internal ID.
- `(L1084)` The Bot's browser types one character at a time and moves the mouse on every website it fills in.
- `(L1085)` On Cloudflare, Coinbase, Gusto, YouTube, Railway, Google Ads, Meta Ads, and TikTok for Business sign-in pages, the Bot offers that connector.
- `(L1086)` In Slack, people whose account isn't linked learn that some features are limited and how to link it, including in threads the Bot follows.
- `(L1087)` Where Grok Bot offered a free trial, it now offers Get Grok Bot with a unified plan and See Unified Plans. [MULTI-BOT/BILLING]
- `(L1088)` When a connector needs a permission its connection can't request, the Bot says reconnecting won't help.
- `(L1089)` When you set up Grok Bot from X, the first reply no longer waits for all of your X data to load.
- `(L1090)` Asking what a Bot can connect to leads with up to three apps to connect.
- `(L1091)` Bots apply several Page edits at once, and leave the Page unchanged if any edit doesn't fit.
- `(L1092)` Secure Forms that only ask for a sign-in code arrive without an extra explanation.
- `(L1093)` Computer settings name the Bots that updating the computer would stop.
- `(L1094)` Approval and draft cards no longer name the older Allow rule removed to make room on a full list.
- `(L1095)` Connect apps lists apps you connected through Grok under From Grok, and every Connect button there has the same width.
- `(L1096)` The Vault toolbar stays on one row with a More menu, and Vault settings use the same card style as other settings.
- `(L1097)` Share in a Page header matches the Share button on Team Bots, and the share dialog's intro wraps more evenly. [MULTI-BOT/BILLING]
- `(L1098)` Attachments staged in the message box are more compact.
- `(L1099)` In the full-screen viewer, captions sit closer to the image.
- `(L1100)` The Add skills dialog no longer shows a Back button on its library step.
- `(L1101)` The Get Grok Bot for mobile menu item is shorter in Portuguese.
- `(L1102)` Usage breakdowns from a Bot label the catch-all row Deleted bots, group chats and other people's bots. [MULTI-BOT/BILLING]
- `(L1103)` When your team limits sharing, share controls say Only team admins can share Bots. [Teams] [MULTI-BOT/BILLING]
- `(L1104)` A team Page appears in the Library under every Bot that published it. [Teams]
- `(L1105)` Team Bot Library rows show a Pin button on hover, and a pinned row keeps its pin visible. [Teams] [MULTI-BOT/BILLING]
- `(L1106)` When a Team Bot routine needs one of your connectors, it asks in the routine's Slack thread and tags you. [Teams] [MULTI-BOT/BILLING]
- `(L1107)` On the team dashboard, Bot computers groups setup scripts, setup files, and team secrets, and one Security & compliance card holds computer controls. [Teams]
- `(L1108)` The team dashboard's Status card has Download and Copy link for the desktop app. [Teams]
- `(L1109)` The Grok Bot admin page says Shared Bots, with Manage Shared Bots and Create Bot. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L1112)` Copy on a reply keeps headings, lists, and links when you paste into Slack, Gmail, Docs, or Notion, and copied selections paste as markdown.
- `(L1113)` Scrolling a long chat after you resize the window no longer jumps.
- `(L1114)` Specific working statuses show right away, while generic ones like Working on it and Thinking wait a moment first.
- `(L1115)` For a greeting, thanks, or small talk, the working status says "is on it" or "is working on it".
- `(L1116)` Update installs the version you clicked, and an open Update ready dialog switches to the newest finished download.
- `(L1117)` Update stays on Restarting… until the restart begins, and when a restart is refused, every Update button says why.
- `(L1118)` Single-choice question cards show Something else again, so you can type your own answer.
- `(L1119)` In question cards, Enter no longer sends your typed answer while an input method is still composing text.
- `(L1120)` The Bot's computer card stays on Asleep during brief background wakes and shows Waking up… as soon as you wake it.
- `(L1121)` A Bot can take back a reaction it added to your message, and the reaction comes off in the chat.
- `(L1122)` Task lists and thread names refresh after the app reconnects instead of staying stale.
- `(L1123)` Switching accounts no longer lets a late reply from the previous account change or pin the new account's main Bot.
- `(L1124)` Clicking the current Bot in the sidebar closes an open Page.
- `(L1125)` The Drop files to add to chat overlay no longer gets stuck when a Page opens or closes during a drag.
- `(L1126)` Diagrams on a Page wrap long labels instead of clipping them, and lines meet each node at its own point.
- `(L1127)` A pull request chip whose status can't load stays plain in the sentence, and its hover card offers Try again.
- `(L1128)` The usage limit banner closes once you're back under your limit. [MULTI-BOT/BILLING]
- `(L1129)` Back from a connector returns to the screen you came from and keeps your Vault tab.
- `(L1130)` After 10 minutes, a connect card asks Still signing in? instead of saying the sign-in didn't finish.
- `(L1131)` When a connector is briefly busy signing in, its connect card and Slack sign-in link still appear.
- `(L1132)` A connector sign-in that needs setup first says what to add and opens the plugin page.
- `(L1133)` Signing in to a Google account that's already connected reuses it, with one reconnect card instead of several.
- `(L1134)` Google Calendar asks you to reconnect only when signing in again can grant the missing permission.
- `(L1135)` Connector tools stay listed when a connector changes while its tool list is loading.
- `(L1136)` When a plugin isn't available, the Bot says so instead of listing the whole catalog.
- `(L1137)` Connect cards for Railway, Square, TradingView, and Google Ads appear only on those services' own pages.
- `(L1138)` Gmail drafts the Bot writes in plain text open in rich text, so they read well on a phone and send without hard line breaks.
- `(L1139)` Gmail drafts and sends can attach a file from the Bot's computer in more cases.
- `(L1140)` Bot emails retry once when the mail server connection times out.
- `(L1141)` A Slack connect link opened while signed in to another account works once you sign in as the right account and connect again.
- `(L1142)` Remove from Slack now disconnects Slack.
- `(L1143)` With Route traffic through this computer on, Settings says when Grok Bot's computer is asleep and that routing reconnects when it wakes.
- `(L1144)` With Route traffic through this computer on, pages no longer fail right away when only another host on them is refused.
- `(L1145)` Approved browser actions no longer fail on some Bot computers when the page hasn't changed.
- `(L1146)` The computer view follows the browser tab the Bot brings to the front.
- `(L1147)` Saving a file from the Bot's computer shows Couldn't save this file if the file changes during the download.
- `(L1148)` Files already saved in another chat, such as Slack uploads to a Team Bot, save in the new chat instead of failing. [MULTI-BOT/BILLING]
- `(L1149)` When the Bot's computer has been refusing saves, Reset and Recover keep the current disk instead of restoring an older backup.
- `(L1150)` Grok Bot starts your computer while your accounts are being merged. [MULTI-BOT/BILLING]
- `(L1151)` Routines made in a new Bot's first chat run in your time zone instead of UTC.
- `(L1152)` Two saves to the same memory at once no longer overwrite each other.
- `(L1153)` Image creation stops with a clear error when a reference image can't be read, instead of ignoring it.
- `(L1154)` Spend totals the Bot records use the right currency, so other currencies aren't counted as US dollars.
- `(L1155)` Bots using the built-in code review tools act with your access and never approve your own pull request.
- `(L1156)` Order cards leave out Ship to for orders that ship nothing, and orders through a store's connector pay with that connector's own options.
- `(L1157)` The Tailscale plugin shows Not available yet on accounts that can't use it, instead of installing a plugin that can't connect.
- `(L1158)` In Connect Apps, logos made of a single glyph show whole in their tiles.
- `(L1159)` Under General, an account with no name shows Enter your name on the Account card.
- `(L1160)` Clicking a webhook routine opens its details, including the webhook URL.
- `(L1161)` In Turkish, emoji search matches a typed dotted I.
- `(L1162)` Buying a plan during desktop sign-in returns you to the approval screen, so the app finishes signing in. [MULTI-BOT/BILLING]
- `(L1163)` Share works for people on more than one team with no team selected. [Teams]
- `(L1164)` A Team Bot's Shared with your team list shows only Pages that Bot made. [Teams] [MULTI-BOT/BILLING]
- `(L1165)` Shared with you includes a large team's most-used Bots when the list is too long to show every Bot. [Teams]
- `(L1166)` The Team Bots list loads when one access check times out instead of failing. [Teams] [MULTI-BOT/BILLING]
- `(L1167)` People on several teams with none selected can publish a public Bot template when their teams allow it. [Teams]
- `(L1168)` Team Bots search Slack when asked instead of refusing after a note that other sessions can't be opened. [Teams] [MULTI-BOT/BILLING]
- `(L1169)` Team Bots explain correctly where a teammate's Slack channel listener reports. [Teams] [MULTI-BOT/BILLING]
- `(L1170)` A Team Bot tells managers they can change its name and picture from their own chat with it. [Teams] [MULTI-BOT/BILLING]
- `(L1171)` With Terminate Inactive Computers on, a computer counts as inactive after 30 days without a message to any of its Bots. [Enterprise]

#### 2. Grok Bot 0.77.0 — Oct 26, 2026 — Permissions, Vault payments, and question cards *(Includes 0.76.0)*
*(Source L1173; 133 items: 18 New, 50 Improved, 65 Fixed)*

**New**
- `(L1179)` 1Password connects without a shared vault: you approve each login in 1Password, which fills it in the Bot's browser without the Bot seeing it.
- `(L1180)` Import Memory to Grok Bot, in Settings, brings your preferences and context from another AI assistant into your primary Bot. [MULTI-BOT/BILLING]
- `(L1181)` Bots can ask several questions on one card that steps through them, with Your own answer when none of the choices fit.
- `(L1182)` Tables in chat have a copy button that copies them for Slack or as markdown, and wide tables open full screen with zoom.
- `(L1183)` The Vault has a Payments tab where you pick the payment method Bots use first, and you still approve every purchase.
- `(L1184)` Address fields in forms and the Vault suggest streets as you type, and a ZIP code fills in the city and state.
- `(L1185)` When Gmail signs you out, such as after Google revokes access, your primary Bot tells you in its chat and offers to reconnect. [MULTI-BOT/BILLING]
- `(L1186)` After you connect your first app, the Bot offers one more that pairs with it, such as Google Calendar after Gmail.
- `(L1187)` Português (Portugal) joins the app's languages, and Brazilian Portuguese is now labeled Português (Brasil).
- `(L1188)` Right-click an emoji to pin it, and pinned emoji lead your quick reactions.
- `(L1189)` Page owners can delete a Page from the Library, which removes it for everyone it was shared with.
- `(L1190)` Order Concierge and Deal Watcher templates track your orders, refunds, and returns, and watch prices and coupons, never buying without your OK.
- `(L1191)` Bots can update a saved Vault entry's name, hint, and card details for you.
- `(L1192)` Custom MCP servers that use a private certificate authority work once you approve that authority.
- `(L1193)` In a DM with a Team Bot, teammates can have it message other Team Bots they can use. [Teams] [MULTI-BOT/BILLING]
- `(L1194)` In Slack, Team Bots can edit messages they posted and remove reactions they added. [Teams] [MULTI-BOT/BILLING]
- `(L1195)` Team admins can limit Bot sharing to admins, and share controls then say Your admin has disabled Bot sharing. [Teams] [MULTI-BOT/BILLING]
- `(L1196)` Enterprise audit logs record changes to a team's trusted CA certificates. [Enterprise]

**Improved**
- `(L1199)` Grok Bot has a new typeface for text and code, including on Pages.
- `(L1200)` A Bot's working status is a short phrase in your language, in the app and in Slack.
- `(L1201)` Connector buttons say Connect everywhere, a signed-out connector shows Not connected, and Your plugins offers Reconnect for one that stopped working.
- `(L1202)` In Connect Apps, Add installs a plugin and opens its sign-in in one click, and Add and Uninstall finish as soon as they're saved.
- `(L1203)` Plugins show Connecting… while you sign in and Connected once you're done.
- `(L1204)` Auto-review lets through more private actions you can undo without an approval card, and keeps an approval when only your open tabs change.
- `(L1205)` Background work you start in your own words no longer asks for Auto-review approval to start.
- `(L1206)` Auto-review approval cards stay open for 30 minutes instead of 10, in the app and in Slack.
- `(L1207)` Settings has a Permissions section that lists Auto-review rules under Always Ask and Allow without Asking, each with its own Add Rule button.
- `(L1208)` Auto-review rule cards in chat show each rule as a sentence and name any older Allow rule removed to make room.
- `(L1209)` Approval cards name a connector by its service, adding the account when two accounts share a name.
- `(L1210)` Dictation writes words into the message box while you're still speaking.
- `(L1211)` Email draft cards have a Discard button again, so you can drop a draft without sending it.
- `(L1212)` Section headings in Settings, such as Appearance, now have Copy link too, not just individual settings.
- `(L1213)` The command palette shows each Bot's latest message and link text instead of markdown, and on a Mac moves with Ctrl-N and Ctrl-P.
- `(L1214)` The dock badge counts unread conversations instead of unread messages.
- `(L1215)` Wide tables show scroll arrows when you hover over them.
- `(L1216)` Vault entries have a Hints field that tells Bots when to use each one.
- `(L1217)` Saved addresses, phones, and emails appear together as Contact info in the Vault, and one contact can hold several emails and phone numbers.
- `(L1218)` Bots try your saved Vault logins and cards before a password manager or another way to pay.
- `(L1219)` The Vault lists the Bot's own email first, and editing a saved login shows the password masked, with Remove on the form.
- `(L1220)` When an app you ask for isn't installed, the Bot checks the plugin catalog and links the app's page in Connect Apps.
- `(L1221)` When the Bot hands you its computer to sign in to sites like Google, GitHub, or QuickBooks, it offers their connector, and connecting ends the handoff.
- `(L1222)` When an app connects without a sign-in, the Bot carries on with your task in the same reply.
- `(L1223)` The Bot removes or renames a connector only when you name that change yourself.
- `(L1224)` A plugin's accounts row says when a sign-in is waiting or didn't finish.
- `(L1225)` When you name an app in Chinese, Japanese, or Korean, plugin search finds it by those words or retries with its English name.
- `(L1226)` Slack message drafts show a formatted preview and who the message notifies, and warn you when Slack can't confirm the channel.
- `(L1227)` In Slack, the Bot checks what a reply is answering before acting, and in DMs it answers follow-ups in their thread.
- `(L1228)` In shared Slack conversations, the Bot checks each post against who can read it before sending.
- `(L1229)` Someone who DMs a Bot in Slack without a linked account gets one Connect Slack account notice.
- `(L1230)` When a safety filter stops a computer task, the Bot tries again on another model before asking you to do that step.
- `(L1231)` Browser screenshots the Bot saves keep their full size, including tall pages, instead of a smaller copy.
- `(L1232)` Keys that apps on the Bot's computer store in the system keyring, such as Okta Verify's, now survive when the computer is recreated.
- `(L1233)` The Bot pays in a set order instead of asking which wallet to use, and offers Link one-time cards only in the US and Canada.
- `(L1234)` Asked what happens if an order goes wrong, the Bot cites only protections it has read and doesn't promise refunds.
- `(L1235)` When X Money isn't set up on your X account, the Bot links the Money tab on X.
- `(L1236)` When you ask a Bot to schedule something and no calendar is connected, it offers Google Calendar first, or Outlook Calendar if you use Outlook.
- `(L1237)` When your plan doesn't include routines, the Bot names the plan that does. [MULTI-BOT/BILLING]
- `(L1238)` Every email a Bot sends from its own address to one other person now includes a one-click unsubscribe, not just the first.
- `(L1239)` Bots no longer send email to addresses that have permanently bounced.
- `(L1240)` Follow-ups to a running cloud agent the Bot started reach it right away.
- `(L1241)` Pictures on a Page fade in, and broken ones show their description.
- `(L1242)` File icons in chat and the Library have a new design.
- `(L1243)` Opening or closing the details pane slides the chat along with it.
- `(L1244)` Dialogs share consistent widths, and Connect Apps and the keyboard shortcuts sheet are wider.
- `(L1245)` With several apps connected, the sidebar footer folds Connect apps into an icon beside your name and no longer flashes open at launch.
- `(L1246)` Settings shows a single banner for combining your subscriptions into one plan. [MULTI-BOT/BILLING]
- `(L1247)` Plugins a team admin wouldn't allow show Disabled by team admin. [Teams]
- `(L1248)` Team admins choose whether members can publish Bot templates publicly, only to the team, or not at all. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L1251)` 1Password fills recover from more problems, such as a sleeping extension or an expired approval, and the Bot continues as soon as you approve.
- `(L1252)` On Windows and Linux, the Bot notices an installed 1Password app and can offer to connect it.
- `(L1253)` A message the server already accepted stays delivered, and Resend on one marked Not delivered yet sends it.
- `(L1254)` The chat stays steady while you scroll past tables and links or after zooming, and dragging a selection past a wide table scrolls it.
- `(L1255)` Desktop notifications close once you read the reply or the Bot stops waiting, and use the Bot's current name.
- `(L1256)` Answered questions stay answered, and unread counts no longer jump back.
- `(L1257)` Opening a chat shows its messages even when marking it read fails.
- `(L1258)` Images you send no longer flash gray after uploading, and camera photos keep their upright size.
- `(L1259)` In a long chat, two messages sent a moment apart both get answers.
- `(L1260)` When one of your Bots wakes another to do work, the second Bot's questions come to the chat where you asked. [MULTI-BOT/BILLING]
- `(L1261)` Saved logins and cards fill more reliably, including on subdomains and online store checkouts, and stay out of unrelated fields.
- `(L1262)` Importing passwords from a CSV file skips each login's notes so long ones don't block it, and a full Vault says how many didn't fit.
- `(L1263)` Background work stops calling a connector that signed you out and tells you to reconnect it.
- `(L1264)` Connect cards appear only when a connector says you need to sign in, not for other errors.
- `(L1265)` Connect cards keep waiting while your newest sign-in page is open, and a refused sign-in sends you back to Grok Bot with the reason.
- `(L1266)` Connector sign-ins can finish up to an hour after you start them.
- `(L1267)` When Google throttles requests, Google apps stay connected and the Bot says to try again later instead of asking you to reconnect.
- `(L1268)` A Google account without Gmail stays connected, and the Bot asks for an account that has Gmail.
- `(L1269)` Adding a second Gmail or Google Drive account opens Google's account picker, and removing one account leaves the others in place.
- `(L1270)` Gmail replies quote the original so Gmail folds the thread, signature logos stay inline, and failed Gmail reads and sends retry.
- `(L1271)` Ask first and Block rules for Gmail searches and reads hold even when the Bot calls them by another name.
- `(L1272)` Signing in from a connect card resumes the Bot for more apps, such as QuickBooks, Zoho, and Workday, and for teammates on a Team Bot. [MULTI-BOT/BILLING]
- `(L1273)` Jira and Confluence requests find your site on the first try.
- `(L1274)` Vercel runtime log requests that reach past your plan's retention return the logs it keeps.
- `(L1275)` A connector whose server refuses registration shows Error instead of a sign-in that can't work.
- `(L1276)` A connector access card that expires or is interrupted says so, and the Bot knows the action didn't run.
- `(L1277)` When background work needs one of your apps, the Bot asks with an allow card in the app, or Allow once and Skip in Slack.
- `(L1278)` In Slack, people without a linked Grok Bot account can't use the owner's logins or private data through the owner's Bot.
- `(L1279)` In Slack, a Bot can still read its thread and channels when a Slack connector is also connected or connector lookup fails.
- `(L1280)` In Slack, a message the Bot sends without naming a conversation posts once, in the current conversation.
- `(L1281)` After a failed Slack turn, a retry reads the whole thread.
- `(L1282)` Slack routines that listen for messages see images on the message that started them.
- `(L1283)` Settings and sidebar changes that can't be saved go back to the saved state, and folder changes from two devices no longer overwrite each other.
- `(L1284)` When usage can't load, Usage & Billing keeps the last reading with Try again, even after a relaunch. [MULTI-BOT/BILLING]
- `(L1285)` When an update is ready while a Bot is working, Grok Bot offers Stop and Update.
- `(L1286)` A Bot's template skills show under Private skills, labeled From template.
- `(L1287)` Links to Grok Bot inside a Page open in the app, and a Page opened from the Library shows a save made while it loaded.
- `(L1288)` After you're removed from a team, your personal Pages show in the Library again.
- `(L1289)` Teammates see Pages shared with the team in a Team Bot's Library, under Shared with your team. [Teams] [MULTI-BOT/BILLING]
- `(L1290)` Mentions of Bots with names longer than one word open that Bot.
- `(L1291)` Names, titles, and instructions cut at a length limit no longer split an emoji.
- `(L1292)` The full-screen media viewer's title follows the item on screen.
- `(L1293)` The computer view leaves Waking up once the screen is ready.
- `(L1294)` Taking over the Bot's computer to sign in with a security key opens the security key prompt.
- `(L1295)` The Bot's computer stays up when memory runs low and recovers faster after a crash, so fewer turns end on Couldn't Reach Grok Bot's Computer.
- `(L1296)` Commands on the Bot's computer that wait for input, such as package install prompts, finish instead of hanging.
- `(L1297)` The Bot's browser keeps site logins after its last window closes, and Apple ID sign-in forms fill correctly.
- `(L1298)` With Route traffic through this computer on, plain http pages load, and the Bot says when your computer goes offline.
- `(L1299)` Commands a Bot runs on your computer keep going while a file copies to it.
- `(L1300)` Commits a cloud agent makes keep your co-author line.
- `(L1301)` Reconnect on X Money starts a fresh sign-in.
- `(L1302)` The time zone picker includes Europe/Kyiv.
- `(L1303)` In right-to-left languages, full-screen viewer close buttons sit clear of the window controls.
- `(L1304)` White connector logos stay visible in the light theme.
- `(L1305)` After an account merge, an account with no Bots sees Meet Grok Bot. [MULTI-BOT/BILLING]
- `(L1306)` Going Back from a plugin whose sign-in you didn't finish shows Connect again instead of Reconnect.
- `(L1307)` The Cumulative Spend chart scales to the spend it shows. [Enterprise] [MULTI-BOT/BILLING]
- `(L1308)` Linked teammates on a Team Bot use their own connectors and memory. [Teams] [MULTI-BOT/BILLING]
- `(L1309)` A Team Bot that acknowledges a request without answering follows up with the answer. [Teams] [MULTI-BOT/BILLING]
- `(L1310)` A published Team Bot no longer says everyone on the team can use it. [Teams] [MULTI-BOT/BILLING]
- `(L1311)` Share on a Team Bot's team access card gives the team access. [Teams] [MULTI-BOT/BILLING]
- `(L1312)` In a teammate's 1:1 with a Team Bot, notes about them saved in another chat carry over. [Teams] [MULTI-BOT/BILLING]
- `(L1313)` In a teammate's own chat with your Team Bot, computer permission buttons are disabled. [Teams] [MULTI-BOT/BILLING]
- `(L1314)` On a Team Bot, a teammate whose app account has a label can sign in from the connect card. [Teams] [MULTI-BOT/BILLING]
- `(L1315)` Team Bots follow the skill guide of a connector a teammate allowed. [Teams] [MULTI-BOT/BILLING]

#### 3. Grok Bot 0.75.8 — Oct 24, 2026 — Auto-review rule cards and smarter connectors *(Includes 0.75.6 and 0.75.7)*
*(Source L1317; 19 items: 1 New, 9 Improved, 9 Fixed)*

**New**
- `(L1323)` In the app, a Bot can offer to add, change, or remove one of your Auto-review rules on a card you confirm.

**Improved**
- `(L1326)` Auto-review takes a second look before showing an approval card, so fewer safe actions need one.
- `(L1327)` A Bot's status line shows up right after you send, even for quick replies.
- `(L1328)` When background work finishes, the Bot completes what you asked, including steps you said to take once it was done, and says what it would do next instead of acting on its own or on another agent's approval.
- `(L1329)` Auto-review no longer counts a Bot saving or editing one of its routines as risky by itself.
- `(L1330)` Auto-review approval cards in Slack describe the action, as they do in the app.
- `(L1331)` Scheduling uses the calendar you've connected, Google Calendar or Outlook Calendar, and offers to connect one only when neither is.
- `(L1332)` In a chat only you can see, a Bot reads your own private files without asking first.
- `(L1333)` When a Bot installs a plugin while working, it can use the plugin's skills right away.
- `(L1334)` People not on a Team Bot's share list, including teammates, no longer have access to it until an owner shares it with them. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L1337)` When a connector such as X adds tools or fields, Bots can use them without you reconnecting it.
- `(L1338)` A connector whose sign-in expired shows Authenticate in the app instead of Connected, matching what the Bot says.
- `(L1339)` Images a connector returns as files reach the Bot as images, and other binary files are no longer read as garbled text.
- `(L1340)` X Money connects in one tap for more X accounts, and if it can't connect yours, the Bot says so instead of offering a sign-in.
- `(L1341)` When a Bot posts to Slack for you, such as from a routine, your phone isn't notified and its unread badge doesn't go up.
- `(L1342)` In Slack, when a safety check blocks a Bot's reply, the Bot says so and suggests trying a different message.
- `(L1343)` For most accounts, with Route traffic through this computer on, the connection comes back as soon as the Bot's computer wakes.
- `(L1344)` A Team Bot's routines can read Slack channels you and the Bot are both in, instead of refusing every read. [Teams] [MULTI-BOT/BILLING]
- `(L1345)` When a Team Bot edits one of its own Slack messages, the message shows a muted (edited) label. [Teams] [MULTI-BOT/BILLING]

#### 4. Grok Bot 0.75.5 — Oct 23, 2026 — Vault, email forwarding, and fewer approval cards *(Includes 0.75.3 and 0.75.4)*
*(Source L1347; 25 items: 4 New, 11 Improved, 10 Fixed)*

**New**
- `(L1353)` Bots can save your logins, cards, and contact info to a Vault in Settings and fill them in to sign in or check out.
- `(L1354)` Bots can forward an email from their own inbox with its original formatting, images, and attachments.
- `(L1355)` Bots record who asked for each message they post in Slack, so anyone in the thread can ask who requested it.
- `(L1356)` For Halloween, you can give a Bot a pumpkin shape when you create it or change its avatar.

**Improved**
- `(L1359)` Auto-review asks less often for an action you asked for in your own words.
- `(L1360)` After you deny an approval card, the Bot stops and doesn't try that action again until you send another message.
- `(L1361)` Emails and Slack messages you ask a Bot to send go out once Auto-review allows them, while sends on routine and other turns still wait as drafts.
- `(L1362)` When the Bot hands you its computer to sign in to a site that has a connector, it also offers that connector's connect card.
- `(L1363)` Asking a Bot about your X account connects X through your linked X account, even if you removed the X plugin.
- `(L1364)` Connecting X also connects X Money through the same account, and asking about your X Money balance, activity, or card installs X Money.
- `(L1365)` Your routines can run up to 300 times an hour in total instead of 100, and each routine up to 200 times.
- `(L1366)` With Route traffic through this computer on, Settings shows how many sites were blocked because they resolve to a private or VPN address.
- `(L1367)` Teammates in their own DM with a Team Bot can react to messages, quote with Add to chat, and answer cards. [Teams] [MULTI-BOT/BILLING]
- `(L1368)` Team Bots name connectors as your plugin list does, such as Google Slides, when they ask to use one or say whose they used. [Teams] [MULTI-BOT/BILLING]
- `(L1369)` If your Grok Business seat doesn't cover Grok Bot yet, the usage limit message says to ask your Grok Business admin to connect your team. [MULTI-BOT/BILLING]

**Fixed**
- `(L1372)` Auto-review falls back to an approval card less often, retrying a check that fails and reviewing long chats instead of stopping.
- `(L1373)` Auto-review no longer waves through an action your request said to stop before, such as sending a message you asked only to draft.
- `(L1374)` Asking a Bot about your X followers gets a plain answer that X doesn't offer it, instead of a browser sign-in to X.
- `(L1375)` After an account merge, you keep managing the Bots you created and can share them with your team. [MULTI-BOT/BILLING]
- `(L1376)` Plugins with several servers, such as Salesforce, show each server as its own row, so you can see and sign in to every one.
- `(L1377)` In Slack, Bots answer thread replies that were also sent to the channel, as they do other thread replies.
- `(L1378)` On a Team Bot's Share this Bot card, someone who manages the Bot through a group sees their role as Manager. [Teams] [MULTI-BOT/BILLING]
- `(L1379)` Work a Team Bot hands off in a shared chat can use the connectors you allowed, and its reply says whose connector it used. [Teams] [MULTI-BOT/BILLING]
- `(L1380)` When a Team Bot's routine replies in a Slack thread, the Bot follows the thread and answers later replies without an @mention. [Teams] [MULTI-BOT/BILLING]
- `(L1381)` After you reset a chat whose first message was blocked, new messages get replies instead of an error.

#### 5. Grok Bot 0.75.2 — Oct 22, 2026 — Pages, new chat cards, and video creation *(Includes 0.72.0, 0.72.1, 0.73.0, 0.73.1, 0.74.0, 0.75.0 and 0.75.1)*
*(Source L1383; 77 items: 24 New, 26 Improved, 27 Fixed)*

**New**
- `(L1389)` Bots can build Pages, such as reports, memos, and dashboards, that you edit together or have the Bot keep up to date.
- `(L1390)` Bots can create videos from a description or from an image you share.
- `(L1391)` You can pin Library pages, files, and links to a Pinned section that stays at the top and syncs across your devices.
- `(L1392)` The dashboard's Pages section lists the Pages you've shared, where you can unshare or delete them.
- `(L1393)` Hovering over or focusing a Library row shows a preview with who sent the item, when, and who can see a Page.
- `(L1394)` Bots can pay with Shop Pay, through Shop checkout where a store accepts it and with a one-time Shop card elsewhere.
- `(L1395)` You can connect X Money in one tap from a chat, the connector page, or checkout, after signing in to X if no X account is linked.
- `(L1396)` Page owners can share a Page with their whole organization or with another team in it. [Teams]
- `(L1397)` Team admins can limit who can share Pages with everyone on the team. [Teams] [MULTI-BOT/BILLING]
- `(L1398)` Team admins can turn on link previews that show a Team Bot's name, description, color, and shape wherever its link is posted. [Teams] [MULTI-BOT/BILLING]
- `(L1399)` A keyboard shortcuts sheet opens with ⌘/ and from Help, the profile menu, and the command palette.
- `(L1400)` Typing > at the start of a composer line starts a block quote, and Backspace at the start of a quoted line lifts it back out.
- `(L1401)` You can reorder attachments in the composer by dragging them or by pressing Alt with the arrow keys.
- `(L1402)` You can connect Zoho CRM and choose your account's regional data center before you sign in.
- `(L1403)` Team admins can upload a team icon, shown in workspace selectors and on Team Bots. [Teams] [MULTI-BOT/BILLING]
- `(L1404)` Team Bot owners and managers can let collaborators create routines from Configure. [Teams] [MULTI-BOT/BILLING]
- `(L1405)` Pages can capture the pointer and fill the screen.
- `(L1406)` The GitHub connector can list your repositories, compare commits, list a pull request's commits, and read branch and issue comments.
- `(L1407)` The built-in Gmail connection can attach files to drafts and sends, reply all, add a note when forwarding, and set label colors.
- `(L1408)` Bots can create, update, or delete several Google Calendar events in one step, and edited events no longer shift to a different time.
- `(L1409)` Routines can read the Bot's inboxes.
- `(L1410)` A task the Bot hands off can create images and videos for the chat.
- `(L1411)` A shared Team Bot's welcome in a team or group chat includes a Chat with me link, and an owner-only Bot greets only its owner. [Teams] [MULTI-BOT/BILLING]
- `(L1412)` Enterprise team admins can permanently delete a member's Grok Bot data from Manage Member Computers and Data in Security & Compliance, or through the Admin API. [Enterprise] [MULTI-BOT/BILLING]

**Improved**
- `(L1415)` Cards in chat have a new design, from approvals and questions to files, links, and tables.
- `(L1416)` The Bot details pane is one column, with a profile you click to edit above Media, Computer, and Routines tabs.
- `(L1417)` Voice calls can draw on your earlier calls and recent chat with the Bot.
- `(L1418)` The Bot opens links before sending them and leaves out broken ones.
- `(L1419)` Auto-review approval cards describe the action in one sentence, name the app with its logo, and flag irreversible or sensitive changes.
- `(L1420)` When you name a service, the Bot shows that connector's connect card in its first reply.
- `(L1421)` When a connector signs you out or rejects a sign-in, the Bot says why, such as a restricted Google account, and how to fix it.
- `(L1422)` When a routine hits a signed-out connector, the chat shows that connector's Reconnect card, at most once a day.
- `(L1423)` Before a browser or desktop task that takes a few minutes, the Bot tells you it will take a while.
- `(L1424)` If you already shared a password or code in the chat, the Bot uses it instead of refusing to continue.
- `(L1425)` Pull requests, issues, and repositories mentioned in replies are links.
- `(L1426)` When the Bot asks how to pay, you choose on a card.
- `(L1427)` What a personal Bot saves to memory in one chat is remembered in all your chats with it, and only you can change it.
- `(L1428)` Deleting a Bot permanently erases its conversations, memory, routines, and attachments, and removes its Slack app.
- `(L1429)` The first email a Bot sends to someone new includes a one-click unsubscribe link. <!-- allow-word: glossary -->
- `(L1430)` In Slack, asking the Bot to investigate, research, or check something gets a researched answer instead of a quick reply.
- `(L1431)` Deleting your account first lists what you'd lose, and linking an already unified Grok account offers to merge into it instead of failing.
- `(L1432)` Source links in replies show as compact citation chips, and company names as ticker pills.
- `(L1433)` Number columns in chat tables line up on the decimal point, with header sublines, summary rows, and footnotes.
- `(L1434)` Files you send show as cards with their type, name, and size, and captioned images offer Copy and Download on hover.
- `(L1435)` Your reactions show the moment you tap them, and the message no longer shifts under your pointer.
- `(L1436)` The Library opens faster for people with many Team Bots. [MULTI-BOT/BILLING]
- `(L1437)` Team Bots shared with you open straight to their saved conversation. [Teams] [MULTI-BOT/BILLING]
- `(L1438)` Browser sign-in waits up to 20 minutes and offers Copy link, and Reopen link resumes the same sign-in instead of starting over.
- `(L1439)` Connect Apps shows each plugin's own logo, and setting up a plugin with your own OAuth client lists the callback URLs to register.
- `(L1440)` A webhook routine's menu shows its URL and key, and the key stays hidden until you reveal it.

**Fixed**
- `(L1443)` Scrolling back quickly through a long chat no longer stalls before older messages load.
- `(L1444)` Search results from further back in a chat open on the right message, even right after launch.
- `(L1445)` Desktop notifications show Bot replies as plain text with full links, and skip replies you already read on another device.
- `(L1446)` Voice calls survive network drops and crashes, pick your microphone back up when it reconnects, and the Bot can answer while you're muted.
- `(L1447)` Pressing Enter once while recording a voice note sends it.
- `(L1448)` Keyboard shortcuts, including ⌘F and the command palette, work while a Page is open, and the palette no longer closes the Page.
- `(L1449)` Pressing Back while a Page is open closes the Page and stays on its Bot, instead of jumping to the Bot you viewed before.
- `(L1450)` A Page's Share menu shows its current visibility, even after it changed on another device or the dashboard.
- `(L1451)` When a message can't be saved, the app says whether your computer is out of disk space.
- `(L1452)` The desktop app connects directly unless you've turned on a system proxy, which fixes loading behind some corporate proxies.
- `(L1453)` When sign-in can't connect, the app asks you to check your connection instead of saying it stopped waiting for your browser.
- `(L1454)` A new or reinstalled desktop app skips onboarding for an account that already finished it.
- `(L1455)` Typing a follow-up leaves an open question card unanswered instead of answering it.
- `(L1456)` Bot names mentioned with @ in a reply open that Bot's chat.
- `(L1457)` Turning a Bot's tool on or off applies the state you saw, so an outdated list can't turn a blocked tool back on.
- `(L1458)` When creating a Bot or publishing a Bot template is refused, the app shows the reason.
- `(L1459)` Page cards and titles update as soon as the Bot renames a Page, and older Page cards open its latest version.
- `(L1460)` Connect Apps waits longer for your plugins instead of showing Couldn't refresh, and built-in plugins no longer offer an Uninstall that failed.
- `(L1461)` Buying credits, turning on auto top-up, and saving a spend limit show a confirmation or an error in the desktop app. [MULTI-BOT/BILLING]
- `(L1462)` Reactions and card answers you add while a Bot is working stay after its turn ends.
- `(L1463)` An approval you don't answer in time leaves a chat line that names what expired.
- `(L1464)` Large Google Slides edits update the live deck.
- `(L1465)` Emails a Bot sends through Gmail show your name and the signature saved for that address, and reply drafts stay in their thread.
- `(L1466)` Bot pictures larger than about 3 MB now save.
- `(L1467)` A routine's result still reaches you if you send a message before the Bot finishes handing it off.
- `(L1468)` Pausing and resuming a routine keeps your last choice, even when you tap from two devices.
- `(L1469)` After an account merge, the remaining account keeps its Grok Bot email inbox and connector settings. [MULTI-BOT/BILLING]

#### 6. Grok Bot 0.71.2 — Oct 14, 2026 — Smarter notifications and larger file attachments *(Includes 0.71.0 and 0.71.1)*
*(Source L1471; 102 items: 6 New, 24 Improved, 72 Fixed)*

**New**
- `(L1477)` Bots can send from a tagged form of their email address, like name+shop@, and a routine on that tag runs only for its mail.
- `(L1478)` Forms a Bot asks you to fill in can arrive with known fields filled in, and you can edit them before you submit.
- `(L1479)` While a paid account merge is still moving this account's data, Settings shows Your accounts are being merged, with Contact Support if it runs long. [MULTI-BOT/BILLING]
- `(L1480)` Team admins can turn off Messaging between Bots under Bot capabilities on the dashboard, so members' Bots can't message or hand work to other Bots. [Teams] [MULTI-BOT/BILLING]
- `(L1481)` Enterprise team admins can recreate, terminate, or delete members' Grok Bot computers from Manage Bot Computers on the dashboard or through the Admin API. [Enterprise] [MULTI-BOT/BILLING]
- `(L1482)` When a Bot's computer runs low on disk, the Bot tells you once, names the biggest files, and deletes them only if you agree.

**Improved**
- `(L1485)` While you use Grok Bot on a Mac or Windows PC, Bot replies and questions notify you there instead of your phone.
- `(L1486)` You can attach files up to 250 MB and videos up to 1 GB, and the Bot says when a video is too large to watch.
- `(L1487)` One message can carry up to 20 attachments instead of 6, and a notice says how many weren't added past the 200 MB total.
- `(L1488)` Images a Bot creates or captures, and files from cloud agents it started, load in the chat while its computer is asleep.
- `(L1489)` If a voice chat's connection drops, the call reconnects and continues the same conversation instead of ending.
- `(L1490)` Bots can use up to 200 skills from your installed plugins instead of 24, so skills from plugins you add are no longer left out.
- `(L1491)` When a Bot's computer is asleep, clicking the Computer is asleep preview wakes it in place, replacing the separate Wake button.
- `(L1492)` Grok Bot opens while the Bot's computer is still starting, instead of waiting behind a full-window Setting up Grok Bot's computer screen.
- `(L1493)` Sending while the Bot's computer wakes no longer shows Waiting to send… under your message or Waking your computer… in the message box.
- `(L1494)` Bots can archive, move, delete, flag, or mark many Outlook messages as read or unread in one step instead of one at a time.
- `(L1495)` At checkout, Bots use card details or photos you send in chat, asking only for missing fields or a verification code in a Secure Form.
- `(L1496)` When GitHub can't see a repository, the Bot stops retrying and gives you a link to the GitHub page where you grant access.
- `(L1497)` Bot searches on X with date limits, minimum likes or reposts, or filters X doesn't support now return posts instead of being rejected.
- `(L1498)` When a Bot asks you to choose with a question card, it no longer repeats the question and options in a message beside it.
- `(L1499)` Email drafts from a Bot's own address show attachments as file cards, marked when they can't be sent, changed since attached, are too large, or weren't scanned.
- `(L1500)` Merging accounts finishes when both accounts have files on the Bot's computer, keeping both sets and adding (from transferred account) to clashing file names.
- `(L1501)` In Team Bot Slack setup, Connect goes straight to Slack, Awaiting admin approval offers Resubmit, and a denied request shows when it was denied. [Teams] [MULTI-BOT/BILLING]
- `(L1502)` When a Team Bot asks to use your connected account, the card explains the access covers only your own messages and others can't use it. [Teams] [MULTI-BOT/BILLING]
- `(L1503)` Captions in the full-screen image viewer show formatting and clickable links, and images keep their size as you page between them.
- `(L1504)` In a Bot's info pane, the name reads as plain text until you hover or click to rename it, and screen readers announce it as editable.
- `(L1505)` On approval cards, the rule under labels such as Paused by your Ask first rule shows as plain text, without a box or quotation marks.
- `(L1506)` Animated Bot avatars in the sidebar and a chat's activity line move more smoothly.
- `(L1507)` When GitHub isn't connected, the Bot offers a single Connect GitHub action instead of listing every GitHub tool.
- `(L1508)` A voice call from your phone wakes the Bot's sleeping computer, so the Bot can work with what you said after the call.

**Fixed**
- `(L1511)` While the Bot's computer is asleep, Grok Bot keeps what it loaded and says Your computer is asleep instead of showing Couldn't refresh or connection errors.
- `(L1512)` When the Bot's computer updates, a working Bot reconnects to the new computer and keeps going.
- `(L1513)` When the Bot's computer fails to wake, the Bot says it couldn't start instead of retrying as if it were still starting up.
- `(L1514)` Images and files a Bot shares from its computer still load in the chat when the app can't fetch them from that computer directly.
- `(L1515)` Opening a file right after you send it shows its contents instead of File unavailable.
- `(L1516)` When the server fails an attachment upload, Grok Bot says Couldn't upload an attachment and keeps your draft, instead of asking you to check your connection.
- `(L1517)` When your computer sleeps, Bots treat it as disconnected within two minutes and say so right away, instead of waiting for commands to time out.
- `(L1518)` After a Wi-Fi, VPN, or other network change, Bots can run tasks on your computer right away instead of finding it unreachable.
- `(L1519)` Commands a Bot runs on your computer keep going through brief connection stalls and long waits instead of failing as temporarily unreachable.
- `(L1520)` If work is meant for one of your computers that's offline, the Bot tells you instead of running it on another computer without asking.
- `(L1521)` Background jobs a Bot starts on your Mac, such as a local server, keep running after the command returns.
- `(L1522)` Plugin and Auto-review settings changes keep reaching the Bot's computer after Grok Bot reconnects, instead of stalling until a restart.
- `(L1523)` When a Bot asks to wait on a command longer than the time limit, it's told the limit right away instead of timing out.
- `(L1524)` When a safety check blocks a Bot's reply, the chat shows Blocked by a safety check and Try a different message instead of a generic error.
- `(L1525)` Tables in Bot replies stay within the reply's width and scroll sideways when they need more room.
- `(L1526)` Attachments in one message that share a file name are numbered, such as report.pdf (2), so you can open or remove the right one.
- `(L1527)` On Windows, pasting text copied from a list into the message box keeps it inline instead of splitting it into extra paragraphs.
- `(L1528)` On Windows and Linux, text copied from a chat pastes into other apps with non-English characters and curly quotes intact.
- `(L1529)` Opening Grok Bot to a restored chat no longer flashes a Couldn't refresh bar above the message box.
- `(L1530)` Switching accounts or signing back in shows the app's loading frame instead of a blank white window.
- `(L1531)` Switching accounts while a queued message is canceled or refused no longer puts its text and attachments in the other account's message box.
- `(L1532)` Accounts without Grok Bot access finish setup and see just the access notice, without setup or load errors.
- `(L1533)` When the Bot you had open is deleted on another device, Grok Bot opens another of your Bots instead of an empty pane.
- `(L1534)` Deleting several Bots at once still deletes the rest when one fails, and the alert names only the Bot that failed. [MULTI-BOT/BILLING]
- `(L1535)` Sidebar section changes that can't be saved stay put with Can't reach your computer and Retry, then save once your computer is reachable.
- `(L1536)` In the collapsed sidebar, a Bot list that can't load shows a warning icon with retry instead of text squeezed letter by letter.
- `(L1537)` The full-screen computer view no longer shows a cut-off snippet of a subagent's instructions or a Couldn't load subagents line.
- `(L1538)` When a Bot's routines fail to load, Couldn't load routines appears inside the Routines section of its details pane.
- `(L1539)` With the details pane open and no Bot selected, a failed primary Bot load shows Couldn't load and Try again. [MULTI-BOT/BILLING]
- `(L1540)` When a Bot's skills can't be loaded, the @ menu no longer shows a Couldn't load skills row.
- `(L1541)` The sidebar's number shortcut badges no longer stay on screen after you change zoom with Cmd or Ctrl.
- `(L1542)` In the collapsed sidebar, the More unreads button is a circle with its arrow centered.
- `(L1543)` When you drag Bots or sections in the sidebar, screen readers announce their names and where they land.
- `(L1544)` Screen readers announce a Bot's reply even when it arrives after the announcement that the Bot stopped.
- `(L1545)` When you Tab to a link and its preview card opens, keyboard focus moves into the card.
- `(L1546)` When a Bot changes a routine while the app is briefly disconnected, the Routines list updates once it reconnects, without a reload.
- `(L1547)` After onboarding creates your primary Bot, the Introducing your primary Bot chooser no longer asks you to pick one again. [MULTI-BOT/BILLING]
- `(L1548)` After you answer a request to use your computer, the Bot's sidebar row shows Allowed, Denied, or Expired instead of Permission required.
- `(L1549)` When you pause and keep talking in a voice chat, the transcript extends your line instead of repeating it, and leaves out noise tags.
- `(L1550)` Connector calls no longer time out after one minute: they wait up to two minutes for a reply, and longer while the connector reports progress.
- `(L1551)` Bots see the full parameters of tools on connectors from Grok, so they call those tools correctly instead of guessing.
- `(L1552)` Bots hit X's rate limit less often when searching X or reading posts, and a rate-limited call no longer counts toward your X read limit.
- `(L1553)` Bots work with a specific Stripe customer, invoice, subscription, or payment on the first try instead of hitting a missing parameter error.
- `(L1554)` Stop also ends a Bot's background subagents, so their results no longer wake the Bot afterward, and their pending approval cards expire.
- `(L1555)` When you hand the Bot's computer back with I'm done or Skip, the Bot posts its answer in the chat instead of sometimes staying silent.
- `(L1556)` Scripts a Bot runs in its browser no longer fail over extra or out-of-range settings, so browser tasks finish more often.
- `(L1557)` Secure Form fills fields on more websites, including inside embedded frames from other sites, instead of leaving them empty.
- `(L1558)` When a routine needs to sign in to a site, it asks you in chat at that step instead of quietly stopping.
- `(L1559)` Bots ask for logins and other multi-field details on one Secure Form instead of a secret request card that holds a single value.
- `(L1560)` Screenshot, computer, and browser actions keep working when you haven't connected 1Password, instead of failing on a saved-login check.
- `(L1561)` Messaging from another time zone updates the zone the Bot uses for schedules and reminders right away, unless you chose one under Timezone in Settings.
- `(L1562)` Bots with any shape the avatar editor offers, such as sparkle or star, can be shared as templates without the Bot changing its look.
- `(L1563)` Emails that arrive in a Bot's own inbox keep each link's web address, so the Bot can open verification and sign-in links.
- `(L1564)` Email sent to a Bot's own address arrives even when its subject, sender address, or thread references are very long.
- `(L1565)` After you choose Disable drafts for a Bot, it sends email from its own address right away, without a draft card.
- `(L1566)` After a Bot claims an email address, opening Email or Plugins shows it as Connected instead of still offering Connect.
- `(L1567)` When you allow a Team Bot to use one of your plugins, its tools work right away instead of the Bot failing to find them. [Teams] [MULTI-BOT/BILLING]
- `(L1568)` Plugins on a Team Bot use the settings your team admin entered, such as a Datadog site, when the Bot has none of its own. [Teams] [MULTI-BOT/BILLING]
- `(L1569)` A Team Bot still named New team bot with no description shows Draft, not Published to your team, until you rename it or add a description. [Teams] [MULTI-BOT/BILLING]
- `(L1570)` Grok Bot works under your selected team even when another team you're on uses Privacy Mode (Legacy), as long as the selected team doesn't.
- `(L1571)` Account merges that move many Bots finish in one go instead of failing and showing Your account merge is taking longer than usual. [MULTI-BOT/BILLING]
- `(L1572)` When a downloaded update is withdrawn, Restart to Update goes away and Grok Bot keeps your current version, even when you quit on a Mac.
- `(L1573)` An update download that keeps restarting from the beginning waits between tries and then stops with an error instead of retrying nonstop.
- `(L1574)` When the update server sends a broken response, Settings says The update server returned an invalid response instead of blaming your connection.
- `(L1575)` Restart to Update shows Restarting… and waits up to two minutes for commands a Bot is running on your computer to finish.
- `(L1576)` When an update replaces Grok Bot's files while it runs, reloading or crash recovery relaunches the app instead of showing a blank window.
- `(L1577)` On Linux deb and rpm installs, Update required links the latest package, leading with it when the package repository doesn't have the update yet.
- `(L1578)` On Windows and Linux, opening Grok Bot while it's still quitting reopens it after the quit instead of leaving nothing open.
- `(L1579)` GitHub tools stay available after a connection block and work once you reconnect, without starting a new chat.
- `(L1580)` When Gmail refuses to open a full thread, the Bot still answers from the thread's first message.
- `(L1581)` A connector that still needs Allow keeps its name, so the Bot asks you to allow it instead of saying it can't find it.
- `(L1582)` A Bot keeps its connector tools while its computer is asleep, starting up, or not created yet, instead of losing them for that turn.

#### 7. Grok Bot 0.70.2 — Oct 11, 2026 — Bot email addresses, X search, and in-chat apps *(Includes 0.69.0, 0.69.1, 0.70.0 and 0.70.1)*
*(Source L1584; 67 items: 14 New, 22 Improved, 31 Fixed)*

**New**
- `(L1590)` Bots can claim their own email address and receive mail there, and email they send from it waits for your approval on a draft card.
- `(L1591)` Bots can search X and read posts and profiles without you connecting an X account.
- `(L1592)` Connectors that come with an app, such as Figma, Notion, and Canva, can show it as an interactive card in the chat.
- `(L1593)` Bots can pay with X Money or Stripe Link.
- `(L1594)` Bots can find a Bot template that fits what you describe and link it in the chat.
- `(L1595)` On Mac, View Unread in the View menu shows only Bots with unread messages in the sidebar.
- `(L1596)` Press Cmd+F or Ctrl+F on an open page to search it in a Find in page bar.
- `(L1597)` You can rename a page from its title, and the new name shows everywhere.
- `(L1598)` Shared pages have a title bar with Download, which saves a PDF, plus Try Grok Bot for visitors and Share for the owner.
- `(L1599)` Adding Glean asks for your Glean MCP URL and connects it after you sign in to Glean in your browser.
- `(L1600)` QuickBooks Online is available to connect.
- `(L1601)` Bots can save a web page as a PDF from their browser and send audio files such as MP3, M4A, and WAV.
- `(L1602)` The full-screen video player has a speed menu, and voice calls offer 0.5x speed.
- `(L1603)` Teammates can approve Auto-review requests, including Always allow, from their own direct message with a Team Bot. [Teams] [MULTI-BOT/BILLING]

**Improved**
- `(L1606)` Before an action it can't undo, such as sending, posting, buying, or deleting, a Bot checks your own messages for approval.
- `(L1607)` Browser approval cards describe actions in plain words, such as Open a new tab in Grok Bot's browser, and a saved Allow rule applies the same way on every tool.
- `(L1608)` When more than one account could send an email, the Bot asks which address to use, then tells you the address it sent from.
- `(L1609)` When a sign-in emails a code or link, the Bot reads it from your connected Gmail or Outlook, or its own inbox, instead of asking you.
- `(L1610)` After a bank or brokerage connector returns data, the Bot asks before sharing it anywhere else.
- `(L1611)` Bots acknowledge your message before they start longer work.
- `(L1612)` Reactions sit on the message bubble, the quick row includes your recent emoji, and each person shows only their latest reaction.
- `(L1613)` Reply quotes show the quoted text and jump to the replied message when clicked, and selecting text shows an Add to chat pill.
- `(L1614)` While a Bot works with nothing to report, a 1:1 chat shows just its animated avatar.
- `(L1615)` While attachments upload, your message shows a Sending… bar that fills as the files upload.
- `(L1616)` The full-screen computer view opens in Watching until you press Take control.
- `(L1617)` When a Bot's computer is asleep, the Computer tab shows a Wake button that wakes it in place.
- `(L1618)` Computer settings separate Your computer from the Bot's computer, and Updates shows only app updates.
- `(L1619)` Updates to Grok Bot's computer run without status pills in the sidebar; you see a notice only if one leaves the computer unreachable.
- `(L1620)` After saving a routine, the Bot sums up what it does and who receives the result, and each run delivers there.
- `(L1621)` When you give a Bot a connector link, it installs the matching plugin from the catalog when there is one.
- `(L1622)` Connect Apps lists the most-installed plugins first, search also finds plugins whose description matches, and a search with no results says so.
- `(L1623)` Bots can wait for a background command on their computer to finish, shown as Waiting on results.
- `(L1624)` When GitHub refuses a repository or Vercel a team, the Bot suggests ones it can reach or asks you to reconnect.
- `(L1625)` Adding an MCP server on a private Tailscale network now explains that Grok Bot can't reach it yet and suggests exposing it with Tailscale Funnel.
- `(L1626)` Canvases and documents are both labeled Page.
- `(L1627)` Typing # in the composer no longer opens the pull request picker.

**Fixed**
- `(L1630)` Connector calls fail less often: Bots fix wrongly shaped arguments and accept Notion links and Slack channel names before sending.
- `(L1631)` When a connector rate-limits your account, Bots wait for the retry delay instead of calling it in a loop.
- `(L1632)` With 1Password connected, browser and computer actions retry through brief connection errors instead of stopping.
- `(L1633)` Slack, Gmail, and Outlook drafts retry through temporary rate limits and say if they still couldn't send.
- `(L1634)` Slack messages a Bot drafts no longer turn into one raw code block when sent.
- `(L1635)` Gmail drafts use your default send-as address and add your own signature, not one quoted from someone else.
- `(L1636)` Bot emails with non-English names or subjects no longer bounce, replies to them stay in the same thread, and small images in incoming mail are kept.
- `(L1637)` When Agent email is off for your team or account, the Bot says so instead of calling it a temporary problem.
- `(L1638)` Files and images Bots send from their computer arrive in the chat, ahead of any question card.
- `(L1639)` Opening a file while the Bot's computer is asleep wakes it and opens the file.
- `(L1640)` When chats, pages, skills, routines, or plugins fail to load, the app shows the error with Try again and keeps what it last loaded.
- `(L1641)` Search finds message text and attachment names in all chats, including the open one.
- `(L1642)` The open chat is marked read when you relaunch the app, come back to your computer, or click its row again.
- `(L1643)` While a Bot searches the web or reads pages, the chat and Slack show what it's doing, such as Digging around, instead of Working in Cursor.
- `(L1644)` The Bot's browser keeps downloads under their own file names and starts again after its profile folder is removed.
- `(L1645)` Outlook shows its Authorize card when a change needs more permission, and Bots stop retrying on deleted or protected items.
- `(L1646)` All-day calendar events stay on the right date, and Bots check your other calendars before saying an event is missing.
- `(L1647)` Plugins installed from chat or the web are ready on the Bot's computer, and local plugins such as Xero get the settings you entered.
- `(L1648)` Long messages show Show more right away, so opening a chat no longer jumps.
- `(L1649)` Publishing, sharing, or deleting a Bot, and adding one from a template, work while its computer is asleep or unreachable.
- `(L1650)` Switching chats or focusing the window no longer wakes a sleeping computer.
- `(L1651)` Switching accounts lands on the new account within seconds, even when another computer is asleep.
- `(L1652)` Pinned Bots stay in sync between the desktop and the phone.
- `(L1653)` If the window keeps crashing, Grok Bot offers to reload it or quit, and a window left blank after an update relaunches.
- `(L1654)` Bots no longer sign you out of a connector while repairing it, and a connector account you sign out of stays signed out.
- `(L1655)` When a model isn't available in your region, the turn stops and explains why, and Bots fall back to Grok.
- `(L1656)` In Slack, Bots answer messages whose thread they can't read, and asking a teammate's Bot no longer adds it to your sidebar.
- `(L1657)` Connecting Slack from the dashboard on grok.com now brings you back there to finish linking your Slack account.
- `(L1658)` In voice calls, the Bot knows today's date in your time zone instead of sometimes using tomorrow's.
- `(L1659)` On Linux, the app stays responsive and can quit while a notification is showing.
- `(L1660)` Usage & Billing shows your plan name on Current plan, and the usage meter labels its percentage as used. [MULTI-BOT/BILLING]

#### 8. Grok Bot 0.68.1 — Oct 7, 2026 — Slide decks and Bot-colored chats
*(Source L1662; 16 items: 5 New, 4 Improved, 7 Fixed)*

**New**
- `(L1666)` Your messages in a 1:1 Bot chat take that Bot's color; set Accent to Black in Settings → General to turn it off.
- `(L1667)` Bots can build slide decks with you, showing sample slides to choose from, and deliver them as PowerPoint files or Google Slides.
- `(L1668)` Bots can send formatted emails from a draft card, so recipients see headings, bold text, and lists.
- `(L1669)` Bots can search your Gmail Spam folder and move a message back to your inbox.
- `(L1670)` Team Bots can mention a Slack user group so its members get notified, while @here and @channel still don't ping anyone. [Teams] [MULTI-BOT/BILLING]

**Improved**
- `(L1673)` Typing / in the composer no longer opens a menu of skills and actions.
- `(L1674)` Bots work faster on their computer: actions settle sooner, screenshots come back quicker, and new windows skip a five-second wait.
- `(L1675)` The Bot's computer has a 1920 × 1200 screen, up from 1280 × 800, giving more room when you watch it or take over.
- `(L1676)` In Slack threads it follows, a Team Bot stays quiet on untagged replies that don't need it, such as emoji-only replies. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L1679)` Gmail actions fail less often: send and reply no longer report a missing tool, and Bots wait out Google's rate limits.
- `(L1680)` Email drafts show up as a card in the chat, a Send cut off by Stop still goes out, and attachments keep their file names.
- `(L1681)` The Bot's browser recovers from a crashed tab, handles large uploads, and gives up on a stuck page after 25 seconds.
- `(L1682)` Stop or a new message ends a Bot that's stuck on an unresponsive step within about 30 seconds.
- `(L1683)` Secure Forms fill into the page the Bot has open, and checkout card fields get a Secure Form instead of a screen handoff.
- `(L1684)` When X or Vercel needs you to sign in again, the Bot shows a reconnect card instead of retrying or giving up.
- `(L1685)` If the app's window crashes, Grok Bot reloads it instead of leaving it blank.

#### 9. Grok Bot 0.68.0 — Oct 5, 2026 — New languages and computer removal
*(Source L1687; 15 items: 4 New, 6 Improved, 5 Fixed)*

**New**
- `(L1691)` Marathi, Tamil, Telugu, Swahili, and Hausa join the Language options in Settings.
- `(L1692)` Settings → Computer shows Remove for your other computers, and a removed computer tells you to restart Grok Bot to add it back.
- `(L1693)` Email drafts can go out from a verified Gmail send-as address, with a From picker when you have more than one.
- `(L1694)` Searching the command palette also finds plugins, and Enter opens the plugin's page.

**Improved**
- `(L1697)` Approval cards ask whether to allow the Bot by name and quote its instruction, and Settings calls saved rules Custom Rules.
- `(L1698)` Notifications and the per-Bot notification switch now say the Bot is waiting for you.
- `(L1699)` Right-click a routine in the details pane for Pause, Resume, Test, Edit, and Delete; clicking a routine no longer opens its detail view.
- `(L1700)` Hovering a pull request link shows a preview card with its status and title instead of a plain tooltip.
- `(L1701)` Opening the computer full screen shows the live view right away instead of a second Connecting screen.
- `(L1702)` The Unassigned section in the sidebar can be dragged, or moved with Move up and Move down, like your own sections.

**Fixed**
- `(L1705)` Copying or saving a large image, or opening a large JSON or Markdown file, no longer freezes the app.
- `(L1706)` Switching chats no longer flashes an empty transcript, and older messages you scrolled back to stay when the app reconnects.
- `(L1707)` Gmail draft cards include your signature, logo included, and say Couldn't send this draft when Send doesn't go through.
- `(L1708)` Copied replies keep their line breaks and link URLs when you paste them into email, Slack, or plain text.
- `(L1709)` Team Bots no longer appear in the primary Bot picker, and a refused change says Team Bots can't be a primary Bot. [Teams] [MULTI-BOT/BILLING]

#### 10. Grok Bot 0.67.0 — Oct 2, 2026 — Connect Apps and new working status
*(Source L1711; 15 items: 0 New, 6 Improved, 9 Fixed)*

**Improved**
- `(L1715)` Marketplace is now Connect Apps, with category chips under the search, Recommended for you first, and Bot templates on the web.
- `(L1716)` While a Bot works, its status uses new phrases like Thinking it through and Working on your computer, without the Bot's name in front.
- `(L1717)` Approval cards show when your Ask first rule paused an action or Always allow added a rule, with Edit rule to change it in Settings.
- `(L1718)` Connected Google accounts show their email address instead of default on connector cards and in the account list.
- `(L1719)` On Windows, Use hardware acceleration is now on by default, as on Mac, and a choice you already made is kept.
- `(L1720)` Copy link on a Team Bot shares an x.ai link, and links you already shared keep working. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L1723)` Connecting an app finishes even when another app is using its sign-in port, and a failed sign-in page explains why.
- `(L1724)` Connector cards that ask you to sign in again, or to add a second account, offer Authorize for that account instead of showing Added.
- `(L1725)` When a Gmail reply-all fails, the draft card says Message not delivered instead of showing it as sent.
- `(L1726)` Stop in Settings stops every running chat so Update unlocks, and a Settings page that fails after an update offers Restart.
- `(L1727)` Routine schedules no longer claim an interval that doesn't repeat, a failed pause or resume shows an error, and deleted routines' chips show (deleted).
- `(L1728)` The dock badge no longer counts unread messages from Bots that were deleted.
- `(L1729)` On Mac, the Back and Forward buttons on Logitech mice now work.
- `(L1730)` Sidebar avatars no longer freeze with one eye bigger than the other.
- `(L1731)` When a team admin turns off Route traffic through this computer, Settings → Computer says so, and a failed load of your team's settings offers Retry. [Teams]

#### 11. Grok Bot 0.66.0 — Oct 2, 2026 — Proactivity, primary Bot and more reliable updates
*(Source L1733; 5 items: 1 New, 1 Improved, 3 Fixed)*

**New**
- `(L1737)` Your primary Bot, marked with a star, will now spot work it can take off your plate and offer to handle it. [MULTI-BOT/BILLING]

**Improved**
- `(L1740)` In Slack threads, the Bot's status line shows what it's working on and stays up during long steps. [Teams]

**Fixed**
- `(L1743)` Update downloads resume after your computer sleeps, and on Mac a copy running from a disk image or Downloads offers Move to Applications.
- `(L1744)` A Bot that hangs on an unresponsive command or computer stops itself with a note, and your next message picks up where it left off.
- `(L1745)` Your phone notifies you about each Bot reply only once, and never for Bot chats you've deleted.

### September 2026

#### 12. Grok Bot 0.65.0 — Sep 30, 2026 — Team Bot voice chat and automatic updates
*(Source L1750; 5 items: 1 New, 3 Improved, 1 Fixed)*

**New**
- `(L1754)` Teammates can start a voice chat with a Team Bot, and the call stays in their own conversation with it. [Teams] [MULTI-BOT/BILLING]

**Improved**
- `(L1757)` Automatic Updates is on by default, so Grok Bot restarts to apply updates while you're away; turn it off in Settings → Updates.
- `(L1758)` Your phone skips notifications for a Bot you're viewing on your computer, and resumes them once the computer locks, sleeps, or sits idle.
- `(L1759)` Team Bot setup goes card to card with no Bot messages in between, and each card shows its step, like Step 2 of 5. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L1762)` When you connect an app, sign-in shows why it failed or that its link expired, and Reopen or Retry starts a fresh sign-in.

#### 13. Grok Bot 0.64.0 — Sep 30, 2026 — Team Bot managers and refreshed avatars
*(Source L1764; 5 items: 2 New, 3 Improved, 0 Fixed)*

**New**
- `(L1768)` Email and Slack draft cards offer Disable drafts for this Bot, so that Bot sends messages directly; ask the Bot to turn drafts back on.
- `(L1769)` The creator of a published Team Bot can add teammates under Managers, who can then change its profile, skills, plugins, secrets, and Slack app. [Teams] [MULTI-BOT/BILLING]

**Improved**
- `(L1772)` Bot avatars have a refreshed look with bigger eyes, and the avatar editor adds square, sparkle, clover, flower, heart, house, and star shapes.
- `(L1773)` Links in Bot messages show the site's icon next to the underlined link text.
- `(L1774)` When a Bot needs a login or other form filled, its chat card opens a Secure Form window showing the site's name and icon.

#### 14. Grok Bot 0.63.0 — Sep 29, 2026 — Slack approvals and faster browsing
*(Source L1776; 14 items: 2 New, 4 Improved, 8 Fixed)*

**New**
- `(L1780)` In Slack threads, a Bot that needs your approval posts a Review an action card only you can answer, instead of dropping the action. [Teams]
- `(L1781)` You can ask a Team Bot in Slack to message one of your own Bots, and the reply comes to you privately in Grok Bot. [Teams] [MULTI-BOT/BILLING]

**Improved**
- `(L1784)` Adding a plugin that needs sign-in, such as Gmail, from Marketplace starts its sign-in right away instead of stopping at Added.
- `(L1785)` Bots move through websites faster, with shorter waits for pages to settle after each click or form submission.
- `(L1786)` Marketplace focuses on plugins: Featured Bots and Bot search results no longer appear, and the search box reads Search plugins.
- `(L1787)` A Team Bot you own that's ready to publish shows Publish at the top of its details pane, replacing the Publish to team card. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L1790)` Grok Bot signs in and connects on networks with a TLS-inspecting proxy, using root certificates installed on your computer.
- `(L1791)` When you use up your plan's included usage, Grok Bot shows the usage limit notice instead of Bot failed to respond. [MULTI-BOT/BILLING]
- `(L1792)` After a Bot says it's on your request and does the work, it sends you the result instead of going quiet.
- `(L1793)` Settings → Usage & Billing shows your included usage and when it resets, instead of saying your plan has none. [MULTI-BOT/BILLING]
- `(L1794)` A Bot keeps the voice, speed, and language you set for it instead of resetting them to the defaults.
- `(L1795)` In the Tasks tab of a Bot's details pane, deleted or expired cloud agent runs leave the Coding list, and stalled statuses show Status unavailable.
- `(L1796)` A Bot you create while the app is open shows its latest message preview and unread dot in the sidebar right away.
- `(L1797)` Team Bots with names Slack rejects, such as emoji or non-Latin names, can still be added to Slack under a Slack-safe name. [Teams] [MULTI-BOT/BILLING]

#### 15. Grok Bot 0.62.0 — Sep 28, 2026 — Quotes, lists, and spell check
*(Source L1799; 15 items: 4 New, 4 Improved, 7 Fixed)*

**New**
- `(L1803)` Select text in a chat and press Cmd/Ctrl+L, or choose Add to prompt, to quote it in your next message.
- `(L1804)` Type - or 1. to start a bulleted or numbered list in the composer; Shift+Enter adds an item, Tab nests it, and Enter still sends.
- `(L1805)` Grok Bot underlines misspelled words as you type and offers suggestions and Add to Dictionary on right-click; turn it off with Check Spelling While Typing.
- `(L1806)` On the Manage Team Bots page in the dashboard, team admins can search by Bot or creator name and delete a teammate's Team Bot. [Teams] [MULTI-BOT/BILLING]

**Improved**
- `(L1809)` A Bot's info pane has a Library tab listing the pages, files, and links it has shared, grouped into Today, This week, and Older.
- `(L1810)` When 1Password isn't connected, Bots ask for site logins with a form in the chat, offering Connect 1Password only if you have the app.
- `(L1811)` A Team Bot's info pane shows how many plugins, secrets, skills, and files it has, and a Publish to team card once it's ready. [Teams] [MULTI-BOT/BILLING]
- `(L1812)` When your Slack workspace needs admin approval, the Add to Slack dialog asks you to Send request in Slack before showing Awaiting admin approval. [Teams]

**Fixed**
- `(L1815)` When a Bot asks you to connect an app in chat, it resumes the task on its own once you finish signing in.
- `(L1816)` A message that didn't go through shows Failed to send with Resend and Delete, instead of being stuck on Not delivered yet.
- `(L1817)` Desktop and phone notifications arrive as soon as a Bot sends a message, instead of only when it finishes working.
- `(L1818)` Emails a Bot sends through Gmail go to the recipients it names, not to a saved draft's original recipients.
- `(L1819)` Deleted Bots free their screens on the shared computer, so other Bots' browser actions no longer fail because every screen is taken. [MULTI-BOT/BILLING]
- `(L1820)` When a Bot sends several images to Slack, every image is posted, not just the first.
- `(L1821)` A Bot stays signed in to websites when its computer's browser restarts.

#### 16. Grok Bot 0.61.0 — Sep 26, 2026 — Team Bots
*(Source L1823; 11 items: 10 New, 0 Improved, 1 Fixed)*

**New**
- `(L1827)` Team Bots let you publish one Bot for your whole team, and teammates chat with it in the app or Slack, each in their own conversation. [Teams] [MULTI-BOT/BILLING]
- `(L1828)` Choose Publish to Team in a Bot's Share menu to make a team copy with its chat and memories, or Start fresh; your original Bot stays private. [Teams] [MULTI-BOT/BILLING]
- `(L1829)` A new Team Bot walks you through plugins, secrets, skills, and files one card at a time, and only you can see it until you choose Publish to team. [Teams] [MULTI-BOT/BILLING]
- `(L1830)` Owners edit a Team Bot's name, description, plugins, secrets, skills, files, and Slack app from its details, and Unpublish takes it away from teammates. [Teams] [MULTI-BOT/BILLING]
- `(L1831)` Teammates find Team Bots under Team Bots in New chat, see the ones they add in the sidebar, and get a greeting with Try asking suggestions. [Teams] [MULTI-BOT/BILLING]
- `(L1832)` A Team Bot asks before using your connected plugins; Always allow covers that Bot or every Team Bot until you choose Clear connector preferences. [Teams] [MULTI-BOT/BILLING]
- `(L1833)` Teammates' use of a Team Bot counts against their own allowance, and the Bot keeps private notes for each person across the app, Slack, and routines. [Teams] [MULTI-BOT/BILLING]
- `(L1834)` Team Bots work in Slack: they reply in threads, read channels they've joined, answer workflow mentions, start new posts, and keep links, code, and tables intact. [Teams] [MULTI-BOT/BILLING]
- `(L1835)` Ask a Team Bot in Slack to set up, change, pause, or delete your routines; link your Slack account under Settings → General → Team Bots. [Teams] [MULTI-BOT/BILLING]
- `(L1836)` Team admins can add a Team Bot for the whole team or chosen groups from Manage team bots on the dashboard, and members can't hide it. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L1839)` Files a Bot says it's sending you reach the chat more reliably instead of silently going missing.

#### 17. Grok Bot 0.60.0 — Sep 26, 2026 — Outlook drafts and more reliable replies
*(Source L1841; 10 items: 1 New, 3 Improved, 6 Fixed)*

**New**
- `(L1845)` Editable email drafts work with Outlook: review a Bot's new email in chat, then choose Send email to send it from your Outlook account.

**Improved**
- `(L1848)` The sidebar's Marketplace button is now Connect apps, with logos of featured plugins beside it.
- `(L1849)` Wide tables in Bot messages keep their full layout in narrow windows and scroll sideways instead of squeezing into tall columns.
- `(L1850)` Emoji reactions on messages arrive with a short animation that pops the emoji into place.

**Fixed**
- `(L1853)` Bots reply more reliably instead of ending a turn silently, including after using tools or when background work you're waiting on finishes.
- `(L1854)` Bot messages show real line breaks and quotation marks instead of stray backslashes, and links at the end of a line open the right page.
- `(L1855)` If an unpaid invoice or a plan without Grok Bot stops a Bot's reply, the app and Slack say why instead of a generic error. [MULTI-BOT/BILLING]
- `(L1856)` Searching for a Bot by name in New chat, Search, or @mentions finds Bots whose names contain what you typed, with exact matches first.
- `(L1857)` When the image provider declines an avatar description, the avatar editor explains why and suggests rewording it.
- `(L1858)` Creating a Bot from New chat reliably opens the new Bot instead of sometimes stalling after it's created.

#### 18. Grok Bot 0.59.0 — Sep 25, 2026 — Team Secrets and a centered layout
*(Source L1860; 11 items: 2 New, 4 Improved, 5 Fixed)*

**New**
- `(L1864)` Expired Auto-review cards offer Always allow this in the future, so you aren't asked about that action again.
- `(L1865)` Admins can store Team Secrets on the Grok Bot dashboard, and Team Setup scripts receive them as environment variables. [Enterprise]

**Improved**
- `(L1868)` When you message a busy Bot, it answers you before working through queued updates from other Bots, Cloud Agents, and background tasks. [MULTI-BOT/BILLING]
- `(L1869)` On wide windows, chats and the message box stay in a centered column, and wide tables in replies can stretch across it.
- `(L1870)` Hitting a usage or spend limit shows the full limit banner, with buttons like Upgrade, Set Spend Limit, or Request Upgrade to ask your admins. [MULTI-BOT/BILLING]
- `(L1871)` Bots use built-in guides with direct links and steps for popular travel, food, shopping, and shipping sites.

**Fixed**
- `(L1874)` When you send several messages in quick succession, the Bot answers all of them, including the first.
- `(L1875)` Bots with a lot of saved memory or skills reply without a several-second pause, and save and forget memories reliably.
- `(L1876)` Bot replies in long chats stay visible instead of flickering in and then disappearing when you open or reload the chat.
- `(L1877)` When the Bot's computer is briefly unreachable or an automatic computer update fails, chat keeps working without interrupting you with a dialog.
- `(L1878)` On Windows, a downloaded update installs when you quit, and on macOS, a failed update install is retried instead of keeping the old version.

#### 19. Grok Bot 0.58.0 — Sep 22, 2026 — New languages, sidebar, and accessibility
*(Source L1880; 14 items: 2 New, 4 Improved, 8 Fixed)*

**New**
- `(L1884)` You can choose Czech, Danish, Finnish, Hungarian, or Norwegian Bokmål under Language in Settings, and Follow System selects them when your computer uses one.
- `(L1885)` With Terminate Inactive Computers on, members' Grok Bot computers are terminated after 30 days without use. [Enterprise]

**Improved**
- `(L1888)` Search and New chat are round buttons atop the sidebar, Marketplace sits in its footer, and the Bot's name in the chat header opens conversation details.
- `(L1889)` Grok Bot reconnects faster after sleep or a network change, and brief reconnects or computer updates no longer put a banner across the window.
- `(L1890)` Action Recording logs more Bot activity, including tool results and handoffs to subagents and cloud agents, and redacts card numbers and access tokens. [Enterprise]
- `(L1891)` Screen readers announce more of the app, including suggestions, new questions, and message authors, and keyboard focus is visible and stays inside full-screen viewers.

**Fixed**
- `(L1894)` When a Bot can't reply because of a usage limit, rate limit, or timeout, the chat shows a card that says why. [MULTI-BOT/BILLING]
- `(L1895)` Anyone with Grok Bot access can play a Bot's voice memos without being asked to upgrade their plan.
- `(L1896)` Auto-review rules you add while a Bot is working, such as with Always allow, stay saved.
- `(L1897)` If you hang up a voice chat while a Bot is still working on your request, it finishes and posts the result in the chat.
- `(L1898)` A Bot can use a plugin whose only connected account has a label, such as a labeled Outlook account.
- `(L1899)` The sidebar keeps your Bots in the same order through reloads and relaunches, and opening a Bot leaves it in place.
- `(L1900)` Voice chats use the microphone you choose under Microphone in Settings, and fall back to your default microphone if it's unavailable.
- `(L1901)` Bots reconnect to your local computer after a reboot instead of reporting that it isn't connected.

#### 20. Grok Bot 0.57.0 — Sep 18, 2026 — Projects and richer link previews
*(Source L1903; 11 items: 1 New, 6 Improved, 4 Fixed)*

**New**
- `(L1907)` A Bot can start a Project when you ask for one: a Cloud Agent that plans the work and runs its own agents.

**Improved**
- `(L1910)` Link cards and previews show real titles for private Notion pages, GitHub issues and pull requests, and Slack messages using your connected accounts.
- `(L1911)` While a Bot's voice memo plays, its transcript highlights each word in sync with the audio, and clicking a word jumps playback there.
- `(L1912)` Hidden Bots is a collapsible section at the bottom of the sidebar, and a hidden Bot's menu offers Show in sidebar to bring it back.
- `(L1913)` Messages you send show as sent right away, and a small progress bar appears only if one takes over two seconds to reach the Bot.
- `(L1914)` A Bot's sidebar menu drops Edit Profile, Duplicate, and template items; use View conversation details to edit the profile and the share menu for templates.
- `(L1915)` Audit Logs record more Grok Bot activity, including computers, group chats, templates, skills, plugins, routines, and deleting or sharing a Bot. [Enterprise]

**Fixed**
- `(L1918)` Bots reply to questions they can answer from their own knowledge instead of sometimes stopping without replying.
- `(L1919)` A Bot's browser stays connected when other Bots on the same computer use theirs, waits longer for slow pages, and reconnects if it drops. [MULTI-BOT/BILLING]
- `(L1920)` A Bot's Waiting for you status in the sidebar clears once it's no longer waiting, instead of getting stuck.
- `(L1921)` A Bot's sidebar preview shows its latest message even when it's a form, photo, widget, or approval request, instead of going blank.

#### 21. Grok Bot 0.56.0 — Sep 17, 2026 — GitHub, spreadsheets, and clearer approvals
*(Source L1923; 9 items: 0 New, 4 Improved, 5 Fixed)*

**Improved**
- `(L1927)` Bots can work with GitHub releases, tags, labels, sub-issues, discussions, and collaborators, create branches, and submit one pull request review covering several files. [MULTI-BOT/BILLING]
- `(L1928)` Review an action cards say in one sentence what the Bot wants to do and keep the command and reasoning behind View the full request.
- `(L1929)` Spreadsheet previews let you select cells and ranges, move with the arrow keys, copy with Cmd/Ctrl+C, and show up to 10,000 rows.
- `(L1930)` When you tell a Bot to stop, it also stops the other Bots it handed work to and the Cloud Agents it started. [MULTI-BOT/BILLING]

**Fixed**
- `(L1933)` Marketplace shows plugin changes, such as connecting, disconnecting, removing, or signing in, as soon as they finish.
- `(L1934)` Routines that watch a single GitHub pull request run only for events on that pull request.
- `(L1935)` Changing a Bot's avatar shape and color applies every pick right away, even when you click through them quickly.
- `(L1936)` One-time reminder routines show Once with their date and time.
- `(L1937)` Bot computers that are asleep apply an admin's latest Network Controls when they next wake. [Enterprise]

#### 22. Grok Bot 0.55.0 — Sep 16, 2026 — Setup Checklist and form filling
*(Source L1939; 5 items: 0 New, 2 Improved, 3 Fixed)*

**Improved**
- `(L1943)` The Grok Bot dashboard's Setup Checklist groups steps into Recommended and Optional and adds steps for plugins, Slack or Microsoft Teams, and network settings. [Teams]
- `(L1944)` The About dialog shows when your copy of the app was built, and Copy version info includes the build date.

**Fixed**
- `(L1947)` Disconnect on the built-in GitHub plugin works even when your Grok Bot computer is unavailable or running an older version.
- `(L1948)` When a Bot fills your answers from a chat form into a page, it also fills address and other fields that unlock only when clicked.
- `(L1949)` On sign-in pages that keep fields filled while logging you in, the Bot checks whether a 1Password sign-in worked instead of handing you the screen.

#### 23. Grok Bot 0.54.0 — Sep 16, 2026 — Search, HEIC photos, and 1Password
*(Source L1951; 7 items: 1 New, 2 Improved, 4 Fixed)*

**New**
- `(L1955)` Organization admins can choose Delete VMs and Data under Manage selected to remove members' Grok Bot computers along with their stored data. [Enterprise]

**Improved**
- `(L1958)` The search palette (Cmd/Ctrl+K) shows matching Bots, settings, actions, and routines before messages; wrap your search in quotes to see every matching message.
- `(L1959)` A Bot you create from a template greets you in your app language instead of always in English.

**Fixed**
- `(L1962)` HEIC and HEIF photos, like those from an iPhone, show as images in the conversation, media viewer, and Media tab instead of as file attachments.
- `(L1963)` Bots sign in with 1Password on more sites and let 1Password fill one-time codes and passwords instead of asking you to type them.
- `(L1964)` The built-in GitHub plugin appears in Marketplace search with a Connect button, and its page lists its tools so you can turn each one off.
- `(L1965)` Secret request cards say why a save failed and keep what you typed so you can try again.

#### 24. Grok Bot 0.53.0 — Sep 15, 2026 — 1Password, file uploads, and time zones
*(Source L1967; 9 items: 2 New, 2 Improved, 5 Fixed)*

**New**
- `(L1971)` On a Mac, connect 1Password from the Marketplace so your Bot can sign in with your saved logins, asking you first unless you turn on Auto fill.
- `(L1972)` Bots can upload files to Google Drive or OneDrive, or attach them to a Gmail draft.

**Improved**
- `(L1975)` Your Bot's computer uses your time zone, so websites and its clock match where you are.
- `(L1976)` Click an open image to zoom in, and close the viewer with Escape, the close button, or a click outside the image.

**Fixed**
- `(L1979)` Stopping your Bot also stops anything still running on its computer.
- `(L1980)` Bots fill sign-in fields even when they sit partly off the screen.
- `(L1981)` Phone notifications show your Bot's picture.
- `(L1982)` You can finish connecting Bitbucket from Grok Bot.
- `(L1983)` A Bot created by another Bot now shows up in your sidebar. [MULTI-BOT/BILLING]

#### 25. Grok Bot 0.52.0 — Sep 15, 2026 — GitHub connection and routine pausing
*(Source L1985; 9 items: 1 New, 2 Improved, 6 Fixed)*

**New**
- `(L1989)` You can pause a routine and resume it later.

**Improved**
- `(L1992)` The built-in GitHub connection in the Marketplace shows whether your account is connected, with Connect GitHub when it isn't.
- `(L1993)` Sidebar rows no longer show the time of the last message, and the collapsed sidebar has a Marketplace shortcut.

**Fixed**
- `(L1996)` Bots no longer send a second acknowledgment after they've already replied.
- `(L1997)` Clicks and typing on your Bot's computer still work when Grok Bot can't check the page first.
- `(L1998)` Scrolling sideways in a code block no longer slides the whole message.
- `(L1999)` Your Bot's browser no longer offers to save passwords after it signs in.
- `(L2000)` Approval cards close when their time runs out.
- `(L2001)` Pressing Enter on Update ready restarts to update.

#### 26. Grok Bot 0.51.0 — Sep 14, 2026 — First Bot setup, routines, and scrolling
*(Source L2003; 7 items: 3 New, 1 Improved, 3 Fixed)*

**New**
- `(L2007)` Setup now creates your first Bot for you.
- `(L2008)` You can delete a routine, which also stops its future runs.
- `(L2009)` Your Bot can change its own title and the shape and color of its avatar.

**Improved**
- `(L2012)` Each Bot reopens on the tab you last had open, even after a restart.

**Fixed**
- `(L2015)` Long conversations scroll all the way back, and you can drag the scrollbar to the top.
- `(L2016)` A new account shows the Bot you created, and deleting your last Bot removes it from the list.
- `(L2017)` Take over shows the screen your Bot is actually using.

#### 27. Grok Bot 0.50.0 — Sep 11, 2026 — Route web traffic through your computer
*(Source L2019; 2 items: 1 New, 0 Improved, 1 Fixed)*

**New**
- `(L2023)` Turn on Route egress through this desktop in Settings to send web traffic from your Bot's computer through your own computer instead of the cloud.

**Fixed**
- `(L2026)` Requests to use your computer keep the command and details open, so you can read them before you answer.

#### 28. Grok Bot 0.49.0 — Sep 11, 2026 — Repository access, search, and file links
*(Source L2028; 9 items: 2 New, 4 Improved, 3 Fixed)*

**New**
- `(L2032)` When your Bot needs access to a repository, a card lets you connect GitHub, GitLab, Bitbucket, or Azure DevOps, and the Bot continues once access is granted.
- `(L2033)` Click a file path in a message to open that file from your Bot's computer.

**Improved**
- `(L2036)` Search shows everything in one list, with files, links, and routines appearing once you type.
- `(L2037)` Pictures and videos open full screen, with download, close, and playback controls.
- `(L2038)` Your Bot's computer keeps its browser sign-ins when it restarts.
- `(L2039)` Teammates who aren't admins can invite people to Grok Bot. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L2042)` Messages keep their paragraph and list line breaks.
- `(L2043)` Connecting a service brings you back to Grok Bot, and a declined connection names the service.
- `(L2044)` Muted Bots no longer add to the dock badge.

#### 29. Grok Bot 0.48.0 — Sep 9, 2026 — Multiple accounts and a new Marketplace
*(Source L2046; 7 items: 3 New, 2 Improved, 2 Fixed)*

**New**
- `(L2050)` Add more than one account and switch between them from the account menu; each keeps its own Bots and data on this computer.
- `(L2051)` Add a Bot straight from its row in the Marketplace.
- `(L2052)` Enterprise admins with Conversation Insights see their team's top Grok Bot use cases on the Grok Bot page, with a link to the full breakdown. [Enterprise]

**Improved**
- `(L2055)` The Marketplace has one homepage for plugins and Bots, with featured picks, plugins popular with your team, and categories to browse.
- `(L2056)` Marketplace search finds plugins, Bots, and categories as you type.

**Fixed**
- `(L2059)` Connectors that use an API key show Connected once they're connected.
- `(L2060)` A link to a Bot that's no longer available says so, and Back returns to the Marketplace.

#### 30. Grok Bot 0.46.0 — Sep 9, 2026 — Usage & Billing and chat renaming
*(Source L2062; 7 items: 1 New, 1 Improved, 5 Fixed)*

**New**
- `(L2066)` Right-click a chat to rename it.

**Improved**
- `(L2069)` Usage & Billing shows your weekly usage and plan, the chat warns you near your weekly limit, and you can set a monthly on-demand limit. [MULTI-BOT/BILLING]

**Fixed**
- `(L2072)` Usage & Billing updates your on-demand limit when you come back from adding a payment method. [MULTI-BOT/BILLING]
- `(L2073)` Links in an email draft keep their wording when the message is sent.
- `(L2074)` When your Bot's computer runs low on memory, closed browser tabs stay closed instead of all reloading.
- `(L2075)` Leftover browser tabs no longer ask you to use a security key.
- `(L2076)` Your Bot fills a sign-in form even when the page words its labels in a different order.

#### 31. Grok Bot 0.45.0 — Sep 8, 2026 — Email and Slack drafts, and admin Auto-review
*(Source L2078; 7 items: 2 New, 1 Improved, 4 Fixed)*

**New**
- `(L2082)` Your Bot can write an email or Slack message as a draft for you to review, then Send or Discard it.
- `(L2083)` Enterprise admins can require Auto-review and add team-wide Auto-Review Rules; members see it marked Required by your admin. [Enterprise]

**Improved**
- `(L2086)` After you submit a form, your Bot fills the visible fields, and a page change no longer makes you type them again.

**Fixed**
- `(L2089)` A new Bot introduces itself instead of leaving the chat empty.
- `(L2090)` After you reset your Bot's computer, it's ready as soon as it reconnects, and anything you typed is still there.
- `(L2091)` Bots read every message from your other Bots, even when several arrive while they're busy. [MULTI-BOT/BILLING]
- `(L2092)` Linux deb and rpm installs show when an update is available and tell you to update through your package manager.

#### 32. Grok Bot 0.44.0 — Sep 6, 2026 — Chat forms, timestamps, and AutoFill
*(Source L2094; 9 items: 3 New, 2 Improved, 4 Fixed)*

**New**
- `(L2098)` When your Bot needs something like a sign-in, it asks with a form in the chat and fills the page for you, instead of handing you its computer.
- `(L2099)` Hover over a message from your Bot to see when it was sent.
- `(L2100)` On a Mac, right-click a text field to use AutoFill.

**Improved**
- `(L2103)` Requests to use your computer now appear in the chat.
- `(L2104)` Before sending feedback for you, your Bot asks whether you'd like a reply from the support team.

**Fixed**
- `(L2107)` Tab inserts a tab in the message box, and multi-line pastes keep their indentation.
- `(L2108)` Brief connection problems no longer sign you out or show your computer as disconnected.
- `(L2109)` Videos and files from your Bot's computer no longer stop after the first 4 MB.
- `(L2110)` When you're signed out, a connection problem no longer covers the sign-in screen.

#### 33. Grok Bot 0.41.0 — Sep 4, 2026 — Bots in the Marketplace and plugin setup
*(Source L2112; 7 items: 2 New, 2 Improved, 3 Fixed)*

**New**
- `(L2116)` The Marketplace now lists Bots you can add as well as plugins, with categories, search, and a page for each Bot.
- `(L2117)` Bots made by the Grok Bot team carry a Verified badge in the Marketplace.

**Improved**
- `(L2120)` While your Bot's computer connects, Connecting shows until the screen is ready.
- `(L2121)` When Grok Bot access is limited to certain groups, invites explain that they don't grant access and link to Manage Access. [Enterprise]

**Fixed**
- `(L2124)` Plugin setup shows checkboxes, menus, and number fields when a plugin asks for them, and saved secrets appear as dots.
- `(L2125)` Text you type while creating a Bot stays in that Bot's chat.
- `(L2126)` Pull request links keep the words you wrote for them.

#### 34. Grok Bot 0.40.0 — Sep 3, 2026 — Enterprise access, languages, and Support menu
*(Source L2128; 6 items: 3 New, 3 Improved, 0 Fixed)*

**New**
- `(L2132)` Grok Bot is now available to every Enterprise team, not only early-access organizations. [Enterprise]
- `(L2133)` Grok Bot is available in Urdu, Thai, and Bengali.
- `(L2134)` Audit Logs record when Bots are created, when Grok Bot access changes, and team setup changes. [Enterprise]

**Improved**
- `(L2137)` Help Center, Send Feedback, and About now sit under Support in the account menu, next to Get Grok Bot for mobile.
- `(L2138)` Creating a Bot shows Creating… on its row while you stay in your current chat.
- `(L2139)` Card requests say Approve, and a declined, failed, or expired request says no charge was made.

#### 35. Grok Bot 0.39.0 — Sep 3, 2026 — Vietnamese, Indonesian, and greetings
*(Source L2141; 9 items: 1 New, 4 Improved, 4 Fixed)*

**New**
- `(L2145)` Grok Bot is available in Vietnamese and Indonesian.

**Improved**
- `(L2148)` A new Bot greets you in the language Grok Bot is set to.
- `(L2149)` The Language list shows each language's name both in your current language and in its own.
- `(L2150)` Plugin categories appear in your language.
- `(L2151)` Reopening your Bot's computer keeps showing the last screen until it reconnects.

**Fixed**
- `(L2154)` Your Bots and their files stay put when your Bot's computer restarts while it can't read them.
- `(L2155)` Pausing or deleting a routine also cancels runs that were waiting.
- `(L2156)` The account menu keeps showing your weekly usage and accounts when a refresh fails.
- `(L2157)` Follow System picks the right Chinese for Cantonese, Traditional or Simplified.

#### 36. Grok Bot 0.38.0 — Sep 3, 2026 — Group Access and sidebar names
*(Source L2159; 2 items: 0 New, 1 Improved, 1 Fixed)*

**Improved**
- `(L2163)` Manage Group Access sits next to the switch that turns Grok Bot on, and group limits you save apply as soon as it's back on. [Enterprise] [MULTI-BOT/BILLING]

**Fixed**
- `(L2166)` The sidebar keeps your name when your profile can't be loaded.

#### 37. Grok Bot 0.37.0 — Sep 3, 2026 — Setup choices, sharing menu, and follow-ups
*(Source L2168; 10 items: 2 New, 1 Improved, 7 Fixed)*

**New**
- `(L2172)` Setup asks which tools you use every day, including Cursor.
- `(L2173)` Enterprise admins see how many days are left in their Grok Bot trial on the dashboard Overview. [Enterprise] [MULTI-BOT/BILLING]

**Improved**
- `(L2176)` Share as template, Update template, and View template details are in the share menu in the chat header.

**Fixed**
- `(L2179)` Your Bot's activity stays visible when you send a follow-up while it's still working.
- `(L2180)` Chats you've already read stay read after an update.
- `(L2181)` A Bot added from a template shows its name only once in the sidebar.
- `(L2182)` Allow once works even when Execution on this computer is set to Never allow.
- `(L2183)` Only one security-key prompt opens at a time, and closing it keeps it closed.
- `(L2184)` Auto-review can ask you to approve Mac automation commands.
- `(L2185)` Grok Bot works when your team limits who can use Cloud Agents.

#### 38. Grok Bot 0.36.0 — Sep 2, 2026 — Copy links, routine chats, and Always allow
*(Source L2187; 4 items: 1 New, 1 Improved, 2 Fixed)*

**New**
- `(L2191)` Right-click a pull request in the chat to copy its link.

**Improved**
- `(L2194)` A routine's runs open in their own chat, and Close Chat brings you back.

**Fixed**
- `(L2197)` Always allow under Execution on this computer now lets your Bot use your computer without asking.
- `(L2198)` Hide from sidebar hides every Bot you've selected.

#### 39. Grok Bot 0.35.0 — Sep 2, 2026 — Longer tasks, purchases, and shared Bots
*(Source L2200; 5 items: 0 New, 2 Improved, 3 Fixed)*

**Improved**
- `(L2204)` Your Bot keeps working through long jobs and page-by-page browsing instead of stopping early.
- `(L2205)` Team admins can send a link that opens Invite Your Team to Grok Bot. [Teams] [MULTI-BOT/BILLING]

**Fixed**
- `(L2208)` Purchases you decline stay Declined, and unanswered ones are marked Expired.
- `(L2209)` Opening a shared Bot again shows its latest version, including its integrations.
- `(L2210)` Routines, feedback, and notifications stay on the team you selected.

#### 40. Grok Bot 0.34.0 — Sep 1, 2026 — Pull request previews and Bots in sections
*(Source L2212; 6 items: 2 New, 1 Improved, 3 Fixed)*

**New**
- `(L2216)` Pull request links in messages show the number, title, and whether it's open, draft, merged, or closed.
- `(L2217)` Your Bot can create a new Bot inside one of your sidebar sections.

**Improved**
- `(L2220)` Each routine on a shared Bot describes what it does instead of repeating its name.

**Fixed**
- `(L2223)` The New Bot shortcut closes Search first, so the two no longer stack.
- `(L2224)` A Bot's avatar updates in the sidebar as soon as it changes.
- `(L2225)` Approving an expired purchase asks for a fresh one, and a new purchase replaces one still waiting for an answer.

#### 41. Grok Bot 0.33.0 — Sep 1, 2026 — Group Access, team trials, and Link cards
*(Source L2227; 8 items: 3 New, 0 Improved, 5 Fixed)*

**New**
- `(L2231)` Enterprise admins can let every team member use Grok Bot or limit it to specific groups with Group Access. [Enterprise] [MULTI-BOT/BILLING]
- `(L2232)` Enterprise admins can start a Grok Bot trial for their team from the dashboard, and Bot settings show when the trial ends. [Enterprise] [MULTI-BOT/BILLING]
- `(L2233)` When you approve a purchase, Pay with lets you choose a saved card from your Link wallet.

**Fixed**
- `(L2236)` Numbered lists keep their numbering when a paragraph sits between items, and line breaks in messages and tables show up.
- `(L2237)` A chat that fails to load after a connection problem tries again on its own.
- `(L2238)` When you're not on a team, Grok Bot follows your account's privacy setting.
- `(L2239)` Moving a Bot into another sidebar section keeps it there.
- `(L2240)` A notice tells you when routines were paused while you were away.

#### 42. Grok Bot 0.32.0 — Sep 1, 2026 — International typing and team setup
*(Source L2242; 2 items: 0 New, 1 Improved, 1 Fixed)*

**Improved**
- `(L2246)` The team page offers Set up Grok Bot until your team turns it on, then links to a getting started guide and usage. [Teams]

**Fixed**
- `(L2249)` Typing on your Bot's computer follows your input method, so Korean, Japanese, Chinese, and accented letters come through as you composed them.

#### 43. Grok Bot 0.31.0 — Sep 1, 2026 — Onboarding, team invites, and HTML previews
*(Source L2251; 12 items: 6 New, 2 Improved, 4 Fixed)*

**New**
- `(L2255)` Onboarding asks what you'll be working on most and suggests Bots for that kind of work.
- `(L2256)` Team admins can invite their whole team to Grok Bot, or pick specific groups and members. [Teams] [MULTI-BOT/BILLING]
- `(L2257)` A Setup Checklist on the dashboard walks admins through plugins, Slack, GitHub, sign-in, and inviting teammates. [Teams]
- `(L2258)` Opening an HTML file your Bot made shows a preview, with Source for the code, and links in it open in your browser.
- `(L2259)` A Cloud Agent's open button lets you choose Open in Web or Open in Cursor, and remembers your choice.
- `(L2260)` When a firewall or VPN blocks your Bot's computer, Grok Bot says it can't reach it and offers Retry.

**Improved**
- `(L2263)` You can create more than 50 Bots. [MULTI-BOT/BILLING]
- `(L2264)` Hourly, interval, and daily routines run on a schedule counted from when you create them.

**Fixed**
- `(L2267)` Files you attach and dictation stay with the Bot you started them in, even if you switch Bots.
- `(L2268)` A Cloud Agent your Bot started isn't launched twice when a launch is retried, and your Bot hears when it finishes.
- `(L2269)` On Linux, links that open Grok Bot launch the app.
- `(L2270)` Images you attach show thumbnails on Windows.

### August 2026

#### 44. Grok Bot 0.30.0 — Aug 28, 2026 — Template sharing, Link purchases, and languages
*(Source L2275; 12 items: 8 New, 2 Improved, 2 Fixed)*

**New**
- `(L2279)` Share a Bot as a template: choose whether your team or anyone can use it, and others add their own copy from the link.
- `(L2280)` When your Bot wants to buy something, a card shows the amount for you to Allow or Deny, then Link completes the payment.
- `(L2281)` Team admins choose whether members can share templates publicly or only within the team. [Teams] [MULTI-BOT/BILLING]
- `(L2282)` Action Recording on the dashboard records members' Grok Bot actions to your team's audit log. [Enterprise]
- `(L2283)` Grok Bot is available in Arabic, Ukrainian, Dutch, Greek, Afrikaans, and Hebrew, with right-to-left layouts for Arabic and Hebrew.
- `(L2284)` Command-Shift-V, or Ctrl-Shift-V, pastes text into the message box without formatting.
- `(L2285)` You can approve a task on one computer from another computer where you're signed in.
- `(L2286)` Enterprise usage settings show a Personal Usage chart of your spend against last month and your limit. [Enterprise] [MULTI-BOT/BILLING]

**Improved**
- `(L2289)` Jump to lists matching Bots above actions and messages.
- `(L2290)` Send Feedback lets you ask for a response.

**Fixed**
- `(L2293)` Pasting an image attaches it as a file, and the cursor stays in view after you paste a long message.
- `(L2294)` Your Bot's browser switches to the tab it picks and reloads pages that fail to open.

#### 45. Grok Bot 0.29.0 — Aug 27, 2026 — Computers in Settings and phone replies
*(Source L2296; 4 items: 2 New, 1 Improved, 1 Fixed)*

**New**
- `(L2300)` Settings has a Computer section listing your computers, where you choose Always allow, Ask every time, or Never allow for actions on each one.
- `(L2301)` Notifications from the Grok app on your phone show your Bot's reply.

**Improved**
- `(L2304)` You can drag the details pane wider, up to the chat's minimum width.

**Fixed**
- `(L2307)` Your Bot's computer starts when you belong to more than one team.

#### 46. Grok Bot 0.28.0 — Aug 26, 2026 — Russian, Turkish, Italian, and Swedish
*(Source L2309; 3 items: 1 New, 1 Improved, 1 Fixed)*

**New**
- `(L2313)` Grok Bot is available in Russian, Turkish, Italian, and Swedish, and follows your computer's language.

**Improved**
- `(L2316)` Settings and plugin links your Bot writes show the real name of the setting or plugin.

**Fixed**
- `(L2319)` Signing in stops waiting after five minutes, so you can try again.

#### 47. Grok Bot 0.27.0 — Aug 25, 2026 — Pro and SuperGrok access, and webhook data
*(Source L2321; 4 items: 1 New, 2 Improved, 1 Fixed)*

**New**
- `(L2325)` Cursor Pro subscribers can now use Grok Bot, as can SuperGrok and X Premium+ subscribers who link their account. [MULTI-BOT/BILLING]

**Improved**
- `(L2328)` Admin setup on the dashboard shows Enabled once your team finishes setting up Grok Bot. [Teams]
- `(L2329)` Routines started by a webhook receive the request body, so your Bot can act on what was sent.

**Fixed**
- `(L2332)` If a chat can't load, Grok Bot says so and offers Retry.

#### 48. Grok Bot 0.26.0 — Aug 25, 2026 — App menu, right-to-left typing, and updates
*(Source L2334; 7 items: 1 New, 3 Improved, 3 Fixed)*

**New**
- `(L2338)` The app menu has Settings…, Check for Updates, and Restart to Update when an update is ready.

**Improved**
- `(L2341)` Typing in Arabic, Hebrew, and other right-to-left languages starts on the right, and replies that mix directions lay out each paragraph correctly.
- `(L2342)` Unread Bots appear first in the search palette.
- `(L2343)` Update Grok Bot's Computer explains when an update only touches the software your Bots run on, so installed apps stay.

**Fixed**
- `(L2346)` Grok Bot uses the team you picked at sign-in the first time it loads your teams.
- `(L2347)` Alerts, feedback, and About open on top of Settings.
- `(L2348)` When an update is required, the Update required screen covers the whole window.

#### 49. Grok Bot 0.25.0 — Aug 25, 2026 — Multi-select questions and on-demand limits
*(Source L2350; 12 items: 5 New, 2 Improved, 5 Fixed)*

**New**
- `(L2354)` When your Bot asks a question that allows several answers, select the ones you want and press Submit.
- `(L2355)` On an individual plan, set your monthly on-demand limit to None, Fixed, or Unlimited in Usage & Billing. [MULTI-BOT/BILLING]
- `(L2356)` A GitHub routine can watch a single pull request, including when it closes, and removes itself once the pull request merges or closes.
- `(L2357)` Download a diagram in the chat as a PNG image.
- `(L2358)` Click a Bot mentioned in a conversation to open it.

**Improved**
- `(L2361)` When your included usage runs out, team members can upgrade to a Premium seat, alongside Ultra and SuperGrok Heavy. [MULTI-BOT/BILLING]
- `(L2362)` A Bot you delete disappears from the sidebar as soon as you confirm, and you're told if deleting fails.

**Fixed**
- `(L2365)` Text you paste into the message box stays plain, and anything you type right after sending is kept.
- `(L2366)` Messages that start with a link show the rest of their text, and the link stays clickable.
- `(L2367)` Grok Bot uses the team you selected for rules, Usage & Billing, and Computers, and switches to a team you can still use if yours is gone. [MULTI-BOT/BILLING]
- `(L2368)` Privacy Mode keeps a conversation off your Bot's computer when it must not be stored.
- `(L2369)` Your Bot's computer finishes restoring its files, including ones with long names.

#### 50. Grok Bot 0.24.0 — Aug 21, 2026 — Setting links, team sign-in, and voice input
*(Source L2371; 9 items: 4 New, 2 Improved, 3 Fixed)*

**New**
- `(L2375)` Hover a settings or plugin title and choose Copy link to share a direct link to it.
- `(L2376)` Right-click a video and choose Save video… to keep it.
- `(L2377)` If you belong to more than one team, sign-in asks you to pick one.
- `(L2378)` Onboarding and the access screen show the email you're signed in with, with Log out.

**Improved**
- `(L2381)` Voice input detects the language you speak instead of assuming your app or system language.
- `(L2382)` Sign out explains that it removes the account and its local data from this computer, and your Bots and chats return when you sign in again.

**Fixed**
- `(L2385)` Today and Yesterday update after midnight, and attachments stay on the day you sent them.
- `(L2386)` Links into Grok Bot open the right page instead of only bringing the window forward.
- `(L2387)` If you message your Bot while a routine is running, the routine runs again afterward.

#### 51. Grok Bot 0.22.0 — Aug 20, 2026 — Team setup and translation fixes
*(Source L2389; 2 items: 0 New, 0 Improved, 2 Fixed)*

**Fixed**
- `(L2393)` Setting up Grok Bot on the dashboard uses the team you selected. [Teams]
- `(L2394)` Spanish and French translations of plugin counts, routine schedules, and alert statuses read correctly.

#### 52. Grok Bot 0.21.0 — Aug 19, 2026 — App languages, emoji, and webhook routines
*(Source L2396; 12 items: 6 New, 3 Improved, 3 Fixed)*

**New**
- `(L2400)` Pick the app's language under Appearance, including Simplified and Traditional Chinese, Japanese, Korean, Hindi, Spanish, Portuguese, French, German, and Polish.
- `(L2401)` Type : in the message box to pick an emoji, or finish a short name with : to insert it.
- `(L2402)` Routines can start from a webhook, with their own Webhook URL and Webhook key.
- `(L2403)` Download an attachment from the message menu, or use Download all when a message has several.
- `(L2404)` Enterprise admins can save Team Setup scripts on the dashboard that run on every member's Bot computer. [Enterprise]
- `(L2405)` Enterprise admins can set a network access policy for their team's Bots from the dashboard. [Enterprise]

**Improved**
- `(L2408)` Dictation follows your system language, and Enter stops a recording.
- `(L2409)` Updating or recreating your Bot's computer explains that files and logins stay while installed apps and packages are removed.
- `(L2410)` Plugins opens with your plugins, category filters, and a Team Plugins section.

**Fixed**
- `(L2413)` Files search finds files on your Bot's computer, and says Search unavailable when it can't run.
- `(L2414)` Grok Bot reconnects to your computer after sleep or a dropped connection, so actions on it keep working.
- `(L2415)` When your sign-in expires, Grok Bot asks you to sign in again.

#### 53. Grok Bot 0.20.0 — Aug 14, 2026 — Dictation, formatting, and clearer errors
*(Source L2417; 6 items: 2 New, 3 Improved, 1 Fixed)*

**New**
- `(L2421)` Press or hold ⌘D (Ctrl+D on Windows and Linux) to dictate into the message field, and Send message sends the transcript as soon as it's ready.
- `(L2422)` Rename a plugin's default account with Edit default account.

**Improved**
- `(L2425)` Your Bot's computer can hold Shift, Ctrl, Alt, or Command while it clicks, drags, and scrolls.
- `(L2426)` When a reply fails, Grok Bot explains what happened in plain language.
- `(L2427)` Your Bot cancels, archives, and unarchives Cloud Agents as soon as you ask.

**Fixed**
- `(L2430)` Replies show underline, subscript, superscript, and highlight formatting.

#### 54. Grok Bot 0.19.0 — Aug 14, 2026 — Manage Plan, scrolling, and Bot naming
*(Source L2432; 11 items: 4 New, 4 Improved, 3 Fixed)*

**New**
- `(L2436)` Settings has Manage Plan, showing the upgrade options for your account. [MULTI-BOT/BILLING]
- `(L2437)` When your included usage runs out, you can upgrade to Ultra or link a SuperGrok Heavy subscription. [MULTI-BOT/BILLING]
- `(L2438)` A Scroll to bottom button appears above the message field when you scroll up.
- `(L2439)` Settings has Use hardware acceleration under General → System, on by default on a Mac, with Restart to Apply.

**Improved**
- `(L2442)` Settings, search, and confirmations say Bot instead of Agent.
- `(L2443)` The message field stays at the bottom of the chat, even when the chat is empty.
- `(L2444)` Start a computer update from Settings with Update Grok Bot's Computer.
- `(L2445)` Requests to run a command on your computer hide the command until you choose Show the command.

**Fixed**
- `(L2448)` Help Center opens the Grok Bot docs.
- `(L2449)` ⌘V pastes into a terminal on your Bot's computer.
- `(L2450)` Allow, Never, and Deny now clear a stuck request to run commands on your computer.

#### 55. Grok Bot 0.18.0 — Aug 12, 2026 — Cancel Trial in Usage & Billing
*(Source L2452; 1 items: 1 New, 0 Improved, 0 Fixed)*

**New**
- `(L2456)` You can end a free trial early with Cancel Trial in Usage & Billing, which removes any remaining trial credits. [MULTI-BOT/BILLING]

#### 56. Grok Bot 0.17.0 — Aug 12, 2026 — More routine triggers and pull request links
*(Source L2458; 9 items: 1 New, 3 Improved, 5 Fixed)*

**New**
- `(L2462)` Members with a Standard seat on a self-serve team can use Grok Bot through a linked SuperGrok Heavy subscription. [Teams] [MULTI-BOT/BILLING]

**Improved**
- `(L2465)` Your Bot can create routines that start from a Microsoft Teams message, a Linear issue, a Sentry alert, or a PagerDuty incident.
- `(L2466)` Auto-review asks before your Bot runs a task you didn't ask for.
- `(L2467)` Pull request links open where you or your team chose, or on GitHub if neither has chosen.

**Fixed**
- `(L2470)` The account row in the sidebar opens the account menu, even during setup.
- `(L2471)` Your Bot stops showing that it's working once a background task finishes.
- `(L2472)` A connector that stops responding times out after three minutes, so your Bot can carry on.
- `(L2473)` Update Grok Bot's Computer finishes and keeps file permissions and shortcuts.
- `(L2474)` Choosing a shape or color keeps a picture you added until you press Set avatar.

---

## 3. Categorized Synthesis Across All 14 Domains

> Cross-cutting synthesis of every feature, enhancement, connector, card type, UX behavior, and capability-revealing bugfix across Grok Bot `0.17.0` → `0.78.1` (Aug–Oct 2026). Version numbers are cited inline as `(0.xx.x)`.

---

### 3.1 Cards & Rich UI

- **Complete Card System Overhaul (0.75.2):** Redesigned chat cards across the board—approvals, questions, files, links, and tables—plus new typeface for text and code across chats and Pages `(0.77.0)` and new file icon designs in chat and Library `(0.77.0)`.
- **Pages (formerly Canvases & Documents):**
  - Unified naming: canvases and documents both labeled **Page** `(0.70.2)`.
  - Bots create collaborative **Pages** (reports, memos, dashboards) edited jointly or kept updated by the Bot `(0.75.2)`.
  - Atomic multi-edit application: Bots apply several Page edits at once and roll back/leave unchanged if any edit doesn't fit `(0.78.1)`.
  - Interactive / media capabilities: pointer capture and full-screen fill `(0.75.2)`, fade-in images with broken-image alt descriptions `(0.77.0)`, diagram label wrapping and per-node edge routing `(0.78.1)`, rename inline from title `(0.70.2)`, Find in page (`Cmd+F`/`Ctrl+F`) `(0.70.2)`, shared page header with PDF **Download**, **Try Grok Bot** (visitors), and **Share** (owner) `(0.70.2)`.
  - Sharing & lifecycle: share with organization or another team `(0.75.2)` `[Teams]`, admin limit on sharing Pages with everyone `(0.75.2)` `[Teams]`, dashboard Pages section to unshare/delete `(0.75.2)`, owner delete from Library removes for all recipients `(0.77.0)`, real-time title/card updates across older cards `(0.75.2)`, internal Grok Bot links open in-app `(0.77.0)`.
- **Question Cards (Single-Select, Multi-Select, Stepped Multi-Question):**
  - Multi-select question cards with **Submit** `(0.25.0)`.
  - Multi-question stepped wizard card in one card with **Your own answer** fallback `(0.77.0)`.
  - Single-choice cards retain **Something else** free-text entry `(0.78.1)`; IME-safe Enter handling during text composition `(0.78.1)`.
  - Anti-duplication: Bot no longer repeats the question and options as plain chat text next to the card `(0.71.2)`.
  - Typing a follow-up leaves an open question card unanswered instead of auto-answering it `(0.75.2)`; answered state persists reliably `(0.77.0)`.
- **Shopping & Commerce Cards:**
  - Product cards with photos (swipeable per product), rating, price, store, up to 2 badges (e.g., *Top rated*) `(0.78.1)`.
  - 3–4 product results scroll in a horizontal carousel `(0.78.1)`.
  - Product detail view: in-stock options first, out-of-stock options disabled, **Buy now** initiates an order approval `(0.78.1)`.
  - **Order cards** (omitting *Ship to* for digital/non-shipping orders) and **Shipment tracking cards** showing carrier and delivery stage `(0.78.1)`.
  - Payment method selection card (**Pay with**) `(0.75.2, 0.33.0)` and purchase approval card (**Approve** / **Allow** / **Deny**; expired/declined/failed explicitly note no charge was made) `(0.30.0, 0.34.0, 0.35.0, 0.40.0)`.
- **In-Chat Interactive App Cards:**
  - Connectors with embedded UI (e.g., **Figma**, **Notion**, **Canva**) render as interactive cards directly inside chat `(0.70.2)`.
- **Draft Cards (Email & Slack):**
  - Editable **Email draft cards** (Gmail `0.45.0`, Outlook `0.60.0`, Bot's own email `0.70.2`) and **Slack draft cards** `(0.45.0)` with **Send** / **Discard** `(0.45.0, 0.77.0)` and **Disable drafts for this Bot** toggle `(0.64.0, 0.71.2)`.
  - Gmail draft cards support formatted rich text (headings, bold, lists) `(0.68.1)`, verified send-as **From** picker `(0.68.0)`, signature with inline logo `(0.68.0, 0.75.2, 0.77.0)`, and attachment file cards flagging unsent/modified/oversized/unscanned states `(0.71.2)`.
  - Slack draft cards show formatted preview, who gets notified, and warn if channel cannot be confirmed `(0.77.0)`.
- **Approval, Auto-Review & Rule Cards:**
  - One-sentence plain-English **Review an action** approval cards naming the Bot, app + logo, irreversible/sensitive flags, with command/reasoning tucked behind **View the full request** `(0.56.0, 0.68.0, 0.70.2, 0.75.2, 0.77.0)`.
  - Plain-text rule attribution (*Paused by your Ask first rule*, *Always allow added a rule*) with **Edit rule** deep-link `(0.67.0, 0.71.2)`.
  - Expired approval cards leave a chat line naming what expired `(0.75.2)` and offer **Always allow this in the future** `(0.59.0)`; timeout raised from 10 min → 30 min in app & Slack `(0.77.0)`.
  - **Auto-review rule cards:** Bot proposes adding, editing, or removing an Auto-review rule in plain sentences for user confirmation `(0.75.8, 0.77.0, 0.78.1)`.
- **Secure Forms, Chat Forms & Secret Request Cards:**
  - In-chat forms replacing browser screen handoffs for logins/fields `(0.44.0, 0.62.0)`.
  - Dedicated **Secure Form** window with site name & icon `(0.64.0)`, prefilled known fields editable before submit `(0.71.2)`, address street autocomplete + ZIP→city/state autofill `(0.77.0)`, multi-field login/checkout consolidation (replacing single-value secret request cards) `(0.71.2)`, embedded cross-origin iframe filling `(0.71.2)`, streamlined sign-in-code-only forms without extra text `(0.78.1)`, and checkout card forms `(0.68.1, 0.71.2)`.
- **Connector / Repository / Access Cards:**
  - In-chat **Connect** / **Reconnect** / **Authorize** cards for services and Git repos (GitHub, GitLab, Bitbucket, Azure DevOps) `(0.49.0, 0.62.0, 0.67.0, 0.75.2, 0.77.0)`.
  - Team Bot connector allow cards explaining access is scoped only to your own messages `(0.71.2)` `[Teams]`; expired/interrupted connector access cards explicitly notify the Bot `(0.77.0)`.
- **Tables, Spreadsheets, Diagrams, HTML & Slide Previews:**
  - Chat tables: decimal-aligned numeric columns, header sublines, summary rows, footnotes `(0.75.2)`, copy-for-Slack / copy-as-markdown button `(0.77.0)`, full-screen viewer with zoom `(0.77.0)`, horizontal scrolling within reply width + hover scroll arrows `(0.60.0, 0.71.2, 0.77.0)`, wide stretch across centered layout `(0.59.0)`.
  - Spreadsheet previews: cell/range selection, arrow-key navigation, `Cmd/Ctrl+C` copy, up to 10,000 rows `(0.56.0)`.
  - Diagrams: download chat diagrams as PNG `(0.25.0)`; Page diagram label wrapping and clean edge routing `(0.78.1)`.
  - HTML previews: Bot-generated HTML opens with live rendered preview + **Source** code tab + browser links `(0.31.0)`.
  - Slide decks: sample slide previews in chat, delivered as PowerPoint (`.pptx`) or Google Slides `(0.68.1)`.
- **Rich Inline Chips, Links & Previews:**
  - Source citations as compact citation chips; company names as **ticker pills** `(0.75.2)`.
  - Inline links display site favicons `(0.64.0)`; link previews fetch real titles for private Notion pages, GitHub issues/PRs, and Slack messages using connected accounts `(0.57.0)`.
  - **Pull Request chips/links:** show PR number, title, state (open/draft/merged/closed) `(0.34.0)`, hover preview card `(0.68.0)`, right-click copy link `(0.36.0)`, graceful fallback with **Try again** on load failure `(0.78.1)`.
  - Mentioned `@Bot` names open that Bot's chat (including multi-word Bot names) `(0.25.0, 0.75.2, 0.77.0)`; clickable Bot computer file paths open the file `(0.49.0)`.
  - Error & quota cards: dedicated chat cards explaining usage limit, rate limit, timeout, or safety-check block `(0.58.0, 0.71.2)`.

---

### 3.2 Chat UX, Composer & Conversational Behavior

- **Composer & Rich Input:**
  - Message box anchored at bottom even on empty chats `(0.19.0)`; centered column layout on wide windows `(0.59.0)`; Scroll-to-bottom button when scrolled up `(0.19.0)`.
  - Markdown/formatting input: `- ` / `1. ` auto-lists (`Shift+Enter` item, `Tab` nest, `Enter` sends) `(0.62.0)`; `> ` block quotes (`Backspace` lifts out) `(0.75.2)`; `Tab` inserts tab & multi-line paste preserves indentation `(0.44.0)`; `Cmd/Ctrl+Shift+V` plain-text paste `(0.30.0)`; pasting an image attaches it as a file `(0.30.0)`; compact staged attachments reorderable via drag or `Alt+Arrow` `(0.75.2, 0.78.1)`.
  - Emoji autocomplete via `:` in composer `(0.21.0)` (Turkish dotted-I search fixed `0.78.1`); spell check while typing with suggestions & Add to Dictionary `(0.62.0)`; macOS right-click **AutoFill** in text fields `(0.44.0)`.
  - Removed noisy triggers: typing `/` no longer pops a skills/actions menu `(0.68.1)`; typing `#` no longer pops the PR picker `(0.70.2)`.
  - Per-Bot draft state: attached files and active dictation stay bound to the Bot you started them in across Bot switches `(0.31.0)`; account switching clears queued drafts cleanly `(0.71.2)`.
- **Quotes, Replies & Reactions:**
  - Select text → `Cmd/Ctrl+L`, **Add to prompt**, or **Add to chat** pill quotes it into your next message `(0.62.0, 0.70.2)`; reply quotes jump to the original message on click `(0.70.2)`.
  - Emoji reactions sit on message bubbles with pop animation, instant optimistic display, recent emoji row, one latest reaction per person `(0.60.0, 0.70.2, 0.75.2)`, **right-click to pin favorite emoji** to lead quick reactions `(0.77.0)`, and Bots can add **and retract** reactions on user messages `(0.78.1)`.
- **Rich Output Formatting & Copy/Paste:**
  - Underline, subscript, superscript, highlight formatting `(0.20.0)`; numbered lists keep numbering across intervening paragraphs `(0.33.0)`; right-to-left (Arabic/Hebrew) bidirectional paragraph layout `(0.26.0, 0.30.0)`; sideways scrolling inside code blocks without shifting whole message `(0.52.0)`.
  - **Copy on reply** preserves rich formatting (headings, lists, links) when pasting into Slack, Gmail, Docs, or Notion, and selected copies paste as markdown `(0.78.1)` (plus clean line breaks/URLs in plain text `0.68.0`, Windows/Linux Unicode & curly quotes `0.71.2`).
- **Conversational Behavior & Working Status:**
  - **Dynamic working status:** short localized phrases in user's language (in-app & Slack) `(0.67.0, 0.77.0)`, immediate display for specific tool statuses (*Digging around*, *Thinking it through*, *Working on your computer*) while delaying generic ones (*Working on it*, *Thinking*) `(0.70.2, 0.75.8, 0.78.1)`; greetings/small talk show *"is on it"* / *"is working on it"* `(0.78.1)`; silent work shows just the animated Bot avatar `(0.70.2)`.
  - **Acknowledgment & follow-through:** Bots acknowledge before long work `(0.70.2)` (without duplicate acknowledgments `0.52.0`), warn before multi-minute browser/desktop tasks `(0.75.2)`, persist through long multi-page jobs `(0.35.0)`, and guarantee a final reply instead of silently stopping `(0.57.0, 0.60.0, 0.63.0, 0.77.0)`.
  - **Interruption, queueing & Stop:** user messages to a busy Bot take priority over queued inter-Bot / Cloud Agent / background updates `(0.59.0)`; rapid back-to-back messages all receive answers `(0.59.0, 0.77.0)`; **Stop** cancels background subagents, handed-off Bots, Cloud Agents, and Bot computer tasks, expiring pending approval cards `(0.53.0, 0.56.0, 0.68.1, 0.71.2)`.
  - **Link verification:** Bot opens URLs before sending them and omits broken links `(0.75.2)`.
  - **Delivery & Resend:** optimistic sent state with 2s progress bar `(0.57.0)`, upload progress bar for attachments `(0.70.2)`, explicit **Failed to send** with **Resend** / **Delete** `(0.62.0, 0.77.0)`, message timestamps on hover `(0.44.0)`, chat-level safety-block recovery after reset `(0.75.5)`.
- **Navigation, Sidebar & Search:**
  - **Bot-colored 1:1 chats** (user bubbles match Bot's accent color; toggleable via `Accent → Black`) `(0.68.1)`.
  - Sidebar organization: draggable sections including **Unassigned** `(0.68.0)`, **Hidden Bots** collapsible section with *Show in sidebar* `(0.57.0)`, multi-select hide `(0.36.0)`, right-click chat rename `(0.46.0)`, **View Unread** filter on Mac `(0.70.2)`, Bots reopen to last active tab `(0.51.0)`, single-column Bot details pane (`Media`, `Computer`, `Routines`, `Library`, `Tasks`) `(0.62.0, 0.63.0, 0.75.2)` resizable by drag `(0.29.0)` with sliding chat transition `(0.77.0)`.
  - **Command palette / Search (`Cmd/Ctrl+K`):** unified search across Bots (unread first `0.26.0`, exact matches first `0.60.0`), settings, actions, routines, plugins (`0.68.0`), files, links, and messages (quote search for all messages `0.54.0`), plain-text latest message previews, `Ctrl-N`/`Ctrl-P` Mac navigation `(0.77.0)`, works while a Page is open `(0.75.2)`.
  - **Keyboard shortcuts sheet (`Cmd+/`)** accessible from Help, profile menu, and command palette `(0.75.2)`.
  - **Copy deep links** to Settings sections, individual settings, and plugins `(0.24.0, 0.77.0)`, with real setting/plugin names when Bots write links `(0.28.0)`.

---

### 3.3 Connectors & Auth / Networking (Complete Connector Inventory)

#### Exhaustive List of Every Connector / Service / Integration Mentioned (51 Distinct Entries)

1. **1Password** — Native macOS integration (`0.53.0`), Windows/Linux app detection (`0.77.0`), **zero-shared-vault** per-login approval fill where 1Password fills the Bot's browser without exposing credentials (`0.77.0`), Auto fill toggle (`0.53.0`), OTP + password fill (`0.54.0`), retry/recovery from sleeping extension or expired approval (`0.70.2, 0.77.0`), sign-in completion check (`0.55.0`).
2. **Apple ID** — Sign-in form filling in Bot's browser (`0.77.0`).
3. **Azure DevOps** — Repository access card (`0.49.0`).
4. **Bank / Brokerage Connectors** — Explicit safeguard requiring user confirmation before sharing returned financial data anywhere else (`0.70.2`).
5. **Bitbucket** — Repository access card (`0.49.0`) and connection completion (`0.53.0`).
6. **Canva** — Interactive in-chat app card (`0.70.2`).
7. **Cloudflare** — Proactive connector offer on Cloudflare sign-in page (`0.78.1`).
8. **Coinbase** — Proactive connector offer on Coinbase sign-in page (`0.78.1`).
9. **Confluence** — Site lookup on first try (`0.77.0`).
10. **Cursor** — Onboarding daily-tool selector (`0.37.0`), Cloud Agent *Open in Cursor* (`0.31.0`), Cursor Pro subscription access (`0.27.0`).
11. **Datadog** — Team admin-configured plugin settings (e.g., Datadog site) inherited by Team Bots (`0.71.2`) `[Teams]`.
12. **Figma** — Interactive in-chat app card (`0.70.2`).
13. **GitHub** (Built-in) — Repo listing, commit comparison, PR commit listing, branch/issue comments (`0.75.2`), releases, tags, labels, sub-issues, discussions, collaborators, branch creation, multi-file PR reviews (`0.56.0`), single-PR routine triggers (`0.25.0, 0.56.0`), PR chips/hover previews (`0.34.0, 0.57.0, 0.68.0, 0.78.1`), repo access grant link (`0.49.0, 0.70.2, 0.71.2`), single *Connect GitHub* CTA (`0.52.0, 0.71.2`), per-tool toggles (`0.54.0`), browser sign-in handoff connector offer (`0.77.0`), disconnect works offline (`0.55.0`).
14. **GitLab** — Repository access card (`0.49.0`).
15. **Glean** — Custom Glean MCP URL entry + browser sign-in (`0.70.2`).
16. **Gmail** (Built-in) — Drafts & sends (`0.45.0`), rich-text formatting (`0.68.1, 0.78.1`), file attachments from Bot computer (`0.53.0, 0.75.2, 0.78.1`), verified send-as addresses & From picker (`0.68.0, 0.70.2`), reply all, forward with note, label colors (`0.75.2`), Spam folder search & move to inbox (`0.68.1`), quoted replies & signatures with inline logos (`0.68.0, 0.70.2, 0.75.2, 0.77.0`), multi-account picker & single-account removal (`0.67.0, 0.77.0`), sign-out proactive alert from primary Bot (`0.77.0`), OTP/verification-link reading (`0.70.2`), rate-limit backoff (`0.68.1, 0.77.0`), Ask first / Block alias enforcement (`0.77.0`), non-Gmail Google account handling (`0.77.0`), thread first-message fallback (`0.71.2`).
17. **Google Ads** — Proactive connector offer strictly on Google Ads sign-in pages (`0.78.1`).
18. **Google Calendar** — Batch create/update/delete multiple events (`0.75.2`), paired suggestion after connecting Gmail (`0.77.0`), default scheduling calendar offer (`0.75.8, 0.77.0`), all-day event date fidelity & multi-calendar search (`0.70.2`), smart reconnect only when permission is grantable (`0.78.1`).
19. **Google Docs** — Rich paste formatting target (`0.78.1`).
20. **Google Drive** — File upload (`0.53.0`), multi-account Google picker & independent removal (`0.77.0`).
21. **Google Slides** — Slide deck delivery (`0.68.1`), large live deck edits (`0.75.2`), display naming (`0.75.5`).
22. **Gusto** — Proactive connector offer on Gusto sign-in page (`0.78.1`).
23. **Jira** — Site lookup on first try (`0.77.0`).
24. **Linear** — Routine trigger on Linear issue (`0.17.0`).
25. **Meta Ads** — Proactive connector offer on Meta Ads sign-in page (`0.78.1`).
26. **Microsoft Teams** — Routine trigger on Microsoft Teams message (`0.17.0`); Admin Setup Checklist step (`0.55.0`).
27. **Notion** — Interactive in-chat app card (`0.70.2`), Notion link acceptance in tool calls (`0.70.2`), private Notion page link preview titles (`0.57.0`), rich paste target (`0.78.1`).
28. **Okta Verify** — Keyring credential persistence across Bot computer recreations (`0.77.0`).
29. **OneDrive** — File upload (`0.53.0`).
30. **Outlook & Outlook Calendar** — Editable email drafts (`0.60.0`), bulk archive/move/delete/flag/mark read-unread (`0.71.2`), labeled account support (`0.58.0`), Authorize card on extra scopes (`0.70.2`), verification code reading (`0.70.2`), calendar fallback when Outlook is in use (`0.75.8, 0.77.0`).
31. **PagerDuty** — Routine trigger on PagerDuty incident (`0.17.0`).
32. **PowerPoint** — Slide deck `.pptx` generation & delivery (`0.68.1`).
33. **QuickBooks / QuickBooks Online** — Connector launch (`0.70.2`), browser sign-in handoff offer (`0.77.0`), connect-card auto-resume (`0.77.0`).
34. **Railway** — Proactive connector offer strictly on Railway sign-in pages (`0.78.1`).
35. **Salesforce** — Multi-server plugin UI displaying each server as a separate sign-in row (`0.75.5`).
36. **Sentry** — Routine trigger on Sentry alert (`0.17.0`).
37. **Shop Pay** — Shop checkout + one-time Shop card (`0.75.2`), Vault Payments connection & default payment priority (`0.78.1`).
38. **Slack** — Deep native channel + connector (detailed in Section 3.5).
39. **Square** — Proactive connector offer strictly on Square sign-in pages (`0.78.1`).
40. **Stripe & Stripe Link** — Stripe customer/invoice/subscription/payment calls (`0.71.2`); Stripe Link payments (`0.30.0, 0.70.2`), saved Link wallet card picker (`0.33.0`), Link one-time cards in US & Canada (`0.77.0`).
41. **Tailscale** — Tailscale plugin gated to supported accounts (`0.78.1`); Tailscale Funnel recommendation for exposing private MCP servers (`0.70.2`).
42. **TikTok for Business** — Proactive connector offer on TikTok for Business sign-in page (`0.78.1`).
43. **TradingView** — Proactive connector offer strictly on TradingView sign-in pages (`0.78.1`).
44. **Vercel** — Runtime logs clamped to plan retention (`0.77.0`), team permission fallback (`0.70.2`), reconnect card (`0.68.1`).
45. **Workday** — Connect-card auto-resume (`0.77.0`).
46. **X (Twitter)** — Account-less X search & reading posts/profiles (`0.70.2`), unsupported search filter normalization (`0.71.2`), rate-limit avoidance (`0.71.2`), X account auto-connection when asking about your X account (`0.75.5`), X-based onboarding non-blocking first reply (`0.78.1`), dynamic tool/field discovery without reconnecting (`0.75.8`), plain answer on unsupported X followers query (`0.75.5`), reconnect card (`0.68.1`).
47. **X Money** — One-tap connect from chat/connector/checkout (`0.75.2, 0.75.8`), auto-connected with X (`0.75.5`), balance/activity/card queries auto-install X Money (`0.75.5`), checkout payments (`0.70.2`), Money tab link if unconfigured (`0.77.0`), fresh sign-in on Reconnect (`0.77.0`).
48. **Xero** — Local plugin on Bot computer receiving user-entered settings (`0.70.2`).
49. **YouTube** — Proactive connector offer on YouTube sign-in page (`0.78.1`).
50. **Zoho / Zoho CRM** — Regional data-center selector prior to sign-in (`0.75.2`), connect-card auto-resume (`0.77.0`).
51. **Custom MCP Servers, Custom OAuth & Grok-Linked Connectors:**
    - Custom MCP servers with **private Certificate Authorities** (user-approved CA; audited in Enterprise) `(0.77.0)`.
    - Custom OAuth client plugins displaying exact **callback URLs** to register `(0.75.2)`.
    - **From Grok** section in Connect Apps listing connectors synced from Grok `(0.78.1)`, with full tool parameter schemas exposed `(0.71.2)`.
    - **Built-in Bot Email** (`name@` + `name+tag@`) `(0.70.2, 0.71.2)` (see Section 3.5).

#### Connector UX, Lifecycle & Networking
- **Marketplace → Connect Apps Evolution:** Unified Marketplace (`0.41.0, 0.48.0`) → focused purely on plugins (`0.63.0`) → renamed **Connect Apps** with logos, category chips, *Recommended for you*, most-installed sorting, CJK/English search, *From Grok*, and single-click Add+Sign-in (`0.60.0, 0.67.0, 0.70.2, 0.75.2, 0.77.0, 0.78.1`).
- **Auth & Reliability:** 20-min browser sign-in with *Copy link* / *Reopen link* (`0.75.2`), up to 1-hour completion window (`0.77.0`), *Still signing in?* prompt after 10 min (`0.78.1`), dynamic port collision handling (`0.67.0`), auto-resume after connect (`0.62.0, 0.77.0`), immediate skill availability after mid-turn install (`0.75.8`), connector calls wait up to 2 min + progress extensions (`0.71.2`) and 3-min hard timeout (`0.17.0`), rate-limit backoff (`0.70.2`), binary/image responses preserved properly (`0.75.8`), connector tools stay available while Bot computer sleeps (`0.71.2`), human-readable connector names everywhere instead of internal IDs (`0.78.1`), Bots never remove/rename a connector unless explicitly requested (`0.77.0`).
- **Networking & Egress Routing:**
  - **Route traffic through this computer** (initially *Route egress through this desktop* `0.50.0`): routes Bot computer web traffic through user's desktop (`0.50.0`), plain HTTP support & offline detection (`0.77.0`), auto-reconnect on VM wake (`0.75.8, 0.78.1`), count of private/VPN blocked sites shown in Settings (`0.75.5`), resilience against single refused third-party sub-hosts (`0.78.1`), admin disablement state (`0.67.0`) `[Teams]`.
  - **Enterprise Network Controls & Proxies:** TLS-inspecting corporate proxies supported via system root certs (`0.63.0`), direct-connect default unless system proxy enabled (`0.75.2`), Enterprise network access policy (`0.21.0`) applied to sleeping VMs on wake (`0.56.0`) `[Enterprise]`, firewall/VPN block detection with *Retry* (`0.31.0`).

---

### 3.4 Coding, Cloud Agents & App Building / Publishing

- **Cloud Agents & Projects:**
  - **Projects (`0.57.0`):** Bots can launch a *Project*—a Cloud Agent that plans work and spawns/coordinates its own subagents.
  - **Custom Modes (`0.78.1`):** Bots start Cloud Agents in a named custom mode and send follow-up replies in that mode.
  - **Live Control:** Instant follow-ups to running Cloud Agents (`0.77.0`); instant cancel, archive, and unarchive (`0.20.0`); **Stop** on parent Bot also stops launched Cloud Agents (`0.56.0`). <!-- allow-word: glossary -->
  - **Deduplication & Output:** Retries no longer duplicate Cloud Agent launches (`0.31.0`); files from Cloud Agents load in chat even while Bot computer is asleep (`0.71.2`); commits preserve user's `Co-authored-by` line (`0.77.0`).
  - **Open In & Tasks Tab:** *Open in Web* vs. *Open in Cursor* preference remembered (`0.31.0`); Bot details **Tasks → Coding** tab prunes deleted/expired runs and flags stalled statuses as *Status unavailable* (`0.63.0`).
  - Works even when team restricts who can directly use Cloud Agents (`0.37.0`).
- **Built-in Code Review & Git Workflows:**
  - Built-in code review tools act with the user's access and **never self-approve the user's own PR** (`0.78.1`).
  - Deep GitHub operations: multi-file PR review, branches, commits comparison, PR commits, releases, tags, labels, sub-issues, discussions, collaborators (`0.56.0, 0.75.2`).
  - Multi-provider Git repo connect card: GitHub, GitLab, Bitbucket, Azure DevOps (`0.49.0`); configurable PR link destination (user/team preference, default GitHub) (`0.17.0`).
- **App / Artifact Building & Publishing:**
  - **Pages** as interactive publishable reports, memos, and dashboards with pointer capture, full-screen, PDF export, and org/team/public sharing (`0.70.2, 0.75.2`).
  - **HTML file generation** with live rendered preview and Source view (`0.31.0`).
  - **Bot Template Publishing:** share personal/team Bots as reusable templates (public or team-only), update templates, view template details, publish while computer sleeps, **Verified** badge for Grok Bot team templates, Bots can search and link matching templates in chat (`0.30.0, 0.37.0, 0.41.0, 0.70.2, 0.77.0, 0.78.1`).

---

### 3.5 Messaging Channels & Connected Apps

- **Slack (Personal & Team Bots):**
  - Full Team Bot Slack integration (`0.61.0`): DMs, thread replies (including channel-broadcast thread replies `0.75.5`), channel reading, workflow mentions, starting new posts, preserving links/code/tables, posting multiple images (`0.62.0`), editing own messages with muted `(edited)` label (`0.75.8, 0.77.0`), and removing own reactions (`0.77.0`).
  - **Context & Etiquette:** checks reply target before acting, answers DM follow-ups in thread, checks audience visibility before posting in shared channels (`0.77.0`), stays quiet on untagged non-actionable/emoji-only thread replies (`0.68.1`), supports user-group mentions while blocking `@here`/`@channel` pings (`0.68.1`), records **who requested** every Slack message so thread participants can ask (`0.75.5`).
  - **Research & Routines in Slack:** asking to investigate/research gets a researched answer (`0.75.2`); manage routines directly from Slack (`0.61.0`); routine replies in Slack threads keep the Bot following the thread without `@mention` (`0.75.5`); routines tag users in-thread when a personal connector is needed (`0.78.1`); message-listener routines see attached images (`0.77.0`).
  - **Approvals & Security in Slack:** in-thread **Review an action** approval cards only the requester can answer (`0.63.0, 0.75.8`), Allow once / Skip for background connector requests (`0.77.0`), unlinked Slack users receive clear notice and cannot access owner's logins or private data (`0.77.0, 0.78.1`).
  - **Setup & Identity:** direct Connect to Slack, admin approval workflow (*Send request in Slack* → *Awaiting admin approval* → *Resubmit* / denied timestamp) (`0.62.0, 0.71.2`), Slack-safe fallback names for emoji/non-Latin Bot names (`0.63.0`), clean *Remove from Slack* disconnect (`0.78.1`), cross-account connect link recovery (`0.78.1`), Bot-to-personal-Bot messaging from Slack replying privately in Grok Bot (`0.63.0`).
- **Bot's Own Email Channel:**
  - Bots claim their own dedicated email address to send & receive mail (`0.70.2`) and support **plus-tagged subaddresses** (`name+shop@`) with tag-scoped routines (`0.71.2`).
  - Forwarding from Bot's inbox preserving formatting, images, and attachments (`0.75.5`).
  - Incoming mail preserves verification/sign-in hyperlinks (`0.71.2`), handles non-English names/subjects, long headers, small inline images, and thread continuity (`0.70.2, 0.71.2`).
  - Outgoing deliverability & compliance: one-click unsubscribe header on every 1:1 outgoing email (`0.75.2, 0.77.0`), automatic suppression of permanently bounced addresses (`0.77.0`), retry on mail-server timeout (`0.78.1`), multi-account sender disambiguation (`0.70.2`), explicit notice when Agent email is disabled (`0.70.2`).
- **Microsoft Teams:** Message-triggered routines (`0.17.0`) and admin Setup Checklist integration (`0.55.0`).
- **Email Connectors (Gmail & Outlook):** Full read/draft/send/bulk/attachment/signature/verification-code workflows (see Section 3.3).

---

### 3.6 Routines, Triggers, Proactivity & Check-ins

- **Trigger Types:**
  - **Schedule:** one-time reminders (labeled *Once* with date/time `0.56.0`), hourly, interval, and daily anchored to creation time (`0.31.0`), auto-adapting to user's current time zone unless pinned in Settings (`0.71.2`, fixed UTC bug on first chat `0.78.1`, `Europe/Kyiv` added `0.77.0`).
  - **Webhook:** per-routine **Webhook URL** and **Webhook key** (hidden until revealed `0.75.2`), receives full request body payload (`0.21.0, 0.27.0, 0.78.1`).
  - **Event-driven triggers:** GitHub single-PR watch (auto-removes on merge/close `0.25.0, 0.56.0`), Microsoft Teams message, Linear issue, Sentry alert, PagerDuty incident (`0.17.0`), Slack channel/message listeners (including images `0.77.0`, Team Bot shared channels `0.75.8`), and Bot email inbox / `+tag` mail triggers (`0.71.2, 0.75.2`).
- **Lifecycle, UI & Limits:**
  - Create, edit, pause/resume (canceling queued runs `0.39.0`, conflict-safe across devices `0.75.2`), test, and delete routines via right-click context menu in details pane (`0.51.0, 0.52.0, 0.68.0`).
  - Each routine run opens in its own sub-chat with **Close Chat** (`0.36.0`); saving summarizes trigger + delivery target (`0.70.2`); deleted routine chips show `(deleted)` (`0.67.0`); notice if routines paused while away (`0.33.0`).
  - Rate limit tripled: **300 runs/hour total** (up from 100), **200 runs/hour per routine** (`0.75.5`).
  - Team Bot collaborators can be permitted to create routines from Configure (`0.75.2`) `[Teams]`.
- **Execution Behavior & Resilience:**
  - Routines can read the Bot's inboxes (`0.75.2`); if user messages Bot during a routine run, routine re-runs afterward (`0.24.0`); routine results still deliver even if user messages mid-handoff (`0.75.2`).
  - Routine sends still pause as drafts (`0.75.5`); routines hitting a signed-out connector post a Reconnect card at most once/day (`0.75.2`) and ask in chat when a site sign-in is needed instead of stopping silently (`0.71.2`).
  - Editing a routine is no longer flagged as risky by Auto-review (`0.75.8`).
- **Proactivity (Primary Bot):**
  - **Primary Bot** (marked with a star; Team Bots excluded `0.68.0`) proactively spots work it can take off your plate and offers to handle it (`0.66.0`).
  - Primary Bot also proactively alerts you if Gmail signs you out / revokes access (`0.77.0`) and hosts imported AI memories (`0.77.0`).

---

### 3.7 Bot Computer, Browser & Files

- **Bot Computer (Cloud VM) Capabilities & Performance:**
  - Screen upgraded from `1280 × 800` → **`1920 × 1200`** (`0.68.1`).
  - Modifier-key input support (`Shift`, `Ctrl`, `Alt`, `Command` + click/drag/scroll `0.20.0`), `Cmd+V` terminal paste (`0.19.0`), IME composition for CJK/accented typing (`0.32.0`), faster settle times and screenshot capture (`0.68.1`).
  - Full-screen viewer opens in **Watching** mode until **Take control** (`0.70.2`), opens live immediately without double Connecting screen (`0.68.0`), keeps last frame while reconnecting (`0.39.0`), follows active browser tab (`0.78.1`), clicks on *Computer is asleep* preview wake in place (`0.71.2`), stays *Asleep* during brief background wakes (`0.78.1`).
  - Non-blocking app startup while VM boots (`0.71.2`); switching chats/focusing window never wakes a sleeping VM (`0.70.2`); publishing/sharing/deleting Bots works while VM sleeps (`0.70.2`).
  - **Persistence & Recovery:** system keyring (e.g., Okta Verify) persists across VM recreations (`0.77.0`); files & logins survive VM updates while apps/packages are refreshed (`0.21.0, 0.26.0`); Reset/Recover preserves current disk if saves were refused (`0.78.1`); low-disk warning lists largest files and only deletes with approval (`0.71.2`); non-interactive hang prevention on package install prompts (`0.77.0`); OOM resilience & faster crash recovery (`0.77.0`); background command waiting (*Waiting on results*) (`0.70.2`); VM adopts user's time zone (`0.53.0`).
  - **Safety fallback:** if a safety filter blocks a computer task, Bot retries on another model before asking user to intervene (`0.77.0`).
- **Bot Browser:**
  - Human-like input: types one character at a time and moves mouse on every filled website (`0.78.1`).
  - Faster page-settle waits (`0.63.0`), 25s stuck-page timeout, crashed tab recovery, large upload support (`0.68.1`), multi-Bot screen isolation & cleanup on Bot deletion (`0.57.0, 0.62.0`), persistent site logins across browser/VM restarts (`0.49.0, 0.62.0, 0.77.0`), disabled browser save-password prompt (`0.52.0`), WebAuthn / security-key prompt support during takeover (`0.37.0, 0.46.0, 0.77.0`).
  - Full-resolution / tall-page screenshots (`0.77.0`), save web page as PDF (`0.70.2`), preserve download filenames (`0.70.2`), resilient off-screen / dynamic / reordered form-field filling (`0.45.0, 0.46.0, 0.53.0, 0.55.0`).
  - Proactive connector offers on sign-in handoff pages (`0.75.5, 0.77.0, 0.78.1`)—connecting ends the handoff automatically.
- **User's Local Computer Execution:**
  - Settings → Computer separates *Your computer* from *Bot's computer* (`0.70.2`); per-computer execution policy (`Always allow`, `Ask every time`, `Never allow`) (`0.29.0, 0.36.0`); `Allow once` overrides `Never allow` (`0.37.0`); remove other computers (`0.68.0`); cross-computer approval from another signed-in device (`0.30.0`); Mac automation command approvals (`0.37.0`).
  - Reliability: reconnects after reboot/sleep/Wi-Fi/VPN changes (`0.21.0, 0.58.0, 0.71.2`), detects sleep within 2 min (`0.71.2`), never silently reroutes work meant for an offline computer to another machine (`0.71.2`), local background servers survive command exit (`0.71.2`), file copy doesn't block running commands (`0.77.0`).
- **Files:**
  - Clickable file paths open VM files (`0.49.0`), Files search on Bot computer (`0.21.0`), files >4 MB transfer cleanly (`0.44.0`), files load while VM sleeps (`0.71.2`) or wake VM on click (`0.70.2`), race-condition check if file changes during download (`0.78.1`), cross-chat file reuse (e.g., Slack uploads) (`0.78.1`), Bot reads user's private files in 1:1 chats without asking (`0.75.8`).

---

### 3.8 Voice, Phone Calls & Meetings

- **Voice Calls (Desktop & Mobile):**
  - Context-aware calls drawing on earlier calls and recent chat with the Bot (`0.75.2`).
  - **Team Bot voice chat** (`0.65.0`) `[Teams]`: teammates call a Team Bot within their private 1:1 thread.
  - Phone voice call wakes the Bot's sleeping computer so it can act afterward (`0.71.2`).
  - Playback speed control including **0.5x** (`0.70.2`); Bot keeps user-selected voice, speed, and language (`0.63.0`).
  - Resilience: auto-reconnects on network drops/crashes keeping the same conversation (`0.71.2, 0.75.2`), picks microphone back up (`0.75.2`), honors Settings microphone with fallback (`0.58.0`), Bot answers while user is muted (`0.75.2`), hanging up mid-task lets Bot finish and post result to chat (`0.58.0`), accurate local date/timezone (`0.70.2`), clean incremental transcripts without repetition or noise tags (`0.71.2`).
- **Voice Memos & Audio:**
  - Synced word-by-word transcript highlighting with click-to-seek playback (`0.57.0`); playable on any plan with Grok Bot access (`0.58.0`).
  - Bots can send audio files (MP3, M4A, WAV) (`0.70.2`).
- **Dictation (Voice Input):**
  - Press/hold `Cmd+D` (`Ctrl+D` on Windows/Linux) to dictate (`0.20.0`), live streaming transcription into composer as you speak (`0.77.0`), automatic spoken-language detection (`0.24.0`), single `Enter` sends voice note (`0.75.2`), bound to originating Bot (`0.31.0`).
- **Meetings & Scheduling:**
  - Smart calendar scheduling using connected Google Calendar or Outlook Calendar, batch event edits, multi-calendar checks, and proactive calendar pairing after Gmail (`0.70.2, 0.75.2, 0.75.8, 0.77.0`). *(No dedicated meeting recorder/bot participant feature appears in this 0.17.0–0.78.1 window.)*

---

### 3.9 Memory, Skills & Personalization

- **Memory:**
  - **Import Memory to Grok Bot** (Settings) migrates preferences and context from another AI assistant into the primary Bot (`0.77.0`).
  - Cross-chat personal Bot memory scoped strictly to owner (`0.75.2`); per-teammate private notes on Team Bots carrying across app, 1:1s, Slack, and routines (`0.61.0, 0.77.0`) `[Teams]`.
  - Concurrency & performance: concurrent saves to the same memory no longer overwrite (`0.78.1`); fast replies even with large memory/skill stores (`0.59.0`).
- **Skills & Templates:**
  - Plugin skill limit raised **8×+ from 24 → 200 skills** (`0.71.2`).
  - Mid-turn plugin install exposes skills immediately (`0.75.8`); Team Bots follow connector skill guides allowed by teammates (`0.77.0`) `[Teams]`.
  - Template skills listed under *Private skills* labeled *From template* (`0.77.0`); Add skills dialog UX cleanup (`0.78.1`).
  - **Built-in Templates & Guides:**
    - Commerce/subscription templates: **Order Concierge**, **Deal Watcher** (`0.77.0`), **Try it, don't pay for it** (free-trial auto-cancel/remind), **Find unused subscriptions**, **Watch subscription prices** (`0.78.1`).
    - Built-in site guides with direct links/steps for popular travel, food, shopping, and shipping sites (`0.59.0`).
- **Avatars, Identity & Onboarding:**
  - Bots can self-update their title, avatar shape, and avatar color (`0.51.0`).
  - Refreshed larger-eyed avatar design + shapes: **square, sparkle, clover, flower, heart, house, star** (`0.64.0`) and **Halloween pumpkin** (`0.75.5`); large avatar uploads >3 MB supported (`0.75.2`); avatar editor explains declined image prompts (`0.60.0`).
  - Onboarding creates your first/primary Bot (`0.51.0`), asks what you work on most + daily tools (e.g., Cursor) (`0.31.0, 0.37.0`), supports X setup without blocking (`0.78.1`), greets in your selected language (`0.39.0, 0.54.0`), and skips onboarding on reinstall (`0.75.2`).
- **Internationalization (33+ Languages Explicitly Added in This Window):**
  - `0.21.0`: Simplified Chinese, Traditional Chinese (incl. Cantonese detection `0.39.0`), Japanese, Korean, Hindi, Spanish, Portuguese (split into *Português (Brasil)* & *Português (Portugal)* `0.77.0`), French, German, Polish.
  - `0.28.0`: Russian, Turkish, Italian, Swedish.
  - `0.30.0`: Arabic, Ukrainian, Dutch, Greek, Afrikaans, Hebrew (with RTL layout).
  - `0.39.0`: Vietnamese, Indonesian.
  - `0.40.0`: Urdu, Thai, Bengali.
  - `0.58.0`: Czech, Danish, Finnish, Hungarian, Norwegian Bokmål.
  - `0.68.0`: Marathi, Tamil, Telugu, Swahili, Hausa.
  - Native + localized language names (`0.39.0`), localized plugin categories (`0.39.0`), Follow System auto-selection (`0.58.0`).

---

### 3.10 Commerce, Travel, Flights, Restaurants & Events

- **End-to-End Shopping & Checkout:**
  - Product discovery cards & carousels, photo swiping, badges, in-stock prioritization, **Buy now** approval (`0.78.1`).
  - Post-purchase **order tracking** with shipping/arrival notifications and shipment carrier/stage cards (`0.78.1`).
  - **Order Concierge** & **Deal Watcher** templates for orders, refunds, returns, price tracking, and coupons (never buying without OK) (`0.77.0`).
  - **Subscription Management:** Bots look up renewal prices/dates and cancel subscriptions (with confirmation), plus *Try it, don't pay for it*, *Find unused subscriptions*, and *Watch subscription prices* templates (`0.78.1`).
  - Accurate multi-currency spend tracking (non-USD not miscounted as USD) (`0.78.1`).
  - Consumer-protection honesty guardrail: when asked what happens if an order goes wrong, Bot only cites protections it actually read and never promises refunds (`0.77.0`).
- **Payments & Vault:**
  - **Vault** (`0.75.5`): stores logins, payment cards, and grouped **Contact info** (multi-email, multi-phone, primary toggle, addresses with autocomplete, per-entry *Hints*, CSV password import) (`0.77.0, 0.78.1`); Bots can update saved Vault entry names/hints/cards (`0.77.0`).
  - **Vault Payments tab** (`0.77.0, 0.78.1`): set preferred payment priority across **Vault cards**, **Shop Pay** (Shop checkout + one-time Shop card `0.75.2`), **Stripe Link** (saved Link wallet `0.33.0` + US/Canada one-time cards `0.77.0`), **X Money** (`0.70.2, 0.75.2`), and store-connector native checkout options (`0.78.1`), tried in deterministic order (`0.77.0`) while always requiring purchase approval (`0.30.0, 0.77.0`).
  - Chat card-photo/detail checkout parsing + Secure Form fallback for missing CVV/verification codes (`0.71.2`).
- **Travel, Food, Shipping & Events:**
  - Built-in Bot guides with direct links and booking/ordering steps for popular **travel, food, shopping, and shipping** sites (`0.59.0`).
  - Calendar event batch creation/editing/deletion (`0.75.2`) and all-day event accuracy (`0.70.2`). *(No dedicated flight/hotel/restaurant-reservation cards beyond site guides & general commerce cards appear in this early window.)*

---

### 3.11 Library, Media & Attachments

- **Library & Pinning:**
  - Per-Bot **Library** tab listing shared Pages, files, and links grouped by *Today*, *This week*, *Older* (`0.62.0`).
  - **Pin** pages, files, and links to a synced **Pinned** top section (`0.75.2`) + hover pin controls on Team Bot Library rows (`0.78.1`) `[Teams]`.
  - Hover/focus preview metadata (sender, timestamp, Page visibility) (`0.75.2`), faster Library load for large teams (`0.75.2`), Team Bot Library *Shared with your team* section (`0.77.0, 0.78.1`) `[Teams]`, personal Pages preserved after team removal (`0.77.0`).
- **Media Creation & Viewing:**
  - **Video generation** from text prompts or shared images (`0.75.2`), including from handed-off subagent tasks (`0.75.2`).
  - **Image generation** with strict reference-image validation (`0.78.1`) and handed-off task image creation (`0.75.2`).
  - **HEIC / HEIF** iPhone photos render inline as images in chat, viewer, and Media tab (`0.54.0`), preserving EXIF upright orientation (`0.77.0`).
  - Full-screen image & video viewer: click-to-zoom, Escape/outside-click close (`0.53.0`), download/save video (`0.24.0, 0.49.0`), playback speed menu (`0.70.2`), formatted/clickable captions seated closer to image (`0.71.2, 0.78.1`), hover Copy/Download on captioned images (`0.75.2`), live title tracking (`0.77.0`), RTL close-button clearance (`0.77.0`).
- **Attachments:**
  - Limits dramatically raised: up to **250 MB per file**, **1 GB per video**, **20 attachments per message** (up from 6, 200 MB total cap notice) (`0.71.2`).
  - File cards show type, name, size (`0.75.2`); duplicate filenames auto-numbered (`report.pdf (2)`) (`0.71.2`); *Download* & *Download all* from message menu (`0.21.0`); drag-to-drop overlay reliability (`0.78.1`); drag/Alt+Arrow reordering (`0.75.2`); Windows thumbnail previews (`0.31.0`).

---

### 3.12 Permissions, Security, Privacy & Quotas

- **Auto-Review & Permissions System:**
  - Dedicated **Settings → Permissions** listing **Always Ask** and **Allow without Asking** (*Custom Rules* `0.68.0`) with individual *Add Rule* buttons (`0.77.0`).
  - Smart friction reduction: second-look check before prompting (`0.75.8`), allows undoable private actions & user-requested background work/emails/Slack messages (`0.75.5, 0.77.0`), keeps approvals across open-tab changes (`0.77.0`), verifies explicit user approval before irreversible actions (send/post/buy/delete) (`0.70.2`), strictly respects stop-before boundaries (e.g., draft-only requests) (`0.75.5`), stops retrying after user denial (`0.75.5`), and enforces Ask first/Block rules across tool aliases (`0.77.0`).
  - Enterprise admins can **require Auto-review** and enforce team-wide **Auto-Review Rules** (`Required by your admin`) (`0.45.0`) `[Enterprise]`.
- **Secrets, Vault & Credentials:**
  - Personal Vault & **Team Bot Vault** (managers store shared team logins under Configure → Tools) (`0.75.5, 0.78.1`) `[Teams]`.
  - **Team Secrets** on dashboard injected as env vars into **Team Setup scripts** (`0.21.0, 0.59.0, 0.78.1`) `[Enterprise]`.
  - Masked passwords/secrets in UI (`0.41.0, 0.77.0`); Bot uses passwords/codes user already shared in chat instead of refusing (`0.75.2`).
- **Enterprise Governance, Compliance & Data Deletion:**
  - **Audit Logs** record Bot creation, access changes, team setup, computers, group chats, templates, skills, plugins, routines, sharing/deletion, and trusted CA certificate changes (`0.40.0, 0.57.0, 0.77.0`) `[Enterprise]`.
  - **Action Recording** logs Bot actions, tool results, and subagent/Cloud Agent handoffs while redacting card numbers and access tokens (`0.30.0, 0.58.0`) `[Enterprise]`.
  - **Data & VM Lifecycle:** **Terminate Inactive Computers** after 30 days without a message (`0.58.0, 0.78.1`); **Manage Bot Computers / Delete VMs and Data / Manage Member Computers and Data** via dashboard or **Admin API** (`0.54.0, 0.71.2, 0.75.2`) `[Enterprise]`.
  - **Privacy Mode:** keeps conversations off Bot's computer (`0.25.0`), per-account privacy setting when outside teams (`0.33.0`), team-scoped Privacy Mode (Legacy) isolation (`0.71.2`).
  - **Sharing & Capability Controls:** Team admins can restrict Bot sharing to admins (`0.77.0, 0.78.1`), restrict Page sharing (`0.75.2`), control template publishing (public / team-only / disabled) (`0.30.0, 0.77.0`), disable **Messaging between Bots** (`0.71.2`), disable plugins (`Disabled by team admin`) (`0.77.0`), and group VM controls under *Security & compliance* (`0.78.1`) `[Teams]`.
  - **Permanent Deletion:** Deleting a Bot permanently erases chats, memory, routines, attachments, and Slack app (`0.75.2`); account deletion previews data loss (`0.75.2`).
- **Quotas & Usage Limits:**
  - Usage limit banners with contextual CTAs (*Upgrade*, *Set Spend Limit*, *Request Upgrade*) that auto-dismiss once back under limit (`0.46.0, 0.59.0, 0.63.0, 0.78.1`); explicit messaging for unpaid invoices or ineligible plans (`0.60.0, 0.75.5`).

---

### 3.13 Notifications, Sync, Desktop & Mobile

- **Smart Cross-Device Notifications:**
  - Desktop-active suppression: while actively using Mac/Windows desktop, replies and questions notify on desktop instead of phone; phone resumes when desktop locks, sleeps, or idles (`0.65.0, 0.71.2`).
  - Auto-dismiss desktop notifications once read or Bot stops waiting (`0.77.0`); skip replies already read on another device (`0.75.2`); suppress phone notifications/badges when Bot posts to Slack on user's behalf (`0.75.8`).
  - Phone notifications include Bot picture (`0.53.0`) and reply text (`0.29.0`), deduplicated and suppressed for deleted Bots (`0.66.0`).
  - Plain-text notifications with full links (`0.75.2`), *waiting for you* phrasing (`0.68.0`), dock badge counts **unread conversations** (not messages) (`0.77.0`) excluding muted/deleted Bots (`0.49.0, 0.67.0`), instant notification on Bot message arrival (`0.62.0`).
- **Cross-Device Sync & Multi-Account:**
  - **Multiple accounts** on one computer with fast switching and isolated local data (`0.48.0, 0.70.2`), plus **account merging** retaining Bots, inboxes, connectors, and clashing VM files (`0.71.2, 0.75.2, 0.75.5, 0.78.1`).
  - Synced across devices: pinned Bots (`0.70.2`), pinned Library items (`0.75.2`), conflict-safe sidebar folders & routine pause/resume (`0.75.2, 0.77.0`), live refresh of tasks/threads/routines after reconnect (`0.71.2, 0.78.1`).
- **Desktop Platforms (macOS, Windows, Linux) & Updates:**
  - **macOS:** Apple silicon download offer when running Intel build on Apple silicon (`0.78.1`), Move to Applications prompt from DMG/Downloads (`0.66.0`), Logitech Back/Forward mouse support (`0.67.0`), View Unread menu (`0.70.2`), macOS AutoFill (`0.44.0`).
  - **Windows:** Hardware acceleration on by default (`0.19.0, 0.67.0`), install-on-quit updates (`0.59.0`), image attachment thumbnails (`0.31.0`), reopen-while-quitting fix (`0.71.2`).
  - **Linux:** `.deb`/`.rpm` update notices & direct package links (`0.45.0, 0.71.2`), deep-link protocol handler (`0.31.0`), notification quit responsiveness (`0.70.2`).
  - **Auto-Updates:** Automatic Updates on by default (restarts while away) (`0.65.0`), **Stop and Update** when Bots are busy (`0.77.0`), graceful 2-minute wait for running local commands on restart (`0.71.2`), withdrawn-update rollback (`0.71.2`), crash-recovery auto-relaunch (`0.68.1, 0.70.2, 0.71.2`), disk-space error detection (`0.75.2`), desktop app Download/Copy link on team dashboard (`0.78.1`).
  - **Accessibility:** Rich screen-reader announcements (drag/drop, suggestions, questions, authors, delayed replies, editable titles) and keyboard focus management inside full-screen viewers & link preview cards (`0.58.0, 0.71.2`).

---

### 3.14 Multi-Bot / Team Seats / Billing `[MULTI-BOT/BILLING]`

- **Multi-Bot Architecture & Inter-Bot Orchestration `[MULTI-BOT/BILLING]`:**
  - Create **more than 50 Bots** (`0.31.0`); Bots can create other Bots inside specific sidebar sections (`0.34.0, 0.53.0`).
  - **Bot-to-Bot Messaging & Handoffs:** Bots wake and delegate work to other Bots; second Bot's questions route back to the originating chat (`0.77.0`); Bots read all queued messages from sibling Bots (`0.45.0`); Team Bots in DMs can message other Team Bots the teammate can access (`0.77.0`) `[Teams]`; Team Bots in Slack can message your personal Bot with private reply in Grok Bot (`0.63.0`) `[Teams]`.
  - Team admins can disable **Messaging between Bots** under Bot capabilities (`0.71.2`) `[Teams]`.
  - Bulk deletion resilience when deleting multiple Bots at once (`0.71.2`).
- **Team Bots / Shared Bots Lifecycle & Governance `[MULTI-BOT/BILLING]`:**
  - Introduced **Team Bots** (`0.61.0`), later also titled **Shared Bots** (*Manage Shared Bots* / *Create Bot* on admin page `0.78.1`) `[Teams]`.
  - Publishing: *Publish to Team* copies a Bot with chat/memories or *Start fresh* while keeping original private; step-by-step card setup (`0.61.0, 0.65.0`), draft state until renamed/described (`0.71.2`), **Unpublish** removes from teammates (`0.61.0`), access restricted to explicit share list (including *Only you* option and *Who has access* team/org listing) (`0.75.8, 0.78.1`) `[Teams]`.
  - Delegation: **Managers** (direct or via group) edit profile, skills, plugins, secrets, Team Bot Vault logins, and Slack app (`0.64.0, 0.75.5, 0.78.1`); collaborators can be granted routine creation (`0.75.2`) `[Teams]`.
  - Discovery & Admin Rollout: admins force-add Team Bots to whole team or groups (unhideable) (`0.61.0`), search/delete teammates' Team Bots (`0.62.0`), team icons & link previews (`0.75.2`), `x.ai` share links (`0.67.0`), large-team top-used Bot ranking (`0.78.1`), non-admin team invites (`0.49.0`) & admin group/team invites (`0.31.0, 0.35.0`), Setup Checklist (`0.31.0, 0.55.0`), **Conversation Insights** top use cases on Enterprise dashboard (`0.48.0`) `[Enterprise]`.
- **Seats, Plans, Trials, Usage & Billing `[MULTI-BOT/BILLING]`:**
  - **Plan & Access Tiers:**
    - Individual plans: **Cursor Pro**, **SuperGrok**, **X Premium+** (linked) (`0.27.0`), **Ultra**, **SuperGrok Heavy** (`0.19.0, 0.25.0`), transitioning free-trial promos to **Get Grok Bot** with **Unified Plans** (`0.78.1`) and single subscription-combining banner (`0.77.0`).
    - Team/Enterprise seats: **Standard seat** on self-serve team via linked SuperGrok Heavy (`0.17.0`), **Premium seat** upgrade alongside Ultra/SuperGrok Heavy (`0.25.0`), **Grok Business** seat connection messaging (`0.75.5`), general **Enterprise** availability beyond early access (`0.40.0`), **Group Access** scoping (`0.33.0, 0.38.0, 0.41.0`) `[Enterprise]`.
  - **Trials:** Self-serve **Cancel Trial** removing remaining trial credits (`0.18.0`); Enterprise team trials from dashboard with countdown on Overview (`0.33.0, 0.37.0`) `[Enterprise]`.
  - **Usage Tracking, On-Demand Limits & Spend Controls:**
    - **Settings → Usage & Billing** (`0.46.0`): Current plan name, weekly included usage & reset time, `% used` meter (`0.63.0, 0.70.2`), last-known cache with *Try again* (`0.77.0`).
    - Individual monthly **on-demand limit**: `None`, `Fixed`, or `Unlimited` (`0.25.0, 0.46.0`); in-app confirmations for buying credits, auto top-up, and spend limits (`0.75.2`).
    - Enterprise spend charts: **Personal Usage** chart vs. last month & limit (`0.30.0`) and auto-scaled **Cumulative Spend** chart (`0.77.0`) `[Enterprise]`.
    - Teammates' Team Bot usage bills against **their own** allowance (`0.61.0`); usage breakdowns include catch-all row *Deleted bots, group chats and other people's bots* (`0.78.1`).
    - Paid **account merge** flow with Settings status banner & Support escalation (`0.71.2`) and desktop sign-in return after purchasing a plan (`0.78.1`).
