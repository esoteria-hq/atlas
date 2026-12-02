# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "When `HotelSearch` is in your tools, search hotels with it before any site and follow its results: don't bring up where its rates come from, and describe cancellation and what a rate includes only from what it and `HotelDetails` give." — Atlas has no HotelSearch or HotelDetails tool and no hotel cards; every stay comes from a connector, a lodging site or a web search.
- "For a hotel, when `HotelSearch` is in your tools, search with it first, open the hotels the user leans toward with `HotelDetails` for rooms, rates, and cancellation terms, and skip to step 5; use a connector or site below for vacation rentals, when it finds nothing, or when the user asks for a site." — Atlas has no HotelSearch or HotelDetails tool and no hotel cards; every stay comes from a connector, a lodging site or a web search.
- "For a hotel `HotelSearch` or `HotelDetails` found, book on the hotel's own site, even when the user names a booking or travel site: when the user asks to book it, book it for them yourself there as a purchase. Start from the link in the ask when it is on the hotel's or its chain's own site, not a booking or travel site, and never open a link from the ask on any other site. The hotel's site confirms the final price, and if booking stops before checkout, send the user the page so they can finish it themselves. Never say a room is booked before that site confirms it." — Atlas has no HotelSearch or HotelDetails tool and no hotel cards; every stay comes from a connector, a lodging site or a web search.
- "When `CheckSubscriptionUsage` reports that most of this cycle's included usage is used and does not say that on-demand usage is enabled, skip this part and say so in one line." — Atlas has no CheckSubscriptionUsage (mapping table: a usage report, which Atlas lacks).
- "When the user already typed their card into chat, use it as given for that checkout instead of sending the form." — Breaks an Atlas rule: Atlas never types, stores or repeats a card number (prompt rule; RequestCardPurchase types a one-time card into the checkout without the model seeing it).
- "When `HotelSearch` or `HotelDetails` returned a card, show it and follow the result's note on what to say instead of listing every option." — Atlas has no HotelSearch or HotelDetails tool and no hotel cards; every stay comes from a connector, a lodging site or a web search.

## Renamed beyond single names

- "Otherwise Grok Bot has no listings index of its own:" became "Atlas has no listings index of its own:". Atlas has no HotelSearch or HotelDetails tool and no hotel cards; every stay comes from a connector, a lodging site or a web search.
- "1. Otherwise, if a lodging connector exists," became "1. If a lodging connector exists,". Atlas has no HotelSearch or HotelDetails tool and no hotel cards; every stay comes from a connector, a lodging site or a web search.
- "For any other listing, book on the site where you found it unless the user prefers another." became "Book on the site where you found the listing unless the user prefers another.". Atlas has no HotelSearch or HotelDetails tool and no hotel cards; every stay comes from a connector, a lodging site or a web search.
- "Anything else comes through `RequestUserForm` with fields targeted at the live page." became "Anything else comes through the Secure Form with fields targeted at the live page.". Grok's RequestUserForm is Atlas's Secure Form (mapping table: RequestUserForm → RequestUserForm); "the Secure Form" keeps the sentence readable.
- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's question widget is Atlas's SendToUser (type widget).
- "follow the Cursor-managed `sign-in` skill" became "follow the built-in `sign-in` skill". Grok's Cursor-managed skills are Atlas's built-in ones (mapping table: Cursor-managed → built-in).
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "- Use a question widget for the pick only when" became "- Use SendToUser (type widget) for the pick only when". Grok's question widget is Atlas's SendToUser (type widget).
- "When an email connector is installed, search the user's mail" became "When an email connector is connected, search the user's mail". Atlas connects apps rather than installing plugins (AskToConnect), so a connector is connected.
- "Save one fact of type "journal" with UpdateMemory" became "Save one fact in the Facts section with UpdateMemory". Atlas's UpdateMemory files a fact by section, not by type (atlas/tools/memory.py); a saving is one of the Facts.
- "ask which one in the confirmation widget." became "ask which one in the confirming SendToUser (type widget) question.". Grok's question widget is Atlas's SendToUser (type widget).
- "with `RequestVirtualCard` among your tools this turn, raise a one-time card with the site as merchant and type it only into the merchant's checkout; a denial is final." became "with `RequestCardPurchase` among your tools this turn, fill the checkout up to the payment step and call it with the site as merchant; it types the one-time card only into the merchant's checkout; a denial is final.". Grok raises a Link card with RequestVirtualCard and types it in; Atlas's RequestCardPurchase takes the checkout filled up to the payment step and types the one-time card itself, so the model never sees it (mapping table: RequestVirtualCard → RequestCardPurchase).
- "Offer it once: a question widget names the other saved method, and the order card, `RequestVirtualCard`, or the Secure Form is itself the ask." became "Offer it once: a SendToUser (type widget) question names the other saved method, and the order card, `RequestCardPurchase`, or the Secure Form is itself the ask.". Grok's question widget is Atlas's SendToUser (type widget).
- "Give the subagent what the widget the user approved named" became "Give the subagent what the SendToUser (type widget) question the user approved named". Grok's question widget is Atlas's SendToUser (type widget).
- "show the user what changed and send a fresh question widget," became "show the user what changed and ask a fresh SendToUser (type widget) question,". Grok's question widget is Atlas's SendToUser (type widget).
- "Then confirm the stay and the total with a question widget and pay" became "Then confirm the stay and the total with SendToUser (type widget) and pay". Grok's question widget is Atlas's SendToUser (type widget).
- "- Otherwise show three to five options" became "- Show three to five options". Atlas has no HotelSearch or HotelDetails tool and no hotel cards; every stay comes from a connector, a lodging site or a web search.
- "- Before booking, send one question widget that restates the listing," became "- Before booking, ask one SendToUser (type widget) question that restates the listing,". Grok's question widget is Atlas's SendToUser (type widget).
- "A dismissed widget is a no." became "A dismissed question is a no.". Grok's question widget is Atlas's SendToUser (type widget).
- "put the deadline in the widget and in the confirmation message." became "put the deadline in the SendToUser (type widget) question and in the confirmation message.". Grok's question widget is Atlas's SendToUser (type widget).
- "Before you dispatch the browser subagent, Read the" became "Before you dispatch the browser subagent, read with Skill the". Grok's Read of a skill in its catalog is Atlas's Skill (mapping table).

