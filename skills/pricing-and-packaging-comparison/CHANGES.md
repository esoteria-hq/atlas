# What changed from the captured text

The text is the 'Pricing and packaging comparison' skill of Grok Bot's marketplace template competitor-watching, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save the comparison dated under competitors with the page dates inside it, then attach it." → "Save the comparison, dated and with the page dates inside it, in a `competitors/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Attach it to your reply (PublishFile, then the file on a MEDIA: line)." — Grok's bot kept its working state in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so state that lasts across runs lives in a Project (spec.md, Unit of import). Atlas attaches a file by publishing it and naming it on a MEDIA: line.

## Frontmatter

- `name` is pricing-and-packaging-comparison, Atlas's name for the template's 'Pricing and packaging comparison', in kebab-case.
- `description` is the template's own description of the skill.
