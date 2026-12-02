# What changed from the captured text

The text is Notion's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Can't-do lines added

- Atlas can't do this step yet: Notion database rows and properties
- Atlas can't do this step yet: Notion database rows and properties
- Atlas can't do this step yet: Notion database rows and properties
- Atlas can't do this step yet: Notion database rows and properties

## Frontmatter

- `name` is notion-spec-to-implementation, Atlas's name for the plugin's spec-to-implementation: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
