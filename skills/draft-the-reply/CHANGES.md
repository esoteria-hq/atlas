# What changed from the captured text

The text is the 'Draft the reply' skill of Grok Bot's marketplace template event-request-desk, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Never send, post, or reply for the user. With Gmail connected, save it as an unsent draft in their account and say it is sitting there. With Slack connected, hand them the text to post themselves. Status only moves to replied after they confirm they sent it." → "Never send, post, or reply on your own. With their mail connected, save it as an unsent draft in their account (SaveEmailDraft) and say it is sitting there. When the user asks you to send or post it, DraftExternalMessage puts that exact reply on its review card and it goes only from there. Status moves to replied once it has gone, or once they confirm they sent it themselves." — A send goes on Atlas's card for that send (.scratch/template-skills/spec.md, Approvals). SaveEmailDraft saves a draft in the user's Gmail or Outlook.
- "On a yes, open the commitments skill in the same turn." → "On a yes, load the `track-what-you-owe-after-a-yes` skill in the same turn." — Names the template's commitments skill by its Atlas name.

## Added

- "The event desk folder is a folder, `event-desk/`, in the Project selected for this work (project_list), holding the queue, the rubric, drafts and recaps. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its event desk folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a event desk folder that lasts lives in a Project.

## Frontmatter

- `name` is draft-the-reply, Atlas's name for the template's 'Draft the reply', in kebab-case.
- `description` is the template's own description of the skill.
