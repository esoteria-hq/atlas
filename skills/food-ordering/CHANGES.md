# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "and `RecallMemory`" — False about Atlas: Atlas's memory has no search; every saved entry is already in the Memory section of the prompt.
- "When the user already typed their card into chat, use it as given for that checkout instead of sending the form." — Breaks an Atlas rule: Atlas never types, stores or repeats a card number (prompt rule; RequestCardPurchase types a one-time card into the checkout without the model seeing it).
- "The DoorDash connector builds the cart in its own tools: `preview_order` quotes it with fees, tax, and tip included, which is the checkout read-back step 5 asks for, and `submit_order` places it after the widget's yes, without the browser. Never send its checkout link (`get_checkout_url`) or a cart render in place of placing the order the user asked for; send the link only when its quote shows no way to pay." — False about Atlas: Atlas has no DoorDash connector (skills/README.md: Grok's shopping-connectors skill stays out, since Atlas has no such connection), so DoorDash goes through the browser and the `site-doordash` guide.

## Renamed beyond single names

- "The cart summary is confirmed with a question widget before you place it, and the yes places exactly the cart that widget read back." became "The cart summary is confirmed with SendToUser (type widget) before you place it, and the yes places exactly the cart that question read back.". Grok's question widget is Atlas's SendToUser (type widget).
- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's question widget is Atlas's SendToUser (type widget).
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "then one question widget whose prompt names the address and the total" became "then one SendToUser (type widget) question that names the address and the total". Grok's question widget is Atlas's SendToUser (type widget).
- "or edit the cart, and allowCustom on so they can paste a promo code or name a change." became "or edit the cart, taking the user's own words too so they can paste a promo code or name a change.". Grok's allowCustom is SendToUser (type widget)'s own-words answer: a choice also accepts the user's own words.
- "The widget ends your turn." became "The SendToUser (type widget) ends your turn.". Grok's question widget is Atlas's SendToUser (type widget).
- "re-confirm with a fresh widget when the total moved" became "re-confirm with a fresh SendToUser (type widget) question when the total moved". Grok's question widget is Atlas's SendToUser (type widget).
- "ask which one in the confirmation widget." became "ask which one in the confirming SendToUser (type widget).". Grok's question widget is Atlas's SendToUser (type widget).
- "with `RequestVirtualCard` among your tools this turn, raise a one-time card with the site as merchant and type it only into the merchant's checkout; a denial is final." became "with `RequestCardPurchase` among your tools this turn, fill the checkout up to the payment step and call it with the site as merchant; it types the one-time card only into the merchant's checkout; a denial is final.". Grok raises a Link card with RequestVirtualCard and types it in; Atlas's RequestCardPurchase takes the checkout filled up to the payment step and types the one-time card itself, so the model never sees it (mapping table: RequestVirtualCard → RequestCardPurchase).
- "9. Place the order only after the widget's yes, and only the cart that widget read back. A correction that arrives after the widget went out" became "9. Place the order only after the question's yes, and only the cart that question read back. A correction that arrives after the question went out". Grok's question widget is Atlas's SendToUser (type widget).
- "rebuild, send a fresh widget with the new lines, and wait for its yes." became "rebuild, ask a fresh question with the new lines, and wait for its yes.". Grok's question widget is Atlas's SendToUser (type widget).
- "so the subagent reads them from the page's images with a page script." became "so the subagent reads them from the page's images with a page script (RunBrowserCode).". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "Ask which one with a question widget before opening a menu" became "Ask which one with SendToUser (type widget) before opening a menu". Grok's question widget is Atlas's SendToUser (type widget).
- "- The place-order confirmation is the one widget every order needs." became "- The place-order confirmation is the one SendToUser (type widget) question every order needs.". Grok's question widget is Atlas's SendToUser (type widget).
- "The pickup widget names the store and the time;" became "The pickup question names the store and the time;". Grok's question widget is Atlas's SendToUser (type widget).
- "When the items changed after the widget went out, that yes is spent;" became "When the items changed after the question went out, that yes is spent;". Grok's question widget is Atlas's SendToUser (type widget).
- "the number in the widget is the one the card will be charged." became "the number in the question is the one the card will be charged.". Grok's question widget is Atlas's SendToUser (type widget).
- "and the widget's yes is what places it." became "and the question's yes is what places it.". Grok's question widget is Atlas's SendToUser (type widget).
- "Before you dispatch the browser subagent, Read the" became "Before you dispatch the browser subagent, read with Skill the". Grok's Read of a catalog skill is Atlas's Skill.
- "`site-playbooks-doordash`" became "`site-doordash`". Grok's site playbooks are Atlas's site guides, under the `site-<site>` names they are imported with (spec, 'Which skills come in').
- "the channel the widget's yes chose" became "the channel the question's yes chose". Grok's question widget is Atlas's SendToUser (type widget).
- "When you compare channels, run `SearchPlugins` for each delivery app" became "When you compare channels, search with AskToConnect (query) for each delivery app". AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); Grok's SearchPlugins is Atlas's AskToConnect (mapping table).
- "Install nothing, show no connect card," became "Ask for no connector, show no connect card,". Atlas installs nothing: AskToConnect shows the Connect card (atlas/tools/ask_to_connect.py).
- "and the `SearchPlugins` results, before any cart." became "and the AskToConnect search results, before any cart.". AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); Grok's SearchPlugins is Atlas's AskToConnect (mapping table).
- "confirms the items and total match what the widget read back" became "confirms the items and total match what the question read back". Grok's question widget is Atlas's SendToUser (type widget).
- "and let the step 6 widget be the only question." became "and let the step 6 SendToUser (type widget) question be the only question.". Grok's question widget is Atlas's SendToUser (type widget).
- "- In step 6, name the cheapest channel in the widget's prompt with its total," became "- In step 6, name the cheapest channel in the question with its total,". Grok's question widget is Atlas's SendToUser (type widget).
- "Offer it once: a question widget names the other saved method," became "Offer it once: a SendToUser (type widget) question names the other saved method,". Grok's question widget is Atlas's SendToUser (type widget).

