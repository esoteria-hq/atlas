# What changed from the captured text

The text is Twilio's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[`references/widgets.md`](./references/widgets.md)" became "[`references/widgets.md`](references/widgets.md)". The link names the package's own file with a leading ./; Atlas names a package file by its path in the package (references/widgets.md). Both links were changed.

## Can't-do lines added


## Frontmatter

- `name` is the plugin's own, twilio-studio-flows, which already starts with the app's name.
