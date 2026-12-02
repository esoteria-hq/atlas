# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "A run does not reliably remember what earlier runs sent, so" — False about Atlas: UpdateRoutineProgress gives each run what earlier runs recorded. Grok's text says it twice, in the deal watch and the charge watch.
- "When place_phone_call is among your tools, place a call only after their yes on the question that offered it; its approval card shows the script, and they can edit it." — Atlas has no place_phone_call (phone calls are on the fixed list of steps Atlas can't do yet), and the sentence holds only with that tool among yours; the draft, the form and the chat still ask.
- "When UpdateMemory also takes an audience, as on a Team Bot or in a shared conversation, give audience "user", so only this person sees them, and never "team" or no audience, which teammates would read. When audience "user" is refused, save nothing and tell the user this chat cannot remember the list." — False about Atlas: UpdateMemory takes no audience, and Atlas is one agent for one user, with no team bot or shared conversation.
- "A fact longer than 500 characters is cut at the end with no error, so keep each part under 450 characters. After each write, check that the saved text UpdateMemory returns still ends with that part's last item; when it does not, save the cut items as a new part before you forget any old text." — False about Atlas: UpdateMemory cuts no fact; past a file's 4,000 characters it moves older lines to Archived memory, where RecallMemory still finds them (atlas/tools/memory.py).

## Renamed beyond single names

- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's question widget is Atlas's SendToUser (type widget).
- "- Have the subagent download a label to `/workspace`, named by store and item, and attach the file with SendToUser so the user can print it at full size." became "- Download a label to your cloud computer's downloads with FetchPageFile, named by store and item, then publish it with PublishFile and put it on a MEDIA line of your reply so the user can print it at full size.". Grok's main agent can't touch the browser and sends a computerUse subagent; Atlas's main agent drives the cloud computer's browser itself (mapping table: computerUse subagent → the main agent's own browser tools). Grok's /workspace folder and SendToUser attachment are, in Atlas, a file saved to the cloud computer's downloads (FetchPageFile) and published with PublishFile on a MEDIA line of the reply.
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "so the subagent reads them from the page's images with a page script." became "so the subagent reads them from the page's images with a page script (RunBrowserCode).". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "4. Before you submit, send one question widget with the item," became "4. Before you submit, ask one SendToUser (type widget) question with the item,". Grok's question widget is Atlas's SendToUser (type widget).
- "A dismissed widget is a no." became "A dismissed question is a no." (2 times). Grok's question widget is Atlas's SendToUser (type widget).
- "Before you click cancel, send a question widget with the item and the order number." became "Before you click cancel, ask a SendToUser (type widget) question with the item and the order number.". Grok's question widget is Atlas's SendToUser (type widget).
- "Before you dispatch the browser subagent, Read the" became "Before you dispatch the browser subagent, read with Skill the". Grok's Read of a catalog skill is Atlas's Skill.
- "`site-playbooks-ups`" became "`site-ups`". Grok's site playbooks are Atlas's site guides, under the `site-<site>` names they are imported with (spec, 'Which skills come in').
- "`site-playbooks-usps`" became "`site-usps`". Grok's site playbooks are Atlas's site guides, under the `site-<site>` names they are imported with (spec, 'Which skills come in').
- "`site-playbooks-fedex`" became "`site-fedex`". Grok's site playbooks are Atlas's site guides, under the `site-<site>` names they are imported with (spec, 'Which skills come in').
- "after a run reports a drop or a flagged charge, it reads its own routine with action "get" and edits its instructions." became "After a run reports a drop or a flagged charge, it records it with UpdateRoutineProgress.". Atlas's routine runs record what the next run needs with UpdateRoutineProgress, which the next run reads (atlas/harness/background_run_text.py), so a run's own notes stay out of the instructions the user set up.
- "after a run reports a flag, it reads its own routine with action "get" and edits its instructions to save the order number and each charge it reported." became "After a run reports a flag, it records with UpdateRoutineProgress the order number and each charge it reported.". Atlas's routine runs record what the next run needs with UpdateRoutineProgress, which the next run reads (atlas/harness/background_run_text.py), so a run's own notes stay out of the instructions the user set up.
- "it first reads its own routine with action "get" and edits its instructions to save that the partial refund was reported," became "it first records with UpdateRoutineProgress that the partial refund was reported,". Atlas's routine runs record what the next run needs with UpdateRoutineProgress, which the next run reads (atlas/harness/background_run_text.py), so a run's own notes stay out of the instructions the user set up.
- "the Cursor-managed `routines` skill" became "the built-in `writing-routines` skill" (6 times). Grok's routines skill is Atlas's writing-routines (one_copy in tests/skills/import_rules.json keeps one), and a Cursor-managed skill is a built-in one (mapping table: Cursor → Atlas, built-in).
- "the store's connector when one is installed" became "the store's connector when one is connected". Atlas installs nothing; AskToConnect's search says whether a connector is connected (atlas/tools/ask_to_connect.py).
- "When the Finance connector is connected, also read the transactions of the accounts it lists" became "When a finance app is connected (ListFinanceActions, RunFinanceRead), also read the transactions of the accounts it lists". Grok's Finance connector reads the user's bank and card accounts; Atlas reads transactions in the user's connected finance apps with ListFinanceActions and RunFinanceRead (atlas/tools/finance.py).
- "name only the kinds of account Finance's results show" became "name only the kinds of account those results show". Grok's Finance connector is Atlas's connected finance apps, named in the line before.
- "4. When the Finance connector is connected, the charges for those recent orders," became "4. When a finance app is connected (ListFinanceActions, RunFinanceRead), the charges for those recent orders,". Grok's Finance connector reads the user's bank and card accounts; Atlas reads transactions in the user's connected finance apps with ListFinanceActions and RunFinanceRead (atlas/tools/finance.py).
- "Send one question widget with the order, the extra amount, and each way as its own option." became "Ask one SendToUser (type widget) question with the order, the extra amount, and each way as its own option.". Grok's question widget is Atlas's SendToUser (type widget).
- "The widget ends the turn." became "The question ends the turn.". Grok's question widget is Atlas's SendToUser (type widget).
- "send a question widget that shows what it says and the amount. Submit it only after that widget's yes." became "ask a SendToUser (type widget) question that shows what it says and the amount. Submit it only after that question's yes.". Grok's question widget is Atlas's SendToUser (type widget).
- "send a question widget that shows your first message and the amount, and start the chat only after that widget's yes." became "ask a SendToUser (type widget) question that shows your first message and the amount, and start the chat only after that question's yes.". Grok's question widget is Atlas's SendToUser (type widget).
- "Save one fact of type "journal" with UpdateMemory for each saving," became "Save one line in the spend log for each saving,". Grok keeps its savings as journal facts beside the Spendlog; Atlas's memory has no fact types and keeps no completed-work logs, so the line goes to the missing spend log, as the purchases skill's Spendlog does.
- "When `SendToUser` has a `shopping` field," became "When the reply has a `shopping` field,". Grok's SendToUser card fields are fields of Atlas's final reply, which has none yet (mapping table: SendToUser reply, order and shipment card fields → the final reply, card fields marked missing).

## Can't-do lines added

- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: card fields in replies
- Atlas can't do this step yet: an inbox of Atlas's own
- Atlas can't do this step yet: a spend log
- Atlas can't do this step yet: card fields in replies

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "Take it with Screenshot publish: false, crop it with python3 in the terminal, then publish it with PublishFile and put it on a MEDIA: line." — Screenshot has no crop; publish: false keeps the picture on the cloud computer for the terminal (atlas/tools/screen_outputs.py), whose python3 has Pillow.
- "Save a scheduled watch with the product page in watches; a Gmail alert the user signed up for can also start an event routine." — Signing up for the store's alert email at an address of Atlas's own needs an inbox Atlas lacks; a routine browses with cloud_computer and site_origins, and Gmail can start one (atlas/tools/routines.py).
- "Propose it with `UpdateRoutine` with action "create"." — A routine the user keeps running is `UpdateRoutine` with action "create" (atlas/tools/routines.py).
- "The cancel click waits on its card in the chat, as a click that pays does: tell the user it's there." — In Atlas a computerUse Subagent's click that commits the user waits on its card in the chat, as a click that pays does (atlas/harness/delegating_prompt.py, the Screen rule; cloud_computer/cloud_computer/parking.py), so the user's chat yes comes first and the card follows. The chat holds no ProposeElementClick (atlas/tools/offered_toolsets.py).

## Replaced

- "5. Save the claim or ticket number with memory, and give it to the user" → "5. Keep the claim or ticket number in your reply and in any follow-up routine's instructions or its UpdateRoutineProgress, and give it to the user" — Memory holds facts for every session, not a task's numbers (atlas/tools/memory.py); a follow-up routine keeps them in its instructions or UpdateRoutineProgress.
- "Run GetDynamicTools for the store, and for the user's email when the order came by email. Use a connector when one is installed." → "Search with AskToConnect (query) for the store, and for the user's email when the order came by email; it says whether each is connected and shows no card. Use a connector when one is connected, and find its tools with GetDynamicTools." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "When no email connector is installed, offer to connect one" → "When no email connector is connected, offer to connect one" — Atlas installs nothing; AskToConnect's search says whether a mail connector is connected.
- "Install a missing connector with AskToConnect without asking" → "Ask for a missing connector with AskToConnect, its id from the search as connector, without asking" — Atlas installs nothing: AskToConnect shows the Connect card for the provider id its search gave (atlas/tools/ask_to_connect.py).
- "Save the order, the claim or ticket number, and the amount with UpdateMemory." → "Keep the order, the claim or ticket number, and the amount in your reply and in any follow-up routine's instructions or its UpdateRoutineProgress." — Memory holds facts for every session, not a task's numbers (atlas/tools/memory.py), as with the claim number in Problems with an order.
- "Save these facts with type "shared_journal", so every one of the user's bots reads the same list. Where UpdateMemory does not offer that type, or refuses a write to it, save them with type "journal"." → "Save these facts with UpdateMemory in the Facts section." — Atlas's UpdateMemory files each fact under a section, with no fact types, and Atlas is one agent for one user, so no other bot reads the list (atlas/tools/memory.py).

## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## Page scripts shipped

- When this skill was first imported, Atlas could not run a page script, so an added line said: "Page-script snippets are unavailable in Atlas. Read with ReadPageElements, ReadPageText, FindPageElements or SearchPage instead, and report any data those reads cannot reach." RunBrowserCode has shipped since (atlas/tools/browser_scripts.py, docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), and this skill's page-script steps say to run them with RunBrowserCode, so that line is gone.

## RecallMemory shipped

- When this skill was first imported, Atlas's memory had no search, so "Call RecallMemory for an older one the user mentions, and for a claim or ticket number you saved." was deleted as false. RecallMemory searches memory now (atlas/tools/memory.py), and Grok's 19 Nov usual list recalls its parts with it, so the line is back.

## The chat holds no click tool

- Atlas's chat never holds ProposeElementClick: only the computerUse Subagent does, and its click on a button that pays, buys or commits the user waits on its card in the chat (atlas/tools/offered_toolsets.py; atlas/harness/delegating_prompt.py, the Screen rule). Lines Atlas added that told the chat to propose a click are reworded or gone: "The cancel click raises a card the user approves (propose that button with ProposeElementClick), as the floor does for money.".

## The Vault shipped

- When this skill was first imported, Atlas had no Vault or Secure Form: its steps carried "Atlas can't do this step yet: the password vault", and added lines sent sign-ins, private values and the user's own card to Take over for the wait. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so those can't-do lines and added lines are gone, and the Secure Form is named RequestUserForm (mapping table).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
