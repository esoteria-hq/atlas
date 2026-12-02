# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- ", with X Money only when the user asked for it or chose it as their default" — The developer's decision (2026-11-04, issue 63): Atlas has no X Money or Shop Pay and doesn't offer them, so their text goes rather than staying behind a can't-do line the model read as live (a question about X Money loaded this skill and was told X Money "isn't available to me in this setup").
- ", such as a "Page image:" line from an earlier WebFetch of that page" — False about Atlas: WebFetch's output has no "Page image:" line.
- "; its output starts with a "Page image:" line when the page has a photo" — False about Atlas: WebFetch's output has no "Page image:" line.
- ", and use its "Page image:" line unless that link names a logo, banner or share image" — False about Atlas: WebFetch's output has no "Page image:" line.
- "When the user already typed their card into chat, use it as given for that checkout instead of sending the form." — Breaks an Atlas rule: Atlas never types, stores or repeats a card number (prompt rule; RequestCardPurchase types a one-time card into the checkout without the model seeing it).
- ", or the card the user typed in chat" — Breaks an Atlas rule: Atlas never types, stores or repeats a card number (prompt rule; RequestCardPurchase types a one-time card into the checkout without the model seeing it).
- "A message that buys products from your shopping card by name, store, price, and link, and names a saved card and a saved address by Vault id, comes from the app's Checkout sheet, where the user already chose the variant, the store, the card, and the address. Open each link, choose that variant, and go to checkout, one store at a time, without a new search, a shortlist, or a question about which card, which address, or how to pay. The prices it names are the card's, before shipping and tax." — False about Atlas: no Checkout sheet or shopping card sends Atlas such a message, so the step can't be reached (its can't-do lines for card fields in replies and the password vault go with it).
- "A message that buys one product from your shopping card by name, store, price, and link, with no Vault ids, comes from that card's Pay now button, where the user already chose the variant and the store. Open the link, choose that variant, and go to checkout without a new search or a shortlist. When you will pay with an order card, ask nothing about which address, which card, or how to pay on the way, since the order card shows those beside Pay. The price it names is the card's, before shipping and tax." — False about Atlas: no shopping card has a Pay now button that sends Atlas such a message, so the step can't be reached (its can't-do line for card fields in replies goes with it).
- "A Pay now or Checkout sheet message is a purchase even when memory says they always check out themselves." — False about Atlas: no Checkout sheet or shopping card's Pay now button sends Atlas such a message (the two Entry points that describe them are deleted above).
- "A Pay now or Checkout sheet message names no code, so match its link to that offer in the result, and run `ProductSearch` again for the product when the result is no longer in this conversation." — False about Atlas: no Checkout sheet or shopping card's Pay now button sends Atlas such a message (the two Entry points that describe them are deleted above).
- ", except for a Pay now or Checkout sheet message, which is a purchase" — False about Atlas: no Checkout sheet or shopping card's Pay now button sends Atlas such a message (the two Entry points that describe them are deleted above).
- " such as Gopuff's" — False about Atlas: Atlas has no shopping connector such as Gopuff's, and Grok's shopping-connectors skill stays out (skills/README.md).

## Renamed beyond single names

- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's question widget is Atlas's SendToUser (type widget).
- "send a question widget whose prompt says so in one line and asks whether" became "ask a SendToUser (type widget) question that says so in one line and asks whether". Grok's question widget is Atlas's SendToUser (type widget).
- "Send no ready-to-buy summary or question widget beside it." became "Send no ready-to-buy summary or SendToUser (type widget) question beside it.". Grok's question widget is Atlas's SendToUser (type widget).
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "Ask with a question widget when the user did not specify" became "Ask with SendToUser (type widget) when the user did not specify". Grok's question widget is Atlas's SendToUser (type widget).
- "Without that skill, ask with `RequestUserForm`, with fields targeted at the live checkout page." became "Without that skill, ask with the Secure Form, with fields targeted at the live checkout page.". Grok's RequestUserForm is Atlas's Secure Form (mapping table: RequestUserForm → RequestUserForm); "the Secure Form" keeps the sentence readable.
- "- Use a question widget for the pick when the shortlist is short" became "- Use SendToUser (type widget) for the pick when the shortlist is short". Grok's question widget is Atlas's SendToUser (type widget).
- "so send it in place of the summary and widget below." became "so send it in place of the summary and SendToUser (type widget) question below.". Grok's question widget is Atlas's SendToUser (type widget).
- "Send no question widget after it either, because a later widget can close the order card." became "Ask no SendToUser (type widget) question after it either, because a later question can close the order card.". Grok's question widget is Atlas's SendToUser (type widget).
- "Then send one question widget whose prompt names the total and the delivery date" became "Then ask one SendToUser (type widget) question that names the total and the delivery date". Grok's question widget is Atlas's SendToUser (type widget).
- "with options to place it and to edit the order, and allowCustom on so they can name a change. The widget ends your turn. A dismissed widget is a no." became "with options to place it and to edit the order, taking the user's own words too so they can name a change. The SendToUser (type widget) ends your turn. A dismissed question is a no.". Grok's question widget is Atlas's SendToUser (type widget). Grok's allowCustom is SendToUser (type widget)'s own-words answer: a choice also accepts the user's own words.
- "- Give that widget an option for the user to check out themselves." became "- Give that question an option for the user to check out themselves.". Grok's question widget is Atlas's SendToUser (type widget).
- "ask which one in the confirmation widget." became "ask which one in the confirming SendToUser (type widget).". Grok's question widget is Atlas's SendToUser (type widget).
- "with `RequestVirtualCard` among your tools this turn, raise a one-time card with the site as merchant and type it only into the merchant's checkout; a denial is final." became "with `RequestCardPurchase` among your tools this turn, fill the checkout up to the payment step and call it with the site as merchant; it types the one-time card only into the merchant's checkout; a denial is final.". Grok raises a Link card with RequestVirtualCard and types it in; Atlas's RequestCardPurchase takes the checkout filled up to the payment step and types the one-time card itself, so the model never sees it (mapping table: RequestVirtualCard → RequestCardPurchase).
- "Offer it once: a question widget names the other saved method," became "Offer it once: a SendToUser (type widget) question names the other saved method,". Grok's question widget is Atlas's SendToUser (type widget).
- "- Place the order only after the widget's yes, and only the order that widget read back. A change that arrives after the widget went out" became "- Place the order only after the question's yes, and only the order that question read back. A change that arrives after the question went out". Grok's question widget is Atlas's SendToUser (type widget).
- "update the cart, send a fresh summary and widget, and wait for its yes." became "update the cart, send a fresh summary and SendToUser (type widget) question, and wait for its yes.". Grok's question widget is Atlas's SendToUser (type widget).
- "from the ready-to-buy summary sent with the widget the user answered, plus the total and the delivery date that widget named, since a tap can land on an older widget." became "from the ready-to-buy summary sent with the question the user answered, plus the total and the delivery date that question named, since an answer can land on an older question.". Grok's question widget is Atlas's SendToUser (type widget).
- "because a page loaded before the widget can show prices" became "because a page loaded before the question can show prices". Grok's question widget is Atlas's SendToUser (type widget).
- "then a new widget whose prompt names the new total and the delivery date," became "then a new SendToUser (type widget) question that names the new total and the delivery date,". Grok's question widget is Atlas's SendToUser (type widget).
- "- A yes to a ready-to-buy widget sent before the latest one is a no for that order," became "- A yes to a ready-to-buy question asked before the latest one is a no for that order,". Grok's question widget is Atlas's SendToUser (type widget).
- "Say in one line that the widget they answered was for an earlier order, then ask with a widget which they want." became "Say in one line that the question they answered was for an earlier order, then ask with SendToUser (type widget) which they want.". Grok's question widget is Atlas's SendToUser (type widget).
- "Any other pick needs its own fresh ready-to-buy summary, screenshot, and widget first." became "Any other pick needs its own fresh ready-to-buy summary, screenshot, and question first.". Grok's question widget is Atlas's SendToUser (type widget).
- "When you ask for the store with a question widget, its prompt opens with" became "When you ask for the store with SendToUser (type widget), its question opens with". Grok's question widget is Atlas's SendToUser (type widget).
- "in an order card or a widget, names the total" became "in an order card or a SendToUser (type widget) question, names the total". Grok's question widget is Atlas's SendToUser (type widget).
- "so on a store with no site playbook have it run this page script on each product page" became "so on a store with no site guide have it run this page script (RunBrowserCode) on each product page". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "so it reads them from the result cards' images with a page script." became "so it reads them from the result cards' images with a page script (RunBrowserCode).". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "so the subagent reads them from the page's images with a page script." became "so the subagent reads them from the page's images with a page script (RunBrowserCode).". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "Before you dispatch the browser subagent, Read the" became "Before you dispatch the browser subagent, read with Skill the". Grok's Read of a catalog skill is Atlas's Skill.
- "When `SendToUser` has a `shopping` field," became "When the reply has a `shopping` field," (3 times). Grok's SendToUser card fields are fields of Atlas's final reply, which has none yet (mapping table: SendToUser reply, order and shipment card fields → the final reply, card fields marked missing).
- "When `SendToUser` has an `order` field" became "When the reply has an `order` field". Grok's SendToUser card fields are fields of Atlas's final reply, which has none yet (mapping table: SendToUser reply, order and shipment card fields → the final reply, card fields marked missing).
- "When `SendToUser` has a `shipment` field," became "When the reply has a `shipment` field,". Grok's SendToUser card fields are fields of Atlas's final reply, which has none yet (mapping table: SendToUser reply, order and shipment card fields → the final reply, card fields marked missing).
- "in its own `SendToUser`" became "in its own reply" (2 times). Grok's SendToUser card fields are fields of Atlas's final reply, which has none yet (mapping table: SendToUser reply, order and shipment card fields → the final reply, card fields marked missing).
- "offer to add it to that card's hint with `Vault`," became "offer to add it to that card's hint with EditVaultEntry,". Grok's Vault update is Atlas's EditVaultEntry (mapping table); the step keeps a saved card, so it carries the saved cards can't-do line.
- "save one fact of type "journal" with UpdateMemory in exactly this shape: `Gift:" became "save one fact with UpdateMemory in the Facts section in exactly this shape: `Gift:". Atlas's UpdateMemory files each fact under a section, with no fact types (atlas/tools/memory.py); a lasting fact belongs in Facts.
- "Save one fact of type "journal" with UpdateMemory for each saving," became "Save one line in the spend log for each saving," (2 times). Grok keeps its savings as journal facts beside the Spendlog; Atlas's memory has no fact types and keeps no completed-work logs, so the line goes to the missing spend log, as the purchases skill's Spendlog does.
- "the Cursor-managed `routines` skill" became "the built-in `writing-routines` skill". Grok's routines skill is Atlas's writing-routines (one_copy in tests/skills/import_rules.json keeps one), and a Cursor-managed skill is a built-in one (mapping table: Cursor → Atlas, built-in).

