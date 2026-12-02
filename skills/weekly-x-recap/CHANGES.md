# What changed from the captured text

The text is the 'Weekly X recap' skill of Grok Bot's marketplace template x-brief, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Read the week's briefs instead of refetching the week," → "1. Read the week's briefs (under `x-brief/` in the Project selected for this work (project_list)) instead of refetching the week," — Grok's bot kept its working files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "which is slower, so tell them it is running." → "which is slower, and say so in the recap." — Atlas replies once at the end of a turn, so it says so in the recap rather than while it runs.
- "Save the recap dated under x-brief and attach it here, then deliver it to the destination they picked." → "Save the recap dated under `x-brief/` in the Project and attach it here, then deliver it where they asked for it; a post or a send goes on Atlas's card for that send." — Grok's bot kept its working files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project. Atlas sends on the user's request through the card for that send (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on the template's own rule.

## Frontmatter

- `name` is weekly-x-recap, Atlas's name for the template's 'Weekly X recap', in kebab-case.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets one up by asking.
