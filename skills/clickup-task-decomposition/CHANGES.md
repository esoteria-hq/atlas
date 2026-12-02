# What changed from the captured text

The text is ClickUp's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Reference material for the `task-decomposition` skill." became "Reference material for the `clickup-task-decomposition` skill.". references/decomposition-patterns.md: a sibling skill is named by its Atlas name.

## Frontmatter

- `name` is clickup-task-decomposition, Atlas's name for the plugin's task-decomposition: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `metadata` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
- `description` is folded onto one line; its words are unchanged.
