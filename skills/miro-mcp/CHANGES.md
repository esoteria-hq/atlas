# What changed from the captured text

The text is Miro's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "# Using Miro with Claude Code" became "# Using Miro with Atlas". The plugin host's agent is Atlas here, as Grok is (mapping table: Grok, the bot).
- "enables Claude to interact directly with Miro boards" became "enables Atlas to interact directly with Miro boards". The same: the agent reading the skill is Atlas.

## Frontmatter

- `name` stays miro-mcp: the plugin's name for the skill already starts with the app's.
