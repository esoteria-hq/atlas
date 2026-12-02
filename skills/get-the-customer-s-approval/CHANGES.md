# What changed from the captured text

The text is the "Get the customer's approval" skill of Grok Bot's marketplace template customer-stories, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "You write the request. You never send it. Hand them the draft." → "You write the request. You never send it on your own. Hand them the draft; when the user asks you to send it, DraftExternalMessage puts it on its review card and it goes only from there." — A send goes on Atlas's card for that send (.scratch/template-skills/spec.md, Approvals).
- "When Gmail is connected, save it as an unsent draft" → "When their mail is connected, save it as an unsent draft (SaveEmailDraft)" — SaveEmailDraft saves a draft in the user's Gmail or Outlook.

## Added

- "The proof bank is a folder, `proof-bank/`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept the proof bank in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a proof bank that lasts lives in a Project.

## Frontmatter

- `name` is get-the-customer-s-approval, Atlas's name for the template's "Get the customer's approval", in kebab-case.
- `description` is the template's own description of the skill.
