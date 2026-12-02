# What changed from the captured text

The text is Airtable's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "`show-airtable-link`" became "`airtable-show-airtable-link`". A sibling skill is named by its Atlas name, `<app>-<skill>` (6 times, in SKILL.md and its references).
- "`agent-activity-log`" became "`airtable-agent-activity-log`". A sibling skill is named by its Atlas name, `<app>-<skill>` (4 times, in SKILL.md and its references).
- "WebFetch the relevant `support.airtable.com` doc" became "fetch the relevant `support.airtable.com` doc with WebFetch". Fetch with WebFetch: Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.

## Can't-do lines added


## Frontmatter

- `name` is airtable-product-ops, Atlas's name for the plugin's product-ops: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `license`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`; the licence (`license: MIT`) is recorded in SOURCE.json.
