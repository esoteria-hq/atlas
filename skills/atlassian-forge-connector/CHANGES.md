# What changed from the captured text

The text is Atlassian Forge's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "`skills/forge-app-builder/`" became "the `atlassian-forge-app-builder` skill". The table row names where `scripts/deploy_forge_app.py` lives by Grok's skill folder; a sibling skill is named by its Atlas name, `<app>-<skill>`.

## Can't-do lines added

- Atlas can't do this step yet: adding a connector from chat

## Frontmatter

- `name` is atlassian-forge-connector, Atlas's name for the plugin's forge-connector: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `license`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`; the licence (`license: Apache-2.0`) is recorded in SOURCE.json.
- `description` is folded onto one line; its words are unchanged.
