# What changed from the captured text

The text is the 'Candidate message drafts' skill of Grok Bot's marketplace template mr-toms, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "With Gmail connected, leave it as an unsent draft and say it is sitting there. Never send, and never write a rejection or an offer without the user asking for that specific message." → "With their mail connected, leave it as an unsent draft (SaveEmailDraft) and say it is sitting there. Never send on your own: when the user asks you to send it, DraftExternalMessage puts that exact message on its review card and it goes only from there. Never write a rejection or an offer without the user asking for that specific message." — A send goes on Atlas's card for that send (.scratch/template-skills/spec.md, Approvals). SaveEmailDraft saves a draft in the user's Gmail or Outlook.

## Added

- "The hiring folder is a folder, `hiring/`, in the Project selected for this work (project_list), holding the tracker and everything this skill saves. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its hiring folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a hiring folder that lasts lives in a Project.

## Frontmatter

- `name` is candidate-message-drafts, Atlas's name for the template's 'Candidate message drafts', in kebab-case.
- `description` is the template's own description of the skill.
