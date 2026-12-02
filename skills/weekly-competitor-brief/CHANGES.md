# What changed from the captured text

The text is the 'Weekly competitor brief' skill of Grok Bot's marketplace template competitor-watching, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the brief dated under competitors and attach it here, then deliver it to the destination the user picked. Anything that posts or emails goes to them as a draft first." → "Save the brief, dated, in a `competitors/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Attach it to your reply (PublishFile, then the file on a MEDIA: line), then deliver it where the user asked. A post or an email goes out only through its review card." — Grok's bot kept the brief in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a brief that lasts lives in a Project. A post or an email waits on its action's review card in Atlas, not on a draft the user answers in chat.

## Frontmatter

- `name` is weekly-competitor-brief, Atlas's name for the template's 'Weekly competitor brief', in kebab-case.
- `description` was rewritten: The template's weekly brief routine doesn't come with the skill; the user sets up a routine by asking.
