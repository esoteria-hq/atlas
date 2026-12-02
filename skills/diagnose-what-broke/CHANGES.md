# What changed from the captured text

The text is the 'Diagnose what broke' skill of Grok Bot's marketplace template fuse, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "Datadog tells you whether the site or the checkout was slow or down across the same window." — Atlas has no Datadog connector; the step's own fallback asks the user the question it would have answered.

## Replaced

- "Save the read next to the check under ad spend watch." → "Save the read next to the check in an `ad-spend-watch/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Added

- "Sentry is a hosted connector Atlas reaches with SearchAppActions and RunAppAction; Figma's creative comes from DownloadFigmaNode (the using-figma skill)." — The template named the sources but not how its tools reached them; these are Atlas's routes.

## Frontmatter

- `name` is diagnose-what-broke, Atlas's name for the template's 'Diagnose what broke', in kebab-case.
- `description` was rewritten: "An ad spend threshold" for the template's "a threshold"; Skill finds a skill by its description.
