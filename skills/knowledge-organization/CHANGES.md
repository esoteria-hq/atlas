# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "When the user does not want to connect an app, a Markdown file under `~/workspace/notes/` works well. Tell them where you saved it." — Atlas keeps no local notes folder: a file it makes goes to the user's drive, and the user's own notes stay in their notes app.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill", marked (missing) where Atlas doesn't bundle that skill (spec, Copying rules).

## Can't-do lines added

- Atlas can't do this step yet: Notion database rows and properties (SKILL.md)

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "On the user's Mac, look in Apple Notes (`MacReadNotes` (action search)), an Obsidian vault (`SearchObsidian`) and their files (`SearchMacFiles`)." — In SKILL.md: Atlas reaches notes on the user's Mac directly (audit-muse knowledge-organization 1).
- "Atlas never trashes or deletes files in Google or Microsoft accounts; the user does that." — In SKILL.md: RunGoogleMethod and RunMicrosoftMethod refuse deletes (atlas/integrations/google_catalogue.py) (audit-muse knowledge-organization 7).
- "Apple Notes (`MacReadNotes` (action search), `MacReadNotes` (action read), `MacWriteNotes` (action create), `MacWriteNotes` (action append)) on the user's Mac." — In SKILL.md: Atlas has Apple Notes tools on the Mac (audit-muse knowledge-organization 2).

## Replaced

- "- Notion (the `using-notion` skill) for pages and databases in the user's Notion workspace." → "- Notion (the `using-notion` skill) for pages in the user's Notion workspace and reading its databases. Atlas can't do this step yet: Notion database rows and properties - Add a row to a Notion database or set its properties." — In SKILL.md: Atlas creates Notion pages, appends and edits text and reads databases, but can't add a row or set properties (audit-muse knowledge-organization 3).
- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — In SKILL.md: Atlas can't set up or build a connector from the chat; an app is connected on the Connectors page (AskToConnect) and a hosted MCP server is added there under Custom MCP connections (audit-muse X1).
- "- [OneNote](https://www.onenote.com/) for notebooks in a Microsoft account." → "- OneNote (the `using-microsoft` skill, through `SearchMicrosoftMethods`) for notebooks in a Microsoft account." — In SKILL.md: SearchMicrosoftMethods covers OneNote (audit-muse knowledge-organization 4).
- "- [Confluence](https://www.atlassian.com/software/confluence) for a team's wiki pages, through the team's own Confluence site." → "- Confluence (the `using-atlassian` skill) for a team's wiki pages." — In SKILL.md: Atlas has an Atlassian connector (audit-muse knowledge-organization 5).
- "- [iCloud Notes](https://www.icloud.com/notes/) for Apple Notes." → "- [iCloud Notes](https://www.icloud.com/notes/) for Apple Notes only when the user's Mac isn't available." — In SKILL.md: Atlas has Apple Notes tools on the Mac (atlas/tools/apple_notes.py), so the website is the slow route (audit-muse knowledge-organization 2).
- "- [Evernote](https://www.evernote.com/) only to share notes, delete notebooks or delete notes permanently, which the Evernote connector cannot do. Get the user's yes first." → "- [Evernote](https://www.evernote.com/) for notes in Evernote. Get the user's yes first before sharing notes, deleting notebooks or deleting notes permanently." — In SKILL.md: Atlas has no Evernote connector, so the website is the route for all of it; under the developer's approvals decision the user's yes stays as written (audit-muse knowledge-organization 6).

## Replaced

- "Find, add to and organize the user's notes, notebooks and documents in apps like Notion, Evernote, Google Docs and Drive, keeping the structure they already use." → "When the user mentions their notes, a notebook, a Notion page, Apple Notes, Obsidian or a Google Doc they keep notes in, or asks you to find, add to or tidy them, read this before you answer or create a new note. Tasks and to-dos are task-management." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
