# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "When the user already typed their card into chat, use it as given for that checkout instead of sending the form." — Breaks an Atlas rule: Atlas never types, stores or repeats a card number (prompt rule; RequestCardPurchase types a one-time card into the checkout without the model seeing it).
- "When UpdateMemory also takes an audience, as on a Team Bot or in a shared conversation, give audience "user", so only this person sees them, and never "team" or no audience, which teammates would read. When audience "user" is refused, save nothing and tell the user this chat cannot remember the list." — False about Atlas: UpdateMemory takes no audience, and Atlas is one agent for one user, with no team bot or shared conversation.

## Renamed beyond single names

- "The usual list is saved in parts and the Memory section can leave some out, so for a repeat cart always call `RecallMemory` with the store's name before you build the list, and build it from every part that comes back." became "The usual list is saved in parts, so for a repeat cart build the list from every part saved under the store's name in the Memory section.". False about Atlas: Atlas's memory has no search; every saved entry is already in the Memory section of the prompt.
- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's question widget is Atlas's SendToUser (type widget).
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "Then send one question widget whose prompt names the item count," became "Then ask one SendToUser (type widget) question that names the item count,". Grok's question widget is Atlas's SendToUser (type widget).
- "A dismissed widget is a no, and a change after the widget went out needs a fresh widget. The widget ends your turn." became "A dismissed question is a no, and a change after the question went out needs a fresh question. The SendToUser (type widget) ends your turn.". Grok's question widget is Atlas's SendToUser (type widget).
- "ask which one in the confirmation widget." became "ask which one in the confirming SendToUser (type widget).". Grok's question widget is Atlas's SendToUser (type widget).
- "the store, lines, address, and window the widget named" became "the store, lines, address, and window the question named". Grok's question widget is Atlas's SendToUser (type widget).
- "the widget's total plus the larger of 1% and 5 units" became "the question's total plus the larger of 1% and 5 units". Grok's question widget is Atlas's SendToUser (type widget).
- "with `RequestVirtualCard` among your tools this turn, raise a one-time card with the site as merchant and type it only into the merchant's checkout; a denial is final." became "with `RequestCardPurchase` among your tools this turn, fill the checkout up to the payment step and call it with the site as merchant; it types the one-time card only into the merchant's checkout; a denial is final.". Grok raises a Link card with RequestVirtualCard and types it in; Atlas's RequestCardPurchase takes the checkout filled up to the payment step and types the one-time card itself, so the model never sees it (mapping table: RequestVirtualCard → RequestCardPurchase).
- "and send a fresh widget with the new total." became "and ask a fresh question with the new total.". Grok's question widget is Atlas's SendToUser (type widget).
- "12. Place the order only after the widget's yes, only the cart that widget read back," became "12. Place the order only after the question's yes, only the cart that question read back,". Grok's question widget is Atlas's SendToUser (type widget).
- "so the subagent reads them from the page's images with a page script." became "so the subagent reads them from the page's images with a page script (RunBrowserCode).". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "and send any question widget as its own message after the card." became "and ask any SendToUser (type widget) question as its own message after the card.". Grok's question widget is Atlas's SendToUser (type widget).
- "and only after the widget's yes. A routine's order counts as asked for only after the user's yes to the widget you send when its run wakes you." became "and only after the question's yes. A routine's order counts as asked for only after the user's yes to the question you send when its run wakes you.". Grok's question widget is Atlas's SendToUser (type widget).
- "Before you dispatch the browser subagent, Read the" became "Before you dispatch the browser subagent, read with Skill the". Grok's Read of a catalog skill is Atlas's Skill.
- "`site-playbooks-instacart`" became "`site-instacart`". Grok's site playbooks are Atlas's site guides, under the `site-<site>` names they are imported with (spec, 'Which skills come in').
- "`site-playbooks-costco`" became "`site-costco`". Grok's site playbooks are Atlas's site guides, under the `site-<site>` names they are imported with (spec, 'Which skills come in').
- "11. Check the final checkout page against the widget before you place it. A change is material when the total is higher than the widget's by more than" became "11. Check the final checkout page against the SendToUser (type widget) question before you place it. A change is material when the total is higher than the question's by more than". Grok's question widget is Atlas's SendToUser (type widget).
- "differs from what the widget named." became "differs from what the question named.". Grok's question widget is Atlas's SendToUser (type widget).
- "Either way, when the total charged differs from the widget's," became "Either way, when the total charged differs from the question's,". Grok's question widget is Atlas's SendToUser (type widget).
- "where your picks go out with the step 9 widget as" became "where your picks go out with the step 9 question as". Grok's question widget is Atlas's SendToUser (type widget).
- "this summary leads on to step 9's widget," became "this summary leads on to step 9's question,". Grok's question widget is Atlas's SendToUser (type widget).
- "For groceries, that approval is the step 9 widget," became "For groceries, that approval is the step 9 question,". Grok's question widget is Atlas's SendToUser (type widget).
- "Offer it once: a question widget names the other saved method," became "Offer it once: a SendToUser (type widget) question names the other saved method,". Grok's question widget is Atlas's SendToUser (type widget).
- "When `SendToUser` has a `shopping` field," became "When the reply has a `shopping` field," (2 times). Grok's SendToUser card fields are fields of Atlas's final reply, which has none yet (mapping table: SendToUser reply, order and shipment card fields → the final reply, card fields marked missing).
- "read the Cursor-managed `routines` skill before you create it." became "read the built-in `writing-routines` skill before you create it.". Grok's routines skill is Atlas's writing-routines (one_copy in tests/skills/import_rules.json keeps one), and a Cursor-managed skill is a built-in one (mapping table: Cursor → Atlas, built-in).