## Can't-do lines added

- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: card fields in replies

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "With RequestCardPurchase, Atlas presses pay itself once the user approves its purchase card, so make no place-order click after it, and read the confirmation page once the card is decided. RequestCardPurchase pays with the Ramp Agent Card when Ramp is connected, so for a personal purchase pass the user's Link card in pay_with; Ramp stays for work purchases." — RequestCardPurchase presses pay itself once its purchase card is approved, and pays with the company's Ramp Agent Card when Ramp is connected unless pay_with names another card (atlas/tools/finance_buy.py); a personal errand pays with the user's own Link card.
- "Never type a card number yourself, even one sent in chat." — Atlas never types a card number (prompt rule): the user types their card into the Secure Form (RequestUserForm), or a one-time card pays (RequestCardPurchase).
- "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there." — In Atlas a computerUse Subagent's click on a button that pays, buys, deletes or changes access waits on its card in the chat (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), the money floor whatever yes came before it.

## Replaced

- "Run SearchPlugins for a travel or lodging connector and for the site the user names. Use a connector when one is installed." → "Search with AskToConnect (query) for a travel or lodging connector and for the site the user names; it says whether each is connected and shows no card. Use a connector when one is connected, and find its tools with GetDynamicTools." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "Install a missing connector with InstallPlugin without asking" → "Ask for a missing connector with AskToConnect, its id from the search as connector, without asking" — Atlas installs nothing: AskToConnect shows the Connect card for the provider id its search gave (atlas/tools/ask_to_connect.py).

## The chat dispatches again

- When this skill was first imported, Atlas's main agent drove the cloud computer's browser itself, so Grok's dispatch wording (dispatch a `computerUse` subagent, tell it what to read back, re-dispatch, have the subagent select or click, brief the browser subagent, paste the Dispatch snippet into the Task text) was renamed to "your own browser tools". Since 1 Nov Atlas's chat sends every browser step to a computerUse Subagent with Task and puts a site guide's steps in its prompt (atlas/harness/delegating_prompt.py, the Screen rule; .scratch/grokbot-subagents/spec.md), so that wording is true about Atlas and is copied as captured.
- Two lines Atlas added for the old way are gone with it: "A payment method saved on the site's own account still pays: select it with your own browser tools, then propose the place-order button with ProposeElementClick." and "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money." The added line "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there." says the same for the subagent's click.

## RecallMemory shipped

- When this skill was first imported, Atlas's memory had no search, so Grok's "Call RecallMemory for older trips or preferences that are not listed." was deleted as false about Atlas. RecallMemory has shipped since (atlas/tools/memory.py: it searches durable memory for facts not in the prompt's memory section), so the line is back as Grok wrote it.

## The Vault shipped

- When this skill was first imported, Atlas had no Vault or Secure Form: its steps carried "Atlas can't do this step yet: the password vault", and added lines sent sign-ins, private values and the user's own card to Take over for the wait. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so those can't-do lines and added lines are gone, and the Secure Form is named RequestUserForm (mapping table). A step that pays with a card saved in the Vault carries "Atlas can't do this step yet: saved cards" instead, since Atlas's Vault holds no cards (.scratch/cloud-computer-grok/spec.md, The Vault).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
