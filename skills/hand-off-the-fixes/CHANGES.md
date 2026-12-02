# What changed from the captured text

The text is the 'Hand off the fixes' skill of Grok Bot's marketplace template critiquito, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "2. Draft before you send. Show the exact titles and bodies in the chat and wait for a yes. One yes covers the batch they just read, not future ones." → "2. Draft before you file. Show the exact titles and bodies in the chat first. Tickets and pages the user asked for are filed as drafted (CreateLinearIssue, CreateNotionPage or AppendNotionPage); a channel post goes out only through DraftExternalMessage's review card." — Atlas makes the edits to issues and pages the user asked for without another confirmation, and posts to a channel only through the send's review card, not on a yes in the chat (docs/adr/2026-10-15-requests-authorize-ordinary-work.md).
- "so the weekly check can point at them." → "so a later critique, or a weekly check the user sets up as a routine, can point at them." — Critiquito's weekly open fixes check was its bot's routine, which doesn't come with the skill; the user sets one up by asking.
- "Save the handoff record under design critiques with the screen name." → "Save the handoff record in `design-critiques/` with the screen name. The design critiques folder is a folder, `design-critiques/`, in the Project selected for this work (project_list), holding a dated critique for each screen reviewed and one open fix list per screen. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Critiquito kept its critiques and fix lists in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is hand-off-the-fixes, Atlas's name for the template's 'Hand off the fixes', in kebab-case.
- `description` is the template's own description of the skill.
