# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Ask in one widget first only when" became "Ask with SendToUser (type widget) first only when". Grok's question widget is Atlas's SendToUser (type widget).
- "Anything else comes through `RequestUserForm` with fields targeted at the live page." became "Anything else comes through the Secure Form with fields targeted at the live page.". Grok's RequestUserForm is Atlas's Secure Form (mapping table: RequestUserForm → RequestUserForm); "the Secure Form" keeps the sentence readable.
- "Never send a question widget before these;" became "Never ask with SendToUser (type widget) before these;". Grok's question widget is Atlas's SendToUser (type widget).
- "9. At the review step, confirm the application with a question widget," became "9. At the review step, confirm the application with SendToUser (type widget),". Grok's question widget is Atlas's SendToUser (type widget).
- "- Use a question widget for the pick only when" became "- Use SendToUser (type widget) for the pick only when". Grok's question widget is Atlas's SendToUser (type widget).
- "send one question widget that restates the posting," became "ask one SendToUser (type widget) question that restates the posting,". Grok's question widget is Atlas's SendToUser (type widget).
- "A dismissed widget is a no." became "A dismissed question is a no.". Grok's question widget is Atlas's SendToUser (type widget).
- "goes into the widget word for word." became "goes into the SendToUser (type widget) question word for word.". Grok's question widget is Atlas's SendToUser (type widget).
- "Name the file before the widget." became "Name the file before the SendToUser (type widget) question.". Grok's question widget is Atlas's SendToUser (type widget).
- "Before you dispatch the browser subagent, Read the" became "Before you dispatch the browser subagent, read with Skill the". Grok's Read of a skill in its catalog is Atlas's Skill (mapping table).
- "`site-playbooks-linkedin`" became "`site-linkedin`". Grok's site playbooks are imported as `site-<site>` (mapping table: site-playbooks-<site> → site-<site>).

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "Atlas paces LinkedIn itself: 8–20 s between actions and 80 pages a day, in chat only. Plan the shortlist within that." — Atlas paces LinkedIn in the browser (cloud_computer/cloud_computer/linkedin.py).

## Replaced

- "If they ask you to keep watching for new postings, create a routine with `routine_schedule`." → "If they ask you to keep watching for new postings, propose a routine with `UpdateRoutine` with action "create"; on LinkedIn it reads the guest jobs endpoint in the terminal, since only a chat may browse LinkedIn." — A watch the user keeps is routine_propose, and a routine never opens LinkedIn in the browser (cloud_computer/cloud_computer/linkedin.py), so it reads the terminal guest endpoint the site-linkedin guide names.
- "Run GetDynamicTools for a jobs connector and for the job site the user names. Use a connector when one is installed." → "Search with AskToConnect (query) for a jobs connector and for the job site the user names; it says whether each is connected and shows no card. Use a connector when one is connected, and find its tools with GetDynamicTools." — AskToConnect's search (query) says whether each app is connected and shows no card (atlas/tools/ask_to_connect.py); GetDynamicTools finds only the tools available in this run (atlas/tools/discovery.py), so it can't say whether an app is connected or could be.
- "Install a missing connector with AskToConnect without asking" → "Ask for a missing connector with AskToConnect, its id from the search as connector, without asking" — Atlas installs nothing: AskToConnect shows the Connect card for the provider id its search gave (atlas/tools/ask_to_connect.py).

## The chat dispatches again

- When this skill was first imported, Atlas's main agent drove the cloud computer's browser itself, so Grok's dispatch wording (dispatch a `computerUse` subagent, tell it what to read back, re-dispatch, have the subagent read, brief the browser subagent, paste the Dispatch snippet into the Task text) was renamed to "your own browser tools". Since 1 Nov Atlas's chat sends every browser step to a computerUse Subagent with Task and puts a site guide's steps in its prompt (atlas/harness/delegating_prompt.py, the Screen rule; .scratch/grokbot-subagents/spec.md), so that wording is true about Atlas and is copied as captured.

## RecallMemory shipped

- When this skill was first imported, Atlas's memory had no search, so Grok's "Call RecallMemory for older facts that are not listed." was deleted as false about Atlas. RecallMemory has shipped since (atlas/tools/memory.py: it searches durable memory for facts not in the prompt's memory section), so the line is back as Grok wrote it.

## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## The Vault shipped

- When this skill was first imported, Atlas had no Vault or Secure Form: its steps carried "Atlas can't do this step yet: the password vault", and added lines sent sign-ins, private values and the user's own card to Take over for the wait. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so those can't-do lines and added lines are gone, and the Secure Form is named RequestUserForm (mapping table).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
