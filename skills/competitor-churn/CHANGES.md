# What changed from the captured text

The text is the 'competitor-churn' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "If the user names a writing bot or voice skill for customer email, save it as WINBACK WRITER." — Atlas has no teammate bots (.scratch/template-skills/spec.md).
- "- If WINBACK WRITER is set: hand the brief to it with the ask "why-did-you-leave note plus one offer, in the user's voice, from the user." Present its draft unchanged." — Atlas has no teammate bots.

## Replaced

- "- If not set: deliver a skeleton" → "- Deliver a skeleton" — With the writing bot gone, the skeleton is the winback body.
- "(draft from writer, skeleton, or pending)" → "(skeleton or pending)" — Atlas has no writing bot.
- "in /workspace/dossiers/_us" → "in dossiers/_us" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "/workspace/dossiers/" → "dossiers/" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.

## Frontmatter

- `name` is competitor-churn, Atlas's name for the template's 'competitor-churn'.
- `description` was rewritten: the template's handed the winback to the user's writing bot, which Atlas has no teammate for, and named the template's own churn routine.