## Can't-do lines added

- Atlas can't do this step yet: product search
- Atlas can't do this step yet: product search
- Atlas can't do this step yet: a usage report
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: product search
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: product search
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: a spend log
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: a spend log
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "With RequestCardPurchase, Atlas presses pay itself once the user approves its purchase card, so make no place-order click after it, and read the confirmation page once the card is decided. RequestCardPurchase pays with the Ramp Agent Card when Ramp is connected, so for a personal purchase pass the user's Link card in pay_with; Ramp stays for work purchases." — RequestCardPurchase presses pay itself once its purchase card is approved, and pays with the company's Ramp Agent Card when Ramp is connected unless pay_with names another card (atlas/tools/finance_buy.py); a personal errand pays with the user's own Link card.
- "Never type a card number yourself, even one sent in chat." — Atlas never types a card number (prompt rule): the user types their card into the Secure Form (RequestUserForm), or a one-time card pays (RequestCardPurchase).
- "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there." — In Atlas a computerUse Subagent's click on a button that pays, buys, deletes or changes access waits on its card in the chat (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), the money floor whatever yes came before it. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).

## Replaced

- "approves the exact order, in chat or by tapping Pay on an order card, and that approval is what places it." → "approves the exact order, in chat or by approving its Pay card, and that approval is what places it. A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there." — Atlas's Pay card is RequestCardPurchase's purchase card or the website send gate's card, not an order card in a reply, so the can't-do line for card fields in replies above this sentence is removed; the money floor line says where the card comes from.
- "8. Review the cart from a screenshot, then send" → "8. Read the cart with ReadPageText, then send" — Screenshot publishes a download for the user and is not for reading a page (atlas/tools/screen_outputs.py); ReadPageText reads the cart.
- "with the cart screenshot attached at its saved path." → "with a Screenshot of the cart on a MEDIA: line." — A picture reaches the user's reply on a MEDIA: line (prompt rule); Screenshot publishes it.
- "Run SearchPlugins for the retailer the user named when `ProductSearch` returned no offer from it, or when they want their own account there. Use a connector when one is installed." → "Search for the retailer the user named with AskToConnect (query) when `ProductSearch` returned no offer from it, or when they want their own account there; it says whether it is connected and shows no card. Use a connector when one is connected, and find its tools with GetDynamicTools." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "If the search finds nothing, dispatch" → "If the search finds no available connector for it, dispatch" — The search lists the apps Atlas can connect, each available in this build or not; the browser is for a service with none it can connect.
- "Install a missing connector with InstallPlugin without asking" → "Ask for a missing connector with AskToConnect, its id from the search as connector, without asking" — Atlas installs nothing: AskToConnect shows the Connect card for the provider id its search gave (atlas/tools/ask_to_connect.py).
- "by naming it, through a Pay now or Checkout sheet message, or with a rule you can apply" → "by naming it or with a rule you can apply" — False about Atlas: no Checkout sheet or shopping card's Pay now button sends Atlas such a message (the two Entry points that describe them are deleted above).

