# What changed from the captured text

The text is Stripe's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- WebFetch stays WebFetch, Atlas's tool of the same name, in the description and the first paragraph.

## Can't-do lines added


## Frontmatter

- `name` is the plugin's own, stripe-docs, which already starts with the app's name.
- `metadata` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and the plugin's version and author are in SOURCE.json.
- `allowed-tools` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas offers its own tools to a run; a skill doesn't widen them.
