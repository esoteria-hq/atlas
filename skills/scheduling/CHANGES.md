# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- ", then RecallMemory" — False about Atlas: Atlas's memory has no search; every saved entry is already in the Memory section of the prompt.
- "Tools run on UTC." — False about Atlas: its calendar tools take and give times in the user's time zone (or the zone named).
- "When the user already typed their card into chat, use it as given for that checkout instead of sending the form." — Breaks an Atlas rule: Atlas never types, stores or repeats a card number (prompt rule; RequestCardPurchase types a one-time card into the checkout without the model seeing it).

## Renamed beyond single names

- "When Google Calendar or Outlook Calendar tools are among your tools, work through that connector without running SearchPlugins," became "When ListCalendarEvents, FindFreeTime and EditCalendarEvent are among your tools (Google Calendar through the `using-google` skill, Outlook Calendar through the `using-microsoft` skill), work through them without running GetDynamicTools,". Atlas's calendar connector is its calendar tools: ListCalendarEvents and FindFreeTime read, EditCalendarEvent writes (Google through `using-google`, Outlook through `using-microsoft`).
- "put up a calendar connect card in this turn, before any question widget." became "put up a calendar connect card in this turn, before any SendToUser (type widget) question.". Grok's question widget is Atlas's SendToUser (type widget).
- "The connected calendar connector: existing events, free and busy times, who is already on an event." became "The connected calendar, through ListCalendarEvents and FindFreeTime: existing events, free and busy times, who is already on an event.". Atlas's calendar connector is its calendar tools: ListCalendarEvents and FindFreeTime read, EditCalendarEvent writes (Google through `using-google`, Outlook through `using-microsoft`).
- "send one question widget that batches every unresolved meaning-changing detail with real options you verified, and stop. The widget ends the turn." became "ask one SendToUser (type widget) that batches every unresolved meaning-changing detail with real options you verified, and stop. The SendToUser (type widget) ends the turn.". Grok's question widget is Atlas's SendToUser (type widget).
- "More than one still fits after grounding. Ask with a widget." became "More than one still fits after grounding. Ask with SendToUser (type widget).". Grok's question widget is Atlas's SendToUser (type widget).
- "When a gap survives, send the one batched widget and end the turn." became "When a gap survives, ask the one batched SendToUser (type widget) and end the turn.". Grok's question widget is Atlas's SendToUser (type widget).
- "4. Act through the connector and send any message the class calls for." became "4. Act through EditCalendarEvent and send any message the class calls for.". Atlas's calendar connector is its calendar tools: ListCalendarEvents and FindFreeTime read, EditCalendarEvent writes (Google through `using-google`, Outlook through `using-microsoft`).
- "Fetch it, read who is on it, and confirm with a widget before writing." became "Fetch it, read who is on it, and confirm with SendToUser (type widget) before writing.". Grok's question widget is Atlas's SendToUser (type widget).
- "call update_event or delete_event with scope thisAndFollowing" became "call EditCalendarEvent with scope thisAndFollowing". Atlas's calendar connector is its calendar tools: ListCalendarEvents and FindFreeTime read, EditCalendarEvent writes (Google through `using-google`, Outlook through `using-microsoft`).
- "with `RequestVirtualCard` among your tools this turn, raise a one-time card with the site as merchant and type it only into the merchant's checkout; a denial is final." became "with `RequestCardPurchase` among your tools this turn, fill the checkout up to the payment step and call it with the site as merchant; it types the one-time card only into the merchant's checkout; a denial is final.". Grok raises a Link card with RequestVirtualCard and types it in; Atlas's RequestCardPurchase takes the checkout filled up to the payment step and types the one-time card itself, so the model never sees it (mapping table: RequestVirtualCard → RequestCardPurchase).
- "put the appointment on the calendar through the connector," became "put the appointment on the calendar through EditCalendarEvent,". Atlas's calendar connector is its calendar tools: ListCalendarEvents and FindFreeTime read, EditCalendarEvent writes (Google through `using-google`, Outlook through `using-microsoft`).
- "Confirm with a widget first, write it in the user's voice, and send it through the Gmail connector or the thread's own channel." became "Confirm with SendToUser (type widget) first, write it in the user's voice, and send it through DraftExternalMessage or the thread's own channel.". Grok's question widget is Atlas's SendToUser (type widget). Atlas sends an email with DraftExternalMessage, on its review card.
- "Offer it once: a question widget names the other saved method, and the order card, `RequestVirtualCard`, or the Secure Form is itself the ask." became "Offer it once: SendToUser (type widget) names the other saved method, and the order card, `RequestCardPurchase`, or the Secure Form is itself the ask.". Grok's question widget is Atlas's SendToUser (type widget). Grok raises a Link card with RequestVirtualCard; Atlas's RequestCardPurchase is that ask (mapping table: RequestVirtualCard → RequestCardPurchase).
- "Confirm with a widget before it places the reservation." became "Confirm with SendToUser (type widget) before it places the reservation.". Grok's question widget is Atlas's SendToUser (type widget).
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "ask which one in the confirmation widget." became "ask which one in the confirming SendToUser (type widget).". Grok's question widget is Atlas's SendToUser (type widget).

## Can't-do lines added

