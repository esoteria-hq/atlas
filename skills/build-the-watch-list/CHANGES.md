# What changed from the captured text

The text is the 'Build the watch list' skill of Grok Bot's marketplace template competitor-watching, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save under competitors." → "Save it as the watch list in a `competitors/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its working state in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so state that lasts across runs lives in a Project (spec.md, Unit of import).

## Added

- "With no names yet, ask who to watch and nothing else: 3 to 8 competitors works best, taken any way the user has them. The moment you have names, build the list, show it back and start the baseline snapshot with the `competitor-site-snapshot` skill; no other question holds it up." — The useful part (the baseline skill renamed when competitor-page-diff folded into competitor-site-snapshot, issue 64) of the template's Getting started skill, which isn't imported (the manifest's note: ask who to watch, baseline right away).

## Frontmatter

- `name` is build-the-watch-list, Atlas's name for the template's 'Build the watch list', in kebab-case.
- `description` was rewritten: the template's ("Use when the user first names competitors, adds or drops one, or asks who you are tracking.") didn't say what the list holds; Skill finds a skill by its description, and the template's bot didn't need to.
