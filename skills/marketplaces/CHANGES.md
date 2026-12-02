# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "- Muse's browser cannot complete sign-in on Mercari Japan (jp.mercari.com and login.jp.mercari.com) or Mercari Shops (mercari-shops.com). When a step on those sites needs sign-in, such as buying, making an offer, messaging a seller or listing an item, give the user the exact listing or shop link and say that to continue, they can finish it there on their own phone or computer, with the choices already made and what is left to do. Do not name a passkey or any other sign-in method as the reason, and do not offer control of Muse's browser for it." — False about Atlas: a fact about Muse's own browser; Atlas's cloud computer browser hands a sign-in to the user with Take over (the `sign-in` skill), and nobody has checked Mercari there.

## Renamed beyond single names

- "[Facebook](/opt/hatch/connectors/facebook_cli/CONNECTOR.md)" became "Facebook (missing)". Atlas has no Facebook connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Messenger](/opt/hatch/connectors/messenger_read/CONNECTOR.md)" became "Messenger (missing)". Atlas has no Messenger connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Shopping](/opt/muse/skills/shopping/SKILL.md)" became "the `shopping` skill". Atlas takes Grok's skill for this job instead of Muse's shopping (spec, "Which skills come in"), so the link names Grok's `shopping`.
- "[Event Tickets](/opt/muse/skills/event-tickets/SKILL.md)" became "the `event-tickets` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "[Messaging Other People](/opt/muse/skills/messaging/SKILL.md)" became "the `messaging` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "- In a checkout, pay with `RequestCardPurchase`, whose purchase card waits for the user's Pay, or hand payment to the user with Take over (`RequestTakeOver`); never type card details. A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there. With RequestCardPurchase, Atlas presses pay itself once the user approves its purchase card, so make no place-order click after it, and read the confirmation page once the card is decided. RequestCardPurchase pays with the Ramp Agent Card when Ramp is connected, so for a personal purchase pass the user's Link card in pay_with; Ramp stays for work purchases." — The skill named no Atlas payment route: RequestCardPurchase's purchase card or Take over; the Subagent's pay click waits on its card in the chat (the money floor, docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md), and RequestCardPurchase presses pay itself and pays with the Ramp Agent Card unless pay_with names the user's Link card (atlas/tools/finance_buy.py).
- "Sign-ins go to the user with Take over (the `sign-in` skill)." — A site's sign-in is the user's through Take over.
- "- Facebook Marketplace is reachable on its site once the user signs in with Take over (`RequestTakeOver`)." — Atlas has no Facebook connector; it reaches Facebook Marketplace only on the site, whose sign-in is the user's through Take over.

## Replaced

- "Some listing commands publish as soon as every field is present, so read the connector's behavior and obtain the required approval." → "Some sites publish as soon as every field is filled, so get the user's yes on the exact listing before you fill the last field." — Atlas has no marketplace connector; on a site, a listing can publish when its last field is filled, so the user's yes on the exact listing comes first (approvals follow Grok Bot: a chat yes counts for an everyday action).
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).

## Replaced

- "Buy, sell or value used items on resale marketplaces such as eBay, Facebook Marketplace and Craigslist, with fair prices, safe meetups and protected payments." → "When the user wants to buy or sell something used, asks what an item is worth secondhand, or mentions eBay, Facebook Marketplace or Craigslist, read this before you price, search, list or message anyone. Tickets are event-tickets; a new item from a store is shopping." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- The checkout line Atlas added told the reader to propose the pay click itself: "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money." Only the computerUse Subagent proposes a click, so it reads "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there.", as the `shopping` skill's does.