- Atlas can't do this step yet: changing a repeating calendar series from one occurrence on
- Atlas can't do this step yet: saved cards
- Atlas can't do this step yet: card fields in replies

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "Private time is written straight away; when EditCalendarEvent puts an invitation, a change others are told of, a cancellation or a reply to an invite on its card, say it's waiting for the user, not that it's done." — EditCalendarEvent reports a change waiting on its card (atlas/tools/calendar.py). The audit's "happens only on the user's click" is left out: approvals follow Grok Bot's (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md).
- "In Atlas today: a payment method saved on the site's account first; then RequestCardPurchase with the checkout filled to the payment step (pay_with the user's Link card for a personal booking, the company's Ramp Agent Card for work), which waits on the user's approval on its card; otherwise the Secure Form (RequestUserForm) for the card inputs the checkout shows, and Take over only when the page refuses the form or a card field fails. Never type a card yourself." — The marked step's order as Atlas can do it now: RequestCardPurchase pays with the card pay_with names after the user approves (atlas/tools/finance_buy.py), and a personal errand pays with the user's Link card (spec, A-FINBUY).
- "A payment method saved on the site's own account still pays: the subagent selects it, then proposes the place-order button with ProposeElementClick." — A payment method saved on the store's account still pays through the place-order click, which the website send gate cards (cloud_computer/cloud_computer/parking.py).
- "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there." — In Atlas a computerUse Subagent's click on a button that pays, buys, deletes or changes access waits on its card in the chat (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), the money floor whatever yes came before it. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).
- "The click that places it (Book, Schedule, Register) waits on its card in the chat, as a click that pays does: tell the user it's there." — In Atlas a computerUse Subagent's click that commits the user waits on its card in the chat, as a click that pays does (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), so the user's chat yes comes first and the card follows. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).

## Replaced

- "Run GetDynamicTools for the calendar that fits the user and install it with AskToConnect without asking which one: Outlook Calendar when their mail is Outlook or Microsoft 365, otherwise Google Calendar." → "Call AskToConnect without asking which one: microsoft (Outlook Calendar) when their mail is Outlook or Microsoft 365, otherwise google (Google Calendar)." — AskToConnect takes the provider id directly; nothing is installed.
- "End the turn on it, and ask anything still open" → "It ends the turn; ask anything still open" — The call itself ends the run.
- "When the user says they use the other calendar, install that one instead." → "When the user says they use the other calendar, ask to connect that one instead." — Atlas installs nothing.
- "The Gmail connector: the thread being scheduled. When it is not connected, install it the same way" → "The user's mail, through SearchEmailThreads and ReadEmailThread: the thread being scheduled. When it is not connected, ask to connect it the same way" — Atlas reads mail with SearchEmailThreads and ReadEmailThread, Gmail or Outlook.
- "A generated video link for a grounded virtual meeting, none for solo holds." → "A Google Meet link (add_meet) for a grounded virtual meeting on Google, none for solo holds." — EditCalendarEvent adds a video link only as add_meet, on Google (atlas/tools/calendar.py).
- "Your prompt's Time section, for every time" → "The zone on the [Now: …] line, for every time" — Atlas gives the user's zone on each message's [Now: …] line (atlas/harness/rep_time.py).
- "Cosmetic edits for the user's own view (title wording, color, a private description tag, reminders, visibility) notify nobody." → "Cosmetic edits for the user's own view (title wording, a private description tag) notify nobody; EditCalendarEvent sets no colour, reminders or visibility." — EditCalendarEvent has no colour, reminder or visibility fields (atlas/tools/calendar.py).
- "Add or remove people with the connector's add-attendee and remove-attendee style operations when the connector offers them, instead of replacing the whole list." → "To add or remove people, pass EditCalendarEvent the whole new guest list, starting from the list ListCalendarEvents gives." — EditCalendarEvent takes attendees as the whole new list (atlas/tools/calendar.py).
- "A routine firing on a schedule, created with routine_schedule:" → "A routine firing on a schedule, set up as the `writing-routines` skill says:" — routine_schedule saves later work for the current goal, not a standing routine; the routines skill holds how Atlas saves one, and follows the routines rework.
- "The event link is the proof. Put the link the connector returns in your report." → "Report what EditCalendarEvent's result says; include a link only when a result gives one." — EditCalendarEvent's result doesn't always carry an event link.
- "Confirm with SendToUser (type widget) first, write it in the user's voice, and send it through DraftExternalMessage or the thread's own channel." → "Confirm with SendToUser (type widget) first, write it in the user's voice (read their style with GetUserVoice), and send it through DraftExternalMessage or the thread's own channel." — Atlas reads the user's style with GetUserVoice and sends to Slack with DraftExternalMessage. The SendToUser (type widget) yes stays: approvals follow Grok Bot's (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md).
- "Run GetDynamicTools for the service first and use a connector when one exists." → "First search for the service with AskToConnect (query), which says whether it is connected and shows no card, and use a connector when one exists." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.


## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## The chat holds no click tool

- Atlas's chat never holds ProposeElementClick: only the computerUse Subagent does, and its click on a button that pays, buys or commits the user waits on its card in the chat (atlas/tools/offered_toolsets.py; atlas/harness/delegating_prompt.py, the Screen rule). Lines Atlas added that told the chat to propose a click are reworded or gone: "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money."; "The click that places it (Book, Schedule, Register) raises a card the user approves (propose that button with ProposeElementClick), as the floor does for money.".

## The Vault shipped

- When this skill was first imported, Atlas had no Vault or Secure Form: its steps carried "Atlas can't do this step yet: the password vault", and added lines sent sign-ins, private values and the user's own card to Take over for the wait. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so those can't-do lines and added lines are gone, and the Secure Form is named RequestUserForm (mapping table). A step that pays with a card saved in the Vault carries "Atlas can't do this step yet: saved cards" instead, since Atlas's Vault holds no cards (.scratch/cloud-computer-grok/spec.md, The Vault).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
