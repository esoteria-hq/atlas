# What changed from the captured text

The text is the 'Draft outreach' skill of Grok Bot's marketplace template sherlock, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "8. Everything is a draft. Never send, message, or post. With Gmail connected, leave it unsent in their drafts and say it is sitting there." → "8. Everything is a draft first. Never send, message, or post on your own. With their mail connected, leave it unsent in their drafts (SaveEmailDraft) and say it is sitting there. When the user asks you to send one, DraftExternalMessage puts that exact message on its review card and it goes only from there." — A send goes on Atlas's card for that send (.scratch/template-skills/spec.md, Approvals). SaveEmailDraft saves a draft in the user's Gmail or Outlook.
- "so the weekly recap can tell who is waiting on a reply." → "so a later recap can tell who is waiting on a reply." — The template's weekly recap routine doesn't come with the skill.

## Added

- "The search folder is a folder, `search/`, in the Project selected for this work (project_list), holding the scorecard, the shortlist and the pipeline list. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its search folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a search folder that lasts lives in a Project.

## Frontmatter

- `name` is draft-outreach, Atlas's name for the template's 'Draft outreach', in kebab-case.
- `description` is the template's own description of the skill.
