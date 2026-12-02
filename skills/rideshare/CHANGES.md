# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's question widget is Atlas's SendToUser (type widget).
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "5. Send a question widget with the real options on the screen" became "5. Ask with SendToUser (type widget), using the real options on the screen". Grok's question widget is Atlas's SendToUser (type widget).
- "ask which one in the same widget or a follow-up before you request." became "ask which one in the same SendToUser (type widget) question or a follow-up before you request.". Grok's question widget is Atlas's SendToUser (type widget).
- "- One widget for the ride type, and a second only when the payment method is also ambiguous. Fold both into one when the widget stays short." became "- One SendToUser (type widget) question for the ride type, and a second only when the payment method is also ambiguous. Fold both into one when the question stays short.". Grok's question widget is Atlas's SendToUser (type widget).
- "3. Take a Screenshot of the ride options" became "3. Take a Screenshot of the ride options". Grok's Screenshot tool is, in Atlas, Screenshot for a picture the user sees (mapping table).
- "check again with a fresh Screenshot before the ETA runs out" became "check again with a fresh ReadPageElements before the ETA runs out". Grok's Screenshot tool, used here to read the screen again, is, in Atlas, ReadPageElements, which reads the page's text; Screenshot is only for a picture the user is shown (mapping table).

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "The click that requests or schedules the ride waits on its card in the chat, as the floor does for money: tell the user it's there." — In Atlas a computerUse Subagent's click on a button that pays or commits the user waits on its card in the chat (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py, Schedule), the money floor whatever chat yes came before it (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md).

## Replaced

- "Run GetDynamicTools for the service the user named, and for the services they usually use if they did not name one. Use a connector when one is installed." → "Search with AskToConnect (query) for the service the user named, and for the services they usually use if they did not name one; it says whether each is connected and shows no card. Use a connector when one is connected, and find its tools with GetDynamicTools." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "If the search finds nothing, open the service's web app" → "If the search finds no available connector for it, open the service's web app" — The search lists the apps Atlas can connect, each available in this build or not; the browser is for a service with none it can connect.
- "Install a missing connector with AskToConnect without asking" → "Ask for a missing connector with AskToConnect, its id from the search as connector, without asking" — Atlas installs nothing: AskToConnect shows the Connect card for the provider id its search gave (atlas/tools/ask_to_connect.py).

## The chat dispatches again

- When this skill was first imported, Atlas's main agent drove the cloud computer's browser itself, so Grok's dispatch wording (dispatch a `computerUse` subagent, dispatch the subagent to request the ride, brief the browser subagent) was renamed to "your own browser tools". Since 1 Nov Atlas's chat sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule; .scratch/grokbot-subagents/spec.md), so that wording is true about Atlas and is copied as captured.
- Three lines Atlas added for the old way are gone with it: "A payment method saved on the site's own account still pays: select it with your own browser tools, then propose the place-order button with ProposeElementClick.", "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money." and "The click that schedules a ride raises a card the user approves (propose that button with ProposeElementClick), as the floor does for money." The added line "The click that requests or schedules the ride waits on its card in the chat, as the floor does for money: tell the user it's there." says the same for the subagent's click.

## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## The Vault shipped

- When this skill was first imported, Atlas had no Vault or Secure Form: its steps carried "Atlas can't do this step yet: the password vault", and added lines sent sign-ins, private values and the user's own card to Take over for the wait. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so those can't-do lines and added lines are gone, and the Secure Form is named RequestUserForm (mapping table).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
