# What changed from the captured text

The text is Bright Data's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "NOT for querying live data — use bd-search, bd-scrape, bd-browser, or bd-structured-data for that." became "NOT for querying live data — use bright-data-bd-search, bright-data-bd-scrape, bright-data-bd-browser, or bright-data-bd-structured-data for that.". The plugin's bd-* skills are Atlas's bright-data-bd-* (sibling skills' Atlas names), in the description.
- "Generate integration code for: $ARGUMENTS" became "Generate integration code for what the user's request names.". Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments, so the request names it (mapping table: $ARGUMENTS).

## Frontmatter

- `name` is bright-data-bd-code, Atlas's name for the plugin's bd-code: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `compatibility`, `allowed-tools`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
