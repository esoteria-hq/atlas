# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Ticketmaster](/opt/hatch/connectors/ticketmaster/CONNECTOR.md)" became "Ticketmaster (missing)". Atlas has no Ticketmaster connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Link by Stripe](/opt/hatch/connectors/stripe-link/CONNECTOR.md)" became "Link by Stripe (the `using-link` skill)". A Muse connector's CONNECTOR.md link is the matching Atlas `using-<app>` guide (mapping table: CONNECTOR.md links → the using-<app> guide).
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "[browser booking](/opt/muse/assets/booking/references/browser-booking.md)" became "browser booking (missing)". Muse's shared file /opt/muse/assets/booking/references/browser-booking.md was never captured, so the link is kept as text and marked missing (spec, "Copying rules").
- "[checkout](/opt/muse/assets/booking/references/checkout.md)" became "checkout (missing)". Muse's shared file /opt/muse/assets/booking/references/checkout.md was never captured, so the link is kept as text and marked missing (spec, "Copying rules").
- "[booking presentation](/opt/muse/assets/booking/references/presentation.md)" became "booking presentation (missing)". Muse's shared file /opt/muse/assets/booking/references/presentation.md was never captured, so the link is kept as text and marked missing (spec, "Copying rules").

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "- Fill identity details (name, email, phone) from the user's Vault: call `ListVaultEntries` first, as the `vault` skill says." — The identity half of the split step: Muse's secure saved profile is Atlas's Vault, which holds the user's contact details (atlas/tools/vault.py).

## Replaced

- "Continue in the seller's checkout with browser booking (missing)." → "Have a computerUse Subagent fill the seller's checkout up to payment." — Atlas has a checkout route: a computerUse Subagent fills the seller's checkout up to payment.
- "- Follow checkout (missing) for the final refresh, worse terms, approval and an uncertain result." → "- Follow the `shopping` skill's checkout for the final refresh, worse terms, approval and an uncertain result: pay with `RequestCardPurchase`, whose purchase card waits for the user's Pay, or hand payment to the user with Take over (`RequestTakeOver`). A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there. With RequestCardPurchase, Atlas presses pay itself once the user approves its purchase card, so make no place-order click after it, and read the confirmation page once the card is decided. RequestCardPurchase pays with the Ramp Agent Card when Ramp is connected, so for a personal purchase pass the user's Link card in pay_with; Ramp stays for work purchases." — Atlas's checkout is the shopping skill's: RequestCardPurchase's purchase card or Take over; the Subagent's pay click waits on its card in the chat (the money floor, docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md), and RequestCardPurchase presses pay itself and pays with the Ramp Agent Card unless pay_with names the user's Link card (atlas/tools/finance_buy.py).
- "- Link by Stripe (the `using-link` skill) for paying a website checkout with a one-time card." → "- Link by Stripe (the `using-link` skill), through `RequestCardPurchase`, for paying a website checkout with a one-time card." — Atlas pays with Link through RequestCardPurchase.
- "- Use the Ticketmaster site or app for transferring or reselling tickets in the user's account, which the connector cannot do." → "- Use the Ticketmaster site for transferring or reselling tickets in the user's account: the user signs in with Take over (`RequestTakeOver`)." — Atlas has no Ticketmaster connector (Ticketmaster (missing)), so the site is the route, and its sign-in is the user's through Take over.
- "- Present the shortlist as booking presentation (missing) describes." → "- Present the shortlist as a compact table: section and row, seats together, seller, delivered total and delivery." — Atlas has no booking presentation guide; the table names what to show.
- "Use the secure saved profile or wallet for identity and payment." → "Pay with `RequestCardPurchase`." — The identity half is its own line, filled from the user's Vault; the review exists and RequestCardPurchase pays, its purchase card showing the item, amount and merchant.
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).

## The Vault shipped

- When this skill was first imported, Atlas had no Vault: the identity line read "- Use the secure saved profile for identity details." under "Atlas can't do this step yet: the password vault". The Vault has shipped (.scratch/cloud-computer-grok/issues/09-vault-contacts.md), so the can't-do line is gone and the line names the Vault and ListVaultEntries.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.

## Replaced

- "Find the right event and seats, compare primary and resale offers by delivered total, and buy, transfer or resell tickets within the event's rules." → "When the user wants tickets to a concert, game, show or other event, asks which seats are best or what they really cost with fees, or wants to transfer or resell tickets they already have, read this before you search any ticket site or touch a checkout." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- The checkout line Atlas added told the reader to propose the pay click itself: "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money." Only the computerUse Subagent proposes a click, so it reads "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there.", as the `shopping` skill's does.
