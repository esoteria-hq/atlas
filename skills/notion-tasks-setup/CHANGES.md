# What changed from the captured text

The text is Notion's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "to work with the task skills in this plugin." became "to work with the task skills Atlas's Notion connector brings.". Grok installs Notion as a plugin with its skills; in Atlas they are the connector skills of the Notion connector, listed once Notion is connected.

## Frontmatter

- `name` is notion-tasks-setup, Atlas's name for the plugin's tasks-setup: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