## Can't-do lines added

- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "With RequestCardPurchase, Atlas presses pay itself once the user approves its purchase card, so make no place-order click after it, and read the confirmation page once the card is decided. RequestCardPurchase pays with the Ramp Agent Card when Ramp is connected, so for a personal purchase pass the user's Link card in pay_with; Ramp stays for work purchases." — RequestCardPurchase presses pay itself once its purchase card is approved, and pays with the company's Ramp Agent Card when Ramp is connected unless pay_with names another card (atlas/tools/finance_buy.py); a personal errand pays with the user's own Link card.
- "Never type a card number yourself, even one sent in chat." — Atlas never types a card number (prompt rule): the user types their card into the Secure Form (RequestUserForm), or a one-time card pays (RequestCardPurchase).
- "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there." — In Atlas a computerUse Subagent's click on a button that pays, buys, deletes or changes access waits on its card in the chat (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), the money floor whatever yes came before it. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).

## Replaced

- "If they ask to make it recurring, create a routine with `routine_schedule`." → "If they ask to make it recurring, propose a routine with `UpdateRoutine` with action "create" that builds the cart each time and leaves the place-order Pay card for the user." — A routine the user keeps is routine_propose, whose runs never ask the user (atlas/tools/routines.py), and the place-order click still raises a Pay card.
- "run `SearchPlugins` for it. Use a connector if one is installed." → "search for it with AskToConnect (query), which says whether it is connected and shows no card. Use a connector if one is connected, and find its tools with GetDynamicTools." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "If the search finds nothing," → "If the search finds no available connector for it," — The search lists the apps Atlas can connect, each available in this build or not; the browser is for a service with none it can connect.
- "Install a missing connector with AskToConnect without asking" → "Ask for a missing connector with AskToConnect, its id from the search as connector, without asking" — Atlas installs nothing: AskToConnect shows the Connect card for the provider id its search gave (atlas/tools/ask_to_connect.py).

## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## Page scripts shipped

- When this skill was first imported, Atlas could not run a page script, so an added line said: "Page-script snippets are unavailable in Atlas. Read with ReadPageElements, ReadPageText, FindPageElements or SearchPage instead, and report any data those reads cannot reach." RunBrowserCode has shipped since (atlas/tools/browser_scripts.py, docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), and this skill's page-script steps say to run them with RunBrowserCode, so that line is gone.

## The chat holds no click tool

- Atlas's chat never holds ProposeElementClick: only the computerUse Subagent does, and its click on a button that pays, buys or commits the user waits on its card in the chat (atlas/tools/offered_toolsets.py; atlas/harness/delegating_prompt.py, the Screen rule). Lines Atlas added that told the chat to propose a click are reworded or gone: "A payment method saved on the site's own account still pays: have the subagent select it, then propose the place-order button with ProposeElementClick."; "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money.".

## The Vault shipped

- When this skill was first imported, Atlas had no Vault or Secure Form: its steps carried "Atlas can't do this step yet: the password vault", and added lines sent sign-ins, private values and the user's own card to Take over for the wait. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so those can't-do lines and added lines are gone, and the Secure Form is named RequestUserForm (mapping table). A step that pays with a card saved in the Vault carries "Atlas can't do this step yet: saved cards" instead, since Atlas's Vault holds no cards (.scratch/cloud-computer-grok/spec.md, The Vault).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
