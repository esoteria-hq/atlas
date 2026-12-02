# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "When place_phone_call is among your tools, place a call only after their yes on the question that offered it; its approval card shows the script, and they can edit it." — Atlas has no place_phone_call (phone calls are on the fixed list of steps Atlas can't do yet), and the sentence holds only with that tool among yours; the draft and the refund form still ask.

## Renamed beyond single names

- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's question widget is Atlas's SendToUser (type widget).
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "A signup, a plan change, or a cancellation starts with one question widget that states" became "A signup, a plan change, or a cancellation starts with one SendToUser (type widget) question that states". Grok's question widget is Atlas's SendToUser (type widget).
- "A dismissed widget is a no." became "A dismissed SendToUser (type widget) is a no." (4 times). Grok's question widget is Atlas's SendToUser (type widget).
- "Send its own question widget, with the renewal price and the end date, and end the turn." became "Ask its own SendToUser (type widget) question, with the renewal price and the end date, and end the turn.". Grok's question widget is Atlas's SendToUser (type widget).
- "until the user answers that widget." became "until the user answers that question.". Grok's question widget is Atlas's SendToUser (type widget).
- "Declining the offer, or dismissing that widget," became "Declining the offer, or dismissing that question,". Grok's question widget is Atlas's SendToUser (type widget).
- "Send a question widget that names the service, the plan, and the date access ends" became "Ask a SendToUser (type widget) question that names the service, the plan, and the date access ends". Grok's question widget is Atlas's SendToUser (type widget).
- "Do not click the confirm control until that widget's yes." became "Do not click the confirm control until that question's yes.". Grok's question widget is Atlas's SendToUser (type widget).
- "3. When they asked to cancel, send the first question widget and end the turn." became "3. When they asked to cancel, ask the first SendToUser (type widget) question and end the turn.". Grok's question widget is Atlas's SendToUser (type widget).
- "If the user declines it or dismisses the widget, go on," became "If the user declines it or dismisses the question, go on,". Grok's question widget is Atlas's SendToUser (type widget).
- "Click the confirm control only after that widget's yes," became "Click the confirm control only after that question's yes,". Grok's question widget is Atlas's SendToUser (type widget).
- "Send one question widget that states" became "Ask one SendToUser (type widget) question that states". Grok's question widget is Atlas's SendToUser (type widget).
- "Send the first question widget from Shared rules" became "Ask the first SendToUser (type widget) question from Shared rules". Grok's question widget is Atlas's SendToUser (type widget).
- "Send a question widget that names" became "Ask a SendToUser (type widget) question that names" (2 times). Grok's question widget is Atlas's SendToUser (type widget).
- "send a question widget that names" became "ask a SendToUser (type widget) question that names". Grok's question widget is Atlas's SendToUser (type widget).
- "send a question widget that shows what it says" became "ask a SendToUser (type widget) question that shows what it says". Grok's question widget is Atlas's SendToUser (type widget).
- "Send one question widget that names the service, the charge" became "Ask one SendToUser (type widget) question that names the service, the charge". Grok's question widget is Atlas's SendToUser (type widget).
- "A plan change waits for a question widget under Shared rules." became "A plan change waits for a SendToUser (type widget) question under Shared rules.". Grok's question widget is Atlas's SendToUser (type widget).
- "the widget says that" became "the question says that" (2 times). Grok's question widget is Atlas's SendToUser (type widget).
- "The widget ends the turn." became "The question ends the turn." (3 times). Grok's question widget is Atlas's SendToUser (type widget).
- "disagrees with the widget" became "disagrees with the question". Grok's question widget is Atlas's SendToUser (type widget).
- "A yes on this widget approves the signup only." became "A yes on this question approves the signup only.". Grok's question widget is Atlas's SendToUser (type widget).
- "the signup widget" became "the signup question" (2 times). Grok's question widget is Atlas's SendToUser (type widget).
- "A yes on an earlier widget is not this yes." became "A yes on an earlier question is not this yes.". Grok's question widget is Atlas's SendToUser (type widget).
- "including the first question widget," became "including the first question,". Grok's question widget is Atlas's SendToUser (type widget).
- "the unused-row widget" became "the unused-row question". Grok's question widget is Atlas's SendToUser (type widget).
- "Submit it only after that widget's yes." became "Submit it only after that question's yes.". Grok's question widget is Atlas's SendToUser (type widget).
- "Read the Cursor-managed `routines` skill before you create it." became "Read the built-in `writing-routines` skill before you create it." (2 times). Grok's routines skill is Atlas's writing-routines (skills/README.md), and a Cursor-managed skill is a built-in one (mapping table: Cursor → Atlas, built-in).
- "When the Finance connector is connected, also read the transactions of the accounts it lists" became "When a finance app is connected (ListFinanceActions, RunFinanceRead), also read the transactions of the accounts it lists". Grok's Finance connector reads the user's bank and card accounts; Atlas reads transactions in the user's connected finance apps with ListFinanceActions and RunFinanceRead (atlas/tools/finance.py).
- "name only the kinds of account Finance's results show" became "name only the kinds of account those results show". Grok's Finance connector is Atlas's connected finance apps, named in the line before.

## Can't-do lines added

- Atlas can't do this step yet: phone calls

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there." — In Atlas a computerUse Subagent's click on a button that pays, buys, deletes or changes access waits on its card in the chat (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), the money floor whatever yes came before it. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).
- "A click that cancels the subscription or membership, or changes, upgrades or downgrades the plan, waits on its card in the chat too: tell the user it's there." — In Atlas a computerUse Subagent's click that commits the user waits on its card in the chat, as a click that pays does (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), so the user's chat yes comes first and the card follows. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).

## Replaced

- "Save the service, the plan, the end date, and the link with memory." → "Keep the proof in your reply; save the service, the plan, the end date, and the link with memory only if the user wants them kept." — Memory holds facts for every session, not one task's proof (atlas/tools/memory.py).
- "Run GetDynamicTools for the service, and for the user's email. Use a connector when one is installed." → "Search with AskToConnect (query) for the service, and for the user's email; it says whether each is connected and shows no card. Use a connector when one is connected, and find its tools with GetDynamicTools." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "Install a missing connector with AskToConnect without asking" → "Ask for a missing connector with AskToConnect, its id from the search as connector, without asking" — Atlas installs nothing: AskToConnect shows the Connect card for the provider id its search gave (atlas/tools/ask_to_connect.py).
- "Save the service, the amount, the date, and the link or the call's result with UpdateMemory." → "Keep the proof in your reply; save the service, the amount, the date, and the link or the call's result with UpdateMemory only if the user wants them kept." — Memory holds facts for every session, not one task's proof (atlas/tools/memory.py), as with the cancellation's proof above.

## The chat holds no click tool

- Atlas's chat never holds ProposeElementClick: only the computerUse Subagent does, and its click on a button that pays, buys or commits the user waits on its card in the chat (atlas/tools/offered_toolsets.py; atlas/harness/delegating_prompt.py, the Screen rule). Lines Atlas added that told the chat to propose a click are reworded or gone: "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money."; "A click that cancels the subscription or membership, or changes, upgrades or downgrades the plan, raises a card the user approves (propose that button with ProposeElementClick), as the floor does for money.".

## The Vault shipped

- When this skill was first imported, Atlas had no Vault or Secure Form: its steps carried "Atlas can't do this step yet: the password vault", and added lines sent sign-ins, private values and the user's own card to Take over for the wait. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so those can't-do lines and added lines are gone, and the Secure Form is named RequestUserForm (mapping table).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
