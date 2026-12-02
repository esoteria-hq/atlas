# What changed from the captured text

The text is Ramp's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "ask for all of it in a single `AskUserQuestion`" became "ask for all of it in a single `SendToUser` (type widget)" (mapping table: AskUserQuestion → SendToUser (type widget)).

## Can't-do lines added


## Frontmatter

- `name` is ramp-book-flight, Atlas's name for the plugin's book-flight: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
