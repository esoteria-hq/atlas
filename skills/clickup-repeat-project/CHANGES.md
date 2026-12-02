# What changed from the captured text

The text is ClickUp's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "There is no duplicate or template tool in this plugin." became "There is no duplicate or template tool in this connector.". A Grok plugin is Atlas's connector with its connector skills (mapping table: this plugin).
- "that is task-decomposition —" became "that is clickup-task-decomposition —". In the frontmatter description: a sibling skill is named by its Atlas name, `<app>-<skill>`.
- "Reference material for the `repeat-project` skill." became "Reference material for the `clickup-repeat-project` skill.". references/rebasing-and-stripping.md: a sibling skill is named by its Atlas name.

## Frontmatter

- `name` is clickup-repeat-project, Atlas's name for the plugin's repeat-project: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `metadata` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
- `description` is folded onto one line; its words are unchanged.
