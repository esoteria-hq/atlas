# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Places Search](/opt/hatch/connectors/places/CONNECTOR.md)" became "Places Search (missing)". Atlas has no Places Search connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Gmail](/opt/hatch/connectors/gmail/CONNECTOR.md)" became "Gmail (the `using-google` skill)". A Muse connector's CONNECTOR.md link is the matching Atlas `using-<app>` guide (mapping table: CONNECTOR.md links → the using-<app> guide).
- "[Outlook Mail](/opt/hatch/connectors/outlook_mail/CONNECTOR.md)" became "Outlook Mail (the `using-microsoft` skill)". A Muse connector's CONNECTOR.md link is the matching Atlas `using-<app>` guide (mapping table: CONNECTOR.md links → the using-<app> guide).
- "[Trip Planning](/opt/muse/skills/trip-planning/SKILL.md)" became "the `trip-planning` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "[checkout](/opt/muse/assets/booking/references/checkout.md)" became "checkout (missing)". Muse's shared file /opt/muse/assets/booking/references/checkout.md was never captured, so the link is kept as text and marked missing (spec, "Copying rules").

## Can't-do lines added

- Atlas can't do this step yet: maps and routing — in SKILL.md, above "Compare door-to-door time and full cost across the realistic modes, in…"

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "- Without map tools, have a computerUse Subagent read routes and times from Google Maps or the operator's site, and label them estimates." — The marked map step had no route; Atlas reads routes and times from Google Maps or an operator's site in its browser.
- "- A site that needs the user's account gets their sign-in with Take over (`RequestTakeOver`)." — Rides and rentals need the user's account; a site's sign-in is the user's through Take over (RequestTakeOver).

## Replaced

- "Follow checkout (missing) for the final refresh, worse terms, approval, an uncertain result and cancellation." → "Follow the `shopping` skill's checkout for the final refresh, worse terms, approval, an uncertain result and cancellation: have a computerUse Subagent fill it up to payment, then pay with `RequestCardPurchase`, whose purchase card waits for the user's Pay, or hand payment to the user with Take over (`RequestTakeOver`). Never type card details. A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there. With RequestCardPurchase, Atlas presses pay itself once the user approves its purchase card, so make no place-order click after it, and read the confirmation page once the card is decided. RequestCardPurchase pays with the Ramp Agent Card when Ramp is connected, so for a personal purchase pass the user's Link card in pay_with; Ramp stays for work purchases." — Atlas's checkout is the shopping skill's: a computerUse Subagent fills up to payment, then RequestCardPurchase's purchase card or Take over; the Subagent's pay click waits on its card in the chat (the money floor, docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md), and RequestCardPurchase presses pay itself and pays with the Ramp Agent Card unless pay_with names the user's Link card (atlas/tools/finance_buy.py).
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).

## Replaced

- "Get around on a trip: compare and book rental cars, trains, ferries, buses, bikes, rides and airport transfers, with the local rules that decide whether a choice works." → "When the user needs to get around on a trip, such as renting a car, catching a train, ferry or bus, or arranging an airport transfer or a bike, read this before you compare or book. A ride now is rideshare; a flight is flight-booking; the whole trip is trip-planning." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- The checkout line Atlas added had the reader fill the checkout and propose the pay click itself ("fill it up to payment"; "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money."), and the map line read Google Maps "in your browser". A computerUse Subagent now fills the checkout and reads the map, and the pay line reads "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there.", as the `shopping` skill's does.
