# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- ", and use `RecallMemory` for older facts such as a usual party size or a seating preference" — False about Atlas: Atlas's memory has no search; every saved entry is already in the Memory section of the prompt.
- "When the user already typed their card into chat, use it as given for that checkout instead of sending the form." — Breaks an Atlas rule: Atlas never types, stores or repeats a card number (prompt rule; RequestCardPurchase types a one-time card into the checkout without the model seeing it).

## Renamed beyond single names

- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's question widget is Atlas's SendToUser (type widget).
- "and confirm with a question widget whose options are the real slots you saw. Skip the widget only when" became "and confirm with a SendToUser (type widget) question whose options are the real slots you saw. Skip the question only when". Grok's question widget is Atlas's SendToUser (type widget).
- "with `RequestVirtualCard` among your tools this turn, raise a one-time card with the site as merchant and type it only into the merchant's checkout; a denial is final." became "with `RequestCardPurchase` among your tools this turn, fill the checkout up to the payment step and call it with the site as merchant; it types the one-time card only into the merchant's checkout; a denial is final.". Grok raises a Link card with RequestVirtualCard and types it in; Atlas's RequestCardPurchase takes the checkout filled up to the payment step and types the one-time card itself, so the model never sees it (mapping table: RequestVirtualCard → RequestCardPurchase).
- "Ask which restaurant and time with a question widget before booking." became "Ask which restaurant and time with SendToUser (type widget) before booking.". Grok's question widget is Atlas's SendToUser (type widget).
- "and ask with a question widget whose options are those slots." became "and ask with a SendToUser (type widget) question whose options are those slots.". Grok's question widget is Atlas's SendToUser (type widget).
- "book it and say what you did. No widget." became "book it and say what you did. No SendToUser (type widget) question.". Grok's question widget is Atlas's SendToUser (type widget).
- "- Every widget option must be a slot or a route you saw." became "- Every SendToUser (type widget) option must be a slot or a route you saw.". Grok's question widget is Atlas's SendToUser (type widget).
- "Mention them before the widget when they are visible," became "Mention them before the SendToUser (type widget) question when they are visible,". Grok's question widget is Atlas's SendToUser (type widget).
- "and paste the Dispatch snippet of the job that matches your step (a read-only lookup, or a cart and checkout) into the Task text." became "and follow the Dispatch snippet of the job that matches your step (a read-only lookup, or a cart and checkout).". Grok's site guides are imported as `site-<site>` (spec, 'Which skills come in'); there is no Task text to paste into, since Atlas drives the browser itself.
- "`site-playbooks-opentable`" became "`site-opentable`". Grok's site guides are imported as `site-<site>` (spec, 'Which skills come in'); there is no Task text to paste into, since Atlas drives the browser itself.
- "`site-playbooks-resy`" became "`site-resy`". Grok's site guides are imported as `site-<site>` (spec, 'Which skills come in'); there is no Task text to paste into, since Atlas drives the browser itself.
- "Offer it once: a question widget names the other saved method, and the order card, `RequestVirtualCard`, or the Secure Form is itself the ask." became "Offer it once: SendToUser (type widget) names the other saved method, and the order card, `RequestCardPurchase`, or the Secure Form is itself the ask.". Grok's question widget is Atlas's SendToUser (type widget). Grok raises a Link card with RequestVirtualCard; Atlas's RequestCardPurchase is that ask (mapping table: RequestVirtualCard → RequestCardPurchase).
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "ask which one in the confirmation widget." became "ask which one in the confirming SendToUser (type widget).". Grok's question widget is Atlas's SendToUser (type widget).
- "Before you dispatch the browser subagent, Read the" became "Before you dispatch the browser subagent, read with Skill the". Grok's Read of a catalog skill is Atlas's Skill (mapping table).

## Can't-do lines added

- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: card fields in replies

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "A payment method saved on the site's own account still pays: the subagent selects it, then proposes the place-order button with ProposeElementClick." — A payment method saved on the store's account still pays through the place-order click, which the website send gate cards (cloud_computer/cloud_computer/parking.py).
- "With RequestCardPurchase, Atlas presses pay itself once the user approves its purchase card, so make no place-order click after it, and read the confirmation page once the card is decided. RequestCardPurchase pays with the Ramp Agent Card when Ramp is connected, so for a personal purchase pass the user's Link card in pay_with; Ramp stays for work purchases." — RequestCardPurchase presses pay itself once its purchase card is approved, and pays with the company's Ramp Agent Card when Ramp is connected unless pay_with names another card (atlas/tools/finance_buy.py); a personal errand pays with the user's own Link card.
- "Never type a card number yourself, even one sent in chat." — Atlas never types a card number (prompt rule): the user types their card into the Secure Form (RequestUserForm), or a one-time card pays (RequestCardPurchase).
- "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there." — In Atlas a computerUse Subagent's click on a button that pays, buys, deletes or changes access waits on its card in the chat (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), the money floor whatever yes came before it. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).
- "A click that joins a waitlist or a notify list waits on its card in the chat, as a click that pays does: tell the user it's there." — In Atlas a computerUse Subagent's click that commits the user waits on its card in the chat, as a click that pays does (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), so the user's chat yes comes first and the card follows. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).

## Replaced

- "Skip the question only when the user gave an exact restaurant, time, and party size and that exact slot is open." → "When the user gave an exact restaurant, time, and party size and that exact slot is open, the question is one go/no-go on that slot." — A reservation commits the user, so it gets their yes in chat first, as this skill's opening says (.scratch/skills-fit-atlas/spec.md, Approvals).
- "With a Google Calendar connector connected, create the event through it." → "With a calendar connected, add it with EditCalendarEvent on their own calendar, with no guests." — Atlas's calendar tool is EditCalendarEvent; an event on the user's own calendar with no guests invites nobody.
- "- Exact restaurant, time, and party, and the slot is open: book it and say what you did. No SendToUser (type widget) question." → "- Exact restaurant, time, and party, and the slot is open: ask one SendToUser (type widget) go/no-go question that names the slot, and book it on the yes." — Booking with no question skipped even the user's chat yes; a reservation commits the user, so it waits for that yes (.scratch/skills-fit-atlas/spec.md, Approvals).
- "Run `GetDynamicTools` for the platform you are about to use. If a connector is installed, work through it." → "Search for the platform you are about to use with AskToConnect (query), which says whether it is connected and shows no card. If a connector is connected, find its tools with GetDynamicTools and work through it." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "If the search finds nothing, use your browser and do not claim a connector exists." → "If the search finds no available connector for it, use your browser and do not claim a connector exists." — The search lists the apps Atlas can connect, each available in this build or not; the browser is for a service with none it can connect.
- "Without one, run `GetDynamicTools` for it." → "Without one, search for it with AskToConnect (query)." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "Install a missing connector with AskToConnect without asking" → "Ask for a missing connector with AskToConnect, its id from the search as connector, without asking" — Atlas installs nothing: AskToConnect shows the Connect card for the provider id its search gave (atlas/tools/ask_to_connect.py).

## The chat holds no click tool

- Atlas's chat never holds ProposeElementClick: only the computerUse Subagent does, and its click on a button that pays, buys or commits the user waits on its card in the chat (atlas/tools/offered_toolsets.py; atlas/harness/delegating_prompt.py, the Screen rule). Lines Atlas added that told the chat to propose a click are reworded or gone: "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money."; "Joining a waitlist or a notify list raises a card the user approves (propose that button with ProposeElementClick), as the floor does for money.".

## The Vault shipped

- When this skill was first imported, Atlas had no Vault or Secure Form: its steps carried "Atlas can't do this step yet: the password vault", and added lines sent sign-ins, private values and the user's own card to Take over for the wait. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so those can't-do lines and added lines are gone, and the Secure Form is named RequestUserForm (mapping table). A step that pays with a card saved in the Vault carries "Atlas can't do this step yet: saved cards" instead, since Atlas's Vault holds no cards (.scratch/cloud-computer-grok/spec.md, The Vault).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
