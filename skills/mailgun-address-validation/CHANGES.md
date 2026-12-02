# What changed from the captured text

The text is Mailgun's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Do not claim that this plugin can run" became "Do not claim that the Mailgun connector can run". Grok installs Mailgun as a plugin with its skills; in Atlas they are the connector skills of the Mailgun connector (mapping table: this plugin → the connector and its connector skills).

## Can't-do lines added

- Atlas can't do this step yet: Mailgun's Validate, Inspect and account tools
- Atlas can't do this step yet: Mailgun's Validate, Inspect and account tools

## Frontmatter

- `name` is mailgun-address-validation, Atlas's name for the plugin's address-validation: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `metadata` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and the plugin's version and author are in SOURCE.json.
