# What changed from the captured text

The text is the 'Pipeline health report' skill of Grok Bot's marketplace template leadsworth, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the report dated under the lead desk folder and attach it here, then send it to the destination they picked. Anything that posts to a channel goes to them as a draft first." → "Save the report, dated, in the `lead-desk/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Attach it to your reply (PublishFile, then the file on a MEDIA: line), then deliver it where the user asked. A post or an email goes out only through its review card." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a file that lasts lives in a Project. A post or an email waits on its action's review card in Atlas, not on a draft the user answers in chat.

## Frontmatter

- `name` is pipeline-health-report, Atlas's name for the template's 'Pipeline health report', in kebab-case.
- `description` was rewritten: The template's weekly report routine doesn't come with the skill; the user sets up a routine by asking.
