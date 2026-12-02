# What changed from the captured text

The text is the 'Score and qualify leads' skill of Grok Bot's marketplace template leadsworth, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Inputs: the lead ledger and the user's fit rules from memory." → "Inputs: the lead ledger, or the leads in hand (a pasted list, a file, a campaign's prospects), and the user's fit rules from memory. Their ideal customer and hard exclusions in the seller-context skill count as fit rules." — Atlas qualifies leads from a campaign's prospects and from lists the user hands over, not only from the template's lead ledger; seller-context holds the user's ideal customer and exclusions.
- "Save the scored ledger under the lead desk folder." → "Save the scored ledger in a `lead-desk/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its lead desk in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a ledger that lasts lives in a Project.

## Frontmatter

- `name` is lead-qualification, Atlas's name for the template's 'Score and qualify leads': the name of the Atlas skill it replaces, kept because campaigns pin lead-qualification and select it by name (.scratch/template-skills/spec.md, Replaced Atlas skills).
- `description` is the template's own description of the skill.
