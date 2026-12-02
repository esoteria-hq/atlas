# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill", marked (missing) where Atlas doesn't bundle that skill (spec, Copying rules).
- "with `tracking.create` and a `cron.add` job for a set time" became "with a `routine_schedule` routine for a set time". Muse's tracking record plus cron job is one Atlas routine (mapping table: tracking.create, cron.add → routine_schedule).

## Can't-do lines added

- Atlas can't do this step yet: Notion database rows and properties (SKILL.md)

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "On the user's Mac, read Apple Reminders with `Shell` (with the Mac's machineId); changing them still needs the website." — In SKILL.md: Shell (with the Mac's machineId) reads another app's data on the user's Mac, read-only (audit-muse task-management 8).

## Replaced

- "- Without a task app, Atlas can still carry a commitment for the user, such as a follow-up or a reminder, with a `routine_schedule` routine for a set time. A lasting aim belongs in the `goals` skill (missing), and a simple personal list can live in the `knowledge-organization` skill." → "- Without a task app, Atlas can still carry a commitment for the user, such as a follow-up, or a lasting aim, as an Open item (`UpdateOpenItems`) with its check-again time, and a reminder at a set time with `UpdateRoutine` with action "create". A simple personal list can live in Apple Notes (`MacWriteNotes` (action create)) or the user's notes app." — In SKILL.md: Atlas's record for anything the user has going on is an Open item, whose check-again time is its alarm (prompt_text.py); there is no goals skill, and knowledge-organization keeps no local notes file (audit-muse task-management 1, 2).
- "- Google Tasks (the `using-google-tasks` skill (missing))" → "- Google Tasks (the `using-google` skill, through `SearchGoogleMethods`)" — In SKILL.md: SearchGoogleMethods covers Google Tasks (audit-muse task-management 3).
- "- Notion (the `using-notion` skill) for task databases kept in a Notion workspace." → "- Notion (the `using-notion` skill) to read task databases kept in a Notion workspace. Atlas can't do this step yet: Notion database rows and properties - Add a task to a Notion database and set its Status, Owner or Due." — In SKILL.md: Atlas reads Notion databases but can't add a row or set its properties (audit-muse task-management 4).
- "- [Microsoft To Do](https://to-do.office.com/) for tasks in a Microsoft account." → "- Microsoft To Do (the `using-microsoft` skill, through `SearchMicrosoftMethods`) for tasks in a Microsoft account." — In SKILL.md: SearchMicrosoftMethods covers To Do, so it is a connector, not a website (audit-muse task-management 5).
- "- [Jira](https://www.atlassian.com/software/jira) for a team's issues, through the team's own Jira site." → "- Jira (the `using-atlassian` skill) for a team's issues." — In SKILL.md: Atlas has an Atlassian connector (audit-muse task-management 7).
- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — In SKILL.md: Atlas can't set up or build a connector from the chat; an app is connected on the Connectors page (AskToConnect) and a hosted MCP server is added there under Custom MCP connections (audit-muse X1).
- "- [Trello](https://trello.com/) for an existing board." → "- [Trello](https://trello.com/) for an existing board, or Trello (the `using-hosted-mcp-productivity` skill) when it is switched on and connected." — In SKILL.md: Trello has a hosted MCP preset, switched off until an admin turns it on for the profile (audit-muse task-management 6, with the audit's correction on presets).


## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## Replaced

- "Capture, organize and update the user's tasks in their own task app, such as Todoist, Asana, Linear or Google Tasks." → "When the user mentions their to-do list or tasks in Todoist, Asana, Linear, Jira, Google Tasks or another task app, or asks to add, update, finish or review tasks, read this before you create or change any. A reminder at a set time is writing-routines." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