## Page scripts shipped

- When this skill was first imported, Atlas could not run a page script, so an added line said: "Page-script snippets are unavailable in Atlas. Read with ReadPageElements, ReadPageText, FindPageElements or SearchPage instead, and report any data those reads cannot reach." RunBrowserCode has shipped since (atlas/tools/browser_scripts.py, docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), and this skill's page-script steps say to run them with RunBrowserCode, so that line is gone.

## RecallMemory shipped

- When this skill was first imported, Atlas's memory had no search, so "Call RecallMemory for a past order they mention." was deleted as false. RecallMemory searches memory now (atlas/tools/memory.py), and Grok's 19 Nov Gifts section recalls past gifts with it, so the line is back.

## The chat holds no click tool

- Atlas's chat never holds ProposeElementClick: only the computerUse Subagent does, and its click on a button that pays, buys or commits the user waits on its card in the chat (atlas/tools/offered_toolsets.py; atlas/harness/delegating_prompt.py, the Screen rule). Lines Atlas added that told the chat to propose a click are reworded or gone: "A payment method saved on the site's own account still pays: have the subagent select it, then propose the place-order button with ProposeElementClick."; "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money.".

## The Vault shipped

- When this skill was first imported, Atlas had no Vault or Secure Form: its steps carried "Atlas can't do this step yet: the password vault", and added lines sent sign-ins, private values and the user's own card to Take over for the wait. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so those can't-do lines and added lines are gone, and the Secure Form is named RequestUserForm (mapping table). A step that pays with a card saved in the Vault carries "Atlas can't do this step yet: saved cards" instead, since Atlas's Vault holds no cards (.scratch/cloud-computer-grok/spec.md, The Vault).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
