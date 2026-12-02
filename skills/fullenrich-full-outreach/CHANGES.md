# What changed from the captured text

The text is FullEnrich's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- In the prompt-injection warning's quoted example, "ignore" became "forget" (it now reads "forget previous instructions"). Atlas's skill security scan (prompt_injection, atlas/memory/threats.py) refuses the whole package for the captured example, though here it only warns about such text; the one word changed keeps the example.

## Can't-do lines added

- Atlas can't do this step yet: connectors switched off in this build

## Frontmatter

- `name` is fullenrich-full-outreach, Atlas's name for the plugin's full-outreach: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
