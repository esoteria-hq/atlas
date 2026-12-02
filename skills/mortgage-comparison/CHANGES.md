# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Finances (Plaid)](/opt/hatch/connectors/plaid/CONNECTOR.md)" became "Finances (Plaid) (missing)". Atlas has no Finances (Plaid) connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Google Calendar](/opt/hatch/connectors/google_calendar/CONNECTOR.md)" became "Google Calendar (the `using-google` skill)". A Muse connector's CONNECTOR.md link is the matching Atlas `using-<app>` guide (mapping table: CONNECTOR.md links → the using-<app> guide).
- "[Outlook Calendar](/opt/hatch/connectors/outlook_calendar/CONNECTOR.md)" became "Outlook Calendar (the `using-microsoft` skill)". A Muse connector's CONNECTOR.md link is the matching Atlas `using-<app>` guide (mapping table: CONNECTOR.md links → the using-<app> guide).
- "[Rocket](/opt/hatch/connectors/rocket/CONNECTOR.md)" became "Rocket (missing)". Atlas has no Rocket connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Scheduling](/opt/muse/skills/scheduling/SKILL.md)" became "the `scheduling` skill". Atlas takes Grok's skill for this job instead of Muse's scheduling (spec, "Which skills come in"), so the link names Grok's `scheduling`.
- "[Home Search](/opt/muse/skills/home-search/SKILL.md)" became "the `home-search` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "Submitting a lender's quote, pre-approval or callback form sends the user's details, so get their yes on the exact request first. Hand a sign-in, an identity number or credit-check consent to the user with Take over (`RequestTakeOver`). An email to a lender goes with DraftExternalMessage." — A lender's form sends the user's details to someone, so it waits for their yes (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md); identity numbers and credit-check consent are the user's to give through Take over, and Atlas emails with DraftExternalMessage.
- "- Mercury (the `using-mercury` skill) for balances and transactions in a connected business bank account, through RunFinanceRead." — The list named only a missing connector; Atlas reads a connected Mercury account through RunFinanceRead (skills/using-mercury).

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat (capability "adding a connector from chat"); AskToConnect searches the apps it can connect, and a hosted MCP server is added by the user on the Connectors page (desktop/src/renderer/app/connectors/CustomMcp.tsx; skills/using-custom-mcp).
- "These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — An Atlas connector depends on the user connecting it on the Connectors page, not on a channel or device; AskToConnect's search mode says which are connected (atlas/tools/ask_to_connect.py).
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run, not connected-app operations; SearchAppActions finds those and AskToConnect the apps the user could connect.

## Replaced

- "Compare home-loan offers on the same assumptions, with rate, APR, fees and monthly cost side by side, then follow through on the user's chosen next step." → "When the user asks about mortgage rates, compares home-loan offers or Loan Estimates, wonders which lender or how many points to take, or wants a pre-approval, read this before you look up rates or fill any lender form. Finding the home itself is home-search." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
