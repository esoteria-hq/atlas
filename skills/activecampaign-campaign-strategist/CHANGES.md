# What changed from the captured text

The text is ActiveCampaign's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "handled by the **contact-operations** skill" became "handled by the **activecampaign-contact-operations** skill". A sibling skill is named by its Atlas name, `<app>-<skill>`.

## Can't-do lines added

- Atlas can't do this step yet: connectors switched off in this build

## Frontmatter

- `name` is activecampaign-campaign-strategist, Atlas's name for the plugin's campaign-strategist: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `license`, `compatibility`, `allowed-tools` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`; the licence (`license: MIT`) is recorded in SOURCE.json.