## Can't-do lines added

- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there." — In Atlas a computerUse Subagent's click on a button that pays, buys, deletes or changes access waits on its card in the chat (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), the money floor whatever yes came before it. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).

## Replaced

- "Do not raise one or offer Stripe Link here; when neither the account nor the user's vault has a card saved, go to the Secure Form." → "Do not raise one, offer Stripe Link or call RequestCardPurchase here; when neither the account nor the user's vault has a card saved, go to the Secure Form. Never type a card number yourself, even one sent in chat." — RequestCardPurchase pays a one-time card for an exact total, which a grocery order isn't; the user's own card goes in through the Secure Form (RequestUserForm), and Atlas never types a card number (prompt rule).
- "Run GetDynamicTools for the grocer. Use a connector when one is installed." → "Search for the grocer with AskToConnect (query), which says whether it is connected and shows no card. Use a connector when one is connected, and find its tools with GetDynamicTools." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "Install a missing connector with AskToConnect without asking" → "Ask for a missing connector with AskToConnect, its id from the search as connector, without asking" — Atlas installs nothing: AskToConnect shows the Connect card for the provider id its search gave (atlas/tools/ask_to_connect.py).
- "Save these facts with type "shared_journal", so every one of the user's bots reads the same list. Where UpdateMemory does not offer that type, or refuses a write to it, save them with type "journal"." → "Save these facts with UpdateMemory in the Facts section." — Atlas's UpdateMemory files each fact under a section, with no fact types, and Atlas is one agent for one user, so no other bot reads the list (atlas/tools/memory.py).
- "A fact longer than 500 characters is cut at the end with no error, so keep each part under 450 characters. After each write, check that the saved text UpdateMemory returns still ends with that part's last item; when it does not, save the cut items as a new part before you forget any old text. One memory fact holds at most 500 characters, which is why a list takes several, and the store's substitution rules get one fact of their own." → "The store's substitution rules get one fact of their own." — False about Atlas: UpdateMemory cuts no fact and has no 500-character cap; past a file's 4,000 characters it moves older lines to Archived memory, where RecallMemory still finds them (atlas/tools/memory.py).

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
