# What changed from the captured text

The text is the 'Route leads and draft the first reply' skill of Grok Bot's marketplace template leadsworth, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "5. Leave every draft unsent. When Gmail is connected, save it as a draft in their account and say it is sitting there unsent." → "5. Leave every draft unsent. When their mail is connected, save it as a draft in their account (SaveEmailDraft) and say it is sitting there unsent. A reply goes out only when the user asks, through its send review card." — Atlas saves a draft in the user's Gmail or Outlook with SaveEmailDraft; a send waits on its action's review card.
- "Save drafts under the lead desk folder." → "Save drafts in the `lead-desk/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a file that lasts lives in a Project.

## Frontmatter

- `name` is route-leads-and-draft-the-first-reply, Atlas's name for the template's 'Route leads and draft the first reply', in kebab-case.
- `description` is the template's own description of the skill.
